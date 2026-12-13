"""CPU regressions. Run from examples/lastdrop with python3 -S -m unittest."""
import json
from pathlib import Path
import tempfile
import unittest

from check import compare, f32, lateral_acceleration, motion
from run import export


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
