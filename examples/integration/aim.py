"""Matched raw aim test, also checking first light from the wave packet."""

import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from examples.atmosphere.run import prepare
from examples.lastdrop.run import build
from examples.motion.controls import footprint
from examples.motion.run import Motion, source


def take(root, tracked, control=False):
    prepare(root, source(Motion(), control))
    first = 262 if control else 144
    trace = root / ("control" if control else "tracked" if tracked else "original")
    data = subprocess.check_output(
        [
            build(root, True),
            str(first),
            "295" if not control else "265",
            "1",
            trace,
            "--tracked" if tracked else "--atmosphere",
        ],
        cwd=root,
    )
    return np.frombuffer(data, np.uint8).reshape(-1, 402, 960, 4)[
        :, :, :, :3
    ], np.loadtxt(trace)


def offsets(rows):
    model = Motion()
    eye = rows[:, 4:7] - rows[:, 12:15]
    d = np.array([model.shape(i + 0.5).centroid for i in rows[:, 0]]) / 1000 - eye
    f = rows[:, 8:11]
    x = np.cross([0, 1, 0], f)
    x /= np.linalg.norm(x, axis=1)[:, None]
    return -1008 * (d * np.cross(f, x)).sum(1) / (d * f).sum(1)


def check(root):
    a, old = take(root, False)
    b, new = take(root, True)
    c, _ = take(root, True, True)
    np.testing.assert_array_equal(old[:, :8], new[:, :8])
    np.testing.assert_array_equal(old[-1], new[-1])
    y = offsets(new[:120])
    print(
        np.column_stack([new[:120, 0], offsets(old[:120]), y])[
            [25, 45, 48, 106, 119]
        ].round(2)
    )
    turn = np.diff(new[:, 8:11], axis=0)
    if (
        np.linalg.norm(turn, axis=1).max() > 0.011
        or np.linalg.norm(np.diff(turn, axis=0), axis=1).max() > 0.0015
    ):
        raise ValueError("inspect camera snap")
    counts = [
        footprint(b[i - 144], c[i - 262], new[i - 144], 2)[0] for i in range(262, 265)
    ]
    print(
        "wave pixels",
        counts,
        "peak aim step",
        np.linalg.norm(turn, axis=1).max(),
    )
    if counts[0] or not 0 < counts[1] < counts[2] or not y[45] < y[106] < y[-1]:
        raise ValueError("inspect landing")
    Image.fromarray(np.hstack(b[118:121, 155:335, 390:570])).save(root / "impact.png")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-s",
            "960x804",
            "-r",
            "24",
            "-i",
            "-",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "17",
            root / "aim.mp4",
        ],
        input=np.concatenate([a, b], axis=1).tobytes(),
        check=True,
    )


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
