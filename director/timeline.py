"""Resolve Director cues without loading either media engine."""

import argparse
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
import json
import math
from pathlib import Path
import re


def seconds(value):
    if not isinstance(value, str) or not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value):
        raise ValueError(f"expected decimal-string seconds, got {value!r}")
    return Fraction(value)


def pair(value):
    return [value.numerator, value.denominator]


def positive(value):
    return type(value) is int and value > 0


@dataclass(frozen=True)
class Clock:
    duration: Fraction
    fps: Fraction
    rate: int

    @property
    def frames(self):
        return math.ceil(self.duration * self.fps)

    @property
    def samples(self):
        return round(self.duration * self.rate)

    def position(self, anchor, offset=Fraction(0), *, closing=False):
        time = anchor + offset
        if closing and time == self.duration:
            # Use project counts even for a partial frame or separately rounded delay.
            return {"seconds": pair(time), "frame_end_exclusive": self.frames,
                    "sample_end_exclusive": self.samples}
        # Resonance adds an integer delay to the cue, even on half-sample ties.
        sample = round(anchor * self.rate) + round(offset * self.rate)
        if not 0 <= time < self.duration or not 0 <= sample < self.samples:
            raise ValueError(f"{time} seconds or sample {sample} outside project")
        return {"seconds": pair(time), "frame": math.floor(time * self.fps),
                "cue_sample": sample}


def fields(obj, expected):
    if not isinstance(obj, dict) or obj.keys() != expected:
        raise ValueError(f"expected fields {sorted(expected)}")


def unique_object(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError(f"duplicate key {key}")
        obj[key] = value
    return obj


def resolve(data, edit=None):
    if edit is not None and (not isinstance(edit, (tuple, list)) or len(edit) != 2
                             or not all(isinstance(item, str) for item in edit)):
        raise ValueError("expected an event ID and decimal-string seconds")
    required = {"schema_version", "project", "duration_seconds", "fps", "sample_rate_hz", "events"}
    if isinstance(data, dict) and "bindings" in data:
        required.add("bindings")
    fields(data, required)
    if not positive(data["schema_version"]) or data["schema_version"] != 1:
        raise ValueError("expected schema_version 1")
    if not isinstance(data["project"], str) or not data["project"].strip():
        raise ValueError("expected project name")
    fps = data["fps"]
    if not isinstance(fps, list) or len(fps) != 2 or not all(map(positive, fps)):
        raise ValueError("fps requires two positive integers")
    clock = Clock(seconds(data["duration_seconds"]), Fraction(*fps), data["sample_rate_hz"])
    if not positive(clock.rate) or clock.duration <= 0 or not clock.samples:
        raise ValueError("expected positive duration, integer sample rate and nonempty audio")

    anchors = {}
    cues = {}
    for group in ("events", "bindings"):
        rows = data.get(group, [])
        if not isinstance(rows, list):
            raise ValueError(f"expected array for {group}")
        for row in rows:
            name = row.get("id") if isinstance(row, dict) else None
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
                raise ValueError(f"invalid id {name!r}")
            if name in cues:
                raise ValueError(f"duplicate id {name}")
            try:
                if group == "events":
                    fields(row, {"id", "time_seconds"})
                    value = edit[1] if edit and edit[0] == name else row["time_seconds"]
                    anchors[name] = seconds(value)
                    cues[name] = {"kind": "event", "points": [clock.position(anchors[name])]}
                else:
                    cues[name] = binding(row, anchors, clock)
            except ValueError as error:
                raise ValueError(f"{name}: {error}") from error
    if edit and edit[0] not in anchors:
        raise ValueError(f"unknown event {edit[0]}")
    return {"project": data["project"], "duration_seconds": pair(clock.duration),
            "fps": pair(clock.fps), "sample_rate_hz": clock.rate,
            "frames": clock.frames, "samples_per_channel": clock.samples, "cues": cues}


def binding(row, anchors, clock):
    linked = "event" in row
    fields(row, {"id", "kind"} | ({"event", "offsets_seconds"} if linked else {"times_seconds"}))
    kind = row["kind"]
    values = row["offsets_seconds" if linked else "times_seconds"]
    if kind not in ("point", "smoothstep", "linear", "span", "open_span") or not isinstance(values, list):
        raise ValueError("invalid kind or time array")
    if len(values) != (1 if kind == "point" else 2):
        raise ValueError("expected one point or two endpoints")
    times = list(map(seconds, values))
    if len(times) == 2 and times[0] >= times[1]:
        raise ValueError("expected increasing endpoints")
    cue = {"kind": kind}
    anchor = Fraction(0)
    if linked:
        event = row["event"]
        if not isinstance(event, str) or event not in anchors:
            raise ValueError(f"unknown event {event!r}")
        anchor = anchors[event]
        cue.update(event=event, offsets_seconds=list(map(pair, times)))
    cue["points"] = [clock.position(anchor, t, closing=i == 1) for i, t in enumerate(times)]
    return cue


def decimal_time(pair_value):
    # Authored decimals and their sums always terminate in base ten.
    n, d = pair_value
    with localcontext() as context:
        context.prec = len(str(abs(n))) + d.bit_length()
        return format(Decimal(n) / d, "f")


def report(result):
    num, den = result["fps"]
    print(f"{result['project']}  {decimal_time(result['duration_seconds'])} s  "
          f"{num}/{den} fps  {result['frames']} frames  {result['sample_rate_hz']} Hz  "
          f"{result['samples_per_channel']} samples/channel")
    print(f"{'ID':28} {'Kind':11} {'Source':24} {'Seconds':>12} {'Frame':>8} {'Sample':>12}")
    for name, cue in result["cues"].items():
        for i, point in enumerate(cue["points"]):
            source = "authored" if cue["kind"] == "event" else "fixed"
            if "event" in cue:
                offset = decimal_time(cue["offsets_seconds"][i])
                source = f"{cue['event']} {offset if offset.startswith('-') else '+' + offset}"
            if "frame_end_exclusive" in point:
                indices = (f"{point['frame_end_exclusive']:8} {point['sample_end_exclusive']:12}"
                           "  (exclusive end)")
            else:
                indices = f"{point['frame']:8} {point['cue_sample']:12}"
            print(f"{name:28} {cue['kind']:11} {source:24} "
                  f"{decimal_time(point['seconds']):>12} {indices}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", type=Path)
    parser.add_argument("--set", nargs=2, metavar=("EVENT", "SECONDS"), help="edit in memory")
    parser.add_argument("--json", action="store_true", help="print exact positions as JSON")
    args = parser.parse_args()
    try:
        data = json.loads(args.timeline.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        result = resolve(data, args.set)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        report(result)


if __name__ == "__main__":
    main()
