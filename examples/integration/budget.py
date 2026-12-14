"""Summarize the checked-in 0.8 evidence without a GPU or raw frames."""

import csv
import math
import sys
from pathlib import Path
from statistics import mean


def report(root):
    def load(name):
        with (root / name).open() as file:
            return list(csv.DictReader(file))

    rows = load("runs.csv")
    grid = [r for r in rows if r["job"].startswith("grid")]
    jobs = load("process.csv")
    for job in jobs:
        items = [r for r in rows if r["job"] == job["job"]]
        if items:
            print(
                job["job"],
                len(items),
                "wall",
                job["wall_s"],
                "GPU",
                round(sum(float(r["gpu_s"]) for r in items), 2),
                "warm",
                job["warm_s"],
            )

    def average(items, key):
        return mean(float(r[key]) for r in items)

    total = 0
    for part, n in (
        ("motion", 432),
        ("world", 584),
        ("atmosphere", 424),
        ("handles", 40),
    ):
        group = [
            r for r in grid if ("handles" if int(r["witness"]) else r["part"]) == part
        ]
        wall = average(group, "wall_s")
        print(
            part,
            len(group),
            "mean wall/GPU",
            round(wall, 3),
            round(average(group, "gpu_s"), 3),
            "max wall",
            max(float(r["wall_s"]) for r in group),
        )
        total += n * wall
    # Allow a full measured grid process overhead once for a single invocation.
    startup = max(
        float(job["wall_s"])
        - sum(float(r["wall_s"]) for r in grid if r["job"] == job["job"])
        for job in jobs
        if job["job"].startswith("grid")
    )
    grade = (
        max(float(r["wall_s"]) for r in jobs if r["job"].startswith("grade"))
        * 1440
        / 47
    )
    hours = (total + startup + grade) / 3600
    print(
        "render, startup, grade seconds",
        total,
        startup,
        grade,
        "hours, +20%",
        hours,
        hours * 1.2,
    )
    deltas = load("deltas.csv")
    for shot in ("contact", "river", "storm"):
        for region in ("full", "crop"):
            for spp in ("4", "32"):
                series = [
                    r
                    for r in deltas
                    if (r["shot"], r["region"], r["spp"]) == (shot, region, spp)
                    and r["noise_ms"]
                ]
                print(
                    shot,
                    region,
                    spp,
                    "noise/shared RMS",
                    *(
                        round(math.sqrt(average(series, k)), 4)
                        for k in ("noise_ms", "shared_ms")
                    ),
                )
    for f in (988, 994, 999, 1004, 1007, 1010):
        print(
            f,
            [
                (r["spp"], round(float(r["mean15"]), 4), round(float(r["mean37"]), 4))
                for r in deltas
                if r["region"] == "full" and int(r["frame"]) == f
            ],
        )


if __name__ == "__main__":
    report(Path(sys.argv[1]))
