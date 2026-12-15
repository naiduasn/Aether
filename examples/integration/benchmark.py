"""Compare verified Last Drop ranges on one Mac. Run from the checkout root."""

import argparse
import itertools
import json
import platform
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from statistics import median

from engine import core

from . import recovery
from .excerpt import schedule
from .gpu import scenes

SMOKE = ((430, 434), (1014, 1018))
LONG = ((420, 468), (1004, 1052))
COUNTS = (1, 2, 4)


def chunks(first, stop, count):
    if count not in (*COUNTS, 6, 8) or stop - first < count:
        raise ValueError("invalid chunk count or range")
    edges = [first + (stop - first) * i // count for i in range(count + 1)]
    return list(itertools.pairwise(edges))


def machine(root):
    def sysctl(key):
        result = subprocess.run(
            ["sysctl", "-n", key], check=False, capture_output=True, text=True
        )
        return result.stdout.strip() if not result.returncode else None

    return {
        "chip": sysctl("machdep.cpu.brand_string"),
        "memory_bytes": sysctl("hw.memsize"),
        "pressure_level": sysctl("kern.memorystatus_vm_pressure_level"),
        "free_bytes": shutil.disk_usage(root).free,
        "python": platform.python_version(),
    }


def launch(folder, bounds, flights=0):
    folder.mkdir()
    cmd = [
        sys.executable,
        "-m",
        "examples.integration.gpu",
        folder / "cache",
        folder / "profile.json",
        "--flights", str(flights),
        "--range",
        *map(str, bounds),
    ]
    with (
        (folder / "stdout.jsonl").open("xb") as out,
        (folder / "stderr.log").open("xb") as err,
    ):
        return subprocess.Popen(cmd, stdout=out, stderr=err)


def window(root, ranges, flights=0):
    children = {}
    try:
        for bounds in ranges:
            folder = root / f"{bounds[0]}-{bounds[1]}"
            children[folder] = launch(folder, bounds, flights)
        while children:
            for folder, child in list(children.items()):
                code = child.poll()
                if code is not None:
                    del children[folder]
                    if code:
                        raise RuntimeError(f"exit {code}, see {folder / 'stderr.log'}")
            if children:
                time.sleep(0.01)
    finally:
        for child in children.values():
            child.terminate()
        for child in children.values():
            child.wait()


def ordered(reports, windows, count):
    rows = []
    expected = [bounds for span in windows for bounds in chunks(*span, count)]
    parts = recovery.plan()["parts"]
    for bounds, report in zip(expected, reports, strict=True):
        spec = report["spec"]
        if tuple(spec["range"]) != bounds or any(r["reused"] for r in report["rows"]):
            raise ValueError("wrong chunk or non-fresh output")
        shared = spec["shared"]
        if (
            shared["width"],
            shared["height"],
            shared["spp"],
            shared["seed"],
            spec["batch"],
        ) != (1920, 804, 2, 15, 1):
            raise ValueError("unexpected benchmark settings")
        schedule(parts, report["rows"], range(*bounds))
        rows.extend(report["rows"])

    return rows


def identities(rows):
    return [
        [
            r["frame"],
            r["provenance"]["part"],
            r["witness"],
            r["key"],
            r["pixels"],
            r["sha256"],
        ]
        for r in rows
    ]


def trial(root, windows, count, flights=0):
    root.mkdir()
    before = machine(root)
    groups = [chunks(*span, count) for span in windows]
    start = time.monotonic()
    for group in groups:
        window(root, group, flights)
    elapsed = time.monotonic() - start
    after = machine(root)
    reports = [
        json.loads((root / f"{a}-{b}" / "profile.json").read_bytes())
        for group in groups
        for a, b in group
    ]
    if any(r["flights"] != flights for r in reports):
        raise ValueError("unexpected renderer mode")
    rows = ordered(reports, windows, count)
    incoming = sum(b - a for a, b in windows)
    result = {
        "processes": count,
        "flights": flights,
        "before": before,
        "after": after,
        "elapsed_s": elapsed,
        "incoming": incoming,
        "witnesses": len(rows) - incoming,
        "incoming_fps": incoming / elapsed,
        "scenes": scenes(rows),
        "chunks": reports,
    }
    core.publish_json(root / "result.json", result)
    return result, identities(rows)


def compare(root, windows, repeats):
    root.mkdir()
    results = []
    control = None
    for i in range(repeats):
        shift = i % len(COUNTS)
        for count in COUNTS[shift:] + COUNTS[:shift]:
            result, keys = trial(root / f"trial-{i + 1}-p{count}", windows, count)
            if control is None:
                control = keys
            if keys != control:
                raise ValueError(
                    f"trial {i + 1}, {count} processes differs from serial"
                )
            results.append(result)
            print(count, result["elapsed_s"], result["incoming_fps"], flush=True)
    summary = {}
    serial = median(r["elapsed_s"] for r in results if r["processes"] == 1)
    for count in COUNTS:
        times = [r["elapsed_s"] for r in results if r["processes"] == count]
        summary[count] = {
            "median_s": median(times),
            "min_s": min(times),
            "max_s": max(times),
            "incoming_fps": results[0]["incoming"] / median(times),
            "speedup": serial / median(times),
        }
    core.publish_json(
        root / "comparison.json",
        {
            "windows": windows,
            "summary": summary,
            "trials": results,
            "matched_serial": True,
            "gpu_overlap_s": None,
            "gpu_utilization": None,
            "encoding_s": None,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--long", action="store_true")
    parser.add_argument("--repeats", type=int, choices=(1, 3), default=1)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, recovery.terminate)
    compare(args.output, LONG if args.long else SMOKE, args.repeats)


if __name__ == "__main__":
    main()
