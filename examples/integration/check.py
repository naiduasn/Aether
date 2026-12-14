"""Decode every frame, compare with the selected raw source and make review media."""

import csv
import json
import subprocess
import sys
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image

from director.sync import load, read
from director.verify import checksum, equal
from examples.motion.proof import compare

from .assemble import verify
from .run import HERE, PIN, SIZE, ranges, save


def cadence(probe, cut):
    (stream,) = probe["streams"]
    equal(
        "video",
        ("h264", 960, 402, "yuv420p"),
        tuple(stream[k] for k in ("codec_name", "width", "height", "pix_fmt")),
    )
    equal("revision", cut["revision"], probe["format"]["tags"]["comment"])
    unit = Fraction(stream["time_base"])
    fps = Fraction(*cut["fps"])
    equal("duration", Fraction(*cut["duration_seconds"]), unit * stream["duration_ts"])
    equal("count", cut["frames"], len(probe["frames"]))
    for i, frame in enumerate(probe["frames"]):
        equal(f"PTS {i}", Fraction(i, fps), frame["pts"] * unit)
        equal(f"duration {i}", 1 / fps, frame["duration"] * unit)


def check_movie(root, cut):
    report = read(root / "picture.json")
    equal("picture revision", cut["revision"], report["revision"])
    movie = root / "flight.mp4"
    equal("encoded bytes", report["flight_sha256"], checksum(movie))
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_entries",
                "frame=pts,duration:format_tags=comment",
                "-of",
                "json",
                movie,
            ]
        )
    )
    cadence(probe, cut)
    return movie, report


def check(root, revision=PIN):
    cut, _ = load(root / "cut", False, revision)
    plan = ranges(cut)
    movie, report = check_movie(root, cut)
    verify(root, plan, report["parts"], revision)
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-i",
        movie,
        "-vf",
        "extractplanes=y",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "gray",
        "-",
    ]
    previous = None
    changes, errors, levels = [], [], []
    with (
        subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc,
        (root / "frames.csv").open("w") as f,
    ):
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "frame",
                "renderer",
                "pts",
                "rgba_sha256",
                "mean_y",
                "delta_y",
                "sampled_mae_y",
            ]
        )
        for name, (a, b, _) in plan.items():
            with (root / (name + ".rgba")).open("rb") as source:
                for i in range(a, b):
                    raw = source.read(SIZE)
                    rgb = (
                        np.frombuffer(raw, np.uint8)
                        .reshape(402, 960, 4)[::4, ::4, :3]
                        .astype(np.float32)
                    )
                    ref = 16 + rgb @ np.array([0.299, 0.587, 0.114], np.float32) * (
                        219 / 255
                    )
                    buf = proc.stdout.read(960 * 402)
                    y = np.frombuffer(buf, np.uint8).reshape(402, 960).astype(np.int16)
                    errors.append(float(np.abs(y[::4, ::4] - ref).mean()))
                    levels.append(float(y.mean()))
                    if previous is not None:
                        changes.append(float(np.abs(y - previous).mean()))
                    previous = y
                    writer.writerow(
                        [
                            i,
                            name,
                            str(Fraction(i, 24)),
                            sha256(raw).hexdigest(),
                            round(levels[-1], 5),
                            round(changes[-1], 5) if i else "",
                            round(errors[-1], 5),
                        ]
                    )
        if proc.stdout.read() or proc.wait():
            raise ValueError("extra frames or decode error")
    evidence = {
        "count": len(levels),
        "pts": "i/24",
        "duration": "1/24",
        "peak_sampled_mae": max(errors),
        "min_delta": min(changes),
        "max_delta": max(changes),
        "peak_frame": 1 + int(np.argmax(changes)),
        "joins": {str(i): changes[i - 3 : i + 2] for i in (432, 1016)},
        "hush_mean_y_range": [min(levels[1300:1324]), max(levels[1300:1324])],
    }
    print(evidence)
    if min(changes) <= 0 or max(changes) > 30 or max(errors) > 5:
        raise ValueError("inspect freeze, jump or source disagreement")
    report.update(decoded=evidence, frames_sha256=checksum(root / "frames.csv"))
    save(root / "picture.json", report)
    return movie


def strip(movie, frames, filters, w, h, columns, path):
    select = "+".join(f"eq(n\\,{i})" for i in frames)
    samples = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            movie,
            "-vf",
            "select=" + select + "," + filters,
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    # select emits in presentation order even when the editorial rows are not chronological.
    ordered = np.frombuffer(samples, np.uint8).reshape(len(frames), h, w, 3)
    grid = ordered[np.argsort(np.argsort(frames))].reshape(
        len(frames) // columns, columns, h, w, 3
    )
    Image.fromarray(grid.transpose(0, 2, 1, 3, 4).reshape(-1, columns * w, 3)).save(
        path
    )


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    movie = check(root, sys.argv[2] if len(sys.argv) == 3 else PIN)
    strip(
        movie,
        [262, 263, 264, 265],
        "crop=180:180:390:156",
        180,
        180,
        4,
        root / "landing.png",
    )
    strip(
        movie,
        [
            430,
            431,
            432,
            433,
            1014,
            1015,
            1016,
            1017,
            960,
            976,
            996,
            1028,
            1300,
            1323,
            1324,
            1439,
        ],
        "scale=360:151:flags=lanczos",
        360,
        151,
        4,
        root / "joins.png",
    )
    compare(
        HERE.parent / "lastdrop/proof/journey.mp4",
        movie,
        "[0:v][1:v]vstack",
        root / "compare.mp4",
        1440,
        804,
    )
    strip(
        root / "compare.mp4",
        [0, 189, 270, 589, 790, 945, 1040, 1439],
        "scale=360:302:flags=lanczos",
        360,
        302,
        4,
        root / "comparison.png",
    )
