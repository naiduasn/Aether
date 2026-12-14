"""Bounded 0.8 M2 experiment. Each job is one production process."""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

SHOTS = {
    "contact": range(257, 269),
    "river": range(583, 595),
    "storm": range(988, 1011),
}
CUTS = [f for shot in SHOTS.values() for f in shot]
HANDLES = [*range(432, 456), *range(1016, 1032)]
# One pose per second. Coprime stride spreads each part across the run.
GRID = [8 + 24 * ((i * 23) % 60) for i in range(60)]


def jobs():
    for seed in (71, 72, 73):
        yield f"grid{seed}", GRID, 32, seed
    yield "joins", HANDLES, 4, 15
    for spp in (4, 32):
        for seed in (15, 37):
            yield f"cut{spp}-{seed}", CUTS, spp, seed


def run(root, name, frames, spp, seed, warm):
    command = [
        sys.executable,
        "-m",
        "examples.integration.production",
        root / "cache",
        *map(str, frames),
        "--spp",
        str(spp),
        "--seed",
        str(seed),
        "--batch",
        "2" if warm else "1",
    ]
    stem = root / (name + ("-warm" if warm else ""))
    with (
        stem.with_suffix(".jsonl").open("x") as out,
        stem.with_suffix(".log").open("x") as err,
    ):
        start = time.monotonic()
        subprocess.run(
            command,
            stdout=out,
            stderr=err,
            check=True,
            env=dict(os.environ, CORE_TIMING="1"),
        )
        elapsed = time.monotonic() - start
    stem.with_suffix(".time").write_text(str(elapsed))
    print(stem, elapsed, flush=True)
    return elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("stage", choices=["grid", "shots", "warm"])
    args = parser.parse_args()
    elapsed = 0
    for job in jobs():
        name = job[0]
        if args.stage == "warm":
            if name != "grid73" or (args.root / "grid73.time").exists():
                run(args.root, *job, True)
        elif args.stage == "grid" and name.startswith("grid"):
            if name != "grid73" or elapsed < 1800:
                elapsed += run(args.root, *job, False)
        elif args.stage == "shots" and not name.startswith("grid"):
            run(args.root, *job, False)


if __name__ == "__main__":
    main()
