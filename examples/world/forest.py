"""Compare two decoded World proofs over the same bank and camera motion."""

import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from examples.lastdrop.check import require
from examples.world.run import FIRST

START, STOP = 600, 841


def bank(movie):
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            movie,
            "-vf",
            f"trim=start_frame={START - FIRST}:end_frame={STOP - FIRST},crop=320:402:640:0,extractplanes=y",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    return (
        np.frombuffer(data, np.uint8).reshape(STOP - START, 402, 320).astype(np.int16)
    )


def inspect(movie):
    y = bank(movie)
    for start in (600, 660, 672, 727, 792):
        frames = y[start - START : start - START + 48]
        step = np.diff(frames, axis=0)
        turns = ((step[1:] > 24) & (step[:-1] < -24)) | (
            (step[1:] < -24) & (step[:-1] > 24)
        )
        # A bright island must exceed all eight immediate neighbours.
        box = np.lib.stride_tricks.sliding_window_view(frames, (3, 3), axis=(1, 2))
        peak = np.maximum(box[..., 0, :].max(-1), box[..., 2, :].max(-1))
        peak = np.maximum(peak, np.maximum(box[..., 1, 0], box[..., 1, 2]))
        bright = (frames[:, 1:-1, 1:-1] - peak) > 24
        print(
            movie,
            start,
            "reversal %",
            round(100 * turns.mean(), 3),
            "isolated bright pixels/frame",
            round(bright.sum() / 48, 2),
        )


def pair(previous, root):
    frames = [600, 660, 696, 744, 774, 816]
    sheet = Image.new("RGB", (920, 280 * len(frames)))
    for col, movie in enumerate((previous, root / "flight.mp4")):
        inspect(movie)
        pick = "+".join(f"eq(n\\,{i - FIRST})" for i in frames)
        rgb = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                movie,
                "-vf",
                f"select={pick},crop=460:280:490:30",
                "-fps_mode",
                "passthrough",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        require(len(rgb) == 460 * sheet.height * 3, "missing crop")
        sheet.paste(Image.frombytes("RGB", (460, sheet.height), rgb), (460 * col, 0))
    sheet.save(root / "forest.jpg", quality=95)


if __name__ == "__main__":
    pair(Path(sys.argv[1]), Path(sys.argv[2]))
