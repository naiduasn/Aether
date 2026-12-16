"""Performance authoring and shot assembly for "The Paper Boat" (1.5E). Draft, untested.

    python -B examples/paper_boat/performance/build.py source OUT [--story S] [--shot ID ...] [inputs]
    python -B examples/paper_boat/performance/build.py bake LIBRARY OUT [--story S] [--shot ID ...] [--unlock ID ...] [inputs]
    python -B examples/paper_boat/performance/build.py lock OUT ID [ID ...]

    inputs: --anchors B art/anchors.json (cartoon_kit form, sockets per set ref)
            --voices  D dialogue.json (F0 dialogue entries, or {dialogue, refs})
            --sound   F sound plan ({sounds, mouth_overrides} in F0 form; dialogue stays D's / the story's)
            --boards  C OUT/shot_plan.json ({shots: [{id, camera}]}, used where performance.json has no camera)

Reads A's story/story.json (the shared clock: shots, lines, cues, contacts) and performance.json (E's acting), and
writes one plain F0 project per story shot on the absolute film clock.

`source` is pure data, no Library: OUT/source/ID.json holds {project, views, camera} for each shot. The project is
blocking (stance, walks, breath, blinks), IK reaches, gaze, beats, poses with torso follow-through, the carriers
that own floating and swapped props, attachments derived from the story's contacts, and the full dialogue plan.

`bake` runs the 1.4 chain per shot, the same order as examples/biscuit/short_check.py: cartoon_acting.expand, the
Godot contact bake (cartoon_perform.bake_scene), cartoon_face.expand with the views, cartoon_camera.direct with the
plan. It writes OUT/ID.json, OUT/sequence.json (one clip per story shot, ids and order equal to story.json, first ==
start, end == end, cuts with audio "incoming"), OUT/shots.json ({shots: [{id, project, first, end}]}, for post's
--performance) and OUT/report.json. Card shots (title, credits) get an unbaked, actor-free project for post to dress.

Locked shots: performance/locks.json pins each locked shot's source digest and baked SHA-256. A locked shot whose
source changed (story retimed, acting edited, input file changed) is refused unless --unlock names it. A locked shot
whose OUT/ID.json still matches is left untouched; a missing one is rebaked and must reproduce the pinned SHA.
`lock` pins shots from an existing OUT.

Every frame written is absolute. Ownership is checked before any bake: see check_ownership.
"""

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT)]

FPS, RATE, FRAMES = 24, 48000, 7200
STAGE = [0, 0, 960, 540]
STORY = HERE.parent / "story" / "story.json"
LOCKS = HERE / "locks.json"
CAST = ROOT / "library" / "acting" / "cast.json"
BEATS = ROOT / "library" / "acting" / "beats.json"
CARD = "card"
ACTORS = ("milo", "juniper")
BREATH = {"milo": {"angle": 0.5, "every": 60}, "juniper": {"angle": 0.6, "every": 52}}
BLINK_EVERY = {"milo": 86, "juniper": 74}
PAN = {"milo": -0.15, "juniper": 0.15}
IK_CHAIN = ("arm_l", "fore_l", "paw_l")
# Torso follow-through: the body leads, the head follows, the light parts drag and overshoot, then settle.
LAG = {"body": 0, "arm_r": 1, "head": 2, "brow": 3, "tail": 3, "ear_l": 4, "ear_r": 5}
OVERSHOOT, SETTLE = {"ear_l", "ear_r", "tail", "brow"}, 4
VIEWS = ("profile", "quarter", "front")


def read(path):
    return json.loads(Path(path).read_text())


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1) + "\n")


# ---------- inputs ----------

def load_story(path):
    """A's minimal contract, checked: one absolute clock, contiguous half-open shots, lines inside one shot."""
    s = read(path)
    if (s.get("film_id"), s.get("fps"), s.get("frames"), s.get("sample_rate")) != ("paper_boat", FPS, FRAMES, RATE):
        raise ValueError(f"{path}: expected paper_boat at {FPS} fps, {FRAMES} frames, {RATE} Hz")
    edge = 0
    for sh in s["shots"]:
        if sh["start"] != edge or sh["end"] <= sh["start"]:
            raise ValueError(f"shot {sh['id']}: [{sh['start']}, {sh['end']}) does not continue from {edge}")
        edge = sh["end"]
    if edge != FRAMES:
        raise ValueError(f"shots end at {edge}, not {FRAMES}")
    for ln in s["lines"]:
        if ln["speaker"] not in ACTORS or not any(sh["start"] <= ln["start"] < ln["end"] <= sh["end"] for sh in s["shots"]):
            raise ValueError(f"line {ln['id']}: unknown speaker or not inside one shot")
    for name, f in s["cues"].items():
        if not 0 <= f < FRAMES:
            raise ValueError(f"cue {name}: {f} is off the clock")
    return s


def facings():
    """+1 for a right-facing rig, -1 for a left-facing one, from the acting cast map (with `base` inheritance)."""
    rigs = read(CAST)["rigs"]

    def side(ref):
        r = rigs[ref]
        return r.get("facing") or side(r["base"])
    return {ref: 1 if side(ref) == "right" else -1 for ref in rigs}


def beat_lengths():
    return {k: (c["length"], {t.split(".")[0] + "." + t.split(".")[1] for t in c["tracks"]}) for k, c in read(BEATS)["clips"].items()}


def cue_table(story):
    cues = dict(story["cues"])
    for ln in story["lines"]:
        cues[ln["id"]], cues[ln["id"] + ".end"] = ln["start"], ln["end"]
    return cues


TIME = re.compile(r"([a-z0-9_]+(?:\.end)?)([+-]\d+)?")


def film_frame(v, cues, label):
    m = TIME.fullmatch(v) if isinstance(v, str) else None
    if not m or m[1] not in cues:
        raise ValueError(f"{label}: unknown cue {v!r}")
    return cues[m[1]] + int(m[2] or 0)


def frame(v, shot, cues, label):
    """Local integer or cue[+-N], to an absolute frame inside the shot."""
    f = shot["start"] + v if isinstance(v, int) else film_frame(v, cues, label)
    if not shot["start"] <= f < shot["end"]:
        raise ValueError(f"{label}: {v!r} is frame {f}, outside {shot['id']} [{shot['start']}, {shot['end']})")
    return f


# ---------- prop ownership on the film clock ----------

def water(socket):
    return "float.hold" if socket == "room.water" else socket


def owners(story, perf):
    """Each prop's owner changes as (frame, from, to, why), from the story's prop contacts plus E's swaps.
    Contacts to or from room.water go to the float carrier. A swap sends `out` to the stash and brings `in` from the
    stash to wherever `out` was. Raises on a contact whose `from` is not the current owner."""
    cues = cue_table(story)
    events = {}
    for c in story.get("contacts", []):
        if c["kind"] == "prop":
            events.setdefault(c["prop"], []).append([c["frame"], water(c["from"]), water(c["to"]), c["id"]])
    swaps = [(film_frame(sw["at"], cues, f"swap {sw['out']}"), sw) for sw in perf.get("swaps", [])]
    ins = {sw["in"] for _, sw in swaps}
    for f, sw in swaps:
        events.setdefault(sw["out"], []).append([f, None, "stash.hold", f"swap_{sw['out']}"])
    timeline = {}

    def walk(prop):
        ev = sorted(events.get(prop, []), key=lambda e: e[0])
        cur = "stash.hold" if prop in ins else (ev[0][1] if ev else None)
        rows = [(0, cur)]
        for f, src, dst, why in ev:
            if src is not None and src != cur:
                raise ValueError(f"{prop}: {why} at {f} takes it from {src}, but {cur} holds it")
            rows.append((f, dst, cur, why))
            cur = dst
        timeline[prop] = rows

    for prop in [p for p in events if p not in ins]:
        walk(prop)
    for f, sw in swaps:
        held = owner_at(timeline[sw["out"]], f - 1)
        events.setdefault(sw["in"], []).append([f, "stash.hold", held, f"swap_{sw['in']}"])
    for prop in ins:
        walk(prop)
    return timeline


def owner_at(rows, f):
    cur = rows[0][1]
    for r in rows[1:]:
        if r[0] <= f:
            cur = r[1]
    return cur


# ---------- one shot ----------

def mark_actions(actor, block, shot, cues, ground, offstage, label):
    """Stance from frame 0 (so the cut's first frame is already set), breath, and an optional walk with footfall cues."""
    x = block["x"] if block else offstage
    out = [{"actor": actor, "at": 0, "pose": "stand", "joints": {"root": {"x": x, "y": ground}}},
           {"actor": actor, "at": 0, "breath": dict(BREATH[actor])}]
    extra = {}
    if block and "walk" in block:
        a, u, every = frame(block["at"], shot, cues, label), frame(block["until"], shot, cues, label), block["every"]
        if (u - a) % every or u <= a:
            raise ValueError(f"{label}: walk [{a}, {u}) is not a whole number of {every}-frame steps")
        names = [f"{shot['id']}_{actor}_{k}" for k in range(1, (u - a) // every)] + [f"{shot['id']}_{actor}_stop"]
        extra = {n: a + every * (k + 1) for k, n in enumerate(names)}
        out.append({"actor": actor, "at": a, "walk": {"to_x": block["walk"], "every": every, "sync": names}, "until": u})
    return out, extra


def at_or_preroll(v, shot, cues, label):
    """Local 0 means 'already so when the shot opens': key it at film frame 0."""
    return 0 if v == 0 else frame(v, shot, cues, label)


def act_actions(a, poses, sign, state, f, label):
    """A pose or explicit keys, mirrored for facing, with optional follow-through: parts land in LAG order and the
    light parts overshoot by a quarter of their move, then settle. Returns F0 actions and the keyed (channel, frame)."""
    pose = copy.deepcopy(poses[a["act"]]) if "act" in a else {}
    if "act" in a and a["act"] not in poses:
        raise ValueError(f"{label}: unknown pose {a['act']!r}")
    joints = {p: dict(pose.get("joints", {}).get(p, {}), **c) for p, c in a.get("joints", {}).items()}
    joints = dict(pose.get("joints", {}), **joints)
    drawings = dict(pose.get("drawings", {}), **a.get("drawings", {}))
    for role in a.get("drop", []):
        joints.pop(role, None)
        drawings.pop(role, None)
    n, ease, follow = a.get("frames", 1), a.get("ease", "sine_in_out"), a.get("follow", False)
    groups, keyed = {}, []
    for part, chans in joints.items():
        for c, v in chans.items():
            v = v * sign if c in ("angle", "x") else v
            prev = state.get((part, c), 0)
            lag = LAG.get(part, 0) if follow else 0
            rows = [(f + lag, n, v)]
            if follow and part in OVERSHOOT and v != prev:
                rows = [(f + lag, n, round(v + 0.25 * (v - prev), 3)), (f + lag + n, SETTLE, v)]
            for at, k, val in rows:
                groups.setdefault((at, k), {}).setdefault(part, {})[c] = val
                keyed.append((f"{part}.{c}", at, at + k))
            state[(part, c)] = v
    out = [{"actor": a["actor"], "at": at, "joints": j, "frames": k, "ease": ease} for (at, k), j in sorted(groups.items())]
    if drawings:
        out.append({"actor": a["actor"], "at": f, "drawings": drawings})
        keyed += [(f"{p}.drawing", f, f + 1) for p in drawings]
        state.update({(p, "drawing"): d for p, d in drawings.items()})
    return out, keyed


def gaze_target(look):
    if isinstance(look, list):
        return look
    if look in ACTORS:
        return {"part": f"{look}.head", "offset": [0, -30]}
    return {"prop": look}


def view_keys(turns, shot, cues, label):
    """{"at", "turn": view} keys to cartoon_face keys through neighbouring views, one breakdown per 2 frames."""
    cur, out = "profile", []
    for t in turns:
        f, goal = frame(t["at"], shot, cues, label), t["turn"]
        if goal not in VIEWS or goal == cur:
            raise ValueError(f"{label}: turn to {goal!r} from {cur!r}")
        step = 1 if VIEWS.index(goal) > VIEWS.index(cur) else -1
        for k, i in enumerate(range(VIEWS.index(cur) + step, VIEWS.index(goal) + step, step)):
            if out and f + 2 * k <= out[-1]["at"]:
                raise ValueError(f"{label}: turn at {f} overlaps the previous one")
            out.append({"at": f + 2 * k, "view": VIEWS[i]})
        cur = goal
    if out and out[-1]["at"] >= shot["end"]:
        raise ValueError(f"{label}: a turn runs past the shot")
    return out


def camera_plan(keys, shot, cues, label, refs):
    out = []
    for i, k in enumerate(keys):
        k = dict(k)
        if "at" in k:
            k["at"] = frame(k["at"], shot, cues, f"{label} key {i}")
        for s in k.get("frame", {}).get("subjects", {}):
            if s not in refs:
                raise ValueError(f"{label}: camera subject {s!r} is not in this shot")
        out.append(k)
    shots = [{"name": f"before_{shot['id']}", "at": 0, "keep": True}] if shot["start"] else []
    shots.append({"name": shot["id"], "at": shot["start"], "keys": out})
    return {"cartoon_camera": 1, "bounds": STAGE, "defaults": {"safe": 0.05, "headroom": 0.08, "max_zoom": 3.4},
            "shots": shots}


def dialogue_plan(story, voices):
    """D's dialogue (F0 entries plus refs) when given; else one clip per story line, ref dialogue/LINE@1, refs key ==
    line id, so Director's instance is line_<n>_<line id> as delivery expects."""
    if voices:
        v = read(voices)
        rows, refs = (v, {}) if isinstance(v, list) else (v["dialogue"], v.get("refs", {}))
    else:
        rows = [{"speaker": ln["speaker"], "clip": ln["id"], "at": ln["start"], "end": ln["end"], "pan": PAN[ln["speaker"]]}
                for ln in story["lines"]]
        refs = {}
    refs = {r["clip"]: refs.get(r["clip"], f"dialogue/{r['clip']}@1") for r in rows}
    lines = {ln["id"]: ln for ln in story["lines"]}
    for r in rows:
        ln = lines.get(r["clip"])
        if not ln or (r["at"], r["end"], r["speaker"]) != (ln["start"], ln["end"], ln["speaker"]):
            raise ValueError(f"dialogue {r['clip']}: does not match story line timing or speaker")
    return rows, refs


def source(story, perf, shot, ctx):
    """One shot's {project, views, camera} and its ownership report. Pure data."""
    sid, label = shot["id"], f"shot {shot['id']}"
    cues, stage = ctx["cues"], perf["stage"]
    rows, line_refs = ctx["dialogue"]
    base = {"cartoon": 1, "title": f"The Paper Boat · {sid}", "description": shot["action"], "fps": FPS,
            "sample_rate": RATE, "duration_s": FRAMES // FPS, "time_unit": "source_frame",
            "canvas": {"width": STAGE[2], "height": STAGE[3], "background": "#cde8f2"},
            "refs": dict(line_refs), "props": {}, "cues": dict(story["cues"]),
            "camera": [{"at": 0, "center": [480, 270], "zoom": 1.0}], "attachments": [],
            "dialogue": copy.deepcopy(rows), "mouth_overrides": {}, "sounds": [], "actions": []}
    if ctx["sound"]:
        base.update(copy.deepcopy({k: v for k, v in ctx["sound"].items() if k in ("sounds", "mouth_overrides")}))
    if shot["set"] == CARD:
        return dict(project=base, views={}, camera=None), {"card": True}
    sp = ctx["perf_shots"].get(sid)
    warnings = [] if sp else [f"{sid}: no authored performance; both actors stand on default marks"]
    sp = sp or {"blocking": {"milo": {"x": 404}, "juniper": {"x": 532}}, "props": []}
    p = base
    sset = story["sets"][shot["set"]]
    evening = "evening_ref" in sset and shot["start"] >= story["cues"]["evening_open"]
    room = sset["evening_ref"] if evening else sset["ref"]
    anchors = dict(stage["anchors"], **ctx["anchors"].get(room, {}).get("sockets", {}))
    p["refs"].update({"room": room, **{a: story["cast"][a]["ref"] for a in ACTORS}})
    for prop in sp.get("props", []):
        p["refs"][prop] = story["props"][prop]["ref"]
    timeline, s0, s1 = ctx["owners"], shot["start"], shot["end"]
    held = {prop: owner_at(timeline[prop], s0 - 1) if prop in timeline else None for prop in sp.get("props", [])}
    for prop, o in held.items():
        if o is None:
            raise ValueError(f"{label}: {prop} has no owner in the story's contacts")
        p["props"][prop] = o
    for prop in held:
        for r in timeline[prop][1:]:
            if s0 <= r[0] < s1:
                p["attachments"].append({"prop": prop, "from": r[2], "to": r[1], "at": r[0]})
    sockets = set(held.values()) | {m["to"] for m in p["attachments"]}
    carriers = [c for c in ("float", "stash") if any(s.startswith(c + ".") for s in sockets) or (c == "float" and "float" in sp)]
    for c in carriers:
        p["refs"][c] = perf["carriers"][c]["ref"]
    for m in p["attachments"]:  # ponytail: actor sockets on the rigs are checked by the bake, not here
        if m["to"].split(".")[0] not in p["refs"]:
            raise ValueError(f"{label}: {m['prop']} goes to {m['to']}, which is not in this shot")

    acts, keyed, blinks_block = [], {a: [] for a in ACTORS}, {a: [] for a in ACTORS}
    for actor in ACTORS:
        a_out, extra = mark_actions(actor, sp["blocking"].get(actor), shot, cues, stage["ground_y"], stage["offstage_x"],
                                    f"{label} {actor} blocking")
        acts += a_out
        p["cues"].update(extra)
    if "float" in carriers:
        wx, wy = anchors["water"]
        keys = sp.get("float") or [[0, 0, 0, 0, 1]]
        for i, (at, dx, dy, ang, n) in enumerate(keys):
            f = at_or_preroll(at, shot, cues, f"{label} float[{i}]")
            acts.append({"actor": "float", "at": f, "joints": {"root": {"x": wx + dx, "y": wy + dy, "angle": ang}},
                         "frames": n, "ease": "sine_in_out"})
    for c in carriers:  # depth is stepped: the float sits behind B's water lip for the whole film
        acts.append({"actor": c, "at": 0, "joints": {"root": {"z": perf["carriers"][c]["z"]}}})
    if "stash" in carriers:
        acts.append({"actor": "stash", "at": 0, "joints": {"root": {"x": -600, "y": stage["ground_y"]}}, "frames": 1})

    gazes = {a: [] for a in ACTORS}
    for i, g in enumerate(sp.get("gaze", [])):
        lab = f"{label} gaze[{i}]"
        f, u = at_or_preroll(g["at"], shot, cues, lab), frame(g["until"], shot, cues, lab)
        if isinstance(g["look"], str) and g["look"] not in p["refs"]:
            raise ValueError(f"{lab}: looks at {g['look']!r}, which is not in this shot")
        acts.append({"actor": g["actor"], "at": f, "until": u,
                     "gaze": {"target": gaze_target(g["look"]), "lead": g.get("lead", 2), "frames": g.get("frames", 6)}})
        gazes[g["actor"]].append((f, u))
    facing = ctx["facing"]
    state = {a: {} for a in ACTORS}
    yields = []
    for i, a in enumerate(sp.get("acts", [])):
        lab = f"{label} acts[{i}]"
        f = at_or_preroll(a["at"], shot, cues, lab)
        # Gaze owns head and eyes, speech owns the mouth: a pose that would run into either yields those roles.
        reach = f + a.get("frames", 1) + max(LAG.values()) + SETTLE
        drop = set(a.get("drop", []))
        if any(g0 < reach and f < g1 for g0, g1 in gazes[a["actor"]]):
            drop |= {"head", "eyes"}
        if any(ln["speaker"] == a["actor"] and ln["start"] < reach and f < ln["end"] for ln in story["lines"]):
            drop.add("mouth")
        if drop - set(a.get("drop", [])):
            yields.append([lab, sorted(drop - set(a.get("drop", [])))])
        out, k = act_actions(dict(a, drop=sorted(drop)), perf["poses"], facing[p["refs"][a["actor"]]], state[a["actor"]], f, lab)
        acts += out
        keyed[a["actor"]] += [(c, s, e, lab) for c, s, e in k]
    iks = {a: [] for a in ACTORS}
    for i, a in enumerate(sorted(sp.get("ik", []), key=lambda a: (a["actor"], at_or_preroll(a["at"], shot, cues, label)))):
        lab = f"{label} ik[{a['actor']}]"
        f = at_or_preroll(a["at"], shot, cues, lab)
        path = []
        for pt in a["path"]:
            if isinstance(pt, dict) and "anchor" in pt:
                pt = {"socket": f"room.{pt['anchor']}", "offset": pt.get("offset", [0, 0])}
            elif isinstance(pt, dict) and "at" in pt:
                pt = dict(pt, at=frame(pt["at"], shot, cues, lab))
            path.append(pt)
        row = {"actor": a["actor"], "at": f, "ik": "arm_l", "frames": a["frames"], "ease": a.get("ease", "sine_in_out"), "path": path}
        if "behind" in a:
            row["behind"] = a["behind"]
        acts.append(row)
        iks[a["actor"]].append((f, f + a["frames"]))
    beats = {a: [] for a in ACTORS}
    for i, b in enumerate(sp.get("beats", [])):
        lab = f"{label} beats[{i}]"
        f = frame(b["at"], shot, cues, lab)
        acts.append(dict({k: v for k, v in b.items() if k != "at"}, at=f))
        length, tracks = ctx["beats"][b["beat"]]
        rt = b.get("retime", {})
        # ponytail: conservative span (slowest cast timing 1.25, +3 pause); cartoon_acting's own report is exact
        span = math.ceil(length * 1.25 * max(rt.get("attack", 1), rt.get("release", 1))) + rt.get("pause", 0) + 3
        drop = set(b.get("drop", []))
        beats[b["actor"]].append((f, f + span, {t for t in tracks if t.split(".")[0] not in drop}, lab))
    views = {}
    for actor, turns in sp.get("views", {}).items():
        views[actor] = view_keys(turns, shot, cues, f"{label} views {actor}")

    errors = check_ownership(shot, story, keyed, iks, gazes, beats)
    for actor in ACTORS:  # blinks where nothing else owns the eyes
        if actor not in sp["blocking"]:
            continue
        eyes = sorted((a["at"], a["drawings"]["eyes"]) for a in acts if a["actor"] == actor and "eyes" in a.get("drawings", {}))
        busy = [(s - 8, s + 8) for s, _ in eyes] + [(s, e) for s, e, t, _ in beats[actor] if "eyes.drawing" in t]
        f = s0 + 20 + (11 if actor == "juniper" else 0)
        while f + 8 < s1:
            shown = ([d for s, d in eyes if s <= f] or ["eyes_front"])[-1]
            if shown == "eyes_front" and not any(a <= f < b for a, b in busy):
                acts.append({"actor": actor, "at": f, "blink": 3})
                blinks_block[actor].append(f)
            f += BLINK_EVERY[actor]
    for c in story.get("contacts", []):
        if s0 <= c["frame"] < s1:
            for end in (c["from"], c["to"]):
                who = end.split(".")[0]
                if who in ACTORS and end.endswith("paw_l") and not any(c["frame"] - 40 <= e <= c["frame"] for _, e in iks[who]):
                    warnings.append(f"{sid}: contact {c['id']} at {c['frame']} has no {who} reach landing in the 40 frames before it")
    for ln in story["lines"]:
        if s0 <= ln["start"] < s1 and ln["speaker"] not in sp["blocking"]:
            warnings.append(f"{sid}: {ln['speaker']} speaks {ln['id']} offstage")
    if errors:
        raise ValueError("ownership:\n  " + "\n  ".join(errors))
    p["actions"] = acts
    plan_keys = sp.get("camera") or ctx["boards"].get(sid) or [
        {"frame": {"subjects": {a: "root" for a in ACTORS if a in sp["blocking"]}}}]
    camera = camera_plan(plan_keys, shot, cues, label, p["refs"])
    report = {"owners": {prop: [[s0, held[prop]]] + [[m["at"], m["to"]] for m in p["attachments"] if m["prop"] == prop] for prop in held},
              "actors": {a: {"ik": iks[a], "gaze": gazes[a], "beats": [x[:2] for x in beats[a]], "blinks": blinks_block[a],
                             "keys": len(keyed[a])} for a in ACTORS},
              "carriers": carriers, "room": room, "yields": yields, "warnings": warnings}
    return dict(project=p, views=views, camera=camera), report


def check_ownership(shot, story, keyed, iks, gazes, beats):
    """One writer per channel at a time. IK owns the arm chain for the whole film; gaze owns head.angle and eyes over
    [at, until); speech owns the speaker's mouth over its line; a beat owns its tracks over its span; two pose keys
    may not land on one channel and frame; no key may spill past the shot."""
    errors = []
    for actor in ACTORS:
        seen = {}
        for c, s, e, lab in keyed[actor]:
            part = c.split(".")[0]
            if (c, s) in seen:
                errors.append(f"{lab}: {actor} {c} keyed twice at {s} (also {seen[(c, s)]})")
            seen[(c, s)] = lab
            if e > shot["end"]:
                errors.append(f"{lab}: {actor} {c} lands at {e}, past the shot end {shot['end']}")
            if iks[actor] and part in IK_CHAIN:
                errors.append(f"{lab}: {actor} {c} is owned by IK in this shot")
            if c in ("head.angle", "eyes.drawing") and any(a <= s < u for a, u in gazes[actor]):
                errors.append(f"{lab}: {actor} {c} at {s} is owned by gaze; drop it from the act")
            if c == "mouth.drawing" and any(ln["speaker"] == actor and ln["start"] <= s < ln["end"] for ln in story["lines"]):
                errors.append(f"{lab}: {actor} mouth at {s} is owned by speech")
            for a, b, tracks, blab in beats[actor]:
                if c in tracks and a <= s < b:
                    errors.append(f"{lab}: {actor} {c} at {s} is inside {blab}")
        spans = beats[actor]
        for i, (a, b, t, lab) in enumerate(spans):
            for a2, b2, t2, lab2 in spans[i + 1:]:
                if a < b2 and a2 < b and t & t2:
                    errors.append(f"{lab} overlaps {lab2} on {sorted(t & t2)}")
            if b > shot["end"]:
                errors.append(f"{lab}: may run to {b}, past the shot end {shot['end']}")
            if iks[actor] and any(x.split(".")[0] in IK_CHAIN for x in t):
                errors.append(f"{lab}: keys the IK arm; add 'arm_l' to drop")
            if any(x in ("head.angle", "eyes.drawing") and any(ga < b and a < gu for ga, gu in gazes[actor]) for x in t):
                errors.append(f"{lab}: overlaps a gaze; drop head and eyes")
    return errors


def context(story_path, anchors=None, voices=None, sound=None, boards=None):
    story = load_story(story_path)
    perf = read(HERE / "performance.json")
    ids = {s["id"] for s in story["shots"]}
    stale = [s["id"] for s in perf["shots"] if s["id"] not in ids]
    if stale:
        raise ValueError(f"performance.json has shots the story does not: {stale}")
    b = read(boards) if boards else {"shots": []}
    return dict(story=story, perf=perf, cues=cue_table(story), owners=owners(story, perf), facing=facings(),
                beats=beat_lengths(), perf_shots={s["id"]: s for s in perf["shots"]},
                anchors=read(anchors)["items"] if anchors else {}, dialogue=dialogue_plan(story, voices),
                sound=read(sound) if sound else None, boards={s["id"]: s["camera"] for s in b["shots"] if s.get("camera")},
                inputs={k: digest(read(v)) if v else None for k, v in
                        dict(anchors=anchors, voices=voices, sound=sound, boards=boards).items()})


def pick(story, only):
    unknown = set(only or ()) - {s["id"] for s in story["shots"]}
    if unknown:
        raise ValueError(f"unknown shots {sorted(unknown)}")
    return [s for s in story["shots"] if not only or s["id"] in only]


def cmd_source(out, story_path, only=None, **inputs):
    ctx = context(story_path, **inputs)
    out, reports = Path(out), {}
    for shot in pick(ctx["story"], only):
        bundle, reports[shot["id"]] = source(ctx["story"], ctx["perf"], shot, ctx)
        write(out / "source" / f"{shot['id']}.json", bundle)
    write(out / "source" / "report.json", reports)
    warn = [w for r in reports.values() for w in r.get("warnings", [])]
    print(f"wrote {len(reports)} shot sources to {out / 'source'}; {len(warn)} warnings")
    for w in warn:
        print("  warning:", w)
    return ctx, reports


# ---------- bake ----------

def direct(library, bundle, shot):
    """The 1.4 chain on one shot. Sound is left out of the bake and restored on the result."""
    from director import cartoon_acting, cartoon_camera, cartoon_face
    from examples.biscuit.film_check import bake, lock
    p = copy.deepcopy(bundle["project"])
    full = {k: p[k] for k in ("duration_s", "dialogue", "sounds", "mouth_overrides")}
    # ponytail: bake only up to the shot's end (late shots still bake from 0); upgrade: a shot-local clock shifted back
    secs = -(-shot["end"] // FPS)
    p["duration_s"], p["sounds"] = secs, []
    p["dialogue"] = [dict(d, end=min(d["end"], secs * FPS)) for d in p["dialogue"] if d["at"] < secs * FPS]
    p = lock(library, p)
    expanded, beats = cartoon_acting.expand(library, p)
    baked, _ = bake(library, expanded)
    faced, faces = cartoon_face.expand(library, baked, bundle["views"])
    final, cam = cartoon_camera.direct(library, faced, bundle["camera"])
    final.update(full)
    return final, dict(beats=beats, faces=digest(faces), camera=dict(cuts=cam.get("cuts"), keys=cam.get("camera_keys"),
                                                                       moving=cam.get("moving_frames")))


def sequence(story):
    clips = []
    for i, s in enumerate(story["shots"]):
        c = {"id": s["id"], "project": f"{s['id']}.json", "first": s["start"], "end": s["end"]}
        if i:
            c.update(transition={"kind": "cut", "frames": 0, "audio": "incoming"}, continuity={"camera": "reset", "subjects": {}})
        clips.append(c)
    return {"sequence": 1, "clips": clips}


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cmd_bake(library, out, story_path, only=None, unlock=(), **inputs):
    from examples.biscuit.film_check import lock
    library, out = Path(library), Path(out)
    ctx, reports = cmd_source(out, story_path, only, **inputs)
    locks = read(LOCKS)["locks"]
    status = {}
    for shot in pick(ctx["story"], only):
        sid = shot["id"]
        bundle = read(out / "source" / f"{sid}.json")
        src, pin, dest = digest([bundle, ctx["inputs"]]), locks.get(sid), out / f"{sid}.json"
        if pin and sid not in unlock:
            if pin["source"] != src:
                raise ValueError(f"{sid} is locked and its source changed; revert it or pass --unlock {sid}")
            if dest.exists() and sha_file(dest) == pin["baked"]:
                status[sid] = "locked, preserved"
                continue
        if bundle["camera"] is None:
            final, rep = lock(library, bundle["project"]), {"card": True}
        else:
            final, rep = direct(library, bundle, shot)
        write(dest, final)
        reports[sid]["bake"] = rep
        if pin and sid not in unlock and sha_file(dest) != pin["baked"]:
            raise ValueError(f"{sid} is locked but rebaked to a different result: the bake is not repeatable")
        status[sid] = "locked, rebaked identically" if pin and sid not in unlock else "built"
        print(sid, status[sid])
    write(out / "sequence.json", sequence(ctx["story"]))
    write(out / "shots.json", {"shots": [{"id": s["id"], "project": f"{s['id']}.json", "first": s["start"], "end": s["end"]}
                                         for s in ctx["story"]["shots"]]})
    missing = [s["id"] for s in ctx["story"]["shots"] if not (out / f"{s['id']}.json").exists()]
    write(out / "report.json", {"status": status, "missing": missing, "shots": reports, "inputs": ctx["inputs"],
                                "story_sha256": sha_file(story_path)})
    print(f"baked {len(status)} shots into {out}; {len(missing)} story shots have no project yet")


def cmd_lock(out, ids, story_path, **inputs):
    ctx = context(story_path, **inputs)
    data = read(LOCKS)
    for sid in ids:
        bundle = read(Path(out) / "source" / f"{sid}.json")
        data["locks"][sid] = {"source": digest([bundle, ctx["inputs"]]), "baked": sha_file(Path(out) / f"{sid}.json")}
    LOCKS.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    print(f"locked {', '.join(ids)}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["source", "bake", "lock"])
    ap.add_argument("args", nargs="+")
    ap.add_argument("--story", default=str(STORY))
    ap.add_argument("--shot", nargs="*")
    ap.add_argument("--unlock", nargs="*", default=[])
    for k in ("anchors", "voices", "sound", "boards"):
        ap.add_argument(f"--{k}")
    a = ap.parse_args(argv)
    inputs = dict(anchors=a.anchors, voices=a.voices, sound=a.sound, boards=a.boards)
    try:
        if a.command == "source":
            cmd_source(a.args[0], a.story, a.shot, **inputs)
        elif a.command == "bake":
            cmd_bake(a.args[0], a.args[1], a.story, a.shot, set(a.unlock), **inputs)
        else:
            cmd_lock(a.args[0], a.args[1:], a.story, **inputs)
    except (ValueError, KeyError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
