"""Opt-in Godot-solved performances for cartoon projects. See director/cartoon_perform.md.

A performance file is a cartoon project whose `actions` may also hold high-level solver actions (walk, ik,
blink, breath) and Godot easing names. `bake` runs the pinned Godot 4.7.1 headless, with no drawing, on a
data-only request. Godot solves the rig with Skeleton2D, TwoBoneIK, Jiggle, Tween easing and Curve2D paths.
The solved joints become ordinary F0 actions, one per frame that changes, so every renderer and the Farm
read an unchanged contract. Nothing here renders a picture.

    python -m director.cartoon_perform bake LIBRARY PERFORMANCE.json OUT.json [--cast cast/juniper@1] [--metrics METRICS.json]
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
PLACES = 2  # rounding of solved values: 0.01 degree or stage unit, so settled motion holds exactly
SOLVER = ("walk", "ik", "blink", "breath")
EASES = {"in", "out", "in_out", "out_in"}
TRANS = {"linear", "sine", "quad", "cubic", "back", "elastic", "expo", "circ"}
# Default spring tuning for the shared biped rig. Follow-through springs for Godot's SkeletonModification2DJiggle, tips in the parent's units.
JIGGLE = [dict(chain=["tail", "tail_tip"], parent="root", tip=[-80, -22], stiffness=6.0, mass=0.6, damping=0.75),
          dict(chain=["ear_l"], parent="head", tip=[0, -16], stiffness=8.0, mass=0.6, damping=0.85),
          dict(chain=["ear_r"], parent="head", tip=[0, -16], stiffness=8.0, mass=0.6, damping=0.85)]
LEGS = [("leg_f", "shin_f", "foot_f"), ("leg_b", "shin_b", "foot_b")]
ARM = dict(upper="arm_l", fore="fore_l", paw="paw_l", flip=True)
WALK = dict(lift=7.0, crouch=1.5, lean=4.0, arm_swing=0.9, toe=14.0)
BREATH = dict(angle=0.5, every=60)
PREROLL = 48
SETTLE = 0.3  # degrees (under 0.1 stage unit at an ear tip): a jiggle chain this close to its authored pose, with the root at rest, is settled
INERTIA = 60.0  # Jiggle gravity per unit of root acceleration (stage units per frame squared)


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


def point(spec, figures, label):
    if isinstance(spec, list):
        return cartoon.point(spec, label)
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


def request(root, perf):
    """The data-only solve request: rig, resolved keys and solver actions. Raises ValueError on bad input."""
    items, _ = cartoon.resolve(root, perf)
    figures = {k: v for k, v in items.items() if v["kind"] != "dialogue"}
    frames = perf["fps"] * perf["duration_s"]
    cues = dict(perf["cues"])
    actor = single_actor(perf, figures)
    rig = figures[actor]
    parts = rig["parts"]
    lengths, full, foot_y, arm = proportions(rig)
    fk, steps, walk, ik, blinks, breath = {}, {}, None, [], [], None
    for i, a in enumerate(perf["actions"]):
        label = f"actions[{i}]"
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
            if walk or not cartoon.positive(w["every"]) or end - w["every"] < at:
                raise ValueError(f"{label}: one walk, with a positive step period that fits before until")
            contacts = list(range(end, at + w["every"] // 2 - 1, -w["every"]))[::-1]
            if len(contacts) < 3:
                raise ValueError(f"{label}: a walk needs at least three contacts")
            for c in w["sync"]:
                if when({"at": c}, cues, frames, label) not in contacts:
                    raise ValueError(f"{label}: cue {c!r} at frame {cues.get(c)} is not a footfall {contacts}")
            walk = dict(start=at, to_x=cartoon.finite(w["to_x"], label), contacts=contacts)
        elif kind == ["ik"]:
            cartoon.keys(a, {"actor", "ik", "frames", "path"}, {"at", "after", "offset_frames", "ease", "behind", "flip"},
                         label=label)
            if a["ik"] != ARM["upper"] or not cartoon.positive(a["frames"]) or not a["path"]:
                raise ValueError(f"{label}: expected ik {ARM['upper']!r}, positive frames and a path")
            trans, kind_ = ease(a.get("ease"), label)
            if type(a.get("flip", ARM["flip"])) is not bool:
                raise ValueError(f"{label}: flip must be true or false")
            row = dict(at=at, frames=a["frames"], trans=trans, ease=kind_, flip=a.get("flip", ARM["flip"]),
                       points=[point(p, figures, f"{label} path[{j}]") for j, p in enumerate(a["path"])])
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
        else:
            cartoon.keys(a, {"actor", "breath"}, {"at"}, label=label)
            if at != 0 or breath is not None:
                raise ValueError(f"{label}: set breath once at frame 0")
            settings = cartoon.keys(a["breath"], set(), {"angle", "every"}, label=label)
            breath = dict(BREATH, **{k: cartoon.finite(v, label) for k, v in settings.items()})
            if breath["every"] <= 0:
                raise ValueError(f"{label}: breath period must be positive")
    if walk is None:
        raise ValueError("a performance needs a walk action")
    root_x = [r for r in fk.get("root.x", []) if r[0] <= walk["start"] - 1]
    root_y = [r for r in fk.get("root.y", []) if r[0] == 0]
    if not root_x or not root_y or len(fk["root.x"]) != 1 or len(fk["root.y"]) != 1 or "root.angle" in fk:
        raise ValueError("set root x and y once at frame 0; the walk moves the root")
    for rows in (*fk.values(), *steps.values()):
        rows.sort(key=lambda r: r[0])
    bones = []
    tips = {j["chain"][0]: j for j in JIGGLE}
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
    walk.update(WALK, full=full, reach=full - 0.5, from_x=root_x[0][2], root_y=root_y[0][2],
                ankle_y=root_y[0][2] + foot_y, lead=LEGS[0][0],
                legs=[dict(thigh=t, shin=s, foot=f, hip=parts[t]["at"], flip=False) for t, s, f in LEGS])
    held = [s for k, item in figures.items() if item["kind"] == "prop" for d in item["drawings"].values() for s in d]
    return dict(fps=perf["fps"], frames=frames, bones=bones, layers=[k for k in parts], drawings=rig["drawings"],
                fk=fk, steps=steps, walk=walk, arm=arm, ik=ik, jiggle=JIGGLE, blinks=sorted(blinks), eyes="eyes",
                breath=breath or dict(angle=0, every=60), held=held, preroll=PREROLL, inertia=INERTIA, settle=SETTLE)


def solve(req):
    """Run the pinned Godot headless on the request. No window, no renderer and no movie."""
    godot = cartoon_godot.runtime()
    with TemporaryDirectory(prefix="aether-perform-") as tmp:
        tmp = Path(tmp)
        shutil.copy(SCRIPT, tmp / "perform.gd")
        (tmp / "home").mkdir()
        (tmp / "request.json").write_text(json.dumps(req))
        done = subprocess.run([str(godot), "--headless", "--path", str(tmp), "--script", str(tmp / "perform.gd"),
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
    steps = sorted(set(req["walk"]["contacts"]))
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
        project, req, solved, swap = bake(Path(a.library), perf)
        Path(a.out).write_text(json.dumps(project, indent=1) + "\n")
        if a.metrics:
            Path(a.metrics).write_text(json.dumps(metrics(Path(a.library), project, req, solved, swap), indent=1) + "\n")
    except (ValueError, KeyError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
