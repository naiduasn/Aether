"""Compare depth, contiguous reflection errors and bright points separately."""

import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

from examples.world.check import coverage, raw, require, shader


def check(root):
    coverage(root)
    probe = Path(__file__).resolve().parents[1] / "world/coverage.metal"
    frames = range(552, 601, 6)
    data = raw(
        root,
        shader("REFLECTION_PROBE") + "#define picture originalPicture\n",
        frames.start,
        frames.stop,
        probe.read_text(),
        frames.step,
    )
    rows = (
        np.frombuffer(data, "<f4")
        .reshape(len(frames), -1)[:, :96000]
        .reshape(-1, 100, 240, 4)
    )
    water = rows[..., 3] == 1
    ref = rows[..., 0]
    require(np.isfinite(rows).all() and ref.min() >= 0, "reference exhausted")
    hit = water & (ref < 120)
    print(water.sum(), "reflections", hit.sum(), "bank hits")
    require(hit.sum() > 10000, "empty reflection probe")
    for i, cap in enumerate((120, 600), 1):
        miss = hit & (rows[..., i] >= 120)
        errors = hit & (abs(rows[..., i] - ref) > 0.05 * ref)
        print(
            cap,
            "misses",
            miss.sum(),
            "depth >5%",
            errors.sum(),
            "horizontal adjacent misses",
            (miss[:, :, 1:] & miss[:, :, :-1]).sum(),
        )
        if cap == 600:
            require(errors.sum() < hit.sum() * 0.01, "inspect reflected bank")
    images = []
    for cap in (120, 600):
        code = shader(f"REFLECTION_STEPS {cap}")
        raw(root, code, 551, 552)
        start = time.monotonic()
        data = raw(root, code, 552, 601)
        print(cap, "seconds", time.monotonic() - start)
        rgb = np.frombuffer(data, np.uint8).reshape(-1, 402, 960, 4)[..., :3]
        bright = rgb[:, 201:, 640:].mean(axis=3) > 220
        print(
            "bright pixels / transitions",
            bright.sum(),
            (bright[1:] != bright[:-1]).sum(),
        )
        images.append(rgb)
    diff = np.abs(images[0].astype(int) - images[1]).max(axis=3)
    print(
        "changed >3", (diff > 3).sum(), "right bottom", (diff[:, 201:, 640:] > 3).sum()
    )
    i = (diff > 3).sum(axis=(1, 2)).argmax()
    print("comparison frame", 552 + i)
    Image.fromarray(np.vstack([a[i] for a in images])).save(root / "bank.png")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
