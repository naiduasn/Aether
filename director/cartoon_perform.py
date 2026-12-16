"""Opt-in Godot-solved performances for cartoon projects. See director/cartoon_perform.md.

A performance file is a cartoon project whose `actions` may also hold high-level solver actions (walk, ik, gaze,
blink, breath) and Godot easing names. `bake` runs the pinned Godot 4.7.1 headless, with no drawing, on a
data-only request. Godot solves the rig with Skeleton2D, TwoBoneIK, Jiggle, Tween easing and Curve2D paths.
The solved joints become ordinary F0 actions, one per frame that changes, so every renderer and the Farm
read an unchanged contract. Nothing here renders a picture.

    python -m director.cartoon_perform bake LIBRARY PERFORMANCE.json OUT.json [--cast cast/juniper@1] [--metrics METRICS.json]

A performance with several rig actors, or a `fall` action, is a contact scene (1.3B). Each actor is solved alone.
Path points may name another actor's socket or a prop at a frame, and a `fall` hands released props to a carrier
rig whose root Godot Physics 2D moves. Solves repeat until no request changes, so every cross reference agrees.
"""

import argparse
import copy
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import cartoon, cartoon_godot

SCRIPT = Path(__file__).with_name("godot_perform") / "perform.gd"
FALL_SCRIPT = SCRIPT.with_name("fall.gd")
SUBSTEPS = 10  # physics steps per film frame
PASSES = 8  # contact solves stop when no request changes; refuse after this many
PLACES = 2  # rounding of solved values: 0.01 degree or stage unit, so settled motion holds exactly
SOLVER = ("walk", "ik", "blink", "breath", "gaze")
EASES = {"in", "out", "in_out", "out_in"}
TRANS = {"linear", "sine", "quad", "cubic", "back", "elastic", "expo", "circ"}
# Default spring tuning for the shared biped rig. Follow-through springs for Godot's SkeletonModification2DJiggle, tips in the parent's units.
JIGGLE = [dict(chain=["tail", "tail_tip"], parent="root", tip=[-80, -22], stiffness=6.0, mass=0.6, damping=0.75),
          dict(chain=["ear_l"], parent="head", tip=[0, -16], stiffness=8.0, mass=0.6, damping=0.85),
          dict(chain=["ear_r"], parent="head", tip=[0, -16], stiffness=8.0, mass=0.6, damping=0.85)]
LEGS = [("leg_f", "shin_f", "foot_f"), ("leg_b", "shin_b", "foot_b")]
ARM = dict(upper="arm_l", fore="fore_l", paw="paw_l", flip=True)
# Optional second arm: a rig with a paw_r socket on fore_r may also reach with arm_r. Its tip is the socket itself.
ARM_R = dict(upper="arm_r", fore="fore_r", paw=None, flip=True)
WALK = dict(lift=7.0, crouch=1.5, lean=4.0, arm_swing=0.9, toe=14.0)
BREATH = dict(angle=0.5, every=60)
PREROLL = 48
SETTLE = 0.3  # degrees (under 0.1 stage unit at an ear tip): a jiggle chain this close to its authored pose, with the root at rest, is settled
INERTIA = 60.0  # Jiggle gravity per unit of root acceleration (stage units per frame squared)
GAZE = dict(limit=20.0, lead=2, frames=4, amount=0.7)  # the head turns 70% of the way, clamped; the eyes lead it


def ease(name, label):
    if name is None:
        return "linear", "in"
    trans, _, kind = name.partition("_")
    if trans == "linear" and not kind:
        kind = "in"
    if trans not in TRANS or kind not in EASES:
        raise ValueError(f"{label}: unknown ease {name!r}; use linear or TRANS_EASE such as sine_in_out")
    return trans, kind


def when(spec, cues, frames, label):
    """Director's rule for at, a cue name, or after with offset_frames."""
    if ("at" in spec) == ("after" in spec) or ("offset_frames" in spec) != ("after" in spec):
        raise ValueError(f"{label}: give at, or after with offset_frames")
    if "after" in spec:
        if spec["after"] not in cues or type(spec.get("offset_frames")) is not int:
            raise ValueError(f"{label}: expected a known cue and integer offset_frames")
        f = cues[spec["after"]] + spec["offset_frames"]
    else:
        f = spec.get("at")
        f = cues.get(f, f) if isinstance(f, str) else f
    if type(f) is not int or not 0 <= f < frames:
        raise ValueError(f"{label}: frame {f!r} lies outside [0, {frames})")
    return f


def static_socket(figure, key):
    """World position of a socket on an unanimated set: its parts' pivots added up."""
    s = figure["sockets"][key]
    x, y = s["at"]
    part = s["part"]
    while part is not None:
        p = figure["parts"][part]
        x, y, part = x + p["at"][0], y + p["at"][1], p["parent"]
    return [x, y]


def point(spec, figures, label, locate=None):
    if isinstance(spec, list):
        return cartoon.point(spec, label)
    if "at" in spec:  # a moving target: another actor's socket or a prop where it is at that frame
        cartoon.keys(spec, {"at", "prop" if "prop" in spec else "socket"}, {"offset"}, label=label)
        iid, _, key = spec.get("prop", spec.get("socket", "")).partition(".")
        item = figures.get(iid, {})
        if "prop" in spec and (item.get("kind") != "prop" or key):
            raise ValueError(f"{label}: unknown prop {spec['prop']!r}")
        if "socket" in spec and (item.get("kind") != "rig" or key not in item["sockets"]):
            raise ValueError(f"{label}: unknown rig socket {spec['socket']!r}")
        if locate is None:
            raise ValueError(f"{label}: a moving target needs a contact scene")
        x, y = locate(spec)
        dx, dy = cartoon.point(spec.get("offset", [0, 0]), label)
        return [x + dx, y + dy]
    cartoon.keys(spec, {"socket"}, {"offset"}, label=label)
    iid, _, key = spec["socket"].partition(".")
    if iid not in figures or figures[iid]["kind"] != "set" or key not in figures[iid]["sockets"]:
        raise ValueError(f"{label}: unknown set socket {spec['socket']!r}")
    x, y = static_socket(figures[iid], key)
    dx, dy = cartoon.point(spec.get("offset", [0, 0]), label)
    return [x + dx, y + dy]


def tree_order(parts):
    done, out = set(), []
    while len(out) < len(parts):
        for k, p in parts.items():
            if k not in done and (p["parent"] is None or p["parent"] in done):
                done.add(k)
                out.append(k)
    return out


def single_actor(perf, items):
    actors = {a["actor"] for a in perf["actions"]}
    if len(actors) != 1 or items.get(next(iter(actors)), {}).get("kind") != "rig":
        raise ValueError("a performance solves exactly one rig actor")
    return next(iter(actors))


def recast(root, perf, ref):
    """Replace the single actor's rig. Preserve role names, timing and all other asset pins."""
    if cartoon.item_path(ref)[0] != "cast":
        raise ValueError("expected a versioned cast reference")
    items, original = cartoon.resolve(root, perf)
    original.lock()
    actor = single_actor(perf, items)
    edited = copy.deepcopy(perf)
    edited["refs"][actor] = ref
    _, replacement = cartoon.resolve(root, edited, pinned=False)
    lock = replacement.lock()
    old_path = cartoon.item_path(perf["refs"][actor])[1]
    for path, pin in perf["library"]["files"].items():
        if (path != old_path or path in lock["files"]) and lock["files"].get(path) != pin:
            raise ValueError(f"asset changed during recast: {path}")
    edited["library"] = lock
    return edited


def proportions(rig):
    """Measure straight, positive-Y rest chains from a validated Library rig."""
    parts = rig["parts"]
    parents = {"root": None, "body": "root", "head": "body", "eyes": "head",
               "arm_r": "body", "fore_r": "arm_r"}
    for spring in JIGGLE:
        parent = spring["parent"]
        for joint in spring["chain"]:
            parents[joint] = parent
            parent = joint
    required = set(parents) | {joint for leg in LEGS for joint in leg} | {ARM["upper"], ARM["fore"], ARM["paw"]}
    if missing := required - parts.keys():
        raise ValueError(f"missing biped parts: {sorted(missing)}")
    for joint, parent in parents.items():
        if parts[joint]["parent"] != parent:
            raise ValueError(f"wrong biped parent for {joint}")
    if parts["root"]["at"] != [0, 0]:
        raise ValueError("biped root must be at the origin")
    lengths = {}
    for parent, chain in [("root", leg) for leg in LEGS] + [
            ("body", (ARM["upper"], ARM["fore"], ARM["paw"]))]:
        if parts[chain[0]]["parent"] != parent:
            raise ValueError(f"{chain[0]} must attach to {parent}")
        for start, end in zip(chain, chain[1:]):
            x, y = parts[end]["at"]
            if parts[end]["parent"] != start or x != 0 or y <= 0:
                raise ValueError(f"{end} must lie on the positive Y axis of {start}")
            lengths[start] = y
    spans = [lengths[t] + lengths[s] for t, s, _ in LEGS]
    hips = [parts[t]["at"][1] for t, _, _ in LEGS]
    if spans[0] != spans[1] or hips[0] != hips[1] or spans[0] <= WALK["lift"]:
        raise ValueError("both legs need level hips and equal reach greater than foot lift")
    grip = rig["sockets"].get(ARM["paw"])
    if not grip or grip["part"] != ARM["paw"]:
        raise ValueError("paw_l needs a grip socket on paw_l")
    return lengths, spans[0], hips[0] + spans[0], dict(ARM, socket=grip["at"])


def right_arm(rig):
    """arm_r -> fore_r reaching to a paw_r socket on fore_r's positive Y axis: lengths and the arm spec."""
    parts, grip = rig["parts"], rig["sockets"].get("paw_r")
    if not grip or grip["part"] != ARM_R["fore"] or grip["at"][0] != 0 or grip["at"][1] <= 0:
        raise ValueError("ik arm_r needs a paw_r socket on fore_r's positive Y axis")
    x, y = parts[ARM_R["fore"]]["at"]
    if parts[ARM_R["fore"]]["parent"] != ARM_R["upper"] or x != 0 or y <= 0:
        raise ValueError("fore_r must lie on the positive Y axis of arm_r")
    return {ARM_R["upper"]: y, ARM_R["fore"]: grip["at"][1]}, dict(ARM_R, socket=[0, 0])


def request(root, perf, actor=None, where=None):
    """The data-only solve request for one rig actor: rig, resolved keys and solver actions. Raises ValueError on
    bad input. `where(spec, frame)` places a moving path target, from the scene's previous solve."""
    items, _ = cartoon.resolve(root, perf)
    figures = {k: v for k, v in items.items() if v["kind"] != "dialogue"}
    frames = perf["fps"] * perf["duration_s"]
    cues = dict(perf["cues"])
    actor = actor or single_actor(perf, figures)
    rig = figures[actor]
    parts = rig["parts"]
    lengths, full, foot_y, arm = proportions(rig)
    facing = 1 if parts["tail"]["at"][0] < 0 else -1  # the tail trails: a rig drawn facing left mirrors the solve
    jiggle = [dict(j, tip=[j["tip"][0] * facing, j["tip"][1]]) for j in JIGGLE]
    arm["flip"] = ARM["flip"] == (facing > 0)
    locate = where and (lambda spec: where(spec, when({"at": spec["at"]}, cues, frames, f"{actor} path target")))
    fk, steps, walk, ik, blinks, breath, gazes = {}, {}, None, [], [], None, []
    ik_r, arm_r = [], None
    for i, a in enumerate(perf["actions"]):
        label = f"actions[{i}]"
        if a["actor"] != actor:
            continue
        kind = [k for k in SOLVER if k in a]
        if len(kind) > 1:
            raise ValueError(f"{label}: one solver action at a time")
        at = when(a, cues, frames, label)
        if not kind:
            cartoon.keys(a, {"actor"}, {"pose", "joints", "drawings", "at", "after", "offset_frames", "frames", "ease"},
                         label=label)
            if a.get("pose") is not None and a["pose"] not in rig["poses"]:
                raise ValueError(f"{label}: unknown pose {a['pose']!r}")
            pose = rig["poses"].get(a.get("pose"), {})
            spec = {k: dict(pose.get(k, {}), **a.get(k, {})) for k in ("joints", "drawings")}
            n = a.get("frames", 1)
            if not cartoon.positive(n):
                raise ValueError(f"{label}: frames must be a positive integer")
            trans, kind_ = ease(a.get("ease"), label)
            for part, channels in spec["joints"].items():
                if part not in parts:
                    raise ValueError(f"{label}: unknown joint {part!r}")
                cartoon.keys(channels, set(), {"x", "y", "z", "angle"}, label=label)
                for c, v in channels.items():
                    cartoon.finite(v, label)
                    rows = (steps if c == "z" else fk).setdefault(f"{part}.{c}", [])
                    if any(r[0] == at for r in rows):
                        raise ValueError(f"{label}: two keys for {part}.{c} at frame {at}")
                    rows.append([at, v] if c == "z" else [at, n, v, trans, kind_])
            for part, d in spec["drawings"].items():
                if part not in parts or (d is not None and d not in rig["drawings"]):
                    raise ValueError(f"{label}: unknown joint or drawing {part!r}: {d!r}")
                rows = steps.setdefault(f"{part}.drawing", [])
                if any(r[0] == at for r in rows):
                    raise ValueError(f"{label}: two keys for {part}.drawing at frame {at}")
                rows.append([at, d])
        elif kind == ["walk"]:
            cartoon.keys(a, {"actor", "walk", "until"}, {"at", "after", "offset_frames"}, label=label)
            w = cartoon.keys(a["walk"], {"to_x", "every", "sync"}, label=f"{label} walk")
            end = when({"at": a["until"]}, cues, frames, label)
            last = walk and (walk.get("then") or [walk])[-1]["contacts"][-1]
            if walk and at <= last or not cartoon.positive(w["every"]) or end - w["every"] < at:
                raise ValueError(f"{label}: walks one after another, each with a positive step period that fits "
                                 f"before until")
            contacts = list(range(end, at + w["every"] // 2 - 1, -w["every"]))[::-1]
            if len(contacts) < 3:
                raise ValueError(f"{label}: a walk needs at least three contacts")
            for c in w["sync"]:
                if when({"at": c}, cues, frames, label) not in contacts:
                    raise ValueError(f"{label}: cue {c!r} at frame {cues.get(c)} is not a footfall {contacts}")
            seg = dict(start=at, to_x=cartoon.finite(w["to_x"], label), contacts=contacts)
            if walk:  # a later walk continues from where the last one stopped (only then does the request say so)
                walk.setdefault("then", []).append(seg)
            else:
                walk = seg
        elif kind == ["ik"]:
            cartoon.keys(a, {"actor", "ik", "frames", "path"}, {"at", "after", "offset_frames", "ease", "behind", "flip"},
                         label=label)
            if a["ik"] not in (ARM["upper"], ARM_R["upper"]) or not cartoon.positive(a["frames"]) or not a["path"]:
                raise ValueError(f"{label}: expected ik {ARM['upper']!r} or {ARM_R['upper']!r}, positive frames and a path")
            right = a["ik"] == ARM_R["upper"]
            if right and arm_r is None:
                arm_lengths, arm_r = right_arm(rig)
                lengths = dict(lengths, **arm_lengths)
                arm_r["flip"] = ARM_R["flip"] == (facing > 0)
            side = arm_r if right else arm
            trans, kind_ = ease(a.get("ease"), label)
            if type(a.get("flip", side["flip"])) is not bool:
                raise ValueError(f"{label}: flip must be true or false")
            row = dict(at=at, frames=a["frames"], trans=trans, ease=kind_, flip=a.get("flip", side["flip"]),
                       points=[point(p, figures, f"{label} path[{j}]", locate) for j, p in enumerate(a["path"])])
            if right:
                if "behind" in a:
                    raise ValueError(f"{label}: behind is for arm_l only")
                if ik_r and ik_r[-1]["at"] >= at:
                    raise ValueError(f"{label}: ik actions must start at increasing frames")
                ik_r.append(row)
                continue
            if "behind" in a:
                if a["behind"] not in parts:
                    raise ValueError(f"{label}: unknown joint {a['behind']!r}")
                under = parts[a["behind"]]["z"] - 1  # just behind the occluder
                z = {ARM["fore"]: under - 0.05, ARM["paw"]: under}  # the upper arm stays in front
                occluders = [k for k, p in parts.items() if under < p["z"] and k not in z]
                row["behind"] = dict(z=z, occluders=occluders)
            if ik and ik[-1]["at"] >= at:
                raise ValueError(f"{label}: ik actions must start at increasing frames")
            ik.append(row)
        elif kind == ["blink"]:
            cartoon.keys(a, {"actor", "blink"}, {"at", "after", "offset_frames"}, label=label)
            if not cartoon.positive(a["blink"]) or a["blink"] < 2 or at + a["blink"] > frames:
                raise ValueError(f"{label}: a blink lasts at least two frames inside the shot")
            blinks.append([at, a["blink"]])
        elif kind == ["gaze"]:
            cartoon.keys(a, {"actor", "gaze", "until"}, {"at", "after", "offset_frames"}, label=label)
            g = dict(GAZE, **cartoon.keys(a["gaze"], {"target"}, {"limit", "lead", "frames"}, label=f"{label} gaze"))
            end = when({"at": a["until"]}, cues, frames, label)
            if where is None:
                raise ValueError(f"{label}: gaze tracks its target from the scene's solve, so it needs a contact scene")
            if not (cartoon.finite(g["limit"], label) > 0 and type(g["lead"]) is int and g["lead"] >= 0
                    and cartoon.positive(g["frames"]) and at + g["lead"] + g["frames"] <= end):
                raise ValueError(f"{label}: gaze needs a positive limit and frames, and a lead and ease that fit before until")
            gazes.append(dict(g, at=at, end=end, label=label,
                              target=gaze_target(g["target"], figures, f"{label} gaze.target")))
        else:
            cartoon.keys(a, {"actor", "breath"}, {"at"}, label=label)
            if at != 0 or breath is not None:
                raise ValueError(f"{label}: set breath once at frame 0")
            settings = cartoon.keys(a["breath"], set(), {"angle", "every"}, label=label)
            breath = dict(BREATH, **{k: cartoon.finite(v, label) for k, v in settings.items()})
            if breath["every"] <= 0:
                raise ValueError(f"{label}: breath period must be positive")
    if walk is None:  # a rig that stands its ground: a walk that would start after the last frame never moves it
        walk = dict(start=frames + 1, to_x=None, contacts=[frames + 9, frames + 17, frames + 25], stand=True)
    for g in sorted(gazes, key=lambda g: g["at"]):
        gaze(g, actor, rig, facing, fk, steps, where)
    for rows in (*fk.values(), *steps.values()):
        rows.sort(key=lambda r: r[0])
    root_x = [r for r in fk.get("root.x", []) if r[0] <= walk["start"] - 1]
    root_y = [r for r in fk.get("root.y", []) if r[0] == 0]
    if not root_x or not root_y or len(fk["root.x"]) != 1 or "root.angle" in fk:
        raise ValueError("set root x and y once at frame 0; the walk moves the root")
    if any(r[0] < (walk.get("then") or [walk])[-1]["contacts"][-1] for r in fk["root.y"][1:]):
        raise ValueError("a later root.y key crouches, so it must follow the walk's last contact")
    bones = []
    tips = {j["chain"][0]: j for j in jiggle}
    for name in tree_order(parts):
        p = parts[name]
        b = dict(name=name, parent=p["parent"], at=p["at"], z=p["z"], drawing=p["drawing"])
        if name in lengths:
            b.update(length=lengths[name], bone_angle=90)
        if name in tips:  # aim each jiggle bone at its chain's tip, in its own rest frame
            j = tips[name]
            tip = [j["tip"][0], j["tip"][1]]
            b.update(length=math.hypot(*tip), bone_angle=math.degrees(math.atan2(tip[1], tip[0])))
        if name == "tail_tip":
            dx = tips["tail"]["tip"][0] - p["at"][0]
            dy = tips["tail"]["tip"][1] - p["at"][1]
            b.update(length=math.hypot(dx, dy), bone_angle=math.degrees(math.atan2(dy, dx)))
        bones.append(b)
    if walk.pop("stand", False):
        walk["to_x"] = root_x[0][2]
    walk.update(WALK, full=full, reach=full - 0.5, from_x=root_x[0][2], root_y=root_y[0][2],
                ankle_y=root_y[0][2] + foot_y, lead=LEGS[0][0],
                legs=[dict(thigh=t, shin=s, foot=f, hip=parts[t]["at"], flip=facing < 0) for t, s, f in LEGS])
    prev = walk
    for seg in walk.get("then", []):
        seg["from_x"], prev = prev["to_x"], seg
    held = [s for k, item in figures.items() if item["kind"] == "prop" for d in item["drawings"].values() for s in d]
    req = dict(fps=perf["fps"], frames=frames, bones=bones, layers=[k for k in parts], drawings=rig["drawings"],
               fk=fk, steps=steps, walk=walk, arm=arm, ik=ik, jiggle=jiggle, blinks=sorted(blinks), eyes="eyes", facing=facing,
               breath=breath or dict(angle=0, every=60), held=held, preroll=PREROLL, inertia=INERTIA, settle=SETTLE)
    if arm_r is not None:  # only when used, so a one-arm request is unchanged
        req.update(arm_r=arm_r, ik_r=ik_r)
    return req


def gaze_target(spec, figures, label):
    """A fixed point, a set socket, or something that moves: another rig's joint or socket, or a prop."""
    if not isinstance(spec, (dict, list)):
        raise ValueError(f"{label}: expected a point or a target object")
    if isinstance(spec, dict) and any(not isinstance(spec.get(k, ""), str) for k in ("part", "prop", "socket")):
        raise ValueError(f"{label}: target names are strings")
    if isinstance(spec, dict) and ("part" in spec or "prop" in spec or
                                   figures.get(spec.get("socket", "").partition(".")[0], {}).get("kind") == "rig"):
        key = "part" if "part" in spec else "prop" if "prop" in spec else "socket"
        cartoon.keys(spec, {key}, {"offset"}, label=label)
        iid, dot, name = spec[key].partition(".")
        item = figures.get(iid, {})
        if not ({"part": item.get("kind") == "rig" and name in item.get("parts", {}),
                 "prop": item.get("kind") == "prop" and not dot,
                 "socket": name in item.get("sockets", {})}[key]):
            raise ValueError(f"{label}: unknown {key} {spec[key]!r}")
        return dict(spec, offset=cartoon.point(spec.get("offset", [0, 0]), label))
    return point(spec, figures, label)


def gaze(g, actor, rig, facing, fk, steps, where):
    """Track a target with the head, frame by frame, from where the previous scene pass placed it. The eyes find the
    target `lead` frames before the head starts to turn, and look down while it is well below. Keys go in as FK."""
    parts, parent = rig["parts"], rig["parts"]["head"]["parent"]
    for c in ("head.angle", "eyes.drawing"):
        if any(g["at"] <= r[0] < g["end"] for r in (fk if c == "head.angle" else steps).get(c, [])):
            raise ValueError(f"{g['label']}: {c} is keyed inside the gaze")
    eyes, first = None, True
    for f in range(g["at"], g["end"]):
        if isinstance(g["target"], dict):
            x, y = where(dict(g["target"], at=f), f)[:2]
            x, y = x + g["target"]["offset"][0], y + g["target"]["offset"][1]
        else:
            x, y = g["target"]
        hx, hy, _ = where({"part": f"{actor}.head"}, f)
        body = where({"part": f"{actor}.{parent}"}, f)[2]
        dx, dy = x - hx, y - hy
        look = (dy > 0.5 * math.hypot(dx, dy)) and "eyes_down" in rig["drawings"]
        drawing = "eyes_down" if look else "eyes_front"
        if drawing != eyes and drawing in rig["drawings"]:
            steps.setdefault("eyes.drawing", []).append([f, drawing])
            eyes = drawing
        if f < g["at"] + g["lead"]:
            continue
        turn = (math.degrees(math.atan2(facing * dy, facing * dx)) - body + 180) % 360 - 180
        angle = round(max(-g["limit"], min(g["limit"], g["amount"] * turn)), PLACES) + 0.0
        rows = fk.setdefault("head.angle", [])
        if first:
            rows.append([f, g["frames"], angle, "sine", "in_out"])
            first = False
        elif f >= rows[-1][0] + rows[-1][1]:  # after the ease-in, follow every frame
            rows.append([f, 1, angle, "linear", "in"])


def solve(req, script=SCRIPT):
    """Run the pinned Godot headless on the request. No window, no renderer and no movie."""
    godot = cartoon_godot.runtime()
    with TemporaryDirectory(prefix="aether-perform-") as tmp:
        tmp = Path(tmp)
        shutil.copy(script, tmp / script.name)
        (tmp / "home").mkdir()
        (tmp / "request.json").write_text(json.dumps(req))
        done = subprocess.run([str(godot), "--headless", "--path", str(tmp), "--script", str(tmp / script.name),
                               "--", str(tmp / "request.json"), str(tmp / "solved.json")],
                              env=dict(os.environ, HOME=str(tmp / "home")), capture_output=True, text=True,
                              timeout=cartoon_godot.TIMEOUT_S)
        errors = [l for l in done.stderr.splitlines() if l.startswith(("ERROR:", "SCRIPT ERROR:"))]
        if done.returncode or errors or not (tmp / "solved.json").is_file():
            raise ValueError(f"Godot solve failed ({done.returncode}): {done.stderr[-2000:]}")
        return json.loads((tmp / "solved.json").read_text())


def actions(req, solved, actor):
    """Solved frames as F0 actions: a key only where a rounded value changes, so settled motion holds."""
    rows = {}
    last = {}
    for f, frame in enumerate(solved["frames"]):
        joints = {}
        for name, values in frame["joints"].items():
            for c, v in zip(("angle", "x", "y"), values):
                if c == "angle":  # continuous: the nearest turn to the previous angle
                    prev = last.get((name, c), 0.0)
                    v = prev + (v - prev + 180) % 360 - 180
                v = round(v, PLACES) + 0.0
                if last.get((name, c), 0.0) != v:
                    joints.setdefault(name, {})[c] = v
                    last[(name, c)] = v
        if joints:
            rows.setdefault(f, {})["joints"] = joints
        eyes = frame["drawing"][req["eyes"]]
        if f == 0 or eyes != last.get("eyes"):
            rows.setdefault(f, {}).setdefault("drawings", {})["eyes"] = eyes
            last["eyes"] = eyes
    for channel, keys in req["steps"].items():  # authored drawings and depths, at their own frames
        part, c = channel.split(".")
        if channel == f"{req['eyes']}.drawing":
            continue
        for at, v in keys:
            target = rows.setdefault(at, {})
            if c == "drawing":
                target.setdefault("drawings", {})[part] = v
            else:
                target.setdefault("joints", {}).setdefault(part, {})["z"] = v
    swap = occlusion(req, solved)
    for part, z in (swap or {}).get("z", {}).items():
        rows.setdefault(swap["frame"], {}).setdefault("joints", {}).setdefault(part, {})["z"] = z
    return [dict(actor=actor, at=f, **rows[f]) for f in sorted(rows)], swap


def occlusion(req, solved):
    """Where the arm passes behind its occluder: the frame of the hide path whose depth change covers the least."""
    behind = [a for a in req["ik"] if "behind" in a]
    if not behind:
        return None
    a = behind[0]
    window = range(a["at"], a["at"] + a["frames"])
    counts = {int(k): v for k, v in solved["diagnostics"]["overlap"].items() if int(k) in window}
    frame = min(counts, key=lambda f: (counts[f][0], f))
    return dict(frame=frame, z=a["behind"]["z"], popped=counts[frame], overlap={f: counts[f] for f in sorted(counts)})


def bake(root, perf, solved=None):
    """A contract project with solved actions, its request and Godot's raw solve."""
    req = request(root, perf)
    solved = solved or solve(req)
    actor = perf["actions"][0]["actor"]
    rows, swap = actions(req, solved, actor)
    project = copy.deepcopy(perf)
    project["actions"] = rows
    cartoon.prepare(root, project, perf["canvas"]["width"], perf["canvas"]["height"])  # the contract accepts it
    return project, req, solved, swap


FALL = dict(angular_damp=2.0, spin=0.0, min_impact=40.0)


def keyed_carriers(perf, items):
    """Carrier rigs (no legs) moved by plain F0 keys alone: they pass through the solve unchanged."""
    out = set()
    for a in perf["actions"]:
        item = items.get(a["actor"], {})
        if item.get("kind") == "rig" and LEGS[0][0] not in item.get("parts", {}):
            out.add(a["actor"])
    for a in perf["actions"]:
        if a["actor"] in out and (any(k in a for k in (*SOLVER, "fall", "pose", "drawings"))
                                  or set(a) - {"actor", "at", "after", "offset_frames", "joints", "frames"}):
            out.discard(a["actor"])  # a fall or a solver action keeps the existing rules
    return out


def scene(perf, items):
    """Rig actors to solve, and carrier rigs whose only action is a fall. Keyed carriers are left out of both."""
    passed = keyed_carriers(perf, items)
    perf = dict(perf, actions=[a for a in perf["actions"] if a["actor"] not in passed])
    falls = {}
    for i, a in enumerate(perf["actions"]):
        if "fall" in a:
            if a["actor"] in falls or items.get(a["actor"], {}).get("kind") != "rig":
                raise ValueError(f"actions[{i}]: one fall per carrier rig")
            falls[a["actor"]] = i
    for i, a in enumerate(perf["actions"]):
        if a["actor"] in falls and "fall" not in a:
            raise ValueError(f"actions[{i}]: a carrier moves only by its fall")
        if items.get(a["actor"], {}).get("kind") != "rig":
            raise ValueError(f"actions[{i}]: actor {a['actor']!r} is not a rig in refs")
    return list(dict.fromkeys(a["actor"] for a in perf["actions"] if a["actor"] not in falls)), falls


def is_scene(root, perf):
    items = cartoon.resolve(root, perf)[0]
    actors, falls = scene(perf, items)
    return len(actors) > 1 or bool(falls) or bool(keyed_carriers(perf, items))


def fall_spec(perf, items, i, cues, frames):
    a = perf["actions"][i]
    label = f"actions[{i}]"
    cartoon.keys(a, {"actor", "fall"}, {"at", "after", "offset_frames"}, label=label)
    spec = dict(FALL, **cartoon.keys(a["fall"], {"props", "floor", "gravity", "bounce", "friction", "impacts"},
                                     set(FALL), label=f"{label} fall"))
    for k in ("floor", "gravity", "bounce", "friction", *FALL):
        cartoon.finite(spec[k], f"{label} fall.{k}")
    if spec["gravity"] <= 0 or not 0 <= spec["bounce"] <= 1 or spec["friction"] < 0 or spec["angular_damp"] < 0 \
            or spec["min_impact"] <= 0:
        raise ValueError(f"{label}: fall needs positive gravity and min_impact, bounce in [0, 1], friction and damping >= 0")
    props, names = spec["props"], spec["impacts"]
    if not isinstance(props, list) or not props or len(set(props)) != len(props) or \
            any(items.get(p, {}).get("kind") != "prop" or len(items[p]["parts"]) != 1 for p in props):
        raise ValueError(f"{label}: fall names distinct single-part props")
    if not isinstance(names, list) or len(set(names)) != len(names) or \
            any(not isinstance(n, str) or n in cues for n in names):
        raise ValueError(f"{label}: impacts name new cues, one per bounce, that the solve places")
    at = when(a, cues, frames, label)
    if at == 0:
        raise ValueError(f"{label}: a release inherits motion from the frame before it, so it cannot be frame 0")
    return dict(spec, actor=a["actor"], at=at, label=label)


def attachments(perf, cues, frames):
    """Performance attachments may follow a cue with after and offset_frames; the contract takes at."""
    out = []
    for i, a in enumerate(perf["attachments"]):
        if "after" in a:
            cartoon.keys(a, {"prop", "from", "to", "after", "offset_frames"}, label=f"attachments[{i}]")
            a = dict(prop=a["prop"], **{"from": a["from"]}, to=a["to"], at=when(a, cues, frames, f"attachments[{i}]"))
        out.append(a)
    return out


def prop_part(items, prop):
    return next(k for k, p in items[prop]["parts"].items() if p["parent"] is None)


def angle_of(m):
    return math.degrees(math.atan2(m[1], m[0]))


def fall_request(root, project, spec, items):
    """Released props as one Godot rigid body: their outline, and their world pose and velocity at the release."""
    frames, fps, R = project["fps"] * project["duration_s"], project["fps"], spec["at"]

    def frame(a):
        return when({"at": a["at"]}, project["cues"], frames, f"attachment of {a['prop']}")

    moves = [a for a in project["attachments"] if a["prop"] in spec["props"] and frame(a) == R]
    if sorted(a["prop"] for a in moves) != sorted(spec["props"]) or \
            any(a["to"].partition(".")[0] != spec["actor"] for a in moves):
        raise ValueError(f"{spec['label']}: attach each falling prop to {spec['actor']} at the release frame {R}")
    held = dict(project, attachments=[a for a in project["attachments"] if frame(a) < R])
    picture = cartoon.prepare(root, held, project["canvas"]["width"], project["canvas"]["height"])["picture"]
    pose = {f: [cartoon.worlds(picture, f)[f"{p}/{prop_part(items, p)}"]["world"] for p in spec["props"]]
            for f in (R - 1, R)}
    if any(max(abs(u - v) for u, v in zip(m, pose[R][0])) > 1e-6 for m in pose[R]):
        raise ValueError(f"{spec['label']}: falling props must be held together at the release")
    before, now = pose[R - 1][0], pose[R][0]
    shape = []
    for p in spec["props"]:
        part = items[p]["parts"][prop_part(items, p)]
        for s in items[p]["drawings"][part["drawing"]]:
            if "ellipse" in s:
                cx, cy, rx, ry = s["ellipse"]
                shape += [[cx + rx * math.cos(t * math.pi / 16), cy + ry * math.sin(t * math.pi / 16)] for t in range(32)]
            else:
                shape += s["poly"]
    lowest = max(now[1] * x + now[3] * y + now[5] for x, y in shape)
    if lowest > spec["floor"] + 0.5:
        raise ValueError(f"{spec['label']}: the props start {lowest - spec['floor']:.2f} units below fall.floor")
    turn = (angle_of(now) - angle_of(before) + 180) % 360 - 180
    return dict(fps=fps, substeps=SUBSTEPS, frames=frames - R, start=[now[4], now[5], angle_of(now)],
                velocity=[(now[4] - before[4]) * fps, (now[5] - before[5]) * fps], spin=turn * fps + spec["spin"],
                shape=shape, **{k: spec[k] for k in ("floor", "gravity", "bounce", "friction", "angular_damp", "min_impact")})


def fall_actions(spec, solved):
    """The carrier's root follows the solved body: a key where a rounded value changes. Each impact lands on the
    frame nearest its first contact, and that frame shows the contact pose (a contact frame) instead of the sampled
    pose, which is up to half a frame before or after the touch."""
    poses = [list(p[:3]) for p in solved["frames"]]
    hits = []
    for i in solved["impacts"]:
        k = max(1, (i["step"] + SUBSTEPS // 2) // SUBSTEPS)
        if k not in hits and k < len(poses):
            poses[k] = i["pose"]
        hits.append(k)
    rows, last = [], {}
    for k, (x, y, angle) in enumerate(poses):
        joints = {}
        for c, v in (("x", x), ("y", y), ("angle", angle)):
            if c == "angle":
                prev = last.get(c, 0.0)
                v = prev + (v - prev + 180) % 360 - 180
            v = round(v, PLACES) + 0.0
            if k == 0 or last[c] != v:
                joints[c] = v
                last[c] = v
        if joints:
            rows.append(dict(actor=spec["actor"], at=spec["at"] + k, joints={"root": joints}))
    return rows, [spec["at"] + k for k in hits]


def locator(picture, items):
    def where(spec, frame):
        if picture is None:  # the first pass: a placeholder, replaced once the scene has been solved
            return [0.0, 0.0, 0.0] if "part" in spec else [0.0, 0.0]
        if "part" in spec:  # a rig joint's pivot and world angle, for gaze
            m = cartoon.worlds(picture, frame)[spec["part"].replace(".", "/", 1)]["world"]
            return [round(m[4], 3), round(m[5], 3), round(angle_of(m), 3)]
        if "prop" in spec:
            m = cartoon.worlds(picture, frame)[f"{spec['prop']}/{prop_part(items, spec['prop'])}"]["world"]
        else:
            m = cartoon.socket_world(picture, spec["socket"], frame)
        return [round(m[4], 3), round(m[5], 3)]
    return where


def bake_scene(root, perf):
    """Solve every actor and fall until no request changes. Returns the contract project, the actor requests and
    solves, and each fall's request, solve and impact frames."""
    items, _ = cartoon.resolve(root, perf)
    actors, falls = scene(perf, items)
    carried = [a for a in perf["actions"] if a["actor"] in keyed_carriers(perf, items)]
    frames = perf["fps"] * perf["duration_s"]
    cues = dict(perf["cues"])
    specs = [fall_spec(perf, items, i, cues, frames) for i in falls.values()]
    for spec in specs:
        for name in spec["impacts"]:
            if name in cues:
                raise ValueError(f"{spec['label']}: impact cue {name!r} already belongs to another fall")
        guess = min(spec["at"] + perf["fps"] // 2, frames - 1)  # half a second after the release, until solved
        cues.update({n: guess for n in spec["impacts"]})
    cache, picture, seen = {}, None, None

    def run(req, script):
        key = json.dumps([script.name, req], sort_keys=True)
        if key not in cache:
            cache[key] = solve(req, script)
        return cache[key]

    for _ in range(PASSES):
        p = copy.deepcopy(perf)
        p["cues"] = dict(cues)
        p["attachments"] = attachments(perf, p["cues"], frames)
        where = locator(picture, items)
        reqs, rows = {}, []
        for actor in actors:
            reqs[actor] = request(root, p, actor, where)
            rows += actions(reqs[actor], run(reqs[actor], SCRIPT), actor)[0]
        rows += copy.deepcopy(carried)
        p["actions"] = rows
        done = {}
        for spec in specs:
            req = fall_request(root, p, spec, items)
            solved = run(req, FALL_SCRIPT)
            keyed, impacts = fall_actions(spec, solved)
            rows += keyed
            named = impacts[:len(spec["impacts"])]
            cues.update(zip(spec["impacts"], named + [frames - 1] * (len(spec["impacts"]) - len(named))))
            done[spec["actor"]] = dict(spec=spec, request=req, solved=solved, impacts=impacts)
        p["cues"] = dict(cues)
        picture = cartoon.prepare(root, p, p["canvas"]["width"], p["canvas"]["height"])["picture"]
        state = json.dumps([reqs, [f["request"] for f in done.values()], cues], sort_keys=True)
        if state == seen:
            for f in done.values():
                if len(f["impacts"]) < len(f["spec"]["impacts"]):
                    raise ValueError(f"{f['spec']['label']}: {len(f['impacts'])} impacts, fewer than the cues named")
            return p, reqs, {a: run(reqs[a], SCRIPT) for a in actors}, done
        seen = state
    raise ValueError(f"the contact solve still changed after {PASSES} passes; a target depends on a later frame")


def walk_contacts(walk):
    """Report actual footfalls across all walks, excluding the stationary solver placeholder."""
    return [frame for segment in (walk, *walk.get("then", [])) if not segment.get("stand")
            for frame in segment["contacts"]]


def metrics(root, project, req, solved, swap):
    """Renderer-neutral checks of the solved motion, from Director's own evaluation of the baked picture."""
    prepared = cartoon.prepare(root, project, project["canvas"]["width"], project["canvas"]["height"])
    picture = prepared["picture"]
    frames = picture["clock"]["frames"]
    cues = project["cues"]
    actor = project["actions"][0]["actor"]

    def at(m, x, y):
        return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]

    worlds = [cartoon.worlds(picture, f) for f in range(frames)]
    feet = {}
    for thigh, _, foot in LEGS:
        drift = []
        for plan in solved["plans"][thigh]["stances"]:
            end = int(plan["to"]) + 1 if plan["to"] is not None else frames  # planted through its lift frame
            spots = [at(worlds[f][f"{actor}/{foot}"]["world"], 0, 0) for f in range(int(plan["from"]), end)]
            drift.append(max(math.dist(spots[0], s) for s in spots))
        feet[thigh] = dict(stances=len(drift), max_drift=round(max(drift), 3))
    ownership = picture["ownership"]
    prop = next(iter(ownership))
    pickup = ownership[prop][1]["at"]
    paw = f"{actor}.{ARM['paw']}"
    contact = math.dist(at(cartoon.socket_world(picture, paw, pickup), 0, 0),
                        at(cartoon.socket_world(picture, ownership[prop][0]["owner"], pickup), 0, 0))
    surface = at(cartoon.socket_world(picture, ownership[prop][0]["owner"], pickup), 0, 0)
    path, clearance = {}, []
    top_y, left_x = table_top(picture)
    rx = max(s["ellipse"][0] + s["ellipse"][2] for s in req["held"] if "ellipse" in s)
    ry = max(s["ellipse"][1] + s["ellipse"][3] for s in req["held"] if "ellipse" in s)
    for f in range(pickup, frames):
        c = at(cartoon.socket_world(picture, paw, f), 0, 0)
        path[f] = [round(c[0], 2), round(c[1], 2)]
        if c[0] + rx >= left_x:  # any part of the prop over the table: its bottom must stay above the top
            clearance.append(round(top_y - (c[1] + ry), 2))
    states = [json.dumps({k: v for k, v in cartoon.evaluate(picture, f).items() if k != "frame"}, sort_keys=True)
              for f in range(frames)]
    held = [f for f in range(1, frames) if states[f] == states[f - 1]]
    steps = walk_contacts(req["walk"])
    ik_err = max((e for _, e in solved["diagnostics"]["ik_arm_error"]), default=0)
    visible = None
    if swap:
        visible = {f: round(1 - h / n, 3) for f, (h, n) in swap["overlap"].items() if f >= swap["frame"]}
    return dict(
        actions=len(project["actions"]), keys=sum(len(c) for a in project["actions"] for c in a.get("joints", {}).values()),
        feet=feet, contacts=steps, footfall_cues={k: cues[k] for k in ("step_1", "step_2") if k in cues},
        pickup=dict(frame=pickup, paw_to_prop=round(contact, 3), surface=surface),
        carry=dict(path=path, min_table_clearance=min(clearance) if clearance else None, over_table_frames=len(clearance)),
        arm_ik_max_error=round(ik_err, 4), ik_refine_max_deg=round(solved["diagnostics"]["ik_refine_max_deg"], 4),
        solver=dict(godot=cartoon_godot.GODOT_VERSION, binary=cartoon_godot.GODOT_SHA256, headless=True,
                    nodes=["Skeleton2D", "Bone2D", "SkeletonModification2DTwoBoneIK", "SkeletonModification2DJiggle",
                           "Tween.interpolate_value", "Curve2D"]),
        occlusion=dict(swap, visible_after=visible) if swap else None,
        held_frames=len(held))


def extent(picture, layer):
    """World bounding box [x0, y0, x1, y1] of one evaluated layer's drawing, or None when undrawn."""
    if layer["drawing"] is None:
        return None
    m, box = layer["world"], [math.inf, math.inf, -math.inf, -math.inf]
    for s in picture["drawings"][layer["drawing"]]["shapes"]:
        if "ellipse" in s:
            cx, cy, rx, ry = s["ellipse"]
            x, y = m[0] * cx + m[2] * cy + m[4], m[1] * cx + m[3] * cy + m[5]
            dx, dy = math.hypot(m[0] * rx, m[2] * ry), math.hypot(m[1] * rx, m[3] * ry)
            pts = [[x - dx, y - dy], [x + dx, y + dy]]
        else:
            pts = [[m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]] for x, y in s["poly"]]
        for x, y in pts:
            box = [min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)]
    return box


def contact_metrics(root, project, reqs, solves, falls):
    """Renderer-neutral checks of a contact scene, from Director's own evaluation of the baked picture."""
    picture = cartoon.prepare(root, project, project["canvas"]["width"], project["canvas"]["height"])["picture"]
    frames, fps = picture["clock"]["frames"], picture["clock"]["fps"]
    items, _ = cartoon.resolve(root, project)
    worlds = [cartoon.worlds(picture, f) for f in range(frames)]

    def spot(f, lid):
        m = worlds[f][lid]["world"]
        return [m[4], m[5]]

    def sock(ref, f):
        m = cartoon.socket_world(picture, ref, f)
        return [m[4], m[5]]

    def r(v, n=3):
        return [round(x, n) for x in v] if isinstance(v, list) else round(v, n)

    props = {p: f"{p}/{prop_part(items, p)}" for p in picture["ownership"]}
    owners, handoffs = {}, []
    for prop, rows in picture["ownership"].items():
        owners[prop] = [[row["at"], (rows[i + 1]["at"] if i + 1 < len(rows) else frames), row["owner"]]
                        for i, row in enumerate(rows)]
        for before, row in zip(rows, rows[1:]):
            f = row["at"]
            pos = spot(f, props[prop])
            step_in = r(math.dist(spot(f - 1, props[prop]), pos))
            step_out = r(math.dist(pos, spot(f + 1, props[prop]))) if f + 1 < frames else None
            handoffs.append(dict(prop=prop, frame=f, owner=[before["owner"], row["owner"]],
                                 giver_to_taker=r(math.dist(sock(before["owner"], f), sock(row["owner"], f))),
                                 taker_to_prop=r(math.dist(sock(row["owner"], f), pos)),
                                 step_in=step_in, step_out=step_out))
    actors = {}
    for actor, solved in solves.items():
        feet = {}
        for thigh, _, foot in LEGS:
            drift, low = [], []
            for plan in solved["plans"][thigh]["stances"]:
                end = int(plan["to"]) + 1 if plan["to"] is not None else frames
                spots = [spot(f, f"{actor}/{foot}") for f in range(int(plan["from"]), end)]
                drift.append(max(math.dist(spots[0], s) for s in spots))
                low += [extent(picture, worlds[f][f"{actor}/{foot}"])[3] for f in range(int(plan["from"]), end)]
            feet[thigh] = dict(stances=len(drift), max_drift=r(max(drift)), sole=r([min(low), max(low)]))
        rooty = [spot(f, f"{actor}/root")[1] for f in range(frames)]
        actors[actor] = dict(feet=feet, contacts=walk_contacts(reqs[actor]["walk"]), facing=reqs[actor]["facing"],
                             crouch=r(max(rooty) - rooty[0]), arm_ik_max_error=r(max(
                                 (e for _, e in solved["diagnostics"]["ik_arm_error"]), default=0), 4),
                             arm_ik_misses={f: r(e) for f, e in solved["diagnostics"]["ik_arm_error"] if e > 0.1})
    def overlap(a, b):
        return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))

    clash = {}  # bounding-box overlap of one actor's head with the other's head or body, in stage units squared
    for one, other in [(a, b) for a in solves for b in solves if a != b]:
        for f in range(frames):
            area = max(overlap(extent(picture, worlds[f][f"{one}/head"]), extent(picture, worlds[f][f"{other}/{k}"]))
                       for k in ("head", "body"))
            if area:
                clash.setdefault(f"{one}/head", {})[f] = r(area, 1)
    drops = {}
    for carrier, fall in falls.items():
        spec, R = fall["spec"], fall["spec"]["at"]
        path = {f: spot(f, props[spec["props"][0]]) for f in range(max(0, R - 2), frames)}
        lows = {f: max(extent(picture, worlds[f][props[p]])[3] for p in spec["props"]) for f in range(R, frames)}
        keyed = [a["at"] for a in project["actions"] if a["actor"] == carrier]
        rest = keyed[-1]
        sole = [v for a in actors.values() for leg in a["feet"].values() for v in leg["sole"]]
        boxes = [extent(picture, worlds[rest][props[p]]) for p in spec["props"]]
        prop_box = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
        gaps = {}
        for actor in solves:
            for _, _, foot in LEGS:
                fb = extent(picture, worlds[rest][f"{actor}/{foot}"])
                gaps[f"{actor}/{foot}"] = r(max(fb[0] - prop_box[2], prop_box[0] - fb[2]))
        named = {n: project["cues"][n] for n in spec["impacts"]}
        sounds = {s["id"]: s["at"] for s in project["sounds"] if s["at"] in named}

        def step(f):
            if f - 1 not in path or f not in path:
                return None
            return r([b - a for a, b in zip(path[f - 1], path[f])])

        drops[carrier] = dict(
            release=R, props=spec["props"], inherited_velocity=r(fall["request"]["velocity"], 2),
            steps=dict(before=step(R - 1), at=step(R), after=step(R + 1), next=step(R + 2)),
            impacts=[dict(frame=f, speed=r(i["speed"], 1), lowest_above_floor=r(spec["floor"] - lows[f]),
                          frame_before_above_floor=r(spec["floor"] - lows[f - 1]))
                     for f, i in zip(fall["impacts"], fall["solved"]["impacts"])],
            named=named, sounds={k: dict(cue=v, frame=named[v]) for k, v in sounds.items()},
            max_penetration=r(max(lows.values()) - spec["floor"]), rest_frame=rest, rest=r(path[rest]),
            floor=spec["floor"], ground_soles=r([min(sole), max(sole)]) if sole else None, rest_gap_to_feet=gaps)
    held = [f for f in range(1, frames) if json.dumps(cartoon.evaluate(picture, f)["layers"]) ==
            json.dumps(cartoon.evaluate(picture, f - 1)["layers"])]
    return dict(actions=len(project["actions"]), frames=frames, fps=fps, owners=owners, handoffs=handoffs,
                actors=actors, falls=drops, head_clash=clash, held_frames=len(held),
                solver=dict(godot=cartoon_godot.GODOT_VERSION, binary=cartoon_godot.GODOT_SHA256, headless=True,
                            physics="Godot Physics 2D RigidBody2D on WorldBoundaryShape2D", substeps=SUBSTEPS))


def table_top(picture):
    """Top edge and left edge of the set's table drawing, in stage units, at frame 0."""
    w = cartoon.worlds(picture, 0)
    for lid, layer in w.items():
        if lid.endswith("/table") and layer["drawing"]:
            pts = picture["drawings"][layer["drawing"]]["shapes"][0]["poly"]
            m = layer["world"]
            xs = [m[0] * x + m[2] * y + m[4] for x, y in pts]
            ys = [m[1] * x + m[3] * y + m[5] for x, y in pts]
            return min(ys), min(xs)
    raise ValueError("no table in the set")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="director.cartoon_perform")
    ap.add_argument("command", choices=["bake"])
    ap.add_argument("library")
    ap.add_argument("performance")
    ap.add_argument("out")
    ap.add_argument("--metrics")
    ap.add_argument("--cast", help="replace the actor rig, e.g. cast/juniper@1")
    a = ap.parse_args(argv)
    try:
        perf = cartoon.parse(Path(a.performance).read_bytes(), a.performance)
        if a.cast is not None:
            perf = recast(Path(a.library), perf, a.cast)
        if is_scene(Path(a.library), perf):
            project, reqs, solves, falls = bake_scene(Path(a.library), perf)
            measure = lambda: contact_metrics(Path(a.library), project, reqs, solves, falls)
        else:
            project, req, solved, swap = bake(Path(a.library), perf)
            measure = lambda: metrics(Path(a.library), project, req, solved, swap)
        report = measure() if a.metrics else None
        Path(a.out).write_text(json.dumps(project, indent=1) + "\n")
        if a.metrics:
            Path(a.metrics).write_text(json.dumps(report, indent=1) + "\n")
    except (ValueError, KeyError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
