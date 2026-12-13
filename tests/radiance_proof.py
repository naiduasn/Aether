"""Proof tooling uses NumPy, unlike the renderer regression suite."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from examples.radiance import bake, motion, proof, run, soak


class Proof(unittest.TestCase):
    def test_interrupted_bake_can_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "shot"
            with (
                patch.object(run, "bake", side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                run.prepare(root)
            self.assertFalse(root.exists())
            with patch.object(run, "bake", return_value=np.ones((256, 256))):
                run.prepare(root)
            self.assertTrue((root / "clock/aether.json").is_file())
            self.assertEqual(np.loadtxt(root / "flux.txt").shape, (256, 256))
            with self.assertRaises(FileExistsError):
                run.prepare(root)

    def test_energy_and_repeatability(self):
        a = bake.bake(batches=2)
        self.assertTrue(np.array_equal(a, bake.bake(batches=2)))
        self.assertTrue(np.isfinite(a).all())
        self.assertGreaterEqual(a.min(), 0)
        self.assertGreater(a.max(), 3)
        self.assertLess(a.sum() / 4096, np.pi)

        self.assertFalse(np.array_equal(a, bake.bake(seed=83, batches=2)))
        self.assertFalse(np.array_equal(a, bake.bake(height=0.50, batches=2)))

    def test_soak_wrap_and_duration(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(soak.subprocess, "run") as child,
            patch.object(soak, "perf_counter", side_effect=range(200)),
        ):
            child.side_effect = [
                SimpleNamespace(
                    stdout=json.dumps({"frame": i % 48, "reused": False}),
                    stderr="GPU 0.8",
                )
                for i in range(49)
            ]
            out = io.StringIO()
            with redirect_stdout(out):
                soak.soak(Path(folder), seconds=49)
            self.assertEqual(len(out.getvalue().splitlines()), 50)
            self.assertTrue(out.getvalue().splitlines()[-1].startswith("48,0,1,"))
            with self.assertRaises(ValueError):
                soak.soak(Path(folder), seconds=0)

    def test_signed_changes(self):
        a = np.array([255, 0, 255], dtype=np.float32)
        self.assertEqual(motion.changes(a)[1:], (255, 255))

    def test_bad_pts_or_tags(self):
        stream = {
            "width": 960,
            "height": 402,
            "time_base": "1/24",
            "avg_frame_rate": "24/1",
            "duration_ts": 48,
            "color_transfer": "bt470m",
            "color_space": "bt709",
            "color_primaries": "bt709",
            "pix_fmt": "yuv420p",
        }
        frames = [{"pts": i} for i in range(48)]
        with patch.object(
            proof.subprocess,
            "check_output",
            side_effect=lambda _: json.dumps({"streams": [stream], "frames": frames}),
        ):
            proof.verify("movie")
            frames[17]["pts"] = 16
            with self.assertRaises(ValueError):
                proof.verify("movie")
            frames[17]["pts"] = 17
            stream["color_transfer"] = "unknown"
            with self.assertRaises(ValueError):
                proof.verify("movie")

    def test_failed_child_with_all_receipts(self):
        with patch.object(run.subprocess, "Popen") as popen:
            child = popen.return_value.__enter__.return_value
            child.returncode = 1
            child.stdout = [json.dumps({"frame": i, "reused": False}) for i in range(2)]
            with self.assertRaises(RuntimeError):
                run.render(Path("."), 64, end=2)

    def test_short_or_mixed_log(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "1024.json").write_text("[]")
            with self.assertRaises(ValueError):
                proof.encode(root, 1024)
            cache = root / "cache" / "fixture"
            cache.mkdir(parents=True)
            (cache / "frame.json").write_text(
                json.dumps({"key": {"spp": 1024, "fps": [24, 1]}})
            )
            row = {"key": "fixture", "frame": 0, "provenance": {"range": [0, 48]}}
            (root / "1024.json").write_text(json.dumps([row] * 48))
            with self.assertRaises(ValueError):
                list(proof.sequence(root, 1024))
            self.assertFalse((root / "focus-1024.mp4").exists())


if __name__ == "__main__":
    unittest.main()
