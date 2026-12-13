"""Director's opt-in windward.aether.1 profile on a real CPU export of Windward's camera and towers."""

import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from director.timeline import resolve, unique_object  # noqa: E402
from director.motion import timeline_stamp  # noqa: E402
from director.windward_aether import check  # noqa: E402

CONTRACT = json.loads((ROOT / "director" / "windward_aether.json").read_text())
TIMELINE = json.loads((ROOT / "director" / "windward.json").read_text(), object_pairs_hook=unique_object)


@unittest.skipUnless(shutil.which("clang++"), "the Windward CPU export needs clang++")
class WindwardAether(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "examples" / "windward"))
        try:
            import paths
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as d:
            cls.motion, cls.verdict = paths.export(Path(d))
            cls.raw = (Path(d) / "motion.json").read_bytes()
        cls.result = resolve(copy.deepcopy(TIMELINE), None, source="windward.json")

    def refused(self, pattern, export=None, contract=None, result=None, raw=None):
        data = copy.deepcopy(self.motion)
        if export:
            export(data)
        raw = raw if raw is not None else json.dumps(data).encode()
        terms = copy.deepcopy(CONTRACT)
        if contract:
            contract(terms)
        with self.assertRaisesRegex(ValueError, pattern):
            check(raw, result or self.result, terms)

    def test_the_real_export_is_accepted_with_pinned_crossings_and_separate_cues(self):
        handoff = check(self.raw, self.result, CONTRACT)
        rows = handoff["passes"]
        self.assertEqual([r["cue_sample"] for r in rows.values()], [384000, 528000, 672000])
        self.assertEqual([r["crossing_sample"] for r in rows.values()], [384375, 530943, 675686])
        self.assertEqual([r["crossing_minus_cue_samples"] for r in rows.values()], [375, 2943, 3686])
        self.assertEqual([r["side"] for r in rows.values()], ["right", "left", "right"])
        self.assertEqual([r["crossing_distance_m"] for r in rows.values()], [13.28, 13.928, 13.475])
        self.assertEqual([r["lateral_right_axis_m"] for r in rows.values()], [12.39, -12.625, 12.387])
        for r in rows.values():  # each crossing clears the rounding by far more than the agreement bound
            self.assertGreater(r["crossing_rounding_margin_samples"], 10 * CONTRACT["crossing_agreement_samples"])
        self.assertEqual(self.motion["frame_id"], CONTRACT["frame_id"])
        self.assertNotEqual(CONTRACT["frame_id"], "windward.demo.x-right.y-up.z-forward")
        for r in rows.values():  # the closest approach is a different, later moment and nearer
            self.assertGreater(r["closest_sample"], r["crossing_sample"])
            self.assertLess(r["closest_distance_m"], r["crossing_distance_m"])
        self.assertEqual(handoff["motion"], json.loads(self.raw))
        self.assertTrue(self.verdict["windward.aether.1"]["accepted"])
        self.assertEqual(self.verdict["windward.aether.1"]["report"]["stamp"], handoff["stamp"])

    def test_the_d03_fixture_stays_strict_on_the_same_geometry(self):
        d03 = self.verdict["d0.3"]
        self.assertEqual((d03["accepted"], d03["exit_status"]), (False, 2))
        # The prog prefix argparse prints varies with the Python version; the message after it does not.
        self.assertEqual(d03["stderr"].split("error: ", 1)[1], "pass.tower.2: camera at z=-213 expected at 11 s, got no knot")

    def test_stale_or_wrong_identity_is_refused(self):
        self.refused("sources", lambda d: d["sources"].update({"examples/windward/world.metal": "0" * 64}))
        self.refused("sources", lambda d: d["sources"].update({"examples/windward/paths.cpp": "0" * 64}))
        self.refused("sources", lambda d: d["sources"].update({"engine/cinema.hpp": "0" * 64}))
        self.refused("sources", lambda d: d["sources"].pop("examples/windward/paths.cpp"))
        self.refused("frame_id", lambda d: d.update(frame_id="windward.demo.x-right.y-up.z-forward"))
        self.refused("timeline_sha256", lambda d: d.update(timeline_sha256="0" * 64))
        self.refused("frame_id", lambda d: d.update(frame_id="windward.world"))
        self.refused("unit", lambda d: d.update(unit="cm"))
        self.refused("listener", lambda d: d.update(listener="glider"))
        self.refused("format", lambda d: d.update(format="aether.windward.2"))
        self.refused("fps", lambda d: d.update(fps=[25, 1]))
        self.refused("unexpected fields", lambda d: d.update(note="trust me"))
        self.refused("profile", contract=lambda c: c.update(profile="windward.aether.2"))
        moved = copy.deepcopy(TIMELINE)
        next(b for b in moved["bindings"] if b["id"] == "pass.tower.2")["times_seconds"] = ["11.0625"]
        self.refused("timeline_sha256", result=resolve(moved, None, source="windward.json"))

    def test_a_regenerated_timeline_that_moves_a_scored_cue_is_refused(self):
        # score.render still plays pass 1 at 8 s: re-stamping the export for a cue at 8.5 s must not pass.
        moved = copy.deepcopy(TIMELINE)
        next(b for b in moved["bindings"] if b["id"] == "pass.tower.1")["times_seconds"] = ["8.5"]
        result = resolve(moved, None, source="windward.json")
        self.refused(r"pass.tower.1: cue: expected the scored right pass at .*'cue_sample': 384000",
                     lambda d: d.update(timeline_sha256=timeline_stamp(result)), result=result)
        self.refused("cue: expected the scored left pass",
                     contract=lambda c: c["towers"]["pass.tower.2"].update(side="right"))

    def test_unrelated_retiming_keeps_the_handoff(self):
        retimed = copy.deepcopy(TIMELINE)
        retimed["events"][0]["time_seconds"] = "21.90"  # the sunrise edit Director already ships
        handoff = check(self.raw, resolve(retimed, None, source="windward.json"), CONTRACT)
        self.assertEqual(handoff["passes"], check(self.raw, self.result, CONTRACT)["passes"])
        self.assertEqual([r["crossing_minus_cue_samples"] for r in handoff["passes"].values()], [375, 2943, 3686])

    def test_coverage_exact_times_and_finite_geometry_are_required(self):
        self.refused("1729 knots", lambda d: d["camera_knots"].pop(700))
        self.refused(r"camera_knots\[10\].seconds", lambda d: d["camera_knots"][10].update(seconds=[10, 47]))
        self.refused(r"camera_knots\[10\].seconds", lambda d: d["camera_knots"][10].update(seconds=[10.0, 48]))
        self.refused("finite number", lambda d: d["camera_knots"][3]["xyz"].__setitem__(1, "4"))
        self.refused("three numbers", lambda d: d["camera_knots"][3].update(xyz=[1, 2]))
        self.refused("finite number", lambda d: d["camera_knots"][3]["xyz"].__setitem__(1, True))
        self.refused("non-finite", raw=self.raw.replace(b'"xyz":[', b'"xyz":[NaN,', 1))
        self.refused("non-finite", lambda d: d["towers"]["pass.tower.3"]["xyz"].__setitem__(0, 1e400))

    def test_the_orientation_used_for_sound_is_checked(self):
        self.refused("unit vector", lambda d: d["camera_knots"][5].update(right=[0, 0, 0]))
        self.refused("unit vector", lambda d: d["camera_knots"][5].update(right=[2, 0, 0]))
        self.refused("turns by 60", lambda d: d["camera_knots"][600].update(
            right=[-v for v in d["camera_knots"][600]["right"]]))

        def flip(d):
            for knot in d["camera_knots"]:
                knot["right"] = [-v for v in knot["right"]]
        self.refused(r"side: expected right, got \{'right_axis': 'left', 'world_x': 'right'\}", flip)

    def test_towers_crossings_and_closest_approach_evidence_are_checked(self):
        towers = lambda d: d["towers"]
        self.refused("towers: expected", lambda d: d.update(towers={k: towers(d)[k] for k in
                                                                    ("pass.tower.2", "pass.tower.1", "pass.tower.3")}))
        self.refused("towers: expected", lambda d: towers(d).update({"pass.tower.4": towers(d).pop("pass.tower.3")}))
        self.refused("shader_index", lambda d: towers(d)["pass.tower.1"].update(shader_index=5))
        self.refused(r"bracket z=-212 at \[533\]", lambda d: towers(d)["pass.tower.2"]["xyz"].__setitem__(2, -212))

        def moved(d):  # a tower 1 m on, with evidence to match: the independent pin still refuses it
            towers(d)["pass.tower.2"]["xyz"][2] = -212
            towers(d)["pass.tower.2"].update(crossing_knots=[533, 534], camera_crossing_seconds=11.105960223027445)
        self.refused(r"crossing sample \d+, pinned 530943", moved)
        self.refused("pinned 530944", contract=lambda c: c["towers"]["pass.tower.2"].update(crossing_sample=530944))
        self.refused("crossing_knots", lambda d: towers(d)["pass.tower.2"].update(crossing_knots=[529, 530]))
        self.refused("crossing_knots", lambda d: towers(d)["pass.tower.2"].update(crossing_knots=[530, 532]))
        self.refused("camera_crossing_seconds", lambda d: towers(d)["pass.tower.2"].update(camera_crossing_seconds=11))
        nudge = lambda name, samples: lambda d: towers(d)[name].update(
            camera_crossing_seconds=towers(d)[name]["camera_crossing_seconds"] + samples / 48000)
        self.refused(r"\+0\.02\d* samples from the knots' crossing", nudge("pass.tower.1", 0.02))
        # Two-knot linear interpolation puts tower 3 at 675686.49, 0.17 sample off the curve: refused.
        self.refused("samples from the knots' crossing", nudge("pass.tower.3", 0.166))
        self.refused("within 0.2 of a rounding boundary", contract=lambda c: c.update(crossing_agreement_samples=0.2))
        self.refused(r"crossing_distance_m 13\.9275, pinned 13\.938",
                     contract=lambda c: c["towers"]["pass.tower.2"].update(crossing_distance_m=13.938))
        self.refused("lateral_right_axis_m", contract=lambda c: c["towers"]["pass.tower.2"].update(lateral_right_axis_m=12.625))
        # a tower 1 cm wider is caught by the pinned geometry
        self.refused(r"crossing_distance_m 13\.29", lambda d: towers(d)["pass.tower.1"]["xyz"].__setitem__(0, d["towers"]["pass.tower.1"]["xyz"][0] + 0.01))

        def before_crossing(d):
            tower = towers(d)["pass.tower.1"]
            d["camera_knots"][378]["xyz"][0] += 4  # a nearer local minimum before the crossing
            tower.update(closest_knot=378, closest_approach_seconds=378 / 48)

        self.refused("closest_knot 378 must follow", before_crossing)
        self.refused("closest_knot 531", lambda d: towers(d)["pass.tower.2"].update(closest_knot=531))
        self.refused("closest_approach_seconds", lambda d: towers(d)["pass.tower.2"].update(closest_approach_seconds=12))
        self.refused("side", contract=lambda c: c["towers"]["pass.tower.2"].update(side="right"))
        self.refused("missing fields", lambda d: towers(d)["pass.tower.1"].pop("closest_knot"))


if __name__ == "__main__":
    unittest.main()
