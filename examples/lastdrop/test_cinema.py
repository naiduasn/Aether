"""CPU regressions. Run from examples/lastdrop with python3 -S -m unittest."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from check import compare, f32, lateral_acceleration, motion
from run import HERE, export


class Cinema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        export(cls.root)
        cls.data = motion(cls.root)

    def test_path(self):
        data = self.data
        self.assertAlmostEqual(data["camera_knots"][0]["focus_m"], .0088)
        self.assertAlmostEqual(data["camera_knots"][-1]["focus_m"], 36500000, places=5)
        drop = data["paths"]["drop"]["intervals"]
        self.assertEqual(drop[11*48][2], [.002, 6371000, 0])
        self.assertEqual(drop[11*48][2], drop[-1][3])
        eye = data["paths"]["camera"]["intervals"][1][2]
        self.assertEqual(f32(eye[1]), f32(drop[1][2][1]))
        self.assertGreater(eye[1]-drop[1][2][1], .003)

    def test_exported_framing_and_contact(self):
        data = self.data
        lens = data["projection"]
        self.assertEqual(lens["raster_px"][0] * lens["focal_widths"], 1008)
        seconds, denominator = data["markers"]["drop.impact"]
        self.assertEqual(seconds * data["fps"][0], 264 * denominator * data["fps"][1])
        self.assertEqual(seconds * data["sample_rate_hz"], 528000 * denominator)

    def test_early_submersion(self):
        # Keep interval boundaries continuous and recompute the checksum. Only
        # the motion check should catch the centre dipping early and returning.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = json.loads((self.root / "motion.json").read_bytes())
            drop = data["paths"]["drop"]["intervals"]
            drop[399][3][1] = drop[400][2][1] = 6371000 - .01
            raw = json.dumps(data).encode()
            (root / "motion.json").write_bytes(raw)
            (root / "motion.sha256").write_text(sha256(raw).hexdigest())
            with self.assertRaisesRegex(ValueError, "impact contact"):
                motion(root)

    def test_remote_macro_precision(self):
        # A subject 64 km east of the reference pole defeats a fixed pole origin.
        exe = self.root / "remote"
        subprocess.run(["clang++", "-std=c++17", "-O3", "remote.cpp", "-o", exe],
                       cwd=HERE, check=True)
        fixed, local = map(float, subprocess.check_output([exe], text=True).split())
        self.assertEqual(fixed, 0)
        self.assertAlmostEqual(local, .00135, delta=1e-9)

    def test_valley_climb_releases_short_bends(self):
        self.assertLess(lateral_acceleration(self.data), .15)

    def test_repeat_and_checksum(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            export(directory)
            file = directory / "motion.json"
            self.assertEqual(self.data, json.loads(file.read_bytes()))
            file.write_bytes(file.read_bytes()+b" ")
            with self.assertRaisesRegex(ValueError, "checksum"):
                motion(directory)

    def test_wrong_shutter(self):
        path = self.root / "shifted.trace"
        path.write_text(("1 " + "0 "*19 + "\n") * 1440)
        with self.assertRaisesRegex(ValueError, "trace frame 0"):
            compare(self.data, path)
