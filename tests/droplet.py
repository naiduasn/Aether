"""Opt-in Metal checks for the isolated feasibility scene. Run from repo root."""
import array
import math
import subprocess
import unittest


def render(frame=24, samples=17, batch=8, seed=15, guides=0):
    return subprocess.check_output(["build/droplet", "320", str(frame), str(samples),
                                    str(batch), str(seed), str(guides)])


class Droplet(unittest.TestCase):
    def test_pass_order(self):
        rgb = render()
        self.assertEqual(len(rgb), 320 * 134 * 12)
        self.assertEqual(rgb, render())
        self.assertEqual(rgb, render(batch=1))
        self.assertEqual(rgb, render(batch=3))
        self.assertNotEqual(rgb, render(seed=16))
        self.assertNotEqual(rgb, render(frame=47))
        self.assertNotEqual(rgb, render(samples=16))

    def test_reference_and_guides(self):
        rgb = render(samples=1024)
        self.assertEqual(rgb, render(samples=1024, batch=7))
        values = array.array("f", rgb)
        self.assertTrue(all(math.isfinite(x) and x >= 0 for x in values))
        self.assertGreater(max(values), 1)
        guided = render(guides=1)
        self.assertEqual(guided, render(guides=1, batch=3))
        self.assertEqual(len(guided), 3 * len(rgb))
        self.assertEqual(guided[:len(rgb)], render())
        for start, low in [(len(rgb), 0), (2*len(rgb), -1)]:
            plane = array.array("f", guided[start:start+len(rgb)])
            self.assertTrue(all(low <= x <= 1 for x in plane))
            self.assertGreater(max(plane), min(plane))

    def test_limits(self):
        for opts in [dict(frame=48), dict(samples=0), dict(samples=1025), dict(batch=9),
                     dict(batch=0), dict(seed="-1"), dict(frame="1.5"), dict(guides=2)]:
            with self.subTest(opts=opts), self.assertRaises(subprocess.CalledProcessError) as e:
                render(**opts)
            self.assertEqual(e.exception.returncode, 2)
            self.assertEqual(e.exception.output, b"")


if __name__ == "__main__":
    unittest.main()
