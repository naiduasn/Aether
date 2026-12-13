"""Canonical uncompressed, increasing-Y, FLOAT scanlines only. Little endian."""

import math
from hashlib import sha256
from struct import pack

RGB = ("B", "G", "R")


GUIDED = ("B", "G", "N.X", "N.Y", "N.Z", "R", "albedo.B", "albedo.G", "albedo.R")


def attribute(name, kind, value):
    return name.encode() + b"\0" + kind.encode() + b"\0" + pack("<I", len(value)) + value


def prefix(w, h, channels):
    if not channels or list(channels) != sorted(set(channels)) or any(
        not c or not c.isascii() or len(c) > 31 or "\0" in c for c in channels
    ):
        raise ValueError("expected unique sorted short ASCII channel names")
    names = b"".join(c.encode() + b"\0" + pack("<4i", 2, 0, 1, 1) for c in channels)
    window = pack("<4i", 0, 0, w - 1, h - 1)
    header = b"".join(
        [
            pack("<II", 20000630, 2),
            attribute("channels", "chlist", names + b"\0"),
            attribute("compression", "compression", b"\0"),
            attribute("dataWindow", "box2i", window),
            attribute("displayWindow", "box2i", window),
            attribute("lineOrder", "lineOrder", b"\0"),
            attribute("pixelAspectRatio", "float", pack("<f", 1)),
            attribute("screenWindowCenter", "v2f", pack("<ff", 0, 0)),
            attribute("screenWindowWidth", "float", pack("<f", 1)),
            attribute(
                "chromaticities",
                "chromaticities",
                pack("<8f", 0.64, 0.33, 0.30, 0.60, 0.15, 0.06, 0.3127, 0.329),
            ),
            b"\0",
        ]
    )
    stride = 8 + w * 4 * len(channels)
    return header + b"".join(pack("<Q", len(header) + 8 * h + y * stride) for y in range(h))


def write(file, pixels, w, h, channels=RGB):
    size = w * 4 * len(channels)
    if len(pixels) != size * h:
        raise ValueError("wrong pixel count")
    file.write(prefix(w, h, channels))
    for y in range(h):
        file.write(pack("<ii", y, size))
        file.write(pixels[y * size : (y + 1) * size])


def read(path, w, h, channels=RGB):
    """Check every structural byte, including channel types, windows and offsets."""
    head = prefix(w, h, channels)
    size = w * 4 * len(channels)
    pixels = bytearray()
    digest = sha256()
    with path.open("rb") as file:
        if file.read(len(head)) != head:
            raise ValueError("unexpected EXR header or scanline table")
        digest.update(head)
        for y in range(h):
            row = file.read(8 + size)
            if len(row) != 8 + size or row[:8] != pack("<ii", y, size):
                raise ValueError("invalid EXR row")
            digest.update(row)
            pixels.extend(row[8:])
        if file.read(1) or not all(map(math.isfinite, memoryview(pixels).cast("f"))):
            raise ValueError("trailing data or nonfinite radiance")
    return pixels, digest.hexdigest()
