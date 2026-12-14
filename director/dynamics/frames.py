"""Reject ill-conditioned orientation blends before compiling a shot."""

from math import dist, hypot


def _cross(a, b):
    x, y, z = a
    i, j, k = b
    return [y*k-z*j, z*i-x*k, x*j-y*i]


def _unit(v):
    length = hypot(*v)
    if not length > 0:
        raise ValueError("degenerate turn heading")
    return [x/length for x in v]


def _axes(pose):
    r, u, f = (pose[key] for key in ("right", "up", "fwd"))
    if not (all(abs(hypot(*v)-1) < 1e-5 for v in (r, u, f)) and
            dist(_cross(u, f), r) < 1e-5 and dist(_cross(f, r), u) < 1e-5):
        raise ValueError("degenerate motion frame")
    return r, u, f


def _heading(c, duration, u):
    tangent = [(6*u*(1-u)*(b-a)/duration + (3*u*u-4*u+1)*v + (3*u*u-2*u)*w)
               for a, b, v, w in zip(c["p0"], c["p1"], c["v0"], c["v1"])]
    f = _unit(tangent)
    r = _unit([f[2], 0., -f[0]])
    return r, _cross(f, r), f


def check_blend(entry, row, sample_anchor):
    source = _axes(entry)
    start = row["start_s"]
    duration = row["end_s"] - start
    # For two rotations, the smallest singular value of their linear blend
    # is >= |1-2w|. Only the neighbourhood of equal weights can collapse.
    for i in range(-4, 5):
        u = .5 + i*.0025
        if row["kind"] == "turn":
            dest = _heading(row["curve"], duration, u)
        else:
            dest = _axes(sample_anchor(start + duration*u))
        # 1 + trace(R0^T R1) = 4 cos²(theta/2). Guard all half turns,
        # including a roll that leaves forward unchanged but cancels up.
        trace = sum(a*b for p, q in zip(source, dest) for a, b in zip(p, q))
        if 1 + trace < 4 * .02**2:
            raise ValueError("opposed motion frames need an intermediate waypoint")
