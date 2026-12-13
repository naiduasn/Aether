"""Independent random streams keyed by project seed, stable event ID and purpose (stream contract v1).

The digest is SHA-256 over a length-prefixed encoding, so no two distinct inputs share bytes:

    b"resonance.stream" ‖ u64be(1)                          # contract version
    ‖ u64be(len(s)) ‖ s      for s in (seed, event, purpose)

seed is a non-negative int written as canonical ASCII decimal. event and purpose are non-empty
NFC-normalized strings encoded as UTF-8. The 256-bit digest seeds NumPy's SeedSequence and PCG64,
whose output is fixed by the numpy pin in uv.lock and checked by a golden-value test.

Nothing else enters the digest: no clock, list position, timeline revision, Python hash() or path,
and no shared draw count. A stream consumed by one event cannot shift another.
"""

import hashlib
import unicodedata

import numpy as np

STREAM_VERSION = 1
_DOMAIN = b"resonance.stream"


def _field(b):
    return len(b).to_bytes(8, "big") + b


def _name(value, what):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{what} must be a non-empty string, not {value!r}")
    if unicodedata.normalize("NFC", value) != value:
        raise ValueError(f"{what} must be NFC-normalized: {value!r}")
    return value.encode("utf-8")  # strict: lone surrogates are refused


def stream_digest(seed, event, purpose):
    """The 32-byte SHA-256 that identifies one stream."""
    if type(seed) is not int or seed < 0:
        raise ValueError(f"seed must be a non-negative int, not {seed!r}")
    parts = (str(seed).encode("ascii"), _name(event, "event"), _name(purpose, "purpose"))
    return hashlib.sha256(_DOMAIN + STREAM_VERSION.to_bytes(8, "big") + b"".join(map(_field, parts))).digest()


def stream(seed, event, purpose):
    """A fresh NumPy Generator for (seed, event, purpose). The same inputs always give the same draws."""
    entropy = int.from_bytes(stream_digest(seed, event, purpose), "big")
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy)))
