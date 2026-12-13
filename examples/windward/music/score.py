"""Windward, original music and sound design for a single camera flight.
VSCO 2 Community Edition, CC0, for the acoustic instrument multisamples.
Python 3.12.9, numpy 2.5.5, scipy 1.18.1, soundfile 0.14.0. 48 kHz.
"""

from pathlib import Path
import re
import functools as ft
import numpy as np
import soundfile as sf
from scipy import signal as s, ndimage as nd

rng = np.random.default_rng(1961)
R = 48000
N = 36 * R
time = lambda d: np.arange(round(d * R)) / R
T = time(36)
pi = np.pi
clip = lambda a: np.clip(a, 0, 1)
freq = lambda p: 440 * 2 ** ((p - 69) / 12)
rms = lambda x: np.sqrt(np.mean(x * x) + 1e-15)
norm = lambda x: x / rms(x)


def filt(x, band, mode="low", n=2):
    return s.sosfilt(s.butter(n, band, btype=mode, fs=R, output="sos"), x, axis=0)


def noise(t, lo, hi):
    return norm(filt(rng.standard_normal(len(t)), [lo, hi], "band"))


def env(t, a, r, d=None):
    if d is None:
        d = t[-1]
    return (
        np.sin(1.570796 * clip(t / a)) ** 2 * np.sin(1.570796 * clip((d - t) / r)) ** 2
    )


music = np.zeros((N, 2))
fx = music.copy()
hall = music.copy()


def add(start, x, g, pan=0, send=0.3, bus=music):
    a = round(start * R)
    i = max(0, -a)
    j = min(N - a, len(x))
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
    bus[a : a + len(pair)] += pair
    if send:
        hall[a : a + len(pair)] += pair * send


@ft.lru_cache(None)
def load(name):
    f = "instruments/" + name + ".wav"
    x, r = sf.read(f, always_2d=True)
    # center the predominant energy while retaining the room and mic pair
    x = x[: 6 * r]
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    x = 0.68 * x.mean(axis=1)[:, None] + 0.32 * x
    x = x[max(0, np.argmax(abs(x).max(1) > abs(x).max() * 0.022) - round(0.004 * r)) :]
    frame = r // 16
    amp = np.sqrt(
        np.mean(x[: len(x) // frame * frame].reshape(-1, frame * 2) ** 2, axis=1)
    )
    return x / np.max(amp), r


sounds = {}
for f in sorted(Path("instruments").glob("*.wav")):
    n = f.stem
    m = re.search("_(.)(#?)([0-8])_", n)
    if not m:
        continue
    p = "C D EF G A B".index(m[1]) + len(m[2]) + 12 * (int(m[3]) + 2)
    if n.startswith("UR1"):
        p -= 12
        k = "pn"
    elif n.startswith("spic"):
        k = "cs" + n[-1]
    elif n.startswith("Violas"):
        k = "vs" + n[-1]
    elif n.startswith("susvib"):
        k = "ce" + n[-3]
    elif n.startswith("VlnEns"):
        k = "vn" + n[-1]
    elif n.startswith("MOHorn"):
        k = "hn" + n[-3]
    elif n.startswith("tenortbn"):
        k = "tb"
    else:
        continue
    sounds.setdefault(k, {})[p] = n


def play(name, start, ratio, d, v, pan, a, r, send, cut, shape=None, offset=0):
    x, sr = load(name)
    speed = (sr / R) * ratio
    n = min(round(d * R), int((len(x) - 1 - offset * sr) / speed))
    if n < 5:
        return
    idx = np.arange(n) * speed + offset * sr
    j = idx.astype(int)
    y = x[j, :] + (idx - j)[:, None] * (x[j + 1] - x[j])
    t = np.arange(n) / R
    if cut:
        y = filt(y, cut)
    v = v * env(t, a, r)
    if shape:
        v *= np.interp(t / t[-1], np.linspace(0, 1, len(shape)), shape)
    add(start, y, v, pan, send)


def note(
    k, start, p, d, v, pan, a=0.13, r=0.32, send=0.55, cut=7500, shape=None, offset=0
):
    m = sounds[k]
    base = min(m, key=lambda x: abs(p - x))
    play(
        m[base],
        start,
        2 ** ((p - base) / 12),
        d,
        v,
        pan,
        a,
        r,
        send,
        cut,
        shape,
        offset,
    )


def piano(start, p, v, d=3.4):
    note("pn", start, p + 0.02, d, v, (p - 60) * 0.017, 0.003, 0.74, 0.70, 4000)


def line(
    k, start, p, d, v, pan, a=0.16, r=0.36, shape=(0.68, 1, 0.84), send=0.57, cut=5800
):
    # overlapping bow changes, breathing at the ends of phrases
    note(
        k,
        start - a * 0.55 + rng.normal(0, 0.009),
        p,
        d + a * 0.55 + r * 0.78,
        v,
        pan,
        a,
        r,
        send,
        cut,
        shape,
    )


def pad(start, p, d, v, pan):
    t = time(d + 0.7)
    f = freq(p)
    y = np.zeros_like(t)
    for i, w in enumerate([1, 0.49, 0.22, 0.18, 0.09, 0.07, 0.04], 1):
        y += w * np.sin(
            2 * pi * f * i * t
            + 0.5 * i * np.sin(2.4 * t + rng.random() * 6.28)
            + rng.random() * 6.28
        )
    add(start - 0.22, y, v * env(t, 0.73, 0.85), pan, 0.5)


def bass(start, p, d, v):
    t = time(d + 0.24)
    f = freq(p)
    ph = 2 * pi * t * f
    x = (
        1.12 * np.sin(ph)
        + 0.55 * np.sin(2 * ph + 0.31)
        + 0.14 * np.sin(3 * ph)
        + 0.16 * np.sin(4 * ph + 0.8)
    )
    add(start, x, v * env(t, 0.12, 0.35), 0, 0.07)


def cym(at, v, d=3):
    play("susp_hit_softmall_f", at, 0.87, d, v, 0.37, 0.002, 0.6, 0.64, 13000)


def hit(at, v, deep=True):
    if deep:
        play(
            "bdrum_fff_1",
            at,
            0.84 + rng.uniform(-0.04, 0.04),
            2.6,
            v * 1.13,
            0,
            0.001,
            0.75,
            0.37,
            6000,
        )
        play(
            "EthnicLargeMallet_hit_f_1",
            at - 0.009,
            0.70 + rng.random() * 0.07,
            1.6,
            v * 0.47,
            -0.36,
            0.001,
            0.67,
            0.73,
            7000,
        )
        play(
            "snare3_rimshot_ff_1",
            at + 0.013,
            0.49 + rng.uniform(-0.025, 0.025),
            0.85,
            v * 0.19,
            0.28,
            0.001,
            0.4,
            0.8,
            8700,
        )
        t = time(1.8)
        add(
            at,
            np.sin(
                2
                * pi
                * (t * 38 + 1.87 * (1 - np.exp(-33 * t)) + 0.85 * (1 - np.exp(-5 * t)))
            ),
            v * 1.05 * env(t, 0.005, 0.59) * np.exp(-4.1 * t),
            0,
            0.12,
        )
    else:
        play(
            "bdrum_muted_ff_1",
            at,
            0.98 + rng.uniform(-0.05, 0.05),
            0.8,
            v * 0.75,
            0.05,
            0.001,
            0.45,
            0.29,
            3500,
        )
    play(
        "EthnicLargeSticks_hit_f_1",
        at + 0.006,
        0.68 + rng.uniform(-0.05, 0.05),
        1.2,
        v * 0.31,
        -0.47,
        0.001,
        0.49,
        0.6,
        6300,
    )
    play(
        "tenor_f_1",
        at - 0.014,
        0.66 + rng.uniform(-0.04, 0.04),
        1.2,
        v * 0.46,
        0.47,
        0.001,
        0.59,
        0.6,
        7900,
    )


# Prologue. An unresolved, falling fifth in a quiet room above water.
for start, p, v, d in [
    (0.22, 47, 0.28, 4),
    (0.267, 54, 0.20, 3),
    (0.38, 78, 0.51, 3.2),
    (1.38, 73, 0.29, 2.4),
    (1.79, 74, 0.38, 3.1),
    (2.46, 69, 0.28, 2.2),
    (3.01, 43, 0.29, 3.6),
    (3.08, 50, 0.16, 3),
    (3.22, 66, 0.27, 3.3),
    (3.87, 71, 0.35, 2.7),
    (4.56, 76, 0.37, 2.6),
    (4.95, 74, 0.29, 2.3),
    (5.65, 69, 0.18, 2.1),
]:
    piano(start, p, v, d)
for st, root, ch in [(0, 35, [54, 59, 62, 73]), (3, 31, [50, 59, 62, 69])]:
    bass(st, root, 3, 0.142)
    for p, pan in zip(ch, [0.54, -0.61, -0.28, 0.46]):
        pad(st + 0.07, p, 3, 0.041, pan)
    line("ce1", st + 0.16, root + 12, 2.9, 0.137, 0.29, 0.74, 0.67, (0.19, 1, 0.82))
line("vn1", 1.55, 66, 4.6, 0.139, -0.5, 0.8, 0.62, (0.14, 0.45, 0.81, 1))
line("ce1", 3, 59, 3, 0.15, 0.35, 1, 0.5, (0.29, 0.67, 1))
# The towers. Bowed motor builds in asymmetric groups of 3+3+2.
# (start,duration,sub bass,strings,ostinato degrees,dynamics)
bars = [
    (6, 3, 35, [47, 54, 59, 62, 66], [47, 54, 59, 62, 66, 69], 0.69),
    (9, 3, 31, [43, 50, 59, 62, 69], [43, 50, 59, 62, 66, 69], 0.81),
    (12, 3, 28, [40, 47, 55, 62, 66], [40, 47, 55, 59, 62, 66], 0.93),
    (15, 3, 33, [45, 52, 57, 62, 69], [45, 52, 57, 62, 64, 69], 1.04),
    (18, 2.56, 33, [45, 52, 57, 61, 64], [45, 52, 57, 61, 64, 69], 1.12),
    (21.40, 2.60, 26, [38, 45, 54, 62, 69], [50, 57, 62, 66, 69, 76], 1.18),
    (24, 3, 31, [43, 50, 55, 62, 71], [43, 50, 55, 62, 69, 71], 1.19),
    (27, 1.5, 35, [47, 54, 59, 62, 66], [47, 54, 59, 62, 66, 71], 1.22),
    (28.5, 1.5, 37, [49, 52, 57, 64, 69], [49, 52, 57, 61, 64, 69], 1.16),
    (30, 1.5, 31, [43, 50, 59, 62, 69], [43, 50, 59, 62, 66, 71], 1.26),
    (31.5, 0.75, 33, [45, 52, 57, 62, 69], [45, 52, 57, 62, 64, 69], 1.12),
    (32.25, 0.67, 33, [45, 52, 57, 61, 64], [45, 52, 57, 61, 64, 69], 1.08),
    (33, 2.6, 26, [38, 45, 54, 62, 69], [50, 57, 62, 66, 69, 76], 1.05),
]
for st, d, root, ch, ost, v in bars:
    final = st >= 21
    bass(st, root, d, 0.48 * v)
    for j, p in enumerate(ch):
        pan = [0.21, -0.28, 0.53, -0.56, 0.29][j]
        if j < 2:
            k = "ce3" if final else "ce1"
        elif j == 2:
            k = "hn2" if final else "hn1"
        else:
            k = "vn2" if final else "vn1"
        line(
            k,
            st,
            p,
            d,
            v * [0.34, 0.22, 0.21, 0.23, 0.16][j],
            pan,
            0.21 if final else 0.36,
            0.30,
            (0.65, 1, 0.88, 0.97),
        )
        pad(st, p, d, 0.072 * v, -pan)
    if st >= 12:
        line(
            "tb",
            st,
            root + 12,
            d,
            0.24 * v,
            -0.19,
            0.29,
            0.34,
            (0.54, 1, 0.92),
            cut=4200,
        )
    if final:
        line("hn2", st, ch[1], d, 0.21 * v, -0.41, 0.21, 0.32, (0.8, 1, 0.87))
        piano(st + 0.03, ch[-1] + 12, 0.33 * v, min(2.8, d + 1))
    if st == 33:
        break
    for i in range(round(d / 0.1875)):
        if st == 21.40:
            at = 21.375 + i * 0.1875
        else:
            at = st + i * 0.1875
        if at > 20.34 and at < 21 or at > 32.7:
            continue
        vol = v * rng.uniform(0.92, 1.07)
        if i in (0, 3, 6, 8, 11, 14):
            p = ost[{0: 0, 3: 1, 6: 0, 8: 0, 11: 1, 14: 2}[i]]
            note(
                "cs" + str(1 + i % 2),
                at - 0.024 + rng.normal(0, 0.006),
                p,
                0.57,
                0.44 * vol,
                0.26,
                0.003,
                0.34,
                0.4,
                4900,
            )
        if st < 9 and i % 2:
            continue
        if st == 21.40 and i < 6:
            continue
        p = ost[[2, 3, 2, 4, 3, 2, 5, 4, 2, 3, 4, 2, 3, 5, 4, 3][i]]
        gain = [0.35, 0.18, 0.21, 0.31, 0.18, 0.19, 0.28, 0.19][i % 8]
        note(
            "vs" + str(1 + i % 2),
            at - 0.026 + rng.normal(0, 0.007),
            p,
            0.41,
            gain * vol,
            -0.4,
            0.003,
            0.27,
            0.56,
            7200,
        )

# Memory of the first line, led by cellos. The answer is entrusted to the horns.
for at, p, d, v in [
    (6, 66, 1.08, 0.41),
    (7.125, 61, 0.36, 0.36),
    (7.5, 62, 0.72, 0.44),
    (8.25, 57, 0.69, 0.36),
    (9, 59, 1.41, 0.47),
    (10.5, 62, 0.72, 0.48),
    (11.25, 66, 0.71, 0.46),
    (12, 67, 2.1, 0.5),
    (14.25, 71, 0.68, 0.42),
    (15, 69, 2.1, 0.55),
    (17.25, 64, 0.68, 0.52),
    (18, 69, 2.31, 0.59),
]:
    line("ce3" if p < 66 else "vn2", at, p, d, v, -0.22, 0.17, 0.29)
    line("hn1", at, p - 12, d, v * 0.62, 0.34, 0.21, 0.25)
    piano(at, p + 12, 0.27, min(d + 1.3, 2.7))
for at, p, d, v in [
    (21.40, 78, 1.04, 0.63),
    (22.5, 76, 0.34, 0.53),
    (22.875, 74, 0.69, 0.57),
    (23.625, 69, 0.34, 0.48),
    (24, 71, 0.71, 0.57),
    (24.75, 74, 0.72, 0.54),
    (25.5, 81, 1.43, 0.68),
    (27, 83, 1.42, 0.74),
    (28.5, 81, 0.72, 0.64),
    (29.25, 76, 0.69, 0.57),
    (30, 78, 1.03, 0.63),
    (31.125, 79, 0.35, 0.55),
    (31.5, 76, 1.36, 0.59),
    (33, 74, 1.92, 0.55),
]:
    line("vn2", at, p, d, v, -0.28, 0.145, 0.285, (0.78, 1, 0.83), cut=8100)
    line("vn1", at, p - 0.065, d, 0.42 * v, 0.58, 0.20, 0.36, (0.64, 1, 0.77), 0.63)
    line(
        "hn2" if p <= 76 else "hn1",
        at,
        p - 12,
        d,
        v * 0.66,
        0.13,
        0.14,
        0.23,
        (0.78, 1, 0.93),
    )
    line("ce3", at, p - 24, d, v * 0.50, 0.34, 0.16, 0.21)
    piano(at + 0.006, p, 0.31, d + 1.2)
piano(33.09, 78, 0.29, 2.6)
piano(33.23, 86, 0.31, 2.5)
for at, v in [
    (6, 0.68),
    (9, 0.84),
    (12, 0.9),
    (15, 1),
    (18, 1.1),
    (21.4, 1.33),
    (24, 1),
    (27, 1.14),
    (28.5, 0.76),
    (30, 1.2),
    (31.5, 0.83),
    (33, 1.39),
]:
    hit(at, v)
for at, v in [
    (7.14, 0.36),
    (8.27, 0.43),
    (10.14, 0.48),
    (11.25, 0.44),
    (11.63, 0.26),
    (13.125, 0.54),
    (13.5, 0.34),
    (14.25, 0.67),
    (14.62, 0.34),
    (16.13, 0.68),
    (16.50, 0.42),
    (17.25, 0.77),
    (17.625, 0.5),
    (18.75, 0.67),
    (19.125, 0.79),
    (19.5, 0.78),
    (19.87, 0.72),
    (20.065, 0.62),
    (20.25, 0.68),
    (23.62, 0.45),
    (25.125, 0.74),
    (26.25, 0.67),
    (26.625, 0.38),
    (27.75, 0.64),
    (28.13, 0.49),
    (29.63, 0.55),
    (31.13, 0.68),
    (32.25, 0.81),
    (32.63, 0.48),
]:
    hit(at, v, False)
for at, v in [
    (6, 0.14),
    (12, 0.2),
    (15, 0.19),
    (21.4, 0.36),
    (24, 0.19),
    (27, 0.26),
    (30, 0.24),
    (33, 0.33),
]:
    cym(at, v, 4.5)
play("crash_hit_ff_loose", 21.39, 0.75, 5, 0.14, -0.25, 0.002, 1, 0.74, 13700)
play("gong_hit_f", 21.39, 0.69, 5, 0.2, -0.1, 0.006, 1.4, 0.78, 3800)
play("windchimes_slowDesc1", 23.62, 1.12, 5, 0.056, 0.52, 0.65, 1.6, 0.91, 11800)
print("Orchestra rendered", flush=True)


# Sound effects. No field recordings, stock ambience, or borrowed cues.
def air(at, len_, amount, pan, lo, hi, attack, release):
    t = time(len_)
    src = noise(t, lo, hi)
    gusts = norm(filt(rng.standard_normal(len(t)), [1, 4], "band"))
    src *= 1 + 0.18 * np.tanh(gusts)
    add(at, src, amount * env(t, attack, release), pan, 0.18, fx)


for p in [-0.85, 0.85]:
    air(-0.2, 20.92, 0.057, p, 43, 136, 4, 2.2)
    air(-0.15, 8.2, 0.033, p, 540, 3400, 0.65, 3.6)
    air(3.2, 17.44, 0.042, p, 240, 1690, 5.2, 0.92)
    air(21.34, 13.77, 0.043, p, 580, 4900, 2, 3.8)
    air(21.34, 13.77, 0.06, p, 43, 182, 1, 3.7)


# Sharp little crinkles over low, slowly shifting flaps of paper
def flutter(at, g, pan):
    tt = at
    for j in range(6):
        tt += rng.uniform(0.031, 0.077)
        t = time(0.086)
        a = rng.uniform(0.006, 0.018)
        amp = g * rng.uniform(0.35, 1.14) * np.sin(pi * (j + 0.5) / 6)
        x = (
            noise(t, 490, 1770)
            + 0.66 * noise(t, 3900, 9100)
            + 0.67 * noise(t, 127, 380)
        )
        add(tt, x, amp * env(t, 0.002, 0.046) * np.exp(-t / a), pan, 0.25, fx)


for at, g, p in [
    (0.02, 0.117, 0.04),
    (1.8, 0.081, -0.47),
    (2.84, 0.047, 0.32),
    (4.61, 0.128, 0.47),
    (6.2, 0.08, -0.35),
    (9.66, 0.1, 0.21),
    (13.04, 0.07, -0.51),
    (21.02, 0.088, 0.01),
    (23.74, 0.118, 0.66),
    (25.15, 0.145, -0.71),
    (27.2, 0.127, 0.62),
    (30.04, 0.109, -0.7),
    (34.14, 0.043, 0.23),
]:
    flutter(at, g, p)


# Relative motion of the camera past a resonant tower and its wake.
def passby(at, side, g, width=0.29, gate=False, fp=55):
    t = time(4 * width + 2.1)
    u = t - (width * 2 + 1.05)
    position = u / width
    radial = position / np.sqrt(1 + position**2)
    doppler = 1 / (1 + 0.43 * radial)
    field = env(t, 0.47, 0.54) / (1 + position**2) ** 0.66
    pan = side * (0.88 - 0.63 * abs(radial))
    ph = np.cumsum(doppler) * 2 * pi / R
    low = noise(t, 40, 129) + 0.63 * noise(t, 128, 333) + 0.38 * noise(t, 740, 2200)
    tone = 0.9 * np.sin(ph * (110 if gate else fp)) + 0.31 * np.sin(
        ph * (990 if gate else fp * 3)
    )
    if gate:
        tone += (
            0.4 * np.sin(ph * 440) + 0.26 * np.sin(ph * 660) + 0.11 * np.sin(ph * 1320)
        )
    x = low + 0.72 * tone
    add(at - (width * 2 + 1.05), x, g * field, pan, 0.34, fx)
    air(
        at - width * 0.42,
        width * 1.53,
        0.33 * g,
        0.88 * side,
        1500,
        7800,
        width * 0.42,
        width * 1.1,
    )


for at, side, g, w, p in [
    (8, 1, 0.30, 0.205, 61.74),
    (11, -1, 0.34, 0.34, 49),
    (14, 1, 0.40, 0.245, 82.41),
]:
    passby(at, side, g, w, False, p)
for at, side, g in [(19, -1, 0.32), (19.66, 1, 0.36), (20.31, -1, 0.47)]:
    passby(at, side, g, 0.107, True)
for at, side, g in [
    (24.1, 0.88, 0.17),
    (25.38, -1, 0.21),
    (26.46, 0.8, 0.13),
    (28.27, -0.83, 0.16),
    (30.32, 0.7, 0.14),
]:
    passby(at, side, g, 0.137)
# The gate. A rising pitch converges onto a bright suspended A.
t = time(5.69)
f0 = freq(45) * 2 ** (t / 5.69 * 2 - 1)
ph = np.cumsum(f0) * 2 * pi / R
for p in [-0.82, 0.82]:
    y = sum(
        (
            np.sin(ph * h * (1 + 0.003 * p) + p * 2) * (0.39 / h**0.72)
            for h in [1, 2, 3, 4, 6, 8]
        )
    )
    y += 0.4 * noise(t, 320, 3500) + 0.28 * noise(t, 2100, 8700)
    add(14.98, y, 0.52 * (t / t[-1]) ** 2 * env(t, 1, 0.13), p, 0.47, fx)
air(17.21, 3.44, 0.31, 0, 25, 83, 3.36, 0.064)
air(20.97, 0.48, 0.25, 0.19, 130, 1820, 0.39, 0.09)
# Long sweeping release.
t = time(4.7)
add(
    21.4,
    np.sin(
        2 * pi * (t * 33 + 0.67 * (1 - np.exp(-19 * t)) + 5 * (1 - np.exp(-t * 2.9)))
    ),
    0.71 * np.exp(-t * 1.62) * env(t, 0.006, 1),
    0,
    0.16,
    fx,
)
for at, span, g in [
    (4.3, 1.72, 0.12),
    (10.5, 1.48, 0.082),
    (13.21, 1.82, 0.118),
    (20.99, 0.43, 0.14),
    (25.24, 1.77, 0.17),
    (31.54, 1.48, 0.19),
]:
    t = time(span)
    add(
        at,
        noise(t, 410, 9900),
        g * (t / span) ** 2.1 * env(t, 0.2, 0.046),
        -0.16,
        0.41,
        fx,
    )
print("Sound design rendered", flush=True)
# Simulated hall, separate stereo impulse responses and frequency-dependent decay
wet = np.zeros_like(hall)
for j in [0, 1]:
    src = hall[:, j] * 0.69 + hall[:, 1 - j] * 0.31
    t = time(4.1)
    ir = 0.0
    for low, high, rt in [(118, 590, 3.65), (590, 4390, 3.11), (4390, 11500, 1.96)]:
        layer = filt(rng.standard_normal(len(t)), [low, high], "band", 1)
        ir += layer * env(t, 0.063, 0.67) * np.exp(-t * 6.9 / rt)
    ir = ir / np.linalg.norm(ir) * 1.05
    for delay, level in zip(
        [0.024, 0.037, 0.051, 0.077, 0.091, 0.117], [0.27, 0.23, 0.21, 0.16, 0.14, 0.11]
    ):
        ir[int((delay + rng.uniform(-0.004, 0.004)) * R)] += level * rng.choice([-1, 1])
    wet[:, j] = s.oaconvolve(src, ir)[:N]
wet = filt(wet, 148, "high")
wet = filt(wet, 7800)
# Stereo bus, hold the breath before the reveal
music *= np.interp(
    T,
    [0, 5.8, 6.2, 20.50, 20.74, 21.27, 21.4, 34, 35.85],
    [1.23, 1.12, 1, 1, 0.16, 0.16, 1, 1, 0.01],
)[:, None]
wet *= np.interp(T, [0, 20.50, 20.92, 21.35, 21.8, 36], [1, 1, 0.29, 0.32, 1, 1])[
    :, None
]
mix = music + fx + wet * 0.75
mix *= np.interp(
    T,
    [0, 6, 15, 18, 20.55, 21.08, 21.36, 22.67, 23.8, 30, 32.89, 33, 35.9],
    [1.03, 1, 0.97, 0.94, 0.89, 0.73, 1.39, 1.29, 1.03, 1.07, 0.94, 1.12, 1],
)[:, None]
mix = filt(mix, 28, "high")
mix += 0.18 * filt(mix, 3200, "high", 1)
mix += 0.105 * filt(mix, 130, "low")
mix *= env(T, 0.13, 1.62)[:, None]
print("Stems rms", *(round(rms(x), 3) for x in [music, fx, wet, mix]), flush=True)
# Gentle linked slow compression, followed by soft clipping and lookahead ceiling.
avg = np.sqrt(
    np.maximum(0, nd.uniform_filter1d(np.mean(mix * mix, axis=1), int(R * 0.32)))
)
gain = np.power(np.maximum(0.58, avg), -0.33)
master = mix * gain[:, None]
master *= 0.165 / rms(master)
master = 0.987 * np.tanh(master / 0.987)
peak = nd.maximum_filter1d(np.max(np.abs(master), axis=1), int(0.068 * R))
ceiling = nd.uniform_filter1d(
    np.minimum(1, 0.858 / np.maximum(peak, 1.0e-7)), int(0.044 * R)
)
master *= ceiling[:, None]
sf.write("score.wav", master, R, subtype="PCM_24")
print(
    "Sample peak, RMS, L/R correlation",
    abs(master).max(),
    rms(master),
    np.corrcoef(master.T)[0, 1],
)
for st in range(36):
    print(
        "%02ds" % st,
        *[
            round(20 * np.log10(rms(a[R * st : R * (st + 1)])), 1)
            for a in (music, fx, wet, master)
        ],
    )
