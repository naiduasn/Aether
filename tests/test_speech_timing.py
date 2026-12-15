"""F3 speech placement, editable cues, and verified score reuse on The Biscuit.

    export PYTHONPATH="$PWD:$PWD/resonance/src"
    uv run --frozen --project resonance python -B -m unittest tests.test_speech_timing -v
"""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from director import cartoon, preview, speech
from director.revision import digest
from director.score_cache import ScoreCache

FIXTURE = Path(__file__).resolve().parents[1] / "examples/biscuit"
LIB = None
W, H = 320, 180
RATE, SECONDS, STEP = 48000, 15, 2000  # 24 fps
REPLY = "milo_reply_01"
MOUTH = "milo/mouth"


def setUpModule():
    global LIB
    from examples.biscuit import speech_synth
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    LIB = shutil.copytree(FIXTURE / "library", Path(tmp.name) / "library", ignore=shutil.ignore_patterns("2.wav", "3.wav"))
    speech_synth.generate(LIB / "dialogue/milo_reply_01")


def load(path):
    return json.loads(path.read_text())


def line(result, speaker):
    return next(e for e in result["sound"] if e.get("speaker") == speaker)


class SpeechTiming(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.enterContext(mock.patch.object(cartoon, "CLIPS", {}))
        self.project = load(FIXTURE / "speech.json")
        self.base = cartoon.prepare(LIB, self.project, W, H)
        self.picture = self.base["picture"]

    def score(self, result, name):
        import soundfile as sf

        _, report = preview.score(result["sound"], SECONDS, RATE, None, self.tmp / name)
        self.assertTrue(report["passed"])
        stems = {}
        for stem, path in report["files"].items():
            samples, rate = sf.read(path, dtype="float32", always_2d=True)
            self.assertEqual((len(samples), rate), (SECONDS * RATE, RATE), stem)
            stems[stem] = samples
        return stems

    def assert_foley_equal(self, before, after):
        import numpy as np

        for stem in ("effects", "music", "ambience"):
            self.assertTrue(np.array_equal(before[stem], after[stem]), stem)

    def test_mum_cue_edit_moves_only_her_audio(self):
        import numpy as np

        edited = deepcopy(self.project)
        edited["cues"]["mum_calls"] = 216
        result = cartoon.prepare(LIB, edited, W, H)
        old, new = line(self.base, "mum"), line(result, "mum")
        self.assertEqual((old["start_sample"], new["start_sample"]), (408000, 432000))
        self.assertEqual(new, dict(old, start_sample=432000))
        self.assertEqual(result["picture"]["mouth"], self.picture["mouth"])

        # Only the linked freeze (mum_calls + 6) moves its authored mouth_closed key; lip-sync keys stay put.
        moved = [[222 if r == [210, "milo/mouth_closed"] else r[0], r[1]] for r in self.picture["tracks"][MOUTH]["drawing"]]
        self.assertIn([210, "milo/mouth_closed"], self.picture["tracks"][MOUTH]["drawing"])
        self.assertEqual(result["picture"]["tracks"][MOUTH]["drawing"], sorted(moved, key=lambda r: r[0]))

        before, after = self.score(self.base, "before"), self.score(result, "after")
        self.assert_foley_equal(before, after)
        dialogue = before["dialogue"]
        start, moved, length = old["start_sample"], new["start_sample"], old["samples"]
        self.assertTrue(np.any(dialogue[start:start + length]))
        expected = dialogue.copy()
        expected[start:start + length] = 0
        expected[moved:moved + length] = dialogue[start:start + length]
        self.assertTrue(np.array_equal(after["dialogue"], expected), "only Mum's samples should move")

    def test_reply_cue_moves_milo_audio_and_every_mouth_row(self):
        edited = deepcopy(self.project)
        edited["cues"]["reply"] = 280
        result = cartoon.prepare(LIB, edited, W, H)
        old, new = line(self.base, "milo"), line(result, "milo")
        self.assertEqual((old["start_sample"], new["start_sample"]), (276 * STEP, 280 * STEP))
        self.assertEqual(new, dict(old, start_sample=old["start_sample"] + 8000))
        rows = result["picture"]["mouth"]
        self.assertEqual(rows, [[f + 4, actor, shape, clip] for f, actor, shape, clip in self.picture["mouth"]])

        item = load(LIB / "dialogue/milo_reply_01/2.json")
        cues = speech.effective(item, edited.get("mouth_overrides", {}).get(REPLY), REPLY)
        start = new["start_sample"] // STEP
        self.assertEqual([f for f, *_ in rows], sorted({start + at // STEP for at, *_ in cues}))
        for frame, actor, shape, _ in rows:
            self.assertIn([frame, f"{actor}/mouth_{shape.lower()}"],
                          result["picture"]["tracks"][MOUTH]["drawing"])

    def test_equal_length_replacement_changes_only_milo_dialogue_and_mouth(self):
        import numpy as np

        edited = deepcopy(self.project)
        edited["refs"][REPLY] = "dialogue/milo_reply_01@3"
        result = cartoon.prepare(LIB, edited, W, H, pinned=False)
        old, new = line(self.base, "milo"), line(result, "milo")
        self.assertNotEqual(old["sha256"], new["sha256"])
        self.assertEqual(new, dict(old, clip=edited["refs"][REPLY], sha256=new["sha256"]))
        self.assertEqual([e for e in self.base["sound"] if e is not old],
                         [e for e in result["sound"] if e is not new])

        picture = result["picture"]
        self.assertNotEqual(picture["mouth"], self.picture["mouth"])
        self.assertTrue(all(actor == "milo" and clip == REPLY for _, actor, _, clip in picture["mouth"]))
        self.assertNotEqual(picture["tracks"][MOUTH]["drawing"], self.picture["tracks"][MOUTH]["drawing"])
        self.assertEqual(picture["cast"][REPLY], edited["refs"][REPLY])
        comparable = deepcopy(picture)
        comparable["mouth"] = self.picture["mouth"]
        comparable["tracks"][MOUTH]["drawing"] = self.picture["tracks"][MOUTH]["drawing"]
        comparable["cast"][REPLY] = self.picture["cast"][REPLY]
        self.assertEqual(comparable, self.picture)
        for frame in range(old["start_sample"] // STEP):
            self.assertEqual(cartoon.evaluate(picture, frame), cartoon.evaluate(self.picture, frame), frame)

        before, after = self.score(self.base, "take2"), self.score(result, "take3")
        self.assert_foley_equal(before, after)
        a, b = before["dialogue"], after["dialogue"]
        start, end = old["start_sample"], old["start_sample"] + old["samples"]
        self.assertFalse(np.array_equal(a[start:end], b[start:end]), "Milo's replacement must reach the score")
        self.assertTrue(np.array_equal(a[:start], b[:start]), "Mum's line must be identical")
        self.assertTrue(np.array_equal(a[end:], b[end:]), "samples after the reply must be identical")

    def test_real_cues_keep_onset_rest_and_closures(self):
        import numpy as np

        event = line(self.base, "milo")
        sample = event["start_sample"]
        start = sample // STEP
        item = load(LIB / "dialogue/milo_reply_01/2.json")
        cues = speech.effective(item, self.project.get("mouth_overrides", {}).get(REPLY), REPLY)
        rows = self.picture["mouth"]
        first = min(f for f, actor, shape, _ in rows if actor == "milo" and shape != "X")
        last_rest = max(start + at // STEP for at, shape, _ in cues if shape == "X")
        clip = preview.verified_clips(self.base["sound"], RATE)[event["instance"]]
        audible = np.flatnonzero(np.max(np.abs(clip), axis=1) >= 1e-4)
        self.assertGreater(audible.size, 0)
        self.assertLessEqual(first, (sample + int(audible[0])) // STEP)
        for at, shape, _ in cues:
            if shape == "A":
                self.assertIn([start + at // STEP, "milo", "A", REPLY], rows)
        self.assertIn([last_rest, "milo", "X", REPLY], rows)

        # Rest from the line's start until speech, and in the trailing silence until the authored smile at
        # reply + 28. The smile before the line (frame 268) and after it (304) are scripted acting, not lip-sync.
        def drawn(frame):
            return next(layer["drawing"] for layer in cartoon.evaluate(self.picture, frame)["layers"]
                        if layer["id"] == MOUTH)

        smile = start + 28
        self.assertLess(last_rest, smile)
        for frame in [*range(start, first), *range(last_rest, smile)]:
            self.assertEqual(drawn(frame), "milo/mouth_x", f"frame {frame}")
        self.assertEqual((drawn(start - 1), drawn(smile)), ("milo/mouth_smile", "milo/mouth_smile"))

    def test_score_cache_keys_bind_audio_and_timing_but_ignore_mouth_edits(self):
        cache = ScoreCache(self.tmp / "cache")
        plan = self.base["sound"]
        key = cache.key(plan, SECONDS, RATE, None)
        event = line(self.base, "milo")
        index = plan.index(event)

        edited = deepcopy(self.project)
        edited["refs"][REPLY] = "dialogue/milo_reply_01@3"
        replacement = line(cartoon.prepare(LIB, edited, W, H, pinned=False), "milo")
        for field, value in (("sha256", replacement["sha256"]), ("start_sample", event["start_sample"] + STEP)):
            with self.subTest(field=field):
                changed = deepcopy(plan)
                changed[index][field] = value
                self.assertNotEqual(cache.key(changed, SECONDS, RATE, None), key)

        item = load(LIB / "dialogue/milo_reply_01/2.json")
        cues = item["lipsync"]["cues"]
        edited = deepcopy(self.project)
        edited["mouth_overrides"] = {
            REPLY: dict(audio_sha256=item["audio_sha256"], cues_sha256=digest(cues), set=[[cues[2][0], "F"]]),
        }
        corrected = cartoon.prepare(LIB, edited, W, H)
        self.assertNotEqual(corrected["picture"]["mouth"], self.picture["mouth"])
        self.assertEqual(corrected["sound"], plan)
        self.assertEqual(cache.key(corrected["sound"], SECONDS, RATE, None), key)

    def test_score_cache_reuse_and_clip_validation(self):
        store = self.tmp / "cache"
        cache = ScoreCache(store)
        plan = self.base["sound"]
        _, first, status = cache.materialize(plan, SECONDS, RATE, None, self.tmp / "first")
        self.assertEqual(status, "computed")
        _, second, status = ScoreCache(store).materialize(plan, SECONDS, RATE, None, self.tmp / "second")
        self.assertIn(status, ("cached", "shared"))
        self.assertEqual(Path(first["files"]["dialogue"]).read_bytes(),
                         Path(second["files"]["dialogue"]).read_bytes())

        event = line(self.base, "milo")
        remaining = {sha: data for sha, data in cartoon.CLIPS.items() if sha != event["sha256"]}
        with mock.patch.object(cartoon, "CLIPS", remaining):
            with self.assertRaisesRegex(ValueError, "was not verified by prepare"):
                cache.key(plan, SECONDS, RATE, None)
            with self.assertRaisesRegex(ValueError, "was not verified by prepare"):
                cache.materialize(plan, SECONDS, RATE, None, self.tmp / "unverified")

        wrong = deepcopy(self.base)
        line(wrong, "milo")["samples"] += 1
        with self.assertRaisesRegex(ValueError, "clip format differs from its plan"):
            cache.key(wrong["sound"], SECONDS, RATE, None)
        with self.assertRaisesRegex(ValueError, "clip format differs from its plan"):
            cache.materialize(wrong["sound"], SECONDS, RATE, None, self.tmp / "wrong-length")

    def test_locked_f0_picture_and_sound_match_pre_f3_baseline(self):
        project = load(FIXTURE / "biscuit.json")
        control = cartoon.prepare(LIB, project, W, H)
        self.assertEqual(control["lock"], project["library"])
        item = load(LIB / "dialogue/milo_reply_01/1.json")
        start = project["cues"]["reply"]
        self.assertEqual(control["picture"]["mouth"], [[start + f, "milo", s, REPLY] for f, s in item["mouth"]])
        # Prepared at 320x180 from the F3 commit's parent, 06536bd.
        self.assertEqual(digest(control["picture"]), "4e8ab648ade1458b037772e2f99bc907d198ba403f8ba02110b717f4454a160d")
        self.assertEqual(digest(control["sound"]), "8cc2ed4cea0bbd2808a99158c1ba44f74c10e5444ae0cc3738fd2e0bf9551b1b")


if __name__ == "__main__":
    unittest.main()
