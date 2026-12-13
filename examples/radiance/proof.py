"""Matched linear measurements and a checked, silent viewing copy."""

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path
from time import perf_counter

import numpy as np

from engine import core, linear
from examples.droplet.report import HIGHLIGHT, LEAF, grade, read, rms

from .run import H, W, render

HOT = np.s_[520:600, 1060:1180]
REGIONS = (np.s_[:], HIGHLIGHT, LEAF, HOT)


def decode(root, row):
    folder = root / "cache" / row["key"]
    key = json.loads((folder / "frame.json").read_bytes())["key"]
    pixels, checksum = linear.read(folder / "linear.exr", W, H, linear.GUIDED)
    if (
        core.digest(core.encode(key)) != row["key"]
        or key["frame"] != row["frame"]
        or checksum != row["sha256"]
        or core.digest(pixels) != row["pixels"]
    ):
        raise ValueError("receipt mismatch")
    planes = np.frombuffer(pixels, "<f4").reshape(H, 9, W)
    return np.ascontiguousarray(
        planes[:, [5, 1, 0, 8, 7, 6, 2, 3, 4]]
        .transpose(1, 0, 2)
        .reshape(3, 3, H, W)
        .transpose(0, 2, 3, 1)
    )


def denoise(root, planes, guided=False):
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        source, target = Path(tmp) / "in", Path(tmp) / "out"
        planes[: 3 if guided else 1].tofile(source)
        subprocess.run(
            [
                sys.executable,
                "examples/droplet/filter.py",
                "metal",
                source,
                target,
                str(int(guided)),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        return read(target)


def compare(root):
    def sample(spp, seed=15, scene="scene.json"):
        return decode(root, render(root, spp, seed, scene, 24, 25)[0])

    refs = np.stack([sample(1024, seed)[0] for seed in (731, 941, 1237)])
    reference = refs.mean(0)
    # Grade the mean in linear light once. Subtract in signed code values.
    display = grade(reference).astype(np.int16)
    sd = grade(refs).astype(np.float32).std(0, ddof=1)
    graded = [["seed_sd", *(rms(sd[r]) for r in REGIONS)]]
    with (root / "errors.csv").open("w") as f:
        table = csv.writer(f, lineterminator="\n")
        table.writerow(
            [
                "mode",
                "all",
                "glint",
                "leaf",
                "hot",
                "mean",
                "peak",
                "filter_s",
                "hot_mean",
                "leaf_mean",
                "leaf_peak",
            ]
        )

        def record(name, img, sec=0):
            err = img - reference if name != "seed_sd" else img
            if name != "seed_sd":
                delta = grade(img).astype(np.float32) - display
                graded.append([name, *(rms(delta[r]) for r in REGIONS)])
            table.writerow(
                [
                    name,
                    *(rms(err[r]) for r in REGIONS),
                    img.mean(),
                    img.max(),
                    sec,
                    img[HOT].mean(),
                    img[LEAF].mean(),
                    img[LEAF].max(),
                ]
            )

        record("seed_sd", refs.std(0, ddof=1))
        for spp in (64, 256, 1024):
            planes = sample(spp)
            record(str(spp), planes[0])
            if spp == 256:
                lit = grade(planes[0, 416:696, 816:1300])
            for guided in (False, True):
                start = perf_counter()
                result = denoise(root, planes, guided)
                record(
                    f"{spp}-{'guided' if guided else 'rgb'}",
                    result,
                    perf_counter() - start,
                )
        for mode in ("opaque", "point", "cosine"):
            scene = json.loads((root / "scene.json").read_bytes())
            if mode == "opaque":
                scene["buffer"] = "zero.txt"
                np.savetxt(root / "zero.txt", np.zeros((256, 256)), fmt="%d")
            else:
                scene["shader"] = mode + ".metal"
                (root / scene["shader"]).write_text(
                    f"#define {mode.upper()}_SUN 1\n"
                    + (root / "drop.metal").read_text()
                )
            (root / f"{mode}.json").write_text(json.dumps(scene))
            img = sample(256, scene=mode + ".json")[0]
            record(mode, img)
            if mode == "opaque":
                dark = grade(img[416:696, 816:1300])
                subprocess.run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-y",
                        "-f",
                        "rawvideo",
                        "-s",
                        "484x280",
                        "-pix_fmt",
                        "rgb24",
                        "-i",
                        "-",
                        "-vf",
                        "tile=2x1",
                        "-frames:v",
                        "1",
                        "-q:v",
                        "2",
                        root / "transmission.jpg",
                    ],
                    input=dark.tobytes() + lit.tobytes(),
                    check=True,
                )
            print(mode, "hot, leaf", img[HOT].mean(), img[LEAF].mean())
        print("disk hot, leaf", reference[HOT].mean(), reference[LEAF].mean())
    with (root / "display.csv").open("w") as f:
        table = csv.writer(f, lineterminator="\n")
        table.writerow(["mode", "all", "glint", "leaf", "hot"])
        table.writerows(graded)


def sequence(root, spp):
    rows = json.loads((root / f"{spp}.json").read_bytes())
    if len(rows) != 48:
        raise ValueError("need all 48 frames")
    common = None
    for i, row in enumerate(rows):
        key = json.loads((root / "cache" / row["key"] / "frame.json").read_bytes())[
            "key"
        ]
        settings = {
            k: v for k, v in key.items() if k not in ("frame", "visual", "bounces")
        }
        if (
            row["frame"] != i
            or row["provenance"] != rows[0]["provenance"]
            or row["provenance"]["range"] != [0, 48]
            or key["spp"] != spp
            or key["fps"] != [24, 1]
            or (common is not None and settings != common)
        ):
            raise ValueError("mixed or out-of-order frames")
        common = settings
        yield row


def verify(movie, height=402):
    info = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_frames",
            "-show_entries",
            (
                "frame=pts:stream=width,height,avg_frame_rate,time_base,"
                "duration_ts,color_transfer,color_space,color_primaries,pix_fmt"
            ),
            "-of",
            "json",
            movie,
        ]
    )
    data = json.loads(info)
    (stream,) = data["streams"]
    tick = Fraction(stream["time_base"])
    if (
        (stream["width"], stream["height"]) != (960, height)
        or stream["avg_frame_rate"] != "24/1"
        or stream["duration_ts"] * tick != 2
        or stream["color_transfer"] != "bt470m"
        or stream["color_space"] != "bt709"
        or stream["color_primaries"] != "bt709"
        or stream["pix_fmt"] != "yuv420p"
        or [f["pts"] * tick * 24 for f in data["frames"]] != list(range(48))
    ):
        raise ValueError(stream)
    return stream


def viewing_copy(raw, movie):
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "1920x804",
            "-r",
            "24",
            "-i",
            raw,
            "-vf",
            "scale=960:402:flags=lanczos:out_color_matrix=bt709",
            "-x264-params",
            "colorprim=bt709:transfer=bt470m:colormatrix=bt709",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "15",
            "-movflags",
            "+faststart",
            movie,
        ],
        check=True,
    )
    verify(movie)


def encode(root, spp, treatment=None):
    treatment = treatment or ("raw" if spp == 1024 else "rgb")
    if treatment not in ("raw", "rgb", "guided"):
        raise ValueError(treatment)
    suffix = "" if treatment == ("raw" if spp == 1024 else "rgb") else "-" + treatment
    start = perf_counter()
    filtering = 0
    crops = []
    # No public output until all EXRs have passed verification and the decode is complete.
    with tempfile.TemporaryDirectory(dir=root) as folder:
        movie = Path(folder) / "focus.mp4"
        raw = Path(folder) / "view.rgb"
        with raw.open("wb") as f:
            for row in sequence(root, spp):
                planes = decode(root, row)
                img = planes[0]
                if treatment != "raw":
                    before = perf_counter()
                    img = denoise(root, planes, treatment == "guided")
                    filtering += perf_counter() - before
                display = grade(img)
                display.tofile(f)
                crops.append([display[r].copy() for r in REGIONS[1:]])
        viewing_copy(raw, movie)
        movie.replace(root / f"focus-{spp}{suffix}.mp4")
    print(spp, treatment, perf_counter() - start, filtering)
    np.savez(root / f"{spp}-{treatment}.npz", *map(np.stack, zip(*crops)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--encode", type=int, choices=(64, 256, 1024))
    p.add_argument("--treatment", choices=("raw", "rgb", "guided"))
    args = p.parse_args()
    if args.treatment and not args.encode:
        p.error("--treatment requires --encode")
    if args.encode:
        encode(args.root, args.encode, args.treatment)
    else:
        compare(args.root)
