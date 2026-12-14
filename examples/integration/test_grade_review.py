"""Opt-in checks with the delivery dependencies and 10-bit x265."""

import csv
import json
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import numpy as np

from . import delivery as d
from . import grade_review as g


class Review(unittest.TestCase):
    def test_preview_curve(self):
        # Include both sides of the rounded 709 knee, black, grey and white.
        v = np.linspace(0, 1, d.W, dtype="f")
        c = np.broadcast_to((v**2.2)[None, :, None], (d.H, d.W, 3))
        words = d.yuv(g.trim(c))
        y = words[: g.N].reshape(d.H, d.W)
        np.testing.assert_allclose(y[0], 64 + 876 * v, atol=0.75)
        self.assertTrue(np.all(np.diff(y[0].astype(int)) >= 0))
        self.assertEqual((64, 940), (y.min(), y.max()))
        self.assertTrue((words[g.N :] == 512).all())
        grey = np.full_like(c, 0.18)
        self.assertEqual((422, 466), (d.yuv(grey)[0], d.yuv(g.trim(grey))[0]))

    def test_knee(self):
        v = np.linspace(0.0805, 0.0815, 1001)
        self.assertTrue((np.diff(g.trim(v**2.2)) >= 0).all())

    def test_display(self):
        rgb = np.array([[[0, 0.5, 1], [-1, 1, 2]]], dtype="f")
        self.assertEqual((0, 120, 255), g.display(rgb).getpixel((0, 0)))
        self.assertEqual((0, 255, 255), g.display(rgb).getpixel((1, 0)))

    def test_encoded_patches(self):
        patches = np.repeat(
            np.array([[0, 0, 0], [1, 1, 1], [1, 0, 0], [0.18] * 3], dtype="f"),
            d.W // 4,
            axis=0,
        )
        c = np.broadcast_to(patches, (d.H, d.W, 3))
        with tempfile.TemporaryDirectory() as tmp:
            raw, movie = Path(tmp) / "raw.yuv", Path(tmp) / "test.mp4"
            source = d.yuv(g.trim(c))
            source.tofile(raw)
            d.encode(raw, movie, Fraction(24))
            g.probe(movie, 1)
            (decoded,) = d.pixels(movie)
            self.assertFalse(g.measure(source, decoded)["exceeds_delivery_mae"])
            np.testing.assert_allclose(
                g.signal(decoded)[400, 240::480],
                patches[240::480] ** (1 / 2.2),
                atol=0.005,
            )
            self.assertTrue(g.measure(d.yuv(c), decoded)["exceeds_delivery_mae"])

    def test_both_grades_use_requested_crf(self):
        grey = np.full((d.H, d.W, 3), 0.18, dtype="f")
        source = ({"frame": 1424, "key": "test"}, 1.0, grey)
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(g, "sources", return_value=[source]),
            patch.object(g, "plate"),
            patch.object(d, "encode", wraps=d.encode) as encode,
        ):
            g.compare(None, Path(tmp), "orbit", crf=8)
            self.assertEqual([c.kwargs["crf"] for c in encode.call_args_list], [8, 8])

    def test_published_measurements(self):
        proof = Path(__file__).parent / "proof"
        report = json.loads((proof / "grade/review.json").read_bytes())
        with (proof / "temporal/runs.csv").open() as file:
            keys = {
                (r["job"], int(r["frame"])): r["key"]
                for r in csv.DictReader(file)
                if r["witness"] == "0"
            }
        self.assertEqual(report.keys(), g.TAKES.keys())
        for shot, frames in g.TAKES.items():
            rows = report[shot]
            self.assertEqual([r["frame"] for r in rows], list(frames))
            job = "grid71" if shot == "orbit" else "cut32-15"
            for row in rows:
                self.assertEqual(row["key"], keys[job, row["frame"]])
                for label in "AB":
                    m = row[label]
                    self.assertEqual(m["exceeds_delivery_mae"], max(m["mae"]) > 3)
        for label, expected in (
            ("A", [584, 585, 589, 590]),
            ("B", [584, 585, 589, 590, 592]),
        ):
            failed = [
                r["frame"]
                for rows in report.values()
                for r in rows
                if r[label]["exceeds_delivery_mae"]
            ]
            self.assertEqual(failed, expected)

    def test_missing_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "grid71.jsonl").write_text("")
            with self.assertRaisesRegex(ValueError, "historical run"):
                next(g.sources(root, "orbit"))
