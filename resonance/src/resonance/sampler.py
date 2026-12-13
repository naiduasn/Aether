"""Sample loading and pitch mapping for a folder of WAV multisamples."""

from pathlib import Path
import re

import numpy as np
import soundfile as sf


def pitch_of(stem):
    """MIDI pitch from a VSCO-style name such as UR1_C4_pp_RR1, or None."""
    m = re.search("_(.)(#?)([0-8])_", stem)
    if not m:
        return None
    return "C D EF G A B".index(m[1]) + len(m[2]) + 12 * (int(m[3]) + 2)


class Bank:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.keys = {}
        self._cache = {}

    def load(self, name):
        """Up to 6 s of a sample, folded toward center, trimmed to its onset, normalized by peak frame RMS."""
        if name not in self._cache:
            x, r = sf.read(self.folder / (name + ".wav"), always_2d=True)
            if not len(x) or not np.abs(x).max() > 0:
                raise ValueError(f"{name}.wav is empty or silent")
            # center the predominant energy while retaining the room and mic pair
            x = x[: 6 * r]
            if x.shape[1] == 1:
                x = np.repeat(x, 2, axis=1)
            x = 0.68 * x.mean(axis=1)[:, None] + 0.32 * x
            x = x[max(0, np.argmax(abs(x).max(1) > abs(x).max() * 0.022) - round(0.004 * r)) :]
            frame = r // 16
            if len(x) < frame:  # a tap shorter than one analysis frame is its own frame
                amp = np.sqrt(np.mean(x**2, keepdims=True))
            else:
                amp = np.sqrt(
                    np.mean(x[: len(x) // frame * frame].reshape(-1, frame * 2) ** 2, axis=1)
                )
            self._cache[name] = x / np.max(amp), r
        return self._cache[name]

    def index(self, classify):
        """Map files to keys in sorted filename order. classify(stem, pitch) returns (key, pitch) or None."""
        for f in sorted(self.folder.glob("*.wav")):
            p = pitch_of(f.stem)
            hit = None if p is None else classify(f.stem, p)
            if hit:
                self.keys.setdefault(hit[0], {})[hit[1]] = f.stem
        return self.keys

    def nearest(self, key, p):
        """The sample closest to pitch p for key, and the playback ratio that reaches p."""
        m = self.keys[key]
        base = min(m, key=lambda x: abs(p - x))
        return self.load(m[base]), 2 ** ((p - base) / 12)
