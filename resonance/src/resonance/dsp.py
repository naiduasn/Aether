"""Signal helpers. float64 NumPy buffers and SciPy filters, as in the original Windward score."""

import numpy as np
from scipy import signal as s

RATE = 48000
pi = np.pi


def time(d, rate=RATE):
    return np.arange(round(d * rate)) / rate


def clip(a):
    return np.clip(a, 0, 1)


def freq(p):
    return 440 * 2 ** ((p - 69) / 12)


def rms(x):
    return np.sqrt(np.mean(x * x) + 1e-15)


def norm(x):
    return x / rms(x)


def filt(x, band, mode="low", n=2, rate=RATE):
    return s.sosfilt(s.butter(n, band, btype=mode, fs=rate, output="sos"), x, axis=0)


def env(t, a, r, d=None):
    """Sine-squared attack over a seconds and release over r seconds, ending at d."""
    if d is None:
        d = t[-1]
    # a or r of zero (or less) is an instant step: full level from t = 0, silent from t = d
    up = np.sin(1.570796 * clip(t / a)) ** 2 if a > 0 else (t >= 0) * 1.0
    down = np.sin(1.570796 * clip((d - t) / r)) ** 2 if r > 0 else (t < d) * 1.0
    return up * down


def noise(rng, t, lo, hi, rate=RATE):
    """Unit-RMS band-limited noise. Draws len(t) normals from rng."""
    return norm(filt(rng.standard_normal(len(t)), [lo, hi], "band", rate=rate))


def partials(ph, terms):
    """Sum of amplitude * sin(multiple * ph + phase) for each (amplitude, multiple, phase)."""
    y = 0
    for a, k, phase in terms:
        y = y + a * np.sin(k * ph + phase)
    return y


def drift(t, f, weights, rng, depth=0.5, wobble_hz=2.4):
    """Additive tone with a slow phase wobble per partial. Draws two uniforms per partial."""
    y = np.zeros_like(t)
    for i, w in enumerate(weights, 1):
        y += w * np.sin(
            2 * pi * f * i * t
            + depth * i * np.sin(wobble_hz * t + rng.random() * 6.28)
            + rng.random() * 6.28
        )
    return y
