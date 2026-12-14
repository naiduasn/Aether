"""Summarize the checked-in 0.8 evidence without a GPU or raw frames."""

import csv
import math
import sys
from pathlib import Path
from statistics import mean

from .measure import SHOTS
from .measure import jobs as experiment


def validate(rows, jobs, deltas):
    # Check the fixed experiment schedule before extrapolating from the ledgers.
    times = {r["job"]: float(r["wall_s"]) for r in jobs}
    third = times.get("grid71", 0) + times.get("grid72", 0) < 1800
    plan = {name: ids for name, ids, *_ in experiment() if name != "grid73" or third}
    if [r["job"] for r in jobs] != [*plan, "grade4", "grade32"]:
        raise ValueError("unexpected process schedule")
    parts = (
        ("motion", 0, 432, 456),
        ("world", 432, 1016, 1032),
        ("atmosphere", 1016, 1440, 1440),
    )
    expected = [
        (name, f, part, int(f >= stop))
        for name, ids in plan.items()
        for f in ids
        for part, start, stop, end in parts
        if start <= f < end
    ]
    if [
        (r["job"], int(r["frame"]), r["part"], int(r["witness"])) for r in rows
    ] != expected:
        raise ValueError("unexpected render schedule")
    if len({r["key"] for r in rows}) != len(rows):
        raise ValueError("duplicate render key")
    if not all(math.isfinite(t) and t > 0 for t in times.values()) or not all(
        math.isfinite(float(r[k])) and float(r[k]) > 0
        for r in rows
        for k in ("gpu_s", "wall_s", "warm_s")
    ):
        raise ValueError("invalid timing")
    expected_changes = [
        (shot, f, spp, region, f != frames.start)
        for shot, frames in SHOTS.items()
        for f in frames
        for spp in (4, 32)
        for region in ("full", "crop")
    ]
    if [
        (r["shot"], int(r["frame"]), int(r["spp"]), r["region"], bool(r["noise_ms"]))
        for r in deltas
    ] != expected_changes:
        raise ValueError("unexpected comparison schedule")


def report(root):
    def load(name):
        with (root / name).open() as file:
            return list(csv.DictReader(file))

    rows = load("runs.csv")
    grid = [r for r in rows if r["job"].startswith("grid")]
    jobs = load("process.csv")
    deltas = load("deltas.csv")
    validate(rows, jobs, deltas)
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
