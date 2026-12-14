"""Join velocities of mixed tracks, differenced from sampled poses on synthetic geometry."""

import unittest

if __package__:
    from .test_dynamics import Curves, prepare, shot
else:
    from test_dynamics import Curves, prepare, shot


def target(instance, *offset, anchor="origin"):
    return dict(instance=instance, anchor=anchor, offset=list(offset))


class Joins(unittest.TestCase):
    def near(self, actual, expected, delta=1e-5):
        for a, b in zip(actual, expected):
            self.assertAlmostEqual(a, b, delta=delta)

    def check(self, p, joins):
        """joins: {time: (position, velocity before, velocity after)}."""
        result = prepare(p)

        def at(t):
            return Curves.sample_pose(p, None, result["world"], "actor", t=t)["pos"]

        h = 1e-4
        for t, (pos, before, after) in joins.items():
            with self.subTest(t=t):
                self.near(at(t), pos)
                for side, velocity in ((-h, before), (h, after)):
                    # Both neighbours of the exact join, so a teleport cannot hide.
                    self.near(at(t + side*1e-3), pos, 1e-5)
                    self.near([(4*b - c - 3*a) / (2*side)
                               for a, b, c in zip(at(t), at(t+side), at(t+2*side))], velocity)
        return result

    def test_turn_settle_ride_release(self):
        p = shot()
        p["instances"].pop()
        p["cues"] = dict(go=1, turned=2, hit=3, off=4)
        p["connected"]["tracks"]["actor"] = [
            dict(kind="turn", start="go", end="turned", speed_mps=1, target=target("deck", 0, 1, 2)),
            dict(kind="settle", end="hit", height_m=.25, target=target("deck", 0, .5, 4)),
            dict(kind="ride", end="off"), dict(kind="release", velocity_mps=[0, 1, 0])]
        length = (.8**2 + 2**2)**.5
        heading = [.8/length, 0, 2/length]
        # Deck x = .2t², so anchor velocity is .4t. No join carries an impulse.
        result = self.check(p, {
            1: ([0, 1, 0], [0, 0, 0], [0, 0, 0]),
            2: ([.8, 1, 2], heading, heading),
            3: ([1.8, .5, 4], [1.2, 0, 0], [1.2, 0, 0]),
            4: ([3.2, .5, 4], [1.6, 0, 0], [1.6, 0, 0])})
        self.assertEqual([(e["id"], e["time_s"]) for e in result["events"]], [("hit", 3.)])

    def test_skip_skip_sink(self):
        p = shot()
        p["instances"][1] = dict(id="pool", component="surface")
        p["connected"]["dynamics"]["actor"]["restitution"] = .8
        p["connected"]["tracks"]["actor"] = [
            dict(kind="skip", start="go", end="hit", height_m=.5, target=target("pool", 1, 0, 0, anchor="surface")),
            dict(kind="skip", end="off", height_m=.5, target=target("pool", 2, 0, .5, anchor="surface")),
            dict(kind="sink", end="stop", velocity_mps=[.1, -.05, .2])]
        rest = [2 + 2*(.1+.1)/3, 2*(-.6-.05)/3, .5 + 2*(.2+.2)/3]
        # Contacts flip vy (restitution .8) and keep vx, vz. Sink takes authored drift, vy/4.
        self.check(p, {
            1: ([0, 1, 0], [0, 0, 0], [1, 1, 0]),
            2: ([1, 0, 0], [1, -3, 0], [1, 2.4, 0]),
            3: ([2, 0, .5], [1, -2.4, 1], [.1, -.6, .2]),
            5: (rest, [0, 0, 0], [0, 0, 0])})

    def test_invalid_joins(self):
        turn = dict(kind="turn", start="go", end="hit", speed_mps=1, target=target("deck", 0, 1, 2))
        settle = shot()["connected"]["tracks"]["actor"][0]
        skip = dict(kind="skip", start="go", end="hit", height_m=.5,
                    target=target("deck", 1, 0, 0, anchor="surface"))
        release = dict(kind="release", velocity_mps=[0, 1, 0])
        sink = dict(kind="sink", velocity_mps=[0, -1, 0])
        for rows, error in (
                ([turn, dict(kind="ride")], "ride must follow settle"),
                ([turn, release], "incompatible release"),
                ([turn, dict(skip, start="hit", end="off"), sink], "first or immediately follow"),
                ([settle, dict(kind="ride", end="off"), dict(release, end="stop"),
                  dict(skip, start="stop", end="last"), sink], "first or immediately follow"),
                ([settle, release], "incompatible release"),
                ([skip, release], "incompatible release"),
                ([skip, dict(sink, end="off"), release], "incompatible release"),
                ([dict(turn, max_distance_m=.1)], "exceeds max_distance_m")):
            with self.subTest(error=error, kinds=[r["kind"] for r in rows]):
                p = shot()
                p["instances"].pop()
                p["cues"]["last"] = 5.5
                p["connected"]["tracks"]["actor"] = rows
                with self.assertRaisesRegex(ValueError, error):
                    prepare(p)


if __name__ == "__main__":
    unittest.main()
