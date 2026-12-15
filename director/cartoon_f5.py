"""F5 · matched Godot and ThorVG trials of The Biscuit on one farm worker.

`variants` writes edited copies of examples/biscuit/speech.json, `run` submits them one at a time through the
farm CLI and fetches each result, and `report` compares the fetched receipts. Nothing here renders: every
picture comes from the worker. A per-trial title is the only difference between trials. It is not drawn, but
it enters picture.json, so each trial gets cold picture keys without deleting any cache. The score key holds
only the sound plan, so a score made earlier stays cached; timing.json says which.
"""

import argparse
import copy
import hashlib
import io
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

from . import cartoon, cartoon_perform
from .revision import digest

FRAMES = 360
SHOTS = {"wide": (0, 96), "medium": (96, 192), "close": (192, 264), "reply": (264, 360)}
BACKENDS = ("godot", "thorvg")
# Each edit and the range a creator would preview after making it. Cues named by `after` are linked.
EDITS = {"base": (0, FRAMES), "spot+12": SHOTS["wide"], "mum+12": SHOTS["close"],
         "reply+12": SHOTS["reply"], "voice": SHOTS["reply"], "camera": SHOTS["close"]}
SEEKS = [(192, 264), (300, 360), (0, 130), (264, 300), (130, 192)]  # fresh processes, mid-action starts
PRIORITY = "-10"


def edited(project, edit, title, library):
    """The project with one edit and a nonvisual title. Only the voice swap changes the Library lock."""
    p = copy.deepcopy(project)
    p["title"] = title
    if edit.endswith("+12"):
        cue = {"spot": "spot", "mum": "mum_calls", "reply": "reply"}[edit[:-3]]
        p["cues"][cue] += 12
    elif edit == "voice":  # an equal-length replacement take with its own Rhubarb cues
        old, new = "dialogue/milo_reply_01@2", "dialogue/milo_reply_01@3"
        assert p["refs"]["milo_reply_01"] == old
        p["refs"]["milo_reply_01"] = new
        files = {k: v for k, v in p["library"]["files"].items() if not k.startswith("dialogue/milo_reply_01/")}
        for name in ("3.json", "3.wav"):
            rel = "dialogue/milo_reply_01/" + name
            files[rel] = hashlib.sha256((Path(library) / rel).read_bytes()).hexdigest()
        p["library"] = dict(cartoon_lock=1, files=dict(sorted(files.items())), digest=digest(files))
    elif edit == "camera":  # the close-up only: wider and lower, no timing change
        key = next(c for c in p["camera"] if c["at"] == "cut_close")
        key["zoom"], key["center"] = 2.6, [570, 340]
    else:
        assert edit == "base", edit
    return p


def poses(library, project):
    """Renderer-neutral state of every frame: draw list, owners and camera. No pixels."""
    picture = cartoon.prepare(Path(library), project, 960, 540)["picture"]
    # Drop the frame number, so a held frame compares equal to the one before it.
    return [json.dumps({k: v for k, v in cartoon.evaluate(picture, f).items() if k != "frame"}, sort_keys=True)
            for f in range(FRAMES)]


def predicted(library, base, project):
    """Absolute frames whose evaluated state differs from the base project."""
    a, b = poses(library, base), poses(library, project)
    return [f for f in range(FRAMES) if a[f] != b[f]]


def variants(source, library, out, titles, suffix="", perform=False):
    """Write film.json and speech.json for each title and edit, and the frames each edit should change.

    With perform, the source is performance.json: each edit is made to its high-level actions and cues, then
    Godot solves the edited performance again (director.cartoon_perform) before anything is compared.
    """
    base = json.loads((Path(source) / ("performance.json" if perform else "speech.json")).read_text())
    film = (Path(source) / "speech-film.json").read_text()
    solve = (lambda p: cartoon_perform.bake(Path(library), p)[0]) if perform else (lambda p: p)
    changes = {}
    for title in titles:
        for edit in EDITS:
            d = Path(out) / slug(title) / edit
            d.mkdir(parents=True, exist_ok=True)
            p = solve(edited(base, edit, title + suffix, library))
            cartoon.prepare(Path(library), p, 960, 540)  # refuses an invalid edit before anything is submitted
            (d / "speech.json").write_text(json.dumps(p, indent=1) + "\n")
            (d / "film.json").write_text(film)
    solved = solve(base)
    for edit in EDITS:
        changes[edit] = predicted(library, solved, solve(edited(base, edit, base["title"], library)))
    return changes


def slug(title):
    return title.lower().replace(" ", "-")


def plan(trials=3):
    """Every job in submission order. Trials alternate which backend goes first; jobs alternate within a trial."""
    jobs = []

    def add(**job):
        job["key"] = "-".join(str(job[k]) for k in ("group", "backend", "edit")) + (
            f"-{job['first']}-{job['end']}" if job["group"] == "seek" else "") + job.pop("suffix", "")
        jobs.append(job)

    for t in range(1, trials + 1):
        order = BACKENDS if t % 2 else BACKENDS[::-1]
        title = f"F5 trial {t}"
        steps = [("cold", "base", (0, FRAMES), 960), ("warm", "base", (0, FRAMES), 960)]
        steps += [("revise", e, EDITS[e], 960) for e in EDITS if e != "base"]
        steps += [("hd", "base", SHOTS["close"], 1920)]
        for kind, edit, (a, e), width in steps:
            for b in order:
                add(group=f"t{t}", kind=kind, backend=b, edit=edit, title=title, first=a, end=e, width=width,
                    suffix="-warm" if kind == "warm" else "-1080p" if kind == "hd" else "")
    for b in BACKENDS:
        for a, e in SEEKS:
            add(group="seek", kind="seek", backend=b, edit="base", title="F5 seeks", first=a, end=e, width=960)
    for b in BACKENDS:
        for edit in EDITS:  # fresh full exports; the score stems come back once, from Godot
            add(group="full", kind="full", backend=b, edit=edit, title="F5 full", first=0, end=FRAMES, width=960,
                stems=b == "godot")
    for b in BACKENDS:
        add(group="resume", kind="interrupt", backend=b, edit="base", title="F5 resume", first=0, end=FRAMES,
            width=960, suffix="-interrupted")
        add(group="resume", kind="resume", backend=b, edit="base", title="F5 resume", first=0, end=FRAMES,
            width=960)
    for b in BACKENDS:  # Milo speaks only in the reply shot, so lip closures need it at 1080p too
        add(group="hd", kind="hd-reply", backend=b, edit="base", title="F5 full", first=264, end=FRAMES, width=1920)
    return jobs


class Farm:
    def __init__(self, release, library, variants_dir, out):
        self.release, self.library = Path(release).resolve(), Path(library).resolve()
        self.variants, self.out = Path(variants_dir).resolve(), Path(out).resolve()

    def cli(self, *args, check=True):
        return subprocess.run([str(self.release / "farm/.venv/bin/python"), "-B", "-m", "farm", *args],
                              cwd=self.release, capture_output=True, text=True, check=check)

    def status(self, job):
        return json.loads(self.cli("status", job).stdout)

    def identities(self):
        workers = json.loads(self.cli("workers", "--json").stdout)
        w = next(w for w in workers if w["name"] == "worker-03")
        assert w["state"] == "online", w["state"]
        return {b: w["report"]["tools"]["cartoon_" + b] for b in BACKENDS} | {
            "worker_revision": w["report"]["tools"]["worker_revision"]}

    def run(self, jobs, interrupt_after=8.0, poll=0.25, expected_pins=None):
        log = self.out / "runs.jsonl"
        done = {json.loads(line)["key"] for line in log.read_text().splitlines()} if log.exists() else set()
        pins = self.identities()
        if (expected_pins is not None and pins != expected_pins) or (done and read(self.out / "tools.json") != pins):
            raise ValueError("Worker or renderer identity changed. Start a new evidence directory.")
        (self.out / "tools.json").write_text(json.dumps(pins, indent=1) + "\n")
        for job in jobs:
            if job["key"] in done:
                continue
            film = self.variants / slug(job["title"]) / job["edit"] / "film.json"
            args = ["submit", "sequence", str(film), "--library", str(self.library), "--worker", "worker-03",
                    "--backend", job["backend"], "--backend-identity", pins[job["backend"]],
                    "--priority", PRIORITY, "--frames", f"{job['first']}:{job['end']}"]
            args += ["--width", str(job["width"])] if job["width"] != 960 else []
            args += ["--outputs", "stems"] if job.get("stems") else []
            t0 = time.time()
            p = self.cli(*args)
            t1 = time.time()
            jid = p.stdout.strip().splitlines()[-1]
            record = dict(job, id=jid, submit_s=t1 - t0, submit_transfer=last_json(p.stderr), pins=pins)
            cancelled_at = None
            while True:
                s = self.status(jid)
                if s["state"] in ("published", "failed", "cancelled"):
                    break
                if job["kind"] == "interrupt" and s["attempts"] and s["attempts"][-1].get("started") and \
                        time.time() - s["attempts"][-1]["started"] >= interrupt_after and cancelled_at is None:
                    self.cli("cancel", jid)
                    cancelled_at = time.time()
                time.sleep(poll)
            t2 = time.time()
            record.update(state=s["state"], wait_s=t2 - t1, cancelled_at=cancelled_at)
            (self.out / (job["key"] + ".state")).write_text(json.dumps(s, indent=1) + "\n")
            if s["state"] == "published":
                p = self.cli("fetch", jid, str(self.out / job["key"]), *(["--stems"] if job.get("stems") else []))
                record.update(fetch_s=time.time() - t2, fetch_transfer=last_json(p.stderr), total_s=time.time() - t0)
            with log.open("a") as f:
                f.write(json.dumps(record) + "\n")
            print(job["key"], s["state"], round(time.time() - t0, 2), flush=True)
            if s["state"] != "published" and job["kind"] != "interrupt":
                sys.exit(f"{job['key']} {s['state']}: {s.get('error')}")


def recovery_plan():
    """A longer ThorVG run gives the worker time to observe cancellation between shots."""
    return [dict(key=k, kind=k, group="recovery", backend="thorvg", edit="base",
                 title="F5 ThorVG " + ("independent" if k == "control" else "recovery") + " 1440",
                 first=0, end=FRAMES, width=2560) for k in ("interrupt", "resume", "control")]


def engine(out, pins):
    """The engine head every receipt must carry: engine.json when the run pinned one, else the worker revision."""
    path = Path(out) / "engine.json"
    return read(path)["head"] if path.is_file() else pins["worker_revision"]


def recovery_inputs(out, submitted=False):
    """Match the recovery performances to the actual baseline. Only the nondrawn title may differ."""
    def inputs(folder, state=None):
        film = (folder / "film.json").read_bytes()
        project = (folder / "speech.json").read_bytes()
        if state is not None:
            files = read(state)["spec"]["files"]
            for name, data in (("film.json", film), ("speech.json", project)):
                if hashlib.sha256(data).hexdigest() != files["project/" + name]:
                    raise ValueError(f"{state.name}: {name} differs from the submitted file")
        data = json.loads(project)
        data.pop("title", None)
        return film, data

    base = inputs(out / "variants" / slug("F5 full") / "base", out / "full-thorvg-base.state")
    root = out / "recovery"
    for job in recovery_plan():
        state = root / (job["key"] + ".state") if submitted else None
        if inputs(root / slug(job["title"]) / "base", state) != base:
            raise ValueError("recovery must use the same film and performance as the main trials; check --perform")


def recovered(out, pins, head=None):
    """Check the cancelled attempt, partial cache reuse and an independent cold export."""
    head = head or pins["worker_revision"]
    stopped, retry, fresh = (read(out / f"{j['key']}.state") for j in recovery_plan())
    if not (read(out / "tools.json") == pins and stopped["state"] == "cancelled"
            and stopped["worker"] == "worker-03" and retry["spec"] != fresh["spec"]
            and stopped["result"] is None and stopped["spec"] == retry["spec"]
            and len({s["id"] for s in (stopped, retry, fresh)}) == 3):
        return False
    results = []
    for key, state in (("resume", retry), ("control", fresh)):
        d = out / key
        rec, attempt = read(d / "receipt.json"), read(d / "attempt.json")
        hits = sum(s["reused_frames"] for s in read(d / "timing.json")["shots"].values())
        frames = read(d / "frames.json")
        if not (state["state"] == "published" and state["id"] == attempt["job"]
                and state["worker"] == attempt["worker"] == "worker-03"
                and attempt["cartoon"] == dict(backend="thorvg", identity=pins["thorvg"])
                and rec["cartoon_backend"] == "thorvg" and rec["cartoon"] == pins["thorvg"]
                and rec["engine"]["head"] == head and not rec["decoded"]["failures"]
                and rec["decoded"]["video"][1:4] == [2560, 1440, FRAMES] and len(frames) == FRAMES
                and hashlib.sha256((d / "frames.json").read_bytes()).hexdigest() == rec["frames_sha256"]
                and hashlib.sha256((d / "movie.mp4").read_bytes()).hexdigest() == rec["mp4_sha256"]
                and (0 < hits < FRAMES if key == "resume" else hits == 0)):
            return False
        results.append((frames, rec["rgba_sha256"], rec["range_pcm_sha256"], rec["mp4_sha256"]))
    return results[0] == results[1]


def last_json(text):
    for line in reversed(text.splitlines()):
        if line.startswith("{"):
            return json.loads(line)


def read(path):
    return json.loads(Path(path).read_text())


def summary(values):
    values = sorted(values)
    return dict(n=len(values), median=round(statistics.median(values), 3), min=round(values[0], 3),
                max=round(values[-1], 3)) if values else None


def measure(out, run):
    """Phase times of one fetched job. Coordinator times use its clock; timing.json is the worker's Director."""
    d, s = Path(out) / run["key"], read(Path(out) / (run["key"] + ".state"))
    attempt, timing = read(d / "attempt.json"), read(d / "timing.json")
    a = s["attempts"][-1]
    shots = timing["shots"]
    return dict(
        submit_s=run["submit_s"], fetch_s=run["fetch_s"], creator_wait_s=run["total_s"],
        queue_s=a["started"] - s["submitted"], attempt_s=a["ended"] - a["started"],
        worker_inputs_s=attempt["seconds"]["inputs"], worker_render_s=attempt["seconds"]["render"],
        director_s=timing["total"],
        pictures_s=sum(v.get("render_and_hash", 0) for v in shots.values()),
        score_s=sum(v.get("score", 0) for v in shots.values()),
        conversion_s=timing.get("assemble_and_mux", 0) + timing.get("compose", 0),
        verify_s=timing.get("verify", 0),
        reused_frames=sum(v.get("reused_frames", 0) for v in shots.values()),
        score_cache=sorted({v.get("score_cache") for v in shots.values()} - {None}),
        bytes_up=run["submit_transfer"]["transfer"]["bytes"], bytes_down=run["fetch_transfer"]["transfer"]["bytes"],
        inputs_downloaded=attempt["inputs"]["bytes"])


def reference_pcm(out, edit):
    """Recover the 24-bit reference in memory from the returned full-length bus, without resynthesizing audio.

    This fixture uses four aligned hard cuts of one performance. Confirm that every shot carries the
    same bus, then bind the quantization to the full movie receipt before comparing any slices.
    """
    import numpy as np
    import soundfile as sf
    from resonance.master import master

    root = Path(out) / f"full-godot-{edit}"
    paths = [root / "stems" / f"shot-{i:04d}" / "stem-bus-float64.wav" for i in range(len(SHOTS))]
    bus, rate = sf.read(paths[0])
    if rate != 48000 or bus.shape != (FRAMES * 2000, 2):
        raise ValueError(f"{edit}: expected a full 48 kHz stereo bus")
    for path in paths[1:]:
        other, sr = sf.read(path)
        if sr != rate or not np.array_equal(other, bus):
            raise ValueError(f"{edit}: source buses differ")
    raw = io.BytesIO()
    sf.write(raw, master(bus, rate), rate, format="RAW", subtype="PCM_24", endian="LITTLE")
    data = raw.getvalue()
    if hashlib.sha256(data).hexdigest() != read(root / "receipt.json")["range_pcm_sha256"]:
        raise ValueError(f"{edit}: bus does not reproduce full PCM")
    return data


def report(out, changes, library):
    """Check every claim F5 needs against the fetched receipts and summarize the timings."""
    out = Path(out)
    runs = {r["key"]: r for r in map(json.loads, (out / "runs.jsonl").read_text().splitlines())}
    pins = read(out / "tools.json")
    head = engine(out, pins)
    checks, failures, gaps = {}, [], []

    def check(name, ok, detail=None):
        checks[name] = dict(ok=bool(ok), **({"detail": detail} if detail is not None else {}))
        if not ok:
            failures.append(name)

    def frames(key):
        return read(out / key / "frames.json")

    def receipt(key):
        return read(out / key / "receipt.json")

    jobs = {}
    for key, r in runs.items():
        if r["kind"] == "interrupt" and r["state"] == "cancelled":
            continue
        s, a = read(out / (key + ".state")), read(out / key / "attempt.json")
        rec = receipt(key)
        ok = (s["id"] == a["job"] == r["id"] and s["state"] == r["state"] == "published"
              and rec["plan"]["frames"] == [r["first"], r["end"]]
              and rec["plan"]["samples_range"] == [r["first"] * 2000, r["end"] * 2000]
              and hashlib.sha256((out / key / "frames.json").read_bytes()).hexdigest() == rec["frames_sha256"]
              and s["worker"] == a["worker"] == "worker-03" and len(s["attempts"]) == 1
              and a["cartoon"] == dict(backend=r["backend"], identity=pins[r["backend"]])
              and rec["cartoon_backend"] == r["backend"] and rec["cartoon"] == pins[r["backend"]]
              and rec["engine"]["head"] == head and not rec["decoded"]["failures"]
              and len(frames(key)) == r["end"] - r["first"] and rec["plan"]["settings"]["width"] == r["width"])
        check(f"job {key}: published on worker-03 with the pinned identity", ok)
        jobs[key] = dict(id=r["id"], backend=r["backend"], kind=r["kind"], edit=r["edit"], frames=[r["first"], r["end"]],
                         width=r["width"], **measure(out, r))

    def same_frames(keys, name):
        ref = frames(keys[0])
        check(name, all(frames(k) == ref for k in keys[1:]), keys)

    trials = sorted({r["group"] for r in runs.values() if r["group"].startswith("t")})
    for b in BACKENDS:
        cold = [f"{t}-{b}-base" for t in trials]
        for k in cold + [f"full-{b}-base"] + [f"seek-{b}-base-{a}-{e}" for a, e in SEEKS]:
            check(f"{k}: every picture frame rendered cold (0 cache hits)", jobs[k]["reused_frames"] == 0)
        for t in trials:
            check(f"{t}-{b}-base-warm: all 360 frames from the picture cache", jobs[f"{t}-{b}-base-warm"]["reused_frames"] == FRAMES)
        same_frames(cold + [f"{t}-{b}-base-warm" for t in trials] + [f"full-{b}-base", f"resume-{b}-base"],
                    f"{b}: cold trials, warm repeats, a fresh full export and the resumed job share raw frame hashes")
        full = frames(cold[0])
        seeks = [None] * FRAMES
        for a, e in SEEKS:
            seeks[a:e] = frames(f"seek-{b}-base-{a}-{e}")
        check(f"{b}: shuffled fresh-process seeks, including [192, 264), equal the full export", seeks == full)
        same_frames([f"{t}-{b}-base-1080p" for t in trials], f"{b}: 1080p close-up repeats exactly")
        interrupted = runs[f"resume-{b}-base-interrupted"]
        resumed = jobs[f"resume-{b}-base"]["reused_frames"]
        if b == "thorvg" and (out / "recovery").is_dir():
            root = out / "recovery"
            recovery_inputs(out, submitted=True)
            check("thorvg: 1440p partial recovery equals an independent cold film",
                  recovered(root, pins, head) and read(root / "resume/receipt.json")["range_pcm_sha256"]
                  == receipt("full-thorvg-base")["range_pcm_sha256"],
                  dict(reused=sum(s["reused_frames"] for s in read(root / "resume/timing.json")["shots"].values())))
        elif interrupted["state"] == "published":  # finished before the worker saw the cancel (up to ~10 s)
            gaps.append(f"{b}: resume not exercised; the job published before the cancel reached the worker")
        else:
            check(f"{b}: a cancelled job leaves verified frames that a resubmission reuses",
                  interrupted["state"] == "cancelled" and 0 < resumed < FRAMES,
                  dict(cancelled=interrupted["state"], reused=resumed))
        for edit, (a, e) in EDITS.items():
            if edit == "base":
                continue
            edit_full = frames(f"full-{b}-{edit}")
            same_frames([f"{t}-{b}-{edit}" for t in trials], f"{b} {edit}: revised range repeats in every trial")
            check(f"{b} {edit}: revised range [{a}, {e}) equals the same slice of a fresh full export",
                  frames(f"{trials[0]}-{b}-{edit}") == edit_full[a:e])
            diff = [f for f in range(FRAMES) if edit_full[f] != full[f]]
            check(f"{b} {edit}: pictures change exactly on the frames the poses predict", diff == changes[edit],
                  dict(changed=span(diff), predicted=span(changes[edit])))
    # Outline shimmer: a frame whose evaluated state equals the previous one must repeat its raw pixels exactly.
    state = poses(library, read(Path(out) / "variants" / slug("F5 full") / "base" / "speech.json"))
    held = [f for f in range(1, FRAMES) if state[f] == state[f - 1]]
    for b in BACKENDS:
        for key, a in [(f"{trials[0]}-{b}-base", 0), (f"{trials[0]}-{b}-base-1080p", 192), (f"hd-{b}-base", 264)]:
            h = frames(key)
            n = a + len(h)
            bad = [f for f in held if a < f < n and h[f - a] != h[f - a - 1]]
            check(f"{key}: every held frame repeats its pixels (no shimmer)", not bad,
                  dict(held=sum(a < f < n for f in held), moved=span(bad)))
    for edit in EDITS:  # renderer-neutral timing: both backends change the same frames
        g, t = (frames(f"full-{b}-{edit}") for b in BACKENDS)
        gb, tb = (frames(f"full-{b}-base") for b in BACKENDS)
        check(f"{edit}: Godot and ThorVG change the same frames",
              [f for f in range(FRAMES) if g[f] != gb[f]] == [f for f in range(FRAMES) if t[f] != tb[f]])

    # Sound. Score stems come from whole-film receipts; range PCM from each job.
    def stems(key):
        return receipt(key)["sources"]["wide"]["stems"]

    for b in BACKENDS:
        base = stems(f"full-{b}-base")
        for edit, moved in {"spot+12": set(), "camera": set(), "mum+12": {"dialogue"}, "reply+12": {"dialogue"},
                            "voice": {"dialogue"}}.items():
            s = stems(f"full-{b}-{edit}")
            check(f"{b} {edit}: only these stems change: {sorted(moved) or 'none'}",
                  {k for k in base if base[k] != s[k]} == moved)
        same = {receipt(f"full-{b}-{e}")["range_pcm_sha256"] for e in ("base", "spot+12", "camera")}
        check(f"{b}: picture-only edits keep the full film's PCM", len(same) == 1)
        close = {receipt(k)["range_pcm_sha256"] for k in [f"seek-{b}-base-192-264", *(f"{t}-{b}-camera" for t in trials),
                                                         *(f"{t}-{b}-base-1080p" for t in trials)]}
        check(f"{b}: camera-only edit and 1080p keep the close-up's range PCM", len(close) == 1)
    check("both backends mix identical film PCM",
          len({receipt(f"full-{b}-base")["range_pcm_sha256"] for b in BACKENDS}) == 1)

    for edit in EDITS:
        pcm = reference_pcm(out, edit)
        for key, job in jobs.items():
            if job["edit"] != edit:
                continue
            first, end = job["frames"]
            # Each frame covers 2,000 samples per channel, three bytes per sample, stereo.
            block = pcm[first * 12000:end * 12000]
            check(f"{key}: PCM equals the full film slice",
                  len(block) == (end - first) * 12000 and
                  hashlib.sha256(block).hexdigest() == receipt(key)["range_pcm_sha256"])

    timings = {}
    for b in BACKENDS:
        for kind, edit in [("cold", "base"), ("warm", "base"), *(("revise", e) for e in EDITS if e != "base"),
                           ("hd", "base"), ("hd-reply", "base"), ("seek", "base"), ("full", "base"), ("resume", "base")]:
            rows = [j for j in jobs.values() if j["backend"] == b and j["kind"] == kind and j["edit"] == edit]
            if rows:
                timings[f"{b} {kind} {edit}"] = {m: summary([j[m] for j in rows]) for m in (
                    "creator_wait_s", "queue_s", "attempt_s", "worker_render_s", "director_s", "pictures_s",
                    "score_s", "conversion_s", "submit_s", "fetch_s")} | dict(
                    score_cache=sorted({c for j in rows for c in j["score_cache"]}),
                    reused_frames=sorted({j["reused_frames"] for j in rows}))
    mouth = {f: next(l["drawing"] for l in json.loads(state[f])["layers"] if l["id"] == "milo/mouth")
             for f in range(SHOTS["reply"][0], FRAMES)}
    result = dict(revision=pins["worker_revision"], engine=head, worker="worker-03", identities=pins, predicted=changes,
                  closed_mouth=[f for f, d in mouth.items() if d.endswith("/mouth_a")], mouth=mouth,
                  failures=failures, gaps=gaps, checks=checks, timings=timings, jobs=jobs)
    (out / "report.json").write_text(json.dumps(result, indent=1) + "\n")
    return result


def sheet(movie, first, frames, png, columns=6, width=480):
    """Decode chosen absolute frames of a fetched movie into one contact sheet, in the order given. Decoding only."""
    pick = "+".join(f"eq(n\\,{f - first})" for f in frames)
    rows = -(-len(frames) // columns)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(movie), "-vf",
                    f"select='{pick}',scale={width}:-2,tile={columns}x{rows}", "-frames:v", "1", "-fps_mode", "vfr", str(png)],
                   check=True)


def span(frames):
    """Compact runs, e.g. [[207, 264]] for frames 207..263."""
    runs = []
    for f in frames:
        if runs and runs[-1][1] == f:
            runs[-1][1] = f + 1
        else:
            runs.append([f, f + 1])
    return runs


def main(argv=None):
    ap = argparse.ArgumentParser(prog="director.cartoon_f5")
    ap.add_argument("command", choices=["variants", "plan", "run", "recovery", "report"])
    ap.add_argument("--source", default="examples/biscuit", help="folder with speech.json and speech-film.json")
    ap.add_argument("--library", required=True, help="materialized Biscuit Library, WAVs included")
    ap.add_argument("--out", required=True, help="evidence folder")
    ap.add_argument("--release", help="folder holding farm/.venv for the farm CLI")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--perform", action="store_true", help="variants from performance.json, each re-solved by Godot")
    ap.add_argument("--engine", help="full engine commit every receipt must report, when the worker renders a "
                                     "refreshed checkout rather than its advertised worker_revision")
    a = ap.parse_args(argv)
    out = Path(a.out)
    jobs = plan(a.trials)
    if a.command == "variants":
        titles = sorted({j["title"] for j in jobs})
        if (out / "runs.jsonl").exists():
            ap.error("use run to resume, or a fresh directory for new variants")
        changes = variants(a.source, a.library, out / "variants", titles, suffix=f" {time.time_ns()}",
                           perform=a.perform)
        (out / "predicted.json").write_text(json.dumps(changes) + "\n")
        print({k: span(v) for k, v in changes.items()})
    elif a.command == "plan":
        for j in jobs:
            print(j["key"], j["first"], j["end"], j["width"])
    elif a.command in ("run", "recovery"):
        if not a.release:
            ap.error("Farm jobs need --release")
        if a.engine:
            pinned = out / "engine.json"
            if pinned.is_file() and read(pinned)["head"] != a.engine:
                ap.error("this evidence folder pins another engine; start a new one")
            pinned.write_text(json.dumps(dict(head=a.engine)) + "\n")
        if a.command == "run":
            Farm(a.release, a.library, out / "variants", out).run(jobs)
        else:
            if not (out / "tools.json").is_file():
                ap.error("run the main trials before recovery")
            pins = read(out / "tools.json")
            root = out / "recovery"
            jobs = recovery_plan()
            if not (root / "runs.jsonl").exists():
                variants(a.source, a.library, root, {j["title"] for j in jobs}, suffix=f" {time.time_ns()}",
                         perform=a.perform)
            recovery_inputs(out)
            Farm(a.release, a.library, root, root).run(jobs, interrupt_after=5.0, expected_pins=pins)
            recovery_inputs(out, submitted=True)
            if not recovered(root, pins, engine(out, pins)):
                sys.exit("ThorVG partial recovery not verified")
    else:
        r = report(out, read(out / "predicted.json"), a.library)
        print(json.dumps(dict(failures=r["failures"], gaps=r["gaps"], checks=len(r["checks"])), indent=1))
        sys.exit(1 if r["failures"] else 0)


if __name__ == "__main__":
    main()
