"""Proof tooling uses NumPy, unlike the renderer regression suite."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from examples.radiance import bake, proof, run


class Proof(unittest.TestCase):
    def test_interrupted_bake_can_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "shot"
            with patch.object(run, "bake", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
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
