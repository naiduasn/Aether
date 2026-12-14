"""Offline integration checks for scored sequence cache reuse and receipts."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from director import preview, sequence


FPS, RATE, WIDTH = 4, 8000, 64
RANGE = "5:17"


class SyntheticEncoder:
    """Capture the actual RGBA passed by sequence_media.mux."""

    def __init__(self, command, **kwargs):
        path = Path(command[-1])

        class Output(io.BytesIO):
            def close(self):
                if not self.closed:
                    path.write_bytes(self.getvalue())
                super().close()

        self.stdin = Output()
        self.returncode = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stdin.close()

    def wait(self):
        return self.returncode


class SequenceCache(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
            import soundfile as sf
            from resonance import pcm_sha256, write
            from resonance.studio import export
        except ImportError:
            self.skipTest("needs the Resonance environment")
        self.np, self.sf = np, sf
        self.pcm_sha256, self.write, self.export_stems = pcm_sha256, write, export
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.cache = self.root / "cache"
        self.edit_path = self.root / "edit.json"
        self.score_calls = []
        self.render_calls = []
        self.decode_drift = False

        for name, picture, tone, duration in (
            ("a", 20, 1, 4), ("b", 120, 2, 4), ("c", 180, 1, 5),
        ):
            project = dict(fps=FPS, sample_rate=RATE, duration_s=duration,
                           picture=picture, tone=tone)
            (self.root / f"{name}.json").write_text(json.dumps(project))

        cut = dict(kind="cut", frames=0, audio="incoming")
        dissolve = dict(kind="dissolve", frames=3, audio="crossfade")
        continuity = dict(camera="reset", subjects={})
        self.clips = [
            dict(id="a", project="a.json", first=4, end=12),
            dict(id="b", project="b.json", first=9, end=15,
                 transition=dissolve, continuity=continuity),
            dict(id="a_repeat", project="a.json", first=10, end=14,
                 transition=cut, continuity=continuity),
            dict(id="c", project="c.json", first=2, end=5,
                 transition=cut, continuity=continuity),
        ]
        self.write_edit()
        self.enterContext(patch.object(preview, "prepare", self.compose))
        self.enterContext(patch.object(preview, "library", return_value=self.root))
        self.enterContext(patch.object(preview, "score", self.score))
        self.enterContext(patch.object(preview, "render", self.render))
        self.enterContext(patch.object(preview, "decoded", self.decoded))
        self.enterContext(patch.object(preview, "metal_check"))
        self.enterContext(patch.object(preview, "build", return_value="fixture-build"))
        self.enterContext(patch.object(preview, "git", return_value="fixture-head"))
        self.enterContext(patch("director.picture_cache.renderer_identity", return_value="fake"))
        self.enterContext(patch("subprocess.Popen", SyntheticEncoder))
        self.enterContext(patch("subprocess.check_output", return_value="fixture ffmpeg"))

    def write_edit(self):
        self.edit_path.write_text(json.dumps(dict(sequence=1, clips=self.clips)))

    @staticmethod
    def compose(root, project, width, *, aspect, samples, shutter):
        sound = [dict(call="resonance.foley.fixture", instance=f'tone-{project["tone"]}',
                      start_sample=42, tone=project["tone"])]
        return None, dict(controls={}, schedule={}, sound=sound, metal=str(project["picture"]),
                          lock={"digest": "fixture"}), []

    def waveform(self, tone, seconds, rate=RATE):
        t = self.np.arange(round(seconds * rate), dtype=self.np.float64)
        return self.np.column_stack((tone / 16 + t / 2**19, -tone / 16 + t / 2**20))

    def score(self, sound, seconds, rate, instruments, folder):
        event, = sound
        tone = event["tone"]
        self.score_calls.append((tone, seconds, rate))
        wave = self.waveform(tone, seconds, rate)
        stems = self.export_stems(folder, {"effects": wave}, wave, rate)
        stems["onsets"] = [dict(instance=event["instance"], scheduled_sample=42,
                                onset_sample=43, contribution_sha256=sha256(wave.tobytes()).hexdigest())]
        return wave, stems

    @staticmethod
    def pixels(level):
        return bytes((level, level, level, 255)) * (WIDTH * WIDTH)

    def render(self, scene, aspect, fps, width, first, end, samples, shutter, arguments):
        picture = int(scene.read_text())
        self.render_calls.extend((picture, frame) for frame in range(first, end))
        Path(arguments[-1]).write_bytes(
            b"".join(self.pixels(picture + frame) for frame in range(first, end)))

    def decoded(self, movie, wav, frames, fps, width, height, rate):
        self.assertEqual(movie.stat().st_size, frames * width * height * 4)
        self.assertEqual(self.sf.info(wav).frames, frames * (rate // fps))
        return dict(failures=[], drift=self.decode_drift, frames=frames)

    def run_cli(self, name, *, frames=RANGE, cache=False, expect=None, status=0):
        self.score_calls.clear()
        self.render_calls.clear()
        out = self.root / name
        args = [str(self.root), str(self.edit_path), str(out), "--width", str(WIDTH),
                "--aspect", "1:1", "--frames", frames]
        if cache:
            args += ["--cache", str(self.cache)]
        if expect is not None:
            args += ["--expect", str(expect)]
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            result = sequence.main(args)
        self.assertEqual(result, status, err.getvalue())
        return out

    def assert_parity(self, reference, output):
        for name in ("receipt.json", "frames.json", "range.wav", "film.mp4"):
            with self.subTest(artifact=name):
                self.assertEqual((reference / name).read_bytes(), (output / name).read_bytes())
        for path in reference.glob("shot-*/stems/*.wav"):
            self.assertEqual(preview.pcm_sha(path),
                             preview.pcm_sha(output / path.relative_to(reference)))

    def test_uncached_export_scores_once_per_distinct_plan_rate_and_length(self):
        out = self.run_cli("uncached")
        self.assertCountEqual(self.score_calls, [(1, 4, RATE), (2, 4, RATE), (1, 5, RATE)])
        result = preview.load_project(out / "receipt.json")
        sources = result["sources"]
        self.assertEqual(sources["a"]["score_pcm_sha256"], sources["a_repeat"]["score_pcm_sha256"])
        self.assertNotEqual(sources["a"]["score_pcm_sha256"], sources["b"]["score_pcm_sha256"])
        self.assertNotEqual(sources["a"]["score_pcm_sha256"], sources["c"]["score_pcm_sha256"])
        self.assertEqual({key: src["frames"] for key, src in sources.items()},
                         {"a": [9, 12], "b": [9, 15], "a_repeat": [10, 14], "c": [2, 4]})
        levels = [29, 80, 131, 132, 133, 134, 30, 31, 32, 33, 182, 183]
        frames = [self.pixels(level) for level in levels]
        self.assertEqual(json.loads((out / "frames.json").read_text()),
                         [sha256(frame).hexdigest() for frame in frames])
        self.assertEqual(result["rgba_sha256"], sha256(b"".join(frames)).hexdigest())

        a, b, c = self.waveform(1, 4), self.waveform(2, 4), self.waveform(1, 5)
        step = RATE // FPS
        weight = self.np.linspace(0, 1, 3 * step)[:, None]
        overlap = (1 - weight) * a[9 * step:12 * step] + weight * b[9 * step:12 * step]
        samples = self.np.concatenate((overlap, b[12 * step:15 * step],
                                       a[10 * step:14 * step], c[2 * step:4 * step]))
        expected_pcm = self.root / "expected.wav"
        self.write(expected_pcm, samples, RATE)
        self.assertEqual((result["range_pcm_sha256"], result["samples"]), self.pcm_sha256(expected_pcm))

    def test_cold_warm_and_recut_preserve_receipts_and_avoid_repeated_work(self):
        baseline = self.run_cli("baseline")
        expected = baseline / "receipt.json"
        cold = self.run_cli("cold", cache=True, expect=expected)
        self.assert_parity(baseline, cold)
        self.assertCountEqual(self.score_calls, [(1, 4, RATE), (2, 4, RATE), (1, 5, RATE)])
        self.assertCountEqual(self.render_calls, [
            (picture, frame) for picture, first, end in ((20, 9, 14), (120, 9, 15), (180, 2, 4))
            for frame in range(first, end)
        ])
        repeated = self.run_cli("repeated", cache=True, expect=expected)
        self.assert_parity(baseline, repeated)
        self.assertEqual((self.score_calls, self.render_calls), ([], []))

        # Shift the dissolve's incoming trim, and extend the export by one outgoing frame.
        self.clips[1]["first"] = 10
        self.write_edit()
        rejected = self.run_cli("stale-plan", frames="4:16", cache=True, expect=expected, status=2)
        self.assertFalse(rejected.exists())
        self.assertEqual((self.score_calls, self.render_calls), ([], []))

        recut = self.run_cli("recut", frames="4:16", cache=True)
        self.assertEqual((self.score_calls, self.render_calls), ([], [(20, 8)]))
        fresh_recut = self.run_cli("fresh-recut", frames="4:16")
        self.assert_parity(fresh_recut, recut)

        self.decode_drift = True
        changed = self.run_cli("decode-drift", frames="4:16", cache=True,
                               expect=fresh_recut / "receipt.json", status=1)
        self.assertFalse((changed / "receipt.json").exists())
        self.assertEqual((self.score_calls, self.render_calls), ([], []))
