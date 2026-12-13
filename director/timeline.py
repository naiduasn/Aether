"""Resolve Director cues without loading either media engine."""

import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory


if __package__:
    from .revision import stamp
else:  # Also support python director/timeline.py.
    from revision import stamp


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
    if not isinstance(obj, dict):
        raise ValueError("expected object")
    if obj.keys() != expected:
        raise ValueError(f"missing fields {sorted(expected - obj.keys())}, "
                         f"unexpected fields {sorted(obj.keys() - expected)}")


def unique_object(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError(f"{dict(items).get('id', 'timeline')}: duplicate key {key}")
        obj[key] = value
    return obj


def resolve(data, edit=None, *, source=None):
    if edit is not None and (not isinstance(edit, (tuple, list)) or len(edit) != 2
                             or not all(isinstance(item, str) for item in edit)):
        raise ValueError("expected an event ID and decimal-string seconds")
    required = {"schema_version", "project", "duration_seconds", "fps", "sample_rate_hz", "events"}
    if isinstance(data, dict) and "bindings" in data:
        required.add("bindings")
    version = data.get("schema_version") if isinstance(data, dict) else None
    if version == 2:
        required.update(("bindings", "checks"))
    fields(data, required)
    if not positive(version) or version not in (1, 2):
        raise ValueError("expected schema_version 1 or 2")
    if not isinstance(data["project"], str) or not data["project"].strip():
        raise ValueError("expected project name")
    fps = data["fps"]
    if not isinstance(fps, list) or len(fps) != 2 or not all(map(positive, fps)):
        raise ValueError("fps requires two positive integers")
    try:
        duration = seconds(data["duration_seconds"])
    except ValueError as error:
        raise ValueError(f"duration_seconds: {error}") from error
    clock = Clock(duration, Fraction(*fps), data["sample_rate_hz"])
    if not positive(clock.rate) or clock.duration <= 0 or not clock.samples:
        raise ValueError("expected positive duration_seconds, integer sample_rate_hz and nonempty audio")

    change = None
    anchors = {}
    cues = {}
    for group in ("events", "bindings"):
        rows = data.get(group, [])
        if not isinstance(rows, list):
            raise ValueError(f"expected array for {group}")
        for index, row in enumerate(rows):
            name = row.get("id") if isinstance(row, dict) else None
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
                raise ValueError(f"{group}[{index}].id invalid id {name!r}")
            if name in cues:
                raise ValueError(f"duplicate id {name}")
            try:
                if group == "events":
                    fields(row, {"id", "time_seconds"})
                    original = seconds(row["time_seconds"])
                    point = clock.position(original)
                    anchors[name] = original
                    if edit and edit[0] == name:
                        anchors[name] = seconds(edit[1])
                        point = clock.position(anchors[name])
                        change = {"event": name, "original_seconds": pair(original),
                                  "replacement_seconds": pair(anchors[name])}
                    cues[name] = {"kind": "event", "owner": "director", "points": [point]}
                else:
                    cues[name] = binding(row, anchors, clock, version)
            except ValueError as error:
                field = "time_seconds: " if group == "events" else ""
                raise ValueError(f"{name}: {field}{error}") from error
    if edit and edit[0] not in anchors:
        raise ValueError(f"unknown event {edit[0]}")
    for cue in cues.values():
        first, last = cue["points"][0], cue["points"][-1]
        # Intersect frame windows with [start, stop). A point occupies one frame.
        stop = (first["frame"] + 1 if len(cue["points"]) == 1
                else math.ceil(Fraction(*last["seconds"]) * clock.fps))
        cue["frame_range"] = [first["frame"], stop]
    warnings = validate(data["checks"], cues, clock) if version == 2 else []
    result = {
        "export_version": 1, "source_timeline": source, "source_version": version,
        "edit": change, "warnings": warnings, "project": data["project"],
        "duration_seconds": pair(clock.duration), "fps": pair(clock.fps),
        "sample_rate_hz": clock.rate, "frames": clock.frames,
        "samples_per_channel": clock.samples, "cues": cues,
    }
    if version == 2:
        result["checks"] = dict(data["checks"], grids=[
            dict(rule, step_seconds=pair(seconds(rule["step_seconds"])))
            for rule in data["checks"]["grids"]])
        stamp(result)
    return result


def binding(row, anchors, clock, version):
    linked = "event" in row
    field = "offsets_seconds" if linked else "times_seconds"
    required = {"id", "kind", field}
    if linked:
        required.add("event")
    if version == 2:
        required.add("owner")
    fields(row, required)
    kind = row["kind"]
    values = row[field]
    if kind not in ("point", "smoothstep", "linear", "span", "open_span"):
        raise ValueError(f"invalid kind {kind!r}")
    if not isinstance(values, list) or len(values) != (1 if kind == "point" else 2):
        raise ValueError(f"{field}: expected one point or two endpoints for {kind}")
    cue = {"kind": kind, "points": []}
    if version == 2:
        if row["owner"] not in ("aether", "resonance"):
            raise ValueError("owner must be aether or resonance")
        cue["owner"] = row["owner"]
    anchor = Fraction(0)
    if linked:
        event = row["event"]
        if not isinstance(event, str) or event not in anchors:
            raise ValueError(f"unknown event {event!r}")
        anchor = anchors[event]
        cue.update(event=event, offsets_seconds=[])
    for i, value in enumerate(values):
        try:
            t = seconds(value)
            point = clock.position(anchor, t, closing=i == 1)
            if i and Fraction(*cue["points"][0]["seconds"]) >= anchor + t:
                raise ValueError("expected increasing endpoints")
        except ValueError as error:
            raise ValueError(f"{field}[{i}]: {error}") from error
        cue["points"].append(point)
        if linked:
            cue["offsets_seconds"].append(pair(t))
    if kind == "linear" and cue.get("owner") == "resonance":
        first, last = cue["points"]
        if first["cue_sample"] >= last.get("cue_sample", clock.samples):
            raise ValueError(f"{field}: automation samples must increase")
    return cue


def decimal_time(pair_value):
    # Authored decimals and their sums always terminate in base ten.
    n, d = pair_value
    with localcontext() as context:
        context.prec = len(str(abs(n))) + d.bit_length()
        return format(Decimal(n) / d, "f")


def validate(checks, cues, clock):
    """Compare in authored order. Never sort away a crossing."""
    try:
        fields(checks, {"before", "joins", "phrases", "grids"})
    except ValueError as error:
        raise ValueError(f"checks: {error}") from error
    errors, warnings = [], []

    def reference(name, kinds):
        if not isinstance(name, str) or name not in cues:
            raise ValueError(f"unknown cue {name!r}")
        cue = cues[name]
        if cue.get("owner") != "resonance" or cue["kind"] not in kinds:
            raise ValueError(f"{name}: expected owner resonance and kind in {kinds}")
        return cue

    for group, rules in checks.items():
        if not isinstance(rules, list):
            raise ValueError(f"checks.{group}: expected array")
        for i, rule in enumerate(rules):
            field = f"checks.{group}[{i}]"
            try:
                if group == "grids":
                    check_grid(rule, reference, cues, clock, warnings)
                    continue
                if not isinstance(rule, list) or len(rule) != 2:
                    raise ValueError("expected two cue IDs")
                left, right = rule
                knots = ("point", "linear")
                phrase = group == "phrases"
                a = reference(left, ("span",) if phrase else knots)["points"][-1]
                b = reference(right, ("point",) if phrase else knots)["points"][0]
                end, start = Fraction(*a["seconds"]), Fraction(*b["seconds"])
                label = (f"{left}.end {decimal_time(a['seconds'])} s vs "
                         f"{right}.start {decimal_time(b['seconds'])} s")
                if phrase:
                    if end > start:
                        delta = pair(end - start)
                        warnings.append({"code": "phrase_overlap", "cue": left,
                                         "boundary": right, "overlap_seconds": delta,
                                         "message": f"{label}, overlap {decimal_time(delta)} s"})
                else:
                    x = a.get("cue_sample", clock.samples)
                    y = b["cue_sample"]
                    join = group == "joins"
                    ordered = end == start and x == y if join else end < start and x < y
                    if not ordered:
                        need = "shared knot" if join else "strictly increasing knots"
                        errors.append(f"{field}: {label}, samples {x} vs {y}, expected {need}")
            except ValueError as error:
                raise ValueError(f"{field}: {error}") from error
    if errors:
        raise ValueError("\n".join(errors + [w["message"] for w in warnings]))
    return warnings


def check_grid(rule, reference, cues, clock, warnings):
    fields(rule, {"start", "count", "step_seconds", "mute", "boundary"})
    name = rule["start"]
    grid = reference(name, ("point",))
    mute = reference(rule["mute"], ("open_span", "span"))
    boundary = reference(rule["boundary"], ("point",))
    limit = Fraction(*boundary["points"][0]["seconds"])
    lo, hi = (Fraction(*p["seconds"]) for p in mute["points"])
    try:
        step = seconds(rule["step_seconds"])
    except ValueError as error:
        raise ValueError(f"{name}.step_seconds: {error}") from error
    if step <= 0 or not positive(rule["count"]) or "ticks" in grid:
        raise ValueError(f"{name}: expected one grid with positive count and step_seconds")
    anchor = Fraction(0)
    if "event" in grid:
        anchor = Fraction(*cues[grid["event"]]["points"][0]["seconds"])
    offset = Fraction(*grid["points"][0]["seconds"]) - anchor
    grid["step_seconds"] = pair(step)
    grid["ticks"] = []
    for i in range(rule["count"]):
        try:
            tick = clock.position(anchor, offset + i * step)
        except ValueError as error:
            raise ValueError(f"{name}.ticks[{i}]: {error}") from error
        t = Fraction(*tick["seconds"])
        tick["muted"] = (lo < t if mute["kind"] == "open_span" else lo <= t) and t < hi
        grid["ticks"].append(tick)
        label = f"{name}.ticks[{i}] at {decimal_time(tick['seconds'])} s"
        if tick["muted"]:
            warnings.append({"code": "muted_tick", "cue": name, "tick": i, "mute": rule["mute"],
                             "message": f"{label} inside {rule['mute']}"})
        if t >= limit:
            warnings.append({"code": "late_tick", "cue": name, "tick": i,
                             "boundary": rule["boundary"],
                             "message": f"{label} at or beyond {rule['boundary']} "
                                        f"{decimal_time(pair(limit))} s"})


def export(result, directory):
    if result["source_version"] != 2:
        raise ValueError("--export requires schema_version 2 with owners and checks")
    if directory.exists():
        raise ValueError(f"choose a new export directory: {directory}")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory.parent) as stage:
        for track in ("aether", "resonance", "report"):
            selected = {name: cue for name, cue in result["cues"].items()
                        if track == "report" or cue["owner"] in ("director", track)}
            payload = dict(result, track=track, cues=selected)
            if track != "report":
                del payload["checks"]
            (Path(stage) / f"{track}.json").write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        with (Path(stage) / "cues.csv").open("w", encoding="utf-8", newline="") as stream:
            sheet = csv.writer(stream)
            sheet.writerow(("export_version", "owner", "id", "kind", "event", "position",
                            "seconds", "frame", "sample", "exclusive_end", "muted"))
            for name, cue in result["cues"].items():
                for key in ("points", "ticks"):
                    for i, point in enumerate(cue.get(key, [])):
                        sheet.writerow((result["export_version"], cue["owner"], name, cue["kind"],
                                        cue.get("event", ""), f"{key}[{i}]", decimal_time(point["seconds"]),
                                        point.get("frame", point.get("frame_end_exclusive")),
                                        point.get("cue_sample", point.get("sample_end_exclusive")),
                                        "frame_end_exclusive" in point, point.get("muted", "")))
        files = {p.name: sha256(p.read_bytes()).hexdigest() for p in Path(stage).iterdir()}
        manifest = dict(manifest_version=1, revision=result["revision"], files=files)
        (Path(stage) / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        Path(stage).rename(directory)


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


def show_warnings(result):
    for warning in result["warnings"]:
        print("WARNING", warning["message"], file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", type=Path)
    parser.add_argument("--set", nargs=2, metavar=("EVENT", "SECONDS"), help="edit in memory")
    parser.add_argument("--json", action="store_true", help="print exact positions as JSON")
    parser.add_argument("--export", type=Path, help="write handoff to a new directory")
    args = parser.parse_args()
    try:
        data = json.loads(args.timeline.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        result = resolve(data, args.set, source=args.timeline.name)
        if args.export:
            export(result, args.export)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    show_warnings(result)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        report(result)


if __name__ == "__main__":
    main()
