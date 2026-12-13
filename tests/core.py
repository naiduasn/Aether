"""Opt-in Apple silicon proof. All caches, edits and interrupted files stay in scratch."""

import json
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from struct import pack, unpack
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

from engine import core, linear


class Core(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.scene = self.root / "scene.json"
        for path in Path("examples/firstlight").iterdir():
            if path.is_file():
                shutil.copy(path, self.root)
        self.timeline = self.root / "windward.json"
        shutil.copy("director/windward.json", self.timeline)
        self.base = self.export("base")

    def export(self, name, *edit):
        directory = self.root / name
        subprocess.run(
            [
                sys.executable,
                "-S",
                "director/timeline.py",
                self.timeline,
                *edit,
                "--export",
                directory,
            ],
            check=True,
            capture_output=True,
        )
        return directory / "aether.json"

    def command(self, *opts, start=514, end=515, cache="cache", handoff=None):
        return [
            sys.executable,
            "-S",
            "-m",
            "engine.core",
            self.scene,
            handoff or self.base,
            self.timeline,
            self.root / cache,
            str(start),
            str(end),
            "--width",
            "128",
            "--height",
            "56",
            "--spp",
            "13",
            *opts,
        ]

    def render(self, *opts, **kw):
        output = subprocess.check_output(self.command(*opts, **kw))
        return [json.loads(line) for line in output.splitlines()]

    def frame(self, row, cache="cache"):
        return self.root / cache / row["key"] / "linear.exr"

    def test_recovery(self):
        # Stop the actual driver between readback and rename of frame two.
        hook = """
from engine import core
import os, signal
replace = core.Path.replace
def stop(self, dst):
    if dst.name == 'linear.exr' and list(dst.parent.parent.glob('*/frame.json')):
        os.kill(os.getpid(), signal.SIGKILL)
    return replace(self, dst)
core.Path.replace = stop
core.main()
"""
        settings = {"start": 520, "end": 523}
        opts = ["--spp", "1024"]
        start = perf_counter()
        control = self.render(*opts, cache="control", **settings)
        print("1024 spp control seconds", perf_counter() - start, flush=True)
        cmd = self.command(*opts, **settings)
        killed = subprocess.run(cmd[:2] + ["-c", hook] + cmd[4:], check=False, capture_output=True)
        self.assertEqual(killed.returncode, -signal.SIGKILL, killed.stderr)
        self.assertEqual(len(list((self.root / "cache").glob("*/linear.exr"))), 1)
        resumed = self.render(*opts, **settings)
        self.assertEqual([r["reused"] for r in resumed], [True, False, False])
        for expected, actual in zip(control, resumed):
            self.assertEqual(
                linear.read(self.frame(expected, "control"), 128, 56),
                linear.read(self.frame(actual), 128, 56),
            )
        print("decoded SHA-256", [r["pixels"] for r in resumed])
        path = self.frame(resumed[1])
        original = path.read_bytes()
        path.write_bytes(original[:-4] + pack("<f", 100))
        repaired = self.render(*opts, **settings)
        self.assertEqual([r["reused"] for r in repaired], [True, False, True])
        self.assertEqual(path.read_bytes(), original)
        pixels, _ = linear.read(path, 128, 56)
        self.assertGreater(max(memoryview(pixels).cast("f")), 1)
        # Independent caches ensure neither comparison can hit the control.
        for batch in ("7", "1"):
            (row,) = self.render(*opts, "--batch", batch, start=521, end=522, cache=batch)
            self.assertEqual(self.frame(row, batch).read_bytes(), original)

    def test_viewer_rejects_incomplete_or_inconsistent_render(self):
        rows = self.render(start=514, end=517)
        log = self.root / "frames.jsonl"
        output = self.root / "preview.mp4"
        cmd = [sys.executable, "-S", "examples/firstlight/view.py", self.root / "cache", log, output]

        def refuse(items, reason):
            log.write_text("".join(json.dumps(row) + "\n" for row in items))
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(reason, result.stderr)
            self.assertFalse(output.exists())

        refuse([], "empty frame log")
        refuse(rows[:-1], "expected 3 frames")
        refuse(rows + rows, "expected 3 frames")
        refuse([rows[0], rows[0], rows[2]], "expected frame 515")
        other = self.render("--mix", ".2", start=514, end=517)
        refuse([rows[0], other[1], rows[2]], "same render")
        other = self.render("--seed", "16", start=514, end=517)
        refuse([rows[0], other[1], rows[2]], "inconsistent render settings")
        record = self.frame(rows[1]).with_name("frame.json")
        original = record.read_bytes()
        data = json.loads(original)
        data["key"]["fps"] = [25, 1]
        record.write_text(json.dumps(data))
        refuse(rows, "frame 515 input key mismatch")
        record.write_bytes(original)
        self.frame(rows[1]).write_bytes(b"broken")
        refuse(rows, "frame 515 checksum mismatch")

    def test_retime(self):
        early = self.export("early", "--set", "sunrise", "21.10")
        settings = {"start": 468, "end": 480}
        base = self.render(**settings)
        moved = self.render(handoff=early, **settings)
        changed = [r["frame"] for r in moved if not r["reused"]]
        self.assertEqual(changed, list(range(470, 480)))
        self.assertEqual(
            changed, [r["frame"] for r, prev in zip(moved, base) if r["pixels"] != prev["pixels"]]
        )
        print("retimed", changed)
        self.render(start=560, end=561)
        self.assertTrue(self.render(start=560, end=561, handoff=early)[0]["reused"])
        for option, value in [("--mix", ".2"), ("--grade", "night"), ("--batch", "3")]:
            rows = self.render(option, value, **settings)
            self.assertTrue(all(r["reused"] for r in rows))
            self.assertNotEqual(rows[0]["provenance"], base[0]["provenance"])
        # An audio binding edit changes the full source revision only.
        timeline = json.loads(self.timeline.read_text())
        next(c for c in timeline["bindings"] if c["id"] == "sound.gong")["offsets_seconds"] = [
            "-0.012"
        ]
        self.timeline.write_text(json.dumps(timeline))
        audio = self.render(handoff=self.export("audio"), **settings)
        self.assertTrue(all(r["reused"] for r in audio))
        self.assertNotEqual(audio[0]["provenance"]["timeline"], base[0]["provenance"]["timeline"])

    def test_dependencies(self):
        (row,) = self.render()
        for option, value in [
            ("seed", "23"),
            ("spp", "12"),
            ("camera", ".09"),
            ("width", "129"),
            ("height", "57"),
            ("shutter", ".9"),
        ]:
            (other,) = self.render("--" + option, value)
            self.assertFalse(other["reused"])
            self.assertNotEqual(other["pixels"], row["pixels"])
        for name, new in [
            ("scene.json", None),
            ("lake.metal", None),
            ("pines.txt", b"0"),
            ("ridgeline.txt", b"0 " * 32),
        ]:
            path = self.root / name
            original = path.read_bytes()
            path.write_bytes(new or original + b"\n")
            (other,) = self.render()
            self.assertFalse(other["reused"])
            if new:
                self.assertNotEqual(other["pixels"], row["pixels"])
            path.write_bytes(original)
        doc = json.loads(self.base.read_text())
        doc["cues"]["light.daylight"]["offsets_seconds"][0] = [-7, 5]
        doc["cues"]["light.daylight"]["points"][0].update(seconds=[20, 1], frame=480)
        doc["cues"]["light.daylight"]["frame_range"][0] = 480
        self.base.write_text(json.dumps(doc))
        (changed,) = self.render()
        self.assertFalse(changed["reused"])
        self.assertNotEqual(changed["pixels"], row["pixels"])

    def test_renderer_identity(self):
        args = SimpleNamespace(width=128, height=56, camera=0.0, seed=15, spp=13, shutter=0.5)
        doc = json.loads(self.base.read_text())

        def key(identity, build):
            with patch.object(core.subprocess, "check_output", side_effect=[identity, build]):
                return core.snapshot(self.scene, doc, args)[0]

        base = key(b"GPU A math=0", "OS A")
        self.assertNotEqual(base, key(b"GPU B math=0", "OS A"))
        self.assertNotEqual(base, key(b"GPU A math=1", "OS A"))
        self.assertNotEqual(base, key(b"GPU A math=0", "OS B"))
        identity = subprocess.check_output([core.HOST, "--identity"])
        for field in (b"MSL=", b"math=", b"clang=", b"flags="):
            self.assertIn(field, identity)

    def test_invalid_cache(self):
        (row,) = self.render()
        path = self.frame(row)
        record = path.with_name("frame.json")
        original = path.read_bytes()
        for invalid in (original[:100], original.replace(b"box2i", b"box3i")):
            path.write_bytes(invalid)
            self.assertFalse(self.render()[0]["reused"])
            self.assertEqual(path.read_bytes(), original)
        record.unlink()
        self.assertFalse(self.render()[0]["reused"])
        record.write_bytes(b"{")
        self.assertFalse(self.render()[0]["reused"])
        self.assertTrue(self.render()[0]["reused"])

    def test_sampler(self):
        # Philox4x32-10 zero vector, then counter lanes that used to alias
        # under additive pixel + sample indexing.
        (self.root / "lake.metal").write_text("""
float3 shade(Sample s, texture2d<float>, device const float*, uint) {
    Sample t = s;
    t.pixel = 0;
    t.index = 1;
    return float3(random01(s,0),random01(s,1),random01(t,0));
}
""")
        (row,) = self.render(
            "--width", "2", "--height", "1", "--seed", "0", "--spp", "1", start=0, end=1
        )
        b0, b1, g0, _g1, r0, r1 = unpack("<6f", linear.read(self.frame(row), 2, 1)[0])
        self.assertEqual(r0, (0x6627E8D5 >> 8) / 2**24)
        self.assertEqual(g0, (0xE169C58D >> 8) / 2**24)
        self.assertEqual(b0, b1)
        self.assertNotEqual(b0, r1)

    def test_absolute_time(self):
        (self.root / "lake.metal").write_text("""
float3 shade(Sample s, texture2d<float>, device const float*, uint) {
    return float3(s.seconds, random01(s,2), s.ramp);
}
""")
        for n, d in [(24, 1), (24000, 1001), (30000, 1001)]:
            timeline = json.loads(self.timeline.read_text())
            timeline["fps"] = [n, d]
            self.timeline.write_text(json.dumps(timeline))
            handoff = self.export(str(n))
            opts = ["--width", "1", "--height", "1", "--spp", "1", "--shutter", "3/5"]
            rows = self.render(*opts, handoff=handoff, start=512, end=515)
            (solo,) = self.render(*opts, handoff=handoff, cache="solo")
            self.assertFalse(solo["reused"])
            self.assertEqual(solo["pixels"], rows[-1]["pixels"])
            ramp, jitter, seconds = unpack("<fff", linear.read(self.frame(solo, "solo"), 1, 1)[0])
            expected = (514 + 0.2 + jitter * 0.6) * d / n
            self.assertAlmostEqual(seconds, expected, delta=2e-6)
            u = max(0, min(1, (expected - 19.9) / 2.95))
            self.assertAlmostEqual(ramp, u * u * (3 - 2 * u), delta=1e-6)
            print(n, d, seconds, expected)

    def test_rejections(self):
        warning = self.export("warning", "--set", "sunrise", "21.90")
        for command in [
            self.command(handoff=warning),
            self.command("--batch", "9"),
            self.command("--spp", "0"),
            self.command("--camera", "nan"),
            self.command("--shutter", "2"),
            self.command(start=-1),
            self.command(end=865),
        ]:
            bad = subprocess.run(command, check=False, capture_output=True)
            self.assertEqual(bad.returncode, 2)
            self.assertFalse(bad.stdout)
        self.assertFalse((self.root / "cache").exists())
        doc = json.loads(self.base.read_text())
        for change in [
            {"track": "resonance"},
            {"fps": [1, 0]},
            {"export_version": 2},
            {"warnings": None},
            {"frames": 863},
        ]:
            with self.assertRaises(ValueError):
                core.clock(doc | change, "light.daylight")
        path = self.root / "bad.exr"
        with path.open("wb") as f:
            linear.write(f, pack("<fff", -0.1, 0.5, 5), 1, 1)
        data = path.read_bytes()
        for invalid in (
            data[:-1],
            data + b"x",
            data[:-4] + pack("<f", float("nan")),
            data.replace(b"B\0\2", b"B\0\1"),
            data.replace(b"box2i", b"box3i"),
        ):
            path.write_bytes(invalid)
            with self.assertRaises(ValueError):
                linear.read(path, 1, 1)
        path.write_bytes(data)
        with self.assertRaises(ValueError):
            linear.read(path, 2, 1)


if __name__ == "__main__":
    unittest.main()
