"""Compare fresh Last Drop modes or render the full picture with a verified winner."""

import argparse
import fcntl
import json
import signal
import time
from pathlib import Path
from statistics import median

from engine import core

from . import benchmark, excerpt, recovery

# Rotate by two so each mode runs once in each third of a round.
MODES = {
    "p1": (1, 0),
    "p2": (2, 0),
    "p4": (4, 0),
    "f1": (1, 1),
    "f2": (1, 2),
    "f3": (1, 3),
}


SCALE = {f"p{n}": (n, 0) for n in (1, 4, 6, 8)}


def compare(root, scale=False):
    root.mkdir()
    trials = []
    control = None
    settings = SCALE if scale else MODES
    modes = list(settings)
    for i in range(3):
        # Keep a fresh serial control before each rotated set of parallel trials.
        if scale:
            order = modes[:1] + modes[1 + i :] + modes[1 : 1 + i]
        else:
            order = modes[2 * i :] + modes[: 2 * i]
        for mode in order:
            result, identities = benchmark.trial(
                root / f"trial-{len(trials) + 1:02d}-{mode}",
                benchmark.LONG,
                *settings[mode],
            )
            if control is None:
                control = identities
            if identities != control:
                raise ValueError(f"{mode} differs from serial")
            trials.append(dict(result, mode=mode))
            print(mode, result["elapsed_s"], flush=True)
    summary = {}
    for mode in modes:
        times = [t["elapsed_s"] for t in trials if t["mode"] == mode]
        summary[mode] = {
            "min_s": min(times),
            "max_s": max(times),
            "median_s": median(times),
            "incoming_fps": trials[0]["incoming"] / median(times),
            "speedup": summary["p1"]["median_s"] / median(times) if summary else 1,
        }
    core.publish_json(
        root / "comparison.json",
        {
            "windows": benchmark.LONG,
            "trials": trials,
            "summary": summary,
            "matched_serial": True,
            "encoding_s": None,
            "gpu_overlap_s": None,
            "gpu_utilization": None,
        },
    )


def film(root, report, processes=4):
    raw = report.read_bytes()
    data = json.loads(raw)
    match = next(
        (
            modes
            for modes in (MODES, SCALE)
            if set(data["summary"]) == set(modes)
            and len(data["trials"]) == 3 * len(modes)
        ),
        None,
    )
    if data["matched_serial"] is not True or match is None:
        raise ValueError("require completed long or scaling comparison")
    mode = f"p{processes}"
    if processes not in (4, 8) or mode not in match:
        raise ValueError(f"comparison did not verify {processes} processes for a film")
    job = recovery.plan()
    spec = recovery.manifest(job, 2, 15, 1)
    spec["shared"]["renderer"] = recovery.Timeouts(300, 0).identity("film")
    if data["trials"][0]["chunks"][0]["spec"]["shared"] != spec["shared"]:
        raise ValueError("renderer or render inputs differ from comparison")
    result, identities = benchmark.trial(root, [job["range"]], *match[mode])
    reference = [r for c in data["trials"][0]["chunks"] for r in c["rows"]]
    subset = [
        row for row in identities if any(a <= row[0] < b for a, b in benchmark.LONG)
    ]
    if subset != benchmark.identities(reference):
        raise ValueError("film differs from serial comparison")
    start = time.monotonic()
    rows, paths, common, shaders = [], {}, {}, {}
    for chunk in result["chunks"]:
        a, b = chunk["spec"]["range"]
        cache = root / f"{a}-{b}" / "cache"
        if chunk["spec"]["shared"] != spec["shared"]:
            raise ValueError("changed film inputs")
        recovery.run(cache, recovery.plan([a, b]), 2, 15, 1, 0, True)
        group = [
            json.loads(line)
            for line in (cache / "ready.jsonl").read_bytes().splitlines()
        ]
        if benchmark.identities(group) != benchmark.identities(chunk["rows"]):
            raise ValueError("changed film log")
        paths.update(excerpt.audit(cache, group, range(a, b), 2, 15, common, shaders))
        rows.extend(group)
    excerpt.schedule(job["parts"], rows, range(*job["range"]))
    if shaders != spec["shaders"] or list(paths) != list(range(*job["range"])):
        raise ValueError("incomplete film")
    audit_s = time.monotonic() - start
    encoding_s = excerpt.export(paths, root / "movie.mp4")
    spec["benchmark"] = {
        "mode": mode,
        "comparison_sha256": core.digest(raw),
        "render_s": result["elapsed_s"],
        "audit_s": audit_s,
        "encoding_s": encoding_s,
    }
    core.publish_json(root / "render.json", spec)
    core.publish(
        root / "ready.jsonl",
        lambda f: f.writelines(core.encode(r) + b"\n" for r in rows),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--film-from", type=Path)
    action.add_argument("--scale", action="store_true")
    parser.add_argument("--processes", type=int, choices=(4, 8))
    args = parser.parse_args()
    if args.processes is not None and args.film_from is None:
        parser.error("--processes requires --film-from")
    signal.signal(signal.SIGTERM, recovery.terminate)
    with open("/tmp/aether-gpu-trials.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.film_from:
            film(args.output, args.film_from, args.processes or 4)
        else:
            compare(args.output, args.scale)


if __name__ == "__main__":
    main()
