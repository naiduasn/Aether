"""Compile selected world-v1 actions into seekable curves before composition."""

import math

from .contact import skip
from .exposure import f32
from .frames import check_blend
from .tangent import check_turn, check_values


def position(action, t):
    """Independent CPU oracle for the Library curve contract, including turn coast."""
    c = action["curve"]
    duration = action["end_s"] - action["start_s"]
    u = min(1., max(0., (t - action["start_s"]) / duration))
    coast = max(0., t - action["end_s"]) if action["kind"] == "turn" else 0.
    p = [(1-u)**2 * ((1+2*u)*a + duration*u*v) +
         u*u * ((3-2*u)*b - duration*(1-u)*w) + coast*w
         for a, b, v, w in zip(c["p0"], c["p1"], c["v0"], c["v1"])]
    p[1] += c["lift_m"] * (4*u*(1-u))**2
    return p


def _velocity(sample, t, h):
    # Second-order one-sided derivative. Stay on the correct side of a join.
    return [(4*(b-a) - (c-a)) / (2*h)
            for a, b, c in zip(sample(t), sample(t+h), sample(t+2*h))]


def _turn(p, q, v, speed, duration):
    delta = [b-a for a, b in zip(p, q)]
    length = math.hypot(*delta)
    horizontal = math.hypot(delta[0], delta[2])
    if horizontal < 1e-6 or speed < 1e-6:
        raise ValueError("turn needs a horizontal heading and positive exit speed")
    heading = [x/length for x in delta]
    # Monotone projected Bezier control polygon on the horizontal chord.
    entry = (v[0]*delta[0] + v[2]*delta[2]) / horizontal
    if entry < -1e-8 or (entry + speed*horizontal/length)*duration > 3*horizontal:
        raise ValueError("turn would double back, adjust speed or add a waypoint")
    return [x*speed for x in heading]


def _sweep(row, sample):
    """Check the actual moving surface in addition to the analytic chord test."""
    a, b = row["start_s"], row["end_s"]
    c = row["curve"]
    n = max(16, math.ceil((b-a)*96), math.ceil(math.dist(c["p0"], c["p1"])*64))
    if n > 4096:
        raise ValueError("skip exceeds surface probe budget")

    def clearance(t):
        x, y, z = position(row, t)
        gap = y - sample(t, [x, 0., z])[1]
        if not math.isfinite(gap) or (gap <= 0 if a < t < b else gap < -1e-9):
            raise ValueError(f"surface crossed or grazed before authored contact at {b}s (probe {t}s)")
        return gap

    # Chebyshev nodes concentrate checks near takeoff and impact.
    for i in range(n):
        clearance(a + (b-a)*math.sin(math.pi*i/(2*n))**2)
    # A zero relative closing speed can still give positive interior gaps.
    h = min(1e-5, (b-a)/64)
    speed = (4*clearance(b-h) - clearance(b-2*h) - 3*clearance(b))/(2*h)
    if speed <= 1e-5:
        raise ValueError("grazing surface arrival")


def apply(project, library, pkg, world):
    selected = project["connected"]["dynamics"]
    tracks = world["tracks"]
    if not isinstance(selected, dict) or not selected or selected.keys() - tracks.keys():
        raise ValueError("dynamics must select existing tracks")
    version = getattr(library, "DIRECTOR_CURVES", None)
    if type(version) is not int or version != 1:
        raise ValueError("dynamics requires a Library supporting DIRECTOR_CURVES=1")

    for iid in world["order"]:
        if iid not in selected:
            continue
        opts, rows = selected[iid], tracks[iid]
        if not isinstance(opts, dict) or opts.keys() - {"restitution"}:
            raise ValueError(f"{iid}: invalid dynamics controls")
        retain = opts.get("restitution")
        if "restitution" in opts and (type(retain) not in (int, float) or not 0 < retain <= 1 or
                                      sum(r["kind"] == "skip" for r in rows) < 2):
            raise ValueError(f"{iid}: restitution requires rebounds and a value in (0,1]")
        if retain is not None:
            check_values([retain])
        # Read the untracked subject without differencing across launch.
        base = dict(world, tracks={k: v for k, v in tracks.items() if k != iid},
                    contacts={k: v for k, v in world["contacts"].items() if v["subject"] != iid})

        def initial(t):
            return library.sample_pose(project, pkg, base, iid, t=t)["pos"]

        for index, row in enumerate(rows):
            if row["kind"] == "skip" and index and rows[index-1]["kind"] != "skip":
                raise ValueError(f"{iid}: a dynamic skip must be first or immediately follow a skip")
            a, b = row["start_s"], row["end_s"]
            check_values([a, b, b-a, row.get("speed_mps", 0), row.get("height_m", 0),
                          *row.get("velocity_mps", []), *row.get("target", {}).get("offset", [])])
            if (not f32(a) < f32((a+b)/2) < f32(b) or
                    not math.isclose(f32(f32(b)-f32(a)), b-a, rel_tol=1e-4)):
                raise ValueError(f"{iid}: interval collapses at renderer precision")
        start = rows[0]["start_s"]
        p = initial(start)
        check_values(p)
        v = _velocity(initial, start, -min(.0001, start/2) if start else min(.0001, rows[0]["end_s"]/4))
        incoming = None
        for k, row in enumerate(rows):
            a, b, kind = row["start_s"], row["end_s"], row["kind"]
            d = b-a
            h = min(.0001, d/4)

            def anchor(t, offset=None):
                ref = row["target"]
                if offset is not None:
                    ref = dict(ref, offset=offset)
                return library.sample_pose(project, pkg, world, **ref, t=t)

            def target(t, offset=None):
                pos = anchor(t, offset)["pos"]
                check_values(pos)
                return pos

            lift = 0.
            if kind in ("settle", "ride", "turn", "skip"):
                q = target(b)
            if kind == "ride":
                p, v = q, _velocity(target, b, -h)
                continue
            if kind == "settle":
                lift = row["height_m"]
                w = _velocity(target, b, min(h, (rows[k+1]["end_s"]-b)/4))
            elif kind == "turn":
                speed = row.get("speed_mps", min(math.hypot(*v), math.dist(p, q)/d))
                w = _turn(p, q, v, speed, d)
                check_turn(p, q, v, w, d)
                # Recheck with the actual time subtraction and rounded literals.
                check_turn(*([f32(x) for x in vec] for vec in (p, q, v, w)), f32(f32(b)-f32(a)))
            elif kind == "skip":
                ref = row["target"]
                if ref["anchor"] != "surface" or ref["offset"][1] != 0 or (
                        incoming is not None and rows[k-1]["target"]["instance"] != ref["instance"]):
                    raise ValueError("skips require one surface at zero vertical offset")
                # Solve relative to the chord between the two water heights.
                floor = target(a, [p[0], 0., p[2]])[1]
                slope = (q[1]-floor)/d
                v, w = skip([p[0], p[1]-floor, p[2]], [q[0], 0., q[2]], d,
                            row["height_m"], incoming, retain)
                incoming = w.copy()  # impact in the water chord frame
                v[1] += slope
                w[1] += slope
                if w[1] >= 0 or k and v[1] <= 0:
                    raise ValueError("invalid vertical skip response")
            else:  # Release inherits the anchor velocity. Sink dissipates impact speed.
                goal = row["velocity_mps"]
                if kind == "sink":
                    v = [goal[0], min(goal[1], v[1]*.25), goal[2]]
                w = goal if b == project["duration_s"] else [0., 0., 0.]
                # Integral of the quadratic Bezier velocity (entry, goal, exit).
                q = [x + d*(u + g + z)/3 for x, u, g, z in zip(p, v, goal, w)]
            check_values([*p, *q, *v, *w, lift])
            row["curve"] = dict(p0=p, p1=q, v0=v, v1=w, lift_m=lift)
            if kind in ("turn", "settle"):
                entry = library.sample_pose(project, pkg, world, iid, t=a)
                check_blend(entry, row, anchor)
            if kind == "skip":
                _sweep(row, target)
            p, v = q, w
