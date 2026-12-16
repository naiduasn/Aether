"""Opt-in cinematic camera for cartoon projects. See director/cartoon_camera.md.

A camera plan names shots (intentional cuts) and, inside each shot, keys that frame subjects or give a center and
zoom, with eased moves between them. `direct` evaluates the plan at every absolute source frame and writes the result
back as ordinary stepped F0 camera keys, one wherever the rounded value changes. Nothing else in the project changes.

    python -m director.cartoon_camera direct LIBRARY PROJECT.json PLAN.json OUT.json [--report REPORT.json]
"""

import argparse
import copy
import json
import math
from pathlib import Path
import sys

from . import cartoon
from .revision import digest

FORMAT = 1
CURVES = {"linear": lambda u: u, "in": lambda u: u * u, "out": lambda u: 1 - (1 - u) ** 2,
          "inout": lambda u: u * u * (3 - 2 * u)}  # all monotone with u(0)=0, u(1)=1: a move never reverses
FIT = {"subjects", "held", "safe", "headroom", "look", "min_zoom", "max_zoom", "over"}
JUMP = (1.25, 0.15)  # zoom ratio and center shift (fraction of the tighter view's width) under which a cut jumps
TOLERANCE = 0.02  # canvas units; covers the 0.01 rounding of a written center


def fail(label, message):
    raise ValueError(f"{label}: {message}")


def number(v, label, low=-math.inf, high=math.inf):
    if type(v) not in (int, float) or not math.isfinite(v) or not low <= v <= high:
        fail(label, f"expected a number in [{low}, {high}], got {v!r}")
    return v


def rect(r, label):
    if not isinstance(r, list) or len(r) != 4 or not (number(r[0], label) < number(r[2], label)) or \
            not (number(r[1], label) < number(r[3], label)):
        fail(label, "expected bounds [x0, y0, x1, y1] with x0 < x1 and y0 < y1")
    return r


class Subjects:
    """Per-frame world boxes of chosen layer subtrees, and of props their actors hold. Absolute frames only."""

    def __init__(self, picture):
        self.picture, self.cache = picture, {}
        self.children = {}
        for layer in picture["layers"]:
            if layer["parent"]:
                self.children.setdefault(layer["parent"], []).append(layer["id"])
        self.instances = {layer["instance"]: layer["kind"] for layer in picture["layers"]}

    def layers(self, subjects, label):
        if not isinstance(subjects, dict) or not subjects:
            fail(label, "subjects must map an actor or prop to a part or a list of parts")
        out = []
        for iid, parts in sorted(subjects.items()):
            if iid not in self.instances or self.instances[iid] == "set":
                fail(label, f"unknown actor or prop {iid!r}")
            if not (isinstance(parts, str) or (isinstance(parts, list) and parts and all(isinstance(p, str) for p in parts))):
                fail(label, f"{iid}: expected a part name or a non-empty list of part names")
            for part in [parts] if isinstance(parts, str) else parts:
                stack = [f"{iid}/{part}"]
                if stack[0] not in {layer["id"] for layer in self.picture["layers"]}:
                    fail(label, f"{iid} has no part {part!r}")
                while stack:
                    lid = stack.pop()
                    out.append(lid)
                    stack.extend(self.children.get(lid, []))
        return sorted(set(out))

    def state(self, frame):
        if frame not in self.cache:
            self.cache[frame] = cartoon.evaluate(self.picture, frame)
        return self.cache[frame]

    def box(self, layers, actors, held, frame):
        """[x0, y0, x1, y1] in canvas units around every drawn shape, or None when nothing is drawn."""
        state = self.state(frame)
        chosen = set(layers)
        if held:
            for prop, owner in state["owners"].items():
                if owner.split(".")[0] in actors:
                    chosen.update(lid for lid in (layer["id"] for layer in self.picture["layers"])
                                  if lid.split("/")[0] == prop)
        xs, ys = [], []
        for layer in state["layers"]:
            if layer["id"] not in chosen or layer["drawing"] is None:
                continue
            a, b, c, d, e, f = layer["world"]
            for shape in self.picture["drawings"][layer["drawing"]]["shapes"]:
                if "ellipse" in shape:
                    ex, ey, rx, ry = shape["ellipse"]
                    x, y = a * ex + c * ey + e, b * ex + d * ey + f
                    hx, hy = math.hypot(a * rx, c * ry), math.hypot(b * rx, d * ry)
                    xs += [x - hx, x + hx]
                    ys += [y - hy, y + hy]
                else:
                    for px, py in shape["poly"]:
                        xs.append(a * px + c * py + e)
                        ys.append(b * px + d * py + f)
        return [min(xs), min(ys), max(xs), max(ys)] if xs else None


def union(boxes):
    boxes = [b for b in boxes if b]
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)] \
        if boxes else None


def view(center, zoom, canvas):
    """The canvas rectangle the camera shows: center maps to the middle, scale output/canvas × zoom."""
    hw, hh = canvas["width"] / 2 / zoom, canvas["height"] / 2 / zoom
    return [center[0] - hw, center[1] - hh, center[0] + hw, center[1] + hh]


def margins(box, shown):
    """Clearance of a box inside the shown rectangle, as fractions of its size: left, top, right, bottom."""
    w, h = shown[2] - shown[0], shown[3] - shown[1]
    return [(box[0] - shown[0]) / w, (box[1] - shown[1]) / h, (shown[2] - box[2]) / w, (shown[3] - box[3]) / h]


def fit(box, spec, canvas, bounds, label):
    """Group framing: the widest zoom that keeps the box inside the safe area with headroom and look room."""
    safe, head, look = spec["safe"], spec["headroom"], spec["look"]
    W, H = canvas["width"], canvas["height"]
    bw, bh = max(box[2] - box[0], 1e-6), max(box[3] - box[1], 1e-6)
    zoom = min(W * (1 - 2 * safe - abs(look)) / bw, H * (1 - 2 * safe - head) / bh)
    zoom = min(max(zoom, spec["min_zoom"]), spec["max_zoom"])
    if bounds:
        zoom = max(zoom, W / (bounds[2] - bounds[0]), H / (bounds[3] - bounds[1]))
        if zoom > spec["max_zoom"]:
            fail(label, "staying inside bounds requires exceeding max_zoom")
    vw, vh = W / zoom, H / zoom
    # Look room goes on the side the subjects face (sign of look); headroom stays fixed and slack falls below.
    center = [(box[0] + box[2]) / 2 + look * vw / 2, box[1] - (safe + head) * vh + vh / 2]
    if bounds:
        center = [min(max(center[0], bounds[0] + vw / 2), bounds[2] - vw / 2),
                  min(max(center[1], bounds[1] + vh / 2), bounds[3] - vh / 2)]
    return center, zoom


def rounded(center, zoom):
    return [round(center[0], 2) + 0.0, round(center[1], 2) + 0.0], round(zoom, 4) + 0.0


def direct(root, project, plan):
    """Return (project with plan-directed camera keys, report). Refuses moves across cuts and cropped subjects."""
    if not isinstance(plan, dict) or type(plan.get("cartoon_camera")) is not int or plan["cartoon_camera"] != FORMAT \
            or not isinstance(plan.get("shots"), list):
        raise ValueError(f"expected a cartoon_camera {FORMAT} plan with a shots list")
    if set(plan) - {"cartoon_camera", "description", "shots", "bounds", "defaults"}:
        raise ValueError(f"camera plan: unknown fields {sorted(set(plan) - {'cartoon_camera', 'description', 'shots', 'bounds', 'defaults'})}")
    canvas = project["canvas"]
    prepared = cartoon.prepare(root, project, canvas["width"], canvas["height"])
    picture = prepared["picture"]
    frames = picture["clock"]["frames"]
    cues = {k: v["frame"] for k, v in prepared["schedule"]["events"].items()}
    subjects = Subjects(picture)
    if not isinstance(plan.get("defaults", {}), dict) or set(plan.get("defaults", {})) - FIT - {"held"} \
            or "subjects" in plan.get("defaults", {}):
        raise ValueError(f"camera plan defaults: expected frame fields other than subjects, from {sorted(FIT - {'subjects'})}")
    defaults = dict(dict(held=True, safe=0.05, headroom=0.06, look=0.0, min_zoom=0.5, max_zoom=4.0),
                    **plan.get("defaults", {}))
    plan_bounds = rect(plan["bounds"], "camera plan bounds") if "bounds" in plan else None

    def check_bounds(f, bounds, label):
        shown = view(*values[f], canvas)
        if min(shown[0] - bounds[0], shown[1] - bounds[1], bounds[2] - shown[2],
               bounds[3] - shown[3]) < -TOLERANCE:
            fail(label, f"frame {f} shows past the bounds {bounds}")

    def when(spec, label, default=None):
        at = spec.get("at", default)
        at = cues.get(at, at) if isinstance(at, str) else at
        offset = spec.get("offset", 0)
        if type(at) is not int or type(offset) is not int or not 0 <= at + offset < frames:
            fail(label, f"frame {spec.get('at')!r}{f' + {offset}' if offset else ''} is not a known cue or a frame "
                        f"in [0, {frames})")
        return at + offset

    shots = []
    for i, s in enumerate(plan["shots"]):
        label = f"shots[{i}]"
        if not isinstance(s, dict) or set(s) - {"at", "offset", "name", "keep", "keys", "parallax"}:
            fail(label, "expected at, optional offset, name and parallax, then keep: true or a keys list")
        start = when(s, label)
        if "parallax" in s:
            cartoon.parallax_strength(s["parallax"], f"{label} parallax")
        if type(s.get("keep", False)) is not bool or \
                ("keys" in s) == s.get("keep", False) or ("keys" in s and (not isinstance(s["keys"], list) or not s["keys"])):
            fail(label, "give keys, or keep: true to keep the project's own camera for this shot")
        shots.append(dict(s, start=start, label=label, name=s.get("name", f"shot_{i}")))
    if not shots or shots[0]["start"] != 0 or any(a["start"] >= b["start"] for a, b in zip(shots, shots[1:])):
        raise ValueError("camera plan: shots must start at frame 0 and increase")
    for a, b in zip(shots, shots[1:] + [None]):
        a["end"] = b["start"] if b else frames

    original = [[c["at"], c] for c in picture["camera"]]
    values = [None] * frames  # (center, zoom) at each absolute frame, a pure function of the plan
    parallax = [None] * frames
    moving = [False] * frames
    report = []
    for shot in shots:
        label, start, end = shot["label"], shot["start"], shot["end"]
        if shot.get("keep"):
            for f in range(start, end):
                c = cartoon.stepped(original, f, None)
                values[f] = (list(c["center"]), c["zoom"])  # exactly as authored
                parallax[f] = c.get("parallax")
                if plan_bounds:
                    check_bounds(f, plan_bounds, label)
            report.append(dict(name=shot["name"], start=start, end=end, keep=True))
            continue
        keys = []
        for j, k in enumerate(shot["keys"]):
            kl = f"{label}.keys[{j}]"
            if not isinstance(k, dict) or set(k) - {"at", "offset", "ease", "curve", "frame", "center", "zoom", "bounds"}:
                fail(kl, "expected at, offset, ease, curve, bounds and either frame or center with zoom")
            s = when(k, kl, start if j == 0 else None)
            ease = k.get("ease", 0)
            if type(ease) is not int or ease < 0 or (j == 0) != (ease == 0) or (j == 0 and s != start):
                fail(kl, "the first key opens the shot with no ease; each later key needs an ease of at least 1 "
                         "frame (cut with a new shot instead)")
            if not isinstance(k.get("curve", "inout"), str) or k.get("curve", "inout") not in CURVES:
                fail(kl, f"curve must be one of {sorted(CURVES)}")
            if ("frame" in k) == ("center" in k or "zoom" in k) or ("frame" not in k and not {"center", "zoom"} <= set(k)) \
                    or ("frame" in k and not isinstance(k["frame"], dict)):
                fail(kl, "give frame (an object), or center with zoom")
            keys.append(dict(k, start=s, land=s + ease, label=kl, curve=k.get("curve", "inout")))
        for a, b in zip(keys, keys[1:] + [None]):
            a["hold_end"] = b["start"] if b else end
            if a["land"] >= a["hold_end"]:
                fail(a["label"], f"lands at {a['land']}, which leaves no hold before "
                                 f"{'the next move' if b else 'the cut at ' + str(end)}; moves may not spill across cuts")
        shot_report = dict(name=shot["name"], start=start, end=end, keys=[])
        for j, k in enumerate(keys):
            bounds = rect(k["bounds"], k["label"] + " bounds") if "bounds" in k else plan_bounds
            entry = dict(start=k["start"], land=k["land"], hold=[k["land"], k["hold_end"]], curve=k["curve"])
            if "frame" in k:
                spec = dict(defaults, **k["frame"])
                if set(spec) - FIT:
                    fail(k["label"], f"frame takes {sorted(FIT)}")
                for name, low, high in (("safe", 0, 0.3), ("headroom", 0, 0.4), ("look", -0.4, 0.4),
                                        ("min_zoom", 0.05, 20), ("max_zoom", 0.05, 20)):
                    number(spec[name], f"{k['label']} frame.{name}", low, high)
                if spec["min_zoom"] > spec["max_zoom"]:
                    fail(k["label"], "min_zoom exceeds max_zoom")
                layers = subjects.layers(spec["subjects"], k["label"])
                over = spec.get("over", [k["land"], k["hold_end"]])
                if not (isinstance(over, list) and len(over) == 2 and all(type(x) is int for x in over)
                        and start <= over[0] < over[1] <= end):
                    fail(k["label"], f"over must be a frame span inside the shot [{start}, {end})")
                k["track"] = (layers, set(spec["subjects"]), spec["held"], spec["safe"])
                box = union(subjects.box(layers, k["track"][1], spec["held"], f) for f in range(*over))
                if box is None:
                    fail(k["label"], "its subjects draw nothing over the framed span")
                center, zoom = fit(box, spec, canvas, bounds, k["label"])
                entry.update(subjects=spec["subjects"], box=[round(x, 2) for x in box])
            else:
                center = [number(k["center"][0], k["label"]), number(k["center"][1], k["label"])] \
                    if isinstance(k["center"], list) and len(k["center"]) == 2 else fail(k["label"], "center [x, y]")
                zoom = number(k["zoom"], k["label"], 0.01, 100)
            k["value"] = rounded(center, zoom)
            k["bounds"] = bounds
            entry.update(center=k["value"][0], zoom=k["value"][1])
            shot_report["keys"].append(entry)
        for j, k in enumerate(keys):
            for f in range(k["start"], k["hold_end"]):
                if f < k["land"]:  # an eased move from the previous key's held value
                    (c0, z0), (c1, z1) = keys[j - 1]["value"], k["value"]
                    u = CURVES[k["curve"]]((f - k["start"]) / (k["land"] - k["start"]))
                    values[f] = rounded([c0[0] + (c1[0] - c0[0]) * u, c0[1] + (c1[1] - c0[1]) * u],
                                        z0 * (z1 / z0) ** u)
                    moving[f] = f > k["start"]
                else:
                    values[f] = k["value"]
                    moving[f] = f == k["land"] > k["start"]  # the landing frame still changes
        # Safe bounds: held subjects keep their safe margin on every hold frame and stay in view during moves.
        for j, (k, entry) in enumerate(zip(keys, shot_report["keys"])):
            if k["bounds"]:
                for f in range(k["start"], k["hold_end"]):
                    check_bounds(f, k["bounds"], k["label"])
            if "track" not in k:
                continue
            layers, actors, held, safe = k["track"]
            # During a move only what both ends frame must stay in view: a reveal may bring subjects in, a push
            # may leave them out. Held props count only when both ends include them.
            before = keys[j - 1].get("track") if j else None
            worst = None
            for f in range(k["start"], k["hold_end"]):
                landed = f >= k["land"]
                if landed:
                    box = subjects.box(layers, actors, held, f)
                elif before:
                    box = subjects.box(sorted(set(layers) & set(before[0])), actors & before[1], held and before[2], f)
                else:
                    box = None
                if box is None:
                    continue
                shown = view(*values[f], canvas)
                need = safe if landed else 0.0
                m = min(margins(box, shown))
                if m < need - TOLERANCE / (shown[2] - shown[0]):
                    fail(k["label"], f"crops its subjects at frame {f}: clearance {m:.3f} < {need}")
                worst = m if worst is None else min(worst, m)
            entry["min_clearance"] = round(worst, 4) if worst is not None else None
        report.append(shot_report)

    for shot, entry in zip(shots, report):
        if "parallax" not in shot:
            continue
        start, end, strength = shot["start"], shot["end"], shot["parallax"]
        center, zoom = values[start]
        anchor = dict(center=center, zoom=zoom, strength=strength) if strength else None
        parallax[start:end] = [anchor] * (end - start)
        entry["parallax"] = anchor

    # A cut between near-identical framings reads as a jump cut. Reported, not refused: it can be a choice.
    cuts = []
    for s in shots[1:]:
        f = s["start"]
        (c0, z0), (c1, z1) = values[f - 1], values[f]
        ratio = max(z0, z1) / min(z0, z1)
        shift = math.dist(c0, c1) / (canvas["width"] / max(z0, z1))
        cuts.append(dict(frame=f, zoom_ratio=round(ratio, 3), center_shift=round(shift, 3),
                         jump=ratio < JUMP[0] and shift < JUMP[1]))
    camera = []
    for f, v in enumerate(values):
        cut = any(s["start"] == f for s in shots)
        if f == 0 or cut or v != values[f - 1] or parallax[f] != parallax[f - 1]:
            camera.append(dict(at=f, center=v[0], zoom=v[1]))
            if parallax[f] is not None:
                camera[-1]["parallax"] = parallax[f]
    out = copy.deepcopy(project)
    out["camera"] = camera
    cartoon.prepare(root, out, canvas["width"], canvas["height"])  # still a plain F0 project
    return out, dict(cartoon_camera=FORMAT, plan=digest(plan), source=digest(project), result=digest(out),
                     cuts=cuts, camera_keys=len(camera),
                     moving_frames=sum(moving), shots=report)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m director.cartoon_camera")
    sub = ap.add_subparsers(dest="command", required=True)
    d = sub.add_parser("direct", help="write the plan's camera into a copy of PROJECT as stepped F0 keys")
    d.add_argument("library")
    d.add_argument("project")
    d.add_argument("plan")
    d.add_argument("out")
    d.add_argument("--report")
    a = ap.parse_args(argv)
    project = cartoon.parse(Path(a.project).read_bytes(), a.project)
    plan = json.loads(Path(a.plan).read_text())
    out, report = direct(a.library, project, plan)
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=1) + "\n")
    print(f"{report['camera_keys']} camera keys, {report['moving_frames']} moving frames, cuts {[c["frame"] for c in report["cuts"]]}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
