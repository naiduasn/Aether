"""Build and check "Tea-cake" (1.3F-G): a 60-second two-location short on one source clock.

    python -B examples/biscuit/film_check.py build LIBRARY OUT [--metrics]
    python -B examples/biscuit/film_check.py captions OUT/terrace.json OUT/film
    python -B examples/biscuit/film_check.py variants LIBRARY OUT
    python -B examples/biscuit/film_check.py report SCRATCH --library LIBRARY --engine-head SHA

`build` merges film_sound.json (shared dialogue, effects, ambience and music) into film_bakery.json and
film_terrace.json and locks both. It bakes the terrace first with the pinned Godot (headless, no drawing). Godot
places the fall's impact cues, which the bakery half then also carries. It then bakes the bakery and writes
OUT/bakery.json, OUT/terrace.json, OUT/film.json (ten shots, cut at the location change on frame 624) and, with
--metrics, OUT/*-metrics.json. Both halves hold the same sound plan, so every shot plays one full-length score and
the music runs continuously across the change of set.

`captions` writes OUT/film.srt and OUT/film.vtt from the baked dialogue and impact cues. These are sidecar
captions with speaker names and sound descriptions.

`variants` writes variants beside the base: `brow` holds Juniper's raised eyebrow 12 frames later (edit isolation: only
her reaction moves, the sound plan is unchanged) and `fresh` changes only the undrawn title, so its picture keys are cold.

`report` checks the fetched worker-03 evidence (base, fresh, seek, brow, hd and the cancelled-then-resubmitted hd_fresh)
and writes report.json.
"""

import argparse
import copy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RATE, FPS = 48000, 24
STEP = RATE // FPS
SHOTS = [("wide", "bakery", 0, 120), ("offer", "bakery", 120, 312), ("close_j", "bakery", 312, 384),
         ("handoff", "bakery", 384, 624), ("terrace", "terrace", 624, 756), ("two", "terrace", 756, 912),
         ("low", "terrace", 912, 1008), ("recover", "terrace", 1008, 1200), ("gobble", "terrace", 1200, 1296),
         ("payoff", "terrace", 1296, 1440)]
LOCATION_CUT = 624
SOUNDS = {"shop_bell": "[Shop bell rings]", "muffin_land": "[Muffin thuds onto the flagstones]", "snap": "[Snap]",
          "gobble": "[Gulp]", "bite_teacake": "[Crunch]"}


def read(path):
    return json.loads(Path(path).read_text())


def film():
    clips = []
    for i, (key, half, first, end) in enumerate(SHOTS):
        c = {"id": key, "project": f"{half}.json", "first": first, "end": end}
        if i:
            c.update(transition={"kind": "cut", "frames": 0, "audio": "incoming"}, continuity={"camera": "reset", "subjects": {}})
        clips.append(c)
    return {"sequence": 1, "clips": clips}


def merged(perf, sound, extra_cues=None):
    p = copy.deepcopy(perf)
    p.update(copy.deepcopy(sound))
    p["cues"] = dict(p["cues"], **(extra_cues or {}))
    order = ["cartoon", "title", "description", "fps", "sample_rate", "duration_s", "time_unit", "canvas", "refs", "props",
             "cues", "camera", "attachments", "dialogue", "mouth_overrides", "sounds", "actions"]
    return {k: p[k] for k in order if k in p}


def lock(library, project):
    from director import cartoon
    project = dict(project)
    project.pop("library", None)
    project["library"] = cartoon.resolve(Path(library), project, pinned=False)[1].lock()
    return project


def bake(library, perf):
    from director import cartoon_perform
    project, reqs, solves, falls = cartoon_perform.bake_scene(Path(library), perf)
    return project, (lambda: cartoon_perform.contact_metrics(Path(library), project, reqs, solves, falls))


def build(library, out, metrics=False):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    sound = read(HERE / "film_sound.json")
    terrace_perf = lock(library, merged(read(HERE / "film_terrace.json"), sound))
    terrace, m_terrace = bake(library, terrace_perf)
    impacts = {k: terrace["cues"][k] for k in ("land", "bounce")}
    bakery_perf = lock(library, merged(read(HERE / "film_bakery.json"), sound, impacts))
    bakery, m_bakery = bake(library, bakery_perf)
    for name, project, measure in (("bakery", bakery, m_bakery), ("terrace", terrace, m_terrace)):
        (out / f"{name}.json").write_text(json.dumps(project, indent=1) + "\n")
        if metrics:
            (out / f"{name}-metrics.json").write_text(json.dumps(measure(), indent=1) + "\n")
    (out / "film.json").write_text(json.dumps(film(), indent=1) + "\n")
    check_shared(bakery, terrace)
    from director import cartoon
    pic = cartoon.prepare(Path(library), terrace, 960, 540)["picture"]
    bites = hidden(pic, terrace)
    print("bites hidden (above 0 is inside the head):", bites)
    print(f"built {out}: land {impacts['land']}, bounce {impacts['bounce']}")


def check_shared(bakery, terrace):
    """Both halves must carry the same sound plan on the same clock, or the cut would switch scores."""
    for k in ("fps", "sample_rate", "duration_s", "canvas", "dialogue", "sounds", "mouth_overrides"):
        if bakery.get(k) != terrace.get(k):
            raise ValueError(f"the two halves differ in {k}")
    for name in {c for s in bakery["sounds"] + bakery["dialogue"] for c in (s.get("at"), s.get("end")) if isinstance(c, str)}:
        if bakery["cues"].get(name) != terrace["cues"].get(name):
            raise ValueError(f"cue {name!r} differs between the halves")


def hidden(picture, project):
    """For every piece handed to a cheek: the worst of its drawing's points in the eater's head ellipses, as
    1 - max over points of the best normalized radius. Above 0 means every point is inside, so the head hides it."""
    from director import cartoon
    cues = project["cues"]
    out = {}
    for m in project["attachments"]:
        if not m["to"].endswith(".cheek"):
            continue
        actor, f = m["to"].split(".")[0], cues.get(m["at"], m["at"])
        w = cartoon.worlds(picture, f)
        layer = next(k for k in w if k.split("/")[0] == m["prop"])
        g, h = w[layer]["world"], cartoon.inverse(w[f"{actor}/head"]["world"])
        heads = [s["ellipse"] for s in picture["drawings"][f"{actor}/head"]["shapes"] if "ellipse" in s and s["ellipse"][2] > 9]
        worst = 1.0
        for s in picture["drawings"][w[layer]["drawing"]]["shapes"]:
            pts = s.get("poly") or [[s["ellipse"][0] + dx * s["ellipse"][2], s["ellipse"][1] + dy * s["ellipse"][3]]
                                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
            for x, y in pts:
                X, Y = g[0] * x + g[2] * y + g[4], g[1] * x + g[3] * y + g[5]
                u, v = h[0] * X + h[2] * Y + h[4], h[1] * X + h[3] * Y + h[5]
                worst = min(worst, 1 - min(((u - cx) / rx) ** 2 + ((v - cy) / ry) ** 2 for cx, cy, rx, ry in heads))
        out[f"{m['prop']}@{f}"] = round(worst, 3)
    return out


# ---------- captions ----------

def stamp(seconds, sep):
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def cues_of(project, library=None):
    """Caption rows (start_s, end_s, text) from the baked dialogue and sound cues."""
    import wave
    lib = Path(library) if library else None
    cues = project["cues"]
    at = lambda v: cues[v] if isinstance(v, str) else v
    rows = []
    for d in project["dialogue"]:
        start = at(d["at"]) / FPS
        ref = project["refs"][d["clip"]]
        kind, name, version = ref.split("/")[0], *ref.split("/")[1].split("@")
        item = read((lib or HERE / "library") / kind / name / f"{version}.json")
        samples = None
        if lib and (lib / kind / name / item["audio"]).exists():
            with wave.open(str(lib / kind / name / item["audio"])) as w:
                samples = w.getnframes()
        end = (at(d["at"]) * STEP + samples) / RATE if samples else at(d["end"]) / FPS
        rows.append((start, min(end + 0.35, at(d["end"]) / FPS), f"{d['speaker'].upper()}: {item['script']}"))
    for s in project["sounds"]:
        if s["id"] in SOUNDS:
            start = at(s["at"]) / FPS
            rows.append((start, start + 1.5, SOUNDS[s["id"]]))
    rows += [(0.3, 4.0, "♪ gentle music ♪"), (26.0, 29.0, "♪ bright garden music ♪")]
    rows.sort()
    # A sound or music note gives way to a following line if it can still show for a second; otherwise overlapping rows
    # share one two-line caption, so nothing flashes by too briefly to read and no line appears long before it is spoken.
    out = []
    for a, b, t in rows:
        if out and a < out[-1][1]:
            pa, pb, pt = out[-1]
            if ":" not in pt and a - 0.05 - pa >= 1.0:
                out[-1] = (pa, a - 0.05, pt)
                out.append((a, b, t))
            else:
                out[-1] = (pa, max(pb, b), f"{pt}\n{t}")
        else:
            out.append((a, b, t))
    return [(a, min(b, 60.0), t) for a, b, t in out]


def captions(project_path, stem, library=None):
    rows = cues_of(read(project_path), library)
    srt = "".join(f"{i}\n{stamp(a, ',')} --> {stamp(b, ',')}\n{t}\n\n" for i, (a, b, t) in enumerate(rows, 1))
    vtt = "WEBVTT\n\n" + "".join(f"{stamp(a, '.')} --> {stamp(b, '.')}\n{t}\n\n" for a, b, t in rows)
    Path(f"{stem}.srt").write_text(srt, encoding="utf-8")
    Path(f"{stem}.vtt").write_text(vtt, encoding="utf-8")
    print(f"{len(rows)} captions in {stem}.srt and {stem}.vtt")


# ---------- edit isolation ----------

def variants(library, out):
    out = Path(out)
    base = {k: read(out / f"{k}.json") for k in ("bakery", "terrace")}
    perf = read(HERE / "film_terrace.json")
    sound = read(HERE / "film_sound.json")
    perf["cues"]["brow"] += 12
    terrace, _ = bake(library, lock(library, merged(perf, sound)))
    d = out / "v" / "brow"
    d.mkdir(parents=True, exist_ok=True)
    (d / "bakery.json").write_text(json.dumps(base["bakery"], indent=1) + "\n")
    (d / "terrace.json").write_text(json.dumps(terrace, indent=1) + "\n")
    (d / "film.json").write_text(json.dumps(film(), indent=1) + "\n")
    d = out / "v" / "fresh"  # only the undrawn title differs, so every picture key is cold
    d.mkdir(parents=True, exist_ok=True)
    for k, project in base.items():
        (d / f"{k}.json").write_text(json.dumps(dict(project, title=project["title"] + " (fresh export)"), indent=1) + "\n")
    (d / "film.json").write_text(json.dumps(film(), indent=1) + "\n")
    print(f"variants in {out / 'v'}")


# ---------- report (fetched worker evidence only) ----------

QUIET = (906, 996)  # the silent reaction after the slip: slip_tumble ends at 894, the recovery theme starts at 1000


def report(out, library, head):
    """Check fetched worker-03 media in OUT/remote/KEY (keys base, fresh, seek, brow, hd, hd_fresh) and write OUT/report.json."""
    import hashlib
    import io
    import numpy as np
    import soundfile as sf
    from resonance.master import master

    out, remote = Path(out), Path(out) / "remote"
    tools = read(remote / "tools.json")["report"]["tools"]
    runs = {}
    for line in (remote / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        runs[r["key"]] = r  # the last run of each key is the one checked
    keys = [k for k in ("base", "fresh", "seek", "brow", "hd", "hd_fresh") if (remote / k / "receipt.json").is_file()]
    if not {"base", "fresh", "seek"} <= set(keys):
        raise SystemExit("report needs fetched base, fresh and seek")
    checks = []

    def check(name, ok, detail=None):
        checks.append(dict(check=name, ok=bool(ok), detail=detail))
        print("PASS" if ok else "FAIL", name, "" if detail is None else json.dumps(detail)[:300])

    rec = {k: read(remote / k / "receipt.json") for k in keys}
    frames = {k: read(remote / k / "frames.json") for k in keys}
    attempt = {k: read(remote / k / "attempt.json") for k in keys}
    for k in keys:
        r, a, run, state, d = rec[k], attempt[k], runs[k], read(out / "check" / f"{k}.state.json"), remote / k
        first, end = map(int, run["range"].split(":"))
        width = 1920 if k.startswith("hd") else 960
        settings = r["plan"]["settings"]
        check(f"{k}: published on worker-03 with pinned ThorVG, engine {head[:7]}, range {first}:{end}, width {width}",
              state["id"] == a["job"] == run["job"] and state["state"] == "published" and state["worker"] == "worker-03"
              and a["cartoon"] == dict(backend="thorvg", identity=tools["cartoon_thorvg"]) and r["cartoon"] == tools["cartoon_thorvg"]
              and r["engine"]["head"] == head == state["spec"]["engine"] and not r["decoded"]["failures"]
              and settings["width"] == width and settings["height"] == width * 9 // 16
              and r["decoded"]["video"][1:4] == [width, width * 9 // 16, end - first] == [width, width * 9 // 16, len(frames[k])]
              and r["plan"]["frames"] == [first, end] and r["samples"] == (end - first) * STEP
              and hashlib.sha256((d / "frames.json").read_bytes()).hexdigest() == r["frames_sha256"]
              and hashlib.sha256((d / "movie.mp4").read_bytes()).hexdigest() == r["mp4_sha256"],
              dict(job=run["job"], attempts=len(state["attempts"]), video=r["decoded"]["video"], audio=r["decoded"]["audio"]))
    check("base: 1,440 frames at 24 fps, 2,880,000 samples per channel",
          len(frames["base"]) == 1440 and rec["base"]["samples"] == 2880000)
    reused = sum(s["reused_frames"] for s in read(remote / "fresh" / "timing.json")["shots"].values())
    check("fresh export with cold picture keys matches base raw frames and PCM",
          reused == 0 and frames["fresh"] == frames["base"] and rec["fresh"]["range_pcm_sha256"] == rec["base"]["range_pcm_sha256"],
          dict(reused_frames=reused))
    a, e = map(int, runs["seek"]["range"].split(":"))
    check(f"seek [{a},{e}) across the location cut matches the base frames", a < LOCATION_CUT < e and frames["seek"] == frames["base"][a:e])

    def stem(k, name, shot=0):
        b, rate = sf.read(remote / k / "stems" / f"shot-{shot:04d}" / f"stem-{name}.wav")
        return b

    paths = sorted((remote / "base" / "stems").glob("shot-*/stem-bus-float64.wav"))
    bus = sf.read(paths[0])[0]
    check("base: every shot, in both sets, carries the same full-length bus (one score across the location cut)",
          len(paths) == len(SHOTS) and bus.shape == (2880000, 2) and all(np.array_equal(sf.read(p)[0], bus) for p in paths[1:]))
    raw = io.BytesIO()
    sf.write(raw, master(bus, RATE), RATE, format="RAW", subtype="PCM_24", endian="LITTLE")
    pcm = raw.getvalue()
    check("the returned bus reproduces the full-film PCM receipt", hashlib.sha256(pcm).hexdigest() == rec["base"]["range_pcm_sha256"])
    check("seek PCM equals the base slice", hashlib.sha256(pcm[a * STEP * 6:e * STEP * 6]).hexdigest() == rec["seek"]["range_pcm_sha256"])

    # Boundaries: decoded picture changes at every cut, the location cut most of all.
    video = decode_video(remote / "base" / "movie.mp4")
    diff = np.abs(np.diff(video, axis=0)).mean(axis=(1, 2, 3))  # diff[i] is frame i -> i + 1
    cuts = [s[2] for s in SHOTS[1:]]
    other = np.delete(diff, [c - 1 for c in cuts])
    check("decoded picture: every cut is a visible change, larger than 99% of in-shot frame steps",
          min(diff[c - 1] for c in cuts) > np.percentile(other, 99),
          dict(cuts={c: round(float(diff[c - 1]), 2) for c in cuts}, in_shot_p99=round(float(np.percentile(other, 99)), 2)))
    check("decoded picture: no in-shot jump as large as the location cut", other.max() < diff[LOCATION_CUT - 1],
          dict(location_cut=round(float(diff[LOCATION_CUT - 1]), 2), in_shot_max=round(float(other.max()), 2)))

    # Speech on its frames, music audible, a quiet beat, and the balance between them.
    project = read(out / "terrace.json") if (out / "terrace.json").exists() else None
    project = project or read(remote.parent / "bake" / "terrace.json")
    onsets = {o["instance"]: o for s in rec["base"]["sources"].values() for o in s["onsets"]}
    ids = [d["clip"] for d in project["dialogue"]]
    hit = {i: next((o for n, o in onsets.items() if i in n), None) for i in ids}
    check("every line starts on its scheduled sample", all(o and o["onset_sample"] == o["scheduled_sample"] for o in hit.values()),
          {i: o and o["onset_sample"] for i, o in hit.items()})
    music, dia = stem("base", "music"), stem("base", "dialogue")
    rms = lambda x: float(np.sqrt((x ** 2).mean())) if len(x) else 0.0
    db = lambda x: round(20 * np.log10(max(rms(x), 1e-9)), 1)
    check("music stem is not silent in either set", db(music[:LOCATION_CUT * STEP]) > -45 and db(music[648 * STEP:864 * STEP]) > -45,
          dict(bakery_db=db(music[:LOCATION_CUT * STEP]), terrace_db=db(music[648 * STEP:864 * STEP])))
    q0, q1 = QUIET[0] * STEP, QUIET[1] * STEP
    check("the reaction after the slip gets a quiet beat: no music and no dialogue",
          db(music[q0:q1]) < -70 and db(dia[q0:q1]) < -70, dict(frames=list(QUIET), music_db=db(music[q0:q1]), dialogue_db=db(dia[q0:q1])))
    import wave
    margins = {}
    for i, o in hit.items():
        if o:
            kind, name, version = project["refs"][i].replace("@", "/").split("/")
            with wave.open(str(Path(library) / kind / name / f"{version}.wav")) as w:
                seg = slice(o["onset_sample"], o["onset_sample"] + w.getnframes())
            margins[i] = round(db(dia[seg]) - db(music[seg]), 1) if db(music[seg]) > -100 else "no music"
    scored = [m for m in margins.values() if m != "no music"]
    check("dialogue sits at least 10 dB over the music across every line that has music under it",
          scored and min(scored) >= 10, margins)
    dec = decode_audio(remote / "base" / "movie.mp4")
    left, right = rms(dec[:, 0]), rms(dec[:, 1])
    check("decoded movie: both channels carry sound, within 3 dB of each other",
          left > 1e-3 and right > 1e-3 and abs(20 * np.log10(left / right)) < 3, dict(left=round(left, 4), right=round(right, 4)))

    # Captions against the measured onsets.
    rows = cues_of(project, library)
    shown = {t: (a, b) for a, b, text in rows for t in text.split("\n")}  # every caption line, with its cue's span
    ok = True
    for d in project["dialogue"]:
        o = hit[d["clip"]]
        kind, name, version = project["refs"][d["clip"]].replace("@", "/").split("/")
        script = read(Path(library) / kind / name / f"{version}.json")["script"]
        span = next((v for t, v in shown.items() if t.endswith(script)), None)
        ok = ok and o is not None and span is not None and span[0] - 0.5 <= o["onset_sample"] / RATE < span[1]
    srt = (HERE / "film.srt").read_text(encoding="utf-8")
    check("captions: every spoken line is on screen from its measured onset (cue starts at most 0.5 s early); the SRT matches the bake",
          ok and srt == "".join(f"{i}\n{stamp(a, ',')} --> {stamp(b, ',')}\n{t}\n\n" for i, (a, b, t) in enumerate(rows, 1)))

    if "brow" in keys:
        changed = [f for f in range(1440) if frames["base"][f] != frames["brow"][f]]
        check("edit isolation: moving Juniper's eyebrow changes only frames in the payoff shot and no audio",
              changed and changed[0] >= 1296 and rec["brow"]["range_pcm_sha256"] == rec["base"]["range_pcm_sha256"],
              dict(changed=[changed[0], changed[-1], len(changed)] if changed else []))
    if "hd_fresh" in keys and "hd" in keys:
        cut_state = read(out / "check" / "hd_cut.state.json")
        reused = sum(s["reused_frames"] for s in read(remote / "hd_fresh" / "timing.json")["shots"].values())
        check("recovery: an HD export with cold keys, cancelled mid-render and resubmitted, reuses only the finished frames "
              "and matches the HD frames and PCM",
              cut_state["state"] == "cancelled" and 0 < reused < 1440 and frames["hd_fresh"] == frames["hd"]
              and rec["hd_fresh"]["range_pcm_sha256"] == rec["hd"]["range_pcm_sha256"],
              dict(cancelled=cut_state["id"], reused_frames=reused))
    if "hd" in keys:
        check("hd: PCM equals the 960 base", rec["hd"]["range_pcm_sha256"] == rec["base"]["range_pcm_sha256"])

    facts = dict(timings={k: dict(runs[k], worker_seconds=attempt[k].get("seconds")) for k in keys},
                 identities=dict(worker="worker-03", worker_revision=tools["worker_revision"], thorvg=tools["cartoon_thorvg"], engine=head))
    failures = sum(not c["ok"] for c in checks)
    (out / "report.json").write_text(json.dumps(dict(checks=checks, facts=facts, failures=failures), indent=1) + "\n")
    print(f"{len(checks) - failures} passed, {failures} failed")
    return 1 if failures else 0


def decode_audio(movie):
    import subprocess
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(movie), "-map", "0:a:0", "-f", "f32le", "-ac", "2",
                          "-ar", str(RATE), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).astype(float)


def decode_video(movie, w=64, h=36):
    """Decoded frames, shrunk to w x h RGB (offline analysis of fetched media only)."""
    import subprocess
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(movie), "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).astype(float)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["build", "captions", "variants", "report"])
    ap.add_argument("args", nargs="+")
    ap.add_argument("--metrics", action="store_true")
    ap.add_argument("--library")
    ap.add_argument("--engine-head")
    a = ap.parse_args(argv)
    try:
        if a.command == "build":
            build(*a.args, metrics=a.metrics)
        elif a.command == "captions":
            captions(*a.args, library=a.library)
        elif a.command == "report":
            return report(*a.args, library=a.library, head=a.engine_head)
        else:
            variants(*a.args)
    except (ValueError, KeyError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
