#!/bin/zsh
# Real Metal + HTTPS rehearsal of W0.2–W0.4 on one Mac. Run from the Aether root:
#   zsh farm/rehearse.zsh ../aether-library build/farm-test/bin/python
# Coordinator state, workers, scratch and the two Git "main" origins are private to a new folder
# under build/. GitHub is replaced by local bare copies of this checkout's HEAD and the Library,
# so a shader edit can advance main. Nothing touches ~/.aether/farm or a registered worker.
set -eu
setopt pipefail
zmodload zsh/datetime
root=$PWD
lib_src="${1:A}"
py="${2:a}"
port="${FARM_TEST_PORT:-18445}"
ins="$root/examples/windward/music/instruments"
fp="$root/farm/.venv/bin/python"
if [[ -z ${REHEARSAL_WORK:-} ]]; then
    # zsh skips EXIT traps when errexit fires inside a function. Run the body in a child
    # and always stop its coordinator and workers here.
    mkdir -p build
    work=$(mktemp -d "$root/build/farm-rehearsal.XXXXXXXX")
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
# q JOB EXPR evaluates a Python expression over the job's status JSON (named s).
q() { farmctl status "$1" | "$fp" -c "import json,sys; s=json.load(sys.stdin); print($2)"; }
wait_for() {
    local limit=$1 t=0
    shift
    until eval "$*" 2>/dev/null; do
        sleep 0.2
        (( (t += 1) < limit * 5 )) || { print "Timed out after ${limit}s: $*"; return 1; }
    done
}
exrs() { print -l "$work"/scratch-$1/aether-cache/production/$2-*/*/linear.exr(N) | grep -c . || true; }

git init -q --bare -b main "$work/aether.git"
git -C "$work/aether.git" fetch -q "$root" HEAD:refs/heads/main
git init -q --bare -b main "$work/library.git"
git -C "$work/library.git" fetch -q "$lib_src" HEAD:refs/heads/main
export GIT_CONFIG_COUNT=2
export GIT_CONFIG_KEY_0="url.file://$work/aether.git.insteadOf"
export GIT_CONFIG_VALUE_0=https://github.com/naiduasn/Aether.git
export GIT_CONFIG_KEY_1="url.file://$work/library.git.insteadOf"
export GIT_CONFIG_VALUE_1=https://github.com/naiduasn/aether-library.git
git clone -q "$work/aether.git" "$work/engine-a"
git clone -q "$work/library.git" "$work/library"
mkdir "$work/scratch-a" "$work/scratch-b"

farmctl init --host 127.0.0.1 --port "$port"
farmctl editor "$work/state/editor.json"
for name in a b; do
    farmctl package "$name" "$work/$name.zip"
    ditto -xk "$work/$name.zip" "$work"
done
server=0
if curl -sk -o /dev/null "https://127.0.0.1:$port/"; then print "Port $port is busy. Set FARM_TEST_PORT."; exit 1; fi
serve() {
    "$fp" -m farm --state "$work/state" serve --bind 127.0.0.1 >>"$work/server.log" 2>&1 &
    server=$!
    wait_for 30 "curl -sk -o /dev/null https://127.0.0.1:$port/v1/jobs"
}
serve
worker() {
    local name=$1
    shift
    AETHER_ENGINE="$work/engine-$name" AETHER_LIBRARY="$work/library" \
        "$work/Aether-$name/Start-Render-Worker.command" --scratch "$work/scratch-$name" \
        --preview-python "$py" --production-python "$py" "$@" >>"$work/worker-$name.log" 2>&1
}
start() { worker "$@" & }
crash() { pkill -9 -f -- "$work/scratch-$1" || true; sleep 1; }
submit() { farmctl submit "$@" 2>>"$work/transfers.jsonl"; }
fetch() { farmctl fetch "$@" 2>>"$work/transfers.jsonl"; }

# ---------------------------------------------------------------- W0.3 reuse and resume
cp "$work/library/fixtures/after-the-rain.json" "$work/rain.json"
cp "$work/rain.json" "$work/rain.submitted.json"
preview=(preview "$work/rain.json" --frames 24:48 --width 320 --samples 1 --instruments "$ins"
    --worker a)

note "Cold submission, interrupted at about 60 MB, plus a damaged partial upload on the coordinator"
"$fp" - "$work" "$fp" "${preview[@]}" --outputs stems <<'PY' | tee -a "$work/evidence.log"
import json, signal, subprocess, sys, time
from pathlib import Path
work = Path(sys.argv[1])
store = work / "state/blobs"
held = lambda: sum(f.stat().st_size for f in [*store.glob("*"), *store.glob("partial/*")] if f.is_file())
p = subprocess.Popen([sys.argv[2], "-m", "farm", "--state", str(work / "state"), "submit", *sys.argv[3:]],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
while held() < 60e6 and p.poll() is None:
    time.sleep(0.005)
p.send_signal(signal.SIGKILL)
p.wait()
time.sleep(2)  # let the coordinator store what it already received
# A damaged earlier transfer: the first half of a still-missing instrument with one byte flipped.
import hashlib
ins = Path(sys.argv[sys.argv.index("--instruments") + 1])
missing = [w for w in sorted(ins.glob("*.wav"))
           if not (store / hashlib.sha256(w.read_bytes()).hexdigest()).exists()
           and not (store / "partial" / hashlib.sha256(w.read_bytes()).hexdigest()).exists()]
assert missing, "upload finished before the interruption"
data = bytearray(missing[0].read_bytes()[: missing[0].stat().st_size // 2])
data[500] ^= 0xFF
part = store / "partial" / hashlib.sha256(missing[0].read_bytes()).hexdigest()
part.write_bytes(bytes(data))
parts = [part]
print(json.dumps({"interrupted_after": held(), "corrupted_partial": parts[-1].name[:12],
                  "partial_bytes": parts[-1].stat().st_size}))
PY
t0=$EPOCHREALTIME
cold=$(submit "${preview[@]}" --outputs stems)
worker a --once
fetch "$cold" "$work/cold" --stems
note "cold: playable after $(( EPOCHREALTIME - t0 )) s"
(cd "$work/engine-a" && PYTHONPATH="$work/engine-a:$work/engine-a/resonance/src" "$py" -m director.preview "$work/library" "$work/rain.json" "$work/control" \
    --frames 24:48 --samples 1 --width 320 --instruments "$ins" --expect "$work/cold/receipt.json")

note "Warm submission of identical inputs"
t0=$EPOCHREALTIME
warm=$(submit "${preview[@]}")
worker a --once
fetch "$warm" "$work/warm"
note "warm: playable after $(( EPOCHREALTIME - t0 )) s"

note "Edit the project while the worker renders the submitted snapshot"
running=$(submit "${preview[@]}" --frames 0:48)
start a --once
pid=$!
wait_for 120 "[[ \$(q $running 's[\"state\"]') == running ]]"
print ' ' >>"$work/rain.json"
wait $pid
fetch "$running" "$work/during"

note "Advance main with a one-shader edit"
git clone -q "$work/aether.git" "$work/edit"
print '// Farm rehearsal: shader source edit' >>"$work/edit/engine/finish.metal"
git -C "$work/edit" -c user.name=Rehearsal -c user.email=rehearsal@example.invalid \
    commit -qam "Rehearse a shader edit"
git -C "$work/edit" push -q origin main
cp "$work/rain.submitted.json" "$work/rain.json"
t0=$EPOCHREALTIME
shader=$(submit "${preview[@]}")
worker a --once
fetch "$shader" "$work/shader"
note "shader edit: playable after $(( EPOCHREALTIME - t0 )) s"

cat >"$work/edit.json" <<'EOF'
{"sequence":1,"clips":[
  {"id":"lake","project":"rain.json","first":24,"end":72},
  {"id":"boat","project":"rain.json","first":168,"end":216,
    "transition":{"kind":"dissolve","frames":12,"audio":"crossfade"},
    "continuity":{"camera":"reset","subjects":{}}}]}
EOF
sequence=$(submit sequence "$work/edit.json" --frames 30:54 --width 320 --samples 1 \
    --instruments "$ins" --worker a --outputs stems)
worker a --once
fetch "$sequence" "$work/sequence" --stems
"$fp" -c 'import json,sys; p=json.load(open(sys.argv[1])); p["library"]["digest"]="sha256:"+"0"*64; json.dump(p,open(sys.argv[2],"w"))' \
    "$work/rain.json" "$work/stale.json"
stale=$(submit preview "$work/stale.json" --width 320 --frames 24:48 --samples 1 --worker a --retries 0)
if worker a --once; then print 'Stale pin accepted'; exit 1; fi
if fetch "$stale" "$work/stale"; then print 'Failed job downloadable'; exit 1; fi

# ---------------------------------------------------------------- W0.4 recovery
start a
note "Restart the coordinator during a production render"
restart=$(submit production --frames 428:436 --samples 1 --worker a --outputs exr --retries 2)
wait_for 600 "(( \$(exrs a $restart) >= 3 ))"
kill $server
wait $server || true
note "coordinator stopped at $(exrs a $restart) EXRs"
sleep 20
serve
wait_for 900 "[[ \$(q $restart 's[\"state\"]') == published ]]"

note "Interrupt a fetch of EXRs and corrupt one partial file"
"$fp" - "$work" "$fp" "$restart" <<'PY' | tee -a "$work/evidence.log"
import json, signal, subprocess, sys, time
from pathlib import Path
work, job = Path(sys.argv[1]), sys.argv[3]
stage = work / f".exr.{job}.partial"
held = lambda: sum(f.stat().st_size for f in stage.rglob("*") if f.is_file()) if stage.exists() else 0
p = subprocess.Popen([sys.argv[2], "-m", "farm", "--state", str(work / "state"), "fetch", job,
                      str(work / "exr"), "--exr"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
while held() < 40e6 and p.poll() is None:
    time.sleep(0.005)
p.send_signal(signal.SIGKILL)
p.wait()
parts = sorted(stage.rglob("*.part"), key=lambda f: f.stat().st_size)
assert parts and parts[-1].stat().st_size > 1000, "download finished before the interruption"
with parts[-1].open("r+b") as f:
    f.seek(200)
    f.write(b"\0\0\0\0")
print(json.dumps({"interrupted_after": held(), "corrupted_part": parts[-1].parent.name[:12]}))
PY
fetch "$restart" "$work/exr" --exr

note "Crash the worker at the Motion–World join, damage one EXR, then recover"
join=$(submit production --frames 428:436 --samples 1 --worker a --outputs exr --retries 2)
wait_for 600 "(( \$(exrs a $join) >= 5 ))"
first=$(q "$join" 's["attempt"]')
crash a
damaged=$(print -l "$work"/scratch-a/aether-cache/production/$join-*/*/linear.exr | head -1)
"$fp" -c 'import sys; f=open(sys.argv[1],"r+b"); f.seek(4096); f.write(b"damaged!")' "$damaged"
note "crashed attempt $first after $(exrs a $join) EXRs, damaged ${damaged:h:t}"
start a
wait_for 900 "[[ \$(q $join 's[\"state\"]') == published ]]"
fetch "$join" "$work/join" --exr
"$fp" - "$work" "$first" "$join" <<'PY' | tee -a "$work/evidence.log"
import http.client, json, ssl, sys
from pathlib import Path
work, first, job = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
server = json.loads((work / "Aether-a/worker.json").read_text())
context = ssl.create_default_context(cafile=str(work / "Aether-a/coordinator.pem"))
client = http.client.HTTPSConnection(server["host"], server["port"], context=context)
import hashlib
files = {}
for path in (work / "join").rglob("*"):
    if path.is_file():
        files[path.relative_to(work / "join").as_posix()] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "size": path.stat().st_size}
key = (work / "Aether-a/device.key").read_text().strip()
client.request("POST", f"/v1/work/{first}/result", json.dumps({"files": files}),
               {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
late = client.getresponse()
assert late.status == 409, late.status
record = json.loads((work / "join/attempt.json").read_text())
rows = [json.loads(r) for r in (work / "join/ready.jsonl").read_text().splitlines()]
redo = [r["key"][:12] for r in rows if not r["reused"]]
print(json.dumps({"late_result": late.status, "production_cache": record["production_cache"],
                  "rendered_again": redo}))
assert record["production_cache"]["state"] == "resumed"
PY

note "Cancel a running preview and a queued production"
cancel=$(submit preview "$work/rain.json" --frames 0:240 --width 960 --samples 8 --instruments "$ins" --worker a)
queued=$(submit production --frames 428:430 --samples 1 --worker b)
wait_for 300 "[[ \$(q $cancel 's[\"state\"]') == running ]]"
wait_for 120 "farmctl logs $cancel | grep -q 'Aether main'"
sleep 5
farmctl logs "$cancel" >"$work/cancel-log-before.txt"
farmctl cancel "$cancel"
farmctl cancel "$queued"
wait_for 60 "grep -q 'Stopped attempt' $work/worker-a.log"
if fetch "$cancel" "$work/cancelled"; then print 'Cancelled job downloadable'; exit 1; fi

note "Crash a preview mid-render. The retry starts in a fresh workspace"
fresh=$(submit preview "$work/rain.json" --frames 120:216 --width 640 --samples 2 --instruments "$ins" --worker a)
wait_for 300 "[[ \$(q $fresh 's[\"state\"]') == running ]]"
# Stop while Director owns an output directory. A fixed sleep can outlast a warm render.
preview_attempt=$(q "$fresh" 's["attempt"]')
wait_for 60 "[[ -d $work/scratch-a/aether-attempt-$preview_attempt/output ]]"
crash a
start a
wait_for 600 "[[ \$(q $fresh 's[\"state\"]') == published ]]"
fetch "$fresh" "$work/fresh"

note "Priority survives queueing"
crash a
low=$(submit "${preview[@]}" --priority -1)
high=$(submit "${preview[@]}" --priority 5)
start a
wait_for 600 "[[ \$(q $low 's[\"state\"]') == published ]]"

note "Another worker takes over a production job with its own fresh cache"
moved=$(submit production --frames 428:434 --samples 1 --retries 2)
wait_for 600 "(( \$(exrs a $moved) >= 2 ))"
crash a
farmctl revoke a
git clone -q "$work/aether.git" "$work/engine-b"
start b
wait_for 900 "[[ \$(q $moved 's[\"state\"]') == published ]]"
fetch "$moved" "$work/moved"

farmctl jobs >"$work/jobs.json"
"$fp" - "$work" "$restart" "$join" "$cancel" "$queued" "$fresh" "$low" "$high" "$moved" "$stale" <<'PY' | tee -a "$work/evidence.log"
import hashlib, json, sys
from pathlib import Path
work = Path(sys.argv[1])
restart, join, cancel, queued, fresh, low, high, moved, stale = sys.argv[2:]
jobs = {j["id"]: j for j in json.loads((work / "jobs.json").read_text())}
def load(name, file):
    path = work / name / file
    return json.loads(path.read_text()) if path.exists() else {}
def movie(name):
    return hashlib.sha256((work / name / "movie.mp4").read_bytes()).hexdigest()
for line in (work / "transfers.jsonl").read_text().splitlines():
    if line.startswith("{"):
        print(line)
for name in ("cold", "warm", "during", "shader", "sequence", "exr", "join", "fresh", "moved"):
    a, t = load(name, "attempt.json"), load(name, "timing.json")
    print(name, json.dumps({k: a.get(k) for k in ("worker", "inputs", "build", "seconds", "production_cache")}),
          json.dumps({k: t[k] for k in ("score_cache", "reused_frames", "total") if k in t}))
states = lambda j: [a["state"] for a in jobs[j]["attempts"]]
started = lambda j: jobs[j]["attempts"][0]["started"]
print(json.dumps({j[:8]: [jobs[j]["state"], states(j), (jobs[j]["error"] or "")[:90]] for j in jobs}, indent=1))
assert movie("cold") == movie("warm") == movie("shader"), "preview movies differ"
warm = load("warm", "attempt.json")["inputs"]
assert warm["cached"] == warm["files"] and warm["bytes"] == 0
assert load("shader", "timing.json")["reused_frames"] == 0 < load("warm", "timing.json")["reused_frames"]
submitted = hashlib.sha256((work / "rain.submitted.json").read_bytes()).hexdigest()
assert load("during", "receipt.json")["project"]["sha256"] == submitted
assert hashlib.sha256((work / "rain.json").read_bytes()).hexdigest() == submitted  # restored
assert list((work / "cold/stems").glob("*.wav")) and not (work / "warm/stems").exists()
assert len(list((work / "sequence/stems").glob("shot-*/stem-music.wav"))) == 2
assert len(list((work / "exr/exr").glob("*/linear.exr"))) == 12 and (work / "join/exr").is_dir()
assert states(restart) == ["published"], states(restart)
assert states(join) == ["abandoned", "published"], states(join)
assert load("join", "attempt.json")["production_cache"]["state"] == "resumed"
assert jobs[cancel]["state"] == jobs[queued]["state"] == "cancelled" and states(cancel) == ["cancelled"]
assert jobs[cancel]["result"] is None
assert states(fresh) == ["abandoned", "published"]
assert all((work / "scratch-a" / ("aether-attempt-" + a["id"])).is_dir() for a in jobs[fresh]["attempts"])
assert started(high) < started(low), "priority ignored"
assert states(moved) == ["expired", "published"] and jobs[moved]["attempts"][1]["worker"] == "b"
assert load("moved", "attempt.json")["production_cache"]["state"] == "fresh"
assert jobs[stale]["state"] == "failed" and "library pin differs" in jobs[stale]["error"]
print("Verified reuse, resume, snapshot isolation, restart, fencing, recovery, cancel and priority")
PY
note "Rehearsal finished. Review $work/evidence.log"
