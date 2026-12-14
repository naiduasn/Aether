"""Check authored skip contacts against the cubic reconstructed from their velocities."""

import math
import unittest

from director.dynamics.contact import skip


def hermite(p0, p1, duration, v0, v1, u):
    start = (1 - u) ** 2
    end = u ** 2
    return [
        start * ((1 + 2 * u) * a + u * duration * da)
        + end * ((3 - 2 * u) * b - (1 - u) * duration * db)
        for a, b, da, db in zip(p0, p1, v0, v1)
    ]


class SkipContact(unittest.TestCase):
    def assert_vector(self, actual, expected):
        self.assertIsInstance(actual, list)
        self.assertEqual(len(actual), 3)
        for axis, (value, wanted) in enumerate(zip(actual, expected)):
            self.assertTrue(math.isclose(value, wanted, rel_tol=1e-12, abs_tol=1e-12),
                            f"axis {axis}: {value!r} != {wanted!r}")

    def test_first_launch_on_a_sloped_chord(self):
        p0, p1, duration = [2, 4, 5], [8, 3, -3], 2
        v0, v1 = skip(p0, p1, duration, 1, None, None)
        self.assert_vector(v0, [3, 1.5, -4])
        self.assert_vector(v1, [3, -2.5, -4])
        for u, expected in [(0.25, [3.5, 4.5, 3]), (0.5, [5, 4.5, 1]),
                            (0.75, [6.5, 4, -1])]:
            with self.subTest(u=u):
                self.assert_vector(hermite(p0, p1, duration, v0, v1, u), expected)

    def test_rebound_preserves_entry_tangent_at_a_different_chord_speed(self):
        p0, p1 = [0, 2, 0], [3, 2, -2]
        incoming = [1.5, -8, -0.5]
        for retain, launch_speed in [(None, 3), (0.5, 4), (1.0, 8)]:
            with self.subTest(retain=retain):
                v0, v1 = skip(p0, p1, 1, 0.75, incoming, retain)
                self.assert_vector(v0, [1.5, launch_speed, -0.5])
                self.assert_vector(v1, [4.5, -launch_speed, -3.5])
                midpoint = hermite(p0, p1, 1, v0, v1, 0.5)
                self.assert_vector(midpoint, [1.125, 2 + launch_speed / 4, -0.625])

    def test_restitution_uses_the_previous_solved_impact(self):
        start, first, second = [0, 0, 0], [2, 0, -1], [3, 0, -1.5]
        _, impact = skip(start, first, 2, 1, None, None)
        v0, v1 = skip(first, second, 1, 0.75, impact, 0.25)
        self.assert_vector(v0, [1, 0.5, -0.5])
        self.assert_vector(v1, [1, -0.5, -0.5])

    def test_tiny_positive_interval_retains_the_authored_arc(self):
        p0, p1, duration = [0, 0, 0], [3, 0, -1.5], 2 ** -30
        v0, v1 = skip(p0, p1, duration, 0.5, None, None)
        self.assert_vector(v0, [3 / duration, 2 / duration, -1.5 / duration])
        self.assert_vector(v1, [3 / duration, -2 / duration, -1.5 / duration])
        self.assert_vector(hermite(p0, p1, duration, v0, v1, 0.5), [1.5, 0.5, -0.75])

    def test_rejects_reversal_and_overshoot(self):
        # With unit travel, x(u) = 2*u - u**2 + epsilon*u*(1-u)
        # overshoots just before u=1 for arbitrarily small positive epsilon.
        for incoming in ([-1, -2, 0], [2 + 2 ** -18, -2, 0]):
            with self.subTest(incoming=incoming), self.assertRaises(ValueError):
                skip([0, 0, 0], [1, 0, 0], 1, 0.5, incoming, None)

    def test_rejects_degenerate_geometry_and_grazing_contacts(self):
        start, end = [0, 0, 0], [2, 0, 0]
        cases = [
            (start, end, 0, 0.5, None),
            (start, start, 1, 0.5, None),
            ([0, 1, 0], [0, 0, 0], 1, 0.5, None),
            (start, end, 1, 0, None),
            (start, end, 1, 0.5, [2, 0, 0]),
        ]
        for args in cases:
            with self.subTest(args=args), self.assertRaises(ValueError):
                skip(*args, None)

    def test_rejects_contact_plane_penetration_between_samples(self):
        # y(u) = (1-u) * (2*u - depth) is negative before u=depth/2.
        # Even 1,023 equally spaced interior samples would miss this interval.
        depth = 2 ** -18
        with self.assertRaises(ValueError):
            skip([0, -depth, 0], [2, 0, 0], 1, 0.5, None, None)

    def test_rejects_out_of_range_restitution(self):
        for retain in (0, -0.5, 1.01, math.nan):
            with self.subTest(retain=retain), self.assertRaises(ValueError):
                skip([0, 0, 0], [2, 0, 0], 1, 0.5, [2, -1, 0], retain)
