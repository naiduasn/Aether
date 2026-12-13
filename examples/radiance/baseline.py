"""Repeat the 0.15 frame with the same seed policy as Radiance."""

import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np

from examples.droplet.report import grade, read, rms

from .proof import REGIONS, viewing_copy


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
        stdout=subprocess.DEVNULL,
    )
    print("filter", perf_counter() - start)
    clean = read(root / "clean.rgb")
    for name, convert in (("linear", np.asarray), ("display", grade)):
        ref = convert(refs.mean(0)).astype(np.float32)
        for mode, image in (
            ("seed_sd", convert(refs).astype(np.float32).std(0, ddof=1)),
            ("raw", convert(raw) - ref),
            ("rgb", convert(clean) - ref),
        ):
            print(name, mode, *(rms(image[r]) for r in REGIONS))


def view(root):
    """Use exactly the same grade, downsample, encode and probe for both shots."""
    start = perf_counter()
    with tempfile.TemporaryDirectory(dir=root) as folder:
        raw = Path(folder) / "view.rgb"
        movie = Path(folder) / "focus.mp4"
        with raw.open("wb") as out:
            for i in range(48):
                grade(read(root / "old" / f"f{i:02}-64-15.metal.rgbf")).tofile(out)
        viewing_copy(raw, movie)
        movie.replace(root / "old.mp4")
    print("0.15 view seconds", perf_counter() - start)


if __name__ == "__main__":
    if sys.argv[2:] == ["--view"]:
        view(Path(sys.argv[1]))
    else:
        with tempfile.TemporaryDirectory(dir=sys.argv[1]) as folder:
            compare(Path(folder))
