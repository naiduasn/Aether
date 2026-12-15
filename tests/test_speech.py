"""F3 dialogue and editable lip-sync: Rhubarb conversion, frame placement, corrections, stale and unknown refusals,
and the speech fixture through prepare. The real executable runs only when AETHER_RHUBARB names Rhubarb 1.14.0.

    export PYTHONPATH="$PWD:$PWD/resonance/src"
    uv run --frozen --project resonance python -B -m unittest tests.test_speech -v
"""

from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from director import cartoon, speech
from director.revision import digest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/biscuit"
LIB = None
STEP = 2000  # 48 kHz at 24 fps


def setUpModule():
    global LIB
    from examples.biscuit import speech_synth
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    LIB = shutil.copytree(FIXTURE / "library", Path(tmp.name) / "library", ignore=shutil.ignore_patterns("2.wav", "3.wav"))
    speech_synth.generate(LIB / "dialogue/milo_reply_01")


def load(path):
    return json.loads(Path(path).read_text())


def rhubarb_json(rows):
    return json.dumps({"metadata": {"soundFile": "x.wav", "duration": "1.10"},
                       "mouthCues": [{"start": s, "end": e, "value": v} for s, e, v in rows]}).encode()


class Conversion(unittest.TestCase):
    def test_seconds_become_exact_samples_once(self):
        cues = speech.from_rhubarb(rhubarb_json([(0.00, 0.07, "X"), (0.07, 0.29, "C"), (0.29, 0.31, "A"),
                                                  (0.31, 1.10, "X")]), 48000, 52800)
        self.assertEqual(cues, [[0, "X"], [3360, "C"], [13920, "A"], [14880, "X"]])  # 0.29 s is 13,920, not 13,919
        self.assertEqual(speech.from_rhubarb(rhubarb_json([(0.0, 1.0, "X"), (1.10, 1.10, "X")]), 48000, 52800),
                         [[0, "X"]])  # a rest exactly at the clip end shows nothing

    def test_unknown_and_disordered_cues_are_refused(self):
        for rows, msg in (([(0.0, 0.1, "X"), (1.10, 1.11, "D")], "must increase"),
                          ([(0.0, 0.1, "G")], "unknown mouth shape 'G'"),
                          ([(0.0, 0.1, "X"), (0.0, 0.2, "A")], "must increase"),
                          ([(0.0, 0.1, "X"), (2.0, 2.1, "A")], "must increase inside")):
            with self.assertRaisesRegex(ValueError, msg):
                speech.from_rhubarb(rhubarb_json(rows), 48000, 52800)
        with self.assertRaisesRegex(ValueError, "unreadable Rhubarb output"):
            speech.from_rhubarb(b"{}", 48000, 52800)

    def test_frames_onset_silence_and_closures(self):
        # Onset: a cue shows from the frame that holds its first sample, never later.
        self.assertEqual(speech.frames([[0, "X"], [3999, "C"], [4000, "D"]], STEP), [[0, "X"], [1, "C"], [2, "D"]])
        # Silence keeps the rest pose; repeated shapes add no keys.
        self.assertEqual(speech.frames([[0, "X"], [2000, "X"], [6000, "B"], [9000, "X"]], STEP),
                         [[0, "X"], [3, "B"], [4, "X"]])
        # Several cues in one frame: the last wins, but a closure is never dropped.
        self.assertEqual(speech.frames([[0, "X"], [2100, "C"], [2500, "D"]], STEP), [[0, "X"], [1, "D"]])
        self.assertEqual(speech.frames([[0, "X"], [2100, "A"], [2500, "D"], [4100, "C"]], STEP),
                         [[0, "X"], [1, "A"], [2, "C"]])

        self.assertEqual(speech.frames([[0, "X"], [2200, "A"], [2700, "D"], [42000, "X"]], STEP),
                         [[0, "X"], [1, "A"], [2, "D"], [21, "X"]])
        self.assertEqual(speech.frames([[2100, "A"], [2500, "D"]], STEP, 4000), [[1, "A"]])

    def test_import_recognizes_the_bytes_published(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            wav = root / "source.wav"
            original = (LIB / "dialogue/milo_reply_01/2.wav").read_bytes()
            wav.write_bytes(original)

            def replacing(path, *args):
                wav.write_bytes((LIB / "dialogue/milo_reply_01/3.wav").read_bytes())
                self.assertEqual(Path(path).read_bytes(), original)
                return [[0, "X"]]

            with patch.object(speech, "generate", side_effect=replacing):
                speech.import_line(root, "dialogue/line@1", wav, "milo", "Test",
                                   dict(license="CC0", author="test", note="stand-in"))
            self.assertEqual((root / "dialogue/line/1.wav").read_bytes(), original)

    def test_pinned_rhubarb_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "not configured|unavailable|expected Rhubarb"):
            speech.rhubarb("/nonexistent/rhubarb")
        env = dict(os.environ)
        env.pop("AETHER_RHUBARB", None)
        out = subprocess.run([sys.executable, "-B", "-c", "from director import speech; speech.rhubarb()"],
                             cwd=ROOT, env=dict(env, PYTHONPATH=os.environ.get("PYTHONPATH", "")),
                             capture_output=True, text=True)
        self.assertIn("Rhubarb is not configured", out.stderr)


class Overrides(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = load(FIXTURE / "speech.json")
        cls.result = cartoon.prepare(LIB, cls.project, 320, 180)

    def item(self, ref="dialogue/milo_reply_01@2"):
        items, _ = cartoon.resolve(LIB, dict(refs={"milo_reply_01": ref}), pinned=False)
        return items["milo_reply_01"]

    def mouth(self, result):
        return [m for m in result["picture"]["mouth"] if m[1] == "milo"]

    def test_fixture_cues_drive_milo_mouth_from_the_reply(self):
        item = self.item()
        rows = self.mouth(self.result)
        start = next(e for e in self.result["sound"] if e.get("speaker") == "milo")["start_sample"] // STEP
        self.assertEqual([[f - start, s] for f, _, s, _ in rows], speech.frames(
            [[a, s] for a, s in item["lipsync"]["cues"]], STEP))
        self.assertTrue({s for _, _, s, _ in rows} <= set(speech.SHAPES))
        self.assertIn("A", {s for _, _, s, _ in rows}, "the b and t closures must close the lips")
        track = self.result["picture"]["tracks"]["milo/mouth"]["drawing"]
        for f, _, s, _ in rows:
            self.assertIn([f, f"milo/mouth_{s.lower()}"], track)

    def override(self, edits, item=None):
        item = item or self.item()
        return dict(audio_sha256=item["audio_sha256"], cues_sha256=digest(item["lipsync"]["cues"]), set=edits)

    def test_correction_is_kept_while_the_audio_is_unchanged(self):
        item = self.item()
        at = item["lipsync"]["cues"][2][0]
        edited = deepcopy(self.project)
        edited["mouth_overrides"] = {"milo_reply_01": self.override([[at, "F"], [at + 100, "A"]])}
        got = cartoon.prepare(LIB, edited, 320, 180)
        self.assertNotEqual(self.mouth(got), self.mouth(self.result))
        cues = speech.effective(item, edited["mouth_overrides"]["milo_reply_01"], "o")
        self.assertIn([at, "F", "override"], cues)
        self.assertIn([at + 100, "A", "override"], cues)
        self.assertEqual(item["lipsync"]["cues"], self.item()["lipsync"]["cues"], "generated cues untouched")
        # The score and lock do not depend on visible corrections.
        self.assertEqual(got["sound"], self.result["sound"])
        self.assertEqual(got["lock"], self.result["lock"])

    def test_replacement_line_flags_stale_overrides(self):
        edited = deepcopy(self.project)
        edited["mouth_overrides"] = {"milo_reply_01": self.override([[0, "A"]])}
        edited["refs"]["milo_reply_01"] = "dialogue/milo_reply_01@3"
        with self.assertRaisesRegex(ValueError, "stale overrides made for clip"):
            cartoon.prepare(LIB, edited, 320, 180, pinned=False)
        stale = self.override([[0, "A"]])
        stale["cues_sha256"] = digest([[0, "X"]])
        edited = deepcopy(self.project)
        edited["mouth_overrides"] = {"milo_reply_01": stale}
        with self.assertRaisesRegex(ValueError, "stale overrides made for other generated cues"):
            cartoon.prepare(LIB, edited, 320, 180)

    def test_bad_corrections_are_refused(self):
        item = self.item()
        missing = max(a for a, _ in item["lipsync"]["cues"]) + 1
        for edits, msg in (([[0, "G"]], "unknown mouth shape 'G'"),
                           ([[missing, None]], "stale removal"),
                           ([[0, "A"], [0, "B"]], "one edit per sample"),
                           ([[10 ** 9, "A"]], "inside the clip"),
                           ([], "nonempty set")):
            edited = deepcopy(self.project)
            edited["mouth_overrides"] = {"milo_reply_01": self.override(edits)}
            with self.assertRaisesRegex(ValueError, msg):
                cartoon.prepare(LIB, edited, 320, 180)
        edited = deepcopy(self.project)
        edited["mouth_overrides"] = {"mum_call_01": self.override([[0, "A"]])}
        with self.assertRaisesRegex(ValueError, "not a dialogue clip with generated lipsync"):
            cartoon.prepare(LIB, edited, 320, 180)

    def test_rig_without_a_shape_is_refused(self):
        edited = deepcopy(self.project)
        edited["refs"]["milo"] = "cast/milo@1"  # F0 rig: no mouth_a..mouth_f
        with self.assertRaisesRegex(ValueError, "missing drawing 'mouth_[a-fx]'"):
            cartoon.prepare(LIB, edited, 320, 180, pinned=False)

    def test_override_and_cues_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "speech.json"
            shutil.copy(FIXTURE / "speech.json", path)
            sibling = path.with_suffix(".override-tmp")
            sibling.write_text("keep")
            at = self.item()["lipsync"]["cues"][1][0]
            run = lambda *a: subprocess.run([sys.executable, "-B", "-m", "director.speech", *map(str, a)],
                                            cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(run("override", LIB, path, "milo_reply_01", at, "E").returncode, 0)
            self.assertEqual(sibling.read_text(), "keep")
            bad = run("override", LIB, path, "milo_reply_01", at, "Q")
            self.assertEqual(bad.returncode, 2)
            self.assertIn("unknown mouth shape 'Q'", bad.stderr)
            self.assertEqual(load(path)["mouth_overrides"]["milo_reply_01"]["set"], [[at, "E"]])  # refused edit unwritten
            out = run("cues", LIB, path, "milo_reply_01").stdout.split("\n")
            self.assertIn(f"{at} {at // STEP} E override", out)
            cartoon.prepare(LIB, load(path), 320, 180)
            for bad in ([], {"milo_reply_01": {"audio_sha256": "x", "cues_sha256": "y", "set": [5]}}):
                project = load(FIXTURE / "speech.json")
                project["mouth_overrides"] = bad
                path.write_text(json.dumps(project))
                for args in (("cues",), ("override", at, "A")):
                    out = run(args[0], LIB, path, "milo_reply_01", *args[1:])
                    self.assertEqual(out.returncode, 2, out.stderr)
                    self.assertTrue(out.stderr.startswith("invalid:"), out.stderr)


@unittest.skipUnless(os.environ.get("AETHER_RHUBARB"), "set AETHER_RHUBARB to a Rhubarb 1.14.0 executable")
class RealRhubarb(unittest.TestCase):
    def test_fixture_cues_reproduce_and_import_refuses_overwrite(self):
        for version in (2, 3):
            item = load(LIB / f"dialogue/milo_reply_01/{version}.json")
            wav = LIB / f"dialogue/milo_reply_01/{version}.wav"
            facts = cartoon.clip(wav.read_bytes(), str(wav))
            self.assertEqual(speech.generate(wav, item["script"], facts["rate"], facts["samples"],
                                             item["lipsync"]["recognizer"]),
                             item["lipsync"]["cues"], version)
        with tempfile.TemporaryDirectory() as tmp:
            rights = dict(license="CC0-1.0", author="test", note="SYNTHETIC stand-in")
            wav = LIB / "dialogue/milo_reply_01/2.wav"
            item = speech.import_line(tmp, "dialogue/line@1", wav, "milo", "What biscuit?", rights, "phonetic")
            self.assertEqual(Path(tmp, "dialogue/line/1.wav").read_bytes(), wav.read_bytes())
            self.assertEqual(item["lipsync"]["cues"], load(LIB / "dialogue/milo_reply_01/2.json")["lipsync"]["cues"])
            with self.assertRaises(FileExistsError):
                speech.import_line(tmp, "dialogue/line@1", wav, "milo", "What biscuit?", rights, "phonetic")


if __name__ == "__main__":
    unittest.main()
