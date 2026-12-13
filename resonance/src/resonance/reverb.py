"""Synthetic hall: separate stereo noise impulse responses with frequency-dependent decay."""

import numpy as np
from scipy import signal as s

from .dsp import RATE, env, filt, time

HALL_BANDS = ((118, 590, 3.65), (590, 4390, 3.11), (4390, 11500, 1.96))
HALL_REFLECTIONS = ((0.024, 0.27), (0.037, 0.23), (0.051, 0.21), (0.077, 0.16), (0.091, 0.14), (0.117, 0.11))


def hall_ir(rng, rate=RATE, length=4.1, bands=HALL_BANDS, reflections=HALL_REFLECTIONS):
    """Left and right impulse responses, shape (n, 2). bands are (low Hz, high Hz, RT60 s); reflections are
    (delay s, level). Draws from rng in a fixed order: per channel, the band noises, then a jitter and a sign
    per reflection. Pass the room its own stream so that no event can change it."""
    t = time(length, rate)
    if len(t) < 3:
        raise ValueError("hall length must span at least three samples")
    irs = np.zeros((len(t), 2))
    for j in [0, 1]:
        ir = 0.0
        for low, high, rt in bands:
            layer = filt(rng.standard_normal(len(t)), [low, high], "band", 1, rate)
            ir += layer * env(t, 0.063, 0.67) * np.exp(-t * 6.9 / rt)
        energy = np.linalg.norm(ir)
        if not np.isfinite(energy) or energy == 0:
            raise ValueError('hall bands must produce a finite, nonzero response')
        ir = ir / energy * 1.05
        for delay, level in reflections:
            # always draw, so a short hall keeps the same stream position; drop taps outside the response,
            # including negative indices that would otherwise wrap to the tail
            k = int((delay + rng.uniform(-0.004, 0.004)) * rate)
            sign = rng.choice([-1, 1])
            if 0 <= k < len(ir):
                ir[k] += level * sign
        irs[:, j] = ir
    return irs


def reverberate(send, irs, rate=RATE, highpass=148, lowpass=7800):
    """Wet stereo signal for a send bus through left and right impulse responses, cross-fed 69/31 and band-limited."""
    wet = np.zeros_like(send)
    for j in [0, 1]:
        src = send[:, j] * 0.69 + send[:, 1 - j] * 0.31
        wet[:, j] = s.oaconvolve(src, irs[:, j])[: len(send)]
    wet = filt(wet, highpass, "high", rate=rate)
    return filt(wet, lowpass, rate=rate)


def hall(send, rng, rate=RATE, length=4.1, bands=HALL_BANDS, reflections=HALL_REFLECTIONS, highpass=148, lowpass=7800):
    """reverberate(send, hall_ir(rng, ...))."""
    return reverberate(send, hall_ir(rng, rate, length, bands, reflections), rate, highpass, lowpass)
