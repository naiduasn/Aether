"""Lantern, a 12-second standalone cue built on the Resonance package.
A piano lights a falling E minor figure, cellos and violins warm it, and a horn lifts it to G major.
Uses Windward's VSCO 2 CE instruments and their pitch mapping from samples.json. 48 kHz.
"""

import json
from pathlib import Path

import numpy as np
from resonance import Bank, Mixer, drift, env, freq, hall, master, noise, partials, pi, time, write

rng = np.random.default_rng(4207)
music = Path(__file__).resolve().parent.parent / "windward" / "music"
keys = {
    Path(e["path"]).stem: (e["key"], e["pitch"])
    for e in json.loads((music / "samples.json").read_text())["files"]
    if "key" in e
}
bank = Bank(music / "instruments")
bank.index(lambda stem, p: keys.get(stem))
mixer = Mixer(12)
fx = mixer.bus()


def note(k, at, p, d, v, pan, a=0.12, r=0.5, send=0.5, cut=6500, shape=None):
    sample, ratio = bank.nearest(k, p)
    mixer.play(sample, at, ratio, d, v, pan, a, r, send, cut, shape)


# Piano figure, answered an octave lower
for at, p, v in [(0.3, 76, 0.42), (0.95, 71, 0.3), (1.6, 67, 0.33), (2.25, 69, 0.36), (3.3, 71, 0.4),
                 (4.5, 76, 0.38), (5.15, 74, 0.32), (5.8, 71, 0.3), (6.45, 67, 0.34), (7.6, 66, 0.3)]:
    note("pn", at, p, 3, v, (p - 64) * 0.02, 0.003, 0.9, 0.6, 4200)
    note("pn", at + 0.02, p - 12, 2.4, v * 0.35, -0.2, 0.003, 0.9, 0.6, 3000)
# Strings move from E minor through open C and G to G major under the horn
for at, d, chord, v in [(0.2, 4.3, [40, 52, 59, 67], 0.16), (4.4, 3.4, [36, 48, 60, 67], 0.19),
                        (7.7, 4.1, [43, 55, 62, 71], 0.22)]:
    for j, p in enumerate(chord):
        k = "ce1" if p < 55 else "vn1"
        note(k, at, p, d, v * (1.1 if j < 2 else 0.8), [0.3, -0.3, 0.5, -0.5][j], 0.6, 0.9, 0.6, 5200, (0.4, 1, 0.85))
        t = time(d + 0.6)
        mixer.add(at - 0.2, drift(t, freq(p + 12), [1, 0.4, 0.15], rng), 0.025 * env(t, 0.8, 0.9), -0.4 + 0.25 * j, 0.5)
    t = time(d + 0.3)
    bass = partials(2 * pi * t * freq(chord[0] - 12), [(1.0, 1, 0), (0.4, 2, 0.5), (0.12, 3, 0)])
    mixer.add(at, bass, 0.09 * env(t, 0.3, 0.6), 0, 0.05)
note("hn1", 7.6, 62, 3.6, 0.3, 0.2, 0.8, 1.2, 0.6, 4800, (0.3, 1, 0.7))
note("hn1", 7.6, 67, 3.6, 0.24, -0.2, 0.8, 1.2, 0.6, 4800, (0.3, 1, 0.7))
mixer.play(bank.load("susp_hit_softmall_roll2_cresc"), 5.6, 1, 2.2, 0.12, 0.3, 0.4, 0.5, 0.6, 11000)
mixer.play(bank.load("gong_hit_f"), 7.62, 0.8, 4.2, 0.12, -0.1, 0.01, 1.6, 0.7, 3200)
# A faint draft of air across the room
for pan in [-0.8, 0.8]:
    t = time(12)
    mixer.add(0, noise(rng, t, 300, 2400), 0.012 * env(t, 3, 3), pan, 0.3, fx)

wet = hall(mixer.send, rng, length=2.6, bands=((118, 590, 2.3), (590, 4390, 1.9), (4390, 11500, 1.2)))
mix = mixer.dry + fx + 0.6 * wet
mix *= env(time(12), 0.05, 1.4)[:, None]
write("lantern.wav", master(mix, target=0.12))
print("Wrote lantern.wav", flush=True)
