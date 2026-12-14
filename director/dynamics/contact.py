"""Analytic skip between two contacts on a static horizontal plane (Y up, metres, seconds).

skip() returns Hermite end velocities (v0, v1) for the cubic Hermite from p0 to p1 over
duration. The plane is the impact plane y = p1[1]. Vertical motion is the chord plus the
quadratic lift 4*h*u*(1-u); horizontal motion is quadratic too, so
the whole path is an exact quadratic Bezier and every check below is closed form, no sampling.
"""

from math import fsum, hypot, isfinite

EPS = 1e-9  # metres


def _vec(name, value):
    try:
        out = [float(c) for c in value]
    except TypeError as error:
        raise ValueError(f"{name}: expected three numbers") from error
    if len(out) != 3 or not all(isfinite(c) for c in out):
        raise ValueError(f"{name}: expected three finite numbers, got {value!r}")
    return out


def _positive_on_unit(c0, c1, c2):
    """True when c0 + c1*u + c2*u*u > 0 for every u in [0, 1]."""
    lows = [c0, c0 + c1 + c2]
    if c2 > 0 and 0 < -c1 / (2 * c2) < 1:
        lows.append(c0 - c1 * c1 / (4 * c2))
    return min(lows) > 0


def _hermite(a, b, ta, tb):
    """Power-basis coefficients [k0, k1, k2, k3] of a 1-D Hermite with end tangents ta, tb."""
    return [a, ta, 3 * (b - a) - 2 * ta - tb, 2 * (a - b) + ta + tb]


def skip(p0, p1, duration, height, incoming=None, retain=None):
    p0, p1 = _vec("p0", p0), _vec("p1", p1)
    T, h = float(duration), float(height)
    if not (isfinite(T) and T > 0):
        raise ValueError(f"duration: expected finite > 0 seconds, got {duration!r}")
    if not (isfinite(h) and h > 0):
        raise ValueError(f"height: expected finite > 0 metres, got {height!r}")

    plane = p1[1]
    rise = p0[1] - plane  # start clearance above the impact plane
    dx, dz = p1[0] - p0[0], p1[2] - p0[2]
    L = hypot(dx, dz)
    if L <= EPS:
        raise ValueError("degenerate skip: no horizontal travel between contacts")
    ux, uz = dx / L, dz / L

    if incoming is None:
        if rise < 0:
            raise ValueError(f"p0 is {-rise:.6g} m below the impact plane")
        along = L  # launch: uniform horizontal travel
    else:
        vin = _vec("incoming", incoming)
        if abs(rise) > EPS:
            raise ValueError(f"rebound must start on the plane; p0 is {rise:.6g} m off it")
        rise = 0.0
        if not vin[1] < 0:
            raise ValueError(f"incoming: expected downward impact velocity, got vy={vin[1]!r}")
        # Constrain only progress along the chord. Carry the lateral velocity
        # through the join and bend toward the new heading during flight.
        along = (vin[0] * ux + vin[2] * uz) * T
        # s(u) is quadratic with s'(0)=along, s'(1)=2L-along: monotone iff 0 < along < 2L.
        if not 0 < along < 2 * L:
            what = "reversal" if along <= 0 else "overshoot"
            raise ValueError(f"tangential entry {along / T:.6g} m/s forces {what} over {L:.6g} m in {T:.6g} s")
        if retain is not None:
            e = float(retain)
            if not (isfinite(e) and 0 < e <= 1):
                raise ValueError(f"retain: expected restitution in (0, 1], got {retain!r}")
            h = e * -vin[1] * T / 4  # launch vy = e*|vin_y| = 4h/T on a level chord

    # End tangents in u units (metres per unit u), then m/s.
    s0, s1 = along, 2 * L - along
    y0, y1 = -rise + 4 * h, -rise - 4 * h  # dy = -rise
    v0 = [s0 * ux / T, y0 / T, s0 * uz / T]
    v1 = [s1 * ux / T, y1 / T, s1 * uz / T]
    if incoming is not None:
        for axis in (0, 2):
            v0[axis] = vin[axis]
            v1[axis] = 2 * (p1[axis] - p0[axis]) / T - vin[axis]
    if not all(isfinite(x) for x in v0 + v1):
        raise ValueError("non-finite skip velocity")
    _validate(rise, L, ux, uz, v0, v1, T)
    return v0, v1


def _validate(rise, L, ux, uz, v0, v1, T):
    """Continuous checks on the Hermite the caller will build from (v0, v1)."""
    # Height above the plane g(u) = y(u) - plane; g(1) = 0, so g = (1-u) q(u) exactly.
    k0, k1, k2, k3 = _hermite(rise, 0.0, v0[1] * T, v1[1] * T)
    if abs(fsum((k0, k1, k2, k3))) > EPS:
        raise ValueError("internal: vertical Hermite does not end on the plane")
    q0, q1, q2 = k0, k0 + k1, -k3
    # q > 0 on (0, 1] means no contact before impact and a strict downward touch-down (g'(1) = -q(1)).
    if q0 > 0:
        clear = _positive_on_unit(q0, q1, q2)
    else:  # lift-off from the plane: q = u (q1 + q2 u), needs a strict upward start
        clear = q0 == 0 and q1 > 0 and q1 + q2 > 0
    if not clear:
        raise ValueError("path penetrates or grazes the plane before impact")
    # Along-chord travel s(u) must rise strictly from 0 to L: s'(u) > 0 means no reversal or overshoot.
    t0 = (v0[0] * ux + v0[2] * uz) * T
    t1 = (v1[0] * ux + v1[2] * uz) * T
    _, a1, a2, a3 = _hermite(0.0, L, t0, t1)
    if not _positive_on_unit(a1, 2 * a2, 3 * a3):
        raise ValueError("along-chord travel reverses or overshoots")
