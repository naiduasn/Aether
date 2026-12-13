"""Procedural Foley and ambience: droplet impacts on a leaf or water, leaf rustle, rain, a flowing stream, wind
and thunder.

Each function takes a NumPy Generator and draws from it in a fixed order, so give each event its own
stream(seed, event_id, purpose): the same inputs give the same samples, and a new seed gives a new take.
intensity runs from 0 to 1 and makes a sound louder, brighter and busier. seconds sets a sustained sound's
length. Impacts and rustle return mono float64 whose sample 0 is the contact. Sustained sounds return
stereo (n, 2) with partly correlated channels. Nothing loops: every sustained sound is synthesized for its
whole length from noise and slow random modulation. The raw float signals can exceed ±1.
Apply gain and check the mix peak before exporting fixed-point audio.
"""

from functools import lru_cache

import numpy as np
from scipy import signal as s

from .dsp import RATE, pi, time

SURFACES = ("leaf", "water")


def _level(intensity):
    if not np.isfinite(intensity) or not 0 <= intensity <= 1:
        raise ValueError("intensity must be between 0 and 1")
    return float(intensity)


def _frames(seconds, rate):
    if not np.isfinite(seconds) or round(seconds * rate) < 1:
        raise ValueError("seconds must give at least one sample")
    return round(seconds * rate)


@lru_cache(maxsize=64)
def _sos(lo, hi, rate):  # Design once per band for the rain generator.
    return s.butter(2, [lo, hi], btype="band", fs=rate, output="sos")


def _band(rng, n, lo, hi, rate):
    """Band-limited noise, unit RMS in expectation. Draws n normals."""
    x = s.sosfilt(_sos(lo, min(hi, 0.45 * rate), rate), rng.standard_normal(n))
    # unit RMS from the filter's noise bandwidth, not this draw, so loudness never depends on the take
    return x / np.sqrt(2 * (min(hi, 0.45 * rate) - lo) / rate)


def _rise(t, seconds):
    """0 → 1 over seconds, sine-squared, then 1."""
    return np.sin(0.5 * pi * np.clip(t / seconds, 0, 1)) ** 2 if seconds > 0 else np.ones_like(t)


def _wander(rng, n, hz, rate):
    """A smooth random curve with about hz independent values per second, near zero mean and unit spread.
    Draws ceil(n / rate * hz) + 4 normals."""
    knots = rng.standard_normal(int(np.ceil(n / rate * hz)) + 4)
    x = np.arange(n) / rate * hz
    i = x.astype(int)
    u = x - i
    u = u * u * (3 - 2 * u)  # smoothstep between knots: continuous slope, no corners
    return knots[i] * (1 - u) + knots[i + 1] * u


def _spread(common, left, right, corr):
    """Stereo from a shared and two private signals, with inter-channel correlation corr for equal powers."""
    return np.sqrt(corr) * common[:, None] + np.sqrt(1 - corr) * np.stack([left, right], axis=1)


def bubble(t, radius, amp=1.0, rise=0.1):
    """A Minnaert bubble ringing from t = 0 (van den Doel 2005): f0 = 3.26 / radius Hz, damping
    d = 0.13 / r + 0.0072 r^-1.5 per second, pitch rising by rise * d per second. radius in metres."""
    if not np.isfinite(radius) or radius <= 0:
        raise ValueError("bubble radius must be positive")
    f0 = 3.26 / radius
    d = 0.13 / radius + 0.0072 * radius**-1.5
    tt = np.maximum(t, 0)
    y = amp * np.sin(2 * pi * f0 * (tt + 0.5 * rise * d * tt * tt)) * np.exp(-d * tt)
    return np.where(t >= 0, y, 0.0)


def impact(rng, surface="water", intensity=0.5, size=1.0, rate=RATE):
    """One droplet hitting a surface, mono, 0.08 + 0.22 × size seconds up to 0.3 s. Sample 0 is first contact and is already sounding.
    size scales the drop: 1 is a 1.35 mm bead, smaller drops ring higher and fainter.
    Water: a contact click, a splash, a low cavity plop and the entrained bubble that pinches off 2–6 ms later,
    an upward cavity sweep on larger drops, then 3 × intensity smaller bubbles on average. Leaf: a soft tap, two leaf-body modes and a little spatter.
    Draws, water: 3n normals for click, splash and spray, then plop pitch, bubble radius and delay, a Poisson
    count and per extra bubble a radius, delay and level. Leaf: 2n normals, then a frequency, decay and level
    per mode."""
    if surface not in SURFACES:
        raise ValueError(f"surface must be one of {SURFACES}, not {surface!r}")
    g = _level(intensity)
    if not np.isfinite(size) or size <= 0:
        raise ValueError("drop size must be positive")
    t = time(0.08 + 0.22 * min(size, 1), rate)
    n = len(t)
    if surface == "water":
        click = _band(rng, n, 1500, 16000, rate) * np.exp(-t / 0.0004)
        splash = _band(rng, n, 2500, 12000, rate) * np.exp(-t / (0.006 + 0.03 * g)) * (1 - np.exp(-t / 0.0008))
        spray = _band(rng, n, 6000, 16000, rate) * np.exp(-t / (0.002 + 0.012 * g))
        pitch = rng.uniform(180, 320)
        plop = np.sin(2 * pi * pitch * t) * np.exp(-t / 0.012) * (1 - np.exp(-t / 0.002))
        r = size * rng.uniform(0.8, 1.25) * 1.1e-3
        # Drop small, out-of-band resonances before they fold back into the rain.
        bubble_gain = lambda radius: np.clip((0.45 - 3.26 / (radius * rate)) / 0.12, 0, 1)
        y = (0.25 * click + (0.08 + 0.2 * g) * splash + 0.08 * g * spray + 0.25 * plop
             + 0.7 * bubble_gain(r) * bubble(t - rng.uniform(0.002, 0.006), r))
        # A short upward sweep as the cavity closes, exposed on larger drops.
        u = np.maximum(t - 0.008 * size, 0)
        cavity = np.sin(2 * pi * ((320 + pitch) * u + 4100 * u**2) / np.sqrt(size))
        y += 0.39 * min(size, 1)**2 * cavity * _rise(u, 0.005) * np.exp(-u / 0.021)
        for _ in range(rng.poisson(3 * g)):
            r, delay, level = size * rng.uniform(0.35, 0.8) * 1e-3, rng.uniform(0.004, 0.05), rng.uniform(0.1, 0.35)
            y = y + level * bubble_gain(r) * bubble(t - delay, r)
    else:
        tap = _band(rng, n, 300, 3000, rate) * np.exp(-t / 0.006) * (1 - np.exp(-t / 0.0003))
        spatter = _band(rng, n, 4000, 12000, rate) * np.exp(-t / 0.003)
        body = 0
        for _ in range(2):
            f, tau, level = rng.uniform(140, 700) / np.sqrt(size), rng.uniform(0.004, 0.014), rng.uniform(0.07, 0.15)
            body = body + level * np.sin(2 * pi * f * t) * np.exp(-t / tau)
        y = 0.42 * tap + 0.24 * (0.3 + g) * spatter + body * (1 - np.exp(-t / 0.001))
    return y * g * np.sqrt(size)


def rustle(rng, seconds=0.7, intensity=0.5, rate=RATE):
    """A leaf springing back and settling, mono: a tick, then a fluttering rustle whose 6–11 Hz sway decays
    over seconds. Draws 2n normals, then the sway frequency."""
    g = _level(intensity)
    n = _frames(seconds, rate)
    t = np.arange(n) / rate
    tick = _band(rng, n, 400, 4000, rate) * np.exp(-t / 0.004) * (1 - np.exp(-t / 0.0004))
    hiss = _band(rng, n, 1200, 7000 + 3000 * g, rate)
    sway = np.abs(np.sin(pi * rng.uniform(6, 11) * t)) ** 1.5 * np.exp(-t * 5 / seconds) * _rise(t, 0.01)
    fade = np.cos(0.5 * pi * np.clip((t - 0.8 * seconds) / (0.2 * seconds), 0, 1)) ** 2
    return g * (0.3 * tick + 0.12 * hiss * sway * fade)


def flow(rng, seconds, intensity=0.5, rate=RATE):
    """A small stream: a rushing bed in three bands from 150 Hz with slow independent swells, and a field of bubbles of
    1.5–6 mm whose count per second grows with intensity. Stereo, correlation 0.35.
    Draws per band the shared, left and right noises and a swell curve, then the bubble count, and per bubble a
    time, log-radius, level and pan."""
    g = _level(intensity)
    n = _frames(seconds, rate)
    out = np.zeros((n, 2))
    for lo, hi, level in ((150, 600, 0.22), (500, 2500, 0.4), (2000, 7000, 0.15 + 0.2 * g)):
        bed = _spread(*(_band(rng, n, lo, hi, rate) for _ in range(3)), 0.35)
        out += level * bed * np.exp(0.25 * _wander(rng, n, 0.8, rate))[:, None]
    out *= 0.3 * g
    k = rng.poisson((25 + 175 * g) * seconds)
    for _ in range(k):
        start, r = int(rng.uniform(0, n)), np.exp(rng.uniform(np.log(1.5e-3), np.log(6e-3)))
        level, pan = rng.uniform(0.04, 0.16) * g, rng.uniform(-0.8, 0.8)
        d = 0.13 / r + 0.0072 * r**-1.5
        m = min(n - start, int(7 / d * rate))
        y = bubble(np.arange(m) / rate, r, level) * (1 - np.exp(-np.arange(m) / (0.001 * rate)))
        out[start:start + m] += y[:, None] * np.sqrt([1 - pan, 1 + pan])
    return out


def wind(rng, seconds, intensity=0.5, rate=RATE):
    """Wind with gusts: low, mid and high bands whose balance follows a slow gust curve, plus a faint
    whistle near 700 Hz in strong gusts. Stereo, correlation 0.3.
    Draws per band the shared, left and right noises, then two gust curves, then three whistle noises."""
    g = _level(intensity)
    n = _frames(seconds, rate)
    bands = [_spread(*(_band(rng, n, lo, hi, rate) for _ in range(3)), 0.3)
             for lo, hi in ((120, 600), (400, 1800), (1500, 5000))]
    gust = np.clip(0.55 + 0.3 * _wander(rng, n, 0.15, rate) + 0.12 * _wander(rng, n, 0.7, rate), 0.05, 1.2)[:, None]
    whistle = _spread(*(_band(rng, n, 680, 740, rate) for _ in range(3)), 0.6)
    out = 0.25 * bands[0] * (0.6 + 0.4 * gust) + 0.4 * bands[1] * gust ** 1.5 + 0.15 * (0.3 + g) * bands[2] * gust ** 2.5
    out = out + 0.1 * g * whistle * np.clip(gust - 0.7, 0, None) ** 2
    return 0.3 * g * out


def rain(rng, seconds, intensity=0.5, surface="leaf", rate=RATE):
    """Rain on a surface: Poisson droplet impacts from about 15 to 600 per second, each a small impact() at a
    random level and stereo position, over a hiss bed. Stereo.
    Draws the shared, left and right hiss noises and a swell, three more noises on leaves, then the drop count, and per drop a time, size,
    level, pan and the impact's own draws."""
    g = _level(intensity)
    n = _frames(seconds, rate)
    if surface not in SURFACES:
        raise ValueError(f"surface must be one of {SURFACES}, not {surface!r}")
    if g == 0:
        return np.zeros((n, 2))
    hiss = _spread(*(_band(rng, n, 2500, 11000, rate) for _ in range(3)), 0.2)
    swell = np.exp(0.3 * _wander(rng, n, 0.5, rate))[:, None]
    out = 0.05 * g * g * hiss * swell
    if surface == "leaf":
        # Diffuse patter on nearby foliage underneath the individual taps.
        bed = _spread(*(_band(rng, n, 450, 5200, rate) for _ in range(3)), 0.25)
        out += 0.045 * g * bed * swell
    k = rng.poisson((15 + 585 * g * g) * seconds)
    for _ in range(k):
        start, size, level, pan = int(rng.uniform(0, n)), rng.uniform(0.25, 0.7), rng.uniform(0.05, 0.35), rng.uniform(-0.9, 0.9)
        y = impact(rng, surface, level, size, rate)[: n - start]
        out[start:start + len(y)] += y[:, None] * np.sqrt([1 - pan, 1 + pan])
    return 0.6 * min(1.0, g / 0.3) * out


def thunder(rng, seconds=8.0, intensity=0.5, rate=RATE):
    """Thunder: for intensity above 0.4 a crack, then 3 + 6 × intensity rolls of low rumble with a mid rattle,
    spread over the first half, all ending by seconds. Stereo, correlation 0.5.
    Draws the shared, left and right noises for crack, rumble and rattle, then the roll count, and per roll a
    time, attack, decay and level."""
    g = _level(intensity)
    n = _frames(seconds, rate)
    t = time(seconds, rate)
    crack = _spread(*(_band(rng, n, 250, 9000, rate) for _ in range(3)), 0.5)
    rumble = _spread(*(_band(rng, n, 25, 220, rate) for _ in range(3)), 0.5)
    rattle = _spread(*(_band(rng, n, 200, 1200, rate) for _ in range(3)), 0.5)
    shape = np.zeros(n)
    for _ in range(3 + int(6 * g)):
        at = rng.uniform(0, 0.5 * seconds)
        attack = rng.uniform(min(0.05, 0.06 * seconds), min(0.4, 0.25 * seconds))
        decay = rng.uniform(min(0.4, 0.15 * seconds), 0.25 * seconds)
        level = rng.uniform(0.4, 1.0)
        u = t - at
        shape += level * np.where(u >= 0, _rise(u, attack) * np.exp(-np.maximum(u, 0) / decay), 0)
    end = np.cos(0.5 * pi * np.clip((t - 0.85 * seconds) / (0.15 * seconds), 0, 1)) ** 2
    end[-1] = 0.0
    out = (0.55 * rumble + 0.12 * g * rattle) * shape[:, None]
    out += 0.4 * max(0.0, g - 0.4) * crack * (np.exp(-t / 0.09) * _rise(t, 0.004))[:, None]
    return 0.25 * g * out * end[:, None]
