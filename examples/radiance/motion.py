"""Compare full-size graded crops and decoded motion across the focus pull."""

import csv
import subprocess
import sys
from pathlib import Path

import numpy as np

from examples.droplet.report import grade, rms

from .proof import REGIONS, decode, verify
from .run import render

NAMES = ("glint", "leaf", "contact")
VIEWS = {
    "256-rgb": "focus-256.mp4",
    "1024-raw": "focus-1024.mp4",
    "1024-rgb": "focus-1024-rgb.mp4",
    "1024-guided": "focus-1024-guided.mp4",
}


def references(root):
    draws = []
    for seed in (731, 941):
        frames = []
        for row in render(root, 1024, seed):
            rgb = decode(root, row)[0]
            frames.append([rgb[r].copy() for r in REGIONS[1:]])
        draws.append(list(map(np.stack, zip(*frames))))
    for a, b in zip(*draws):
        # Half-difference estimates noise in the two-draw mean, to first
        # order through the grade. Keep the actual reference grade nonlinear.
        yield grade((a + b) / 2), (grade(a).astype(np.float32) - grade(b)) / 2


def changes(data):
    return (
        rms(data),
        rms(np.diff(data, axis=0)),
        max(rms(frame) for frame in np.diff(data, axis=0)),
    )


def motion(root):
    with (root / "motion.csv").open("w") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["mode", "region", "error", "delta_error", "worst_delta_error"])
        for i, (reference, noise) in enumerate(references(root)):
            writer.writerow(["reference_noise", NAMES[i], *changes(noise)])
            for mode in VIEWS:
                with np.load(root / (mode + ".npz")) as data:
                    image = data[f"arr_{i}"].astype(np.float32)
                if image.shape != reference.shape:
                    raise ValueError(mode)
                writer.writerow([mode, NAMES[i], *changes(image - reference)])


def decoded(root):
    with (root / "decoded.csv").open("w") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(
            ["mode", "region", "delta", "worst_delta", "min_white", "max_white"]
        )
        for mode, name in {"old": "old.mp4", **VIEWS}.items():
            movie = root / name
            print(name, verify(movie))
            data = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-xerror",
                    "-i",
                    movie,
                    "-pix_fmt",
                    "gray",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
            frames = np.frombuffer(data, np.uint8).reshape(48, 402, 960)
            for region, (y, x) in zip(NAMES, REGIONS[1:]):
                crop = frames[:, y.start // 2 : y.stop // 2, x.start // 2 : x.stop // 2]
                white = (crop > 240).sum((1, 2))
                writer.writerow(
                    [
                        mode,
                        region,
                        *changes(crop.astype(np.float32))[1:],
                        white.min(),
                        white.max(),
                    ]
                )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    motion(root)
    decoded(root)
    print("pair", verify(root / "pair.mp4", 804))
