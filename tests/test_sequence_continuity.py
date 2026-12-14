"""Synthetic checks for director.sequence_continuity.validate. No package, GPU, media or native runtime.

The fake Library mirrors the public shapes the real one exposes: pkg.find, lib.resolve, lib.sample_pose, and the
connected prepare result (controls, lock, world, schedule.world). Poses are functions of absolute shot seconds.
"""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import director
from director import connected

from director.sequence_continuity import validate

FPS = 24
KINDS = {"sunlight.light": "light", "camera.rig": "camera", "boat.shape": "shape", "glider.shape": "shape",
         "bob.motion": "motion", "paper.material": "material"}
CAMERA = dict(distance_m=2.2, height_m=.6, height_follow=1.0, yaw_rad=-.9, follow=1.0, anchor_time_s=0.0,
              look_offset=[0, 0, 0], focal=.75, frame_x=0.0, frame_y=.03, roll_follow=.49, sway_rad=0.0)


class Package:
    manifest = {"id": "fixture", "version": "0.0.1"}

    def find(self, ref):
        cid = ref.partition("@")[0]
        return {"id": cid, "version": "0.1.0", "kind": KINDS[cid], "digest": "sha256:" + cid}


def still(t):
    return dict(pos=[1.0, 0.0, 2.0], right=[1.0, 0.0, 0.0], up=[0.0, 1.0, 0.0], fwd=[0.0, 0.0, 1.0])


class Library:
    def __init__(self, pose=still):
        self.pose = pose

    def resolve(self, project, pkg, world=None):
        return {x["id"]: dict(id=x["id"], component=pkg.find(x["component"]),
                              controls=deepcopy(x.get("controls", {})), attach=dict(x.get("attach", {})))
                for x in project["instances"]}

    def sample_pose(self, project, pkg, world, instance, anchor="origin", offset=(0, 0, 0), t=0.):
        if instance not in [x["id"] for x in project["instances"]]:
            raise ValueError(f"unknown instance {instance}")
        return self.pose(t)


def shot(pose=still):
    def row(iid, component, controls=None, **attach):
        return dict(id=iid, component=f"{component}@0.1.0", controls=controls or {}, attach=attach)

    project = dict(title="Shot", fps=FPS, duration_s=4, sample_rate=48000, cues={}, connected={}, instances=[
        row("sun", "sunlight.light"), row("paper", "paper.material"), row("float", "bob.motion"),
        row("boat", "boat.shape", {"scale_m": .15}, motion="float", material="paper"),
        row("camera", "camera.rig", dict(CAMERA), target="boat")])
    return dict(project=project, pkg=Package(), lib=Library(pose))


def finish(side):
    """Derive the prepare result from the (possibly edited) project."""
    project, pkg = side["project"], side["pkg"]
    world = dict(version=1, width=960, tracks={}, contacts={}, cues={}, order=[x["id"] for x in project["instances"]])
    components = {pkg.find(x["component"])["id"]: pkg.find(x["component"])["digest"] for x in project["instances"]}
    side["result"] = dict(metal="fixture", sound=[], world=world, schedule=dict(world=world, events={}, frames=96, fps=[24, 1]),
                          controls={x["id"]: deepcopy(x["controls"]) for x in project["instances"]},
                          lock=dict(package="fixture", version="0.0.1", components=components))
    return side


def instance(side, iid):
    return next(x for x in side["project"]["instances"] if x["id"] == iid)


def policy(boat="pose", camera="match"):
    return dict(camera=camera, subjects={"boat": boat})


def check(left, right, rule=None, left_frame=96, right_frame=0, fps=FPS):
    return validate(finish(left), finish(right), rule or policy(), left_frame, right_frame, fps)


class Continuity(unittest.TestCase):
    def assert_refused(self, *args, **kwargs):
        with self.assertRaises(ValueError):
            check(*args, **kwargs)

    def test_identical_boundary_gives_json_evidence_without_mutation(self):
        left, right = finish(shot()), finish(shot())
        rule = policy()
        before = deepcopy([left["project"], left["result"], right["project"], right["result"], rule])
        evidence = validate(left, right, rule, 96, 0, FPS)
        self.assertTrue(evidence)
        json.dumps(evidence, allow_nan=False)
        self.assertEqual(before, [left["project"], left["result"], right["project"], right["result"], rule])

    def test_each_side_is_sampled_at_its_own_boundary(self):
        def moving(shift):
            return lambda t: dict(still(t), pos=[t + shift, 0.0, 0.0])

        # Left ends at 4 s. Right starts at 1 s with a 3 m shift. Only those two instants agree.
        check(shot(moving(0)), shot(moving(3)), policy(camera="reset"), right_frame=24)
        self.assert_refused(shot(moving(0)), shot(moving(3)), right_frame=25)

    def test_every_pose_axis_matters_only_under_pose(self):
        for axis, value in dict(pos=[1.01, 0, 2], right=[0, 0, -1], up=[0, 0, 1], fwd=[1, 0, 0]).items():
            with self.subTest(axis=axis):
                def moved(t, axis=axis, value=value):
                    return dict(still(t), **{axis: value})

                self.assert_refused(shot(), shot(moved), policy(camera="reset"))
                for rule in ("identity", "reset"):
                    check(shot(), shot(moved), policy(rule, "reset"))

    def test_float_noise_is_not_a_cut(self):
        check(shot(), shot(lambda t: dict(still(t), pos=[1.0 + 1e-12, 0.0, 2.0])))

    def test_shape_identity(self):
        for change in ("component", "scale"):
            for rule in ("pose", "identity"):
                with self.subTest(change=change, rule=rule):
                    right = shot()
                    boat = instance(right, "boat")
                    if change == "component":
                        boat["component"] = "glider.shape@0.1.0"
                    else:
                        boat["controls"]["scale_m"] = .3
                    self.assert_refused(shot(), right, policy(rule, "reset"))
            check(shot(), right, policy("reset", "reset"))

    def test_named_subject_must_exist_on_both_sides(self):
        for rule in ("pose", "identity"):
            for side in (0, 1):
                with self.subTest(rule=rule, side=side):
                    pair = [shot(), shot()]
                    instance(pair[side], "boat")["id"] = "other"
                    instance(pair[side], "camera")["attach"]["target"] = "other"
                    self.assert_refused(*pair, policy(rule, "reset"))
        self.assert_refused(shot(), shot(), dict(camera="reset", subjects={"ghost": "identity"}))

    def test_camera_controls_are_strict(self):
        for key, value in dict(focal=.76, yaw_rad=-.8, distance_m=2.3, look_offset=[0, .1, 0]).items():
            with self.subTest(key=key):
                right = shot()
                instance(right, "camera")["controls"][key] = value
                self.assert_refused(shot(), right)
                check(shot(), right, policy(camera="reset"))

    def test_camera_checks_live_target_even_without_pose_claim(self):
        moving = lambda t: dict(still(t), pos=[t, 0., 0.])
        check(shot(moving), shot(moving), policy("identity"), 48, 48)
        self.assert_refused(shot(moving), shot(still), policy("identity"), 48, 48)

    def test_directed_focus_uses_each_prepared_curve_at_source_time(self):
        def sampler(project, library, pkg, world):
            return lambda point, t: [0, 0, 1 + world["curve"] * t**2]

        def evaluate(keys, aim, focus, t, sample):
            return dict(origin=[0, 0, 0], right=[1, 0, 0], up=[0, 1, 0], forward=[0, 0, 1],
                        focal=1, frame=[0, 0], focus_m=sample(focus, t)[2], aperture_m=.002)

        a, b = finish(shot()), finish(shot())
        for side in (a, b):
            side["result"]["schedule"]["camera"] = dict(keys=[], aim={}, focus={"instance": "boat"})
            side["result"]["world"]["curve"] = .5
        with patch.object(connected, "pose_sampler", sampler, create=True), patch.object(
                director, "lens", SimpleNamespace(evaluate=evaluate), create=True):
            proof = validate(a, b, policy("identity"), 48, 48, FPS)
            self.assertEqual(proof["camera"]["left"]["focus_m"], 3.)
            b["result"]["world"]["curve"] = .55
            with self.assertRaisesRegex(ValueError, "focus_m"):
                validate(a, b, policy("identity"), 48, 48, FPS)

    def test_camera_target_is_strict(self):
        right = shot()
        del instance(right, "camera")["attach"]["target"]
        self.assert_refused(shot(), right)

    def test_held_camera_anchor_pose_is_strict(self):
        # follow=0 holds the pose taken at anchor_time_s. Boundary poses agree, the held positions do not.
        def drifted(t):
            return dict(still(t), pos=[5.0, 0.0, 2.0]) if t == 1 else still(t)

        left, right = shot(), shot(drifted)
        for side in (left, right):
            instance(side, "camera")["controls"].update(follow=0.0, anchor_time_s=1.0)
        self.assert_refused(left, right)

    def test_handheld_sway_depends_on_shot_time(self):
        # Identical nonzero sway settings at different source times cannot prove a match.
        left, right = shot(), shot()
        for side in (left, right):
            instance(side, "camera")["controls"]["sway_rad"] = .055
        self.assert_refused(left, right)

    def test_policy_is_exact(self):
        bad = [None, {}, dict(camera="match"), dict(subjects={}), dict(policy(), extra=1),
               policy(camera="pose"), policy(camera=True), policy("match"), policy(None),
               dict(camera="match", subjects=["boat"])]
        for rule in bad:
            with self.subTest(rule=rule):
                left, right = finish(shot()), finish(shot())
                with self.assertRaises(ValueError):
                    validate(left, right, rule, 96, 0, FPS)

    def test_bad_clock(self):
        for kwargs in (dict(left_frame=-1), dict(left_frame=97), dict(right_frame=97), dict(left_frame=95.5),
                       dict(right_frame=True), dict(fps=0), dict(fps=float("nan")), dict(fps=30)):
            with self.subTest(**kwargs):
                self.assert_refused(shot(), shot(), **kwargs)

    def test_non_finite_pose_is_refused(self):
        def broken(t):
            return dict(still(t), pos=[float("nan"), 0.0, 0.0])

        self.assert_refused(shot(broken), shot(broken))


if __name__ == "__main__":
    unittest.main()
