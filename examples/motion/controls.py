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


def footprint(frame, control, pose, strike_mm):
    """Project changed pixel centres back onto the stream in pole-relative mm."""
    changed = np.abs(frame.astype(int) - control).max(axis=2) > 3
    y, x = np.nonzero(changed)
    r2 = (x - 480) ** 2 + (y - 201) ** 2
    annulus = np.count_nonzero((20**2 < r2) & (r2 < 75**2))
    eye = 1000 * (pose[4:7] - pose[12:15])
    forward = pose[8:11]
    right = np.cross([0, 1, 0], forward)
    right /= np.linalg.norm(right)
    up = np.cross(forward, right)
    rays = (
        pose[15] * forward
        + (x[:, None] + 0.5 - 480) * right / 960
        - (y[:, None] + 0.5 - 201) * up / 960
    )
    hit = eye - rays * (eye[1] / rays[:, 1:2])
    radius = np.hypot(hit[:, 0] - strike_mm, hit[:, 2])
    return len(x), radius.max(initial=0.0), annulus


def check_support(model):
    """Conservative plan-view clearance of the wet disk against the leaf edge."""
    clearance = []
    for frame in np.arange(128, model.release, 0.125):
        bead = model.shape(frame)
        radius = np.sqrt(bead.area[0])
        # Test the entire horizontal disk even while it rolls edge-on.
        dx = np.linspace(-radius, radius, 257)
        x = bead.base[0] + dx
        blade = 9 * 0.98 * np.sin(np.pi * np.clip(-x / 47, 0, 1))
        tip = np.sqrt(np.maximum(0, 0.18**2 - np.maximum(x, 0) ** 2))
        tip[x <= -0.36] = 0
        disk = np.sqrt(np.maximum(0, radius**2 - dx**2))
        clearance.append(np.min(np.maximum(blade, tip) - disk))
    print("minimum sampled wet disk clearance mm", min(clearance))
    assert min(clearance) > 0, "wet disk extends beyond the tip"


def check(root):
    m = Motion()
    check_support(m)
    shots = [(0, 1), (262, 268)]
    join = [(432, 456)]
    main = raw(root / "motion", source(m), shots + join)
    flat = raw(root / "control", source(m, True), shots)
    world = raw(root / "world", shader(), join)
    diff = lambda a, b: np.abs(a.astype(int) - b)
    seam = max(diff(main[i], world[i]).max() for i in world)
    print("World overlap max", seam)
    assert seam <= 1
    footprint_rows = []
    for pose in np.loadtxt(root / "motion/262.trace"):
        f = int(pose[0])
        count, radius, annulus = footprint(main[f], flat[f], pose, m.drift)
        print(
            f,
            "changed pixels",
            count,
            "outer radius mm",
            round(radius, 3),
            "annulus",
            annulus,
        )
        footprint_rows.append((count, radius))
    counts, radii = np.array(footprint_rows).T
    assert counts[0] == 0
    # At the first shutter the front is only 1.52 mm out. Allow for
    # the packet envelope and the four subpixel sample locations.
    assert 30 < counts[1] < 1300 and 1.3 < radii[1] < 3.5, "initial ripple footprint"
    assert np.all(np.diff(counts[:4]) > 0) and np.all(np.diff(radii[:4]) > 0), (
        "ripple growth"
    )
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
