"""Opt-in delivery checks. Requires FFmpeg with 10-bit x265 and ALAC."""

import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import numpy as np

from . import delivery as d


def ramp():
    # Invert BT.709 for 877 equal code steps, with flat black/white ends.
    signal = np.clip((np.arange(d.W) // 2 - 42) / 876, 0, 1)
    linear = np.where(
        signal < 0.081, signal / 4.5, ((signal + 0.099) / 1.099) ** (1 / 0.45)
    )
    # Solve the film curve for scene values, undo vignette and balance.
    a, b = 2.51 - 2.43 * linear, 0.03 - 0.59 * linear
    c = (np.sqrt(b * b + 4 * a * 0.14 * linear) - b) / (2 * a)
    y, x = np.ogrid[: d.H, : d.W]
    r2 = ((x + 0.5 - d.W / 2) ** 2 + (y + 0.5 - d.H / 2) ** 2) / d.W**2
    rgb = (c / (0.87 - 0.65 * r2))[:, :, None] / [0.91, 1, 1.14]
    return d.yuv(d.grade(rgb.astype("f"), 1)), 64 + 876 * signal


def check_ramp(frame, expected):
    y = frame[: d.W * d.H].reshape(d.H, d.W)
    error = np.abs(y - expected).mean()
    if error > 0.5 or np.max(np.abs(frame[d.W * d.H :].astype(int) - 512)) > 1:
        raise ValueError(f"ramp error {error}")
    return float(error)


class Delivery(unittest.TestCase):
    def test_matrix(self):
        for color, expected in [
            ((1, 0, 0), (250, 409, 960)),
            ((0, 1, 0), (691, 167, 105)),
            ((0, 0, 1), (127, 960, 471)),
            ((0.18,) * 3, (422, 512, 512)),
        ]:
            frame = d.yuv(np.broadcast_to(np.array(color, dtype="f"), (d.H, d.W, 3)))
            np.testing.assert_allclose(frame[[0, d.W * d.H, -1]], expected, atol=1)

    def test_encoded_color(self):
        # A neutral ramp cannot expose an unintended second matrix conversion.
        with tempfile.TemporaryDirectory() as tmp:
            raw, movie = Path(tmp) / "red.yuv", Path(tmp) / "red.mp4"
            red = np.broadcast_to(np.array([1, 0, 0], dtype="f"), (d.H, d.W, 3))
            d.yuv(red).tofile(raw)
            d.encode(raw, movie, Fraction(24))
            (frame,) = d.pixels(movie)
            np.testing.assert_allclose(
                frame[[0, d.W * d.H, -1]], [250, 409, 960], atol=2
            )

    def test_ramp_and_offset(self):
        frame, expected = ramp()
        pcm = np.arange(12000, dtype="u1").tobytes()
        with tempfile.TemporaryDirectory() as tmp:
            for bits in (10, 8):
                raw, video, movie = [
                    Path(tmp) / f"{bits}{suffix}"
                    for suffix in (".yuv", ".mp4", "-dub.mp4")
                ]
                (frame if bits == 10 else frame // 4 * 4).tofile(raw)
                d.encode(raw, video, Fraction(24))
                d.mux(video, pcm, movie)
                (decoded,) = d.pixels(movie)
                if bits == 10:
                    d.verify(movie, raw, Fraction(24), pcm)
                    check_ramp(decoded, expected)
                    with self.assertRaisesRegex(ValueError, "decoded PCM"):
                        d.verify(movie, raw, Fraction(24), pcm[6:] + pcm[:6])
                else:
                    with self.assertRaisesRegex(ValueError, "ramp error"):
                        check_ramp(decoded, expected)

    def test_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "existing.mp4"
            output.write_bytes(b"keep")
            with (
                patch.object(d, "soundtrack", return_value=(b"", [])),
                patch.object(d, "frames", return_value=[]),
                patch.object(d, "encode"),
                patch.object(d, "mux"),
                patch.object(d, "verify", side_effect=ValueError("bad movie")),
                self.assertRaisesRegex(ValueError, "bad movie"),
            ):
                d.export(None, None, None, 257, 269, output)
            self.assertEqual(output.read_bytes(), b"keep")
            self.assertEqual(list(Path(tmp).iterdir()), [output])

    def test_schedule(self):
        cut = d.resolve(d.read(d.SOURCE), source=d.SOURCE.name)
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "log"
            log.write_text('{"frame":257,"witness":false}\n' * 2)
            with self.assertRaisesRegex(ValueError, "schedule"):
                list(d.frames(None, log, cut, 257, 259))
