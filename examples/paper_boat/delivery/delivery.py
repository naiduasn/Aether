"""Deliver "The Paper Boat" (1.5G): plan worker jobs, lock shots, recover, check evidence and report release status.

    python -B examples/paper_boat/delivery/delivery.py film STORY OUT.json
    python -B examples/paper_boat/delivery/delivery.py plan STORY PROJECTS OUT.json [--revise SHOT ...]
    python -B examples/paper_boat/delivery/delivery.py lock STORY PROJECTS LOCKS.json SHOT [--reason TEXT]
    python -B examples/paper_boat/delivery/delivery.py resume PLAN.json RUNS.jsonl
    python -B examples/paper_boat/delivery/delivery.py check STORY SCRATCH [--release release.json]
    python -B examples/paper_boat/delivery/delivery.py status STORY [--release release.json] [--report SCRATCH/report.json]

STORY is examples/paper_boat/story/story.json (owned by 1.5A, story/README.md): film_id, fps, frames, sample_rate,
shots [{id, start, end, set, action}], lines [{id, speaker, start, end, text}], cues {name: frame}, plus titles and credits [{id, start, end, text}] and the credits_in cue. One absolute
zero-based frame clock; every range is half-open [start, end).

PROJECTS is a folder of baked, locked F0 projects, PROJECTS/SHOT.json (or one PROJECTS/film.json for every shot).

`film` writes the Director sequence (film.json) that cuts the master into the story's shots, in order.
`plan` writes the worker-only job plan: one preview per shot, the full master and a seek check across a cut. Every
command is text for an operator to run later; this script never submits, fetches or renders. With --revise only the
named shots get new previews, plus the master. `lock` pins one shot's project bytes in LOCKS.json. A locked shot never
changes in place: re-locking different bytes needs --reason and appends a revision. `resume` reads a fetched
runs.jsonl and prints the planned jobs that have not published yet, so an interrupted delivery restarts where it
stopped. `check` validates fetched evidence in SCRATCH/remote/master (receipt.json, frames.json, attempt.json) and
SCRATCH/delivery (captions, locks) against the story and release.json, then writes SCRATCH/report.json. `status`
lists every blocker; while any remain the film is not deliverable.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FPS, RATE, FRAMES = 24, 48000, 7200
STEP = RATE // FPS  # 2000 samples per frame
SAMPLES = FRAMES * STEP  # 14,400,000 per channel
WIDTH, HEIGHT = 1920, 1080
PREVIEW_WIDTH = 960
WORKER, PRIORITY, BACKEND = "worker-03", -10, "thorvg"
ID = re.compile(r"^[a-z][a-z0-9_]*$")
CAST = {"milo", "juniper"}
CREDITS_CUE = "credits_in"  # 1.5A: the credits shot runs [credits_in, frames)
AAC_PAD = 2048  # the AAC decode may run past the PCM by up to one or two priming frames (1.4E: +768)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, item):
    Path(path).write_text(json.dumps(item, indent=1) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------- story contract ----------

def story_problems(story):
    """Every way STORY breaks the shared contract or the delivery format. Empty means usable."""
    p = []
    for k, want in (("film_id", "paper_boat"), ("fps", FPS), ("frames", FRAMES), ("sample_rate", RATE)):
        if story.get(k) != want:
            p.append(f"story {k} is {story.get(k)!r}, delivery needs {want!r}")
    shots = story.get("shots") or []
    if not shots:
        p.append("story has no shots")
    at = 0
    for s in shots:
        if not ID.match(str(s.get("id", ""))):
            p.append(f"shot id {s.get('id')!r} is not lowercase snake_case")
        if s.get("start") != at:
            p.append(f"shot {s.get('id')} starts at {s.get('start')}, expected {at} (gap or overlap)")
        if not isinstance(s.get("end"), int) or s["end"] <= s.get("start", 0):
            p.append(f"shot {s.get('id')} has an empty or invalid range")
            break
        at = s["end"]
    if shots and at != FRAMES:
        p.append(f"shots end at {at}, not {FRAMES}")
    if len({s.get("id") for s in shots}) != len(shots):
        p.append("shot ids repeat")
    spans = [(x.get("start"), x.get("end")) for x in shots]
    for ln in story.get("lines") or []:
        if not any(isinstance(a, int) and a <= ln.get("start", -1) and ln.get("end", FRAMES + 1) <= b for a, b in spans):
            p.append(f"line {ln.get('id')} does not fall inside one shot")
        if ln.get("speaker") not in CAST:
            p.append(f"line {ln.get('id')} has speaker {ln.get('speaker')!r}")
        if not (0 <= ln.get("start", -1) < ln.get("end", -1) <= FRAMES):
            p.append(f"line {ln.get('id')} range is outside [0, {FRAMES})")
    for name, f in (story.get("cues") or {}).items():
        if not isinstance(f, int) or not 0 <= f < FRAMES:
            p.append(f"cue {name} at {f!r} is off the clock")
    cin = (story.get("cues") or {}).get(CREDITS_CUE)
    if cin is None:
        p.append(f"story has no {CREDITS_CUE} cue")
    elif not any(x.get("id") == "credits" and x.get("start") == cin and x.get("end") == FRAMES for x in shots):
        p.append(f"no credits shot runs [{CREDITS_CUE}={cin}, {FRAMES})")
    edge = cin if isinstance(cin, int) else FRAMES
    for kind, lo, hi in (("titles", 0, edge), ("credits", edge, FRAMES)):
        rows = story.get(kind) or []
        if not rows:
            p.append(f"story has no {kind}")
        for i, r in enumerate(rows):
            if not (lo <= r.get("start", -1) < r.get("end", -1) <= hi) or (i and r["start"] < rows[i - 1]["end"]):
                p.append(f"{kind} {r.get('id')} is outside [{lo}, {hi}) or overlaps the previous one")
    return p


def shots_of(story):
    return [(s["id"], s["start"], s["end"]) for s in story["shots"]]


def cuts_of(story):
    return [s["start"] for s in story["shots"][1:]]


# ---------- film ----------

def film(story, project="film.json"):
    """Director sequence over one baked project: one clip per story shot, hard cuts, incoming audio."""
    clips = []
    for i, (key, first, end) in enumerate(shots_of(story)):
        c = {"id": key, "project": project, "first": first, "end": end}
        if i:
            c.update(transition={"kind": "cut", "frames": 0, "audio": "incoming"}, continuity={"camera": "reset", "subjects": {}})
        clips.append(c)
    return {"sequence": 1, "clips": clips}


# ---------- plan ----------

def project_for(projects, shot):
    """The baked project for SHOT: its own file, else the whole-film project."""
    projects = Path(projects)
    own = projects / f"{shot}.json"
    return own if own.exists() else projects / "film.json"


def job(key, kind, path, frames, width, note):
    cmd = ["farmctl", "submit", kind, str(path), "--library", "$LIB", "--backend", BACKEND, "--worker", WORKER,
           "--backend-identity", "$THORVG", "--priority", str(PRIORITY), "--width", str(width)]
    if kind == "sequence" and not frames:
        cmd += ["--outputs", "stems"]
    if frames:
        cmd += ["--frames", f"{frames[0]}:{frames[1]}"]
    return dict(key=key, kind=kind, project=str(path), range=f"{frames[0]}:{frames[1]}" if frames else f"0:{FRAMES}",
                width=width, command=" ".join(cmd), fetch=f"farmctl fetch $JOB $SCRATCH/remote/{key}" + (" --stems" if kind == "sequence" and not frames else ""), note=note)


def plan(story, projects, revise=()):
    """Worker-only plan. Nothing here runs: the operator submits each command on the Farm, one job at a time."""
    bad = story_problems(story)
    if bad:
        raise ValueError("; ".join(bad))
    shots = shots_of(story)
    unknown = set(revise) - {k for k, _, _ in shots}
    if unknown:
        raise ValueError(f"unknown shots to revise: {sorted(unknown)}")
    jobs = []
    for key, a, b in shots:
        if revise and key not in revise:
            continue
        p = project_for(projects, key)
        jobs.append(job(f"preview_{key}", "preview", p, (a, b), PREVIEW_WIDTH,
                        "revision preview" if revise else "incremental preview; review, then lock the shot"))
    cut = cuts_of(story)[len(cuts_of(story)) // 2] if len(shots) > 1 else FRAMES // 2
    jobs.append(job("master", "sequence", Path(projects) / "sequence.json", None, WIDTH,
                    "full master from locked shots only, after every shot is locked"))
    jobs.append(job("seek", "sequence", Path(projects) / "sequence.json", (cut - 24, cut + 24), WIDTH,
                    f"seek across the cut at {cut}; must equal the master slice"))
    return dict(film_id=story["film_id"], worker=WORKER, backend=BACKEND, priority=PRIORITY, serial=True,
                revise=sorted(revise), jobs=jobs,
                recovery=["Interrupted submit or fetch: rerun the same command; transfers resume from their offsets.",
                          "Lost worker or lease: the Farm retries within --retries; do not resubmit a job that is still queued.",
                          "After any stop, run `delivery.py resume PLAN RUNS.jsonl` and submit only the jobs it lists.",
                          "A changed main fails the job; re-plan on the new main, never mix engine heads in one master."],
                preconditions=["farm idle", f"{WORKER} online advertising cartoon_{BACKEND}", "main unchanged since plan",
                               "free disk on the worker", "every master input shot locked in locks.json"])


# ---------- lock ----------

def lock(story, projects, locks_path, shot, reason=None):
    """Pin SHOT's project bytes. Locks are immutable: new bytes need a reason and become a numbered revision."""
    ranges = {k: (a, b) for k, a, b in shots_of(story)}
    if shot not in ranges:
        raise ValueError(f"unknown shot {shot}")
    locks_path = Path(locks_path)
    locks = read(locks_path) if locks_path.exists() else {"film_id": story["film_id"], "shots": {}}
    p = project_for(projects, shot)
    entry = dict(project=p.name, sha256=sha(p), range=list(ranges[shot]))
    history = locks["shots"].setdefault(shot, [])
    if history and history[-1]["sha256"] == entry["sha256"] and history[-1]["range"] == entry["range"]:
        print(f"{shot} already locked at revision {len(history)}")
        return locks
    if history and not reason:
        raise ValueError(f"{shot} is locked; give --reason to record a revision")
    entry.update(revision=len(history) + 1, reason=reason or "first lock")
    history.append(entry)
    write(locks_path, locks)
    print(f"locked {shot} revision {entry['revision']} {entry['sha256'][:12]}")
    return locks


def lock_problems(story, locks):
    p = []
    have = (locks or {}).get("shots", {})
    for key, a, b in shots_of(story):
        h = have.get(key)
        if not h:
            p.append(f"shot {key} is not locked")
        elif h[-1]["range"] != [a, b]:
            p.append(f"shot {key} lock range {h[-1]['range']} differs from story [{a}, {b}]")
    return p


# ---------- resume ----------

def resume(plan_item, runs_text):
    """Planned jobs without a published run, in plan order. The last published run of each key wins."""
    done = set()
    for line in runs_text.splitlines():
        if line.strip():
            r = json.loads(line)
            if r.get("state") == "published":
                done.add(r["key"])
    return [j for j in plan_item["jobs"] if j["key"] not in done]


# ---------- captions ----------

STAMP = re.compile(r"(\d\d):(\d\d):(\d\d)[,.](\d\d\d) --> (\d\d):(\d\d):(\d\d)[,.](\d\d\d)")


def parse_captions(text):
    """(start_s, end_s, text) rows from SRT or WebVTT."""
    rows = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = block.split("\n")
        for i, ln in enumerate(lines):
            m = STAMP.match(ln.strip())
            if m:
                g = [int(x) for x in m.groups()]
                rows.append((g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000,
                             "\n".join(lines[i + 1:]).strip()))
                break
    return rows


def caption_problems(story, rows, early=0.5):
    """Ordered, non-overlapping, on the clock, and every story line shown from its start (at most EARLY s before)."""
    p = []
    for i, (a, b, t) in enumerate(rows):
        if not (0 <= a < b <= FRAMES / FPS):
            p.append(f"caption {i + 1} [{a}, {b}) is off the {FRAMES / FPS:.0f} s clock")
        if i and a < rows[i - 1][1]:
            p.append(f"caption {i + 1} overlaps caption {i}")
        if not t:
            p.append(f"caption {i + 1} is empty")
    for ln in story.get("lines") or []:
        s0, s1 = ln["start"] / FPS, ln["end"] / FPS
        hit = [r for r in rows if ln["text"].strip() in r[2]]
        if not hit:
            p.append(f"line {ln['id']} has no caption")
        elif not any(s0 - early <= a <= s0 < b for a, b, _ in hit) or not any(b >= min(s0 + 1.0, s1) for _, b, _ in hit):
            p.append(f"line {ln['id']} caption does not start within {early} s before {s0:.3f} s or leaves too soon")
    return p


# ---------- release ----------

def release_problems(release, story):
    """Rights, privacy, credits and checklist items that are not yet done. Never fills anything in."""
    p = []
    for item in release.get("checklist", []):
        if item.get("state") != "done" or not item.get("evidence"):
            p.append(f"checklist {item['id']}: {item.get('state', 'open')}")
    for r in release.get("rights", []):
        if r.get("state") != "cleared" or not r.get("evidence"):
            p.append(f"rights {r['asset']}: {r.get('state', 'open')}")
    for c in release.get("cast_rights", []):
        if c.get("state") != "cleared" or not c.get("evidence"):
            p.append(f"cast rights {c['role']}: {c.get('state', 'open')}")
    for a in release.get("approvals", []):
        if a.get("state") != "approved" or not a.get("by"):
            p.append(f"approval {a['id']}: {a.get('state', 'open')}")
    priv = release.get("privacy", {})
    for k, v in priv.items():
        if v is not True:
            p.append(f"privacy {k}: not confirmed")
    credits = release.get("credits", {})
    start = (story.get("cues") or {}).get(credits.get("cue", CREDITS_CUE))
    if start is None:
        p.append(f"story has no '{credits.get('cue', CREDITS_CUE)}' cue for the credits")
    elif not 0 < start < FRAMES or FRAMES - start < credits.get("min_frames", 0):
        p.append(f"credits start at {start}, leaving under {credits.get('min_frames')} frames")
    on_screen = {c.get("id") for c in story.get("credits") or []}
    for cid in credits.get("story_ids", []):
        if cid not in on_screen:
            p.append(f"credit card {cid} is not in story credits")
    if not credits.get("entries"):
        p.append("credits list is empty")
    for e in credits.get("entries", []):
        if not e.get("name") or e["name"].startswith("TBD") or not e.get("consent"):
            p.append(f"credit {e.get('role')} has no confirmed, consented name")
    meta = release.get("package", {})
    for k, v in meta.items():
        if v in (None, "", "TBD") or (isinstance(v, str) and v.startswith("TBD")):
            p.append(f"package {k} is not filled in")
    return p


# ---------- check (fetched evidence only) ----------

def check(story, scratch, release):
    """Validate fetched master evidence. Writes SCRATCH/report.json; exits 1 on any failure or missing evidence."""
    scratch = Path(scratch)
    remote, mine = scratch / "remote" / "master", scratch / "delivery"
    checks = []

    def ok(name, cond, detail=None):
        checks.append(dict(check=name, ok=bool(cond), detail=detail))
        print("PASS" if cond else "FAIL", name, "" if detail is None else json.dumps(detail)[:300])

    sp = story_problems(story)
    ok("story contract: 24 fps, 7200 frames, 48 kHz, ordered contiguous shots on one clock", not sp, sp[:8])
    need = [remote / n for n in ("receipt.json", "frames.json", "attempt.json")]
    missing = [str(n) for n in need if not n.exists()]
    ok("evidence present: fetched master receipt, frames and attempt", not missing, missing)
    if not missing:
        rec, frames, att = (read(n) for n in need)
        dec, plan_ = rec.get("decoded", {}), rec.get("plan", {})
        video, audio = dec.get("video", []), dec.get("audio", [])
        ok(f"picture: {FRAMES} frames at {WIDTH}x{HEIGHT}, decoded without failures",
           len(frames) == FRAMES and video[1:4] == [WIDTH, HEIGHT, FRAMES] and not dec.get("failures")
           and plan_.get("frames") == [0, FRAMES] and plan_.get("settings", {}).get("width") == WIDTH
           and plan_.get("settings", {}).get("height") == HEIGHT, dict(frames=len(frames), video=video))
        ok(f"sound: {SAMPLES} samples per channel ({STEP} per frame), stereo 48 kHz in the decoded movie",
           rec.get("samples") == SAMPLES and plan_.get("samples_range") == [0, SAMPLES]
           and plan_.get("edit", {}).get("samples") == SAMPLES and audio[1:3] == [2, RATE]
           and 0 <= (audio[3] if len(audio) > 3 else -1) - SAMPLES < AAC_PAD, dict(samples=rec.get("samples"), audio=audio))
        ok("receipt hashes: frames.json and movie.mp4 match their receipt",
           sha(remote / "frames.json") == rec.get("frames_sha256")
           and (remote / "movie.mp4").exists() and sha(remote / "movie.mp4") == rec.get("mp4_sha256"))
        ok(f"worker: rendered on {WORKER} with {BACKEND}; the attempt and receipt name the same identity",
           att.get("worker") == WORKER and rec.get("cartoon_backend") == BACKEND
           and att.get("cartoon") == dict(backend=BACKEND, identity=rec.get("cartoon")),
           dict(worker=att.get("worker"), cartoon=att.get("cartoon"), engine=rec.get("engine", {}).get("head")))
        clips = plan_.get("edit", {}).get("clips") or []
        have = [[c.get("id"), c.get("start"), c.get("stop")] for c in clips]
        want = [[k, a, b] for k, a, b in shots_of(story)] if not sp else None
        ok("shot coverage: the master's clips are the story's shots, in order, timeline [0, 7200) exactly, each from "
           "its own absolute source frames",
           have == want and all(c.get("first") == c.get("start") and c.get("end") == c.get("stop") for c in clips)
           and all(rec.get("sources", {}).get(c["id"], {}).get("frames") == [c["start"], c["stop"]] for c in clips),
           dict(have=len(have), want=want and len(want), first_mismatch=next((h for h, w in zip(have, want or []) if h != w), None)))
        onsets = {o["instance"]: o for s in rec.get("sources", {}).values() for o in s.get("onsets", [])}
        late = []
        for ln in story.get("lines") or []:
            # Director names each dialogue instance line_<n>_<clip>; E/F use the story line id as the clip name.
            hit = [o for n, o in onsets.items() if n.endswith("_" + ln["id"])]
            if len(hit) != 1 or hit[0]["onset_sample"] != hit[0]["scheduled_sample"] \
                    or not ln["start"] * STEP <= hit[0]["onset_sample"] < ln["end"] * STEP:
                late.append(ln["id"])
        ok("A/V timing: every line has one onset, on its scheduled sample, inside its story range", not late, late[:8])
        seek = scratch / "remote" / "seek"
        if (seek / "frames.json").exists():
            sr = read(seek / "receipt.json")
            a, b = map(int, sr["plan"]["frames"])
            ok(f"seek [{a}, {b}) across a cut equals the master's frames, with its sample count",
               a < b and any(a < c < b for c in cuts_of(story)) and read(seek / "frames.json") == frames[a:b]
               and sr.get("samples") == (b - a) * STEP)
    caps = [mine / f"paper_boat.{x}" for x in ("srt", "vtt")]
    have = [c for c in caps if c.exists()]
    ok("captions present: SRT and WebVTT", len(have) == 2, [str(c) for c in caps if not c.exists()])
    if len(have) == 2:
        rows = [parse_captions(c.read_text(encoding="utf-8")) for c in caps]
        cp = caption_problems(story, rows[0])
        ok("captions: SRT and WebVTT agree, ordered, on the clock and timed to every line", rows[0] == rows[1] and not cp, cp[:8])
    locks = read(mine / "locks.json") if (mine / "locks.json").exists() else None
    lp = lock_problems(story, locks) if not sp else ["story unusable"]
    ok("locks: every shot is locked on the story's range", not lp, lp[:8])
    rp = release_problems(release, story)
    ok("credits, rights, privacy, approvals and release checklist complete", not rp, rp[:12])
    failures = sum(not c["ok"] for c in checks)
    write(scratch / "report.json", dict(film_id=story.get("film_id"), checks=checks, failures=failures,
                                        deliverable=failures == 0))
    print(f"{len(checks) - failures} passed, {failures} failed")
    return 1 if failures else 0


# ---------- status ----------

def status(story, release, report=None):
    """Blockers, in order. The film is deliverable only when this list is empty and a passing report exists."""
    blockers = [f"story: {p}" for p in story_problems(story)]
    blockers += [f"release: {p}" for p in release_problems(release, story)]
    if report is None or not Path(report).exists():
        blockers.append("evidence: no fetched master report (run the plan on the Farm, fetch, then `check`)")
    elif not read(report).get("deliverable"):
        blockers.append(f"evidence: {read(report)['failures']} failing checks in {report}")
    return blockers


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["film", "plan", "lock", "resume", "check", "status"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--revise", nargs="*", default=[])
    ap.add_argument("--reason")
    ap.add_argument("--release", default=str(HERE / "release.json"))
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    try:
        if a.command == "film":
            story, out = a.args
            write(out, film(read(story)))
        elif a.command == "plan":
            story, projects, out = a.args
            write(out, plan(read(story), projects, a.revise))
            print(f"plan written to {out}; nothing submitted")
        elif a.command == "lock":
            story, projects, locks, shot = a.args
            lock(read(story), projects, locks, shot, a.reason)
        elif a.command == "resume":
            p, runs = a.args
            for j in resume(read(p), Path(runs).read_text(encoding="utf-8")):
                print(j["key"], j["command"])
        elif a.command == "check":
            story, scratch = a.args
            return check(read(story), scratch, read(a.release))
        else:
            (story,) = a.args
            blockers = status(read(story), read(a.release), a.report)
            print("BLOCKED" if blockers else "READY FOR REVIEW", *blockers, sep="\n  ")
            return 1 if blockers else 0
    except (ValueError, KeyError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
