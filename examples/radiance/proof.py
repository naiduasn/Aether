"""Matched linear measurements and a checked, silent viewing copy."""

import argparse
import csv
import json
import subprocess
import sys
import tempfile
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
    graded = []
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


def encode(root, spp):
    # No public output until all EXRs have passed verification and the decode is complete.
    with tempfile.TemporaryDirectory(dir=root) as folder:
        movie = Path(folder) / "focus.mp4"
        raw = Path(folder) / "view.rgb"
        with raw.open("wb") as f:
            for row in sequence(root, spp):
                planes = decode(root, row)
                img = planes[0] if spp == 1024 else denoise(root, planes)
                grade(img).tofile(f)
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
        info = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-count_frames",
                "-show_streams",
                "-of",
                "json",
                movie,
            ]
        )
        (stream,) = json.loads(info)["streams"]
        if (
            stream["nb_read_frames"],
            stream["avg_frame_rate"],
            stream["color_transfer"],
        ) != ("48", "24/1", "bt470m"):
            raise ValueError(stream)
        movie.replace(root / f"focus-{spp}.mp4")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--encode", type=int, choices=(64, 256, 1024))
    args = p.parse_args()
    if args.encode:
        encode(args.root, args.encode)
    else:
        compare(args.root)
