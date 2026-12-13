"""Uncompressed checks using the same host, grade and camera."""

import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from examples.atmosphere.run import prepare
from examples.lastdrop.run import build
from examples.motion.run import Motion, source
from examples.world.run import shader


def raw(root, extra, ranges):
    prepare(root, extra)
    exe = build(root, True)
    frames = {}
    for a, b in ranges:
        data = subprocess.check_output(
            [exe, str(a), str(b), "1", f"{a}.trace", "--atmosphere"], cwd=root
        )
        frames.update(
            zip(
                range(a, b),
                np.frombuffer(data, np.uint8).reshape(b - a, 402, 960, 4)[:, :, :, :3],
                strict=True,
            )
        )
    return frames


def check(root):
    m = Motion()
    shots = [(0, 1), (262, 265)]
    join = [(432, 456)]
    main = raw(root / "motion", source(m), shots + join)
    flat = raw(root / "control", source(m, True), shots)
    world = raw(root / "world", shader(), join)
    diff = lambda a, b: np.abs(a.astype(int) - b)
    seam = max(diff(main[i], world[i]).max() for i in world)
    print("World overlap max", seam)
    assert seam <= 1
    for f in range(262, 265):
        delta = diff(main[f], flat[f])
        # The control only disables bending in the opening second.
        # Count the ring outside the contact patch.
        y, x = np.ogrid[:402, :960]
        mask = ((x - 480) ** 2 + (y - 201) ** 2 > 20**2) & (
            (x - 480) ** 2 + (y - 201) ** 2 < 75**2
        )
        count = np.count_nonzero(delta[mask].max(axis=1) > 3)
        print(f, "changed pixels in impact annulus", count)
        assert (count == 0) == (f == 262)
    crop = np.s_[72:352, 340:620]
    print("bending mean absolute RGB", diff(main[0][crop], flat[0][crop]).mean())
    Image.fromarray(np.hstack([a[0][:, 270:690] for a in (flat, main)])).save(
        root / "optics.png"
    )
    Image.fromarray(
        np.vstack(
            [
                np.hstack([a[f][126:276, 405:555] for f in range(262, 265)])
                for a in (flat, main)
            ]
        )
    ).save(root / "impact.png")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
