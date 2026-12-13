"""Canonical identities for resolved Director handoffs (standard library only)."""

from fractions import Fraction
from hashlib import sha256
import json


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def digest(value):
    return sha256(canonical(value)).hexdigest()


def normalized_paths(paths):
    def time(value):
        t = Fraction(value)
        return [t.numerator, t.denominator]

    return {name: dict(path, intervals=[[time(a), time(b), start, end]
                                       for a, b, start, end in path["intervals"]])
            for name, path in paths.items()}


def inputs(data, track):
    """Select only what the fixture consumer reads, including its clock domain."""
    result = dict(input_version=1, track=track, project=data["project"],
                  duration_seconds=data["duration_seconds"])
    motion = data.get("motion")
    if track == "motion":
        return dict(result, timeline_sha256=motion["timeline_sha256"],
                    fps=data["fps"], sample_rate_hz=data["sample_rate_hz"],
                    paths=normalized_paths(motion["paths"]), passes=motion["passes"])

    picture = track == "aether"
    if picture:
        result.update(fps=data["fps"], frames=data["frames"])
        ignored = {"cue_sample", "sample_end_exclusive"}
    else:
        result.update(sample_rate_hz=data["sample_rate_hz"],
                      samples_per_channel=data["samples_per_channel"])
        ignored = {"frame", "frame_end_exclusive", "frame_range"}

    def select(obj):
        if isinstance(obj, list):
            return [select(item) for item in obj]
        if isinstance(obj, dict):
            return {k: select(v) for k, v in obj.items() if k not in ignored}
        return obj

    # IDs are authored strings. Never filter them as if they were position fields.
    result["cues"] = {name: select(cue) for name, cue in data["cues"].items()
                      if cue["owner"] == track}
    if motion:
        paths = normalized_paths(motion["paths"])
        excluded = "listener" if picture else "camera"
        result["paths"] = {k: v for k, v in paths.items() if k != excluded}
        result["lightning"] = select(motion["lightning"])
        if not picture:
            result.update(delay_seconds=motion["delay_seconds"],
                          arrival_sample=motion["arrival_sample"])
    return result


def stamp(data):
    full = {key: data[key] for key in ("source_version", "project", "duration_seconds",
                                       "fps", "sample_rate_hz", "cues", "checks")}
    tracks = ["aether", "resonance"]
    if "motion" in data:
        motion = data["motion"]
        full["motion"] = {key: motion[key] for key in
                          ("motion_version", "illustrative", "passes", "lightning",
                           "delay_seconds", "arrival_sample")}
        full["motion"]["paths"] = normalized_paths(motion["paths"])
        tracks.append("motion")
    data["revision"] = digest(full)
    data["input_sha256"] = {track: digest(inputs(data, track)) for track in tracks}
