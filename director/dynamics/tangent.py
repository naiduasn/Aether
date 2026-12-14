"""Continuous tangent safety for a turn's cubic Hermite (Y up, metres, seconds).

The Hermite p(u) from p0 to p1 with end velocities v0, v1 over duration T has the
u-derivative B(u) = T * dp/dt, an exact quadratic Bezier with controls
    T v0,  3(p1 - p0) - T(v0 + v1),  T v1.
The renderer falls back (no heading) when speed or horizontal/total ratio drops near
FLOOR. check_turn proves, for every u in [0, 1], that the float32 tangent stays clear of
both fallbacks, by de Casteljau subdivision of B: on a subinterval, B lies in the convex
hull of its controls, so |B| >= |c0| - max|ci - c0| and |B| <= max|ci| (likewise for the
horizontal xz projection). Unproven after MAX_DEPTH halvings counts as unsafe.

A start from exact rest (v0 == 0) is a deliberate stall: B = u C(u) with C linear, so
the same proof runs on C, scaled by EARLY. That bounds the fallback-and-noise ramp to
u < EARLY; past it every bound grows with u.
"""

from math import hypot

FLOOR = 1e-6       # renderer fallback threshold, for speed (m/s) and horizontal/total
MARGIN = 2.0       # "near" FLOOR: demand twice the threshold after roundoff
EARLY = 1e-3       # a start from rest must leave the fallback by u = EARLY
MAX_DEPTH = 10     # at most 2**11 - 1 subintervals per check
ULP = 2.0 ** -24   # float32 unit roundoff
OPS = 32           # covers the ~dozen float32 ops of the renderer's tangent, with slack


def check_values(values):
    # Keep headroom for Hermite products, squared norms and three-term sums.
    # Zero is valid, but Metal can flush subnormal literals to zero.
    for x in values:
        if type(x) not in (float, int) or (x != 0 and not 2**-126 <= abs(x) <= 2**56):
            raise ValueError("motion values must be zero or normal and within renderer limits")


def _norm(c, axes=(0, 1, 2)):
    return hypot(*(c[i] for i in axes))


def _split(ctrl):
    """de Casteljau halves of a Bezier control list."""
    left, right, row = [], [], ctrl
    while row:
        left.append(row[0])
        right.append(row[-1])
        row = [[(a + b) / 2 for a, b in zip(p, q)] for p, q in zip(row, row[1:])]
    return left, right[::-1]


def _proved(ctrl, scale, err, T):
    c0 = ctrl[0]
    lo = _norm(c0) - max(_norm([a - b for a, b in zip(c, c0)]) for c in ctrl)
    lo_h = _norm(c0, (0, 2)) - max(_norm([a - b for a, b in zip(c, c0)], (0, 2)) for c in ctrl)
    hi = max(_norm(c) for c in ctrl)
    return (scale * lo - err >= MARGIN * FLOOR * T and
            scale * lo_h - err >= MARGIN * FLOOR * (scale * hi + err))


def _prove(ctrl, scale, err, T, u0=0.0, width=1.0, depth=0):
    if _proved(ctrl, scale, err, T):
        return
    if depth == MAX_DEPTH or not _proved([ctrl[0]], scale, err, T):
        # A failed exact point is a definite failure; depth exhaustion is conservative.
        raise ValueError(f"unsafe turn tangent near u={u0:.6g}: speed stalls, reverses "
                         f"or turns near vertical")
    left, right = _split(ctrl)
    _prove(left, scale, err, T, u0, width / 2, depth + 1)
    _prove(right, scale, err, T, u0 + width / 2, width / 2, depth + 1)


def check_turn(p0, p1, v0, v1, duration):
    """Raise ValueError unless the turn tangent is safely non-degenerate on all of [0, 1]."""
    if any(len(v) != 3 for v in (p0, p1, v0, v1)):
        raise ValueError("expected three coordinates")
    check_values([*p0, *p1, *v0, *v1, duration])
    if duration <= 0:
        raise ValueError("turn needs positive duration")
    T = duration
    d0 = [T * a for a in v0]
    d1 = [3 * (b - a) - T * (x + y) for a, b, x, y in zip(p0, p1, v0, v1)]
    d2 = [T * a for a in v1]
    # Float32 error of the evaluated tangent: absolute positions enter via p1 - p0.
    size = 6 * max(map(abs, (*p0, *p1))) + T * max(map(abs, (*v0, *v1)))
    err = OPS * ULP * size
    if max(_norm(c) for c in (d0, d1, d2)) / T > 2**58:
        raise ValueError("turn tangent overflows float32")
    if any(v0):
        _prove([d0, d1, d2], 1.0, err, T)
    else:  # B = u C(u), C linear from 2 d1 to d2
        _prove([[2 * a for a in d1], d2], EARLY, err, T)
