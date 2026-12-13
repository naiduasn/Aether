"""Repeat full-resolution Core frames in bounded temporary storage."""

import argparse
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter

from .run import command


def soak(root, frames=None, seconds=None):
    if frames is None and seconds is None:
        frames = 12
    if (frames is not None and seconds is not None) or (frames or seconds or 0) <= 0:
        raise ValueError("choose one positive frame count or duration")
    print("iteration,frame,wall_s,gpu_s,load1,elapsed_s", flush=True)
    i = 0
    total = 0
    origin = perf_counter()
    # Count only time inside Core invocations towards the requested minimum.
    while i < frames if frames is not None else total < seconds:
        frame = i % 48
        with tempfile.TemporaryDirectory(dir=root) as cache:
            cmd = command(root, 4096, 15, "scene.json", frame, frame + 1, cache)
            start = perf_counter()
            result = subprocess.run(
                cmd,
                check=True,
                capture_output=True,
                text=True,
                env=dict(os.environ, CORE_TIMING="1"),
            )
            elapsed = perf_counter() - start
            label, value = result.stderr.split()
            gpu = float(value)
            row = json.loads(result.stdout)
            if (
                label != "GPU"
                or not math.isfinite(gpu)
                or gpu <= 0
                or row["frame"] != frame
                or row["reused"]
            ):
                raise RuntimeError("bad timing or receipt")
            total += elapsed
            print(
                i,
                frame,
                elapsed,
                gpu,
                os.getloadavg()[0],
                perf_counter() - origin,
                sep=",",
                flush=True,
            )
            i += 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    limit = parser.add_mutually_exclusive_group()
    limit.add_argument("--frames", type=int)
    limit.add_argument("--seconds", type=int)
    args = parser.parse_args()
    soak(args.root, args.frames, args.seconds)
