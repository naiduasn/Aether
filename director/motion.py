"""Validate illustrative Windward motion and publish a standalone handoff."""

import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from .revision import digest, stamp
from .timeline import Clock, export, fields, pair, resolve, seconds, show_warnings, unique_object


TOWERS = {"pass.tower.1": (8, "right"), "pass.tower.2": (11, "left"),
          "pass.tower.3": (14, "right")}
FRAME = "windward.demo.x-right.y-up.z-forward"


def timeline_stamp(result):
    # Only the Windward flight, observers and pass timings govern these paths.
    cues = {name: cue for name, cue in result["cues"].items()
            if name in TOWERS or name.startswith(("camera.", "glider."))}
    return digest(dict(project=result["project"], duration_seconds=result["duration_seconds"],
                       fps=result["fps"], sample_rate_hz=result["sample_rate_hz"], cues=cues))


def timestamp(value, field):
    try:
        return seconds(value)
    except ValueError as error:
        raise ValueError(f"{field}: {error}") from error


def validate_path(name, path, clock, grid):
    fields(path, {"frame_id", "unit", "intervals"})
    for key, expected in (("frame_id", FRAME), ("unit", "m")):
        if path[key] != expected:
            raise ValueError(f"{key}: expected {expected}, got {path[key]!r}")
    rows = path["intervals"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("intervals: expected nonempty array")
    knots = {}
    previous = Fraction(0)
    for i, row in enumerate(rows):
        try:
            if not isinstance(row, list) or len(row) != 4:
                raise ValueError("expected [start_seconds, end_seconds, from_xyz, to_xyz]")
            start = timestamp(row[0], "start_seconds")
            end = timestamp(row[1], "end_seconds")
            a, b = row[2:]
            if start != previous:
                raise ValueError(f"start_seconds: expected {previous}, got {start}")
            if not start < end <= clock.duration:
                raise ValueError(f"end_seconds: expected ({start}, {clock.duration}], got {end}")
            if grid is not None and end != grid[i]:
                raise ValueError(f"end_seconds: expected camera knot {grid[i]}, got {end}")
            for key, xyz in (("from_xyz", a), ("to_xyz", b)):
                if not isinstance(xyz, list) or len(xyz) != 3 or any(type(v) is not int for v in xyz):
                    raise ValueError(f"{key}: expected three integer metres")
            if i and knots[start] != a:
                raise ValueError(f"from_xyz at {start}: expected {knots[start]}, got {a}")
            if name in TOWERS:
                if a != b:
                    raise ValueError(f"expected stationary tower, got {a} to {b}")
            elif a[2] >= b[2]:
                raise ValueError(f"expected increasing z, got {a[2]} to {b[2]}")
            knots[start], knots[end] = a, b
            previous = end
        except ValueError as error:
            raise ValueError(f"intervals[{i}]: {error}") from error
    if previous != clock.duration:
        raise ValueError(f"intervals: expected coverage through {clock.duration}, got {previous}")
    return knots


def passes(paths, cues, clock):
    fields(paths, {"camera", "listener", *TOWERS})
    knots = {}
    grid = None
    for name in ("camera", "listener", *TOWERS):
        try:
            knots[name] = validate_path(name, paths[name], clock, grid)
        except ValueError as error:
            raise ValueError(f"paths.{name}.{error}") from error
        if grid is None:
            grid = list(knots[name])[1:]

    markers = {}
    for name, (expected_time, expected_side) in TOWERS.items():
        cue = cues.get(name, {})
        if cue.get("owner") != "resonance" or cue.get("kind") != "point" or "event" in cue:
            raise ValueError(f"{name}: expected fixed resonance point")
        point = cue["points"][0]
        if point != clock.position(Fraction(expected_time)):
            raise ValueError(f"{name}: expected {expected_time} seconds, got {point['seconds']}")
        x, _, z = knots[name][0]
        lateral = {}
        for observer in ("camera", "listener"):
            # Require an explicit abeam knot. Never synthesize an intersection.
            crossing = next((t for t, xyz in knots[observer].items() if xyz[2] == z), None)
            if crossing != expected_time:
                observed = "no knot" if crossing is None else f"{crossing} s"
                raise ValueError(f"{name}: {observer} at z={z} expected at {expected_time} s, got {observed}")
            dx = x - knots[observer][crossing][0]
            side = "right" if dx > 0 else "left" if dx < 0 else "center"
            if side != expected_side:
                raise ValueError(f"{name}: {observer} expected {expected_side}, got {side} (dx={dx})")
            lateral[observer] = dx
        markers[name] = dict(point, side=side, lateral_m=lateral)
    return markers


def handoff(result, raw, contract, delay_seconds):
    fields(contract, {"paths_sha256", "lightning_seconds"})
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    fields(data, {"motion_version", "timeline_sha256", "paths"})
    if type(data["motion_version"]) is not int or data["motion_version"] != 1:
        raise ValueError("expected motion_version 1")
    if result["project"] != "windward" or result["source_version"] != 2:
        raise ValueError("motion requires windward schema_version 2")
    clock = Clock(Fraction(*result["duration_seconds"]), Fraction(*result["fps"]),
                  result["sample_rate_hz"])
    markers = passes(data["paths"], result["cues"], clock)
    for key, expected, actual in (
        ("timeline_sha256", timeline_stamp(result), data["timeline_sha256"]),
        ("paths_sha256", contract["paths_sha256"], sha256(raw).hexdigest()),
    ):
        if expected != actual:
            raise ValueError(f"stale {key}: expected {expected}, got {actual}")
    try:
        flash = seconds(contract["lightning_seconds"])
        marker = clock.position(flash)
    except ValueError as error:
        raise ValueError(f"lightning_seconds: {error}") from error
    try:
        delay = seconds(delay_seconds)
        if delay < 0:
            raise ValueError("expected nonnegative acoustic delay")
        arrival = clock.position(flash, delay)
    except ValueError as error:
        raise ValueError(f"delay_seconds: {error}") from error
    return dict(data, illustrative=True, paths_sha256=contract["paths_sha256"],
                passes=markers, lightning=marker, delay_seconds=pair(delay),
                arrival_sample=arrival["cue_sample"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", type=Path)
    parser.add_argument("paths", type=Path)
    parser.add_argument("contract", type=Path)
    parser.add_argument("--delay-seconds", required=True)
    parser.add_argument("--set", nargs=2, metavar=("EVENT", "SECONDS"))
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    try:
        result = resolve(json.loads(args.timeline.read_text(encoding="utf-8"),
                                    object_pairs_hook=unique_object), args.set, source=args.timeline.name)
        contract = json.loads(args.contract.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        result["motion"] = handoff(result, args.paths.read_bytes(), contract, args.delay_seconds)
        stamp(result)
        if args.export:
            export(result, args.export)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    show_warnings(result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
