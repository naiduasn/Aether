import unittest

import numpy as np

from examples.motion.profile import Motion, N


class TestMotion(unittest.TestCase):
    def test_volume(self):
        for model in (Motion(), Motion(radius=1.6, leaf=57, drift=-1)):
            for f in np.arange(0, model.centre + 2, 0.25):
                p = model.shape(f)
                self.assertTrue((p.area >= 0).all())
                self.assertAlmostEqual(np.linalg.norm(p.axis), 1.0)
                volume = ((p.area[1:] + p.area[:-1]) / 2).sum() * p.height / N
                self.assertAlmostEqual(volume, 4 * model.radius**3 / 3, places=11)

    def test_metal_table(self):
        m = Motion()
        rows = m.metal().split("constant Bead shapes[] = {")[1].splitlines()
        self.assertEqual(len(rows), m.centre + 3)
        peak = 0
        for f, row in enumerate(rows):
            data = np.array(
                row.strip("{},;").replace("f", "").split(","), dtype=np.float32
            ).astype(float)
            p = m.shape(f + 0.5)
            np.testing.assert_allclose(
                data[:5], [*p.base[:2], *p.axis[:2], p.height], atol=1e-9
            )
            area = data[5:]
            volume = data[4] / N * (area.sum() - area[0] / 2)
            peak = max(peak, abs(volume / (4 * m.radius**3 / 3) - 1))
        self.assertLess(peak, 1e-7)

    def test_wet_face(self):
        m = Motion()
        radii = []
        for frame in range(m.release):
            p = m.shape(frame)
            self.assertEqual(p.base[1], m.leaf)
            self.assertGreater(p.area[0], 0)
            radii.append(p.area[0] ** 0.5)
        self.assertGreater(max(radii) - min(radii), 0.6)
        self.assertEqual(m.shape(m.release).area[0], 0)
        self.assertLess(m.shape(m.release + 0.5).base[1], m.leaf)

    def test_crossings(self):
        for m in (
            Motion(),
            Motion(radius=1.6, drift=-1, release=200, contact=271, centre=272),
        ):
            heights = []
            for f in np.arange(m.release, m.centre + 0.25, 0.25):
                p = m.shape(f)
                bottom = p.base + p.axis * p.height
                heights.append(p.centroid[1])
                if f < m.contact:
                    self.assertGreater(bottom[1], 0)
                elif f == m.contact:
                    np.testing.assert_allclose(bottom, [m.drift, 0, 0], atol=1e-10)
                else:
                    self.assertLess(bottom[1], 0)
            self.assertTrue((np.diff(heights, 2) < 0).all())
            self.assertAlmostEqual(heights[-1], 0)

    def test_reject_incompatible_clock(self):
        for params in (
            {"contact": 259},
            {"centre": 263},
            {"radius": 0},
            {"release": 192.5},
        ):
            with self.assertRaises(ValueError):
                Motion(**params)

    def test_clock(self):
        events = Motion().markers()["markers"]
        self.assertEqual(events["ripple.first"], events["drop.contact"])
        for name, f in (
            ("leaf.release", 192),
            ("drop.contact", 263),
            ("drop.impact", 264),
        ):
            e = events[name]
            self.assertEqual(e["frame"], f)
            self.assertEqual(e["sample"], 2000 * f)
            a, b = e["seconds"]
            self.assertEqual(24 * a, b * f)
