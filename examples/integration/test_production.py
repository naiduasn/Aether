"""Opt-in recovery and preview parity checks. Requires build/core and Metal."""

import json
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from engine import core, linear
from examples.atmosphere.run import HERE as AIR
from examples.motion.profile import Motion

from . import production
from .production import HERE, flight, render, scene


class Production(unittest.TestCase):
    def test_preview(self):
        parts = json.loads((HERE / "proof/picture.json").read_bytes())["parts"]
        for name, part in parts.items():
            code = flight(scene(name, Motion())) + (AIR / "preview.metal").read_text()
            self.assertEqual(core.digest(code.encode()), part["metal_sha256"])

    def test_bounds(self):
        for key, value in (("spp", 0), ("spp", 65), ("batch", 3), ("scale", 3)):
            with self.assertRaises(ValueError):
                list(render(None, [0], **{key: value}))
        with self.assertRaises(ValueError):
            list(render(None, [0, 1440]))

    @unittest.skipUnless(core.HOST.exists(), "make build/core first")
    def test_linear_gain(self):
        # Change the sample return itself. No exposure or quantization on either path.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def samples():
                for row in render(root, [0, 589, 1040], scale=1, spp=2):
                    self.assertFalse(row["reused"])
                    path = root / row["key"] / "linear.exr"
                    raw, _ = linear.read(path, 960, 402)
                    yield np.frombuffer(raw, "<f")

            baseline = list(samples())
            gain = production.RETURN.replace("return col;", "return 8. * col;")
            with patch.object(production, "RETURN", gain):
                for before, after in zip(baseline, samples(), strict=True):
                    self.assertGreater(after.max(), 1)
                    np.testing.assert_array_equal(after, before * 8)

    @unittest.skipUnless(core.HOST.exists(), "make build/core first")
    def test_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "resume"
            # Crash after validating the second EXR, before publishing it.
            hook = """
import os, signal
from examples.integration import production as p
replace = p.Path.replace
def stop(self, dst):
    if dst.name == 'linear.exr' and list(dst.parent.parent.glob('*/frame.json')):
        os.kill(os.getpid(), signal.SIGKILL)
    return replace(self, dst)
p.Path.replace = stop
p.main()
"""
            frames = [263, 432, 589, 1016, 1439]
            killed = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    hook,
                    cache,
                    *map(str, frames),
                    "--scale",
                    "1",
                    "--spp",
                    "3",
                ],
                check=False,
                capture_output=True,
            )
            self.assertEqual(killed.returncode, -signal.SIGKILL, killed.stderr)
            self.assertEqual(len(list(cache.glob("*/linear.exr"))), 1)

            def run(folder, ids, **kw):
                return list(render(folder, ids, scale=1, spp=3, **kw))

            resumed = run(cache, frames)
            self.assertEqual([r["reused"] for r in resumed], [True] + [False] * 6)
            self.assertEqual([r["frame"] for r in resumed if r["witness"]], [432, 1016])
            fresh = run(root / "fresh", frames, batch=2)
            for a, b in zip(resumed, fresh, strict=True):
                self.assertEqual(a["key"], b["key"])
                self.assertEqual(a["pixels"], b["pixels"])
                self.assertEqual(
                    (cache / a["key"] / "linear.exr").read_bytes(),
                    (root / "fresh" / b["key"] / "linear.exr").read_bytes(),
                )

            folder = cache / resumed[0]["key"]
            path = folder / "linear.exr"
            raw = path.read_bytes()
            path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
            bad = cache / resumed[-1]["key"] / "frame.json"
            stale = json.loads(bad.read_bytes())
            stale["key"]["seed"] += 1
            stale.pop("seal")
            core.publish_json(bad, dict(stale, seal=core.digest(core.encode(stale))))
            fixed = run(cache, [263, 589, 1439])
            self.assertEqual([r["reused"] for r in fixed], [False, True, False])
            self.assertEqual(path.read_bytes(), raw)
            self.assertFalse(run(cache, [263], seed=16)[0]["reused"])
            self.assertTrue(run(cache, [263], batch=2)[0]["reused"])
