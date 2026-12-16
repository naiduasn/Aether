"""Post for "The Paper Boat" (1.5F): music, Foley, ambience, ducking, quiet beats, captions, titles and the edit, on one clock.

    python -B examples/paper_boat/post/build.py OUT [--story PATH] [--voices PATH] [--performance PATH]

Inputs (all JSON, read only):
  story        A's examples/paper_boat/story/story.json: film_id, fps, frames, sample_rate,
               shots [{id, start, end, set, action}], lines [{id, speaker, start, end, text}], cues {name: frame}.
  voices       D's voices/manifest.json, optional: {"lines": [{id, start?, end?, take?, status?}]}. Recorded timing
               replaces the story's for that line. Clip = line id. A line whose take is null (D's silent placeholder)
               does not duck the music: there is no voice to make room for.
  performance  E's shots, optional (default examples/paper_boat/performance/shots.json if it exists):
               {"shots": [{id, project, first}]}. `first` is the project frame playing at the shot's story start.
  post         score.json, sound.json and titles.json beside this file.

Every time is an absolute zero-based frame on the story clock at 24 fps, in half-open ranges [start, end).
Audio is 48 kHz stereo, 2000 samples per frame. Nothing here synthesises, scores or renders: OUT holds JSON and text only.

OUT/sound.json     {"dialogue", "sounds"}, a Director fragment (see director/cartoon.md) to merge into each set's project
OUT/film.json      the sequence: one clip per story shot, E's project and frame range (strict director.sequence keys)
OUT/paper_boat.srt SDH captions: dialogue with speaker labels, sound and music tags in the gaps (G reads these from
OUT/paper_boat.vtt SCRATCH/delivery, so run with OUT = SCRATCH/delivery)
OUT/titles.json    A's titles and credits (text and ranges) with the post style; assemble.py draws them
OUT/cue_sheet.json music cues, ducked and dropped notes, quiet windows, beds and the mix plan
"""

import argparse
import json
import math
from pathlib import Path
import zlib

HERE = Path(__file__).resolve().parent
FILM = HERE.parent
FPS, RATE, STEP = 24, 48000, 2000
IMPACT_FRAMES = 8  # resonance.foley.impact lasts at most 0.3 s
NOTE_TAIL_S = 1.0  # room for the longest release after the last note
LIMITS = dict(notes=512, seconds=600, pitch=(24, 108), length=8)  # director/cartoon.md, Music
RELEASE = {"mallet": 0.12, "pluck": 0.08, "bass": 0.1}  # resonance.tune VOICES release, seconds; test_post checks they agree
MIN_NOTE_S = 0.05  # a note shortened below this for a quiet window is dropped instead


def read(path):
    return json.loads(Path(path).read_text())


def seed(name):
    return zlib.crc32(name.encode())  # ponytail: stable per id, so reordering sounds never changes another's samples


class Clock:
    """Story timing, checked: one zero-based clock, contiguous half-open shots covering the film."""

    def __init__(self, story, anchors):
        if (story.get("fps"), story.get("sample_rate")) != (FPS, RATE):
            raise ValueError(f"post expects {FPS} fps at {RATE} Hz, story has {story.get('fps')} fps at {story.get('sample_rate')} Hz")
        self.frames = story["frames"]
        self.shots = story["shots"]
        at = 0
        for s in self.shots:
            if s["start"] != at or s["end"] <= s["start"]:
                raise ValueError(f"shot {s['id']} is [{s['start']}, {s['end']}); expected it to start at {at}")
            at = s["end"]
        if at != self.frames:
            raise ValueError(f"shots end at {at}, the film at {self.frames}")
        # A cue name, or shot:<id> for a shot's first frame, or film_start / film_end.
        self.cues = dict(story.get("cues", {}), film_start=0, film_end=self.frames, **{f"shot:{s['id']}": s["start"] for s in self.shots})
        self.anchors = anchors
        self.missing = set()

    def __call__(self, name, offset_s=0, offset_frames=0):
        key = self.anchors.get(name, name)
        if key not in self.cues:
            self.missing.add(key)
            return None
        f = self.cues[key] + round(offset_s * FPS) + offset_frames
        if not 0 <= f <= self.frames:
            raise ValueError(f"anchor {name} lands on frame {f}, outside [0, {self.frames}]")
        return f


def lines_of(story, voices):
    """Dialogue on the clock. D's recorded timing wins over the story's where D gives it."""
    by_id = {v["id"]: v for v in (voices or {}).get("lines", [])}
    unknown = set(by_id) - {l["id"] for l in story["lines"]}
    if unknown:
        raise ValueError(f"voices name lines the story does not have: {sorted(unknown)}")
    out = []
    for l in story["lines"]:
        v = by_id.get(l["id"], {})
        # The clip name stays the line id: delivery matches dialogue onsets to story lines by it.
        row = dict(l, start=v.get("start", l["start"]), end=v.get("end", l["end"]), clip=l["id"],
                   timing="voices" if "start" in v or "end" in v else "story",
                   voiced="take" not in v or v["take"] is not None)  # D's silent placeholder has take null
        if not 0 <= row["start"] < row["end"] <= story["frames"]:
            raise ValueError(f"line {l['id']} is [{row['start']}, {row['end']})")
        out.append(row)
    return sorted(out, key=lambda r: r["start"])


def inside(f, windows):
    return any(a <= f < b for a, b in windows)


def tune_sound(sid, at, rows, film_end, gain_db, pan=None, stem=None, duck=(), duck_scale=1.0, quiet=(), report=None,
               instrument="mallet"):
    """One Director `tune` sound from note rows [start_s, pitch, length_s, velocity, pan?] relative to `at`.
    A note sounds over [start, start + length + release). Notes starting in a quiet window are dropped. A note that
    would ring into one is shortened so its release ends at the window's start, or dropped if under MIN_NOTE_S would
    remain. Notes sounding in a duck window are scaled. The window ends at the film."""
    release = RELEASE[instrument]
    notes, ducked, dropped, shortened = [], 0, 0, 0
    for r in sorted(rows):
        s, pitch, length, vel = r[:4]
        a = at + s * FPS
        if inside(math.floor(a), quiet):
            dropped += 1
            continue
        nxt = min((q for q, _ in quiet if q > a), default=None)
        if nxt is not None and a + (length + release) * FPS > nxt:
            # Round down with a 0.1 ms margin, so the release ends at the window even after the start is rounded.
            length = math.floor(((nxt - a) / FPS - release) * 1e4 - 1) / 1e4
            if length < MIN_NOTE_S:
                dropped += 1
                continue
            shortened += 1
        b = at + (s + length) * FPS
        if any(a < y and x < b for x, y in duck):
            vel *= duck_scale
            ducked += 1
        notes.append([round(s, 4), pitch, round(length, 4), round(vel, 4), *r[4:]])
    if not notes:
        return None
    last = at + max(n[0] + n[2] + release for n in notes) * FPS
    frames = min(math.ceil((max(n[0] + n[2] for n in notes) + NOTE_TAIL_S) * FPS), film_end - at,
                 *(q - at for q, _ in quiet if q >= last))  # the silent tail after the last note stops at a quiet window
    seconds = frames / FPS
    cut = [n for n in notes if n[0] >= seconds]
    notes = [n for n in notes if n[0] < seconds]
    assert len(notes) <= LIMITS["notes"] and seconds <= LIMITS["seconds"], sid
    for n in notes:
        assert LIMITS["pitch"][0] <= n[1] <= LIMITS["pitch"][1] and 0 < n[2] <= LIMITS["length"] and 0 < n[3] <= 1, (sid, n)
    clipped = [n for n in notes if n[0] + n[2] + release > seconds + 1e-9]
    if clipped and stem is None:  # music must ring out inside its window; ambience loops are cut at the set's edge by design
        raise ValueError(f"{sid}: {len(clipped)} notes would be cut before their release ends at frame {at + frames}")
    if report is not None:
        report.update(notes=len(notes), ducked=ducked, dropped_quiet=dropped, shortened_quiet=shortened, cut_at_film_end=len(cut))
    s = {"id": sid, "generator": "tune", "at": at, "frames": frames, "seed": seed(sid), "gain_db": gain_db,
         "args": {"seconds": seconds, "instrument": None, "notes": notes}}
    if pan is not None:
        s["pan"] = pan
    if stem:
        s["stem"] = stem
    return s


def phrase_rows(phrase, bpm, at_beat=0, transpose=0, velocity=1.0):
    beat = 60 / bpm
    return [[(at_beat + b) * beat, p + transpose, n * beat, min(v * velocity, 1), *rest] for b, p, n, v, *rest in phrase]


def runs(shots):
    """Continuous runs of shots on one set: [(set, start, end)]."""
    out = []
    for s in shots:
        if out and out[-1][0] == s.get("set"):
            out[-1][2] = s["end"]
        else:
            out.append([s.get("set"), s["start"], s["end"]])
    return [tuple(r) for r in out]


def stamp(frame, sep):
    ms = round(frame * 1000 / FPS)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def captions(lines, tags, style, frames):
    """Dialogue rows start on the line and run its span, at least min_frames, ending gap_frames before the next line.
    A tag (sound or music) shows for sdh_frames in the gaps between them: it is cut short by the next row and dropped
    if under 12 frames would remain or it starts inside another row. Tags never shorten a line."""
    gap = style["gap_frames"]
    out = []
    for i, l in enumerate(lines):
        nxt = lines[i + 1]["start"] if i + 1 < len(lines) else frames
        out.append((l["start"], min(max(l["end"], l["start"] + style["min_frames"]), nxt - gap, frames), f"{l['speaker'].upper()}: {l['text']}"))
    for f, text in sorted(tags):
        if any(a <= f < b + gap for a, b, _ in out):
            continue
        b = min([f + style["sdh_frames"], frames] + [a - gap for a, _, _ in out if a > f])
        if b - f >= 12:
            out.append((f, b, text))
    out.sort()
    assert all(a < b <= c for (a, b, _), (c, _, _) in zip(out, out[1:] + [(frames, 0, "")])), "captions overlap"
    srt = "".join(f"{i}\n{stamp(a, ',')} --> {stamp(b, ',')}\n{t}\n\n" for i, (a, b, t) in enumerate(out, 1))
    vtt = "WEBVTT\n\nNOTE " + style["provisional_note"] + "\n\n" + "".join(f"{stamp(a, '.')} --> {stamp(b, '.')}\n{t}\n\n" for a, b, t in out)
    return out, srt, vtt


def build(out, story_path, voices_path=None, perf_path=None):
    result = plan_post(read(story_path), read(voices_path) if voices_path else None, read(perf_path) if perf_path else None)
    write(out, result)
    return result


def write(out, r):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)  # delivery reads OUT = SCRATCH/delivery
    dump = lambda name, obj: (out / name).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    dump("sound.json", {"dialogue": r["dialogue"], "sounds": r["sounds"]})
    dump("film.json", r["film"])
    dump("titles.json", r["titles"])
    dump("cue_sheet.json", r["cue_sheet"])
    (out / "paper_boat.srt").write_text(r["srt"], encoding="utf-8")
    (out / "paper_boat.vtt").write_text(r["vtt"], encoding="utf-8")
    print(f"{len(r['sounds'])} sounds, {len(r['dialogue'])} lines, {len(r['film']['clips'])} clips, {len(r['captions'])} captions in {out}")


def plan_post(story, voices=None, perf=None):
    """Everything post decides, as data: {dialogue, sounds, film, titles, cue_sheet, captions, srt, vtt}."""
    if story.get("film_id") != "paper_boat":
        raise ValueError(f"story film_id is {story.get('film_id')!r}")
    score, plan, titles = read(HERE / "score.json"), read(HERE / "sound.json"), read(HERE / "titles.json")
    clock = Clock(story, plan["anchors"])
    mix = plan["mix"]
    frames = clock.frames

    # Dialogue
    lines = lines_of(story, voices)
    cast = set(mix["speaker_pan"])
    dialogue = []
    for l in lines:
        if l["speaker"] not in cast:
            raise ValueError(f"line {l['id']} has speaker {l['speaker']!r}, not one of {sorted(cast)}")
        dialogue.append({"speaker": l["speaker"], "clip": l["clip"], "at": l["start"], "end": l["end"],
                         "pan": mix["speaker_pan"][l["speaker"]]})
    pad = mix["duck"]["pad_frames"]
    duck = [(l["start"] - pad, l["end"] + pad) for l in lines if l["voiced"]]
    duck_scale = 10 ** (mix["duck"]["music_db"] / 20)

    # Quiet windows
    quiet, quiet_rows = [], []
    for q in mix["quiet"]:
        a, b = clock(q["from"], q.get("from_offset_s", 0)), clock(q["to"], q.get("to_offset_s", 0))
        if a is None or b is None:
            continue
        if not a < b:
            raise ValueError(f"quiet window {q['id']} is [{a}, {b})")
        quiet.append((a, b))
        quiet_rows.append(dict(q, start=a, end=b))

    sounds, sheet, tags = [], [], []

    # Music
    for cue in score["cues"]:
        at = clock(cue["anchor"], cue.get("offset_s", 0))
        if at is None:
            continue
        if inside(at, quiet):
            raise ValueError(f"music cue {cue['id']} starts at {at}, inside a quiet window")
        row = {"id": cue["id"], "anchor": cue["anchor"], "at": at, "bpm": cue["bpm"], "intent": cue["intent"], "parts": []}
        for i, part in enumerate(cue["parts"]):
            rows = phrase_rows(score["phrases"][part["phrase"]], cue["bpm"], part.get("at_beat", 0), part.get("transpose", 0), part.get("velocity", 1.0))
            rep = {"phrase": part["phrase"], "instrument": part["instrument"]}
            s = tune_sound(f"{cue['id']}_{i}_{part['instrument']}", at, rows, frames, part["gain_db"], part.get("pan"),
                           duck=duck, duck_scale=duck_scale, quiet=quiet, report=rep, instrument=part["instrument"])
            if s:
                s["args"]["instrument"] = part["instrument"]
                sounds.append(s)
                rep["end"] = at + s["frames"]
            row["parts"].append(rep)
        sheet.append(row)
        if cue.get("sdh"):
            tags.append((at, cue["sdh"]))

    # Ambience beds, one per continuous run of shots on a set
    beds = []
    seen = set()
    for set_id, a, b in runs(clock.shots):
        for bed in plan["beds"].get(set_id, []):
            sid = f"{bed['id']}_{a}"
            if bed["generator"] == "tune":
                loop = bed["loop_s"]
                rows = [[k * loop + s, *r] for k in range(math.ceil((b - a) / FPS / loop))
                        for s, *r in phrase_rows(score["phrases"][bed["phrase"]], 60)]
                s = tune_sound(sid, a, [r for r in rows if r[0] < (b - a) / FPS], b, bed["gain_db"], stem="ambience",
                               instrument=bed["args"]["instrument"])
                s["frames"] = b - a
                s["args"].update(seconds=(b - a) / FPS, instrument=bed["args"]["instrument"])
            else:
                s = {"id": sid, "generator": bed["generator"], "at": a, "frames": b - a, "seed": seed(sid),
                     "args": dict(bed["args"], seconds=(b - a) / FPS), "gain_db": bed["gain_db"], "pan": 0, "stem": "ambience"}
            sounds.append(s)
            beds.append({"id": sid, "set": set_id, "start": a, "end": b})
            if bed.get("sdh") and bed["id"] not in seen:
                tags.append((a, bed["sdh"]))
                seen.add(bed["id"])

    # Foley, inside the headroom budget (sound.json mix.foley_headroom)
    room = mix["foley_headroom"]
    for fx in plan["foley"]:
        level = 10 ** (fx["gain_db"] / 20) * fx["args"]["intensity"] * math.sqrt(fx["args"].get("size", 1) if fx["generator"] == "impact" else 1)
        peak = level * room["peak_per_level"][fx["generator"]]
        if peak > room["budget"]:
            raise ValueError(f"foley {fx['id']} predicts a normalized peak of {peak:.2f}, over the {room['budget']} budget")
        rep = fx.get("repeat", {"count": 1, "every_s": 0})
        for k in range(rep["count"]):
            at = clock(fx["anchor"], fx.get("offset_s", 0) + k * rep["every_s"], fx.get("offset_frames", 0))
            if at is None:
                break
            n = IMPACT_FRAMES if fx["generator"] == "impact" else math.ceil(fx["args"]["seconds"] * FPS) + 1
            sid = fx["id"] if rep["count"] == 1 else f"{fx['id']}_{k}"
            sounds.append({"id": sid, "generator": fx["generator"], "at": at, "frames": min(n, frames - at), "seed": seed(sid),
                           "args": fx["args"], "gain_db": fx["gain_db"], "pan": fx.get("pan", 0)})
            if k == 0 and fx.get("sdh"):
                tags.append((at, fx["sdh"]))

    if clock.missing:
        raise ValueError(f"story.json has no cue for {sorted(clock.missing)}; add them there or map them in post/sound.json `anchors`")
    ids = [s["id"] for s in sounds]
    assert len(ids) == len(set(ids)), "duplicate sound ids"
    for s in sounds:
        assert 0 <= s["at"] and s["frames"] > 0 and s["at"] + s["frames"] <= frames, s["id"]

    # Edit: story shots onto E's projects. Keys are exactly director.sequence's: id, project, first, end, then
    # transition and continuity after the first clip.
    mapped = {s["id"]: s for s in (perf or {}).get("shots", [])}
    unknown = set(mapped) - {s["id"] for s in clock.shots}
    if unknown:
        raise ValueError(f"performance names shots the story does not have: {sorted(unknown)}")
    clips = []
    for i, s in enumerate(clock.shots):
        e = mapped.get(s["id"])
        first = e["first"] if e else s["start"]
        c = {"id": s["id"], "project": e["project"] if e else f"{s['id']}.json", "first": first, "end": first + s["end"] - s["start"]}
        if e and "end" in e and e["end"] != c["end"]:
            raise ValueError(f"performance shot {s['id']} ends at {e['end']}, the story span gives {c['end']}")
        if i:
            c.update(transition={"kind": "cut", "frames": 0, "audio": "incoming"}, continuity={"camera": "reset", "subjects": {}})
        clips.append(c)

    # Titles and credits: A's text and ranges, drawn by assemble.py. Nothing here adds names.
    cards = [dict(t, kind=kind) for kind in ("titles", "credits") for t in story.get(kind, [])]
    for t in cards:
        if not 0 <= t["start"] < t["end"] <= frames:
            raise ValueError(f"{t['id']} is [{t['start']}, {t['end']})")
    resolved_titles = {"status": titles["status"], "style": titles["style"], "cards": cards,
                       "black": clock(titles["black_from"])}

    # Captions
    rows, srt, vtt = captions(lines, tags, titles["captions"], frames)
    if clock.missing:
        raise ValueError(f"story.json has no cue for {sorted(clock.missing)}")

    return dict(
        dialogue=dialogue, sounds=sorted(sounds, key=lambda s: (s["at"], s["id"])),
        film={"sequence": 1, "clips": clips}, titles=resolved_titles, captions=rows, srt=srt, vtt=vtt,
        cue_sheet={
            "film_id": "paper_boat", "status": "provisional", "fps": FPS, "frames": frames, "sample_rate": RATE, "samples_per_frame": STEP,
            "line_timing": {l["id"]: l["timing"] for l in lines},
            "ducking_lines": [l["id"] for l in lines if l["voiced"]],
            "silent_placeholder_lines": [l["id"] for l in lines if not l["voiced"]],
            "music": sheet, "quiet": quiet_rows, "beds": beds, "mix": mix,
            "unmapped_shots": [c["id"] for c in clips if c["id"] not in mapped], "captions": len(rows)})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--story", default=FILM / "story/story.json")
    ap.add_argument("--voices", default=None)
    ap.add_argument("--performance", default=None)
    a = ap.parse_args()
    voices = a.voices or (FILM / "voices/voices.json" if (FILM / "voices/voices.json").exists() else None)
    perf = a.performance or (FILM / "performance/shots.json" if (FILM / "performance/shots.json").exists() else None)
    build(a.out, a.story, voices, perf)


if __name__ == "__main__":
    main()
