"""Rebake the map independently, holding the camera sample stream fixed."""

import csv
import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

from examples.droplet.report import grade, rms

from .bake import bake
from .proof import HOT, decode
from .run import render


def measure(root):
    original = np.loadtxt(root / "flux.txt")
    base = decode(root, json.loads((root / "256.json").read_bytes())[24])[0][HOT].copy()
    maps, crops = [], []
    with (root / "maps.csv").open("w") as out:
        table = csv.writer(out, lineterminator="\n")
        table.writerow(
            [
                "seed",
                "height",
                "bake_s",
                "integral",
                "peak",
                "grid_rmse",
                "contact_mean",
                "contact_rmse",
                "display_rmse",
            ]
        )
        for seed, height in ((42, 0.45), (83, 0.45), (137, 0.45), (42, 0.50)):
            scene = json.loads((root / "scene.json").read_bytes())
            tag = f"map-{seed}-{height}"
            scene["buffer"] = tag + ".txt"
            start = perf_counter()
            np.savetxt(root / scene["buffer"], bake(seed, height=height), fmt="%.8g")
            elapsed = perf_counter() - start
            grid = np.loadtxt(root / scene["buffer"])
            if height != 0.45:
                shader = (root / "drop.metal").read_text()
                if shader.count("center(0,.45,0)") != 1:
                    raise ValueError("unexpected geometry")
                scene["shader"] = tag + ".metal"
                (root / scene["shader"]).write_text(
                    shader.replace("center(0,.45,0)", f"center(0,{height},0)")
                )
            path = root / (tag + ".json")
            path.write_text(json.dumps(scene))
            (row,) = render(root, 256, 15, path.name, 24, 25)
            crop = decode(root, row)[0][HOT].copy()
            if height == 0.45:
                maps.append(grid)
                crops.append(crop)
                if seed == 42 and (
                    not np.array_equal(grid, original) or not np.array_equal(crop, base)
                ):
                    raise ValueError("repeat changed")
            table.writerow(
                [
                    seed,
                    height,
                    elapsed,
                    grid.sum() / 4096,
                    grid.max(),
                    rms(grid - original),
                    crop.mean(),
                    rms(crop - base),
                    rms(grade(crop).astype(float) - grade(base)),
                ]
            )
    for name, data in (
        ("grid", maps),
        ("contact", crops),
        ("display", grade(np.stack(crops))),
    ):
        print(name, "RMS sample SD", rms(np.std(data, axis=0, ddof=1)))


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
