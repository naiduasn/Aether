"""Reusable acting beats for cartoon projects. See director/cartoon_acting.md.

A beat is an editable integer-frame clip in library/acting/beats.json (hesitate, listen, surprise, nod, sigh). The same
clips live as a native Godot 4.7.1 AnimationLibrary in library/acting/acting.tres; `author` writes it and `import` reads
one back, both through headless Godot and data only. library/acting/cast.json maps each rig version's roles, facing,
direction-aware drawings, channel scale and timing.

A project or performance may hold beat actions:

    {"actor": "juniper", "at": "spot", "beat": "listen", "intensity": 0.8,
     "retime": {"attack": 1.0, "pause": 6, "release": 1.0}, "facing": "forward", "drop": ["head.angle", "eyes"]}

`expand` replaces each with ordinary F0 actions: offsets from the channel's value at the beat start, mirrored by facing,
scaled by intensity, and ending at that value again. It refuses a beat that would key a channel something else owns:
another key or blend, an overlapping beat, gaze, blink, ik, speech, a solve-placed cue, or a socket's chain near a
handoff. Director keeps the clock; nothing here renders.

    python -m director.cartoon_acting expand LIBRARY PROJECT.json OUT.json [--report REPORT.json]
    python -m director.cartoon_acting author [BEATS.json] OUT.tres
    python -m director.cartoon_acting import IN.tres OUT.json
"""

import argparse
import copy
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import cartoon, cartoon_godot, cartoon_perform as perform
from .revision import digest

ACTING = Path(__file__).resolve().parents[1] / "library/acting"
BEATS = ACTING / "beats.json"
CAST = ACTING / "cast.json"
TRES = ACTING / "acting.tres"
SCRIPT = Path(__file__).with_name("godot_acting") / "acting.gd"
FORMAT = 1
PLACES = 2  # keys round to 0.01, as solved keys do
# Roles a beat may move. Never the root or legs: stance and contacts stay with the walk and the solver.
ROLES = {"head", "eyes", "brow", "mouth", "ear_l", "ear_r", "body", "arm_l", "fore_l", "arm_r", "fore_r", "tail", "tail_tip"}
DRAWN = {"eyes", "mouth", "brow"}  # roles whose drawing a beat may swap, through the cast's view tables
FACINGS = {"forward": 1, "back": -1}
TIMING = {"attack": 1.0, "pause": 0, "release": 1.0}
CONTACT = 6  # frames either side of a handoff in which a socket's chain is left alone
ARM = ("arm_l", "fore_l", "paw_l")  # the chain ik solves
NAME = re.compile(r"[a-z][a-z0-9_]*")


# ---------------------------------------------------------------- clips

def frame(v, label):
    if type(v) is not int:
        raise ValueError(f"{label}: frames are integers")
    return v


def check_clip(name, clip, label="clip"):
    """An integer-frame clip: explicit rest at frame 0, increasing keys, markers hit <= hold, back at rest by the end."""
    label = f"{label} {name}"
    if not NAME.fullmatch(name):
        raise ValueError(f"{label}: clip names are lower_snake_case")
    cartoon.keys(clip, {"intent", "length", "markers", "tracks"}, label=label)
    if not isinstance(clip["intent"], str) or not clip["intent"]:
        raise ValueError(f"{label}: say what the beat plays in intent")
    n = frame(clip["length"], f"{label} length")
    marks = clip["markers"]
    if not isinstance(marks, dict) or not {"hit", "hold"} <= marks.keys():
        raise ValueError(f"{label}: markers need hit and hold")
    for k, v in marks.items():
        if not NAME.fullmatch(k) or not 0 < frame(v, f"{label} marker {k}") < n:
            raise ValueError(f"{label}: marker {k!r} must lie inside (0, {n})")
    if marks["hit"] > marks["hold"]:
        raise ValueError(f"{label}: hit comes before hold")
    if not isinstance(clip["tracks"], dict) or not clip["tracks"]:
        raise ValueError(f"{label}: expected tracks")
    for ch, rows in clip["tracks"].items():
        role, _, c = ch.partition(".")
        where = f"{label} {ch}"
        if role not in ROLES or c not in (*cartoon.BLENDED, "drawing") or (c == "drawing" and role not in DRAWN):
            raise ValueError(f"{where}: not a channel a beat may move")
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"{where}: expected keys")
        last = -1
        for r in rows:
            if not isinstance(r, list) or len(r) != 2 or frame(r[0], where) <= last or r[0] > n:
                raise ValueError(f"{where}: keys are [frame, value] at increasing frames in [0, {n}]; no duplicates")
            last = r[0]
            if c == "drawing":
                if not isinstance(r[1], str) or not NAME.fullmatch(r[1]):
                    raise ValueError(f"{where}: drawing keys name a state such as rest or wide")
            else:
                cartoon.finite(r[1], where)
        rest = "rest" if c == "drawing" else 0
        if rows[0][0] != 0 or rows[0][1] != rest or rows[-1][1] != rest:
            raise ValueError(f"{where}: start at frame 0 and end at rest ({rest!r})")
    return clip


def load_beats(path=BEATS):
    beats = cartoon.parse(Path(path).read_bytes(), str(path))
    cartoon.keys(beats, {"acting", "fps", "clips"}, label=str(path))
    if beats["acting"] != FORMAT or not cartoon.positive(beats["fps"]) or not isinstance(beats["clips"], dict):
        raise ValueError(f"{path}: expected acting {FORMAT}, integer fps and clips")
    for k, c in beats["clips"].items():
        check_clip(k, c, str(path))
    return beats


def num(v):
    v = round(v, 4) + 0.0
    return int(v) if v.is_integer() else v


def canon(clips):
    """Clips with numbers in one form, so an imported library compares equal to its source."""
    return {k: dict(c, markers=dict(sorted(c["markers"].items())),
                    tracks={ch: [[f, v if isinstance(v, str) else num(v)] for f, v in rows]
                            for ch, rows in sorted(c["tracks"].items())})
            for k, c in sorted(clips.items())}


def linear(rows, t):
    if t <= rows[0][0]:
        return rows[0][1]
    for (a, u), (b, v) in zip(rows, rows[1:]):
        if t <= b:
            return u + (v - u) * (t - a) / (b - a)
    return rows[-1][1]


def step(rows, t):
    v = rows[0][1]
    for a, u in rows:
        if a > t:
            break
        v = u
    return v


def retime(clip, attack=1.0, pause=0, release=1.0, label="beat"):
    """Stretch the attack [0, hit], hold `pause` more frames at hold, stretch the release after it. Keys round to whole
    frames; a stretch that lands two keys of one channel on one frame is refused."""
    hit, hold = clip["markers"]["hit"], clip["markers"]["hold"]

    def to(t):
        x = t * attack if t <= hit else hit * attack + t - hit if t <= hold else \
            hit * attack + hold - hit + pause + (t - hold) * release
        return math.floor(x + 0.5)

    tracks = {}
    for ch, rows in clip["tracks"].items():
        out = [[to(t), v] for t, v in rows if t <= hold]
        if pause and not ch.endswith(".drawing"):
            v = linear(rows, hold)
            if out[-1] != [to(hold), v]:  # out holds the rest key at frame 0, so it is never empty
                out.append([to(hold), v])
            out.append([to(hold) + pause, v])
        out += [[to(t), v] for t, v in rows if t > hold]
        if any(a[0] >= b[0] for a, b in zip(out, out[1:])):
            raise ValueError(f"{label}: this retime lands two {ch} keys on one frame; ease the stretch")
        tracks[ch] = out
    markers = {k: to(v) + (pause if v == hold else 0) for k, v in clip["markers"].items()}
    return tracks, markers, to(clip["length"])


# ---------------------------------------------------------------- cast

def load_cast(path=CAST):
    cast = cartoon.parse(Path(path).read_bytes(), str(path))
    cartoon.keys(cast, {"acting_cast", "rigs"}, label=str(path))
    if cast["acting_cast"] != FORMAT or not isinstance(cast["rigs"], dict):
        raise ValueError(f"{path}: expected acting_cast {FORMAT} and rigs")
    for ref in cast["rigs"]:
        rig_map(cast, ref)
    return cast


def rig_map(cast, ref, seen=()):
    """One rig version's mapping, following `base`: parts and scale merge, other fields replace."""
    if ref not in cast["rigs"]:
        raise ValueError(f"no acting map for {ref}; add it to library/acting/cast.json")
    if ref in seen:
        raise ValueError(f"cast map {ref}: base cycles")
    m = cartoon.keys(cast["rigs"][ref], (), {"base", "facing", "parts", "views", "scale", "timing"},
                     label=f"cast map {ref}")
    out = rig_map(cast, m["base"], (*seen, ref)) if "base" in m else dict(parts={}, scale={}, timing=dict(TIMING))
    out = dict(out, **{k: v for k, v in m.items() if k not in ("base", "parts", "scale", "timing")})
    out["parts"] = dict(out["parts"], **m.get("parts", {}))
    out["scale"] = dict(out["scale"], **m.get("scale", {}))
    out["timing"] = dict(out["timing"], **m.get("timing", {}))
    label = f"cast map {ref}"
    if out.get("facing") not in ("left", "right") or not isinstance(out.get("views"), dict):
        raise ValueError(f"{label}: needs facing left or right, and views")
    for role, part in out["parts"].items():
        if role not in ROLES or (part is not None and not isinstance(part, str)):
            raise ValueError(f"{label}: parts map a role to a part name or null")
    for view, table in out["views"].items():
        if view not in FACINGS or not isinstance(table, dict) or set(table) - DRAWN:
            raise ValueError(f"{label}: views are forward/back tables of {sorted(DRAWN)}")
    for ch, s in out["scale"].items():
        if cartoon.finite(s, f"{label} scale {ch}") < 0:
            raise ValueError(f"{label}: scale is not negative")
    timing(out["timing"], label)
    return out


def timing(t, label):
    cartoon.keys(t, (), set(TIMING), label=f"{label} timing")
    for k in ("attack", "release"):
        if k in t and not cartoon.finite(t[k], f"{label} {k}") > 0:
            raise ValueError(f"{label}: {k} is a positive stretch")
    if "pause" in t and (type(t["pause"]) is not int or t["pause"] < 0):
        raise ValueError(f"{label}: pause is a whole number of frames, 0 or more")
    return t


def facing_of(rig):
    """+1 for a rig drawn facing right (its tail trails left), -1 for one facing left, as the solver reads it."""
    return 1 if rig["parts"]["tail"]["at"][0] < 0 else -1


# ---------------------------------------------------------------- expansion

SOLVED = (*perform.SOLVER, "fall")


def impacts(project):
    return {n for a in project["actions"] if "fall" in a for n in a["fall"].get("impacts", [])}


def floating(spec, placed):
    return spec.get("after") in placed or spec.get("at") in placed


def base_picture(root, project, placed):
    """Director's own tracks for the ordinary actions, with solver, beat and solve-placed actions set aside."""
    ordinary = [{k: v for k, v in a.items() if k != "ease"} for a in project["actions"]
                if not any(k in a for k in (*SOLVED, "beat")) and not floating(a, placed)]
    p = dict(project, actions=ordinary, attachments=[], sounds=[])
    return cartoon.prepare(root, p, project["canvas"]["width"], project["canvas"]["height"])["picture"]


def owners(project, items, cues, frames, placed):
    """Spans [lo, hi) of actor part channels that something other than a beat owns, with the reason."""
    own = {}

    def take(actor, parts, chans, lo, hi, why):
        for p in parts:
            for c in chans:
                own.setdefault((actor, f"{p}.{c}"), []).append((lo, hi, why))

    every = (*cartoon.BLENDED, "drawing")
    for i, a in enumerate(project["actions"]):
        label = f"actions[{i}]"
        actor = a.get("actor")
        if "beat" in a or "fall" in a or "walk" in a or "breath" in a:
            continue
        if "ik" in a:
            take(actor, ARM, every, 0, frames, f"{label} ik solves the arm")
        elif floating(a, placed) or a.get("until") in placed:  # its frame is unknown until the solve: all of the film
            why = f"{label}, timed by a cue the solve places"
            if "gaze" in a or "blink" in a:
                take(actor, ["eyes"], ["drawing"], 0, frames, why)
                take(actor, ["head"] if "gaze" in a else [], ["angle"], 0, frames, why)
            else:
                pose = items[actor]["poses"].get(a.get("pose"), {})
                for part, chans in {**pose.get("joints", {}), **a.get("joints", {})}.items():
                    take(actor, [part], chans, 0, frames, why)
                take(actor, {**pose.get("drawings", {}), **a.get("drawings", {})}, ["drawing"], 0, frames, why)
        elif "gaze" in a:
            lo = perform.when(a, cues, frames, label)
            hi = perform.when({"at": a["until"]}, cues, frames, label)
            take(actor, ["head"], ["angle"], lo, hi, f"{label} gaze")
            take(actor, ["eyes"], ["drawing"], lo, hi, f"{label} gaze")
        elif "blink" in a:
            lo = perform.when(a, cues, frames, label)
            take(actor, ["eyes"], ["drawing"], lo, lo + a["blink"], f"{label} blink")
    for i, d in enumerate(project["dialogue"]):
        label = f"dialogue[{i}]"
        lo = perform.when(d, cues, frames, label)
        hi = cues.get(d["end"], d["end"]) if isinstance(d["end"], str) else d["end"]
        take(d["speaker"], ["mouth"], ["drawing"], lo, hi, f"{label} speech")
    for i, a in enumerate(project["attachments"]):
        label = f"attachments[{i}]"
        lo, hi = (0, frames) if floating(a, placed) else \
            (lambda f: (f - CONTACT, f + CONTACT + 1))(perform.when(a, cues, frames, label))
        for ref in (a["from"], a["to"]):
            actor, _, sock = ref.partition(".")
            rig = items.get(actor, {})
            if rig.get("kind") != "rig" or sock not in rig["sockets"]:
                continue
            chain, part = [], rig["sockets"][sock]["part"]
            while rig["parts"][part]["parent"] is not None:  # the root is never a beat channel
                chain.append(part)
                part = rig["parts"][part]["parent"]
            take(actor, chain, every, lo, hi, f"{label} contact at {ref}")
    return own


def expand(root, project, beats=None, cast=None):
    """Replace beat actions with ordinary F0 actions. Returns (project, report). Raises ValueError on any conflict."""
    beats = load_beats() if beats is None else beats
    cast = load_cast() if cast is None else cast
    if beats["fps"] != project["fps"]:
        raise ValueError(f"beats are authored at {beats['fps']} fps, the project runs at {project['fps']}")
    items, _ = cartoon.resolve(root, project)
    frames = project["fps"] * project["duration_s"]
    cues = dict(project["cues"])
    placed = impacts(project)
    solved = any(k in a for a in project["actions"] for k in SOLVED)
    report = dict(acting=FORMAT, sources=dict(beats=digest(beats), cast=digest(cast)), beats=[])
    if not any("beat" in a for a in project["actions"]):
        return copy.deepcopy(project), report
    picture = base_picture(root, project, placed)
    own = owners(project, items, cues, frames, placed)
    used = {}
    rows = []
    for i, a in enumerate(project["actions"]):
        if "beat" not in a:
            rows.append(copy.deepcopy(a))
            continue
        keyed, entry = beat(a, f"actions[{i}]", beats, cast, items, picture, own, used, cues, frames)
        rows += keyed
        report["beats"].append(entry)
    out = dict(copy.deepcopy(project), actions=rows)
    if solved:
        base_picture(root, out, placed)  # the generated keys pass Director's checks; the solver reads them as FK
    else:
        cartoon.prepare(root, out, out["canvas"]["width"], out["canvas"]["height"])
    return out, report


def beat(a, label, beats, cast, items, picture, own, used, cues, frames):
    cartoon.keys(a, {"actor", "beat"}, {"at", "after", "offset_frames", "intensity", "retime", "facing", "drop"},
                 label=label)
    actor = a["actor"]
    rig = items.get(actor)
    if rig is None or rig["kind"] != "rig":
        raise ValueError(f"{label}: actor {actor!r} is not a rig in refs")
    clip = beats["clips"].get(a["beat"])
    if clip is None:
        raise ValueError(f"{label}: unknown beat {a['beat']!r}; library/acting has {sorted(beats['clips'])}")
    m = rig_map(cast, rig["ref"])
    sign = 1 if m["facing"] == "right" else -1
    if "tail" in rig["parts"] and sign != facing_of(rig):
        raise ValueError(f"{label}: cast map says {rig['ref']} faces {m['facing']}, the rig faces the other way")
    start = perform.when(a, cues, frames, label)
    t = dict(m["timing"])
    use = timing(a.get("retime", {}), label)
    t.update(attack=t["attack"] * use.get("attack", 1), release=t["release"] * use.get("release", 1),
             pause=t["pause"] + use.get("pause", 0))
    intensity = cartoon.finite(a.get("intensity", 1), label)
    if not 0 <= intensity <= 2:
        raise ValueError(f"{label}: intensity lies in [0, 2]")
    facing = a.get("facing", "forward")
    if facing not in FACINGS:
        raise ValueError(f"{label}: facing is forward or back")
    sign *= FACINGS[facing]
    drop = a.get("drop", [])
    if not isinstance(drop, list) or any(d not in clip["tracks"] and not any(
            ch.startswith(f"{d}.") for ch in clip["tracks"]) for d in drop):
        raise ValueError(f"{label}: drop names this beat's channels or roles: {sorted(clip['tracks'])}")
    tracks, markers, length = retime(clip, label=label, **t)
    end = start + length
    if end >= frames:
        raise ValueError(f"{label}: the {a['beat']} beat runs to frame {end}, past the shot")
    groups, moved, absent = {}, [], []
    for ch, keys in tracks.items():
        role, _, c = ch.partition(".")
        if ch in drop or role in drop:
            continue
        part = m["parts"].get(role, role)
        if part is None:
            absent.append(ch)
            continue
        if part not in rig["parts"]:
            raise ValueError(f"{label}: {rig['ref']} has no part for role {role!r}; map it, or map it to null")
        name = f"{part}.{c}"
        for lo, hi, why in own.get((actor, name), []):
            if lo <= end and start < hi:
                raise ValueError(f"{label}: {actor} {name} in [{start}, {end}] belongs to {why} [{lo}, {hi})")
        for lo, hi, other in used.get((actor, name), []):
            if lo <= end and start <= hi:
                raise ValueError(f"{label}: {actor} {name} in [{start}, {end}] overlaps {other} [{lo}, {hi}]")
        existing = picture["tracks"].get(f"{actor}/{part}", {}).get(c, [])
        for r in existing:
            if start <= r[0] <= end or (c != "drawing" and r[0] < start <= r[0] + r[1] - 1):
                raise ValueError(f"{label}: {actor} {name} is already keyed at frame {r[0]}, inside the beat")
        used.setdefault((actor, name), []).append((start, end, label))
        moved.append(name)
        if c == "drawing":
            rest = cartoon.stepped(existing, start, picture_default(rig, part))
            rest = rest and rest.split("/", 1)[-1]
            last = object()
            for f, state in keys:
                d = rest if state == "rest" else m["views"].get(facing, {}).get(role, {}).get(state)
                if d is None and state != "rest":
                    raise ValueError(f"{label}: {rig['ref']} has no {role} drawing for {state!r} facing {facing}")
                if d is not None and d not in rig["drawings"]:
                    raise ValueError(f"{label}: cast map names missing drawing {d!r} on {rig['ref']}")
                if d != last:
                    groups.setdefault((start + f, 1), {}).setdefault("drawings", {})[part] = d
                    last = d
            continue
        v0 = cartoon.value(existing, start, 0)
        k = (sign if c in ("angle", "x") else 1) * intensity * m["scale"].get(ch, 1)
        prev = None
        for f, v in keys:
            target = v0 if v == 0 else round(v0 + k * v, PLACES) + 0.0
            if prev is None:
                at, n = start + f, 1
            elif target == prev[1]:  # a hold: the next key ramps from here
                prev = (f, target)
                continue
            else:
                at, n = start + prev[0] + 1, f - prev[0]
            groups.setdefault((at, n), {}).setdefault("joints", {}).setdefault(part, {})[c] = target
            prev = (f, target)
    out = []
    for (at, n), spec in sorted(groups.items()):
        out.append(dict(actor=actor, at=at, **({"frames": n} if n > 1 else {}), **spec))
    entry = dict(action=label, actor=actor, ref=rig["ref"], beat=a["beat"], start=start, end=end,
                 markers={k: start + v for k, v in sorted(markers.items())}, intensity=intensity, facing=facing,
                 timing=t, channels=sorted(moved), absent=sorted(absent), dropped=sorted(drop))
    return out, entry


def picture_default(rig, part):
    return rig["parts"][part]["drawing"]


# ---------------------------------------------------------------- Godot AnimationLibrary

HEADER = re.compile(r'\[gd_resource type="AnimationLibrary"( load_steps=\d+)? format=3( uid="uid://[a-z0-9]+")?\]')
SECTION = re.compile(r'\[(sub_resource type="Animation" id="[A-Za-z0-9_]+"|resource)\]')


def trusted(text, label):
    """A text AnimationLibrary of Animation sub-resources only: no external resources, scripts or objects."""
    lines = text.splitlines()
    if not lines or not HEADER.fullmatch(lines[0]):
        raise ValueError(f"{label}: expected a text AnimationLibrary resource")
    for n, line in enumerate(lines[1:], 2):
        line = line.strip()
        if SECTION.fullmatch(line):
            continue
        # Ignore quoted intent text and values when checking constructor names.
        code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', line)
        calls = set(re.findall(r"\b(\w+)\s*\(", code))
        if (line.startswith("[") or re.match(r"script\s*=", line) or
                calls - {"Color", "NodePath", "PackedFloat32Array", "SubResource"} or
                re.search(r"\b(ExtResource|Resource|Object)\b", code)):
            raise ValueError(f"{label}:{n}: only Animation value tracks are read, not {line[:60]!r}")


def godot(mode, src, fps):
    """Run the pinned Godot headless on one data file. No window, renderer or scene."""
    binary = cartoon_godot.runtime()
    with TemporaryDirectory(prefix="aether-acting-") as tmp:
        tmp = Path(tmp)
        shutil.copy(SCRIPT, tmp / SCRIPT.name)
        if mode == "import":
            text = Path(src).read_text()
            trusted(text, str(src))
            (tmp / "in.tres").write_text(text)
        else:
            shutil.copy(src, tmp / "in.json")
        (tmp / "home").mkdir()
        out = tmp / ("out.json" if mode == "import" else "out.tres")
        done = subprocess.run([str(binary), "--headless", "--path", str(tmp), "--script", str(tmp / SCRIPT.name), "--",
                               mode, str(tmp / ("in.tres" if mode == "import" else "in.json")), str(out), str(fps)],
                              env=dict(os.environ, HOME=str(tmp / "home")), capture_output=True, text=True,
                              timeout=cartoon_godot.TIMEOUT_S)
        errors = [l for l in done.stderr.splitlines() if l.startswith(("ERROR:", "SCRIPT ERROR:"))]
        if done.returncode or errors or not out.is_file():
            raise ValueError(f"Godot {mode} failed ({done.returncode}): {done.stderr[-2000:]}")
        return out.read_bytes()


def import_library(path, fps=24):
    """Read a Godot AnimationLibrary into integer-frame clips. Refuses anything Director would play differently."""
    path = Path(path)
    if type(fps) is not int or fps <= 0:
        raise ValueError("expected a positive integer fps")
    raw = json.loads(godot("import", path, fps))
    if not raw:
        raise ValueError("empty AnimationLibrary")
    clips = {}

    def whole(t, where):
        f = round(t * fps)
        if abs(t * fps - f) > 1e-3:
            raise ValueError(f"{where}: time {t} is not a whole frame at {fps} fps")
        return f

    for name, a in sorted(raw.items()):
        where = f"{path.name} {name}"
        if a["loop"] != 0:
            raise ValueError(f"{where}: a beat does not loop")
        tracks = {}
        for t in a["tracks"]:
            node, _, prop = t["path"].partition(":")
            ch = f"{node}.{prop}"
            w = f"{where} {t['path']}"
            if t["type"] != 0 or not t["enabled"]:
                raise ValueError(f"{w}: only enabled value tracks are read")
            if ch in tracks:
                raise ValueError(f"{w}: two tracks for one channel")
            rows = [[whole(k[0], w), k[1]] for k in t["keys"]]
            if not rows:
                raise ValueError(f"{w}: empty animation track")
            if prop == "drawing":
                if t["update"] != 1 or t["interp"] != 0:
                    raise ValueError(f"{w}: a drawing track updates discretely")
                ok = all(s == step(rows, f) for f, s in enumerate(t["samples"]))
            else:
                if t["interp"] != 1 or t["update"] != 0 or any(k[2] != 1 for k in t["keys"]) or \
                        any(type(r[1]) not in (int, float) for r in rows):
                    raise ValueError(f"{w}: a moving track is linear and continuous, with plain transitions")
                ok = all(abs(s - linear(rows, f)) <= 1e-4 for f, s in enumerate(t["samples"]))
            if not ok:
                raise ValueError(f"{w}: Godot plays these keys differently from Director")
            tracks[ch] = rows
        clip = dict(intent=a["intent"], length=whole(a["length"], where),
                    markers={k: whole(v, f"{where} marker {k}") for k, v in a["markers"].items()}, tracks=tracks)
        clips[name] = check_clip(name, canon({name: clip})[name], str(path))
    return clips


def author(beats_path, out):
    """Write the clips as a native AnimationLibrary, then read it back and require the same clips."""
    beats = load_beats(beats_path)
    with TemporaryDirectory(prefix="aether-acting-") as tmp:
        src = Path(tmp) / "beats.json"
        src.write_text(json.dumps(dict(fps=beats["fps"], clips=canon(beats["clips"]))))
        data = godot("author", src, beats["fps"])
        staged = Path(tmp) / "acting.tres"
        staged.write_bytes(data)
        if import_library(staged, beats["fps"]) != canon(beats["clips"]):
            raise ValueError("the authored AnimationLibrary does not read back as the same clips")
    Path(out).write_bytes(data)
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(prog="director.cartoon_acting")
    sub = ap.add_subparsers(dest="command", required=True)
    e = sub.add_parser("expand")
    e.add_argument("library")
    e.add_argument("project")
    e.add_argument("out")
    e.add_argument("--report")
    w = sub.add_parser("author")
    w.add_argument("paths", nargs="+", metavar="[BEATS.json] OUT.tres")
    r = sub.add_parser("import")
    r.add_argument("tres")
    r.add_argument("out")
    r.add_argument("--fps", type=int, default=24)
    a = ap.parse_args(argv)
    try:
        if a.command == "expand":
            project = cartoon.parse(Path(a.project).read_bytes(), a.project)
            out, report = expand(Path(a.library), project)
            Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
            if a.report:
                Path(a.report).write_text(json.dumps(report, indent=1) + "\n")
        elif a.command == "author":
            if len(a.paths) > 2:
                ap.error("author takes [BEATS.json] OUT.tres")
            author(a.paths[0] if len(a.paths) == 2 else BEATS, a.paths[-1])
        else:
            clips = import_library(a.tres, a.fps)
            Path(a.out).write_text(json.dumps(dict(acting=FORMAT, fps=a.fps, clips=clips), indent=1) + "\n")
    except (ValueError, KeyError, OSError) as err:
        print(f"invalid: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
