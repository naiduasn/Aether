"""Render selected absolute frame IDs and any outgoing handles through Core."""

import argparse
import gzip
import json
import math
import struct
import subprocess
import time
from pathlib import Path

from director.sync import read
from director.timeline import resolve
from director.verify import equal
from engine import core, linear
from examples.atmosphere.run import flight, noise
from examples.motion.profile import Motion

from .cache import scene
from .run import HERE, PIN, SOURCE, ranges

CAMERA = "838feb95c6a47356fe2536fe820b57529aadacfe0383fd4d84e760fd1406b271"
RETURN = """
    return col;
}
#define CORE_VOLUME
#define CORE_PARAMS Params
#define shadeVolume sampleFlight
"""


def camera():
    raw = (HERE / "proof/camera.json.gz").read_bytes()
    equal("tracked camera", CAMERA, core.digest(raw))
    data = json.loads(gzip.decompress(raw))
    equal("camera revision", PIN, data["revision"])
    return data


def pose(data, frame):
    # Cinema's binary floating origin. Narrow only after translating the eye and pole.
    tick = 2 * frame + 1
    eye = data["paths"]["camera"]["intervals"][tick][2]
    lens = data["camera_knots"][tick]
    focus = lens["focus_m"]
    cell = 2 ** math.floor(math.log2(focus))
    origin = [round(x / cell) * cell for x in eye]

    def local(point):
        return [x - o for x, o in zip(point, origin, strict=True)]

    # Exposure is a viewing choice. Motion reads generated shapes, not Cinema's drop.
    return struct.pack(
        "<16f",
        *local(eye),
        focus,
        *lens["forward"],
        1,
        *local([0, 6371000, 0]),
        data["projection"]["focal_widths"],
        0,
        0,
        0,
        (frame + 0.5) / 24,
    )


def render(output, frames, *, spp=4, batch=1, seed=15, scale=2, renderer_timeout=None, scheduler=None):
    core.integer(spp, 1, 64)
    core.integer(batch, 1, 2)
    core.integer(seed)
    core.integer(scale, 1, 2)
    cut = resolve(read(SOURCE), source=SOURCE.name)
    equal("revision", PIN, cut["revision"])
    plan = ranges(cut)
    frames = tuple(frames)
    for frame in frames:
        core.integer(frame, 0, cut["frames"] - 1)
    data = camera()
    model = Motion()
    volume = noise().tobytes()
    identity = subprocess.check_output(
        [core.HOST, "--identity"], timeout=renderer_timeout
    )
    kernel = core.KERNEL.read_bytes()
    w, h = 960 * scale, 402 * scale
    shared = {
        "picture": cut["input_sha256"]["aether"],
        "fps": cut["fps"],
        "width": w,
        "height": h,
        "channels": list(linear.RGB),
        "seed": seed,
        "spp": spp,
        "sampler": "philox4x32-10-v1",
        "shutter": "0",
        "host": core.digest(core.HOST.read_bytes()),
        "renderer": identity.decode().strip(),
        "os": subprocess.check_output(["sw_vers", "-buildVersion"], text=True).strip(),
        "driver": core.digest(Path(core.__file__).read_bytes()),
        "format": core.digest(Path(linear.__file__).read_bytes()),
        "adapter": core.digest(Path(__file__).read_bytes()),
        "volume": core.digest(volume),
    }
    sources = {}

    def requests():
        for frame in frames:
            params = pose(data, frame)
            for name, (first, stop, end) in plan.items():
                if not first <= frame < end:
                    continue
                start = time.monotonic()
                if name not in sources:
                    sources[name] = (flight(scene(name, model)) + RETURN).encode() + kernel
                source = sources[name]
                key = dict(
                    shared,
                    part=name,
                    frame=frame,
                    pose=core.digest(params),
                    shader=core.digest(source),
                )
                provenance = {
                    "revision": PIN,
                    "camera": CAMERA,
                    "batch": batch,
                    "part": name,
                    "frames": [first, stop],
                    "handle": [stop, end],
                }

                yield start, frame >= stop, (
                    output, key, provenance, identity,
                    (128, 128, len(params) // 4, len(source)),
                    (source, volume, params),
                )

    def serial():
        for start, outgoing, args in requests():
            yield start, outgoing, core.recover(
                *args, volume=True, renderer_timeout=renderer_timeout
            )

    rows = scheduler(requests(), identity, renderer_timeout) if scheduler else serial()
    witness = None
    try:
        for start, outgoing, row in rows:
            if outgoing:
                witness = row["pixels"]
            elif witness:
                equal(f"linear handle {row['frame']}", witness, row["pixels"])
                witness = None
            yield dict(row, seconds=time.monotonic() - start, witness=outgoing)
    finally:
        rows.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("frames", type=int, nargs="+")
    parser.add_argument("--spp", type=int, default=4)
    parser.add_argument("--batch", type=int, default=1)
    parser.add_argument("--seed", type=int, default=15)
    parser.add_argument(
        "--scale", type=int, default=2, help="1 for 960x402, 2 for 1920x804"
    )
    for row in render(**vars(parser.parse_args())):
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
