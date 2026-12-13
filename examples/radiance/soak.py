"""Repeat full-resolution Core frames in bounded temporary storage."""

import argparse
import os
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter

from .run import command


def soak(root, frames):
    print("frame,wall_s,gpu_s,load1", flush=True)
    for i in range(frames):
        frame = i % 48
        with tempfile.TemporaryDirectory(dir=root) as cache:
            cmd = command(root, 4096, 15, "scene.json", frame, frame + 1, cache)
            start = perf_counter()
            result = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                text=True,
                env=dict(os.environ, CORE_TIMING="1"),
            )
            elapsed = perf_counter() - start
            if result.returncode:
                raise RuntimeError(result.stderr)
            label, seconds = result.stderr.split()
            if label != "GPU" or not result.stdout:
                raise RuntimeError("missing timing or receipt")
            print(i, elapsed, float(seconds), os.getloadavg()[0], sep=",", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--frames", type=int, default=12)
    args = parser.parse_args()
    soak(args.root, args.frames)
