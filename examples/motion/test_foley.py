"""Integration check with the Resonance environment. No instruments or Metal required."""

import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lastdrop"))
try:
    import foley
finally:
    sys.path.pop(0)


class TestMotionFoley(unittest.TestCase):
    def test_published_take_reaches_the_mixer(self):
        cues = foley.cues(HERE / "proof" / "trajectory.json")
        stems, parts = foley.render_parts(cues)
        self.assertTrue(np.isfinite(stems["mix"]).all())
        self.assertEqual(parts["leaf.release"][0], 384000)
        start, fall = parts["bead.fall"]
        self.assertEqual((start, start + len(fall)), (384000, 526000))
        start, splash = parts["bead.contact"]
        self.assertEqual(start + int(np.flatnonzero(splash.any(axis=1))[0]), 526000)
        self.assertEqual(cues["centre"] - start, 2000)
