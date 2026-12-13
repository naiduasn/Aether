"""Repeat the 0.15 frame with the same seed policy as Radiance."""

import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np

from examples.droplet.report import HIGHLIGHT, LEAF, read, rms


def compare(root):
    def render(spp, seed):
        start = perf_counter()
        with (root / "old.rgb").open("wb") as f:
            subprocess.run(
                ["build/droplet", "1920", "24", str(spp), "8", str(seed)],
                stdout=f,
                check=True,
            )
        print(spp, seed, perf_counter() - start)
        return read(root / "old.rgb")

    refs = np.stack([render(1024, seed) for seed in (731, 941, 1237)])
    raw = render(64, 15)
    start = perf_counter()
    subprocess.run(
        [
            sys.executable,
            "examples/droplet/filter.py",
            "metal",
            root / "old.rgb",
            root / "clean.rgb",
            "0",
        ],
        check=True,
    )
    print("filter", perf_counter() - start)
    for image in (
        refs.std(0, ddof=1),
        raw - refs.mean(0),
        read(root / "clean.rgb") - refs.mean(0),
    ):
        print(*(rms(image[r]) for r in (np.s_[:], HIGHLIGHT, LEAF)))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=sys.argv[1]) as folder:
        compare(Path(folder))
