"""Exercise the continuous tangent guard on analytically constructed turns."""

import unittest

from director.dynamics.tangent import check_turn


def hermite_from_velocity(constant, linear, quadratic=(0, 0, 0), duration=1):
    """Integrate v(u) = constant + linear*u + quadratic*u**2, where u=t/duration."""
    start = [2, -1, 3]
    end = [p + duration * (a + b / 2 + c / 3)
           for p, a, b, c in zip(start, constant, linear, quadratic)]
    exit_velocity = [a + b + c for a, b, c in zip(constant, linear, quadratic)]
    return start, end, list(constant), exit_velocity, duration


class TurnTangent(unittest.TestCase):
    def test_interior_speed_minimum(self):
        # Speed is hypot(u-root, drift), with a narrow minimum between samples.
        root = 12345 / 32768
        for drift in (0, 0.5e-6):
            with self.subTest(drift=drift), self.assertRaises(ValueError):
                check_turn(*hermite_from_velocity((-root, 0, drift), (1, 0, 0)))

    def test_interior_stop_without_a_velocity_sign_change(self):
        # v_x(u) = (u-root)**2 touches zero while the turn keeps moving forward.
        root = 12345 / 32768
        with self.assertRaises(ValueError):
            check_turn(*hermite_from_velocity((root**2, 0, 0), (-2 * root, 0, 0), (1, 0, 0)))

    def test_interior_horizontal_ratio_minimum_at_full_speed(self):
        # The horizontal speed dips to drift while the vertical speed stays at 2 m/s.
        root = 23457 / 32768
        for drift in (0, 1e-6):
            with self.subTest(drift=drift), self.assertRaises(ValueError):
                check_turn(*hermite_from_velocity((-root, 2, drift), (1, 0, 0)))

    def test_horizontal_ratio_can_fall_as_total_speed_rises(self):
        # Horizontal speed stays at 1.8e-6 while v_y peaks at 2 at u=1/2.
        # At both ends v_y=1 and the ratio is above the cutoff.
        with self.assertRaises(ValueError):
            check_turn(*hermite_from_velocity((0, 1, 1.8e-6), (0, 4, 0), (0, -4, 0)))

    def test_unsafe_exit(self):
        for exit_velocity in ((0, 0, 0), (0.5e-6, 0, 0), (0, 2, 0), (0, 2, 1e-6)):
            linear = (exit_velocity[0] - 1, 0, 0)
            constant = (1, exit_velocity[1], exit_velocity[2])
            with self.subTest(exit_velocity=exit_velocity), self.assertRaises(ValueError):
                check_turn(*hermite_from_velocity(constant, linear))

    def test_exact_rest_start_is_allowed_with_safe_launch_direction(self):
        rest = (0, 0, 0)
        direction = (0, 1, 2)
        check_turn(*hermite_from_velocity(rest, direction))
        check_turn(*hermite_from_velocity(rest, direction, (0.5, 0, 0)))

    def test_exact_rest_start_does_not_exempt_a_second_stop(self):
        # v_x(u) = u*(u-root) also vanishes strictly inside the interval.
        root = 12345 / 32768
        with self.assertRaises(ValueError):
            check_turn(*hermite_from_velocity((0, 0, 0), (-root, 0, 0), (1, 0, 0)))

    def test_rejects_slow_nonzero_start_and_vertical_launch_from_rest(self):
        with self.assertRaises(ValueError):
            check_turn(*hermite_from_velocity((0.5e-6, 0, 0), (1, 0, 0)))
        # v(u) = (u**2, u, 0) has a vertical limiting launch direction.
        with self.assertRaises(ValueError):
            check_turn(*hermite_from_velocity((0, 0, 0), (0, 1, 0), (1, 0, 0)))

    def test_allows_nondegenerate_turns_and_minima_above_threshold(self):
        root = 12345 / 32768
        check_turn(*hermite_from_velocity((2, 0.5, 0), (-1, 0, 1), duration=2))
        check_turn(*hermite_from_velocity((-root, 0, 0.002), (1, 0, 0), duration=0.125))
        check_turn(*hermite_from_velocity((-root, 2, 0.004), (1, 0, 0), duration=4))

    def test_speed_floor_is_in_metres_per_second(self):
        duration = 2 ** -20
        velocity = [0.5, 0, 0]
        check_turn([0, 0, 0], [0.5 * duration, 0, 0], velocity, velocity, duration)

    def test_renderer_limits_and_overflow(self):
        origin, unit = [0, 0, 0], [1, 0, 0]
        for x in (1e-40, 1e-300, 1e20, 1e308, float("inf"), float("nan"), 10**400):
            with self.subTest(x=x), self.assertRaises(ValueError):
                check_turn(origin, unit, unit, [x, 0, 0], 1.)
        # All literals fit, but dividing by this duration would overflow
        # the shader's squared velocity.
        with self.assertRaises(ValueError):
            check_turn(origin, unit, unit, unit, 1e-25)
