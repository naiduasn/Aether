"""Matched silent SDR studies from the historical temporal measurement cache."""

import argparse
import csv
import json
import subprocess
from fractions import Fraction
from pathlib import Path
from time import monotonic

import numpy as np
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

from director.sync import read
from director.timeline import resolve
from director.verify import equal
from engine import core

from . import delivery as d
from .measure import SHOTS
from .run import HERE, PIN, SOURCE

N = d.W * d.H
TAKES = {**SHOTS, "orbit": range(1424, 1425)}
# Representative frame and top left of a native 800 x 200 strip.
DETAIL = {
    "contact": (263, 560, 396),
    "river": (589, 166, 388),
    "storm": (990, 992, 196),
    "orbit": (1424, 560, 316),
}


def sources(root, shot):
    ids = TAKES[shot]
    job, seed = ("grid71", 71) if shot == "orbit" else ("cut32-15", 15)
    log = root / (job + ".jsonl")
    cache = root / "cache"
    with (HERE / "proof/temporal/runs.csv").open() as file:
        expected = [
            (
                int(r["frame"]),
                r["part"],
                int(r["witness"]),
                r["key"],
                r["pixels"],
                r["exr"],
            )
            for r in csv.DictReader(file)
            if r["job"] == job
        ]
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    equal(
        "historical run",
        expected,
        [
            (
                r["frame"],
                r["provenance"]["part"],
                r["witness"],
                r["key"],
                r["pixels"],
                r["sha256"],
            )
            for r in rows
        ],
    )
    cut = resolve(read(SOURCE), source=SOURCE.name)
    equal("revision", PIN, cut["revision"])
    equal("fps", [24, 1], cut["fps"])
    selected = [r for r in rows if r["frame"] in ids and not r["witness"]]
    for row in selected:
        saved = json.loads((cache / row["key"] / "frame.json").read_bytes())
        equal("created", row["provenance"], saved["created"])
        key = saved["key"]
        equal("take", (32, seed, "0"), (key["spp"], key["seed"], key["shutter"]))
    # Delivery checks seals, pose, owner, file and planar pixels without re-keying.
    for row, (rgb, exposure) in zip(
        selected, d.frames(cache, log, cut, ids.start, ids.stop), strict=True
    ):
        yield row, exposure, d.grade(rgb, exposure)


def trim(c):
    # Creative trim ahead of the unchanged delivery OETF. Aim for preview signal.
    v = c ** (1 / 2.2)
    # Rounded 709 constants leave a small gap above 0.081. Keep it monotone.
    high = ((v + 0.099) / 1.099) ** (1 / 0.45)
    return np.where(v < 0.081, v / 4.5, np.maximum(0.018, high))


def probe(movie, count):
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_frames",
                "-of",
                "json",
                movie,
            ]
        )
    )
    (video,) = info["streams"]
    for field, value in {
        "codec_name": "hevc",
        "profile": "Main 10",
        "codec_tag_string": "hvc1",
        "avg_frame_rate": "24/1",
    }.items():
        equal(field, value, video[field])
    equal("count", count, len(info["frames"]))
    for item in [video, *info["frames"]]:
        d.check_geometry("review", item)
        for field, value in {
            "width": d.W,
            "height": d.H,
            "pix_fmt": "yuv420p10le",
            "color_range": "tv",
            "color_space": "bt709",
            "color_transfer": "bt709",
            "color_primaries": "bt709",
            "chroma_location": "center",
        }.items():
            equal(field, value, item[field])
    tick = Fraction(video["time_base"]) * 24
    for i, frame in enumerate(info["frames"]):
        equal("frame", (i, 1), (frame["pts"] * tick, frame["duration"] * tick))


def signal(words):
    # Inverse limited-range BT.709. Replicate each centered sample over its block.
    y, cb, cr = np.split(words.astype("f"), [N, N * 5 // 4])
    y = (y.reshape(d.H, d.W) - 64) / 876

    def expand(c):
        return ((c.reshape(d.H // 2, d.W // 2) - 512) / 896).repeat(2, 0).repeat(2, 1)

    r = y + 1.5748 * expand(cr)
    b = y + 1.8556 * expand(cb)
    return np.stack([r, (y - 0.2126 * r - 0.0722 * b) / 0.7152, b], axis=2)


def display(rgb):
    light = np.clip(rgb, 0, 1) ** 2.4
    srgb = np.where(
        light <= 0.0031308, 12.92 * light, 1.055 * light ** (1 / 2.4) - 0.055
    )
    return Image.fromarray(np.rint(255 * srgb).astype("u1"))


def measure(source, decoded):
    errors = d.plane_errors(source, decoded)
    y, c = decoded[:N], decoded[N:]
    rgb = signal(decoded)
    return {
        "mae": errors,
        "exceeds_delivery_mae": max(errors) > 3,
        "decoded": core.digest(decoded.tobytes()),
        "raw": core.digest(source.tobytes()),
        "mean": float(y.mean()),
        "y": np.percentile(y, [0, 1, 50, 99, 100]).tolist(),
        "y_out": int(((y < 64) | (y > 940)).sum()),
        "c_out": int(((c < 64) | (c > 960)).sum()),
        "black": int((y == 64).sum()),
        "white": int((y == 940).sum()),
        "rgb_low": int((rgb < 0).any(axis=2).sum()),
        "rgb_high": int((rgb > 1).any(axis=2).sum()),
    }


def compare(root, out, shot, *, crf=d.DEFAULT_CRF):
    rows = []
    a, b = [out / f"{shot}-{name}.yuv" for name in ("A", "B")]
    with a.open("xb") as left, b.open("xb") as right:
        for row, exposure, c in sources(root, shot):
            d.yuv(c).tofile(left)
            d.yuv(trim(c)).tofile(right)
            rows.append(
                {
                    "frame": row["frame"],
                    "key": row["key"],
                    "exposure": exposure,
                    "film_white": int((c == 1).any(axis=2).sum()),
                }
            )
    stills = []
    encodes = {}
    for label, raw in zip("AB", (a, b)):
        movie = raw.with_suffix(".mp4")
        start = monotonic()
        d.encode(raw, movie, Fraction(24), crf=crf)
        encodes[label] = {"seconds": monotonic() - start, "bytes": movie.stat().st_size}
        probe(movie, len(rows))
        planes = np.memmap(raw, dtype="<u2", mode="r").reshape(-1, d.WORDS)
        for row, source, decoded in zip(rows, planes, d.pixels(movie), strict=True):
            row[label] = measure(source, decoded)
            if row["frame"] == DETAIL[shot][0]:
                stills.append(display(signal(decoded)))
        raw.unlink()
    plate(out, shot, stills)
    return rows, encodes


def plate(out, shot, stills):
    f, x, y = DETAIL[shot]
    canvas = Image.new("RGB", (1664, 650), "#101113")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 22)
    for offset, title, frame in zip(
        (24, 840), ("A   RELEASE", "B   PREVIEW TRIM"), stills, strict=True
    ):
        draw.text((offset, 17), title, font=font, fill="#f0ede7")
        draw.text(
            (offset + 800, 17),
            f"{shot.upper()}   /   {f:04}",
            font=font,
            anchor="ra",
            fill="#adb5bf",
        )
        canvas.paste(frame.resize((800, 335), Image.Resampling.LANCZOS), (offset, 58))
        canvas.paste(frame.crop((x, y, x + 800, y + 200)), (offset, 426))
        for u in (x, x + 800):
            mark = offset + round(u * 800 / d.W)
            draw.line((mark, 396, mark, 407), "#e7cb90", 2)
        draw.line(
            (
                offset + round(x * 800 / d.W),
                402,
                offset + round((x + 800) * 800 / d.W),
                402,
            ),
            "#e7cb90",
            2,
        )
    meta = PngImagePlugin.PngInfo()
    meta.add(b"sRGB", b"\0")
    canvas.save(out / f"{shot}.png", pnginfo=meta)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    d.add_crf(parser)
    args = parser.parse_args()
    args.out.mkdir()
    report, encodes = {}, {}
    for shot in TAKES:
        report[shot], encodes[shot] = compare(args.root, args.out, shot, crf=args.crf)
    settings = {"crf": args.crf, "encodes": encodes}
    (args.out / "encode.json").write_text(json.dumps(settings, indent=2) + "\n")
    (args.out / "review.json").write_text(json.dumps(report, indent=2) + "\n")
    for shot, rows in report.items():
        for label in "AB":
            failed = [r["frame"] for r in rows if r[label]["exceeds_delivery_mae"]]
            if failed:
                print(f"{shot} {label} exceeds delivery MAE on frames {failed}")
