"""Scheduled cartoon music through resonance.tune: bounds, the prepared plan, its stem and score dispatch.

Data only: no note is synthesized here. The dispatch test replaces resonance.tune.tune with a silent stand-in.

    export PYTHONPATH="$PWD:$PWD/resonance/src"
    uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_tune -v
"""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import numpy as np

from director import cartoon, preview
from resonance import tune

LIB = Path(__file__).resolve().parents[1] / "examples/biscuit/library"
NOTES = [[0, 72, 0.5, 0.6], [0.5, 76, 0.5, 0.5, -0.4], [1.0, 79, 1.0, 0.7, 0.4]]
PROJECT = {
    "cartoon": 1, "title": "tune", "fps": 24, "sample_rate": 48000, "duration_s": 3, "time_unit": "source_frame",
    "canvas": {"width": 960, "height": 540, "background": "#ffffff"}, "refs": {"room": "sets/kitchen@1"},
    "props": {}, "cues": {"theme": 12}, "camera": [{"at": 0, "center": [480, 270], "zoom": 1}],
    "actions": [], "attachments": [], "dialogue": [],
    "sounds": [{"id": "theme", "generator": "tune", "at": "theme", "frames": 48, "seed": 3,
                "args": {"seconds": 2, "notes": NOTES, "instrument": "pluck"}, "gain_db": -6, "pan": 0.1}],
}


def prepare(project):
    return cartoon.prepare(LIB, project, 960, 540, pinned=False)


class Bounds(unittest.TestCase):
    def test_accepts_and_defaults_pan(self):
        self.assertEqual(tune.check(2, NOTES)[0], (0, 72, 0.5, 0.6, 0))
        self.assertEqual(tune.INSTRUMENTS, ("mallet", "pluck", "bass"))

    def test_refuses(self):
        bad = [
            (2, NOTES, "kazoo"), (0, NOTES, "mallet"), (601, NOTES, "mallet"), (float("nan"), NOTES, "mallet"),
            (2, [], "mallet"), (2, [[0, 60, 1, 1]] * 513, "mallet"), (2, [[2, 60, 1, 1]], "mallet"),
            (2, [[-0.1, 60, 1, 1]], "mallet"), (2, [[0, 60.5, 1, 1]], "mallet"), (2, [[0, 23, 1, 1]], "mallet"),
            (2, [[0, 109, 1, 1]], "mallet"), (2, [[0, True, 1, 1]], "mallet"), (2, [[0, 60, 0, 1]], "mallet"),
            (2, [[0, 60, 8.5, 1]], "mallet"), (2, [[0, 60, 1, 0]], "mallet"), (2, [[0, 60, 1, 1.2]], "mallet"),
            (2, [[0, 60, 1, 1, 1.5]], "mallet"), (2, [[0, 60, 1]], "mallet"), (2, [[0, 60, 1, "f"]], "mallet"),
            (2, [[0, 60, 1, float("inf")]], "mallet"), (2, "notes", "mallet"),
        ]
        for seconds, notes, instrument in bad:
            with self.subTest(seconds=seconds, notes=str(notes)[:40], instrument=instrument):
                with self.assertRaises(ValueError):
                    tune.check(seconds, notes, instrument)


class Plan(unittest.TestCase):
    def test_event_and_stem(self):
        plan = prepare(deepcopy(PROJECT))["sound"]
        [ev] = [e for e in plan if e["instance"] == "theme"]
        self.assertEqual(ev["call"], "resonance.tune.tune")
        self.assertEqual((ev["start_sample"], ev["end_sample"]), (24000, 120000))
        self.assertEqual(ev["args"], PROJECT["sounds"][0]["args"])
        self.assertEqual(preview.stem_of(ev), "music")
        self.assertEqual(preview.stem_of(dict(ev, stem="effects")), "effects")

    def test_prepare_refuses(self):
        cases = [({"seconds": 2}, "requires notes"), ({"notes": NOTES}, "requires seconds"),
                 ({"seconds": 2, "notes": NOTES, "tempo": 90}, "takes no"),
                 ({"seconds": 2, "notes": [[0, 200, 1, 1]]}, "pitch"),
                 ({"seconds": 2, "notes": NOTES, "instrument": "kazoo"}, "instrument")]
        for args, message in cases:
            p = deepcopy(PROJECT)
            p["sounds"][0]["args"] = args
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, message):
                prepare(p)

    def test_foley_unchanged(self):
        p = deepcopy(PROJECT)
        p["sounds"][0] = {"id": "tap", "generator": "impact", "at": 0, "frames": 6, "seed": 1,
                          "args": {"surface": "leaf", "intensity": 0.3}}
        [ev] = prepare(p)["sound"]
        self.assertEqual(ev["call"], "resonance.foley.impact")
        self.assertEqual(preview.stem_of(ev), "effects")

    def test_edit_changes_only_its_event(self):
        a = prepare(deepcopy(PROJECT))["sound"]
        p = deepcopy(PROJECT)
        p["sounds"][0]["args"]["notes"][1][1] = 77
        b = prepare(p)["sound"]
        self.assertNotEqual(a, b)
        self.assertEqual([{k: v for k, v in e.items() if k != "args"} for e in a],
                         [{k: v for k, v in e.items() if k != "args"} for e in b])


class Dispatch(unittest.TestCase):
    def test_score_calls_tune_on_the_music_stem(self):
        plan = prepare(deepcopy(PROJECT))["sound"]
        calls = []

        def silent(rng, seconds, notes, instrument="mallet", rate=48000):
            calls.append((seconds, notes, instrument, rate))
            return np.zeros((round(seconds * rate), 2))

        with mock.patch.object(tune, "tune", silent), tempfile.TemporaryDirectory() as tmp:
            _, report = preview.score(plan, 3, 48000, None, Path(tmp))
        self.assertEqual(calls, [(2, NOTES, "pluck", 48000)])
        self.assertEqual([o["instance"] for o in report["onsets"]], ["theme"])


if __name__ == "__main__":
    unittest.main()
