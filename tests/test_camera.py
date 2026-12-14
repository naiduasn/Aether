"""Public camera and lens contracts using only synthetic positions and keys."""

import json
import math
import unittest
from fractions import Fraction

from director.camera import keys, project


VIEW = {
    "origin": [0, 0, 0],
    "right": [1, 0, 0],
    "up": [0, 1, 0],
    "forward": [0, 0, -1],
    "focal": 1,
    "frame": [0, 0],
    "focus_m": 10,
    "aperture_m": 0,
}


class ProjectionTests(unittest.TestCase):
    def test_status_priority(self):
        cases = [
            ("behind", [30, 0, 2], 0.5),
            ("near", [30, 0, -1.25], 0.5),
            ("outside", [6, 0, -10], 0.2),
            ("clipped", [4.9, 0, -10], 0.2),
            ("margin", [4.2, 0, -10], 0.2),
            ("small", [0, 0, -10], 0.2),
            ("ok", [0, 0, -10], 1),
        ]
        for status, pos, radius in cases:
            with self.subTest(status=status):
                result = project(VIEW, pos, radius, 1000, 600, 0.1, 60, 1)
                self.assertEqual(result["status"], status)

    def test_centered_sphere_diameter_and_resolution_scaling(self):
        # A centerline tangent forms a right triangle whose hypotenuse is
        # the depth and whose opposite side is the sphere's radius.
        radius, depth = 3, 10
        expected_px = 2 * 1000 * radius / math.sqrt(depth**2 - radius**2)
        for scale in (1, 2):
            with self.subTest(scale=scale):
                result = project(
                    VIEW, [0, 0, -depth], radius, 1000 * scale, 800 * scale, 0, 0, 1
                )
                self.assertEqual(result["status"], "ok")
                self.assertAlmostEqual(result["diameter_px"], expected_px * scale)

    def test_height_and_per_edge_margin_use_the_image_dimensions(self):
        pos = [0, 2.5, -10]
        landscape = project(VIEW, pos, 0.1, 1000, 600, 0.1, 0, 1)
        square = project(VIEW, pos, 0.1, 1000, 1000, 0.1, 0, 1)
        self.assertEqual(landscape["status"], "margin")
        self.assertEqual(square["status"], "ok")
        self.assertAlmostEqual(landscape["diameter_px"], square["diameter_px"])


class CameraKeyTests(unittest.TestCase):
    def test_invalid_keys(self):
        first = {"time_s": 0, "offset_m": [0, 0, 10]}
        cases = {
            "empty": [],
            "missing initial offset": [{"time_s": 0}],
            "late first key": [{**first, "time_s": 0.25}],
            "duplicate time": [first, {"time_s": 0}],
            "descending time": [first, {"time_s": 1.5}, {"time_s": 1}],
            "past duration": [first, {"time_s": 3}],
            "nonfinite time": [first, {"time_s": float("nan")}],
            "wrong offset shape": [{**first, "offset_m": [0, 10]}],
            "zero focal": [{**first, "focal": 0}],
            "nonfinite focal": [{**first, "focal": float("inf")}],
            "zero focus distance": [{**first, "focus_m": 0}],
            "negative aperture": [{**first, "aperture_m": -0.01}],
            "wrong frame shape": [{**first, "frame": [0]}],
            "nonfinite pan": [{**first, "pan_rad": float("nan")}],
            "nonfinite tilt": [{**first, "tilt_rad": float("inf")}],
        }
        for case, rows in cases.items():
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    keys(rows, 2)


class LensTests(unittest.TestCase):
    aim = {"id": "aim"}
    focus = {"id": "focus"}

    @classmethod
    def setUpClass(cls):
        from director.lens import evaluate

        cls.evaluate = staticmethod(evaluate)

    @staticmethod
    def sample(target, t):
        x = float(t) ** 2
        return {
            "aim": [x, 0.0, 0.0],
            "focus": [x + 4.0, 3.0, -5.0],
            "alternate_focus": [x - 3.0, 2.0, 2.0],
        }[target["id"]]

    def assertVectorAlmostEqual(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for component, reference in zip(actual, expected):
            self.assertAlmostEqual(component, reference)

    def test_sparse_keys_hold_authored_values(self):
        curve = keys(
            [
                {
                    "time_s": 0,
                    "offset_m": [0, 0, 10],
                    "focal": 1.25,
                    "focus_m": 6,
                    "aperture_m": 0.04,
                    "frame": [0.1, -0.05],
                    "pan_rad": 0,
                    "tilt_rad": 0,
                },
                {"time_s": 1, "focal": 2},
                {"time_s": 2, "aperture_m": 0},
            ],
            2,
        )
        for t, focal, aperture in [(0, 1.25, 0.04), (1, 2, 0.04), (2, 2, 0)]:
            with self.subTest(t=t):
                view = self.evaluate(curve, self.aim, None, t, self.sample)
                self.assertVectorAlmostEqual(view["origin"], [t**2, 0, 10])
                self.assertVectorAlmostEqual(view["frame"], [0.1, -0.05])
                self.assertEqual(view["focal"], focal)
                self.assertEqual(view["focus_m"], 6)
                self.assertEqual(view["aperture_m"], aperture)

    def test_focus_target_changes_only_axial_focus_distance(self):
        curve = keys([{"time_s": 0, "offset_m": [0, 0, 10]}], 2)
        t = Fraction(3, 4)
        first = self.evaluate(curve, self.aim, self.focus, t, self.sample)
        second = self.evaluate(curve, self.aim, {"id": "alternate_focus"}, t, self.sample)
        self.assertAlmostEqual(first["focus_m"], 15)
        self.assertAlmostEqual(second["focus_m"], 8)
        for field in ("origin", "right", "up", "forward", "focal", "frame", "aperture_m"):
            self.assertEqual(first[field], second[field], field)

    def test_pan_and_tilt_rotate_the_view_without_moving_its_origin(self):
        for control, axis in [("pan_rad", 0), ("tilt_rad", 1)]:
            with self.subTest(control=control):
                angle = math.pi / 6
                curve = keys([{"time_s": 0, "offset_m": [0, 0, 10], control: angle}], 2)
                view = self.evaluate(curve, self.aim, None, 0, self.sample)
                self.assertVectorAlmostEqual(view["origin"], [0, 0, 10])
                self.assertAlmostEqual(abs(view["forward"][axis]), math.sin(angle))
                self.assertAlmostEqual(view["forward"][1 - axis], 0)
                self.assertAlmostEqual(view["forward"][2], -math.cos(angle))

    def test_subframe_seeks_sample_aim_and_focus_at_requested_time(self):
        curve = keys(
            [
                {"time_s": 0, "offset_m": [0, 0, 10], "focal": 1},
                {"time_s": 1, "offset_m": [3, 0, 9], "focal": 1.5},
                {"time_s": 2, "offset_m": [6, 0, 8], "focal": 2},
            ],
            2,
        )

        def seek(t):
            calls = []

            def sampled(target, sample_time):
                calls.append((target["id"], sample_time))
                return self.sample(target, sample_time)

            view = self.evaluate(curve, self.aim, self.focus, t, sampled)
            self.assertEqual({target_id for target_id, _ in calls}, {"aim", "focus"})
            self.assertTrue(all(abs(sample_time - t) < 1e-12 for _, sample_time in calls))

            direction = [a - b for a, b in zip(self.sample(self.aim, t), view["origin"])]
            expected_forward = [value / math.hypot(*direction) for value in direction]
            self.assertVectorAlmostEqual(view["forward"], expected_forward)
            for axis in ("right", "up", "forward"):
                self.assertAlmostEqual(math.hypot(*view[axis]), 1)
            for a, b in [("right", "up"), ("right", "forward"), ("up", "forward")]:
                self.assertAlmostEqual(sum(x * y for x, y in zip(view[a], view[b])), 0)

            to_focus = [a - b for a, b in zip(self.sample(self.focus, t), view["origin"])]
            self.assertAlmostEqual(
                view["focus_m"], sum(x * y for x, y in zip(to_focus, view["forward"]))
            )
            return json.dumps(view, allow_nan=False, sort_keys=True)

        before_key = Fraction(95, 96)
        after_key = Fraction(97, 96)
        before = seek(before_key)
        after = seek(after_key)
        self.assertNotEqual(before, after)
        self.assertEqual(seek(before_key), before)
        self.assertEqual(seek(after_key), after)
        before_view, after_view = json.loads(before), json.loads(after)
        self.assertGreater(before_view["focal"], 1)
        self.assertLess(after_view["focal"], 2)
        self.assertLess(before_view["focal"], after_view["focal"])
        self.assertLess(math.dist(before_view["origin"], after_view["origin"]), 0.5)


if __name__ == "__main__":
    unittest.main()
