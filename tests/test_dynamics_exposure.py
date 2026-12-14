"""Exposure sample times must match the preview engine clock (engine/aether.mm), without rendering."""

from fractions import Fraction
import math
import unittest

from director.dynamics.exposure import times

FRAMES = (0, 1, 23, 24, 287, 1001, 100_003, 10_000_000)
FPS = (1, 24, 30, 60, 120)
SAMPLES = (1, 2, 3, 16, 127, 128)
SHUTTERS = (0, .25, .48, .5, 1)


def tolerance(seconds):
    # A few float32 ulps: the Metal host computes each time in float.
    return abs(seconds) * 2 ** -22 + 1e-7


def engine_clock(frame, fps, samples, shutter):
    """Exact midpoint strata of an exposure centred on the middle of the frame."""
    half = Fraction(1, 2)
    return [float((frame + half + ((s + half) / samples - half) * Fraction(shutter)) / fps)
            for s in range(samples)]


class Exposure(unittest.TestCase):
    def close(self, got, want):
        self.assertEqual(len(got), len(want))
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, delta=tolerance(w))

    def test_engine_clock(self):
        for frame in FRAMES:
            for fps in FPS:
                for samples in SAMPLES:
                    for shutter in SHUTTERS:
                        with self.subTest(frame=frame, fps=fps, samples=samples, shutter=shutter):
                            got = times(frame, fps, samples, shutter)
                            self.assertIs(type(got), tuple)
                            self.close(got, engine_clock(frame, fps, samples, shutter))

    def test_default_shutter(self):
        want = engine_clock(37, 24, 8, Fraction(48, 100))
        self.close(times(37, 24, 8), want)
        self.close(times(37, 24, 8, None), want)
        self.close(times(37, 24, 8, shutter=None), want)

    def test_random_access(self):
        keys = [(f, fps, n) for f in (500, 0, 17, 499) for fps, n in ((24, 4), (60, 7))]
        first = {key: times(*key) for key in keys}
        for key in reversed(keys):
            self.assertEqual(times(*key), first[key])

    def test_symmetric_about_frame_centre(self):
        # The shutter opens and closes around the centre; its length never shifts it.
        for frame in (0, 91, 100_003):
            centre = (frame + .5) / 24
            for samples in SAMPLES:
                for shutter in SHUTTERS:
                    with self.subTest(frame=frame, samples=samples, shutter=shutter):
                        got = times(frame, 24, samples, shutter)
                        for a, b in zip(got, reversed(got)):
                            self.assertAlmostEqual((a + b) / 2, centre, delta=tolerance(centre))
                        self.assertAlmostEqual(math.fsum(got) / samples, centre, delta=tolerance(centre))

    def test_zero_shutter(self):
        for samples in SAMPLES:
            self.close(times(48, 24, samples, 0), [48.5 / 24] * samples)

    def test_budget_stays_inside_shutter(self):
        frame, fps, shutter = 12, 24, .48
        got = times(frame, fps, 128, shutter)
        self.assertEqual(len(got), 128)
        self.assertEqual(list(got), sorted(set(got)))
        self.assertGreater(got[0], (frame + (1 - shutter) / 2) / fps)
        self.assertLess(got[-1], (frame + (1 + shutter) / 2) / fps)

    def test_invalid(self):
        good = dict(frame=0, fps=24, samples=4, shutter=.5)
        bad = dict(
            frame=(-1, 1.0, 1.5, True, False, "0", None),
            fps=(0, -24, 24.0, True, False, "24", None),
            samples=(0, -1, 129, 4.0, True, False, "4", None),
            shutter=(-.001, 1.001, math.nan, math.inf, -math.inf, True, False, "0.5"),
        )
        for name, values in bad.items():
            for value in values:
                with self.subTest(**{name: value}), self.assertRaises(ValueError):
                    times(**{**good, name: value})


if __name__ == "__main__":
    unittest.main()
