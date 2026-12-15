"""Rebuild the SYNTHETIC speech stand-ins for F3 byte for byte (standard library only).

    python3 examples/biscuit/speech_synth.py

No rights-cleared recording of "What biscuit?" exists for this public fixture, so these two takes are
clearly identified stand-ins, not recordings and not a cloned voice: a small source-filter formant
synthesizer speaks the phonemes of the line with real lip closures, silences and noise bursts. Take 2 and
take 3 are equal-length alternatives (52,800 samples, 1.1 s at 48 kHz mono) used to test a replacement line.
"""

import hashlib
import json
import math
from pathlib import Path
import struct
import wave

RATE = 48000
HERE = Path(__file__).resolve().parent / "library/dialogue/milo_reply_01"
VOWELS = {"uw": (300, 870, 2240), "ah": (730, 1090, 2440), "ih": (390, 1990, 2550)}
WIDTHS = (80, 100, 140)


def resonate(x, f, bw, y1, y2):
    c = -math.exp(-2 * math.pi * bw / RATE)
    b = 2 * math.exp(-math.pi * bw / RATE) * math.cos(2 * math.pi * f / RATE)
    return (1 - b - c) * x + b * y1 + c * y2


def speak(segments, seconds):
    """Each segment is (seconds, kind, vowel from, vowel to, f0 from, f0 to); kind is voiced, noise or silent."""
    out, phase, seed, state, noise_state = [], 0.0, 12345, [[0.0, 0.0] for _ in WIDTHS], [0.0, 0.0]
    for dur, kind, v0, v1, f0, f1 in segments:
        n = round(dur * RATE)
        for i in range(n):
            u = i / n
            seed = (1103515245 * seed + 12345) % 2 ** 31  # deterministic noise
            white = seed / 2 ** 30 - 1
            if kind == "voiced":
                phase += (f0 + (f1 - f0) * u) / RATE
                pulse = 1.0 if phase >= 1 else 0.0
                phase -= pulse
                x, edge = pulse * 6 + white * 0.05, min(1.0, i / 240, (n - i) / 240)
                for k, (fa, fb) in enumerate(zip(VOWELS[v0], VOWELS[v1])):
                    y = resonate(x, fa + (fb - fa) * u, WIDTHS[k], *state[k])
                    state[k] = [y, state[k][0]]
                    x = y
                out.append(x * edge)
            elif kind == "noise":  # fricative or release burst, centred high
                y = resonate(white, 5200, 1800, *noise_state)
                noise_state = [y, noise_state[0]]
                out.append(y * 0.6 * min(1.0, i / 96, (n - i) / 96))
            else:
                out.append(0.0)
    assert len(out) <= round(seconds * RATE), "segments outlast the take"
    out += [0.0] * (round(seconds * RATE) - len(out))
    peak = max(abs(v) for v in out)
    return b"".join(struct.pack("<h", round(v / peak * 0.5 * 32767)) for v in out)


def line(lead, ah, pitch):
    """'What biscuit?': lead silence, w-ah-t, b closure, ih-s, k, ih-t rising, tail silence."""
    return [(lead, "silent", "uw", "uw", 0, 0), (0.08, "voiced", "uw", "ah", pitch, pitch),
            (ah, "voiced", "ah", "ah", pitch, pitch * 0.95), (0.06, "silent", "ah", "ah", 0, 0),
            (0.02, "noise", "ah", "ah", 0, 0), (0.08, "silent", "ah", "ah", 0, 0),
            (0.10, "voiced", "ih", "ih", pitch, pitch), (0.12, "noise", "ih", "ih", 0, 0),
            (0.06, "silent", "ih", "ih", 0, 0), (0.02, "noise", "ih", "ih", 0, 0),
            (0.14, "voiced", "ih", "ih", pitch, pitch * 1.4), (0.05, "silent", "ih", "ih", 0, 0),
            (0.02, "noise", "ih", "ih", 0, 0)]


def write(path, pcm):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)


def generate(folder=HERE):
    """Create missing local WAVs, preserving any existing recordings."""
    for version, args in [(2, (0.06, 0.16, 240)), (3, (0.12, 0.20, 200))]:
        path = folder / f"{version}.wav"
        if not path.exists():
            write(path, speak(line(*args), 1.1))
        expected = json.loads(path.with_suffix(".json").read_text())["audio_sha256"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"{path} differs from the pinned synthetic take")


if __name__ == "__main__":
    generate()
