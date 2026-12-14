"""Shot adapter integration with synthetic buffers and no native or media subprocess."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from director import preview, sequence
from director.sequence_clock import seek


class Sequence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "film.json"
        self.project = self.root / "scene.json"
        self.project.write_text(json.dumps(dict(fps=4, sample_rate=8000, duration_s=4,
                                                cues=dict(before=.5, beat=1.25, after=3))))
        self.data = dict(sequence=1, clips=[
            dict(id="a", project="scene.json", first=4, end=12),
            dict(id="b", project="scene.json", first=9, end=15,
                 transition=dict(kind="dissolve", frames=3, audio="crossfade"),
                 continuity=dict(camera="reset", subjects={}))])
        self.path.write_text(json.dumps(self.data))
        self.options = []

        def compose(root, project, width, *, aspect, samples, shutter):
            self.options.append((width, aspect, samples, shutter))
            return None, dict(controls={}, schedule={}, sound=[], metal="synthetic", lock={"digest": "pin"}), []

        self.enterContext(patch.object(preview, "prepare", compose))
        self.enterContext(patch.object(preview, "library", return_value=None))

    def run_cli(self, name, *opts):
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            return sequence.main([str(self.root), str(self.path), str(self.root / name),
                                  "--width", "64", "--aspect", "1:1", "--shutter", ".4", *opts])

    def test_source_identity_and_global_cues(self):
        self.assertEqual(self.run_cli("out", "--check"), 0)
        report = preview.load_project(self.root / "out/sequence.json")
        self.assertEqual(self.options, [(64, (1, 1), 2, .4)] * 2)
        self.assertEqual(report["shots"]["a"], report["shots"]["b"])
        edit = report["edit"]
        self.assertEqual(edit["clips"][0]["events"], {"beat": dict(frame=1, sample=2000)})
        self.assertEqual(edit["clips"][1]["events"], {"after": dict(frame=8, sample=16000)})
        forward = [seek(edit, i) for i in range(11)]
        for i in [10, 0, 6, 5, 8, 7, 6]:
            self.assertEqual(seek(edit, i), forward[i])

    def test_frame_and_nearest_sample_straddle_a_cut(self):
        self.project.write_text(json.dumps(dict(fps=24, sample_rate=48000, duration_s=2,
                                                cues=dict(edge=.999999, earlier=.99998, exact=1))))
        a, b = self.data["clips"]
        a.update(first=0, end=24)
        b.update(first=24, end=48, transition=dict(kind="cut", frames=0, audio="incoming"))
        self.path.write_text(json.dumps(self.data))
        self.assertEqual(self.run_cli("out", "--check"), 0)
        clips = preview.load_project(self.root / "out/sequence.json")["edit"]["clips"]
        self.assertEqual(clips[0]["events"], dict(edge=dict(frame=23, sample=None),
                                                 earlier=dict(frame=23, sample=47999)))
        self.assertEqual(clips[1]["events"], dict(edge=dict(frame=None, sample=48000),
                                                 exact=dict(frame=24, sample=48000)))

    def test_invalid_inputs_never_publish(self):
        for ref in ["missing.json", "../scene.json", str(self.project), "broken.json"]:
            (self.root / "broken.json").write_text('{"fps":24,"fps":24}')
            self.data["clips"][1]["project"] = ref
            self.path.write_text(json.dumps(self.data))
            self.assertEqual(self.run_cli("out", "--check"), 2)
        self.assertFalse((self.root / "out").exists())

    def test_clock_disagreement_and_bounds(self):
        self.data["clips"][1]["project"] = "other.json"
        self.path.write_text(json.dumps(self.data))
        for change in [dict(fps=5), dict(sample_rate=16000), dict(duration_s=3), dict(fps=True)]:
            other = dict(preview.load_project(self.project), **change)
            (self.root / "other.json").write_text(json.dumps(other))
            self.assertEqual(self.run_cli("out", "--check"), 2)
        self.assertFalse((self.root / "out").exists())

    def test_preserve_prior_output_and_symlinks(self):
        self.assertEqual(self.run_cli("out", "--check"), 0)
        prior = self.root / "out/sequence.json"
        original = prior.read_bytes()
        (self.root / "alias").symlink_to(self.root / "out")
        for name in ("out", "alias"):
            self.assertEqual(self.run_cli(name, "--check"), 2)
            self.assertEqual(prior.read_bytes(), original)

    def test_receipt_binds_source_bytes_and_decode(self):
        try:
            import numpy as np
            from resonance import write
        except ImportError:
            self.skipTest("needs Resonance environment")
        calls = []
        score = np.arange(64000, dtype=float).reshape(-1, 2) / 100000
        self.enterContext(patch.object(preview, "score", return_value=(score, dict(files={}, onsets=[]))))
        self.enterContext(patch.object(preview, "metal_check"))
        self.enterContext(patch.object(preview, "build", return_value="build"))
        self.enterContext(patch.object(preview, "git", return_value="head"))

        def raw(scene, aspect, fps, width, first, end, samples, shutter, args):
            calls.append((first, end, shutter))
            level = 80 if scene.parent.name.endswith("0") else 160
            Path(args[-1]).write_bytes(bytes([level]) * (end - first) * 64 * 64 * 4)

        self.enterContext(patch.object(preview, "render", raw))
        encoder = self.enterContext(patch("subprocess.Popen")).return_value.__enter__.return_value
        encoder.wait.return_value = 0
        self.enterContext(patch("subprocess.check_output", return_value="fixture"))
        failed = []

        def decoded(movie, *args):
            movie.write_bytes(b"fixture")
            return dict(failures=failed)

        self.enterContext(patch.object(preview, "decoded", decoded))
        opts = ("--frames", "5:8")
        self.assertEqual(self.run_cli("out", *opts), 0)
        self.assertEqual(calls, [(9, 12, .4), (9, 12, .4)])
        receipt = self.root / "out/receipt.json"
        result = preview.load_project(receipt)
        expected = b"".join(bytes([n]) * (64 * 64 * 4) for n in [80, 120, 160])
        self.assertEqual(result["rgba_sha256"], sha256(expected).hexdigest())
        self.assertEqual(result["samples"], 6000)
        self.assertEqual(self.run_cli("repeat", *opts, "--expect", str(receipt)), 0)
        failed.append("drift")
        self.assertEqual(self.run_cli("bad", *opts), 1)
        self.assertFalse((self.root / "bad/receipt.json").exists())
        self.project.write_bytes(self.project.read_bytes() + b" ")
        self.assertEqual(self.run_cli("changed", *opts, "--expect", str(receipt)), 2)
        self.assertFalse((self.root / "changed").exists())
