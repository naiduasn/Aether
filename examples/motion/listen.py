"""Compare Leaf's final D at the centre crossing or first touch on identical picture."""

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lastdrop"))
try:
    import foley
finally:
    sys.path.pop(0)


def compare(take, out):
    cues = foley.cues(take / "trajectory.json")
    effects = foley.build(cues)["mix"]
    music, _ = foley.leaf_music()
    rate = foley.RATE
    a, b = 9 * rate, 13 * rate
    fade = np.arange(b - a)
    fade = np.minimum(1, np.minimum(fade, fade[::-1]) / (0.02 * rate))
    out.mkdir(exist_ok=True, parents=True)
    for event in ("centre", "contact"):
        shift = foley.cue.CONTACT.sample - cues[event]
        mix = (effects[a:b] + music[a + shift : b + shift]) * fade[:, None]
        if not np.max(np.abs(mix)) < 1:
            raise ValueError("invalid mix or clipping")
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-ss",
                "9",
                "-t",
                "4",
                "-i",
                str(take / "flight.mp4"),
                "-f",
                "f32le",
                "-ar",
                str(rate),
                "-ac",
                "2",
                "-i",
                "pipe:0",
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-c:v",
                "libx264",
                "-threads",
                "3",
                "-crf",
                "15",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(out / f"piano-{event}.mp4"),
            ],
            input=mix.astype("<f4").tobytes(),
            check=True,
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--take", type=Path, default=HERE / "proof")
    args = ap.parse_args()
    compare(args.take, args.out)
