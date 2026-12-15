"""Godot-solved performance bake: contract, motion checks and edits. Data only; nothing is drawn.

Needs the pinned Godot 4.7.1 (director/cartoon_godot.md) and a materialized Biscuit Library with the speech WAVs
and cast/milo/3.json, named by AETHER_BISCUIT_LIBRARY. Skips otherwise.
"""

import copy
import json
import os
from pathlib import Path
import unittest

from director import cartoon, cartoon_f5 as f5, cartoon_godot, cartoon_perform as cp

PERFORMANCE = Path(__file__).resolve().parents[1] / "examples/biscuit/performance.json"
LIBRARY = Path(os.environ.get("AETHER_BISCUIT_LIBRARY", "/nonexistent"))


def setUpModule():
    try:
        cartoon_godot.runtime()
    except ValueError as e:
        raise unittest.SkipTest(f"pinned Godot unavailable: {e}")
    if not (LIBRARY / "cast/milo/3.json").is_file():
        raise unittest.SkipTest("set AETHER_BISCUIT_LIBRARY to a materialized Biscuit Library")
    global PERF, BASE
    PERF = json.loads(PERFORMANCE.read_text())
    BASE = cp.bake(LIBRARY, PERF)


def joint(project, part, channel):
    """Per-frame value of a baked channel, replaying the change-only keys."""
    v, out, rows = 0.0, [], {a["at"]: a for a in project["actions"]}
    for f in range(360):
        v = rows.get(f, {}).get("joints", {}).get(part, {}).get(channel, v)
        out.append(v)
    return out


class BakeTests(unittest.TestCase):
    def test_contract_and_determinism(self):
        project, req, solved, swap = BASE
        self.assertNotIn("performance", project)
        self.assertTrue(all(set(a) <= {"actor", "at", "joints", "drawings"} for a in project["actions"]))
        for key in ("cues", "camera", "dialogue", "sounds", "attachments", "refs", "library"):
            self.assertEqual(project[key], PERF[key], key)
        cartoon.prepare(LIBRARY, project, 960, 540)
        self.assertEqual(cp.bake(LIBRARY, PERF)[0], project)

    def test_motion_checks(self):
        m = cp.metrics(LIBRARY, *BASE)
        for leg in m["feet"].values():
            self.assertLess(leg["max_drift"], 0.05)  # planted feet do not slide
        self.assertIn(PERF["cues"]["step_1"], m["contacts"])
        self.assertIn(PERF["cues"]["step_2"], m["contacts"])
        self.assertEqual(m["pickup"]["frame"], PERF["cues"]["pickup"])
        self.assertLess(m["pickup"]["paw_to_prop"], 0.5)  # the paw is on the biscuit when it takes it
        self.assertGreater(m["carry"]["min_table_clearance"], 0)  # never through the table top
        occ = m["occlusion"]
        self.assertGreater(occ["frame"], PERF["cues"]["hide"])  # carried first, then occluded
        self.assertEqual(occ["visible_after"][max(occ["visible_after"])], 0)
        self.assertGreater(m["held_frames"], 0)

    def test_edits_resolve_again(self):
        """Moving Mum's cue moves the solved ear rise by exactly as much; frames before it keep their values."""
        moved = copy.deepcopy(PERF)
        moved["cues"]["mum_calls"] += 12
        project = cp.bake(LIBRARY, moved)[0]
        base, edit = joint(BASE[0], "ear_l", "y"), joint(project, "ear_l", "y")
        rise = lambda values: next(f for f, v in enumerate(values) if v)
        self.assertEqual(rise(edit) - rise(base), 12)
        first = rise(base)
        for part in ("ear_l", "tail", "body", "arm_l"):
            self.assertEqual(joint(project, part, "angle")[:first], joint(BASE[0], part, "angle")[:first], part)

    def test_rejects_ambiguous_timing_and_invalid_breath(self):
        for action in ({"blink": 3, "at": 1, "after": "spot", "offset_frames": 1},
                       {"blink": 3, "at": 1, "offset_frames": 1},
                       {"breath": {"every": 0}, "at": 0},
                       {"breath": {"every": 60}, "at": 2},
                       {"joints": {"head": {"rotation": 1}}, "at": 2}):
            with self.subTest(action=action), self.assertRaises(ValueError):
                project = copy.deepcopy(PERF)
                project["actions"][1] = dict(actor="milo", **action)
                cp.request(LIBRARY, project)

    def test_footfall_cues_must_land_on_contacts(self):
        moved = copy.deepcopy(PERF)
        moved["cues"]["step_1"] = 41
        with self.assertRaisesRegex(ValueError, "not a footfall"):
            cp.request(LIBRARY, moved)

    def test_f5_variants_bake_each_edit(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            changes = f5.variants(PERFORMANCE.parent, LIBRARY, tmp, ["F5 test"], perform=True)
            self.assertEqual(changes["base"], [])
            self.assertEqual(changes["camera"], list(range(192, 264)))
            for edit, (a, e) in f5.EDITS.items():
                if edit not in ("base", "camera"):
                    self.assertTrue(changes[edit], edit)
                    self.assertGreaterEqual(min(changes[edit]), a, edit)  # nothing before the edited beat moves
            written = json.loads((Path(tmp) / "f5-test/mum+12/speech.json").read_text())
            self.assertEqual(written["cues"]["mum_calls"], PERF["cues"]["mum_calls"] + 12)
            self.assertNotEqual(written["actions"], BASE[0]["actions"])


class EngineTests(unittest.TestCase):
    def test_engine_pin(self):
        import tempfile

        pins = {"worker_revision": "a" * 40}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(f5.engine(tmp, pins), "a" * 40)
            (Path(tmp) / "engine.json").write_text(json.dumps({"head": "b" * 40}))
            self.assertEqual(f5.engine(tmp, pins), "b" * 40)


if __name__ == "__main__":
    unittest.main()
