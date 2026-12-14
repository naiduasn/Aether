"""Recoverable frame ranges. Run from the repository root with python -m engine.core."""

import argparse
import json
import math
import os
import struct
import subprocess
import tempfile
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from . import linear

HOST = Path("build/core")
KERNEL = Path("engine/core.metal")


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def integer(x, low=0, high=2**32 - 1):
    if type(x) is not int or not low <= x <= high:
        raise ValueError(f"expected integer in [{low}, {high}]")
    return x


def pair(value):
    n, d = value
    return Fraction(integer(n, -(2**63), 2**63 - 1), integer(d, 1, 2**63 - 1))


def clock(doc, name):
    if (
        not isinstance(doc, dict)
        or integer(doc["export_version"]) != 1
        or doc["track"] != "aether"
        or doc["warnings"] != []
    ):
        raise ValueError("need warning-free Director v1 picture handoff")
    fps = pair(doc["fps"])
    duration = pair(doc["duration_seconds"])
    integer(fps.numerator, 1)
    integer(fps.denominator, 1)
    if duration <= 0 or integer(doc["frames"], 1) != math.ceil(duration * fps):
        raise ValueError("inconsistent duration")
    cues = doc["cues"]
    cue = cues[name]
    event = cues[cue["event"]]
    if (cue["owner"], cue["kind"], event["owner"], event["kind"]) != (
        "aether",
        "smoothstep",
        "director",
        "event",
    ):
        raise ValueError("expected event-linked picture smoothstep")
    (origin,) = event["points"]
    at = pair(origin["seconds"])
    a, b = (pair(p["seconds"]) for p in cue["points"])
    if (
        not 0 <= at < duration
        or not 0 <= a < b <= duration
        or [at + pair(o) for o in cue["offsets_seconds"]] != [a, b]
        or cue["frame_range"] != [math.floor(a * fps), math.ceil(b * fps)]
    ):
        raise ValueError("inconsistent cue timing")
    return fps, a, b


def visual(frame, fps, shutter, a, b, cue):
    start = (frame + (1 - shutter) / 2) / fps
    end = start + shutter / fps
    # Outside the transition only its clamped value can affect a sample.
    if end <= a:
        return "before", (float(end) + 1, float(end) + 2)
    if start >= b:
        return "after", (-2.0, -1.0)
    return {
        "event": cue["event"],
        "offsets": cue["offsets_seconds"],
        "seconds": [str(a), str(b)],
    }, (float(a), float(b))


def snapshot(scene_path, doc, args):
    if not math.isfinite(args.camera) or abs(args.camera) > 3.4e38:
        raise ValueError("camera outside float32 range")
    scene_bytes = scene_path.read_bytes()
    scene = json.loads(scene_bytes)
    root = scene_path.parent
    shader = (root / scene["shader"]).read_bytes()
    kernel = KERNEL.read_bytes()
    texture = (root / scene["texture"]).read_bytes()
    buffer = (root / scene["buffer"]).read_bytes()
    tw, th = (integer(n, 1, 4096) for n in scene["texture_size"])
    texels = bytes(map(int, texture.split()))
    data = [float(v) for v in buffer.split()]
    integer(len(data), 1, 65536)
    if len(texels) != tw * th or not all(map(math.isfinite, data)):
        raise ValueError("invalid texture, buffer or camera")
    channels = linear.RGB
    if "segments" in scene:
        segments = scene["segments"]
        stop = 0
        for segment in segments:
            stop = integer(segment["end"], stop + 1, doc["frames"])
            integer(segment["bounces"], 1, 16)
        if stop != doc["frames"]:
            raise ValueError("segments must cover the timeline")
        channels = linear.GUIDED
        kernel = b"#define RADIANCE 1\n" + kernel + b"\n" + KERNEL.with_name("radiance.metal").read_bytes()
    source = kernel + b"\n" + shader
    identity = subprocess.check_output([HOST, "--identity"])
    key = {
        "scene": digest(scene_bytes),
        "channels": list(channels),
        "shader": digest(shader),
        "kernel": digest(kernel),
        "buffer": digest(buffer),
        "texture": digest(texture),
        "host": digest(HOST.read_bytes()),
        "driver": digest(Path(__file__).read_bytes()),
        "format": digest(Path(linear.__file__).read_bytes()),
        "renderer": identity.decode().strip(),
        "os": subprocess.check_output(["sw_vers", "-buildVersion"], text=True).strip(),
        "width": integer(args.width, 1, 4096),
        "height": integer(args.height, 1, 4096),
        "camera": args.camera,
        "seed": integer(args.seed),
        "spp": integer(args.spp, 1, 65536),
        "sampler": "philox4x32-10-v1",
        "shutter": str(args.shutter),
        "fps": doc["fps"],
    }
    payload = source + texels + struct.pack(f"<{len(data)}f", *data)
    return key, identity, (tw, th, len(data), len(source)), payload, scene["ramp"], scene.get("segments", [])


def publish(path, write, validate=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        tmp = Path(file.name)
        try:
            write(file)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            result = validate(tmp) if validate else None
            tmp.replace(path)
            return result
        finally:
            tmp.unlink(missing_ok=True)


def publish_json(path, data):
    publish(path, lambda file: file.write(encode(data)))


def publish_frame(path, pixels, w, h, channels=linear.RGB):
    def verify(tmp):
        decoded, checksum = linear.read(tmp, w, h, channels)
        if decoded != pixels:
            raise ValueError("linear round trip failed")
        return checksum

    return publish(path, lambda file: linear.write(file, pixels, w, h, channels), verify)


def cached(path, record, key, w, h):
    try:
        saved = json.loads(record.read_bytes())
        seal = saved.pop("seal")
        if seal != digest(encode(saved)) or encode(saved["key"]) != encode(key):
            return None
        pixels, checksum = linear.read(path, w, h, key["channels"])
        if saved["sha256"] == checksum and saved["pixels"] == digest(pixels):
            return saved
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        pass
    return None


def recover(output, inputs, provenance, identity, layout, payload, *, ramp=(0, 1), volume=False, renderer_timeout=None):
    """Commit one immutable frame, or verify its complete EXR before reuse."""
    request, finish = prepare(output, inputs, provenance, layout, payload, ramp=ramp)
    if request is None:
        return finish(None)
    command = [HOST, "--volume"] if volume else [HOST]
    result = subprocess.check_output(command, input=request, timeout=renderer_timeout)
    if not result.startswith(identity):
        raise ValueError("renderer changed during render")
    return finish(memoryview(result)[len(identity):])


def prepare(output, inputs, provenance, layout, payload, *, ramp=(0, 1)):
    """Return optional native request and a synchronous, ordered publication step."""
    request = None
    frame, w, h = inputs["frame"], inputs["width"], inputs["height"]
    folder = output / digest(encode(inputs))
    folder.mkdir(parents=True, exist_ok=True)
    path, record = folder / "linear.exr", folder / "frame.json"
    saved = cached(path, record, inputs, w, h)
    reused = saved is not None
    if not reused:
        fps = pair(inputs["fps"])
        header = struct.pack(
            "<12I4d2I",
            w, h, frame, inputs["seed"], inputs["spp"], provenance["batch"],
            fps.numerator, fps.denominator, *layout,
            float(Fraction(inputs["shutter"])), inputs.get("camera", 0), *ramp,
            len(inputs["channels"]), inputs.get("bounces", 0),
        )
        request = b"".join((header, *payload))

    def finish(pixels):
        nonlocal saved
        if not reused:
            if digest(HOST.read_bytes()) != inputs["host"]:
                raise ValueError("renderer changed during render")
            checksum = publish_frame(path, pixels, w, h, inputs["channels"])
            saved = {
                "key": inputs,
                "sha256": checksum,
                "pixels": digest(pixels),
                "created": provenance,
            }
            publish_json(record, dict(saved, seal=digest(encode(saved))))
        receipt = {
            "frame": frame,
            "key": folder.name,
            "reused": reused,
            "pixels": saved["pixels"],
            "sha256": saved["sha256"],
            "provenance": provenance,
        }
        publish_json(folder / (digest(encode(provenance)) + ".json"), receipt)
        return receipt

    return request, finish


def run(args):
    handoff = args.handoff.read_bytes()
    doc = json.loads(handoff)
    if not isinstance(doc, dict):
        raise TypeError("expected a handoff object")
    integer(args.batch, 1, 8)
    if not 0 <= args.start < args.end <= integer(doc["frames"]) or not 0 <= args.shutter <= 1:
        raise ValueError("invalid range or shutter")
    key, identity, layout, payload, name, segments = snapshot(args.scene, doc, args)
    fps, a, b = clock(doc, name)
    provenance = {
        "handoff": digest(handoff),
        "timeline": digest(args.timeline.read_bytes()),
        "project": doc["project"],
        "edit": doc["edit"],
        "mix": args.mix,
        "grade": args.grade,
        "batch": args.batch,
        "range": [args.start, args.end],
    }
    encode(provenance)
    for frame in range(args.start, args.end):
        state, ramp = visual(frame, fps, args.shutter, a, b, doc["cues"][name])
        limit = next((s["bounces"] for s in segments if frame < s["end"]), 0)
        inputs = dict(key, frame=frame, visual=state, bounces=limit)

        receipt = recover(args.output, inputs, provenance, identity, layout, (payload,), ramp=ramp)
        print(json.dumps(receipt), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("scene", "handoff", "timeline", "output"):
        p.add_argument(field, type=Path)
    p.add_argument("start", type=int)
    p.add_argument("end", type=int)
    for field, default in {"width": 640, "height": 288, "seed": 15, "spp": 64, "batch": 8}.items():
        p.add_argument("--" + field, type=int, default=default)
    p.add_argument("--shutter", type=Fraction, default=Fraction(1, 2))
    p.add_argument("--camera", type=float, default=0.0)
    p.add_argument("--mix", type=float, default=1.0)
    p.add_argument("--grade", default="neutral")
    try:
        run(p.parse_args())
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        OverflowError,
        struct.error,
        subprocess.CalledProcessError,
    ) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
