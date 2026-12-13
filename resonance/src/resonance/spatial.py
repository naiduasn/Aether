"""Path-driven spatial audio: stereo placement, distance attenuation, Doppler shift and propagation delay,
first-order image-source reflections for each environment and a submerged listener's low-pass.

A Path holds exported knots, exact seconds and metres, and is read linearly between them. Resonance never
evaluates a camera curve or rotates coordinates: Aether exports positions and the listener's right axis,
Director validates them and owns the clock. place() reads a mono source signal, defined in emission time from
its start sample, at the retarded time τ = t - |S(τ) - L(t)| / c of every output sample t. The delay is applied
there and only there, and Doppler follows from its rate of change, for a moving source, listener or both.

Modeled, not measured: point sources radiating equally in all directions, 1/r spreading from a reference
distance, no air absorption, level-only panning (no interaural delay, no front/back or height cues), first-order
reflections from infinite planes with a frequency-flat or low-passed coefficient, and a still medium.
Paths faster than half the speed of sound are refused: this is a subsonic model.
"""

from dataclasses import dataclass
from fractions import Fraction
import math

import numpy as np

from .dsp import RATE, filt
from .mixer import At

AIR = 343  # m/s, dry air at 20 °C
WATER = 1481  # m/s, fresh water at 20 °C
MAX_MACH = Fraction(1, 2)  # the fastest source or listener this model accepts, as a fraction of the medium's speed


def _seconds(value):
    if isinstance(value, (list, tuple)):
        return Fraction(*value)
    if isinstance(value, float):
        raise TypeError("knot times must be exact: an int, Fraction, decimal string or [numerator, denominator]")
    return Fraction(value)


def _point(p):
    """Three finite coordinates, each an int, float, Fraction or decimal string, as exact Fractions."""
    if not isinstance(p, (list, tuple, np.ndarray)) or len(p) != 3:
        raise ValueError(f"expected three coordinates, got {p!r}")
    try:
        if any(isinstance(v, (bool, np.bool_)) for v in p):
            raise TypeError("a bool is not a coordinate")
        return tuple(Fraction(v) for v in p)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"expected three finite coordinates, got {p!r}") from error


def _finite(value, name, low=None):
    if isinstance(value, bool) or not isinstance(value, (int, float, Fraction, np.integer, np.floating)) \
            or not math.isfinite(value) or (low is not None and value <= low):
        raise ValueError(f"{name} must be a finite number{'' if low is None else f' above {low}'}, not {value!r}")
    return value


class Path:
    """Knots (exact seconds, xyz metres in the exporter's frame), linear between them and held beyond the ends."""

    def __init__(self, times, xyz):
        self.times = [_seconds(t) for t in times]
        self.exact = [_point(p) for p in xyz]  # decimal strings stay exact
        self.xyz = np.array([[float(v) for v in p] for p in self.exact]).reshape(-1, 3)
        if not self.times or len(self.times) != len(self.xyz):
            raise ValueError("a path needs one xyz per knot time")
        if any(b <= a for a, b in zip(self.times, self.times[1:])):
            raise ValueError("knot times must increase")
        if not np.isfinite(self.xyz).all():
            raise ValueError("knot positions must be finite")

    @classmethod
    def intervals(cls, rows):
        """Director D0.3 rows [start, end, from_xyz, to_xyz], each start equal to the previous end."""
        times, xyz = [rows[0][0]], [rows[0][2]]
        for i, (a, b, p, q) in enumerate(rows):
            if _seconds(a) != _seconds(times[-1]) or [Fraction(v) for v in p] != [Fraction(v) for v in xyz[-1]]:
                raise ValueError(f"interval {i} does not start where the previous one ends")
            times.append(b)
            xyz.append(q)
        return cls(times, xyz)

    @classmethod
    def still(cls, xyz):
        return cls([0], [xyz])

    @property
    def static(self):
        return all(p == self.exact[0] for p in self.exact)

    def speed(self):
        """The fastest straight segment, m/s."""
        if len(self.times) < 2:
            return 0.0
        dt = np.array([float(b - a) for a, b in zip(self.times, self.times[1:])])
        return float((np.linalg.norm(np.diff(self.xyz, axis=0), axis=1) / dt).max())

    def at(self, k, origin, rate=RATE):
        """Positions at samples origin + k. Knot samples are taken relative to origin exactly, so a path and a
        start moved by the same number of samples give identical floats."""
        knots = np.array([float(t * rate - origin) for t in self.times])
        k = np.asarray(k, float)
        return np.stack([np.interp(k, knots, self.xyz[:, i]) for i in range(3)], axis=-1)


@dataclass(frozen=True)
class Plane:
    """An infinite reflecting plane where coordinate `axis` (0 x, 1 y, 2 z) equals `offset` metres. `gain` is the
    pressure reflection coefficient, negative for a pressure-release surface such as water seen from below.
    `cutoff` low-passes the reflection, standing in for scattering from a rough surface."""
    axis: int
    offset: float
    gain: float
    cutoff: float | None = None

    def __post_init__(self):
        if self.axis not in (0, 1, 2) or isinstance(self.axis, bool):
            raise ValueError(f"axis must be 0, 1 or 2, not {self.axis!r}")
        _finite(Fraction(self.offset) if isinstance(self.offset, str) else self.offset, "offset")
        if abs(_finite(self.gain, "gain")) > 1:
            raise ValueError("a reflection coefficient lies in [-1, 1]")
        if self.cutoff is not None:
            _finite(self.cutoff, "cutoff", 0)


@dataclass(frozen=True)
class Environment:
    """The medium's speed of sound, first-order reflecting planes and an optional low-pass at the listener."""
    name: str
    speed: float
    planes: tuple = ()
    cutoff: float | None = None

    def __post_init__(self):
        _finite(self.speed, "speed of sound", 0)
        if self.cutoff is not None:
            _finite(self.cutoff, "cutoff", 0)
        if not all(isinstance(p, Plane) for p in self.planes):
            raise ValueError("planes must be Plane instances")


OPEN = Environment("open air", AIR)
# Water is far denser than air, so a calm sea reflects airborne sound almost fully and in phase. The 0.8 and
# 4 kHz roll-off are a modeled allowance for a wind-roughened surface, not a measurement.
SEA = Environment("air over the sea", AIR, (Plane(1, 0, 0.8, 4000),))


def underwater(surface=0, bottom=-2, bottom_gain=0.4):
    """A submerged listener: sound at 1,481 m/s, the surface inverting its reflection (coefficient -0.9) and a
    soft bottom. The 1 kHz low-pass is a film convention for hearing through water, not propagation loss."""
    return Environment("under water", WATER, (Plane(1, surface, -0.9), Plane(1, bottom, bottom_gain, 2000)), 1000)


def _reflect(path, plane):
    if plane is None:
        return path
    m = Fraction(plane.offset)
    return Path(path.times, [p[:plane.axis] + (2 * m - p[plane.axis],) + p[plane.axis + 1:] for p in path.exact])


def _exact_distance(a, b):
    """|a - b| as a Fraction: exact when the squared distance is a rational square, else the nearest double."""
    d2 = sum((p - q) ** 2 for p, q in zip(a, b))
    n, d = math.isqrt(d2.numerator), math.isqrt(d2.denominator)
    return Fraction(n, d) if n * n == d2.numerator and d * d == d2.denominator else Fraction(math.sqrt(d2))


def delay_samples(distance, rate=RATE, speed=AIR):
    """A fixed propagation delay, rounded once, ties to even, as Director rounds an arrival."""
    return round(Fraction(distance) / Fraction(speed) * rate)


def place(x, start, source, listener, rate=RATE, *, environment=OPEN, right=(1, 0, 0), reference=1.0, width=1.0):
    """Render mono x, emitted from source starting at `start` (an At, or seconds as Mixer.add rounds them), as
    heard at listener. Returns (first_sample, stereo float64 (n, 2)) beginning at the emission start and long
    enough for the last emitted sample to arrive through every path. Add it once with
    Mixer.add(At(first_sample), y, 1, 0, send): the propagation delay is already inside.

    Gain is reference / max(distance, reference) at the distance the sound travelled. Pan is width × the
    source's offset along the listener's right axis (a tuple or a Path of unit vectors from the exporter) over
    that distance, with Mixer's constant-power law. A fixed source and listener get a whole-sample delay,
    rounded once; moving ones are read between samples by linear interpolation."""
    x = np.asarray(x, float)
    if x.ndim != 1 or not len(x) or not np.isfinite(x).all():
        raise ValueError("x must be a nonempty finite mono signal")
    if isinstance(rate, bool) or not isinstance(rate, (int, np.integer)) or rate <= 0:
        raise ValueError(f"rate must be a positive integer, not {rate!r}")
    _finite(reference, "reference", 0)
    if not 0 <= _finite(width, "width") <= 1:
        raise ValueError("width must lie in [0, 1]")
    if not isinstance(source, Path) or not isinstance(listener, Path) or not isinstance(environment, Environment):
        raise ValueError("source and listener must be Paths and environment an Environment")
    for f in (environment.cutoff, *(p.cutoff for p in environment.planes)):
        if f is not None and f >= rate / 2:
            raise ValueError(f"cutoff {f} Hz must lie below Nyquist, {rate / 2} Hz")
    first = start.index(rate) if isinstance(start, At) else round(_finite(start, "start") * rate)
    if not isinstance(right, Path):
        right = np.array(_point(right), float)
        if not np.linalg.norm(right) > 0:
            raise ValueError("the right axis must not be zero")
    else:
        lengths = np.linalg.norm(right.xyz, axis=1)
        if (lengths == 0).any() or not np.isfinite(lengths).all():
            raise ValueError("the right axis must have finite nonzero length at every knot")
        # Opposite directions interpolate through zero, possibly between output samples.
        axes = right.xyz / lengths[:, None]
        if (np.linalg.norm(axes[1:] + axes[:-1], axis=1) < 1e-12).any():
            raise ValueError("the right axis must not reverse between knots")
    c = environment.speed
    for name, path in (("source", source), ("listener", listener)):
        if path.speed() >= MAX_MACH * c:
            raise ValueError(f"{name} moves at {path.speed():.6g} m/s, beyond this subsonic model's "
                             f"{float(MAX_MACH * c):g} m/s in {environment.name}")
    static = source.static and listener.static
    images = [(_reflect(source, plane), plane) for plane in (None, *environment.planes)]
    pad = round(0.05 * rate) if environment.cutoff or any(p.cutoff for p in environment.planes) else 0
    if static:
        delays = [delay_samples(_exact_distance(s.exact[0], listener.exact[0]), rate, c) for s, _ in images]
        n = len(x) + max(delays) + 1 + pad
    else:
        # Grow the window until the last emitted sample has arrived through every path.
        n = len(x) + 1 + pad + max(math.ceil(float(np.linalg.norm(s.xyz - listener.xyz[:, None], axis=-1).max())
                                             / c * rate) for s, _ in images)
    k = np.arange(n, dtype=float)
    ear = listener.at(k, first, rate)
    axis = right.at(k, first, rate) if isinstance(right, Path) else np.broadcast_to(right, ear.shape)
    length = np.linalg.norm(axis, axis=-1, keepdims=True)
    if not (length > 1e-6 * np.linalg.norm(axis, axis=-1, keepdims=True).max()).all():
        raise ValueError("the right axis passes through zero between knots: knots too far apart or reversed")
    axis = axis / length
    padded = np.concatenate([[0.0], x, [0.0]])  # silence either side, so a lone sample read between two is kept
    out, end = np.zeros((n, 2)), 0
    for i, (image, plane) in enumerate(images):
        if static:
            tau = k - delays[i]
            offset = image.xyz[0] - ear
        else:
            tau = k.copy()
            for _ in range(60):  # converges by v / c per step; stationary sources need one
                offset = image.at(tau, first, rate) - ear
                nxt = k - np.linalg.norm(offset, axis=-1) / c * rate
                done = np.abs(nxt - tau).max() < 1e-9
                tau = nxt
                if done:
                    break
            else:
                raise ValueError("retarded time did not converge")
            offset = image.at(tau, first, rate) - ear
        if tau[-1] < len(x):
            raise ValueError("internal: the render window ends before the last emitted sample arrives")
        distance = np.linalg.norm(offset, axis=-1)
        position = tau + 1  # into padded
        live = (position > 0) & (position < len(x) + 1)
        if not live.any():
            raise ValueError("internal: no output sample hears the source")
        end = max(end, int(np.flatnonzero(live)[-1]) + 2 + pad)
        j = np.clip(np.floor(position), 0, len(x)).astype(int)
        frac = position - j
        heard = np.where(live, padded[j] + frac * (padded[j + 1] - padded[j]), 0.0)
        gain = (1.0 if plane is None else plane.gain) * reference / np.maximum(distance, reference)
        lateral = np.einsum("ij,ij->i", offset, axis) / np.maximum(distance, 1e-12)
        pan = np.clip(width * lateral, -1, 1)
        part = (heard * gain)[:, None] * np.sqrt(1 + np.array([-1.0, 1.0]) * pan[:, None])
        if plane is not None and plane.cutoff:
            part = filt(part, plane.cutoff, rate=rate)
        out += part
    out = out[:end]  # trim silence after the last arrival, keeping any filter's tail
    if environment.cutoff:
        out = filt(out, environment.cutoff, rate=rate)
    return first, out
