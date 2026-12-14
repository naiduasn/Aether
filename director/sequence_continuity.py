"""Continuity claims across one edit boundary between two prepared projects.

validate(left, right, policy, left_frame, right_frame, fps) returns JSON-safe evidence or raises ValueError.
Each side is {project, result, pkg, lib}: the project as authored, the result preview.prepare returned for it,
its checked package and its loaded aetherlib. Instance ids name the same thing in both projects. The frames are
the exact boundary instants (for a dissolve, the first overlapped frame of each side).
"""

from copy import deepcopy
from fractions import Fraction
import math

from .connected import name
from .revision import canonical, digest
from .timeline import fields, pair, positive

AXES = ("pos", "right", "up", "fwd")
TOLERANCE_M = 1e-4  # connected.validate_poses' tolerance: CPU reference against itself, Metal to float precision
VISUAL = {"shape", "geometry"}


def side(value, frame, fps, label):
    fields(value, {"project", "result", "pkg", "lib"})
    project, result, pkg, lib = value["project"], value["result"], value["pkg"], value["lib"]
    if "connected" not in project:
        if (project.get("fps") != fps or type(frame) is not int or
                not 0 <= frame <= Fraction(str(project["duration_s"])) * fps):
            raise ValueError(f"{label}: invalid legacy boundary")
        return dict(data=project, result=result, pkg=pkg, lib=lib, world=None, frame=frame, t=Fraction(frame, fps))
    schedule = result["schedule"]
    if project.get("fps") != fps or schedule.get("fps") != [fps, 1]:
        raise ValueError(f"{label}: project fps differs from the sequence fps {fps}")
    if type(frame) is not int or not 0 <= frame <= schedule["frames"]:
        raise ValueError(f"{label}: boundary frame {frame!r} lies outside [0, {schedule['frames']}]")
    world = result["world"]
    data = deepcopy(project)
    for row in data["instances"]:
        resolved = result["controls"].get(row["id"])
        if resolved is None:
            continue  # an omitted contact-bound sound keeps its authored binding
        winds = {k: v for k, v in row.get("controls", {}).items() if isinstance(v, dict) and "wind" in v}
        row.pop("preset", None)
        row["controls"] = dict(resolved, **winds)
    # Sample the exact controls the take composed, not a fresh resolution of authored cue arithmetic.
    again = {i: x["controls"] for i, x in lib.resolve(data, pkg, world=world).items()}
    if again != result["controls"]:
        raise ValueError(f"{label}: the Library does not reproduce the prepared controls")
    t = Fraction(frame, fps)
    return dict(project=project, data=data, result=result, pkg=pkg, lib=lib, world=world, frame=frame, t=t)


def component(s, iid):
    row = next((r for r in s["data"]["instances"] if r["id"] == iid), None)
    if row is None or iid not in s["result"]["controls"]:
        return None
    m = s["pkg"].find(row["component"])
    return m, row.get("attach", {})


def kind(s, iid):
    found = component(s, iid)
    return found and found[0]["kind"]


def ident(m):
    return f"{m['id']}@{m['version']} {m['digest']}"


def appearance(s, iid):
    m, attach = component(s, iid)
    out = dict(component=ident(m), controls=s["result"]["controls"][iid], attach=dict(sorted(attach.items())))
    material = attach.get("material")
    if material is not None:
        mm, mattach = component(s, material)
        out["material"] = dict(component=ident(mm), controls=s["result"]["controls"][material],
                               attach=dict(sorted(mattach.items())))
    return out


def pose(s, iid, t):
    if s["world"] is None:
        raise ValueError("pose requires a connected project")
    p = s["lib"].sample_pose(s["data"], s["pkg"], s["world"], iid, t=float(t))
    if any(len(p[k]) != 3 for k in AXES):
        raise ValueError("expected three-dimensional pose axes")
    return {k: [float(x) for x in p[k]] for k in AXES}


def compare(label, a, b):
    errors = {k: math.dist(a[k], b[k]) for k in AXES}
    for k, e in errors.items():
        if not e <= TOLERANCE_M:
            raise ValueError(f"{label}: {k} differs by {e!r} m across the boundary")
    return dict(left=a, right=b, max_error=max(errors.values()))


def directed_view(s):
    from . import connected, lens

    c = s["result"]["schedule"]["camera"]
    sample = connected.pose_sampler(s["project"], s["lib"], s["pkg"], s["world"])
    view = lens.evaluate(c["keys"], c["aim"], c["focus"], float(s["t"]), sample)
    return {k: view[k] for k in ("origin", "right", "up", "forward", "focal", "frame", "focus_m", "aperture_m")}


def camera(left, right, mode):
    if mode == "reset":
        return dict(mode="reset")
    directed = ["camera" in s["result"]["schedule"] for s in (left, right)]
    if any(directed):
        if not all(directed):
            raise ValueError("reset required between directed and legacy rigs")
        a, b = directed_view(left), directed_view(right)
        for key in a:
            error = math.dist(a[key], b[key]) if isinstance(a[key], (list, tuple)) else abs(a[key] - b[key])
            if not error <= (1e-4 if key in ("origin", "focus_m") else 1e-6):
                raise ValueError(f"directed camera {key} differs at the cut")
        return dict(mode="match", left=a, right=b)
    ids = []
    for s in (left, right):
        cams = sorted(i for i in s["result"]["controls"] if kind(s, i) == "camera")
        if len(cams) != 1:
            raise ValueError(f"expected one camera on each side, got {cams}")
        ids.append(cams[0])
    if ids[0] != ids[1]:
        raise ValueError(f"camera ids differ: {ids[0]} and {ids[1]}")
    iid = ids[0]
    a, b = appearance(left, iid), appearance(right, iid)
    m = component(left, iid)[0]
    if m["id"] != "camera.rig" or m["version"] != "0.1.0":
        raise ValueError(f"{iid}: no continuity reference for camera {ident(m)}")
    if a != b:
        raise ValueError(f"{iid}: camera component, resolved controls or target differ")
    c = left["result"]["controls"][iid]
    # The rig can also depend on a held anchor and time-dependent sway.
    if c["sway_rad"] and left["t"] != right["t"]:
        raise ValueError(f"{iid}: sway_rad makes the camera depend on time, and the boundary times differ")
    out = dict(instance=iid, mode="match", component=a["component"], controls_sha256=digest(c),
               time_dependent=bool(c["sway_rad"]))
    target = a["attach"].get("target")
    if not target:
        raise ValueError("rig match needs a resolved target")
    out["target"] = compare(f"{iid} target {target}", pose(left, target, left["t"]), pose(right, target, right["t"]))
    if c["follow"] != 1:
        at = Fraction(str(c["anchor_time_s"]))
        out["anchor"] = compare(f"{iid} anchor {target}", pose(left, target, at), pose(right, target, at))
    return out


def subject(left, right, iid, mode):
    kinds = (kind(left, iid), kind(right, iid))
    if mode == "reset":
        if not VISUAL.intersection(kinds) or set(kinds) - VISUAL - {None}:
            raise ValueError(f"{iid}: reset names no visual instance")
        return dict(mode="reset", present=[k in VISUAL for k in kinds])
    if set(kinds) - VISUAL:
        raise ValueError(f"{iid}: {mode} needs a visual instance on both sides, got {kinds}")
    a, b = appearance(left, iid), appearance(right, iid)
    if a != b:
        raise ValueError(f"{iid}: component, appearance or attachment differs across the boundary")
    out = dict(mode=mode, component=a["component"], appearance_sha256=digest(a))
    if mode == "pose":
        out["pose"] = compare(iid, pose(left, iid, left["t"]), pose(right, iid, right["t"]))
    return out


def validate(left, right, policy, left_frame, right_frame, fps):
    if not positive(fps):
        raise ValueError("expected a positive integer fps")
    fields(policy, {"camera", "subjects"})
    if policy["camera"] not in ("match", "reset") or not isinstance(policy["subjects"], dict):
        raise ValueError("camera must be match or reset, subjects an object")
    for iid, mode in policy["subjects"].items():
        name(iid)
        if mode not in ("pose", "identity", "reset"):
            raise ValueError(f"{iid}: subject policy must be pose, identity or reset")
    a, b = side(left, left_frame, fps, "left"), side(right, right_frame, fps, "right")
    shared = sorted(i for i in a["result"]["controls"] if kind(a, i) in VISUAL and kind(b, i) in VISUAL)
    evidence = dict(
        version=1, fps=fps,
        boundary={k: dict(frame=s["frame"], time_s=pair(s["t"])) for k, s in (("left", a), ("right", b))},
        camera=camera(a, b, policy["camera"]),
        subjects={i: subject(a, b, i, m) for i, m in sorted(policy["subjects"].items())},
        undeclared=[i for i in shared if i not in policy["subjects"]])
    canonical(evidence)  # JSON-safe or ValueError
    return evidence
