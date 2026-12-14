"""Audit the measured experiment, time viewing and compare matched temporal deltas."""

import csv
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from director.verify import equal

from .excerpt import audit, camera, export, graded
from .measure import SHOTS, jobs

# Native 640 x 320 windows. Include the right-hand glints and bank in the river.
CROPS = {"contact": (640, 320), "river": (1030, 464), "storm": (1260, 80)}


def timings(log, count):
    times = [
        float(line.split()[1]) for line in log.splitlines() if line.startswith("GPU ")
    ]
    equal("GPU count", count, len(times))
    if not all(math.isfinite(t) and t > 0 for t in times):
        raise ValueError("invalid GPU time")
    return times


def verify(root, output):
    shared, shaders, shots = {}, {}, {}
    with (output / "runs.csv").open("x", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(
            [
                "job",
                "frame",
                "part",
                "witness",
                "wall_s",
                "gpu_s",
                "warm_s",
                "key",
                "pixels",
                "exr",
            ]
        )
        for name, frames, spp, seed in jobs():
            if name == "grid73" and not (root / "grid73.time").exists():
                continue

            def rows(stem):
                return [
                    json.loads(line)
                    for line in (root / (stem + ".jsonl")).read_text().splitlines()
                ]

            fresh = rows(name)
            warm = rows(name + "-warm")
            gpu = timings((root / (name + ".log")).read_text(), len(fresh))
            timings((root / (name + "-warm.log")).read_text(), 0)
            paths = audit(root / "cache", fresh, frames, spp, seed, shared, shaders)
            for a, b, t in zip(fresh, warm, gpu, strict=True):
                equal("reuse", (False, True), (a["reused"], b["reused"]))
                for k in ("key", "frame", "pixels", "sha256", "witness"):
                    equal(k, a[k], b[k])
                equal("batch", dict(a["provenance"], batch=2), b["provenance"])
                writer.writerow(
                    [
                        name,
                        a["frame"],
                        a["provenance"]["part"],
                        int(a["witness"]),
                        round(a["seconds"], 6),
                        t,
                        round(b["seconds"], 6),
                        a["key"],
                        a["pixels"],
                        a["sha256"],
                    ]
                )
            if name.startswith("cut"):
                shots[spp, seed] = paths
    return shots


def changes(a, b):
    # Independent estimates of the same signed frame difference.
    return np.mean((a - b) ** 2, dtype=np.float64) / 2, np.mean(a * b, dtype=np.float64)


def panel(rgb, shot, frame, spp):
    image = Image.fromarray((rgb >> 8).astype("uint8"))
    card = Image.new("RGB", (640, 636), "#10161d")
    x, y = CROPS[shot]
    card.paste(image.resize((640, 268), Image.Resampling.LANCZOS), (0, 44))
    card.paste(image.crop((x, y, x + 640, y + 320)), (0, 316))
    draw = ImageDraw.Draw(card)
    draw.rectangle(
        (x // 3, 44 + y // 3, (x + 640) // 3, 44 + (y + 320) // 3), outline="#ffe496"
    )
    draw.text(
        (16, 10),
        f"{shot.upper()}    /    {frame:04d}      ·      {spp} spp",
        font=ImageFont.load_default(size=21),
        fill="#ffe496",
    )
    return card


def compare(shots, writer, stream):
    poses = camera()["camera_knots"]
    writer.writerow(
        [
            "shot",
            "frame",
            "spp",
            "mean15",
            "mean37",
            "region",
            "noise_ms",
            "shared_ms",
            "bright15",
            "bright37",
        ]
    )
    for shot, frames in SHOTS.items():
        x, y = CROPS[shot]
        previous = {}
        for f in frames:
            pair = Image.new("RGB", (1280, 636))
            for i, spp in enumerate((4, 32)):
                lumas = []
                counts = []
                for seed in (15, 37):
                    rgb = graded(shots[spp, seed][f], poses[2 * f + 1]["exposure"])
                    if seed == 15:
                        pair.paste(panel(rgb, shot, f, spp), (640 * i, 0))
                    lumas.append(
                        (rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)) / 257
                    )
                    counts.append(
                        int(
                            (
                                rgb[y : y + 320, x : x + 640].mean(axis=2) > 220 * 257
                            ).sum()
                        )
                    )
                for region, window in (
                    ("full", np.s_[:, :]),
                    ("crop", np.s_[y : y + 320, x : x + 640]),
                ):
                    values = [a[window] for a in lumas]
                    key = spp, region
                    stats = ("", "")
                    if key in previous:
                        stats = changes(
                            *(a - b for a, b in zip(values, previous[key], strict=True))
                        )
                    previous[key] = values
                    writer.writerow(
                        [
                            shot,
                            f,
                            spp,
                            *(float(a.mean(dtype=np.float64)) for a in values),
                            region,
                            *stats,
                            *(counts if region == "crop" else ("", "")),
                        ]
                    )
            stream.write(pair.tobytes())


def main(root, output):
    if os.path.lexists(output):
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "view"
        _build(root, staged)
        staged.rename(output)


def _build(root, output):
    output.mkdir()
    shots = verify(root, output)
    with (output / "process.csv").open("x", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["job", "wall_s", "warm_s"])
        for name, *_ in jobs():
            path = root / (name + ".time")
            if name == "grid73" and not path.exists():
                continue
            writer.writerow(
                [
                    name,
                    float(path.read_text()),
                    float((root / (name + "-warm.time")).read_text()),
                ]
            )
        for spp in (4, 32):
            writer.writerow(
                [f"grade{spp}", export(shots[spp, 15], output / f"cut{spp}.mp4"), ""]
            )
    cmd = [
        "ffmpeg",
        "-n",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1280x636",
        "-r",
        "24",
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-crf",
        "13",
        "-pix_fmt",
        "yuv420p",
        output / "temporal.mp4",
    ]
    with (
        (output / "deltas.csv").open("x", newline="") as file,
        subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc,
    ):
        with proc.stdin as stream:
            compare(shots, csv.writer(file, lineterminator="\n"), stream)
        equal("encoder", 0, proc.wait())


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
