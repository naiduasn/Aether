"""Verify the raw renderer receipts, overlap and clock before encoding once."""

import gzip
import json
import subprocess
import time
from hashlib import sha256

from director.sync import load
from director.verify import checksum, equal
from examples.lastdrop.check import compare, motion
from examples.motion import trajectory
from examples.motion.profile import Motion

from .run import PIN, SIZE, ranges, save


def camera(root, plan, revision):
    data = motion(root)
    for name, (first, _, end) in plan.items():
        compare(data, root / (name + ".trace"), first, end)
    # Cinema's historical drop drives the dolly. Never export it as the Foley source.
    del data["paths"]["drop"]
    del data["markers"]
    data.update(format="aether.camera.1", revision=revision)
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    (root / "camera.json.gz").write_bytes(gzip.compress(payload, mtime=0))


def verify(root, plan, records, revision=PIN):
    for name, (a, b, c) in plan.items():
        path = root / (name + ".rgba")
        record = records[name]
        equal("revision", revision, record["revision"])
        equal("frames", [a, b], record["frames"])
        equal("handle", [b, c], record["handle"])
        equal("bytes", (c - a) * SIZE, path.stat().st_size)
        equal("raw " + name, record["rgba_sha256"], checksum(path))
        equal(
            "trace " + name, record["trace_sha256"], checksum(root / (name + ".trace"))
        )
    overlaps(root, plan, records)


def overlaps(root, plan, records):
    tail = b""
    for name, (a, b, _) in plan.items():
        record = records[name]
        with (root / (name + ".rgba")).open("rb") as f:
            if tail != f.read(len(tail)):
                raise ValueError(f"raw handle mismatch at {a}")
            f.seek((b - a) * SIZE)
            tail = f.read()
        record["handle_sha256"] = sha256(tail).hexdigest() if tail else None


def encode(root, plan, cut):
    fps = "/".join(map(str, cut["fps"]))
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        "960x402",
        "-r",
        fps,
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "fast",
        "-crf",
        "17",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-metadata",
        "comment=" + cut["revision"],
        root / "flight.mp4",
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        with proc.stdin as stream:
            for name, (first, stop, _) in plan.items():
                with (root / (name + ".rgba")).open("rb") as f:
                    for index in range(first, stop):
                        frame = f.read(SIZE)
                        equal(f"frame {index}", SIZE, len(frame))
                        stream.write(frame)
        if proc.wait():
            raise RuntimeError("preview encoding failed")


def sound(cut):
    return {
        "format": "lastdrop.sound.1",
        "revision": cut["revision"],
        "provisional": True,
        "fps": cut["fps"],
        "sample_rate_hz": cut["sample_rate_hz"],
        "samples_per_channel": cut["samples_per_channel"],
        "orbital_audition": "Ascent",
        "thunder": {
            "source": "discharge",
            "visible_flash": False,
            "policy": "fixed editorial delay, add once to discharge",
            "delay_samples": 72000,
        },
        "cues": {
            key: [p["cue_sample"] for p in cue["points"]]
            for key, cue in cut["cues"].items()
            if cue["owner"] == "resonance"
            or key
            in (
                "discharge",
                "leaf.release",
                "drop.contact",
                "drop.impact",
                "ripple.first",
            )
        },
    }


def assemble(root, revision, records, elapsed_render, handoff=False):
    start = time.monotonic()
    cut, jobs = load(root / "cut", False, revision)
    plan = ranges(cut)
    verify(root, plan, records, revision)
    camera(root, plan, revision)
    trajectory.read(root, Motion())
    encode(root, plan, cut)
    elapsed = time.monotonic() - start
    report = {
        "format": "lastdrop.picture.2",
        "revision": cut["revision"],
        "frames": cut["frames"],
        "fps": cut["fps"],
        "consumed": jobs["aether"]["cues"],
        "parts": records,
        "prepare_and_render_seconds": elapsed_render,
        "assembly_seconds": elapsed,
        "flight_sha256": checksum(root / "flight.mp4"),
    }
    save(root / "picture.json", report)
    if handoff:
        info = sound(cut)
        info["sha256"] = {
            name: checksum(root / name)
            for name in (
                "flight.mp4",
                "camera.json.gz",
                "trajectory.json",
                "markers.json",
            )
        }
        save(root / "sound.json", info)
    print("render", elapsed_render, "assembly", elapsed)
