import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from . import budget, excerpt, temporal
from .measure import CUTS, GRID, HANDLES
from .temporal import changes, timings


class Temporal(unittest.TestCase):
    def test_incomplete_exports_are_private(self):
        def fail(_, path):
            path.write_bytes(b"partial")
            raise OSError("read failed")

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "clip.mp4"
            with (
                patch.object(excerpt, "_encode", fail),
                self.assertRaisesRegex(OSError, "read failed"),
            ):
                excerpt.export({}, out)
            with (
                patch.object(temporal, "verify", side_effect=ValueError("bad log")),
                self.assertRaisesRegex(ValueError, "bad log"),
            ):
                temporal.main(Path(tmp), Path(tmp) / "view")
            self.assertEqual(list(Path(tmp).iterdir()), [])
            with patch.object(
                excerpt, "_encode", lambda _, path: path.write_bytes(b"complete")
            ):
                excerpt.export({}, out)
                with self.assertRaises(FileExistsError):
                    excerpt.export({}, out)
            self.assertEqual(out.read_bytes(), b"complete")

    def test_budget_requires_complete_runs(self):
        def read(name):
            with (Path(__file__).parent / "proof" / "temporal" / name).open() as f:
                return list(csv.DictReader(f))

        rows, jobs, deltas = map(read, ("runs.csv", "process.csv", "deltas.csv"))
        budget.validate(rows, jobs, deltas)
        with self.assertRaisesRegex(ValueError, "process schedule"):
            budget.validate(rows, jobs[1:], deltas)
        for damaged in (rows[62:], [dict(rows[-1], job="grid71"), *rows[1:]]):
            with self.assertRaisesRegex(ValueError, "render schedule"):
                budget.validate(damaged, jobs, deltas)
        with self.assertRaisesRegex(ValueError, "comparison schedule"):
            budget.validate(rows, jobs, deltas[:-1])
        with self.assertRaisesRegex(ValueError, "invalid timing"):
            budget.validate([dict(rows[0], gpu_s="nan"), *rows[1:]], jobs, deltas)

    def test_schedule(self):
        self.assertEqual(sorted(GRID), list(range(8, 1440, 24)))
        self.assertEqual(sorted(set(GRID) & set(HANDLES)), [440, 1016])
        self.assertEqual(len(set(HANDLES)), 40)
        self.assertEqual(len(set(CUTS)), 47)

    def test_same_motion(self):
        a = np.zeros((2, 2))
        self.assertEqual(changes(a + 3, a + 3), (0, 9))
        self.assertEqual(changes(a + 1, a - 1), (2, -1))

    def test_timing(self):
        for log in ("", "GPU nan", "GPU 0", "GPU 1\nGPU 2"):
            with self.assertRaises(ValueError):
                timings(log, 1)

    def test_interior_witness(self):
        from .excerpt import schedule

        plan = {"motion": (0, 432, 456), "world": (432, 1016, 1032)}
        a = {
            "frame": 445,
            "provenance": {"part": "motion"},
            "witness": True,
            "pixels": "a",
            "sha256": "b",
        }
        b = dict(a, provenance={"part": "world"}, witness=False)
        schedule(plan, [a, b], [445])
        for rows in ([b], [b, a], [a, dict(b, pixels="x")], [a, dict(b, sha256="x")]):
            with self.assertRaises(ValueError):
                schedule(plan, rows, [445])

    def test_nonfinite(self):
        from . import inspect_linear

        with (
            patch.object(inspect_linear, "checksum", return_value="file"),
            patch.object(inspect_linear.OpenEXR, "File") as op,
        ):
            pixels = np.zeros((804, 1920, 3), dtype=np.float32)
            pixels[0, 0, 0] = np.inf
            op.return_value.__enter__.return_value.channels.return_value = {
                "RGB": type("RGB", (), {"pixels": pixels})()
            }
            with self.assertRaisesRegex(ValueError, "finite"):
                inspect_linear.decode("unused", {"sha256": "file"})
