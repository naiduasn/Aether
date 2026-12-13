"""Mastering, 24-bit WAV export and the decoded PCM checksum."""

import hashlib

import numpy as np
import soundfile as sf
from scipy import ndimage as nd

from .dsp import RATE, rms


def master(mix, rate=RATE, target=0.165, ceiling=0.858):
    """Compress above 0.58 RMS in input bus units, then normalize, soft-clip and limit.

    The threshold precedes normalization. Below it the slow gain is constant,
    so quieter mixes such as Lantern retain their dynamics at this stage.
    """
    avg = np.sqrt(np.maximum(0, nd.uniform_filter1d(np.mean(mix * mix, axis=1), int(rate * 0.32))))
    gain = np.power(np.maximum(0.58, avg), -0.33)
    out = mix * gain[:, None]
    out *= target / rms(out)
    out = 0.987 * np.tanh(out / 0.987)
    peak = nd.maximum_filter1d(np.max(np.abs(out), axis=1), int(0.068 * rate))
    limit = nd.uniform_filter1d(np.minimum(1, ceiling / np.maximum(peak, 1.0e-7)), int(0.044 * rate))
    return out * limit[:, None]


def write(path, x, rate=RATE):
    sf.write(path, x, rate, subtype="PCM_24")


def pcm_sha256(path):
    """SHA-256 of interleaved signed 24-bit little-endian PCM, header excluded, and the frame count.
    Matches `ffmpeg -i FILE -f s24le - | shasum -a 256` for 24-bit WAV."""
    if sf.info(path).subtype != "PCM_24":
        raise ValueError(f"{path} is not 24-bit PCM")
    x, _ = sf.read(path, dtype="int32")
    b = (x.reshape(-1) >> 8).astype("<i4").view(np.uint8).reshape(-1, 4)[:, :3]
    return hashlib.sha256(b.tobytes()).hexdigest(), len(x)
