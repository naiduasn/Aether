"""Data-only contact scene checks. Needs pinned Godot and AETHER_BISCUIT_LIBRARY."""

import copy
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from director import cartoon, cartoon_godot, cartoon_perform as cp

BISCUIT = Path(__file__).resolve().parents[1] / "examples/biscuit"
LIBRARY = Path(os.environ.get("AETHER_BISCUIT_LIBRARY", "/nonexistent"))
FLOOR = 474


def read(path):
    return cartoon.parse(path.read_bytes(), str(path))


def prepare(project):
    return cartoon.prepare(LIBRARY, project, project["canvas"]["width"], project["canvas"]["height"])


def mirror(rig):
    """The same rig drawn facing the other way: x offsets and angles negate, everything else is kept."""
    def shape(s):
        if "ellipse" in s:
            cx, cy, rx, ry = s["ellipse"]
            return dict(s, ellipse=[0 - cx, cy, rx, ry])
        return dict(s, poly=[[0 - x, y] for x, y in s["poly"]])

    out = copy.deepcopy(rig)
    out["drawings"] = {k: [shape(s) for s in v] for k, v in rig["drawings"].items()}
    for p in (*out["parts"].values(), *out["sockets"].values()):
        p["at"] = [0 - p["at"][0], p["at"][1]]
    for pose in out["poses"].values():
        pose.get("joints", {}).update({k: {c: 0 - v if c in ("angle", "x") else v for c, v in ch.items()}
                                       for k, ch in pose.get("joints", {}).items()})
    return out


def setUpModule():
    try:
        cartoon_godot.runtime()
    except ValueError as e:
        raise unittest.SkipTest(f"pinned Godot unavailable: {e}")
    if not (LIBRARY / "cast/juniper/2.json").is_file():
        raise unittest.SkipTest("set AETHER_BISCUIT_LIBRARY to a materialized contact scene Library")
    global PERF, BASE, PROJECT, PREPARED, PICTURE, ITEMS, METRICS, FRAMES
    PERF = read(BISCUIT / "contact.json")
    BASE = cp.bake_scene(LIBRARY, PERF)
    PROJECT = BASE[0]
    PREPARED = prepare(PROJECT)
    PICTURE = PREPARED["picture"]
    ITEMS, _ = cartoon.resolve(LIBRARY, PERF)
    METRICS = cp.contact_metrics(LIBRARY, *BASE)
    FRAMES = PICTURE["clock"]["frames"]


class ContactTests(unittest.TestCase):
    def test_new_drawings_are_simple_polygons(self):
        lib = BISCUIT / "library"
        for ref in ("props/biscuit_left/1.json", "props/biscuit_right/1.json", "cast/juniper/2.json"):
            for name, shapes in json.loads((lib / ref).read_text())["drawings"].items():
                for shape in shapes:
                    if "poly" in shape:
                        cartoon_godot.simple(shape["poly"], f"{ref}:{name}")

    def test_contract_determinism_and_ownership(self):
        self.assertTrue(cp.is_scene(LIBRARY, PERF))
        self.assertEqual(json.dumps(cp.bake_scene(LIBRARY, PERF)[0]).encode(),
                         json.dumps(PROJECT).encode())
        owners = dict(PERF["props"])
        moves = cp.attachments(PERF, PERF["cues"], FRAMES)
        for f in range(FRAMES):
            for move in moves:
                if PERF["cues"].get(move["at"], move["at"]) == f:
                    self.assertEqual(owners[move["prop"]], move["from"])
                    owners[move["prop"]] = move["to"]
            self.assertEqual(cartoon.evaluate(PICTURE, f)["owners"], owners, f)

    def test_grip_and_transfer_continuity(self):
        self.assertEqual(len(METRICS["handoffs"]), len(PERF["attachments"]))
        transfer = 116
        self.assertEqual(PROJECT["cues"]["transfer"], transfer)
        self.assertEqual({h["prop"] for h in METRICS["handoffs"] if h["frame"] == transfer}, set(PERF["props"]))
        for handoff in METRICS["handoffs"]:
            f, prop = handoff["frame"], handoff["prop"]
            part = f"{prop}/{cp.prop_part(ITEMS, prop)}"
            with self.subTest(frame=f, prop=prop):
                # Evaluate the outgoing grip at the same frame, omitting this prop's move.
                old = dict(PICTURE, ownership=dict(PICTURE["ownership"]))
                old["ownership"][prop] = [row for row in PICTURE["ownership"][prop] if row["at"] < f]
                before = cartoon.worlds(old, f)[part]["world"][4:]
                after = cartoon.worlds(PICTURE, f)[part]["world"][4:]
                self.assertLessEqual(math.dist(before, after), 0.01)

                lead_in = cartoon.worlds(PICTURE, f - 2)[part]["world"][4:]
                follow_through = cartoon.worlds(PICTURE, f + 2)[part]["world"][4:]
                nearby = max(math.dist(lead_in, cartoon.worlds(PICTURE, f - 1)[part]["world"][4:]),
                             math.dist(follow_through, cartoon.worlds(PICTURE, f + 1)[part]["world"][4:]))
                self.assertLessEqual(max(handoff["step_in"], handoff["step_out"]), nearby + 3)
                if f == transfer:
                    self.assertLessEqual(handoff["giver_to_taker"], 10)

    def test_release_inherits_pose_and_velocity(self):
        drop = METRICS["falls"]["carrier"]
        release = drop["release"]
        worlds = cartoon.worlds(PICTURE, release)
        carrier = worlds["carrier/root"]["world"][4:]
        for prop in drop["props"]:
            self.assertLessEqual(math.dist(carrier, worlds[f"{prop}/{cp.prop_part(ITEMS, prop)}"]["world"][4:]),
                                 0.01, prop)
        dt = 1 / PERF["fps"]
        request = BASE[3]["carrier"]["request"]
        vx, vy = request["velocity"]
        for inherited, incoming in zip((vx, vy), drop["steps"]["at"]):
            self.assertAlmostEqual(inherited * dt, incoming, delta=0.001)
        dx, dy = drop["steps"]["after"]
        self.assertAlmostEqual(dx, vx * dt, delta=0.02)
        self.assertGreaterEqual(dy - vy * dt, 0)
        self.assertLessEqual(dy - vy * dt, request["gravity"] * dt ** 2)

    def test_floor_impact_sound_and_rest(self):
        drop = METRICS["falls"]["carrier"]
        self.assertEqual(drop["floor"], FLOOR)
        self.assertLessEqual(drop["max_penetration"], 0.1)
        self.assertTrue(drop["impacts"])
        land = drop["impacts"][0]["frame"]
        fall = BASE[3]["carrier"]
        first_impact = fall["solved"]["impacts"][0]["step"]
        sub = fall["request"]["substeps"]
        self.assertEqual(land, drop["release"] + (first_impact + sub // 2) // sub)
        self.assertLessEqual(abs(drop["impacts"][0]["lowest_above_floor"]), 1.0)  # the contact frame touches, within a substep
        self.assertEqual(PROJECT["cues"]["land"], land)
        self.assertEqual(PREPARED["schedule"]["events"]["land"], dict(frame=land, cue_sample=land * 2000))
        sound = next(s for s in PREPARED["sound"] if s["instance"] == "biscuit_land")
        self.assertEqual(sound["start_sample"], land * 2000)
        rest = drop["rest_frame"]
        self.assertLess(land, rest)
        self.assertLess(rest, PROJECT["cues"]["pickup"])
        resting = cartoon.worlds(PICTURE, rest)["carrier/root"]["world"]
        for f in range(rest + 1, FRAMES):
            self.assertEqual(cartoon.worlds(PICTURE, f)["carrier/root"]["world"], resting, f)

    def test_drop_report_at_clip_edges(self):
        # Use a carrier alone with a stationary initial owner. No measured feet or named impact required.
        last = PERF["fps"] - 1
        for release in (1, last):
            with self.subTest(release=release):
                perf = dict(copy.deepcopy(PERF), duration_s=1, cues={}, camera=PERF["camera"][:1])
                fall = next(a["fall"] for a in perf["actions"] if "fall" in a)
                fall["impacts"] = []
                perf["actions"] = [dict(actor="carrier", at=release, fall=fall)]
                perf["attachments"] = [dict(prop=prop, at=release, to="carrier.hold", **{"from": owner})
                                       for prop, owner in perf["props"].items()]
                perf["sounds"] = []
                metrics = cp.contact_metrics(LIBRARY, *cp.bake_scene(LIBRARY, perf))
                drop = metrics["falls"]["carrier"]
                self.assertIsNone(drop["ground_soles"])
                self.assertEqual(drop["steps"]["before"] is None, release == 1)
                self.assertIsNotNone(drop["steps"]["at"])
                for name in ("after", "next"):
                    self.assertEqual(drop["steps"][name] is None, release == last)
                for transfer in metrics["handoffs"]:
                    self.assertEqual(transfer["step_out"] is None, release == last)

    def test_planted_feet(self):
        self.assertEqual(set(METRICS["actors"]), {"milo", "juniper"})
        self.assertAlmostEqual(METRICS["actors"]["juniper"]["crouch"], 40, delta=0.01)
        for actor, checks in METRICS["actors"].items():
            for leg, foot in checks["feet"].items():
                with self.subTest(actor=actor, leg=leg):
                    self.assertLessEqual(foot["max_drift"], 0.02)
                    for sole in foot["sole"]:
                        self.assertAlmostEqual(sole, FLOOR, delta=0.01)

    def test_mirrored_juniper(self):
        original = read(BISCUIT / "library/cast/juniper/1.json")
        authored = read(BISCUIT / "library/cast/juniper/2.json")
        mirrored = mirror(original)
        self.assertEqual(mirror(mirrored), original)
        self.assertEqual(dict(mirrored, rights=authored["rights"]), authored)
        self.assertEqual(BASE[1]["juniper"]["facing"], -1)

    def test_handoff_edit_keeps_earlier_frames_and_moves_land(self):
        edit = copy.deepcopy(PERF)
        edit["cues"]["transfer"] += 12
        moved = cp.bake_scene(LIBRARY, edit)[0]
        picture = prepare(moved)["picture"]
        cues = PERF["cues"]
        first = min(cp.when(a, cues, FRAMES, "transfer action") for a in PERF["actions"]
                    if a.get("after") == "transfer")
        for f in range(first):
            self.assertEqual(cartoon.evaluate(PICTURE, f), cartoon.evaluate(picture, f), f)
        self.assertNotEqual(cartoon.evaluate(PICTURE, first), cartoon.evaluate(picture, first))
        self.assertEqual(moved["cues"]["land"], PROJECT["cues"]["land"] + 12)

    def test_original_single_actor_bake(self):
        source = BISCUIT / "performance.json"
        original = read(source)
        self.assertFalse(cp.is_scene(LIBRARY, original))
        self.assertEqual(cp.request(LIBRARY, original)["facing"], 1)
        with TemporaryDirectory() as tmp, patch.object(cp, "bake", wraps=cp.bake) as bake, \
                patch.object(cp, "bake_scene") as bake_scene:
            output = Path(tmp) / "baked.json"
            self.assertEqual(cp.main(["bake", str(LIBRARY), str(source), str(output)]), 0)
            bake.assert_called_once_with(LIBRARY, original)
            bake_scene.assert_not_called()
            self.assertEqual(read(output)["attachments"], original["attachments"])


class InvalidContactTests(unittest.TestCase):
    def setUp(self):
        self.perf = copy.deepcopy(PERF)
        self.index = next(i for i, a in enumerate(self.perf["actions"]) if "fall" in a)
        self.release = self.perf["actions"][self.index]

    def fall_spec(self):
        return cp.fall_spec(self.perf, ITEMS, self.index, self.perf["cues"], FRAMES)

    def test_release_at_frame_zero(self):
        self.perf["actions"][self.index] = dict(actor="carrier", at=0, fall=self.release["fall"])
        with self.assertRaisesRegex(ValueError, "cannot be frame 0"):
            self.fall_spec()

    def test_impact_cannot_reuse_a_cue(self):
        self.release["fall"]["impacts"][0] = "transfer"
        with self.assertRaisesRegex(ValueError, "impacts name new cues"):
            self.fall_spec()

    def test_falling_props_must_attach_at_release(self):
        self.perf["attachments"] = [a for a in self.perf["attachments"]
                                    if not (a["prop"] == "biscuit_left" and a["to"] == "carrier.hold")]
        project = dict(PROJECT, attachments=cp.attachments(self.perf, PROJECT["cues"], FRAMES))
        with self.assertRaisesRegex(ValueError, "attach each falling prop to carrier at the release frame"):
            cp.fall_request(LIBRARY, project, self.fall_spec(), ITEMS)

    def test_carriers_cannot_overwrite_each_others_impact_cues(self):
        self.perf["refs"]["other"] = self.perf["refs"]["carrier"]
        second = dict(copy.deepcopy(self.release), actor="other")
        second["fall"]["props"] = [self.release["fall"]["props"].pop()]
        for move in self.perf["attachments"]:
            if move["prop"] in second["fall"]["props"]:
                for key in ("from", "to"):
                    if move[key] == "carrier.hold":
                        move[key] = "other.hold"
        self.perf["actions"].append(second)
        with patch.object(cp, "solve", side_effect=AssertionError("started solving before validating cues")):
            with self.assertRaisesRegex(ValueError, "impact cue.*land"):
                cp.bake_scene(LIBRARY, self.perf)

    def test_two_falls_on_one_carrier(self):
        self.perf["actions"].append(copy.deepcopy(self.release))
        with self.assertRaisesRegex(ValueError, "one fall per carrier rig"):
            cp.scene(self.perf, ITEMS)

    def test_carrier_with_non_fall_action(self):
        self.perf["actions"].append(dict(actor="carrier", at=1, joints={"root": {"y": 10}}))
        with self.assertRaisesRegex(ValueError, "a carrier moves only by its fall"):
            cp.scene(self.perf, ITEMS)

    def test_unknown_moving_targets(self):
        for key, value, message in (("socket", "milo.missing", "unknown rig socket"),
                                    ("prop", "missing", "unknown prop")):
            with self.subTest(target=value):
                perf = copy.deepcopy(self.perf)
                perf["cues"]["land"] = PROJECT["cues"]["land"]
                point = next(p for a in perf["actions"] for p in a.get("path", [])
                             if isinstance(p, dict) and key in p)
                point[key] = value
                with self.assertRaisesRegex(ValueError, message):
                    cp.request(LIBRARY, perf, "juniper", cp.locator(None, ITEMS))

    def test_moving_target_in_single_actor_bake(self):
        self.perf["actions"] = [a for a in self.perf["actions"] if a["actor"] == "juniper"]
        self.assertFalse(cp.is_scene(LIBRARY, self.perf))
        with self.assertRaisesRegex(ValueError, "a moving target needs a contact scene"):
            cp.bake(LIBRARY, self.perf)

    def test_crouch_before_last_contact(self):
        self.perf["cues"]["land"] = PROJECT["cues"]["land"]
        crouch = next(a for a in self.perf["actions"] if a.get("at") == "crouch")
        crouch["at"] = self.perf["cues"]["juniper_stop"] - 1
        with self.assertRaisesRegex(ValueError, "must follow the walk's last contact"):
            cp.request(LIBRARY, self.perf, "juniper", cp.locator(None, ITEMS))

    def test_floor_above_the_held_props(self):
        perf = copy.deepcopy(self.perf)
        perf["actions"][self.index]["fall"]["floor"] = 300
        with self.assertRaisesRegex(ValueError, "below fall.floor"):
            cp.bake_scene(LIBRARY, perf)

    def test_unknown_actor(self):
        perf = copy.deepcopy(self.perf)
        perf["actions"][0]["actor"] = "junipr"
        with self.assertRaisesRegex(ValueError, "'junipr' is not a rig"):
            cp.scene(perf, ITEMS)

    def test_invalid_fall_material(self):
        for channel, value, message in (("bounce", 1.5, r"bounce in \[0, 1\]"),
                                        ("gravity", 0, "positive gravity")):
            with self.subTest(channel=channel):
                perf = copy.deepcopy(self.perf)
                perf["actions"][self.index]["fall"][channel] = value
                with self.assertRaisesRegex(ValueError, message):
                    cp.fall_spec(perf, ITEMS, self.index, perf["cues"], FRAMES)
