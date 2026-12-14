import unittest

import numpy as np

from .measure import CUTS, GRID, HANDLES
from .temporal import changes, timings


class Temporal(unittest.TestCase):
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
        from unittest.mock import patch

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
