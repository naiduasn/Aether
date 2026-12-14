"""Render a Cinema range with a baked periodic volume and shared daylight."""

import argparse
import math
import subprocess
import time
from pathlib import Path

import numpy as np

from examples.lastdrop.run import build

HERE = Path(__file__).resolve().parent
SKY = (HERE / "../../engine/atmosphere.metal").read_text()
AXIS = np.array([-0.86, 0.33, 0.39])
AXIS /= np.linalg.norm(AXIS)
COS = float(np.float32(math.cos(math.radians(0.266))))
SUN = "float3(" + ",".join(map(str, AXIS)) + ")"


def noise():
    rng = np.random.default_rng(729)
    volume = np.zeros((128,) * 3)
    for n, weight in [(8, 1), (16, 0.54), (32, 0.32), (64, 0.18), (128, 0.10)]:
        v = rng.standard_normal((n,) * 3)
        i, u = np.divmod(np.arange(128) * n, 128)
        u = u / 128
        u = u * u * (3 - 2 * u)
        for _ in range(3):
            v = (
                v[i] * (1 - u[:, None, None]) + v[(i + 1) % n] * u[:, None, None]
            ).transpose(1, 2, 0)
        volume += weight * v
    return np.clip(128 + volume * 48, 0, 255).astype("uint8")


def prepare(root, extra=""):
    root.mkdir(parents=True, exist_ok=True)
    noise().tofile(root / "noise.bin")
    (root / "flight.metal").write_text(flight(extra) + (HERE / "preview.metal").read_text())


def flight(extra):
    """Shared source through air integration. Append a sample return and entry point."""
    source = f"""#include <metal_stdlib>
using namespace metal;
#define ATMOSPHERE
constant float3 sun = {SUN};
constant float diskCos = {COS}f;
{SKY}
float3 illuminate(float3 paint, float3 n, float3 up) {{
    float mu = dot(up,sun);
    float3 localSun = float3(sqrt(max(0.,1.-mu*mu)),mu,0);
    float3 sky = mix(clearSky(float3(0,1,0),localSun),
                     clearSky(normalize(float3(0,.23,1)),localSun),.6);
    return paint*(sky*(.6+.4*dot(n,up))+beam(0.,mu)*max(0.,dot(n,sun))/M_PI_F);
}}
"""
    return (
        source
        + (HERE / "../lastdrop/world.metal").read_text()
        + extra
        + (HERE / "flight.metal").read_text()
    )


def render(root, stride, first=960, end=1440, extra=""):
    start = time.monotonic()
    prepare(root, extra)
    exe = build(root, True)
    ready = time.monotonic()
    with subprocess.Popen(
        [exe, str(first), str(end), str(stride), "flight.trace", "--atmosphere"],
        cwd=root,
        stdout=subprocess.PIPE,
    ) as native:
        try:
            subprocess.run(
                [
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
                    f"24/{stride}",
                    "-i",
                    "-",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-threads",
                    "3",
                    "-preset",
                    "fast",
                    "-crf",
                    "21",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    root / "flight.mp4",
                ],
                stdin=native.stdout,
                check=True,
            )
        finally:
            native.stdout.close()
        if native.wait():
            raise RuntimeError("Metal render failed")
    print("setup", ready - start, "render + encode", time.monotonic() - ready)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--stride", type=int, choices=[1, 12, 24, 48], default=1)
    args = parser.parse_args()
    render(args.directory.resolve(), args.stride)
