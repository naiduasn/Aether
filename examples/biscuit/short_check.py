"""Build and check "Quite calmly" (1.4E): a 30-second integrated short with a matched simple control.

    python -B examples/biscuit/short_check.py library NEW_LIBRARY VOICE_LIBRARY
    python -B examples/biscuit/short_check.py build LIBRARY OUT [--metrics]
    python -B examples/biscuit/short_check.py captions OUT/directed/short.json examples/biscuit/short LIBRARY
    python -B examples/biscuit/short_check.py report SCRATCH --library LIBRARY --engine-head SHA

`library` writes a fresh Library: the 1.4A/B listener rigs (the only rigs with face tables), the 1.4C park pieces
plus one new piece, a cake stand, laid out as sets/park_tea@1, the Tea-cake muffin props, and five pinned voice clips
copied from VOICE_LIBRARY (see scene_voices.py; the WAVs are not in Git).

`build` makes two films from the same blocking (short.json) and sound plan (short_sound.json), in this order:

  control   short.json alone, baked: stance, reaches, contact, bites, blinks and speech. Faces stay in profile and
            one static camera frames the table. The matched simple control.
  directed  short.json plus short_acting.json (1.4A beats, gaze, expressions and body keys), expanded and then baked;
            then short_views.json (1.4B view schedules) flattened onto the final poses; then short_camera.json
            (1.4D) framed on the final poses.

Then two variants of the directed film: `edit` moves Milo's double take (his views after `look_paw`) 6 frames later,
and `fresh` changes only the undrawn title, so its picture keys are cold. Every film is cut into the same six shots.
OUT/predicted.json lists the frames each comparison may change.

`report` checks fetched worker-03 evidence in SCRATCH/remote/{control,directed,edit,seek,fresh,hd} against
SCRATCH/bake (the `build` output) and writes
SCRATCH/report.json.
"""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT)]
from director import cartoon, cartoon_acting, cartoon_camera, cartoon_face, cartoon_kit  # noqa: E402
from examples.biscuit import kit_art, listener_art  # noqa: E402
from examples.biscuit.film_check import bake, captions as film_captions, decode_audio, decode_video, hidden, lock, merged, read  # noqa: E402,F401

RATE, FPS = 48000, 24
STEP = RATE // FPS
FRAMES = 720
SHOTS = [("wide", 0, 120), ("refuse", 120, 240), ("lecture", 240, 372), ("steal", 372, 456), ("empty", 456, 576),
         ("payoff", 576, 720)]
CUTS = [s[1] for s in SHOTS[1:]]
SEEK = (440, 470)  # across the cut to Milo's empty paw at 456
EDIT_SHIFT = 6
MUFFIN = ["muffin_left", "muffin_right", "muffin_left_bite_1", "muffin_left_bite_2", "muffin_right_bite_1", "muffin_right_bite_2"]
LINES = ("milo_one_left", "juniper_couldnt", "milo_calmly", "juniper_so_glad", "juniper_look_happy")
FILMS = ("control", "directed", "edit", "fresh")

# A small cake stand for the park table. Its pivot is the base centre; socket_top sits 9 units above the plate,
# because a muffin prop's grip is the top of its paper case, which hangs 9 units below the grip.
STAND = kit_art.svg(40, 32, f"""<g id="stand">{kit_art.pin("pivot_stand", 20, 32)}{kit_art.pin("socket_top", 20, 7)}
 <path id="foot" d="M10 32 L30 32 L26 28 L14 28 Z" fill="#9aa3a6"/>
 <rect id="stem" x="17" y="19" width="6" height="10" fill="#b8c0c2"/>
 <rect id="plate" x="2" y="15" width="36" height="5" rx="2.5" fill="#f4f1ea"/>
 <path id="rim" d="M3 19.5 L37 19.5" fill="none" stroke="#cfcac0" stroke-width="1.5" stroke-linecap="round"/>
</g>""")
PARK_TEA = [*kit_art.LAYOUTS["sets/park_scene@1"], ("stand", "sets/cake_stand@1", [486, 408], -3)]


def build_library(root, voices):
    """A fresh Library for the short. Refuses an existing folder."""
    root, voices = Path(root), Path(voices)
    listener_art.write_library(root)  # library.json and the two listener rigs
    rights = dict(kit_art.RIGHTS)
    pieces = {r: kit_art.PIECES[r] for r in {r for _, r, _, _ in kit_art.LAYOUTS["sets/park_scene@1"]}}
    pieces["sets/cake_stand@1"] = (STAND, None, "Cake stand for the park table, socket 9 units over the plate")
    for ref, (source, z, note) in sorted(pieces.items()):
        item = cartoon_kit.piece(source.encode(), ref, dict(rights, note=note + ". Original art, examples/biscuit"), z)
        cartoon_kit.write(root, ref, item)
    spec = dict(ref="sets/park_tea@1", pieces=[dict(id=i, ref=r, at=at, z=z) for i, r, at, z in PARK_TEA])
    cartoon_kit.write(root, *cartoon_kit.layout(root, spec))
    for p in MUFFIN:
        dest = root / "props" / p
        dest.mkdir(parents=True)
        shutil.copy(HERE / "library/props" / p / "1.json", dest / "1.json")
    for c in LINES:
        dest = root / "dialogue" / c
        dest.mkdir(parents=True)
        shutil.copy(HERE / "library/dialogue" / c / "1.json", dest / "1.json")
        shutil.copy(voices / "dialogue" / c / "1.wav", dest / "1.wav")
    return root


# ---------- build ----------

def film():
    clips = []
    for i, (key, first, end) in enumerate(SHOTS):
        c = {"id": key, "project": "short.json", "first": first, "end": end}
        if i:
            c.update(transition={"kind": "cut", "frames": 0, "audio": "incoming"}, continuity={"camera": "reset", "subjects": {}})
        clips.append(c)
    return {"sequence": 1, "clips": clips}


def source(library, acting=True):
    """The locked performance before baking: blocking and sound, plus the directed acting when asked."""
    p = merged(read(HERE / "short.json"), read(HERE / "short_sound.json"))
    if acting:
        p["actions"] = p["actions"] + read(HERE / "short_acting.json")["actions"]
    return lock(library, p)


def edited(views):
    """Milo's double take, every view key timed from `look_paw`, EDIT_SHIFT frames later."""
    views = copy.deepcopy(views)
    for k in views["milo"]:
        if k.get("after") == "look_paw":
            k["offset_frames"] += EDIT_SHIFT
    return views


def camera_rows(project):
    cues = project["cues"]
    rows = sorted([cues.get(c["at"], c["at"]), [c["center"], c["zoom"]]] for c in project["camera"])
    return [cartoon.stepped(rows, f, None) for f in range(FRAMES)]


def layer_frames(library, a, b):
    """Frames whose drawn layers (drawing, transform, order) differ between two projects, from Director's own picture."""
    pa = cartoon.prepare(Path(library), a, 960, 540)["picture"]
    pb = cartoon.prepare(Path(library), b, 960, 540)["picture"]
    return [f for f in range(FRAMES) if cartoon.worlds(pa, f) != cartoon.worlds(pb, f)]


def build(library, out, metrics=False):
    library, out = Path(library), Path(out)
    out.mkdir(parents=True, exist_ok=False)
    control, m_control = bake(library, source(library, acting=False))
    expanded, beats = cartoon_acting.expand(library, source(library))
    baked, m_directed = bake(library, expanded)
    views = read(HERE / "short_views.json")
    plan = read(HERE / "short_camera.json")
    faced, face_report = cartoon_face.expand(library, baked, views)
    directed, cam_report = cartoon_camera.direct(library, faced, plan)
    faced_edit, _ = cartoon_face.expand(library, baked, edited(views))
    edit, _ = cartoon_camera.direct(library, faced_edit, plan)
    fresh = dict(directed, title=directed["title"] + " (fresh export)")
    films = dict(control=control, directed=directed, edit=edit, fresh=fresh)
    for name, project in films.items():
        d = out / name
        d.mkdir()
        (d / "short.json").write_text(json.dumps(project, indent=1) + "\n")
        (d / "film.json").write_text(json.dumps(film(), indent=1) + "\n")
    for name, item in (("beats", beats), ("faces", face_report), ("camera", cam_report)):
        (out / f"{name}-report.json").write_text(json.dumps(item, indent=1) + "\n")
    if metrics:
        for name, measure in (("control", m_control), ("directed", m_directed)):
            (out / f"{name}-metrics.json").write_text(json.dumps(measure(), indent=1) + "\n")
    for k in ("fps", "sample_rate", "duration_s", "dialogue", "sounds", "mouth_overrides", "attachments"):
        if control[k] != directed[k]:
            raise ValueError(f"control and directed differ in {k}")
    pic = cartoon.prepare(library, directed, 960, 540)["picture"]
    predicted = dict(
        cuts=CUTS, seek=list(SEEK), shots=SHOTS,
        bites=hidden(pic, directed),
        edit_vs_directed=layer_frames(library, directed, edit),
        directed_cameras=camera_rows(directed),
        camera=dict(cuts=cam_report["cuts"], camera_keys=cam_report["camera_keys"], moving_frames=cam_report["moving_frames"]))
    changed = predicted["edit_vs_directed"]
    empty = next(s for s in SHOTS if s[0] == "empty")
    if not changed or not all(empty[1] <= f < empty[2] for f in changed):
        raise ValueError(f"the edit changed frames outside the empty-paw shot: {changed[:8]}")
    (out / "predicted.json").write_text(json.dumps(predicted) + "\n")
    print(f"built {out}: bites {predicted['bites']}; edit changes {len(changed)} frames {changed[0]}-{changed[-1]}")


# ---------- captions ----------

SOUNDS = {"bite": "[Munch]", "gulp": "[Gulp]"}
MUSIC = [(0.3, 2.9, "♪ light music ♪"), (18.6, 20.1, "[Music stops]")]  # the theme's last note ends at 446.4


def cues_of(project, library):
    """Caption rows (start_s, end_s, text): each line from its scheduled onset to the end of its clip (plus 0.35 s,
    within its span), sound and music notes, and Tea-cake's merge rule so nothing flashes by or shows early."""
    import wave
    cues, lib = project["cues"], Path(library)
    at = lambda v: cues[v] if isinstance(v, str) else v  # noqa: E731
    rows = []
    for d in project["dialogue"]:
        kind, name, version = project["refs"][d["clip"]].replace("@", "/").split("/")
        item = read(lib / kind / name / f"{version}.json")
        with wave.open(str(lib / kind / name / item["audio"])) as w:
            end = (at(d["at"]) * STEP + w.getnframes()) / RATE
        rows.append((at(d["at"]) / FPS, min(end + 0.35, at(d["end"]) / FPS), f"{d['speaker'].upper()}: {item['script']}"))
    rows += [(at(s["at"]) / FPS, at(s["at"]) / FPS + 1.5, SOUNDS[s["id"]]) for s in project["sounds"] if s["id"] in SOUNDS]
    rows = sorted(rows + MUSIC)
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
    return [(a, min(b, FRAMES / FPS), t) for a, b, t in out]


def caption_files(rows):
    from examples.biscuit.film_check import stamp
    srt = "".join(f"{i}\n{stamp(a, ',')} --> {stamp(b, ',')}\n{t}\n\n" for i, (a, b, t) in enumerate(rows, 1))
    vtt = "WEBVTT\n\n" + "".join(f"{stamp(a, '.')} --> {stamp(b, '.')}\n{t}\n\n" for a, b, t in rows)
    return srt, vtt


def captions(project_path, stem, library):
    srt, vtt = caption_files(cues_of(read(project_path), library))
    Path(f"{stem}.srt").write_text(srt, encoding="utf-8")
    Path(f"{stem}.vtt").write_text(vtt, encoding="utf-8")
    print(f"captions in {stem}.srt and {stem}.vtt")


# ---------- report (fetched worker evidence only) ----------

QUIET = (462, 572)  # Milo's silent reaction: the music stops on the gulp at 450 and returns at 600, no line until 586


def report(scratch, library, head):
    """Check fetched worker-03 media in SCRATCH/remote/KEY against SCRATCH/bake/predicted.json; write SCRATCH/report.json."""
    import io
    import wave
    import numpy as np
    import soundfile as sf
    from resonance.master import master

    scratch = Path(scratch)
    remote, bake_dir = scratch / "remote", scratch / "bake"
    predicted = read(bake_dir / "predicted.json")
    runs = {}
    for line in (remote / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r["state"] == "published":
            runs[r["key"]] = r  # the last published run of each key is the one checked
    keys = ["control", "directed", "edit", "seek", "fresh", "hd"]
    if not set(keys) <= set(runs):
        raise SystemExit(f"report needs fetched {keys}; have {sorted(runs)}")
    tools = read(remote / "tools.json")
    checks = []

    def check(name, ok, detail=None):
        checks.append(dict(check=name, ok=bool(ok), detail=detail))
        print("PASS" if ok else "FAIL", name, "" if detail is None else json.dumps(detail)[:300])

    rec = {k: read(remote / k / "receipt.json") for k in keys}
    frames = {k: read(remote / k / "frames.json") for k in keys}
    for k in keys:
        r, a, run, state, d = rec[k], read(remote / k / "attempt.json"), runs[k], read(scratch / "check" / f"{k}.state.json"), remote / k
        first, end = map(int, run["range"].split(":"))
        width = run["width"]
        check(f"{k}: published on worker-03 with ThorVG {tools['cartoon_thorvg'][:8]}, engine {head[:7]}, range {first}:{end}, width {width}",
              state["id"] == a["job"] == run["job"] and state["state"] == "published" and state["worker"] == "worker-03"
              and a["cartoon"] == dict(backend="thorvg", identity=tools["cartoon_thorvg"]) and r["cartoon"] == tools["cartoon_thorvg"]
              and r["engine"]["head"] == head == state["spec"]["engine"] and not r["decoded"]["failures"]
              and r["decoded"]["video"][1:4] == [width, width * 9 // 16, end - first] == [width, width * 9 // 16, len(frames[k])]
              and r["plan"]["frames"] == [first, end] and r["samples"] == (end - first) * STEP
              and hashlib.sha256((d / "frames.json").read_bytes()).hexdigest() == r["frames_sha256"]
              and hashlib.sha256((d / "movie.mp4").read_bytes()).hexdigest() == r["mp4_sha256"],
              dict(job=run["job"], video=r["decoded"]["video"], audio=r["decoded"]["audio"]))
    full = [k for k in keys if k != "seek"]
    check("format: every full export has 720 frames at 24 fps and 1,440,000 samples per channel; HD is 1920x1080",
          all(len(frames[k]) == FRAMES and rec[k]["samples"] == FRAMES * STEP for k in full)
          and rec["hd"]["decoded"]["video"][1:3] == [1920, 1080])
    pcm = {k: rec[k]["range_pcm_sha256"] for k in full}
    check("sound preserved: control, directed, edit, fresh and HD carry identical PCM", len(set(pcm.values())) == 1, pcm)
    differ = [f for f in range(FRAMES) if frames["control"][f] != frames["directed"][f]]
    check("control and directed differ in picture (the camera alone moves every frame)", len(differ) > 0, dict(frames=len(differ)))
    reused = sum(s["reused_frames"] for s in read(remote / "fresh" / "timing.json")["shots"].values())
    check("repeat: the fresh export, with cold picture keys, reused no frames and matches the directed frames, MP4 and PCM",
          reused == 0 and frames["fresh"] == frames["directed"] and rec["fresh"]["mp4_sha256"] == rec["directed"]["mp4_sha256"]
          and pcm["fresh"] == pcm["directed"], dict(reused_frames=reused))
    a, e = map(int, runs["seek"]["range"].split(":"))
    check(f"seek [{a},{e}) across the cut at {CUTS[3]} matches the directed frames",
          a < CUTS[3] < e and frames["seek"] == frames["directed"][a:e])
    changed = [f for f in range(FRAMES) if frames["edit"][f] != frames["directed"][f]]
    allowed = set(predicted["edit_vs_directed"])
    check("isolated edit: moving Milo's double take changes only predicted frames inside the empty-paw shot, and no audio",
          changed and set(changed) == allowed and all(SHOTS[4][1] <= f < SHOTS[4][2] for f in changed) and pcm["edit"] == pcm["directed"],
          dict(changed=[changed[0], changed[-1], len(changed)] if changed else [], predicted=len(allowed)))

    # Sound: the stems returned with the directed export.
    paths = sorted((remote / "directed" / "stems").glob("shot-*/stem-bus-float64.wav"))
    bus = sf.read(paths[0])[0] if paths else np.zeros((0, 2))
    check("one score across every cut: each of the six shots carries the same full-length bus",
          len(paths) == len(SHOTS) and bus.shape == (FRAMES * STEP, 2) and all(np.array_equal(sf.read(p)[0], bus) for p in paths[1:]))
    raw = io.BytesIO()
    sf.write(raw, master(bus, RATE), RATE, format="RAW", subtype="PCM_24", endian="LITTLE")
    whole = raw.getvalue()
    check("the returned bus reproduces the directed PCM receipt, and the seek PCM is its slice",
          hashlib.sha256(whole).hexdigest() == pcm["directed"]
          and hashlib.sha256(whole[a * STEP * 6:e * STEP * 6]).hexdigest() == rec["seek"]["range_pcm_sha256"])
    project = read(bake_dir / "directed" / "short.json")
    onsets = {o["instance"]: o for s in rec["directed"]["sources"].values() for o in s["onsets"]}
    hit = {d["clip"]: [o for n, o in onsets.items() if d["clip"] in n] for d in project["dialogue"]}
    hit = {c: os[0] if len(os) == 1 else None for c, os in hit.items()}  # exactly one onset per line
    check("dialogue: every line starts on its scheduled sample", len(hit) == len(LINES) and all(o and o["onset_sample"] == o["scheduled_sample"] for o in hit.values()),
          {i: o and o["onset_sample"] for i, o in hit.items()})
    stem = lambda name: sf.read(remote / "directed" / "stems" / "shot-0000" / f"stem-{name}.wav")[0]  # noqa: E731
    music, dia, fx = stem("music"), stem("dialogue"), stem("effects")
    rms = lambda x: float(np.sqrt((x ** 2).mean())) if len(x) else 0.0  # noqa: E731
    db = lambda x: round(20 * np.log10(max(rms(x), 1e-9)), 1)  # noqa: E731
    q0, q1 = QUIET[0] * STEP, QUIET[1] * STEP
    check("silent reaction: no music, dialogue or effects while Milo finds his paw empty (ambience only)",
          max(db(music[q0:q1]), db(dia[q0:q1]), db(fx[q0:q1])) < -70,
          dict(frames=list(QUIET), music_db=db(music[q0:q1]), dialogue_db=db(dia[q0:q1]), effects_db=db(fx[q0:q1])))
    margins = {}
    for i, o in hit.items():
        if o:
            kind, name, version = project["refs"][i].replace("@", "/").split("/")
            with wave.open(str(Path(library) / kind / name / f"{version}.wav")) as w:
                seg = slice(o["onset_sample"], o["onset_sample"] + w.getnframes())
            margins[i] = round(db(dia[seg]) - db(music[seg]), 1) if db(music[seg]) > -100 else "no music"
    scored = [m for m in margins.values() if m != "no music"]
    check("balance: dialogue sits at least 10 dB over any music under it", scored and min(scored) >= 10, margins)
    dec = decode_audio(remote / "directed" / "movie.mp4")
    left, right = rms(dec[:, 0]), rms(dec[:, 1])
    check("decoded movie: stereo, both channels within 3 dB", dec.shape[1] == 2 and left > 1e-3 and right > 1e-3
          and abs(20 * np.log10(left / right)) < 3, dict(left=round(left, 4), right=round(right, 4)))
    rows = cues_of(project, library)
    shown = {t: (s0, s1) for s0, s1, text in rows for t in text.split("\n")}
    ok = True
    for d in project["dialogue"]:
        kind, name, version = project["refs"][d["clip"]].replace("@", "/").split("/")
        script = read(Path(library) / kind / name / f"{version}.json")["script"]
        span = next((v for t, v in shown.items() if t.endswith(script)), None)
        onset = hit[d["clip"]] and hit[d["clip"]]["onset_sample"] / RATE
        ok = ok and onset is not None and span is not None and onset - 0.5 <= span[0] <= onset < span[1]
    check("captions: every line is on screen from its measured onset (at most 0.5 s early); the committed SRT and VTT match the bake",
          ok and caption_files(rows) == tuple((HERE / f"short.{x}").read_text(encoding="utf-8") for x in ("srt", "vtt")))

    # Picture: cuts against in-shot steps, decoded from the fetched directed movie.
    video = decode_video(remote / "directed" / "movie.mp4")
    diff = np.abs(np.diff(video, axis=0)).mean(axis=(1, 2, 3))  # diff[i] is frame i -> i + 1
    inside = np.delete(np.arange(len(diff)), [c - 1 for c in CUTS])
    other = diff[inside]
    check("cuts: every cut is a larger picture change than 99% of in-shot steps",
          min(diff[c - 1] for c in CUTS) > np.percentile(other, 99),
          dict(cuts={c: round(float(diff[c - 1]), 1) for c in CUTS}, in_shot_p99=round(float(np.percentile(other, 99)), 1),
               in_shot_max=round(float(other.max()), 1), in_shot_max_frame=int(inside[other.argmax()])))
    facts = dict(timings={k: runs[k] for k in keys}, identities=dict(worker="worker-03", worker_revision=tools["worker_revision"],
                                                                      thorvg=tools["cartoon_thorvg"], engine=head))
    failures = sum(not c["ok"] for c in checks)
    (scratch / "report.json").write_text(json.dumps(dict(checks=checks, facts=facts, failures=failures), indent=1) + "\n")
    print(f"{len(checks) - failures} passed, {failures} failed")
    return 1 if failures else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["library", "build", "captions", "report"])
    ap.add_argument("args", nargs="+")
    ap.add_argument("--metrics", action="store_true")
    ap.add_argument("--library")
    ap.add_argument("--engine-head")
    a = ap.parse_args(argv)
    try:
        if a.command == "library":
            build_library(*a.args)
        elif a.command == "build":
            build(*a.args, metrics=a.metrics)
        elif a.command == "captions":
            captions(*a.args)
        else:
            return report(*a.args, library=a.library, head=a.engine_head)
    except (ValueError, KeyError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
