"""Optional production-size nine-channel cross-reader experiment."""

import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path
from struct import pack
from time import perf_counter

from engine import linear

channels = ("B", "G", "N.X", "N.Y", "N.Z", "R", "albedo.B", "albedo.G", "albedo.R")
w, h = 1920, 804
# Distinct planes, negative normals, HDR and fractional values.
row = b"".join(
    pack("<f", v + x / 10000)
    for v in (0.01, 0.2, -0.8, -0.1, 0.4, 13, 0.1, 0.3, 0.6)
    for x in range(w)
)
pixels = row * h
with tempfile.TemporaryDirectory() as folder:
    simple, reference = (Path(folder) / name for name in ("simple.exr", "reference.exr"))
    start = perf_counter()
    with simple.open("wb") as file:
        linear.write(file, pixels, w, h, channels)
    wrote = perf_counter()
    decoded, checksum = linear.read(simple, w, h, channels)
    print("Python write / validated read (s)", wrote - start, perf_counter() - wrote)
    assert decoded == pixels
    result = subprocess.run(["build/exr-test", simple, reference], capture_output=True, check=True)
    assert result.stdout == pixels
    print("C++ read Python / write / read own (s)", result.stderr.decode().strip())
    print("sizes", simple.stat().st_size, reference.stat().st_size, sha256(pixels).hexdigest())
