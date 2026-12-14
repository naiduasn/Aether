"""Render the provisional Director cut. Raw tails are witnesses only."""

import json
from pathlib import Path

from examples.motion.profile import Motion

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "director/lastdrop.json"
PIN = "6bcaaee8faaef87dbf7d4a2e5ef33c1eca60aaa7ca0e1f1ae3c8e78cfbbbd356"
SIZE = 960 * 402 * 4
PARTS = ("motion", "world", "atmosphere")


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def ranges(cut):
    if (
        cut["project"] != "lastdrop"
        or cut["duration_seconds"] != [60, 1]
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
    if any(
        not stop < end <= result[next_part][1]
        for (_, stop, end), next_part in zip(
            list(result.values())[:-1], PARTS[1:], strict=True
        )
    ):
        raise ValueError("missing or overlong handle")
    if cursor != cut["frames"]:
        raise ValueError("incomplete coverage")
    return result
