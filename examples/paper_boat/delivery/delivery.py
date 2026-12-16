"""Deliver "The Paper Boat" (1.5G): preflight, plan worker jobs, lock shots, recover, check evidence, report status.

    python -B examples/paper_boat/delivery/delivery.py preflight STORY STAGE [--voices D_RESULT] [--film film.json]
    python -B examples/paper_boat/delivery/delivery.py plan STORY STAGE OUT.json --engine SHA [--thorvg ID]
                                    [--width 1920] [--budget-gb 20] [--revise SHOT ...] [--film film.json]
    python -B examples/paper_boat/delivery/delivery.py lock STORY STAGE LOCKS.json SHOT [--reason TEXT]
    python -B examples/paper_boat/delivery/delivery.py resume PLAN.json STAGE REMOTE
    python -B examples/paper_boat/delivery/delivery.py check STORY STAGE SCRATCH --plan PLAN.json [--voices D_RESULT]
    python -B examples/paper_boat/delivery/delivery.py status STORY STAGE [--voices D_RESULT] [--report SCRATCH/report.json]

STORY is examples/paper_boat/story/story.json (1.5A, story/README.md). One absolute zero-based frame clock at 24 fps;
7200 frames; 48 kHz stereo at 2000 samples per frame; every range is half-open [start, end). The credits shot runs
[credits_in, 7200).

STAGE is a post stage (1.5F assemble.py): STAGE/library (the pinned Library), STAGE/projects/<shot>.json (one locked,
baked F0 project per story shot, each carrying the identical full-length score), STAGE/projects/film.json (the
Director sequence) and STAGE/delivery/paper_boat.{srt,vtt}. E's stage uses sequence.json: pass --film sequence.json.

The Farm ships a job as a map of input paths to SHA-256 (farm.json `files`): project/<name> for the sequence and every
clip project, and library/<path> for every file their locks pin. `inputs` rebuilds exactly that map from STAGE, so a
plan, a lock and a fetched result all bind to the same bytes, plus the engine head, the ThorVG identity, the operation,
the range and the width. Fetched evidence that differs in any of them is stale and fails.

`preflight` checks the stage as data. `plan` writes the worker-only job plan: shot previews, the master (one job, or
cut-aligned range parts when the raw frames would not fit the worker budget), a seek across a cut, and one stems job.
It prints commands; it never submits, fetches or renders. `lock` pins a shot's project and inputs; a lock never
changes in place. `resume` lists the planned jobs whose fetched evidence is missing or stale. `check` validates fetched
evidence in SCRATCH/remote/<job key>/ and writes SCRATCH/report.json. `status` lists every blocker.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
FPS, RATE, FRAMES = 24, 48000, 7200
STEP = RATE // FPS  # 2000 samples per frame
SAMPLES = FRAMES * STEP  # 14,400,000 per channel
WIDTH, HEIGHT = 1920, 1080
PREVIEW_WIDTH = 960
WORKER, PRIORITY, BACKEND = "worker-03", -10, "thorvg"
ID = re.compile(r"^[a-z][a-z0-9_]*$")
CAST = {"milo", "juniper"}
CREDITS_CUE = "credits_in"
AAC_PAD = 2048  # the decoded AAC runs past the PCM by its priming frames: +768 (1.4E), +512 (1.5E), +416 (1.4E seek)
STEMS = ("bus", "music", "dialogue", "effects", "ambience")
STEM_BYTES = SAMPLES * 2 * 8  # one five-minute stereo float64 stem: 230.4 MB (upper bound per stem)
MOVIE_BYTES_PER_PIXEL_FRAME = 16884326 / (960 * 540 * 7200)  # measured: 1.5E silent 960 master, 16.9 MB
CLIP_KEYS = {"id", "project", "first", "end", "transition", "continuity"}
SCORE_KEYS = ("fps", "sample_rate", "duration_s", "time_unit", "dialogue", "sounds", "mouth_overrides")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, item):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(item, indent=1) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(item):
    return hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()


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


# ---------- stage ----------

def film(story, project=None):
    """The expected Director sequence: one clip per story shot from its own project (or one shared PROJECT), hard
    cuts, incoming audio, camera reset. The same shape 1.5E and 1.5F write."""
    clips = []
    for i, (key, first, end) in enumerate(shots_of(story)):
        c = {"id": key, "project": project or f"{key}.json", "first": first, "end": end}
        if i:
            c.update(transition={"kind": "cut", "frames": 0, "audio": "incoming"}, continuity={"camera": "reset", "subjects": {}})
        clips.append(c)
    return {"sequence": 1, "clips": clips}


def film_problems(story, stage, name="film.json"):
    """film.json must be exactly the expected sequence: only Director's clip keys, story ids and ranges, and every
    project present."""
    path = Path(stage) / "projects" / name
    if not path.exists():
        return [f"{path} is missing"]
    have = read(path)
    p = []
    extra = sorted({k for c in have.get("clips", []) for k in c} - CLIP_KEYS)
    if extra:
        p.append(f"{name} clips carry keys Director does not read: {extra}")
    if have != film(story):
        first = next((i for i, (a, b) in enumerate(zip(have.get("clips", []), film(story)["clips"])) if a != b), None)
        p.append(f"{name} differs from the story's shots (first difference at clip {first})")
    for c in have.get("clips", []):
        if not (Path(stage) / "projects" / c.get("project", "")).exists():
            p.append(f"clip {c.get('id')} project {c.get('project')} is missing")
    return p


def inputs(stage, project):
    """The Farm's input map for one job on PROJECT (a sequence or a single project): project/<name> and every
    library/<path> its locks pin, each with its SHA-256 as the pin states and as the file on disk. Raises on a pin
    that disagrees with another pin or with the Library bytes, so a damaged stage cannot be planned."""
    projects, library = Path(stage) / "projects", Path(stage) / "library"
    item = read(projects / project)
    clips = [c["project"] for c in item["clips"]] if "clips" in item else []
    files = {f"project/{project}": sha(projects / project)} if clips else {}
    for n in dict.fromkeys(clips or [project]):
        files[f"project/{n}"] = sha(projects / n)
        pins = read(projects / n).get("library", {}).get("files")
        if not pins:
            raise ValueError(f"{n} has no Library lock")
        for path, h in pins.items():
            if files.setdefault(f"library/{path}", h) != h:
                raise ValueError(f"{n} pins {path} differently from another project")
    for k, h in files.items():
        if k.startswith("library/") and sha(library / k[8:]) != h:
            raise ValueError(f"Library file {k[8:]} does not match its pin")
    return dict(sorted(files.items()))


def score_problems(stage, story):
    """Every shot project must carry the identical full-length score, so one stems set stands for all of them."""
    plans = {}
    for key, _, _ in shots_of(story):
        p = Path(stage) / "projects" / f"{key}.json"
        if p.exists():
            item = read(p)
            dia = {d["clip"]: item["refs"].get(d["clip"]) for d in item.get("dialogue", [])}
            plans[key] = digest(dict({k: item.get(k) for k in SCORE_KEYS}, refs=dia))
    p = []
    if len(set(plans.values())) > 1:
        groups = {}
        for k, v in plans.items():
            groups.setdefault(v, []).append(k)
        p.append(f"shot projects carry {len(groups)} different scores: " + "; ".join(",".join(g[:3]) for g in groups.values()))
    one = next(iter(plans), None)
    if one and read(Path(stage) / "projects" / f"{one}.json").get("duration_s") != FRAMES / FPS:
        p.append(f"the score is not {FRAMES / FPS:.0f} s long")
    return p


def placeholder_problems(stage, story, voices=None):
    """Silent placeholders fail closed: any dialogue ref, Library note or D manifest line that is not a real take."""
    p, seen = [], set()
    for key, _, _ in shots_of(story):
        path = Path(stage) / "projects" / f"{key}.json"
        if not path.exists():
            continue
        item = read(path)
        for d in item.get("dialogue", []):
            ref = item["refs"].get(d["clip"], "")
            if ref in seen:
                continue
            seen.add(ref)
            kind, name, version = ref.replace("@", "/").split("/")
            meta = Path(stage) / "library" / kind / name / f"{version}.json"
            note = read(meta).get("rights", {}).get("note", "") if meta.exists() else ""
            if name.endswith("_silent") or note.startswith("PLACEHOLDER"):
                p.append(f"line {d['clip']} uses the silent placeholder {ref}")
    if voices:
        lines = {ln["id"]: ln for ln in read(Path(voices) / "voices" / "manifest.json")["lines"]}
        if set(lines) != {ln["id"] for ln in story.get("lines") or []}:
            p.append("the voice manifest's lines differ from the story's")
        for i, ln in lines.items():
            if ln.get("casting") in (None, "unassigned") or not ln.get("take") or "MISSING" in str(ln.get("status")):
                p.append(f"voice {i}: {ln.get('status')} ({ln.get('casting')})")
    return p


def rights_problems(stage, files):
    """Every pinned Library JSON (and library.json) needs a licence and an author; a PLACEHOLDER note blocks."""
    p = []
    lib = Path(stage) / "library"
    for path in ["library.json"] + sorted(k[8:] for k in files if k.startswith("library/") and k.endswith(".json")):
        r = read(lib / path).get("rights") or {}
        if not r.get("license") or not r.get("author"):
            p.append(f"{path} has no licence or author")
        elif str(r.get("note", "")).startswith("PLACEHOLDER"):
            p.append(f"{path} is a placeholder: {r['note'][:60]}")
    return p


# ---------- plan ----------

def estimate(width, frames, shots=1, stems_sets=1):
    """Disk in bytes. Raw RGBA frames the worker holds for one job, a rough H.264 movie scaled from the measured 960
    master, and stems (five float64 stereo files per set, an upper bound)."""
    height = width * 9 // 16
    return dict(raw_frames=width * height * 4 * frames, movie=round(MOVIE_BYTES_PER_PIXEL_FRAME * width * height * frames),
                stems=stems_sets * len(STEMS) * STEM_BYTES * frames // FRAMES, avoided_stems=(shots - 1) * len(STEMS) * STEM_BYTES)


def parts(story, width, budget):
    """Master ranges whose raw frames each fit BUDGET bytes: one range when the whole film fits, else ranges ending on
    cuts, splitting inside a shot only when that shot alone is over budget (frames are absolute, so any split is exact)."""
    per = width * (width * 9 // 16) * 4
    most = int(budget // per)
    if most < 1:
        raise ValueError(f"a {budget / 1e9:.1f} GB budget holds no {width}-wide frame")
    out, a = [], 0
    edges = cuts_of(story) + [FRAMES]
    while a < FRAMES:
        fit = [c for c in edges if a < c <= a + most]
        b = fit[-1] if fit else a + most
        out.append((a, b))
        a = b
    return out


def job(key, op, stage, project, frames, width, files, engine, thorvg, outputs=(), note=""):
    cmd = ["farmctl", "submit", op, f"{stage}/projects/{project}", "--library", f"{stage}/library", "--backend", BACKEND,
           "--worker", WORKER, "--backend-identity", thorvg or "$THORVG", "--priority", str(PRIORITY),
           "--width", str(width), "--frames", f"{frames[0]}:{frames[1]}", "--retries", "1"]
    for o in outputs:
        cmd += ["--outputs", o]
    fetch = f"farmctl fetch $JOB $SCRATCH/remote/{key}" + (" --stems" if "stems" in outputs else "")
    return dict(key=key, operation=op, project=project, frames=list(frames), width=width, outputs=list(outputs),
                engine=engine, thorvg=thorvg, files=files, command=" ".join(cmd), fetch=fetch, note=note,
                disk=estimate(width, frames[1] - frames[0], stems_sets=1 if outputs else 0))


def plan(story, stage, engine, thorvg=None, width=WIDTH, budget_gb=20.0, revise=(), film_name="film.json", voices=None):
    """Worker-only plan bound to the stage's bytes. Nothing runs here: the operator submits each command, serially."""
    bad = story_problems(story) + film_problems(story, stage, film_name) + score_problems(stage, story)
    if bad:
        raise ValueError("; ".join(bad))
    if not re.fullmatch(r"[0-9a-f]{40}", engine or ""):
        raise ValueError("--engine must be the full 40-hex main head the worker will run")
    shots = shots_of(story)
    unknown = set(revise) - {k for k, _, _ in shots}
    if unknown:
        raise ValueError(f"unknown shots to revise: {sorted(unknown)}")
    stage = Path(stage)
    jobs = []
    for key, a, b in shots:
        if not revise or key in revise:
            jobs.append(job(f"preview_{key}", "preview", stage, f"{key}.json", (a, b), PREVIEW_WIDTH,
                            inputs(stage, f"{key}.json"), engine, thorvg, note="shot preview; review, then lock"))
    files = inputs(stage, film_name)
    ranges = parts(story, width, budget_gb * 1e9)
    for i, r in enumerate(ranges):
        jobs.append(job("master" if len(ranges) == 1 else f"master_{i:02d}", "sequence", stage, film_name, r, width, files,
                        engine, thorvg, note="picture and mix from locked shots; fetched without stems"))
    cut = min(cuts_of(story), key=lambda c: abs(c - FRAMES // 2))
    jobs.append(job("seek", "sequence", stage, film_name, (cut - 24, cut + 24), width, files, engine, thorvg,
                    note=f"seek across the cut at {cut}; must equal the master's frames"))
    # Every shot project carries the identical full score, so one single-project job returns the only stems set.
    # The credits card is the cheapest picture. A sequence with --outputs stems would return one set per shot.
    jobs.append(job("stems", "preview", stage, "credits.json", (0, FRAMES), PREVIEW_WIDTH, inputs(stage, "credits.json"),
                    engine, thorvg, outputs=("stems",), note="the one stems set; its score must equal the master's"))
    master_disk = estimate(width, FRAMES, shots=len(shots))
    blockers = placeholder_problems(stage, story, voices) + rights_problems(stage, files)
    return dict(film_id=story["film_id"], worker=WORKER, backend=BACKEND, priority=PRIORITY, serial=True,
                engine=engine, thorvg=thorvg, width=width, film=film_name, revise=sorted(revise),
                final=width == WIDTH and not blockers, blockers=blockers, jobs=jobs,
                disk=dict(master_raw_frames_gb=round(master_disk["raw_frames"] / 1e9, 1),
                          master_movie_gb_rough=round(master_disk["movie"] / 1e9, 2),
                          one_stems_set_gb=round(len(STEMS) * STEM_BYTES / 1e9, 2),
                          stems_avoided_gb=round(master_disk["avoided_stems"] / 1e9, 1),
                          budget_gb=budget_gb, master_parts=[list(r) for r in ranges]),
                preconditions=["farm idle", f"{WORKER} online advertising cartoon_{BACKEND}" + (f" {thorvg}" if thorvg else ""),
                               f"main is {engine}", "worker free disk over the largest job's raw frames plus 2 GB",
                               "local free disk over every movie plus one stems set", "every shot locked in locks.json"],
                recovery=["An interrupted submit or fetch: rerun the same command; transfers resume from their offsets.",
                          "A lost lease or worker: the Farm retries once (--retries 1); never resubmit a queued job.",
                          "After any stop: `resume PLAN STAGE REMOTE` lists only jobs whose evidence is missing or stale.",
                          "A changed main or stage fails `resume`: re-plan, and never mix engine heads or stages in one master."])


# ---------- lock ----------

def lock(story, stage, locks_path, shot, reason=None):
    """Pin SHOT's project bytes and its full input map. A lock never changes: new bytes need a reason and become
    a numbered revision."""
    ranges = {k: (a, b) for k, a, b in shots_of(story)}
    if shot not in ranges:
        raise ValueError(f"unknown shot {shot}")
    locks_path = Path(locks_path)
    locks = read(locks_path) if locks_path.exists() else {"film_id": story["film_id"], "shots": {}}
    name = f"{shot}.json"
    entry = dict(project=name, sha256=sha(Path(stage) / "projects" / name), range=list(ranges[shot]),
                 library_digest=read(Path(stage) / "projects" / name)["library"]["digest"],
                 inputs_sha256=digest(inputs(stage, name)))
    history = locks["shots"].setdefault(shot, [])
    same = {k: entry[k] for k in ("sha256", "range", "inputs_sha256")}
    if history and {k: history[-1].get(k) for k in same} == same:
        print(f"{shot} already locked at revision {len(history)}")
        return locks
    if history and not reason:
        raise ValueError(f"{shot} is locked; give --reason to record a revision")
    entry.update(revision=len(history) + 1, reason=reason or "first lock")
    history.append(entry)
    write(locks_path, locks)
    print(f"locked {shot} revision {entry['revision']} {entry['sha256'][:12]}")
    return locks


def lock_problems(story, locks, stage=None):
    """Every shot locked on its story range, and (given STAGE) every lock still matching the stage's bytes."""
    p = []
    have = (locks or {}).get("shots", {})
    for key, a, b in shots_of(story):
        h = have.get(key)
        if not h:
            p.append(f"shot {key} is not locked")
            continue
        last = h[-1]
        if last["range"] != [a, b]:
            p.append(f"shot {key} lock range {last['range']} differs from story [{a}, {b}]")
        if stage is not None:
            path = Path(stage) / "projects" / last["project"]
            if not path.exists() or sha(path) != last["sha256"] or digest(inputs(stage, last["project"])) != last.get("inputs_sha256"):
                p.append(f"shot {key} changed since lock revision {last['revision']}")
    return p


# ---------- evidence binding and recovery ----------

def binding_problems(j, d):
    """Why fetched evidence in D is not the result of planned job J. Empty means it is. Never raises on bad files."""
    try:
        return _binding(j, Path(d))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
        return [f"{j['key']}: unreadable evidence ({type(e).__name__}: {e})"]


def _binding(j, d):
    need = ["farm.json", "attempt.json", "receipt.json", "frames.json", "movie.mp4"]
    missing = [n for n in need if not (d / n).exists()]
    if missing:
        return [f"{j['key']}: not fetched ({', '.join(missing)})"]
    farm, att, rec = read(d / "farm.json"), read(d / "attempt.json"), read(d / "receipt.json")
    p, key = [], j["key"]
    if farm.get("files") != j["files"]:
        diff = sorted(k for k in set(farm.get("files", {})) | set(j["files"]) if farm.get("files", {}).get(k) != j["files"].get(k))
        p.append(f"{key}: stale inputs, {len(diff)} files differ ({', '.join(diff[:3])})")
    for k, want in (("engine", j["engine"]), ("operation", j["operation"]), ("project", j["project"]),
                    ("frames", j["frames"]), ("width", j["width"]), ("worker", WORKER), ("outputs", j["outputs"])):
        if farm.get(k) != want:
            p.append(f"{key}: farm {k} is {farm.get(k)!r}, planned {want!r}")
    ident = rec.get("cartoon")
    cart = farm.get("cartoon", {})
    if not (cart.get("backend") == rec.get("cartoon_backend") == BACKEND and cart.get("identity") == ident
            and att.get("cartoon") == dict(backend=BACKEND, identity=ident) and (j["thorvg"] in (None, ident))):
        p.append(f"{key}: renderer identity differs (farm {cart.get('identity')}, receipt {ident}, planned {j['thorvg']})")
    if att.get("worker") != WORKER or rec.get("engine", {}).get("head") != j["engine"]:
        p.append(f"{key}: attempt worker {att.get('worker')} or receipt engine {rec.get('engine', {}).get('head')} differs")
    pl = rec.get("plan", {})
    if pl.get("frames") != j["frames"] or pl.get("settings", {}).get("width") != j["width"]:
        p.append(f"{key}: receipt range {pl.get('frames')} or width {pl.get('settings', {}).get('width')} differs")
    if sha(d / "frames.json") != rec.get("frames_sha256") or sha(d / "movie.mp4") != rec.get("mp4_sha256"):
        p.append(f"{key}: frames.json or movie.mp4 does not match its receipt")
    if ("stems" in j["outputs"]) != (d / "stems").is_dir():
        p.append(f"{key}: stems {'missing' if 'stems' in j['outputs'] else 'fetched but not planned'}")
    return p


def plan_problems(plan_item, stage):
    """A plan is stale when the stage's bytes no longer match the input maps it was made from."""
    p = []
    cache = {}
    for j in plan_item["jobs"]:
        if j["project"] not in cache:
            try:
                cache[j["project"]] = inputs(stage, j["project"])
            except (ValueError, OSError, KeyError) as e:
                cache[j["project"]] = str(e)
        if cache[j["project"]] != j["files"]:
            p.append(f"plan is stale for {j['key']}: {j['project']} inputs changed; re-plan")
    return p


def resume(plan_item, stage, remote):
    """Planned jobs, in order, whose fetched evidence is missing or stale, with the reason. Raises on a stale plan."""
    stale = plan_problems(plan_item, stage)
    if stale:
        raise ValueError(stale[0])
    out = []
    for j in plan_item["jobs"]:
        why = binding_problems(j, Path(remote) / j["key"])
        if why:
            out.append((j, why[0]))
    return out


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

REQUIRED = dict(
    checklist=("story_contract", "shots_locked", "master_rendered", "format", "coverage", "av_timing", "seek", "captions",
               "credits", "rights", "privacy", "restore", "release_decision"),
    approvals=("story", "art", "picture_lock", "sound_mix", "final_master"),
    cast_rights=("milo", "juniper"),
    rights=("cast rigs (milo, juniper)", "sets (porch, pond)", "props (paper boat and others)", "music", "sound effects",
            "fonts in titles and credits"),
    privacy=("no_personal_data_in_frames_or_captions", "no_personal_data_in_package_metadata",
             "performer_names_credited_only_with_consent", "evidence_paths_kept_private"),
    package=("title", "runtime_frames", "fps", "resolution", "synopsis", "copyright_line", "master_sha256", "engine_head",
             "renderer_identity"))
REQUIRED_KEY = dict(checklist="id", approvals="id", cast_rights="role", rights="asset")


def release_problems(release, story):
    """Rights, privacy, credits and checklist items that are not yet done. Never fills anything in. The required
    sections and entries are named here, so leaving one out of release.json, or emptying it, never clears its gate."""
    p = []
    for section, names in REQUIRED.items():
        have = release.get(section)
        if not have:
            p.append(f"{section}: missing or empty")
            continue
        keys = set(have) if isinstance(have, dict) else {i.get(REQUIRED_KEY[section]) for i in have}
        for n in names:
            if n not in keys:
                p.append(f"{section} {n}: missing")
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
    for k, v in release.get("privacy", {}).items():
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
        p.append("credits: missing or empty")
    for e in credits.get("entries", []):
        if not e.get("name") or e["name"].startswith("TBD") or not e.get("consent"):
            p.append(f"credit {e.get('role')} has no confirmed, consented name")
    for k, v in release.get("package", {}).items():
        if v in (None, "", "TBD") or (isinstance(v, str) and v.startswith("TBD")):
            p.append(f"package {k} is not filled in")
    return p


# ---------- check (fetched evidence only) ----------

def onset_problems(story, sources):
    """Per story line, from every source's observations of its dialogue instance `line_<n>_<line id>`:
    - one instance, observed identically by every source that carries the shared bus;
    - scheduling: the owning shot's own observation is scheduled at exactly start * 2000;
    - audibility: an onset is present (null, i.e. silence, always fails) and inside [start, end) * 2000.
    Returns (problems, leads), leads being onset - scheduled per line (the first sample >= 1e-4 of the take,
    preview.score), reported apart from scheduling."""
    p, leads = [], {}
    owner = {}
    for ln in story.get("lines") or []:
        owner[ln["id"]] = next(k for k, a, b in shots_of(story) if a <= ln["start"] < b)
    for ln in story.get("lines") or []:
        pat = re.compile(rf"line_\d+_{re.escape(ln['id'])}")
        seen = {}  # source -> [observations]
        for src, s in sources.items():
            for o in s.get("onsets", []):
                if pat.fullmatch(o.get("instance", "")):
                    seen.setdefault(src, []).append(o)
        obs = [o for os_ in seen.values() for o in os_]
        names = {o["instance"] for o in obs}
        if len(names) != 1 or any(len(v) != 1 for v in seen.values()):
            p.append(f"{ln['id']}: {len(names)} instances, {len(obs)} observations")
            continue
        if len({json.dumps(o, sort_keys=True) for o in obs}) != 1:
            p.append(f"{ln['id']}: sources disagree about the shared bus")
            continue
        own = seen.get(owner[ln["id"]])
        if not own:
            p.append(f"{ln['id']}: the owning shot {owner[ln['id']]} does not observe it")
            continue
        o = own[0]
        if o.get("scheduled_sample") != ln["start"] * STEP:
            p.append(f"{ln['id']}: scheduled at {o.get('scheduled_sample')}, story says {ln['start'] * STEP}")
        on = o.get("onset_sample")
        if on is None:
            p.append(f"{ln['id']}: silent (no onset)")
        elif not ln["start"] * STEP <= on < ln["end"] * STEP:
            p.append(f"{ln['id']}: onset {on} outside [{ln['start'] * STEP}, {ln['end'] * STEP})")
        else:
            leads[ln["id"]] = on - o["scheduled_sample"]
    return p, leads


def package_problems(release, engine, thorvg, movies):
    """The release package must name exactly the checked master: engine, renderer and movie hash(es)."""
    pkg = release.get("package", {})
    want = dict(engine_head=engine, renderer_identity=thorvg, master_sha256=movies[0] if len(movies) == 1 else movies)
    return [f"package {k} is {pkg.get(k)!r}, the checked master has {v!r}" for k, v in want.items() if pkg.get(k) != v]


def check(story, stage, scratch, plan_item, release, voices=None):
    """Validate fetched evidence against the plan and the stage. Writes SCRATCH/report.json; 1 on any failure."""
    scratch, stage = Path(scratch), Path(stage)
    remote = scratch / "remote"
    checks = []

    def ok(name, cond, detail=None):
        checks.append(dict(check=name, ok=bool(cond), detail=detail))
        print("PASS" if cond else "FAIL", name, "" if detail is None else json.dumps(detail)[:300])

    sp = story_problems(story)
    ok("story contract: 24 fps, 7200 frames, 48 kHz, contiguous shots, credits from credits_in", not sp, sp[:8])
    fp = film_problems(story, stage, plan_item["film"]) if not sp else ["story unusable"]
    ok("film: the sequence is exactly the story's shots with Director's clip keys", not fp, fp[:4])
    sc = score_problems(stage, story)
    ok("score: every shot project carries the identical full-length score", not sc, sc[:4])
    pp = plan_problems(plan_item, stage)
    ok("plan: still bound to the stage's bytes", not pp, pp[:4])
    ok(f"plan: final ({plan_item['width']} wide, no stage blockers)", plan_item["final"], plan_item["blockers"][:6])
    locks = scratch / "locks.json"
    lp = lock_problems(story, read(locks) if locks.exists() else None, stage)
    ok("locks: every shot locked on its story range and unchanged since", not lp, lp[:8])
    ph = placeholder_problems(stage, story, voices)
    ok("voices: no silent placeholders; every line cast with a selected take", not ph, ph[:6])
    jobs = {j["key"]: j for j in plan_item["jobs"]}
    masters = [j for k, j in jobs.items() if k == "master" or k.startswith("master_")]
    used = masters + [jobs[k] for k in ("seek", "stems") if k in jobs]
    bind = [w for j in used for w in binding_problems(j, remote / j["key"])]
    bind += [f"{k}: not planned" for k in ("seek", "stems") if k not in jobs] + pp  # evidence of a stale plan is stale
    ok("evidence: master, seek and stems fetched, each the planned job on the planned bytes, engine and renderer",
       not bind, bind[:8])
    evidence, identity = {}, {}
    if not bind:
        try:
            for j in used:
                for n in ("farm.json", "attempt.json", "receipt.json", "frames.json", "movie.mp4"):
                    evidence[f"remote/{j['key']}/{n}"] = sha(remote / j["key"] / n)
            recs = [read(remote / j["key"] / "receipt.json") for j in masters]
            frames = [h for j in masters for h in read(remote / j["key"] / "frames.json")]
            ranges = [tuple(j["frames"]) for j in masters]
            ok(f"picture: {FRAMES} frames over contiguous ranges {ranges}, {plan_item['width']} wide, decoded cleanly",
               len(frames) == FRAMES and ranges[0][0] == 0 and ranges[-1][1] == FRAMES
               and all(x[1] == y[0] for x, y in zip(ranges, ranges[1:]))
               and all(r["decoded"]["video"][1:4] == [j["width"], j["width"] * 9 // 16, j["frames"][1] - j["frames"][0]]
                       and not r["decoded"]["failures"] for r, j in zip(recs, masters)))
            ok(f"sound: {SAMPLES} samples per channel in all, stereo 48 kHz, AAC padding under {AAC_PAD}",
               sum(r["samples"] for r in recs) == SAMPLES
               and all(r["samples"] == (j["frames"][1] - j["frames"][0]) * STEP and r["decoded"]["audio"][1:3] == [2, RATE]
                       and 0 <= r["decoded"]["audio"][3] - r["samples"] < AAC_PAD for r, j in zip(recs, masters)),
               [r["decoded"]["audio"] for r in recs])
            clips = recs[0]["plan"]["edit"]["clips"]
            ok("shot coverage: the edit's clips are the story's shots, in order, on their absolute source frames",
               [[c["id"], c["start"], c["stop"], c["first"], c["end"]] for c in clips] == [[k, a, b, a, b] for k, a, b in shots_of(story)]
               and all(r["plan"]["edit"]["clips"] == clips for r in recs))
            for r in recs:  # a range part lists every clip; they must agree with the other parts
                for k, src in r["sources"].items():
                    if k in identity.setdefault("sources", {}) and {x: y for x, y in identity["sources"][k].items() if x not in ("frames", "rgba_sha256")} \
                            != {x: y for x, y in src.items() if x not in ("frames", "rgba_sha256")}:
                        raise ValueError(f"master parts disagree about source {k}")
                    identity["sources"].setdefault(k, src)
            srcs = identity.pop("sources")
            bad, leads = onset_problems(story, srcs)
            ok("A/V timing: each line scheduled at its story start by its own shot, audible inside its range, the same on "
               "every source (silence fails)", not bad, dict(problems=bad[:6], lead_samples=leads))
            scores = {s["score_pcm_sha256"] for s in srcs.values()}
            stems = {json.dumps(s["stems"], sort_keys=True) for s in srcs.values()}
            st = read(remote / "stems" / "receipt.json")
            st_src = list(st["sources"].values())
            ok("shared bus: every shot carries one score and one stems set; the full master's PCM is that score",
               len(scores) == 1 and len(stems) == 1 and (len(masters) > 1 or recs[0]["range_pcm_sha256"] in scores),
               dict(scores=len(scores), stems=len(stems)))
            ok("stems: the single-project stems job carries the master's score and stems, fetched once",
               bool(st_src) and {s["score_pcm_sha256"] for s in st_src} == scores
               and {json.dumps(s["stems"], sort_keys=True) for s in st_src} == stems and st["samples"] == SAMPLES)
            sk = jobs["seek"]
            x, y = sk["frames"]
            ok(f"seek [{x}, {y}) across a cut equals the master's frames",
               any(x < c < y for c in cuts_of(story)) and read(remote / "seek" / "frames.json") == frames[x:y]
               and read(remote / "seek" / "receipt.json")["samples"] == (y - x) * STEP)
            identity = dict(engine=recs[0]["engine"]["head"], thorvg=recs[0]["cartoon"],
                            movies=[r["mp4_sha256"] for r in recs])
            pk = package_problems(release, **identity)
            ok("package: the release metadata names this master's movie, engine and renderer", not pk, pk)
        except (KeyError, TypeError, ValueError, IndexError, OSError) as e:
            ok("evidence: readable and complete", False, f"{type(e).__name__}: {e}")
    caps = [stage / "delivery" / f"paper_boat.{x}" for x in ("srt", "vtt")]
    if all(c.exists() for c in caps):
        rows = [parse_captions(c.read_text(encoding="utf-8")) for c in caps]
        cp = caption_problems(story, rows[0])
        ok("captions: SRT and WebVTT agree, ordered, on the clock and timed to every line", rows[0] == rows[1] and not cp, cp[:8])
    else:
        ok("captions: SRT and WebVTT present", False, [str(c) for c in caps if not c.exists()])
    files = inputs(stage, plan_item["film"]) if not fp else {}
    rp = rights_problems(stage, files) + release_problems(release, story)
    ok("rights, credits, privacy, approvals and release checklist complete", not rp, rp[:12])
    for c in caps + [locks]:
        if c.exists():
            evidence[str(c.resolve())] = sha(c)
    failures = sum(not c["ok"] for c in checks)
    write(scratch / "report.json", dict(
        film_id=story.get("film_id"), story_sha256=digest(story), plan_sha256=digest(plan_item),
        inputs_sha256=files and digest(files), release_sha256=digest(release), identity=identity, evidence=evidence,
        width=plan_item["width"], checks=checks, failures=failures, deliverable=failures == 0))
    print(f"{len(checks) - failures} passed, {failures} failed")
    return 1 if failures else 0


# ---------- status ----------

def status(story, stage, release, report=None, voices=None, film_name="film.json"):
    """Blockers, in order. The film is deliverable only when this list is empty."""
    blockers = [f"story: {p}" for p in story_problems(story)]
    blockers += [f"film: {p}" for p in film_problems(story, stage, film_name)]
    blockers += [f"score: {p}" for p in score_problems(stage, story)]
    blockers += [f"voices: {p}" for p in placeholder_problems(stage, story, voices)]
    try:
        blockers += [f"rights: {p}" for p in rights_problems(stage, inputs(stage, film_name))]
    except (ValueError, OSError, KeyError) as e:
        blockers.append(f"inputs: {e}")
    blockers += [f"release: {p}" for p in release_problems(release, story)]
    blockers += [f"evidence: {p}" for p in report_problems(story, stage, release, report, film_name)]
    return blockers


def report_problems(story, stage, release, report, film_name="film.json"):
    """A passing report counts only while it is about this story, this stage and this release, and every file it
    checked still has the bytes it checked."""
    if report is None or not Path(report).exists():
        return ["no fetched master report (run the plan on the Farm, fetch, then `check`)"]
    r, root = read(report), Path(report).parent
    p = []
    if not r.get("deliverable") or r.get("failures") != 0 or not r.get("checks") or not all(c.get("ok") for c in r["checks"]):
        p.append(f"{r.get('failures')} failing checks in {report}")
    if r.get("film_id") != story.get("film_id") or r.get("story_sha256") != digest(story):
        p.append("the report is about another film or story version")
    try:
        if r.get("inputs_sha256") != digest(inputs(stage, film_name)):
            p.append("the stage changed since the report")
    except (ValueError, OSError, KeyError) as e:
        p.append(f"stage inputs: {e}")
    if not r.get("evidence"):
        p.append("the report binds no evidence")
    for path, h in (r.get("evidence") or {}).items():
        f = Path(path) if Path(path).is_absolute() else root / path
        if not f.exists() or sha(f) != h:
            p.append(f"{path} changed since the report")
    ident = r.get("identity") or {}
    if not ident:
        p.append("the report names no master identity")
    else:
        p += package_problems(release, **ident)
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["preflight", "plan", "lock", "resume", "check", "status"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--revise", nargs="*", default=[])
    ap.add_argument("--reason")
    ap.add_argument("--engine")
    ap.add_argument("--thorvg")
    ap.add_argument("--width", type=int, default=WIDTH)
    ap.add_argument("--budget-gb", type=float, default=20.0)
    ap.add_argument("--film", default="film.json")
    ap.add_argument("--voices")
    ap.add_argument("--plan")
    ap.add_argument("--release", default=str(HERE / "release.json"))
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    try:
        if a.command == "preflight":
            story, stage = a.args
            s = read(story)
            p = story_problems(s) + film_problems(s, stage, a.film) + score_problems(stage, s)
            files = inputs(stage, a.film) if not p else {}
            blockers = placeholder_problems(stage, s, a.voices) + rights_problems(stage, files)
            print(json.dumps(dict(problems=p, blockers=blockers, inputs=len(files),
                                  inputs_sha256=files and digest(files)), indent=1))
            return 1 if p else 0
        if a.command == "plan":
            story, stage, out = a.args
            item = plan(read(story), stage, a.engine, a.thorvg, a.width, a.budget_gb, a.revise, a.film, a.voices)
            write(out, item)
            print(f"plan written to {out}: {len(item['jobs'])} jobs, final={item['final']}; nothing submitted")
            print(json.dumps(item["disk"]))
        elif a.command == "lock":
            story, stage, locks, shot = a.args
            lock(read(story), stage, locks, shot, a.reason)
        elif a.command == "resume":
            p, stage, remote = a.args
            for j, why in resume(read(p), stage, remote):
                print(f"{j['key']}: {why}\n  {j['command']}\n  {j['fetch']}")
        elif a.command == "check":
            story, stage, scratch = a.args
            return check(read(story), stage, scratch, read(a.plan), read(a.release), a.voices)
        elif a.command == "status":
            story, stage = a.args
            blockers = status(read(story), stage, read(a.release), a.report, a.voices, a.film)
            print("BLOCKED" if blockers else "READY FOR REVIEW", *blockers, sep="\n  ")
            return 1 if blockers else 0
    except (ValueError, KeyError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
