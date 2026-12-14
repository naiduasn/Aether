"""Render the provisional Director cut. Raw tails are witnesses only."""

import json
import subprocess
import time
from pathlib import Path

from director.sync import load, read
from director.timeline import export, resolve
from director.verify import checksum
from examples.atmosphere.run import prepare
from examples.lastdrop.run import build
from examples.motion import trajectory
from examples.motion.profile import Motion
from examples.motion.run import source
from examples.world.run import shader

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "director/lastdrop.json"
PIN = "ca29576d3964f1194a224bb335755046fee999e616ea5625166eea8414c9d89f"
SIZE = 960 * 402 * 4
PARTS = ("motion", "world", "atmosphere")


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def ranges(cut):
    if (
        cut["revision"] != PIN
        or cut["fps"] != [24, 1]
        or cut["frames"] != 1440
        or cut["sample_rate_hz"] != 48000
        or cut["samples_per_channel"] != 2880000
    ):
        raise ValueError("stale revision or clock")
    cues = cut["cues"]
    for name, marker in Motion().markers()["markers"].items():
        p = cues[name]["points"][0]
        if (p["frame"], p["cue_sample"]) != (marker["frame"], marker["sample"]):
            raise ValueError(name)
    result = {}
    cursor = 0
    for name in PARTS:
        start, stop = cues[name]["frame_range"]
        tail, end = (
            cues[name + ".handle"]["frame_range"] if name != PARTS[-1] else (stop, stop)
        )
        if start != cursor or stop != tail or not start < stop <= end <= cut["frames"]:
            raise ValueError("invalid range " + name)
        result[name] = (start, stop, end)
        cursor = stop
    if cursor != cut["frames"]:
        raise ValueError("incomplete coverage")
    return result


def render(root):
    start = time.monotonic()
    root.mkdir(parents=True)
    export(resolve(read(SOURCE), source=SOURCE.name), root / "cut")
    cut, _ = load(root / "cut", False, PIN)
    plan = ranges(cut)
    model = Motion()
    trajectory.export(root, model)
    trajectory.read(root, model)
    exe = build(root, True)
    records = {}
    for name, (first, stop, end) in plan.items():
        tick = time.monotonic()
        extra = (
            source(model) if name == "motion" else shader() if name == "world" else ""
        )
        prepare(root, "#define REFLECTION_STEPS 600\n" + extra)
        path = root / (name + ".rgba")
        with path.open("xb") as f:
            subprocess.run(
                [
                    exe,
                    str(first),
                    str(end),
                    "1",
                    name + ".trace",
                    "--tracked" if name == "motion" else "--atmosphere",
                ],
                cwd=root,
                stdout=f,
                check=True,
            )
        records[name] = {
            "revision": PIN,
            "frames": [first, stop],
            "handle": [stop, end],
            "render_seconds": time.monotonic() - tick,
            "rgba_sha256": checksum(path),
            "trace_sha256": checksum(root / (name + ".trace")),
            "metal_sha256": checksum(root / "flight.metal"),
        }
        print(name, records[name], flush=True)
    save(
        root / "receipts.json", {"parts": records, "elapsed": time.monotonic() - start}
    )
