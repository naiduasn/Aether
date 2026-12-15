"""Tune: a small, self-contained pitched instrument for scheduled cartoon music. It uses no sample files.

tune(rng, seconds, notes, instrument="mallet") returns stereo float64 of exactly round(seconds × rate) samples.
Each note is [start_s, pitch, length_s, velocity] or [start_s, pitch, length_s, velocity, pan]:

- start_s lies in [0, seconds).
- pitch is an integer MIDI note from 24 to 108.
- length_s lies in (0, 8].
- velocity lies in (0, 1].
- pan lies in [-1, 1] and defaults to 0.

A note sounds from its start sample. It holds for its length and then releases. The buffer end truncates it.
Each partial rings down on its own, so a long note fades before its release. Partials at or above 0.45 × rate are dropped.

Instruments:

- mallet: an inharmonic struck bar with a bright, quickly fading overtone.
- pluck: a harmonic string that darkens as it decays.
- bass: a round, low pluck.

Randomness: per note, in order, one normal for a detune of at most 4 cents, then one uniform phase per partial
the instrument defines (including dropped partials). The same rng state gives the same samples. Edit a note's
values and only that note and those after it draw differently. Give each scheduled event its own stream.
"""

import math

import numpy as np

from .dsp import RATE, freq, pi

MAX_SECONDS, MAX_NOTES, MAX_LENGTH = 600, 512, 8.0
# (relative frequency, amplitude, decay time as a fraction of the note's base decay)
VOICES = {
    "mallet": dict(partials=((1.0, 1.0, 1.0), (2.756, 0.32, 0.45), (5.404, 0.11, 0.2), (8.933, 0.04, 0.1)),
                   decay=1.1, attack=0.002, release=0.12),
    "pluck": dict(partials=tuple((k, math.exp(-0.28 * k) / k, 1 / (1 + 0.55 * (k - 1))) for k in range(1, 9)),
                  decay=0.9, attack=0.003, release=0.08),
    "bass": dict(partials=((1, 1.0, 1.0), (2, 0.3, 0.6), (3, 0.08, 0.4), (4, 0.03, 0.3)),
                 decay=1.0, attack=0.006, release=0.1),
}
INSTRUMENTS = tuple(VOICES)


def check(seconds, notes, instrument="mallet"):
    """Refuse anything outside the documented bounds. Returns the notes as (start, pitch, length, velocity, pan)."""
    if instrument not in VOICES:
        raise ValueError(f"tune instrument must be one of {INSTRUMENTS}, not {instrument!r}")
    if type(seconds) not in (int, float) or not 0 < seconds <= MAX_SECONDS or not math.isfinite(seconds):
        raise ValueError(f"tune seconds must lie in (0, {MAX_SECONDS}]")
    if not isinstance(notes, list) or not 0 < len(notes) <= MAX_NOTES:
        raise ValueError(f"tune needs 1 to {MAX_NOTES} notes")
    out = []
    for i, n in enumerate(notes):
        if not isinstance(n, list) or len(n) not in (4, 5) or any(type(v) not in (int, float) or not math.isfinite(v) for v in n):
            raise ValueError(f"note {i}: expected [start_s, pitch, length_s, velocity] with an optional pan")
        start, pitch, length, velocity, pan = (*n, 0) if len(n) == 4 else n
        if not 0 <= start < seconds:
            raise ValueError(f"note {i}: start must lie in [0, {seconds})")
        if type(pitch) is not int or not 24 <= pitch <= 108:
            raise ValueError(f"note {i}: pitch must be an integer MIDI note from 24 to 108")
        if not 0 < length <= MAX_LENGTH:
            raise ValueError(f"note {i}: length must lie in (0, {MAX_LENGTH}]")
        if not 0 < velocity <= 1:
            raise ValueError(f"note {i}: velocity must lie in (0, 1]")
        if not -1 <= pan <= 1:
            raise ValueError(f"note {i}: pan must lie in [-1, 1]")
        out.append((start, pitch, length, velocity, pan))
    return out


def tune(rng, seconds, notes, instrument="mallet", rate=RATE):
    rows = check(seconds, notes, instrument)
    voice = VOICES[instrument]
    n = round(seconds * rate)
    out = np.zeros((n, 2))
    for start, pitch, length, velocity, pan in rows:
        f = freq(pitch) * 2 ** (float(np.clip(rng.standard_normal() * 1.5, -4, 4)) / 1200)
        phases = rng.uniform(0, 2 * pi, len(voice["partials"]))
        first = round(start * rate)
        m = min(n - first, round((length + voice["release"]) * rate))
        if m <= 0:
            continue
        t = np.arange(m) / rate
        # Higher notes ring shorter, as on a real bar or string.
        base = voice["decay"] * min(max((440 / f) ** 0.35, 0.3), 2.5)
        y = np.zeros(m)
        for (k, amp, tau), phase in zip(voice["partials"], phases):
            if k * f < 0.45 * rate:
                y += amp * np.sin(2 * pi * k * f * t + phase) * np.exp(-t / (base * tau))
        up = np.sin(0.5 * pi * np.clip(t / voice["attack"], 0, 1)) ** 2
        down = np.cos(0.5 * pi * np.clip((t - length) / voice["release"], 0, 1)) ** 2
        y *= 0.25 * velocity * up * down
        out[first:first + m] += y[:, None] * np.sqrt([1 - pan, 1 + pan])
    return out
