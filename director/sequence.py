"""Check or preview an ordered film of pinned Director projects."""

import argparse
from hashlib import sha256
from inspect import signature
from pathlib import Path
import subprocess
import sys
import time

from . import preview, sequence_clock, sequence_continuity
from .connected import Schedule, number
from .sequence_media import export, write_json
from .revision import canonical, digest
from .timeline import fields, positive


def source(root, path, settings):
    raw = path.read_bytes()
    project = preview._parse_project(raw)
    fps, rate = project["fps"], project.get("sample_rate", 48000)
    duration = number(project["duration_s"])
    if (not positive(fps) or not positive(rate) or rate % fps or rate >= 2**31 or
            (duration * fps).denominator != 1 or not 0 < duration * fps <= 10_000_001):
        raise ValueError(f"{path.name}: invalid source clock")
    # Newer camera adapters accept the projection and exposure at preflight.
    params = signature(preview.prepare).parameters
    opts = {k: settings[k] for k in ("aspect", "samples", "shutter") if k in params}
    pkg, result, warnings = preview.prepare(root, project, settings["width"], **opts)
    schedule = result["schedule"]
    if (schedule.get("fps", [fps, 1]) != [fps, 1] or schedule.get("sample_rate_hz", rate) != rate or
            schedule.get("frames", duration * fps) != duration * fps or
            schedule.get("samples_per_channel", duration * rate) != duration * rate):
        raise ValueError("source schedule disagrees with project")
    identity = dict(project_sha256=sha256(raw).hexdigest(), lock=result["lock"],
                    scene_sha256=sha256(preview.scene_source(result)[1].encode()).hexdigest(),
                    controls_sha256=digest(result["controls"]), plan_sha256=digest(result["sound"]),
                    schedule_sha256=digest(schedule))
    side = dict(project=project, result=result, pkg=pkg, lib=None if "cartoon" in project else preview.library(root))
    return side, dict(identity=identity, sha256=digest(identity), warnings=warnings)


def events(side, clip, step):
    schedule = side["result"]["schedule"]
    project = side["project"]
    if "events" not in schedule and project.get("cues"):
        schedule = dict(events=Schedule(dict(project, sample_rate=project.get("sample_rate", 48000)), {}).events)
    first, end = clip["first"], clip["end"]
    offset = clip["start"] - first
    mapped = {}
    for name, event in schedule.get("events", {}).items():
        if "frame" not in event:
            continue
        # The containing frame and nearest sample can fall on opposite sides of a trim.
        frame, sample = event["frame"], event["cue_sample"]
        in_picture = first <= frame < end
        in_audio = first * step <= sample < end * step
        if in_picture or in_audio:
            mapped[name] = dict(frame=frame + offset if in_picture else None,
                                sample=sample + offset * step if in_audio else None)
    return mapped


def prepare(root, path, settings, frames=None):
    raw = path.read_bytes()
    data = preview._parse_project(raw)
    fields(data, {"sequence", "clips"})
    clips = data["clips"]
    if type(data["sequence"]) is not int or data["sequence"] != 1 or not isinstance(clips, list) or not clips:
        raise ValueError("expected sequence 1 with a nonempty clips list")
    shots, records, trims, opened = {}, {}, [], {}
    base = path.parent.resolve()
    for i, c in enumerate(clips):
        fields(c, {"project", "id", "first", "end"} | ({"transition", "continuity"} if i else set()))
        ref = c["project"]
        if not isinstance(ref, str) or Path(ref).is_absolute() or ".." in Path(ref).parts:
            raise ValueError("expected a project relative to the sequence directory")
        file = (base / ref).resolve(strict=True)
        if not file.is_relative_to(base) or not file.is_file():
            raise ValueError("project outside sequence directory or not a file")
        side, record = source(root, file, settings)
        if opened.setdefault(file, record["sha256"]) != record["sha256"]:
            raise ValueError("reused project changed during preflight")
        p = side["project"]
        clock = p["fps"], p.get("sample_rate", 48000)
        if not i:
            fps, rate = clock
        if clock != (fps, rate):
            raise ValueError("all sources must share fps and sample rate")
        if not positive(c["end"]) or c["end"] > number(p["duration_s"]) * fps:
            raise ValueError("trim exceeds project")
        if not isinstance(c["id"], str) or c["id"] in shots:
            raise ValueError("expected a unique clip id")
        shots[c["id"]] = side
        records[c["id"]] = record
        trims.append({k: v for k, v in c.items() if k not in ("project", "continuity")})
    edit = sequence_clock.plan(trims, fps, rate)
    first, end = preview.frame_range(frames, edit["frames"], fps, rate)
    for i, c in enumerate(edit["clips"]):
        key = c["id"]
        c["shot_sha256"] = records[key]["sha256"]
        c["events"] = events(shots[key], c, rate // fps)
        if i:
            prev = edit["clips"][i - 1]
            c["continuity"] = sequence_continuity.validate(
                shots[prev["id"]], shots[key], clips[i]["continuity"],
                prev["end"] - c["transition"]["frames"], c["first"], fps)
    report = dict(sequence=1, sequence_sha256=sha256(raw).hexdigest(), shots=records,
                  edit=edit, settings=settings, frames=[first, end],
                  samples_range=[first * rate // fps, end * rate // fps])
    return shots, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("library", "sequence", "out"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--frames")
    parser.add_argument("--expect", type=Path)
    parser.add_argument("--cache", type=Path, help="local reusable score and source frame directory")
    parser.add_argument("--instruments", type=Path)
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--samples", type=int, default=2)
    parser.add_argument("--aspect", default="160:67")
    parser.add_argument("--shutter", type=float)
    parser.add_argument("--backend", help="cartoon picture backend: synthetic (default), godot or thorvg")
    a = parser.parse_args(argv)
    start = time.monotonic()
    try:
        aspect = tuple(map(int, a.aspect.split(":")))
        if (len(aspect) != 2 or min(aspect) < 1 or max(aspect) >= 2**32 or
                not 64 <= a.width <= 16384 or a.width % 2 or
                not 64 <= preview.frame_height(a.width, aspect) <= 16384 or
                not 1 <= a.samples <= 128 or a.shutter is not None and not 0 <= a.shutter <= 1):
            raise ValueError("invalid preview dimensions, samples or shutter")
        if a.check and a.expect:
            raise ValueError("--expect requires a scored export")
        expected = preview.load_project(a.expect) if a.expect else None
        settings = dict(width=a.width, height=preview.frame_height(a.width, aspect),
                        aspect=aspect, samples=a.samples, shutter=a.shutter)
        shots, report = prepare(a.library, a.sequence, settings, a.frames)
        if a.backend is not None:  # refuse a missing or unknown backend before writing anything
            from . import cartoon_backend
            if not any("cartoon" in shot["project"] for shot in shots.values()):
                raise ValueError("--backend applies to cartoon shots")
            cartoon_backend.identity(a.backend)
        if expected is not None and canonical(expected.get("plan")) != canonical(report):
            raise ValueError("expected receipt does not bind this sequence and its shots")
        for key, record in report["shots"].items():
            for warning in record["warnings"]:
                print(f"warning: {key}: {warning}", file=sys.stderr)
        out = a.out.absolute()
        out.mkdir(parents=True, exist_ok=False)
        write_json(out / "sequence.json", report)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError, RuntimeError, ImportError, IndexError) as exc:
        print(f"invalid: {exc}", file=sys.stderr)
        return 2
    if a.check:
        return 0
    try:
        receipt = export(shots, report, out, a.library, a.instruments, start, a.cache, a.backend)
        if expected is not None and canonical(expected) != canonical(receipt):
            raise ValueError("receipt differs from expected export")
        write_json(out / "receipt.json", receipt)
        print(out / "film.mp4")
        return 0
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
