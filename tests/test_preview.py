"""Offline checks for director.preview: no GPU, no FFmpeg, no instruments, no real library.

A fixture library is written to a temporary folder. director.connected.prepare is replaced by a stand-in that
returns what the contract promises, so these tests pin preview's side of it. Score tests need Resonance's
dependencies and skip without them.
"""

import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from director import preview

BASE = preview.sha(preview.ROOT / "engine/base.metal")
AETHERLIB = f'''
from pathlib import Path
class Invalid(ValueError):
    pass
class Package:
    def __init__(self, root, extensions):
        self.root, self.extensions = root, list(extensions)
        self.manifest = {{"id": "fixture", "version": "0.0.1", "engine": {{"base_metal_sha256": "{BASE}"}}}}
def check_package(root, extensions=()):
    if (Path(root) / "broken").exists():
        raise Invalid("fixture package is broken")
    return Package(root, extensions)
'''
LOCK = {"package": "fixture", "version": "0.0.1", "digest": "sha256:" + "0" * 64, "components": {}}


def fake_prepare(project, lib, pkg, width, pinned=True, **options):
    if pinned and project.get("library") != LOCK:
        raise lib.Invalid("library pin differs from the package")
    events = {k: {"seconds": [int(v * 2), 2], "frame": round(v * project["fps"]), "cue_sample": round(v * 48000)}
              for k, v in project.get("cues", {}).items()}
    schedule = {"events": events, "width": width} if events else {}
    if "camera" in project.get("connected", {}):
        schedule["camera"] = dict(options, ranges=[])
    return {"metal": "// scene\n", "sound": [], "controls": {}, "lock": LOCK,
            "schedule": schedule}


class Preview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "lib/tools").mkdir(parents=True)
        (self.dir / "lib/tools/aetherlib.py").write_text(AETHERLIB)
        self.project = self.dir / "shot.json"
        self.data = {"title": "Shot", "fps": 24, "duration_s": 12, "sample_rate": 48000, "library": LOCK,
                     "cues": {"gust": 3, "contact": 7}, "instances": []}
        self.project.write_text(json.dumps(self.data))
        patch = mock.patch("director.connected.prepare", fake_prepare, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.tmp.cleanup)

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = preview.main([str(self.dir / "lib"), str(self.project), str(self.dir / "out"), *args])
        return code, out.getvalue(), err.getvalue()

    def test_duplicate_keys_and_nan_are_refused(self):
        for text in ('{"fps": 24, "fps": 25}', '{"a": {"b": 1, "b": 2}}',
                     '{"duration_s": NaN}', '{"duration_s": 1e999}'):
            self.project.write_text(text)
            with self.assertRaises(ValueError):
                preview.load_project(self.project)
            self.assertEqual(self.run_main("--check")[0], 2)

    def test_invalid_clock_or_missing_inputs_write_nothing(self):
        for seconds in (0.1333, 1e308):
            self.project.write_text(json.dumps(dict(self.data, fps=30, sample_rate=11025, duration_s=seconds)))
            self.assertEqual(self.run_main("--check")[0], 2)
        self.project.write_text(json.dumps(self.data))
        self.assertEqual(self.run_main("--check", "--expect", str(self.dir / "missing"))[0], 2)
        self.project.unlink()
        self.assertEqual(self.run_main("--check")[0], 2)
        self.assertFalse((self.dir / "out").exists())

    @unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("resonance"), "needs Resonance")
    def test_receipt_uses_input_snapshot_and_requires_success(self):
        self.project.write_bytes((json.dumps(dict(self.data, duration_s=1, cues={})) + "\r\n").encode())
        original = preview.sha(self.project)

        def edit_during_export(*args):
            self.project.write_text(json.dumps(dict(self.data, title="Next edit")))
            Path(args[-1][-1]).write_bytes(b"mock preview")
            return 402

        with mock.patch.object(preview, "metal_check"), mock.patch.object(preview, "build", return_value="build"), \
                mock.patch.object(preview, "render", side_effect=edit_during_export), \
                mock.patch.object(preview, "decoded", side_effect=[{"failures": ["drift"]}, {"failures": []}]), \
                mock.patch.object(preview.subprocess, "check_output", return_value="ffmpeg test"):
            receipt = self.dir / "out/receipt.json"
            source = self.project.read_bytes()
            self.assertEqual(self.run_main()[0], 1)
            self.assertFalse(receipt.exists())
            self.project.write_bytes(source)
            self.assertEqual(self.run_main()[0], 0)
            self.assertNotEqual(original, preview.sha(self.project))
            self.assertEqual(json.loads(receipt.read_text())["project"]["sha256"], original)

    @unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("resonance"), "needs Resonance")
    def test_directed_receipt_tracks_the_requested_output(self):
        data = dict(self.data, duration_s=1, cues={}, connected={"camera": {}})
        self.project.write_text(json.dumps(data))

        def fake_render(*args):
            Path(args[-1][-1]).write_bytes(b"mock preview")
            return 540

        with mock.patch.object(preview, "metal_check"), mock.patch.object(preview, "build", return_value="build"), \
                mock.patch.object(preview, "render", side_effect=fake_render), \
                mock.patch.object(preview, "decoded", return_value={"failures": []}), \
                mock.patch.object(preview.subprocess, "check_output", return_value="ffmpeg test"):
            code, _, err = self.run_main("--aspect", "16:9", "--samples", "5", "--shutter", ".2", "--seeks")
        self.assertEqual(code, 0, err)
        receipt = json.loads((self.dir / "out/receipt.json").read_text())
        self.assertEqual(receipt["camera"], dict(height=540, samples=5, shutter=.2, verify_seeks=True, ranges=[]))

    @unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("resonance"), "needs Resonance")
    def test_cached_range_preserves_encoder_input_and_receipt(self):
        self.project.write_text(json.dumps(dict(self.data, duration_s=1, cues={})))
        data = bytes(range(256)) * (64 * 64 * 4 * 6 // 256)
        calls = []

        def render(scene, aspect, fps, width, first, end, samples, shutter, args):
            calls.append((first, end))
            if args[-1].endswith(".rgba"):
                Path(args[-1]).write_bytes(data)
            else:
                Path(args[-1]).write_bytes(b"encoded")
            return 64

        def encode(cmd, stdin, check):
            self.assertEqual(stdin.read(), data)
            self.assertTrue(check)
            Path(cmd[-1]).write_bytes(b"encoded")

        with mock.patch.object(preview, "metal_check"), mock.patch.object(preview, "build", return_value="build"), \
                mock.patch.object(preview, "git", return_value="head"), mock.patch.object(preview, "render", render), \
                mock.patch("director.picture_cache.renderer_identity", return_value="fixture"), \
                mock.patch.object(preview, "decoded", return_value={"failures": []}) as decode, \
                mock.patch.object(preview.subprocess, "run", side_effect=encode), \
                mock.patch.object(preview.subprocess, "check_output", return_value="fixture"):
            for name in ("baseline", "cold", "warm"):
                args = [str(self.dir / "lib"), str(self.project), str(self.dir / name),
                        "--width", "64", "--aspect", "1:1", "--frames", "6:12"]
                if name != "baseline":
                    args.extend(["--cache", str(self.dir / "cache"), "--expect", str(self.dir / "baseline/receipt.json")])
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(preview.main(args), 0)
            self.assertEqual(calls, [(6, 12), (6, 12)])
            self.assertEqual(decode.call_count, 3)
            timing = preview.load_project(self.dir / "warm/timing.json")
            self.assertEqual((timing["score_cache"], timing["reused_frames"]), ("cached", 6))

    def test_check_writes_schedule_and_plan_without_rendering(self):
        with mock.patch.object(preview, "render") as render, mock.patch.object(preview, "build") as build:
            code, out, _ = self.run_main("--check", "--frames", "144:216")
        self.assertEqual(code, 0)
        render.assert_not_called(), build.assert_not_called()
        self.assertIn("frames 144:216", out)
        self.assertIn("1 scheduled events in range", out)
        schedule = json.loads((self.dir / "out/schedule.json").read_text())
        self.assertEqual(schedule["events"]["contact"]["frame"], 168)
        self.assertEqual(json.loads((self.dir / "out/plan.json").read_text())["lock"], LOCK)

    def test_stale_pin_and_broken_package_fail_before_render(self):
        self.data["library"] = dict(LOCK, digest="sha256:" + "1" * 64)
        self.project.write_text(json.dumps(self.data))
        code, _, err = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("pin differs", err)
        (self.dir / "lib/broken").touch()
        self.assertEqual(self.run_main("--check")[0], 2)

    def test_lock_pins_and_keeps_other_fields(self):
        del self.data["library"]
        self.project.write_text(json.dumps(self.data))
        self.assertEqual(self.run_main("--check")[0], 2)
        code, out, _ = self.run_main("--lock")
        self.assertEqual((code, out.strip()), (0, LOCK["digest"]))
        locked = json.loads(self.project.read_text())
        self.assertEqual(locked, dict(self.data, library=LOCK))
        self.assertEqual(self.run_main("--check")[0], 0)

    def test_legacy_schedule_has_no_events(self):
        del self.data["cues"]
        self.project.write_text(json.dumps(self.data))
        code, out, _ = self.run_main("--check")
        self.assertEqual(code, 0)
        self.assertIn("0 scheduled events", out)

    def test_engine_base_must_match_package(self):
        lib = preview.library(self.dir / "lib")
        with mock.patch.object(preview, "library", return_value=lib), \
                mock.patch.object(preview, "sha", return_value="other"):
            with self.assertRaisesRegex(ValueError, "base_metal_sha256"):
                preview.prepare(self.dir / "lib", self.data, 960)

    def test_preserves_accepted_output(self):
        out = self.dir / "out"
        out.mkdir()
        (out / "receipt.json").write_text("{}")
        self.assertEqual(self.run_main("--check")[0], 2)
        self.assertFalse((out / "scene.metal").exists())

    def test_renderer_arguments_and_encoding_pipe(self):
        self.assertEqual(preview.frame_height(960, (160, 67)), 402)
        self.assertEqual(preview.frame_height(640, (640, 401)), 402)
        with mock.patch.object(preview.subprocess, "Popen") as popen, \
                mock.patch.object(preview.subprocess, "run") as encoder:
            process = popen.return_value.__enter__.return_value
            process.wait.return_value = 0
            scene = Path("relative/scene.metal")
            height = preview.render(scene, (160, 67), 24, 960, 144, 216, 2, None, ["test.mp4"])
            self.assertEqual(height, 402)
            self.assertEqual(popen.call_args.args[0], [
                preview.BINARY, scene.resolve(), "160", "67", "24", "960", "144", "216", "2", "-"])
            self.assertIn("960x402", encoder.call_args.args[0])
            self.assertIs(encoder.call_args.kwargs["stdin"], process.stdout)
            process.stdout.__exit__.assert_called_once()

    def test_frame_range(self):
        self.assertEqual(preview.frame_range(None, 288, 24, 48000), (0, 288))
        self.assertEqual(preview.frame_range("72:144", 288, 24, 48000), (72, 144))
        for bad in ("144:72", "0:289", "-1:10"):
            with self.assertRaises(ValueError):
                preview.frame_range(bad, 288, 24, 48000)
        with self.assertRaises(ValueError):
            preview.frame_range("1:2", 288, 24, 44100)  # 1837.5 samples per frame

    def test_events_in_range_are_relative(self):
        schedule = {"events": {"contact": {"frame": 192, "cue_sample": 384000, "seconds": [8, 1]},
                               "gust": {"frame": 96, "cue_sample": 192000, "seconds": [4, 1]}}}
        got = preview.in_range(schedule, 144, 216, 24, 48000)
        self.assertEqual(list(got), ["contact"])
        self.assertEqual((got["contact"]["range_frame"], got["contact"]["range_sample"]), (48, 96000))

    def test_stems(self):
        self.assertEqual(preview.stem_of({"call": "resonance.sampler", "instance": "a"}), "music")
        self.assertEqual(preview.stem_of({"call": "resonance.foley.wind", "instance": "a"}), "ambience")
        self.assertEqual(preview.stem_of({"call": "resonance.foley.impact", "instance": "a"}), "effects")
        self.assertEqual(preview.stem_of({"call": "resonance.foley.impact", "instance": "a", "stem": "ambience"}), "ambience")
        with self.assertRaises(ValueError):
            preview.stem_of({"call": "resonance.foley.impact", "instance": "a", "stem": "reverb"})


@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("resonance"), "needs Resonance")
class Score(unittest.TestCase):
    PLAN = [
        {"instance": "tap", "call": "resonance.foley.impact", "args": {"intensity": 0.5}, "start_sample": 48000,
         "end_sample": 60000, "fade_in_samples": 0, "fade_out_samples": 240, "gain_db": -6, "seed": 1},
        {"instance": "air", "call": "resonance.foley.wind", "args": {"intensity": 0.3, "seconds": 2.0},
         "start_sample": 0, "end_sample": 96000, "fade_in_samples": 4800, "fade_out_samples": 4800,
         "gain_db": -12, "seed": 2},
    ]

    def test_stems_are_separate_and_repeatable(self):
        import soundfile as sf

        with tempfile.TemporaryDirectory() as tmp:
            mix, report = preview.score(self.PLAN, 3, 48000, None, Path(tmp) / "a")
            again, _ = preview.score(self.PLAN, 3, 48000, None, Path(tmp) / "b")
            self.assertTrue(report["passed"])
            tap = report["onsets"][0]
            self.assertEqual(tap["scheduled_sample"], 48000)
            self.assertGreaterEqual(tap["onset_sample"], 48000)
            self.assertEqual(mix.tobytes(), again.tobytes())
            stems = {k: sf.read(v)[0] for k, v in report["files"].items()}
            self.assertEqual(set(stems), {"effects", "music", "ambience"})
            self.assertFalse(stems["music"].any())
            self.assertFalse(stems["effects"][:48000].any())  # the tap starts at its scheduled sample
            self.assertTrue(stems["effects"][48000:48100].any())
            self.assertTrue(stems["effects"][59760:59999].any())
            self.assertFalse(stems["effects"][59999:].any())  # fade ends inside [48000, 60000)
            self.assertTrue(stems["ambience"][:48000].any())
            self.assertFalse(stems["ambience"][96000:].any())

    def test_silent_score_and_pan(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            silent, _ = preview.score([], 1, 48000, None, Path(tmp) / "silent")
            self.assertTrue(np.all(silent == 0))
            mix, _ = preview.score([dict(self.PLAN[0], pan=1)], 2, 48000, None, Path(tmp) / "pan")
            self.assertFalse(mix[:, 0].any())
            self.assertTrue(mix[:, 1].any())

    def test_sampled_music_needs_instruments(self):
        plan = [{"instance": "n", "call": "resonance.sampler", "instrument": "pf", "gain_db": 0, "notes": [],
                 "samples_sha256": preview.sha(preview.SAMPLES_JSON)}]
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "--instruments"):
            preview.score(plan, 1, 48000, None, Path(tmp))


if __name__ == "__main__":
    unittest.main()
