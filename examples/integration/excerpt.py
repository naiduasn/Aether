"""Verify a production log and export one consecutive, silent, graded shot."""

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import OpenEXR

from director.sync import read
from director.timeline import resolve
from director.verify import equal
from engine.core import digest, encode, integer

from .inspect_linear import H, W, decode, view
from .production import CAMERA, PIN, SOURCE, camera, pose, ranges


def schedule(plan, rows, frames):
    expected = [
        (f, part, f >= stop)
        for f in frames
        for part, (first, stop, end) in plan.items()
        if first <= f < end
    ]
    for index, item in enumerate(expected):
        if index >= len(rows):
            raise ValueError(f"schedule: missing {item}")
        row = rows[index]
        equal(
            f"schedule row {index}",
            item,
            (row["frame"], row["provenance"]["part"], row["witness"]),
        )
    equal("schedule length", len(expected), len(rows))
    for i, row in enumerate(rows):
        if row["witness"]:
            for field in ("pixels", "sha256"):
                equal(f"overlap {row['frame']} {field}", row[field], rows[i + 1][field])


def audit(cache, rows, frames, spp, seed, shared, shaders):
    cut = resolve(read(SOURCE), source=SOURCE.name)
    equal("revision", PIN, cut["revision"])
    schedule(ranges(cut), rows, frames)
    data = camera()
    paths = {}
    for row in rows:
        f = row["frame"]
        part = row["provenance"]["part"]
        folder = cache / row["key"]
        record = json.loads((folder / "frame.json").read_bytes())
        equal("seal", record.pop("seal"), digest(encode(record)))
        key = record["key"]
        equal("key", row["key"], digest(encode(key)))
        equal("camera", CAMERA, row["provenance"]["camera"])
        equal("revision", PIN, row["provenance"]["revision"])
        equal("picture", cut["input_sha256"]["aether"], key["picture"])
        equal("pose", digest(pose(data, f)), key["pose"])
        equal("shader", shaders.setdefault(part, key["shader"]), key["shader"])
        equal(
            "settings",
            (f, part, spp, seed, W, H, "0"),
            tuple(
                key[k]
                for k in ("frame", "part", "spp", "seed", "width", "height", "shutter")
            ),
        )
        common = {
            k: v
            for k, v in key.items()
            if k not in ("frame", "part", "shader", "pose", "seed", "spp")
        }
        equal("shared inputs", shared.setdefault("common", common), common)
        for field in ("pixels", "sha256"):
            equal(field, record[field], row[field])
        path = folder / "linear.exr"
        decode(path, row)
        if not row["witness"]:
            paths[f] = path
    return paths


def graded(path, exposure):
    with OpenEXR.File(str(path)) as file:
        return view(file.channels()["RGB"].pixels, exposure)


def export(paths, output):
    # FFmpeg can finalize a playable prefix when a later EXR read fails.
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        candidate = Path(tmp) / output.name
        seconds = _encode(paths, candidate)
        os.link(candidate, output)  # Publish atomically without replacing another cut.
    return seconds


def _encode(paths, output):
    poses = camera()["camera_knots"]
    start = time.monotonic()
    cmd = [
        "ffmpeg",
        "-n",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb48le",
        "-s",
        f"{W}x{H}",
        "-r",
        "24",
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "fast",
        "-crf",
        "17",
        "-pix_fmt",
        "yuv420p10le",
        output,
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        with proc.stdin as stream:
            for f, path in paths.items():
                stream.write(graded(path, poses[2 * f + 1]["exposure"]).tobytes())
        equal("encoder", 0, proc.wait())
    return time.monotonic() - start


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache", type=Path)
    p.add_argument("log", type=Path)
    p.add_argument("first", type=int)
    p.add_argument("stop", type=int)
    p.add_argument("output", type=Path)
    p.add_argument("--spp", type=int, default=4)
    p.add_argument("--seed", type=int, default=15)
    a = p.parse_args()
    if os.path.lexists(a.output):
        p.error(f"output already exists: {a.output}")
    integer(a.first, 0, 1439)
    integer(a.stop, a.first + 1, 1440)
    rows = [json.loads(line) for line in a.log.read_text().splitlines()]
    paths = audit(a.cache, rows, range(a.first, a.stop), a.spp, a.seed, {}, {})
    print("grade and encode seconds", export(paths, a.output))


if __name__ == "__main__":
    main()
