#!/bin/zsh
# Real Metal + HTTPS proof in an isolated coordinator state. Run from the repository root.
set -eu
root=$PWD
export AETHER_ENGINE="$root"
export AETHER_LIBRARY="${1:A}"
py="${2:a}"
ins="$root/examples/windward/music/instruments"
mkdir -p build
work=$(mktemp -d "$root/build/farm-proof.XXXXXXXX")
echo "Evidence in $work"
farmctl() { farm/.venv/bin/python -m farm --state "$work/state" "$@"; }
farmctl init --host 127.0.0.1 --port "${FARM_TEST_PORT:-18444}"
farmctl package test "$work/test.zip"
farmctl editor "$work/state/editor.json"
ditto -xk "$work/test.zip" "$work"
farm/.venv/bin/python -m farm --state "$work/state" serve --bind 127.0.0.1 >"$work/server.log" 2>&1 &
server=$!
trap 'kill $server 2>/dev/null || true; wait $server || true' EXIT
worker() {
    "$work/Aether-test/Start-Render-Worker.command" --once --scratch "$work" \
        --preview-python "$py" --production-python "$py"
}
cp "$AETHER_LIBRARY/fixtures/after-the-rain.json" "$work/rain.json"
cat > "$work/edit.json" <<'EOF'
{"sequence":1,"clips":[
  {"id":"lake","project":"rain.json","first":24,"end":72},
  {"id":"boat","project":"rain.json","first":168,"end":216,
    "transition":{"kind":"dissolve","frames":12,"audio":"crossfade"},
    "continuity":{"camera":"reset","subjects":{}}}]}
EOF
common=(--samples 1 --worker test)
preview=(--instruments "$ins" --width 320)
a=$(farmctl submit preview "$work/rain.json" --frames 24:48 "${common[@]}" "${preview[@]}")
mv "$work/rain.json" "$work/away.json"
worker
farmctl fetch "$a" "$work/preview"
mv "$work/away.json" "$work/rain.json"
"$py" -m director.preview "$AETHER_LIBRARY" "$work/rain.json" "$work/control" \
    --frames 24:48 --samples 1 "${preview[@]}" --expect "$work/preview/receipt.json"
b=$(farmctl submit sequence "$work/edit.json" --frames 30:54 "${common[@]}" "${preview[@]}")
worker
farmctl fetch "$b" "$work/sequence"
c=$(farmctl submit production --frames 431:434 "${common[@]}")
worker
farmctl fetch "$c" "$work/production"
"$py" - "$work" "$c" <<'PY'
import json, sys
from pathlib import Path
work=Path(sys.argv[1])
assert len(list((work/("aether-"+sys.argv[2])/"output").glob("*/linear.exr"))) == 5
assert len((work/"production/ready.jsonl").read_text().splitlines()) == 5
shots=json.loads((work/"sequence/receipt.json").read_text())["sources"]
assert shots["lake"]["frames"] == [54,72] and shots["boat"]["frames"] == [168,186]
project=json.loads((work/"rain.json").read_bytes())
project["library"]["digest"]="sha256:"+"0"*64
(work/"stale.json").write_text(json.dumps(project))
PY
d=$(farmctl submit preview "$work/stale.json" --width 320 --frames 24:48 "${common[@]}")
if worker; then echo 'Stale pin accepted'; exit 1; fi
if farmctl fetch "$d" "$work/stale"; then echo 'Failed job downloadable'; exit 1; fi
farmctl jobs > "$work/jobs.json"
"$py" - "$work/jobs.json" <<'PY'
import json, sys
from pathlib import Path
jobs=json.loads(Path(sys.argv[1]).read_text())
assert [row["state"] for row in jobs] == ["failed","published","published","published"]
assert "library pin differs" in jobs[0]["error"]
print("Verified shot, dissolve, production join and stale pin refusal")
PY
