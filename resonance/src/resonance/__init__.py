"""Resonance: offline audio for Aether films. Sample playback, synthesis, mixing, reverb and WAV export.

Randomness comes only from the numpy Generator a caller passes in, so a score controls draw order.
"""

from .dsp import RATE, clip, drift, env, filt, freq, noise, norm, partials, pi, rms, time
from .master import master, pcm_sha256, write
from .mixer import Mixer
from .reverb import hall
from .sampler import Bank, pitch_of

__all__ = [
    "RATE", "Bank", "Mixer", "clip", "drift", "env", "filt", "freq", "hall", "master",
    "noise", "norm", "partials", "pcm_sha256", "pi", "pitch_of", "rms", "time", "write",
]
