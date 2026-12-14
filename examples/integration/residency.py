"""Matched, fresh single-process trials with a shared local GPU lock."""

import argparse
import fcntl
from pathlib import Path
from statistics import median

from engine import core

from .benchmark import LONG, SMOKE, trial


def compare(root, windows, modes, repeats):
    root.mkdir()
    trials = []
    control = None
    with open("/tmp/aether-gpu-trials.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for i in range(repeats):
            shift = i % len(modes)
            for n in modes[shift:] + modes[:shift]:
                result, keys = trial(root / f"r{i}-f{n}", windows, 1, n)
                if control is None:
                    control = keys
                if keys != control:
                    raise ValueError("renderer differs from serial")
                trials.append(result)
                print(n, result["elapsed_s"], flush=True)
    summary = {}
    for n in modes:
        runs = [t for t in trials if t["flights"] == n]
        times = [t["elapsed_s"] for t in runs]
        setup = []
        for run in runs:
            values = [r.get("setup_s") for c in run["chunks"] for r in c["rows"]]
            if None not in values:
                setup.append(sum(values))
        summary[n] = {
            "median_s": median(times),
            "min_s": min(times),
            "max_s": max(times),
            "incoming_fps": runs[0]["incoming"] / median(times),
            "setup_sum_median_s": median(setup) if len(setup) == len(runs) else None,
            "speedup": summary[0]["median_s"] / median(times) if n else 1,
        }
    core.publish_json(
        root / "comparison.json",
        {
            "windows": windows,
            "trials": trials,
            "summary": summary,
            "matched_serial": True,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--long", action="store_true")
    parser.add_argument("--repeats", type=int, default=1, choices=range(1, 5))
    parser.add_argument("--max-flights", type=int, default=1, choices=(1, 2, 3))
    args = parser.parse_args()
    compare(
        args.output,
        LONG if args.long else SMOKE,
        tuple(range(args.max_flights + 1)),
        args.repeats,
    )
