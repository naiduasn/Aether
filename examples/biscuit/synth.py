"""Rebuild the two SYNTHETIC dialogue test clips byte for byte (standard library only).

    python3 examples/biscuit/synth.py

These are clearly identified stand-ins, not recordings: voiced tone bursts with the syllable timing of
"Milo!" and "What biscuit?". They exercise clip pins, placement, stems and mouth cues. A short rights-cleared
recorded line replaces them in a later check; see director/cartoon.md.
"""

import math
from pathlib import Path
import struct
import wave

RATE = 48000
HERE = Path(__file__).resolve().parent / "library/dialogue"


def voice(syllables, seconds):
    """Mono 16-bit PCM: each syllable is (start, end, f0 start, f0 end) in seconds and Hz."""
    out = [0.0] * round(seconds * RATE)
    for start, end, f0, f1 in syllables:
        phase = 0.0
        n0, n1 = round(start * RATE), round(end * RATE)
        for i in range(n0, n1):
            u = (i - n0) / (n1 - n0)
            phase += 2 * math.pi * (f0 + (f1 - f0) * u) / RATE
            envelope = math.sin(math.pi * u) ** 0.6
            # A few decaying harmonics with a mild formant tilt read as voiced, not as a beep.
            out[i] += envelope * sum(math.sin(k * phase) / k ** 1.3 for k in range(1, 7)) * 0.32
    return b"".join(struct.pack("<h", max(-32767, min(32767, round(x * 32767)))) for x in out)


def write(path, pcm):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)


if __name__ == "__main__":
    # "Mi-lo!" from offscreen: 0.5 s, 24,000 samples, 12 frames at 24 fps.
    write(HERE / "mum_call_01/1.wav", voice([(0.02, 0.17, 330, 360), (0.22, 0.48, 390, 300)], 0.5))
    # "What bis-cuit?": 1.1 s, 52,800 samples, rising at the end.
    write(HERE / "milo_reply_01/1.wav", voice([(0.03, 0.25, 240, 230), (0.36, 0.58, 250, 240),
                                               (0.66, 1.05, 230, 330)], 1.1))
