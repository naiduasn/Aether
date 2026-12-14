"""Production timing, failure recovery and comparison invariants."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from engine import core
from examples.integration import benchmark as b
from examples.integration import gpu, recovery


class Metrics(unittest.TestCase):
    def test_invalid_samples_stay_unavailable(self):
        self.assertEqual(gpu.gpu_seconds(b"warning\nGPU 0.125000\n", 1), 0.125)
        for line in [
            b"",
            b"GPU ",
            b"GPU bad",
            b"GPU nan",
            b"GPU inf",
            b"GPU 0",
            b"GPU -1",
            b"GPU 1.1",
            b"GPU .2\nGPU .1",
        ]:
            self.assertIsNone(gpu.gpu_seconds(line, 1))

    def test_fresh_only(self):
        row = {
            "part": "motion",
            "reused": False,
            "seconds": 2,
            "gpu_s": None,
            "native_s": 1,
            "exr_s": 0.1,
        }
        scene = gpu.scenes([row, dict(row, reused=True, seconds=100)])["motion"]
        self.assertEqual(scene["seconds"], {"median": 2, "p95": 2, "n": 1})
        self.assertEqual(scene["gpu_s"]["n"], 0)
        self.assertEqual(gpu.distribution(range(1, 21))["p95"], 19)

    def test_partition(self):
        for n in b.COUNTS:
            ranges = b.chunks(431, 440, n)
            self.assertEqual(len(ranges), n)
            self.assertEqual(
                [f for span in ranges for f in range(*span)], list(range(431, 440))
            )
        for n in (0, 3, 4):
            with self.assertRaises(ValueError):
                b.chunks(0, 3, n)

    def test_order_and_witness(self):
        def row(f, part, witness=False):
            return {
                "frame": f,
                "provenance": {"part": part},
                "witness": witness,
                "reused": False,
                "pixels": "abc",
                "sha256": "def",
                "key": part,
            }

        a, w, i = row(431, "motion"), row(432, "motion", True), row(432, "world")

        def check(rows):
            report = {
                "spec": {
                    "range": [431, 433],
                    "batch": 1,
                    "shared": {"width": 1920, "height": 804, "spp": 2, "seed": 15},
                },
                "rows": rows,
            }
            return b.ordered([report], [(431, 433)], 1)

        self.assertEqual(check([a, w, i]), [a, w, i])
        for rows in (
            [a, i],
            [a, i, w],
            [a, w, i, i],
            [a, dict(w, pixels="x"), i],
            [a, w, dict(i, sha256="x")],
            [dict(a, reused=True), w, i],
        ):
            with self.assertRaises(ValueError):
                check(rows)
        for field in ("pixels", "sha256", "key"):
            self.assertNotEqual(
                b.identities([a]), b.identities([dict(a, **{field: "new"})])
            )

    def test_rotated_trials_and_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:

            def trial(root, windows, count):
                return {
                    "processes": count,
                    "elapsed_s": 4 / count,
                    "incoming": 8,
                    "incoming_fps": 2 * count,
                }, ["same"]

            with (
                patch.object(b, "trial", side_effect=trial),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                root = Path(tmp) / "valid"
                b.compare(root, b.SMOKE, 3)
                report = json.loads((root / "comparison.json").read_bytes())
                self.assertEqual(
                    [r["processes"] for r in report["trials"]],
                    [1, 2, 4, 2, 4, 1, 4, 1, 2],
                )
                self.assertEqual(report["summary"]["4"]["speedup"], 4)
            bad = Path(tmp) / "bad"
            with (
                patch.object(
                    b, "trial", side_effect=[trial(None, None, 1), ({}, ["different"])]
                ),
                contextlib.redirect_stdout(io.StringIO()),
                self.assertRaisesRegex(ValueError, "differs from serial"),
            ):
                b.compare(bad, b.SMOKE, 1)
            self.assertFalse((bad / "comparison.json").exists())

    def test_failed_child_reaps_siblings(self):
        failed, active = Mock(), Mock()
        failed.poll.return_value = 1
        with (
            patch.object(b, "launch", side_effect=[failed, active]),
            self.assertRaises(RuntimeError),
        ):
            b.window(Path("test"), [(0, 1), (1, 2)])
        active.terminate.assert_called_once()
        active.wait.assert_called_once()

    @unittest.skipUnless(core.HOST.exists(), "make build/core first")
    def test_failed_join_resume_and_plain_match(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            root = Path(temp)
            cache = root / "profile"
            original = core.publish_frame

            def fail(path, *args):
                if list(cache.glob("*/frame.json")):
                    raise ValueError("injected failure")
                return original(path, *args)

            with (
                patch.object(core, "publish_frame", fail),
                self.assertRaisesRegex(ValueError, "injected failure"),
            ):
                gpu.profile(cache, [432, 433])
            self.assertFalse((cache / "ready.jsonl").exists())
            resumed = gpu.profile(cache, [432, 433])
            warm = gpu.profile(cache, [432, 433])
            self.assertEqual([r["reused"] for r in resumed["rows"]], [True, False])
            self.assertTrue(resumed["rows"][1]["gpu_s"] > 0)
            self.assertEqual(warm["scenes"], {})
            self.assertTrue(all(r["gpu_s"] is None for r in warm["rows"]))
            plain = root / "plain"
            recovery.run(plain, recovery.plan([432, 433]), 2, 15, 1, 0, False)
            rows = [
                json.loads(line)
                for line in (plain / "ready.jsonl").read_bytes().splitlines()
            ]
            self.assertEqual(b.identities(rows), b.identities(resumed["rows"]))
            self.assertEqual(b.identities(rows), b.identities(warm["rows"]))
