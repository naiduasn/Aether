"""Local cache of unblended RGBA frames. Only absolute source time enters a frame key."""

import platform
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from . import preview
from .revision import digest


def renderer_identity(scene=None, backend=None):
    if scene is not None and Path(scene).suffix == ".json":  # a cartoon picture: the selected adapter
        from . import cartoon_backend
        # Each identity binds its backend name, so synthetic keys are unchanged and backends never share frames.
        return dict(cartoon=cartoon_backend.identity(backend or cartoon_backend.DEFAULT), files={p.name: preview.sha(p) for p in (Path(preview.__file__), Path(__file__))},
                    host=platform.uname(), system=platform.mac_ver())
    files = [preview.BINARY, Path(preview.__file__), Path(__file__), *preview.SOURCES]
    files.extend(preview.ROOT / "engine" / name for name in ("base.metal", "sample.metal", "finish.metal"))
    return dict(files={p.name: preview.sha(p) for p in files}, flags=preview.FLAGS,
                host=platform.uname(), system=platform.mac_ver())


def checksum(key, pixels):
    # Bind the payload to its address too, so swapping two intact entries is a miss.
    h = sha256(bytes.fromhex(key))
    h.update(pixels)
    return h.digest()


def read(path, size):
    try:
        with path.open("rb") as stream:
            data = stream.read(size)
            if len(data) == size and stream.read(33) == checksum(path.stem, data):
                return data
    except OSError:
        pass


def publish(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            try:
                stream.write(data)
                stream.write(checksum(path.stem, data))
                stream.close()
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
    except OSError:
        pass  # The cache is optional. Output and renderer errors still propagate.


def render(cache, scene, settings, fps, first, end, raw, backend=None):
    """Write an independent source stream, coalescing adjacent misses into one render."""
    size = settings["width"] * settings["height"] * 4

    def generate(a, b, path):
        preview.render(scene, settings["aspect"], fps, settings["width"], a, b,
                       settings["samples"], settings["shutter"],
                       ["-c:v", "copy", "-f", "rawvideo", str(path)], **({"backend": backend} if backend else {}))
        if path.stat().st_size != (b - a) * size:
            raise ValueError("wrong rendered byte count")

    if cache is None:
        generate(first, end, raw)
        return 0

    def identity():
        return digest([preview.sha(scene), renderer_identity(scene, backend), settings, fps])

    source = identity()

    def entry(frame):
        key = digest([source, frame])
        return cache / "pictures" / key[:2] / (key + ".rgba")

    def fill(a, b, part, output):
        generate(a, b, part)
        if identity() != source:
            raise ValueError("render inputs changed during export")
        with part.open("rb") as stream:
            for number in range(a, b):
                data = stream.read(size)
                if len(data) != size:
                    raise ValueError("incomplete source frame")
                if output is not None:
                    output.write(data)
                publish(entry(number), data)

    reused = 0
    with raw.open("xb") as output, TemporaryDirectory(dir=raw.parent) as tmp:
        gap = first
        for frame in range(first, end + 1):
            pixels = read(entry(frame), size) if frame < end else None
            if pixels is None and frame < end:
                continue
            if gap < frame:
                if gap == first and frame == end:
                    # A cold range is already contiguous. Avoid a second full raw copy.
                    output.close()
                    fill(first, end, raw, None)
                    return 0
                part = Path(tmp) / "missing.rgba"
                fill(gap, frame, part, output)
                part.unlink()
            if pixels is not None:
                output.write(pixels)
                reused += 1
            gap = frame + 1
    return reused
