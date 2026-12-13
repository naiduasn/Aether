"""Check a lossless review master against Director and a source interval ledger."""

import argparse
from fractions import Fraction
from hashlib import file_digest, sha256
import json
import re
from pathlib import Path
import subprocess

from .sync import load, read
from .timeline import Clock, fields, pair


def checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def equal(label, expected, observed):
    if expected != observed:
        raise ValueError(f"{label}: expected {expected}, observed {observed}")


def coverage(rows, total, revision, label):
    cursor = 0
    if not isinstance(rows, list):
        raise ValueError(f"{label}: expected interval array")
    for i, row in enumerate(rows):
        fields(row, {"start", "stop", "revision", "sha256"})
        name = f"{label}[{i}]"
        equal(f"{name} revision", revision, row["revision"])
        if not isinstance(row["sha256"], str) or not re.fullmatch("[0-9a-f]{64}", row["sha256"]):
            raise ValueError(f"{name}: invalid SHA-256")
        start, stop = row["start"], row["stop"]
        if type(start) is not int or type(stop) is not int or not 0 <= start < stop <= total:
            raise ValueError(f"{name}: invalid interval [{start},{stop})")
        equal(f"{name} start (gap, overlap or reorder)", cursor, start)
        cursor = stop
    equal(f"{label} end", total, cursor)


def probe(movie, clock, revision):
    result = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries",
        "format_tags=comment:stream=index,codec_type,codec_name,pix_fmt,time_base,avg_frame_rate,width,height,"
        "sample_rate,channels,start_pts,duration_ts:frame=stream_index,pts,duration,nb_samples",
        "-of", "json", str(movie)], check=True, capture_output=True)
    if result.stderr:
        raise ValueError(result.stderr.decode(errors="replace"))
    info = json.loads(result.stdout)
    equal("movie revision", revision, info["format"].get("tags", {}).get("comment"))
    streams = sorted(info["streams"], key=lambda s: s["codec_type"])
    equal("streams", ["audio", "video"], [s["codec_type"] for s in streams])
    audio, video = streams
    equal("video codec", "png", video["codec_name"])
    equal("pixel format", "rgb24", video["pix_fmt"])
    equal("audio codec", "pcm_s16le", audio["codec_name"])
    equal("fps", clock.fps, Fraction(video["avg_frame_rate"]))
    equal("sample rate", clock.rate, int(audio["sample_rate"]))
    for stream, rate, total in ((video, clock.fps, clock.frames),
                                (audio, clock.rate, clock.samples)):
        unit = stream["codec_type"]
        tick = Fraction(stream["time_base"])
        equal(f"{unit} start", 0, stream["start_pts"])
        equal(f"{unit} duration", clock.duration, tick * stream["duration_ts"])
        cursor = 0
        for frame in info["frames"]:
            if frame["stream_index"] != stream["index"]:
                continue
            size = frame["nb_samples"] if unit == "audio" else 1
            if size <= 0:
                raise ValueError(f"{unit} empty interval at {cursor}")
            equal(f"{unit} PTS at {cursor}", cursor, frame["pts"] * tick * rate)
            equal(f"{unit} length at {cursor}", size, frame["duration"] * tick * rate)
            cursor += size
        equal(f"{unit} decoded end", total, cursor)
    return [video["width"], video["height"]], audio["channels"]


def decode(movie, rows, picture, stride, observe):
    options = (["-map", "0:v", "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo"]
               if picture else ["-map", "0:a", "-c:a", "pcm_s16le", "-f", "s16le"])
    command = ["ffmpeg", "-v", "error", "-xerror", "-i", str(movie), *options, "-"]
    mismatches = []
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        try:
            for row in rows:
                digest = sha256()
                start = row["start"]
                while start < row["stop"]:
                    count = min(1 if picture else 8192, row["stop"] - start)
                    block = process.stdout.read(count * stride)
                    equal(f"decoded bytes at {start}", count * stride, len(block))
                    digest.update(block)
                    if observe:
                        observe(start, block)
                    start += count
                label = "frame" if picture else "sample"
                if digest.hexdigest() != row["sha256"]:
                    mismatches.append(dict(unit=label, start=row["start"], stop=start,
                                           expected=row["sha256"], observed=digest.hexdigest()))
            equal("trailing decoded bytes", b"", process.stdout.read(1))
            if process.wait():
                raise ValueError("media decode failed")
        finally:
            if process.poll() is None:
                process.kill()
    return mismatches


def verify(directory, movie, ledger, expected_revision, review=False, pulse=False):
    cut, _ = load(directory, review, expected_revision)
    revision = cut["revision"]
    clock = Clock(Fraction(*cut["duration_seconds"]), Fraction(*cut["fps"]), cut["sample_rate_hz"])
    equal("whole video frames", clock.frames, clock.duration * clock.fps)
    equal("whole samples", clock.samples, clock.duration * clock.rate)
    equal("export frames", clock.frames, cut["frames"])
    equal("export samples", clock.samples, cut["samples_per_channel"])
    source = read(ledger)
    fields(source, {"ledger_version", "size", "channels", "frames", "samples"})
    equal("ledger version", 1, source["ledger_version"])
    coverage(source["frames"], clock.frames, revision, "frames")
    coverage(source["samples"], clock.samples, revision, "samples")
    movie = movie.resolve(strict=True)
    before = checksum(movie)
    size, channels = probe(movie, clock, revision)
    equal("picture dimensions", source["size"], size)
    equal("channels", source["channels"], channels)
    stride = size[0] * size[1] * 3
    markers = None
    if pulse:
        from .markers import Pulse
        markers = Pulse(cut, channels)
    errors = decode(movie, source["frames"], True, stride, markers.picture if markers else None)
    errors.extend(decode(movie, source["samples"], False, channels * 2,
                         markers.audio if markers else None))
    equal("movie changed during verification", before, checksum(movie))
    observations = markers.report() if markers else []
    return dict(verification_version=1, project=cut["project"], revision=revision,
                movie_sha256=before, duration_seconds=pair(clock.duration), fps=pair(clock.fps),
                sample_rate_hz=clock.rate, channels=channels, frames=clock.frames,
                samples_per_channel=clock.samples, source_intervals=source,
                hash_mismatches=errors,
                warnings=cut["warnings"], cue_profile="pulse" if pulse else None,
                observations=observations, passed=not errors and all(row["passed"] for row in observations))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("handoff", "movie", "ledger"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--expected-revision", required=True)
    parser.add_argument("--review", action="store_true", help="acknowledge pinned export warnings")
    parser.add_argument("--pulse", action="store_true", help="also measure Pulse fixture markers")
    args = parser.parse_args()
    try:
        result = verify(args.handoff, args.movie, args.ledger, args.expected_revision,
                        args.review, args.pulse)
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, RecursionError,
            subprocess.CalledProcessError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
