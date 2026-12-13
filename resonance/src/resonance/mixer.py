"""Fixed-length stereo buses with constant-power panning and a reverb send."""

import numpy as np

from .dsp import RATE, env, filt


def _per_sample(v, n, name):
    """A scalar, or a length-n vector from shape (n,) or (n, 1)."""
    if np.isscalar(v):
        return v
    v = np.asarray(v)
    if v.ndim == 0:
        return v.item()
    if v.ndim == 2 and v.shape[1] == 1:
        v = v[:, 0]
    if v.shape != (n,):
        raise ValueError(f"{name} must be a scalar or have shape ({n},) or ({n}, 1), not {v.shape}")
    return v


class At:
    """An exact integer sample from a timeline, such as a Director cue, plus a signed musical offset in seconds.
    Offsets accumulate exactly as given (use Fraction for exact decimals) and are rounded once, ties to even,
    when the event is mixed: sample + round(offset * rate)."""

    __slots__ = ("sample", "offset")

    def __init__(self, sample, offset=0):
        if type(sample) is not int:
            raise TypeError(f"sample must be an int, not {sample!r}")
        self.sample, self.offset = sample, offset

    def __add__(self, seconds):
        return NotImplemented if isinstance(seconds, At) else At(self.sample, self.offset + seconds)

    __radd__ = __add__

    def __sub__(self, seconds):
        return NotImplemented if isinstance(seconds, At) else At(self.sample, self.offset - seconds)

    def index(self, rate):
        return self.sample + int(round(self.offset * rate))

    def __repr__(self):
        return f"At({self.sample}, {self.offset!r})"


class Mixer:
    def __init__(self, seconds, rate=RATE):
        self.rate = rate
        self.n = round(seconds * rate)
        self.dry = self.bus()
        self.send = self.bus()
        self.tap = None  # optional tap(bus, first_sample, pair, send): each contribution exactly as summed

    def bus(self):
        return np.zeros((self.n, 2))

    def add(self, start, x, g, pan=0, send=0.3, bus=None):
        """Mix x at start (seconds, or an At) into bus (default dry) and send * signal into the reverb send.
        g and pan may be scalars or per-sample arrays of shape (len(x),) or (len(x), 1), such as curve()
        sliced to the clip. Audio outside the buses is dropped."""
        bus = self.dry if bus is None else bus
        if x.ndim not in (1, 2) or x.ndim == 2 and x.shape[1] not in (1, 2):
            raise ValueError(f"x must have shape (n,), (n, 1) or (n, 2), not {x.shape}")
        g = _per_sample(g, len(x), "gain")
        pan = _per_sample(pan, len(x), "pan")
        if not np.all(np.abs(pan) <= 1):
            raise ValueError("pan must lie in [-1, 1]")
        a = start.index(self.rate) if isinstance(start, At) else round(start * self.rate)
        i = max(0, -a)
        j = min(self.n - a, len(x))
        a = max(a, 0)
        if j <= i:
            return
        x = x[i:j]
        if x.ndim == 1:
            x = x[:, None]
        if isinstance(pan, np.ndarray):
            pan = pan[i:j, None]
        if isinstance(g, np.ndarray):
            g = g[i:j, None]
        pair = x * g * np.sqrt(1 + np.array([-1.0, 1.0]) * pan)
        if self.tap:
            self.tap(bus, a, pair, send)
        bus[a : a + len(pair)] += pair
        if send:
            self.send[a : a + len(pair)] += pair * send

    def play(self, sample, start, ratio, d, v, pan, a, r, send, cut, shape=None, offset=0, bus=None):
        """Play a loaded (data, rate) sample at ratio speed with linear interpolation for up to d seconds,
        low-pass at cut Hz, attack a, release r and an optional gain shape across the note."""
        x, sr = sample
        speed = (sr / self.rate) * ratio
        n = min(round(d * self.rate), int((len(x) - 1 - offset * sr) / speed))
        if n < 5:
            return
        idx = np.arange(n) * speed + offset * sr
        j = idx.astype(int)
        y = x[j, :] + (idx - j)[:, None] * (x[j + 1] - x[j])
        t = np.arange(n) / self.rate
        if cut:
            y = filt(y, cut, rate=self.rate)
        v = _per_sample(v, n, "gain") * env(t, a, r)
        if shape:
            v *= np.interp(t / t[-1], np.linspace(0, 1, len(shape)), shape)
        self.add(start, y, v, pan, send, bus)

    def curve(self, times, values):
        """Per-sample gain column interpolated through (time, value) points."""
        return np.interp(np.arange(self.n) / self.rate, times, values)[:, None]
