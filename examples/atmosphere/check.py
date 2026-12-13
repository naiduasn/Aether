"""Review decoded motion and build a time-matched comparison with Cinema."""

import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

from examples.lastdrop.check import check_boundaries, compare, motion, require
from examples.lastdrop.run import HERE, export


def inspect(movie, first, changes):
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v",
                "-show_streams",
                "-show_entries",
                "frame=best_effort_timestamp",
                "-of",
                "json",
                movie,
            ]
        )
    )
    (stream,) = probe["streams"]
    require((stream["width"], stream["height"]) == (960, 402), "size")
    times = [
        f["best_effort_timestamp"] * Fraction(stream["time_base"])
        for f in probe["frames"]
    ]
    require(times == [Fraction(i, 24) for i in range(first + 480)], "timestamp gap")
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-ss",
        str(first // 24),
        "-i",
        movie,
        "-vf",
        "extractplanes=y",
        "-pix_fmt",
        "gray",
        "-f",
        "rawvideo",
        "-",
    ]
    diffs, levels = [], []
    prev = None
    with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
        for i in range(480):
            y = np.frombuffer(proc.stdout.read(960 * 402), np.uint8).astype(np.int16)
            require(len(y) == 960 * 402, "truncated frame")
            levels.append(y.mean())
            if prev is not None:
                diffs.append(np.abs(y - prev).mean())
            prev = y
        require(not proc.stdout.read() and proc.wait() == 0, "decode failed")
    acceleration = np.abs(np.diff(levels, 2))
    print(
        movie,
        "mean change",
        np.mean(diffs),
        "peak",
        max(diffs),
        "at",
        961 + np.argmax(diffs),
        "rebase peak",
        max(diffs[i - 961] for i in changes),
        "mean luma second difference peak",
        max(acceleration),
        "at",
        961 + np.argmax(acceleration),
    )
    require(
        min(diffs) > 0 and max(diffs) < 30 and max(acceleration) < 3,
        "inspect cut/freeze/flash",
    )


def panels(movie, first, frames):
    select = "+".join(f"eq(n\\,{i - 960 + first})" for i in frames)
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            movie,
            "-vf",
            "select=" + select + ",scale=480:201:flags=lanczos",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    return Image.frombytes("RGB", (480, len(frames) * 201), raw)


def main(root):
    export(root)
    changes = compare(motion(root), root / "flight.trace", 960)
    check_boundaries(root, changes, atmosphere=True)
    clay, flight = HERE / "proof/journey.mp4", root / "flight.mp4"
    frames = [1000, 1060, 1170, 1350, 1439]
    sheet = Image.new("RGB", (960, len(frames) * 201))
    for i, (movie, first) in enumerate([(clay, 960), (flight, 0)]):
        inspect(movie, first, changes)
        sheet.paste(panels(movie, first, frames), (480 * i, 0))
    sheet.save(root / "compare.jpg", quality=93)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
