"""Motion contract with synthetic geometry and a moving anchor, no installation."""

from copy import deepcopy
import math
import unittest

from director import connected, dynamics
from director.dynamics.exposure import span

if __package__:
    from .test_connected import CameraLibrary, Library, Package
else:
    from test_connected import CameraLibrary, Library, Package


class Curves(Library):
    DIRECTOR_CURVES = 1

    @classmethod
    def sample_pose(cls, project, pkg, world, instance, anchor="origin", offset=(0, 0, 0), t=0):
        pos = list(offset)
        if instance == "deck":
            pos[0] += .2*t*t
        if instance == "actor":
            pos = [0., 1., 0.]
            for row in world["tracks"].get(instance, []):
                if t < row["start_s"]:
                    break
                if row["kind"] == "ride":
                    pos = cls.sample_pose(project, pkg, world, **row["target"], t=min(t, row["end_s"]))["pos"]
                elif "curve" in row:
                    pos = dynamics.position(row, t)
        return dict(pos=pos, right=[1, 0, 0], up=[0, 1, 0], fwd=[0, 0, 1])


def shot():
    target = dict(instance="deck", anchor="origin", offset=[0, .5, 1])
    rows = [dict(kind="settle", start="go", end="hit", target=target, height_m=.25),
            dict(kind="ride", end="off"), dict(kind="release", velocity_mps=[0, 1, 0])]
    return dict(fps=24, sample_rate=48000, duration_s=6, cues=dict(go=1, hit=2, off=3, stop=5),
                instances=[dict(id="actor", component="motion"), dict(id="deck", component="shape"),
                           dict(id="tap", component="sound", controls=dict(start_s={"contact": "hit"}, end_s=5))],
                connected=dict(tracks=dict(actor=rows), dynamics=dict(actor={})))


def prepare(p, lib=Curves):
    return connected.prepare(p, lib, Package(), 960, verify_seeks=True)


class Motion(unittest.TestCase):
    def test_moving_anchor_then_release(self):
        p = shot()
        original = deepcopy(p)
        result = prepare(p)
        self.assertEqual(p, original)
        self.assertEqual(prepare(p), result)
        land, ride, release = result["world"]["tracks"]["actor"]
        self.assertNotIn("curve", ride)
        self.assertAlmostEqual(land["curve"]["v1"][0], .8)
        self.assertAlmostEqual(release["curve"]["v0"][0], 1.2)
        self.assertEqual(release["curve"]["v1"], [0, 1, 0])
        self.assertAlmostEqual(dynamics.position(land, 1.5)[1], 1.)
        self.assertAlmostEqual(dynamics.position(release, 3)[0], 1.8)
        self.assertEqual(result["events"][0]["position_m"], [.8, .5, 1])
        self.assertEqual(result["sound"][0]["start_sample"], 96000)
        self.assertEqual(result["schedule"]["events"]["hit"]["cue_sample"], 96000)

    def test_bounded_release_brakes_without_teleport(self):
        p = shot()
        p["connected"]["tracks"]["actor"][-1]["end"] = "stop"
        row = prepare(p)["world"]["tracks"]["actor"][-1]
        self.assertEqual(row["curve"]["v1"], [0, 0, 0])
        self.assertEqual(dynamics.position(row, 5), dynamics.position(row, 6))
        self.assertLess(math.dist(dynamics.position(row, 5-1e-5), dynamics.position(row, 5)), 1e-9)

    def test_skip_then_sink_and_ring_event(self):
        p = shot()
        p["connected"]["dynamics"]["actor"]["restitution"] = .5
        p["instances"][1] = dict(id="pool", component="surface")
        def hop(x, end):
            return dict(kind="skip", end=end, height_m=.5,
                        target=dict(instance="pool", anchor="surface", offset=[x, 0, 0]))
        p["connected"]["tracks"]["actor"] = [
            dict(hop(1, "hit"), start="go"), hop(2, "off"), dict(kind="sink", velocity_mps=[.1, -.05, 0])]
        result = prepare(p)
        rows = result["world"]["tracks"]["actor"]
        self.assertEqual([e["time_s"] for e in result["events"]], [2., 3.])
        self.assertEqual(result["sound"][0]["start_sample"], 96000)
        self.assertEqual(rows[1]["curve"]["v0"], [1., 1.5, 0.])
        depth = [dynamics.position(rows[2], 3+i/100)[1] for i in range(301)]
        self.assertTrue(all(b < a for a, b in zip(depth, depth[1:])))

        class Swell(Curves):
            @classmethod
            def sample_pose(cls, *args, **kwargs):
                pose = super().sample_pose(*args, **kwargs)
                if kwargs.get("instance") == "pool" and 1.48 < kwargs["t"] < 1.52:
                    pose["pos"][1] = 2.
                return pose
        with self.assertRaisesRegex(ValueError, "before authored contact"):
            prepare(p, Swell)

    def test_turn_coast_shutter_and_reversal(self):
        p = shot()
        p["instances"].pop()
        p["instances"][1]["id"] = "point"
        target = dict(instance="point", anchor="origin", offset=[0, 1, 1])
        p["connected"]["tracks"]["actor"] = [
            dict(kind="turn", start="go", end="hit", speed_mps=1, target=target),
            dict(kind="turn", end="off", target=dict(target, offset=[1, 1, 2]))]
        a, b = prepare(p)["world"]["tracks"]["actor"]
        self.assertEqual(a["curve"]["v1"], b["curve"]["v0"])
        def path(t):
            return dynamics.position(b, t)
        self.assertAlmostEqual(math.dist(path(3), path(5)), 2)
        self.assertAlmostEqual(span(path, 96, 24, 8, .48), .0175, places=6)
        self.assertEqual(span(path, 96, 24, 8, 0), 0)
        target["offset"] = [0, 1, -1]
        with self.assertRaisesRegex(ValueError, "opposed"):
            prepare(p)

    def test_surface_tangency_with_positive_interior_clearance(self):
        row = dict(start_s=0., end_s=1., kind="skip", curve=dict(
            p0=[0., 1., 0.], p1=[1., 0., 0.], v0=[1., 1., 0.], v1=[1., -3., 0.], lift_m=0.))

        def grazing(t, offset):
            return [t, dynamics.position(row, t)[1] - (1-t)**2, 0.]

        with self.assertRaisesRegex(ValueError, "grazing"):
            dynamics._sweep(row, grazing)

    def test_rebuild_and_changed_curve(self):
        p = shot()
        expected = prepare(p)["world"]
        spec = p["connected"]
        raw = {row["id"]: dict(row, attach={}, component=Package().find(row["component"]))
               for row in p["instances"]}
        schedule = connected.Schedule(p, spec)
        schedule.bind(p, Package())
        self.assertEqual(connected.build_world(p, raw, schedule, 960, Curves, Package()), expected)
        spec["tracks"]["actor"][0]["height_m"] += .01
        self.assertNotEqual(connected.build_world(p, raw, schedule, 960, Curves, Package()), expected)

    def test_unsafe_turn_and_non_normal_controls(self):
        p = shot()
        p["instances"].pop()
        p["instances"][1]["id"] = "point"
        target = dict(instance="point", anchor="origin", offset=[.01, 20000, 0])
        row = dict(kind="turn", start="go", end="hit", speed_mps=10000, target=target)
        p["connected"]["tracks"]["actor"] = [row]
        with self.assertRaisesRegex(ValueError, "unsafe turn"):
            prepare(p)
        target["offset"] = [.01, 1, -1]
        row["speed_mps"] = 1
        with self.assertRaisesRegex(ValueError, "opposed"):
            prepare(p)
        for speed in (1e-40, 1e30, 1e300):
            row["speed_mps"] = speed
            with self.assertRaisesRegex(ValueError, "renderer limits"):
                prepare(p)

    def test_mid_blend_roll_and_degenerate_axes(self):
        class Rolled(Curves):
            @classmethod
            def sample_pose(cls, *args, **kwargs):
                pose = super().sample_pose(*args, **kwargs)
                if kwargs.get("instance") == "deck" and kwargs["t"] == 1.5:
                    pose.update(right=[-1, 0, 0], up=up)
                return pose

        for up, reason in (([0, -1, 0], "opposed"), ([0, 0, 1], "degenerate")):
            with self.assertRaisesRegex(ValueError, reason):
                prepare(shot(), Rolled)

    def test_landing_not_masked_by_ride(self):
        p = shot()
        world = prepare(p)["world"]
        world["tracks"]["actor"][0]["curve"]["p1"][1] += .01
        with self.assertRaisesRegex(ValueError, "curve endpoint"):
            connected.validate_poses(p, Curves, Package(), world)

    def test_directed_cut_reopens_curved_subject_and_refuses_stale_world(self):
        from director.sequence_continuity import validate

        class Directed(Curves, CameraLibrary):
            @classmethod
            def sample_pose(cls, project, pkg, world, instance, **kwargs):
                return super().sample_pose(project, pkg, world,
                                           "actor" if instance == "lantern" else instance, **kwargs)

        p = shot()
        p["instances"].extend([dict(id="camera", component="camera"),
                               dict(id="lantern", component="shape", attach=dict(motion="actor"))])
        p["connected"]["camera"] = dict(
            aim=dict(instance="lantern"), focus=dict(instance="lantern"),
            keys=[dict(time_s=0, offset_m=[0, 0, -2])],
            subjects=[dict(instance="lantern", radius_m=.04)])
        side = dict(project=p, result=prepare(p, Directed), pkg=Package(), lib=Directed)
        policy = dict(camera="match", subjects={})

        def cut(frame):
            return validate(side, side, policy, frame, frame, 24)["camera"]["left"]

        approach = cut(36)
        self.assertAlmostEqual(approach["origin"][1], 1.)
        self.assertAlmostEqual(approach["focus_m"], 2.)
        self.assertNotEqual(approach, cut(54))
        self.assertEqual(approach, cut(36))
        side["result"]["world"]["tracks"]["actor"][0]["curve"]["lift_m"] += .01
        with self.assertRaisesRegex(ValueError, "prepared world"):
            cut(36)

    def test_capability_is_versioned(self):
        for bad in (True, 1., "1", 2):
            with self.subTest(version=bad), self.assertRaisesRegex(ValueError, "DIRECTOR_CURVES"):
                prepare(shot(), type("Wrong", (Curves,), {"DIRECTOR_CURVES": bad}))

    def test_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "DIRECTOR_CURVES"):
            prepare(shot(), Library)
        for opts in ({}, {"missing": {}}, {"actor": True}, {"actor": {"timing": 2}},
                     {"actor": {"restitution": .5}}):
            p = shot()
            p["connected"]["dynamics"] = opts
            with self.assertRaises(ValueError):
                prepare(p)
        p = shot()
        p["cues"]["hit"] = 1 + 2**-30
        with self.assertRaisesRegex(ValueError, "precision"):
            prepare(p)

    def test_detect_consumer_ignoring_curve(self):
        class Drift(Curves):
            @classmethod
            def sample_pose(cls, *args, **kwargs):
                pose = super().sample_pose(*args, **kwargs)
                if kwargs["t"] == 1.5 and args[2]["tracks"]:
                    pose["pos"][0] += .001
                return pose
        with self.assertRaisesRegex(ValueError, "settle drift"):
            prepare(shot(), Drift)
