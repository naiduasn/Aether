"""Collate fresh Core logs and plot the complete sustained run without plotting dependencies."""

import csv
import sys
from pathlib import Path

import numpy as np


def timings(root):
    with (root / "shot/times.csv").open("w") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["spp", "frame", "receipt_s", "gpu_s"])
        for spp in (1024, 256):
            log = (root / f"run-{spp}.log").read_text().splitlines()
            gpu = [float(line.split()[1]) for line in log if line.startswith("GPU ")]
            rows = [line.split() for line in log if line.startswith(f"{spp} ")]
            if len(gpu) != 48 or len(rows) != 48:
                raise ValueError("expected 48 fresh GPU timings")
            for i, (row, seconds) in enumerate(zip(rows, gpu)):
                rate, seed, frame, wall, reused = row
                if (seed, frame, reused) != ("15", str(i), "False"):
                    raise ValueError(row)
                writer.writerow([rate, frame, wall, seconds])
            wall = np.array([float(row[3]) for row in rows])
            print(
                spp,
                "sum mean p95 max GPU",
                wall.sum(),
                wall.mean(),
                np.percentile(wall, 95),
                wall.max(),
                sum(gpu),
            )


def plot(folder):
    data = np.genfromtxt(folder / "soak.csv", delimiter=",", names=True)
    wall, gpu = data["wall_s"], data["gpu_s"]
    if (
        wall.sum() < 1800
        or not np.isfinite(wall + gpu).all()
        or not np.array_equal(data["iteration"], np.arange(len(data)))
        or not np.array_equal(data["frame"], np.arange(len(data)) % 48)
    ):
        raise ValueError("incomplete sustained run")
    print(
        "frames, elapsed, wall, GPU, fraction",
        len(data),
        data["elapsed_s"][-1],
        wall.sum(),
        gpu.sum(),
        gpu.sum() / wall.sum(),
    )
    for name, values in (("wall", wall), ("GPU", gpu)):
        print(
            name,
            "first/last 24, mean p95 max, slowest iterations",
            values[:24].mean(),
            values[-24:].mean(),
            values.mean(),
            np.percentile(values, 95),
            values.max(),
            values.argsort()[:-6:-1],
        )
    top = int(np.ceil(wall.max() / 5)) * 5
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 270">',
        '<rect width="800" height="270" fill="#11232b"/>',
        '<g fill="#fff" font-family="sans-serif" font-size="14">',
        '<text x="45" y="24">Seconds per frame · 4096 spp</text>',
        '<text x="530" y="24" fill="#ffd083">Core wall</text>',
        '<text x="640" y="24" fill="#63ded1">Metal GPU</text>',
    ]
    for v in range(0, top + 1, 5):
        y = 225 - 180 * v / top
        svg.append(f'<path d="M45 {y}h720" stroke="#39515b"/>')
        svg.append(f'<text x="13" y="{y + 5}">{v}</text>')
    for i in range(0, len(data), 12):
        x = 45 + 720 * i / (len(data) - 1)
        svg.append(f'<text x="{x}" y="250" text-anchor="middle">{i}</text>')
    for color, values in (("#ffd083", wall), ("#63ded1", gpu)):
        points = " ".join(
            f"{45 + 720 * i / (len(data) - 1):.1f},{225 - 180 * v / top:.1f}"
            for i, v in enumerate(values)
        )
        svg.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{points}"/>'
        )
    (folder / "soak.svg").write_text("\n".join([*svg, "</g></svg>"]))


if __name__ == "__main__":
    root = Path(sys.argv[1])
    timings(root)
    plot(root / "shot")
