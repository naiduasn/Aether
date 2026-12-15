#!/bin/zsh
# Cartoon asset bundles over the real coordinator, one packaged worker and HTTPS on loopback.
#   zsh farm/rehearse-cartoon.zsh resonance/.venv/bin/python
# A clean editor clone submits The Biscuit to a worker with an empty scratch cache. The worker is
# killed mid-render, the retry publishes, and the fetched frames must equal a direct local export.
# GitHub main is a local bare copy of this checkout's HEAD. Nothing touches ~/.aether/farm,
# a registered worker or the installed Aether Library: cartoon jobs carry their own pinned Library.
set -eu
setopt pipefail
zmodload zsh/datetime
root=$PWD
py="${1:a}"
port="${FARM_TEST_PORT:-18447}"
fp="$root/farm/.venv/bin/python"
if [[ -z ${REHEARSAL_WORK:-} ]]; then
    mkdir -p build
    work=$(mktemp -d "$root/build/farm-cartoon.XXXXXXXX")
    print "Evidence in $work"
    rc=0
    REHEARSAL_WORK=$work zsh "$0" "$@" || rc=$?
    pkill -9 -f -- "$work/scratch-" 2>/dev/null || true
    pkill -f -- "--state $work/state serve" 2>/dev/null || true
    exit $rc
fi
work=$REHEARSAL_WORK
farmctl() { "$fp" -m farm --state "$work/state" "$@"; }
note() { print -r -- "$*" | tee -a "$work/evidence.log"; }
q() { farmctl status "$1" | "$fp" -c "import json,sys; s=json.load(sys.stdin); print($2)"; }
wait_for() {
    local limit=$1 t=0
    shift
    until eval "$*" 2>/dev/null; do
        sleep 0.2
        (( (t += 1) < limit * 5 )) || { print "Timed out after ${limit}s: $*"; return 1; }
    done
}
refused() {  # refused PATTERN COMMAND...: the command must fail and say PATTERN
    local pattern=$1 out
    shift
    if out=$("$@" 2>&1); then note "UNEXPECTED SUCCESS: $*"; return 1; fi
    print -r -- "$out" | grep -q -- "$pattern" || { note "wrong refusal for $*: $out"; return 1; }
    note "refused ($pattern): ${${(f)out}[-1][1,200]}"
}

git init -q --bare -b main "$work/aether.git"
git -C "$work/aether.git" fetch -q "$root" HEAD:refs/heads/main
export GIT_CONFIG_COUNT=1
export GIT_CONFIG_KEY_0="url.file://$work/aether.git.insteadOf"
export GIT_CONFIG_VALUE_0=https://github.com/naiduasn/Aether.git
git clone -q "$work/aether.git" "$work/engine-a"
git clone -q "$work/aether.git" "$work/editor"   # a clean editing checkout
mkdir "$work/scratch-a"
note "main $(git -C "$work/aether.git" rev-parse main) on $(sysctl -n machdep.cpu.brand_string), $(sw_vers -productVersion)"

farmctl init --host 127.0.0.1 --port "$port"
farmctl editor "$work/state/editor.json"
farmctl package a "$work/a.zip"
ditto -xk "$work/a.zip" "$work"
if curl -sk -o /dev/null "https://127.0.0.1:$port/"; then print "Port $port is busy. Set FARM_TEST_PORT."; exit 1; fi
"$fp" -m farm --state "$work/state" serve --bind 127.0.0.1 >>"$work/server.log" 2>&1 &
wait_for 30 "curl -sk -o /dev/null https://127.0.0.1:$port/v1/jobs"
# No --library: the worker renders only what a cartoon job ships.
worker() {
    "$work/Aether-a/Start-Worker.command" --engine "$work/engine-a" --scratch "$work/scratch-a" \
        --preview-python "$py" --production-python "$py" "$@" >>"$work/worker-a.log" 2>&1
}
AETHER_THORVG_HOME="$work/no-thorvg" worker --once   # registers without ThorVG, even where it is installed
farmctl workers --json >"$work/workers.json"
note "capabilities: $("$fp" -c 'import json,sys; t=json.load(open(sys.argv[1]))[0]["report"]["tools"]; print({k: v[:12] for k, v in t.items() if k.startswith("cartoon_")})' "$work/workers.json")"

cd "$work/editor"
lib=examples/biscuit/library
submit() { farmctl submit "$@" 2>>"$work/transfers.jsonl"; }

note "--- refusals at the editor and the coordinator"
# Installed adapters vary by Mac, so refuse an identity no adapter reports and a backend hidden from the worker.
refused "with that identity" farmctl submit sequence examples/biscuit/film.json --library $lib --worker a --backend-identity "$(printf "0%.0s" {1..64})"
refused "does not advertise the thorvg backend" farmctl submit sequence examples/biscuit/film.json --library $lib --backend thorvg --worker a
refused "needs --library" farmctl submit preview examples/biscuit/biscuit.json --worker a
refused "not --instruments" farmctl submit preview examples/biscuit/biscuit.json --library $lib --instruments "$work" --worker a
mkdir "$work/bad"
ditto $lib "$work/bad/damaged"
"$fp" -c 'import sys; p=sys.argv[1]; b=bytearray(open(p,"rb").read()); b[-1]^=1; open(p,"wb").write(b)' "$work/bad/damaged/dialogue/mum_call_01/1.wav"
refused "damaged or substituted" farmctl submit preview examples/biscuit/biscuit.json --library "$work/bad/damaged" --worker a
ditto $lib "$work/bad/linked"
mv "$work/bad/linked/sets" "$work/bad/sets-elsewhere" && ln -s "$work/bad/sets-elsewhere" "$work/bad/linked/sets"
refused "link in the Library" farmctl submit preview examples/biscuit/biscuit.json --library "$work/bad/linked" --worker a
# Crafted specs the editor never builds: the coordinator checks every file itself.
"$fp" - "$work" <<'PY' | tee -a "$work/evidence.log"
import argparse, hashlib, json, ssl, sys
from pathlib import Path
from farm import bundle
from farm.render import digest
from farm.transfer import Refused, push, request
work = Path(sys.argv[1])
config = json.loads((work / "state/editor.json").read_text())
context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
context.load_verify_locations(cadata=config["cert"])
call = lambda m, p, **k: request(config, context, config["token"], m, p, **k)
args = argparse.Namespace(operation="preview", project=Path("examples/biscuit/biscuit.json"), frames=None,
                          worker=None, width=None, samples=2, instruments=None, outputs=[],
                          library=Path("examples/biscuit/library"), backend=None, backend_identity=None, processes=None)
spec, paths = bundle.snapshot(args)
spec = spec.model_dump()
blobs = {h: paths[n] for n, h in spec["files"].items()}
push(call, "/v1", blobs)
project = json.loads(paths["project/biscuit.json"].read_bytes())

def attempt(label, files, extra=None, edit=None):
    p = json.loads(json.dumps(project))
    pins = p["library"]["files"]
    for rel, data in (extra or {}).items():
        pins[rel] = hashlib.sha256(data).hexdigest()
    p["library"]["digest"] = digest(pins)
    if edit:
        edit(p)
    raw = json.dumps(p).encode()
    stage = work / "bad/crafted" / label
    stage.mkdir(parents=True)
    named = {}
    for rel, data in {"project.json": raw, **(extra or {})}.items():
        (stage / rel.replace("/", "_")).write_bytes(data)
        named[rel] = stage / rel.replace("/", "_")
    push(call, "/v1", {hashlib.sha256(path.read_bytes()).hexdigest(): path for path in named.values()})
    s = dict(spec, files=dict(files, **{"project/biscuit.json": hashlib.sha256(raw).hexdigest()},
                              **{"library/" + rel: hashlib.sha256(d).hexdigest() for rel, d in (extra or {}).items()}))
    try:
        call("POST", "/v1/jobs", data={"spec": s})
        print(f"UNEXPECTED ACCEPT: {label}")
        sys.exit(1)
    except Refused as exc:
        print(f"refused ({label}): HTTP {exc.status} {str(exc).split('HTTP', 1)[1][:150]}")

files = dict(spec["files"])
svg = lambda body: b'<svg xmlns="http://www.w3.org/2000/svg">' + body + b"</svg>"
attempt("external SVG reference", files, {"cast/milo/art/head.svg": svg(b'<image href="https://example.com/a.png"/>')})
attempt("SVG script", files, {"cast/milo/art/head.svg": svg(b"<script>alert(1)</script>")})
attempt("submitted script", files, {"cast/milo/rig.py": b"print(1)"})
attempt("truncated WAV", files, {"dialogue/mum_call_01/2.wav": (work / "editor/examples/biscuit/library/dialogue/mum_call_01/1.wav").read_bytes()[:-100]})
attempt("unknown version", files, edit=lambda p: p.update(cartoon=2))
unpinned = dict(files, **{"library/sets/kitchen/2.json": hashlib.sha256(b"{}").hexdigest()})
(work / "bad/extra.json").write_bytes(b"{}")
push(call, "/v1", {hashlib.sha256(b"{}").hexdigest(): work / "bad/extra.json"})
attempt("extra unpinned file", unpinned)
missing = {k: v for k, v in files.items() if not k.endswith("1.wav")}
attempt("missing pinned file", missing)
legacy = dict(spec)
legacy.pop("cartoon")
try:
    call("POST", "/v1/jobs", data={"spec": legacy})
    sys.exit("UNEXPECTED ACCEPT: legacy job with cartoon project")
except Refused as exc:
    print(f"refused (cartoon project as a Metal job): HTTP {exc.status}")
PY

note "--- clean editor to empty worker cache, interrupted, retried and fetched"
du -sh "$work/scratch-a" | tee -a "$work/evidence.log"
t0=$EPOCHREALTIME
job=$(submit sequence examples/biscuit/film.json --library $lib --worker a --retries 1)
note "submitted $job"
worker &
wait_for 120 "[[ -n \$(print -l $work/scratch-a/aether-cache/director/pictures/*/*.rgba(N) | head -40 | sed -n 40p) ]]"
note "killing the worker after $(print -l "$work"/scratch-a/aether-cache/director/pictures/*/*.rgba(N) | wc -l | tr -d ' ') cached frames"
pkill -9 -f -- "$work/scratch-a" || true
sleep 1
q $job 's["state"], s.get("retries")' | tee -a "$work/evidence.log"
worker &
wait_for 600 "[[ \$(q $job 's[\"state\"]') == published ]]"
note "published after $(( EPOCHREALTIME - t0 )) s"
pkill -f -- "$work/scratch-a" || true
farmctl status "$job" >"$work/status.json"
"$fp" -c 'import json,sys; s=json.load(open(sys.argv[1])); print("attempts:", [(a.get("state"), (a.get("error") or "")[:60]) for a in s.get("attempts", [])])' "$work/status.json" | tee -a "$work/evidence.log"
farmctl fetch "$job" "$work/fetched" 2>>"$work/transfers.jsonl"
"$fp" -c 'import json,sys; a=json.load(open(sys.argv[1])); print("attempt:", a["cartoon"], a["inputs"], a["build"])' "$work/fetched/attempt.json" | tee -a "$work/evidence.log"
"$fp" -c 'import json,sys; t=json.load(open(sys.argv[1])); print("retry reused frames from the killed attempt:", {k: v["reused_frames"] for k, v in t["shots"].items()})' "$work/fetched/timing.json" | tee -a "$work/evidence.log"

note "--- the fetched film equals a direct local export"
PYTHONPATH="$work/editor:$work/editor/resonance/src" "$py" -B -m director.sequence $lib examples/biscuit/film.json "$work/control" --aspect 16:9 >/dev/null
"$fp" - "$work" <<'PY' | tee -a "$work/evidence.log"
import json, sys
from pathlib import Path
work = Path(sys.argv[1])
a, b = (json.loads((work / d / "receipt.json").read_text()) for d in ("fetched", "control"))
same = {k: a[k] == b[k] for k in ("rgba_sha256", "range_pcm_sha256", "frames_sha256", "cartoon", "sources")}
print("fetched == local:", same)
assert all(same.values()), same
assert (work / "fetched/frames.json").read_bytes() == (work / "control/frames.json").read_bytes()
PY

note "--- F3 speech: locally generated takes, exactly the pinned files, fetched == local"
python3 examples/biscuit/speech_synth.py >/dev/null
job=$(submit sequence examples/biscuit/speech-film.json --library $lib --worker a --frames 264:360)
farmctl status "$job" | "$fp" -c 'import json,sys; s=json.load(sys.stdin)["spec"]; print("speech bundle:", sorted(k for k in s["files"] if k.startswith("library/")))' | tee -a "$work/evidence.log"
worker --once
farmctl fetch "$job" "$work/speech" 2>>"$work/transfers.jsonl" >/dev/null
PYTHONPATH="$work/editor:$work/editor/resonance/src" "$py" -B -m director.sequence $lib examples/biscuit/speech-film.json "$work/speech-control" --aspect 16:9 --frames 264:360 >/dev/null
"$fp" - "$work" <<'PY' | tee -a "$work/evidence.log"
import json, sys
from pathlib import Path
work = Path(sys.argv[1])
a, b = (json.loads((work / d / "receipt.json").read_text()) for d in ("speech", "speech-control"))
same = {k: a[k] == b[k] for k in ("rgba_sha256", "range_pcm_sha256", "frames_sha256", "cartoon", "sources")}
print("speech fetched == local:", same)
assert all(same.values()), same
PY

# The worker restarted above without hiding ThorVG, so it now advertises every installed adapter.
farmctl workers --json >"$work/workers.json"
for backend in godot thorvg; do
    pin=$("$fp" -c 'import json,sys; print(json.load(open(sys.argv[1]))[0]["report"]["tools"].get("cartoon_" + sys.argv[2], ""))' "$work/workers.json" $backend)
    if [[ -z $pin ]]; then
        note "$backend: not installed on this Mac, skipped"
        continue
    fi
    note "--- $backend ${pin[1,12]}: pinned identity, close-up range, fetched == local"
    job=$(submit sequence examples/biscuit/film.json --library $lib --worker a --frames 192:264 --backend $backend --backend-identity "$pin")
    worker --once
    farmctl fetch "$job" "$work/$backend" 2>>"$work/transfers.jsonl" >/dev/null
    PYTHONPATH="$work/editor:$work/editor/resonance/src" "$py" -B -m director.sequence $lib examples/biscuit/film.json "$work/$backend-control" --aspect 16:9 --frames 192:264 --backend $backend >/dev/null
    "$fp" - "$work" $backend <<'PY' | tee -a "$work/evidence.log"
import json, sys
from pathlib import Path
work, backend = Path(sys.argv[1]), sys.argv[2]
a, b = (json.loads((work / d / "receipt.json").read_text()) for d in (backend, backend + "-control"))
same = {k: a[k] == b[k] for k in ("rgba_sha256", "range_pcm_sha256", "frames_sha256", "cartoon", "cartoon_backend")}
print(f"{backend} fetched == local:", same)
assert all(same.values()) and a["cartoon_backend"] == backend, same
PY
done
note "OK"
