"""Exercise restart and editorial changes without dispatching Metal."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from director.revision import digest
from director.sync import read
from director.timeline import resolve

from . import cache
from .remix import check_mix, preflight
from .run import PIN, SOURCE, ranges, save


def audio_edit():
    data = read(SOURCE)
    next(b for b in data["bindings"] if b["id"] == "cloud")["times_seconds"] = ["40.7"]
    return data


class Cache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.cache = self.base / "cache"
        self.cut = resolve(read(SOURCE))
        self.calls = []
        self.fail = None

    def scratch(self):
        return Path(tempfile.mkdtemp(dir=self.base))

    def test_generated_keys(self):
        # Use the actual Metal composition, texture bake and Motion trajectory.
        def executable(stage, *_args, **_kwargs):
            path = stage / "motion.json"
            path.write_bytes(b"fixture")
            return path

        with (
            patch.object(cache, "build", executable),
            patch.object(cache, "export", executable),
            patch.object(cache, "host_sources", return_value=["host"]),
            patch.object(cache, "hardware", return_value=["gpu"]),
        ):
            before = cache.inputs(self.scratch(), self.cut)
            changed = resolve(audio_edit())
            self.assertNotEqual(changed["revision"], PIN)
            self.assertEqual(before, cache.inputs(self.scratch(), changed))
            with patch.object(
                cache,
                "source",
                return_value=cache.source(cache.Motion()) + "\n// revised\n",
            ):
                after = cache.inputs(self.scratch(), self.cut)
            self.assertEqual([k for k in before if before[k] != after[k]], ["motion"])
            for field in (
                "picture",
                "device",
                "host",
                "sources",
                "camera",
                "raster",
                "metal",
                "texture",
                "trajectory",
                "argv",
            ):
                spec = before["motion"]
                self.assertNotEqual(digest(spec), digest({**spec, field: "changed"}))

    def setup_inputs(self, stage, cut):
        result = {}
        for name, (a, b, c) in ranges(cut).items():
            (stage / name).mkdir()
            result[name] = {
                "part": name,
                "frames": [a, b],
                "handle": [b, c],
                "argv": [name],
                "metal": "base",
            }
        return result

    def dispatch(self, cmd, *, cwd, stdout, check):
        name = cmd[-1]
        self.calls.append(name)
        if name == self.fail:
            stdout.write(b"partial")
            raise RuntimeError("interrupted")
        a, _, c = ranges(self.cut)[name]
        stdout.write(bytes(c - a))
        (cwd / (name + ".trace")).write_bytes(b"trace")

    def run_takes(self, **options):
        with (
            patch.object(cache, "inputs", self.setup_inputs),
            patch.object(cache, "SIZE", 1),
            patch.object(cache, "motion"),
            patch.object(cache, "compare"),
            patch.object(cache.subprocess, "run", self.dispatch),
        ):
            return cache.takes(self.scratch(), self.cache, self.cut, **options)

    def test_restart_and_provenance(self):
        self.fail = "world"
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.run_takes()
        self.fail = None
        self.run_takes()
        self.assertEqual(self.calls, ["motion", "world", "world", "atmosphere"])
        self.cut = resolve(audio_edit())
        self.calls.clear()
        records = self.run_takes(require_hits=True)
        self.assertEqual(self.calls, [])
        for part in records.values():
            self.assertTrue(part["reused"])
            self.assertEqual(part["rendered_revision"], PIN)
            self.assertEqual(part["revision"], self.cut["revision"])

    def test_corruption_is_local(self):
        records = self.run_takes()
        folder = self.cache / records["world"]["input_sha256"]
        for name in ("world.rgba", "world.trace", "take.json"):
            path = folder / name
            path.write_bytes(b"!" + path.read_bytes()[1:])
            self.calls.clear()
            with self.assertRaisesRegex(ValueError, "invalid take: world"):
                self.run_takes(require_hits=True)
            self.assertEqual(self.calls, [])
            self.run_takes()
            self.assertEqual(self.calls, ["world"])

    def test_handles_and_clock(self):
        for end in (432, 1017):
            cut = resolve(read(SOURCE))
            cut["cues"]["motion.handle"]["frame_range"][1] = end
            with self.assertRaisesRegex(ValueError, "handle"):
                ranges(cut)
        self.cut["fps"] = [25, 1]
        with self.assertRaisesRegex(ValueError, "clock"):
            ranges(self.cut)

    def test_reject_silent_or_partially_muted_movie(self):
        master = np.full((36000, 2), 0.1, dtype=np.float32)
        master[:12000] = 0
        self.assertLess(check_mix(master, master * 0.98), 0.03)
        with self.assertRaisesRegex(ValueError, "edited audio mismatch"):
            check_mix(master, np.zeros_like(master))
        edited = master.copy()
        edited[24000:, 1] = 0
        with self.assertRaisesRegex(ValueError, "sample 24000, channel 1"):
            check_mix(master, edited)

    def test_audio_guard(self):
        p = self.base / "production-report.json"
        save(p, {"pack": {"revision": "old"}})
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            preflight(None, None, self.base, "0" * 64)
        with self.assertRaisesRegex(ValueError, "revision"):
            preflight(None, None, self.base, cache.checksum(p))


def exercise(root, cache_dir):
    """Opt-in Metal regression on the real minute. Leave source files untouched."""
    from .__main__ import preview

    root.mkdir()
    timeline = root / "edit.json"
    save(timeline, audio_edit())
    revision = resolve(read(timeline))["revision"]
    preview(root / "sound", cache_dir, timeline, revision)
    sound = read(root / "sound/picture.json")["parts"]
    for part in sound.values():
        if not part["reused"] or part["rendered_revision"] != PIN:
            raise ValueError("expected a warm #21 take")

    prepare = cache.prepare

    def dim_orbit(folder, extra):
        prepare(folder, extra)
        if folder.name == "atmosphere":
            metal = folder / "flight.metal"
            text = metal.read_text()
            anchor = "255. * c + .5"
            if text.count(anchor) != 1:
                raise ValueError("review shader fixture")
            metal.write_text(
                text.replace(
                    anchor,
                    "255. * c * (1. - .08 * smoothstep(50., 55., p.source.w)) + .5",
                )
            )

    with patch.object(cache, "prepare", dim_orbit):
        preview(root / "orbit", cache_dir)
    edited = read(root / "orbit/picture.json")["parts"]
    if [k for k, v in edited.items() if not v["reused"]] != ["atmosphere"]:
        raise ValueError("expected a single Atmosphere miss")
    if [
        k for k, v in edited.items() if v["rgba_sha256"] != sound[k]["rgba_sha256"]
    ] != ["atmosphere"]:
        raise ValueError("unexpected pixel changes")


if __name__ == "__main__":
    import sys

    exercise(*(Path(p).resolve() for p in sys.argv[1:]))
