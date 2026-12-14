"""Clock and negative controls. No GPU, score, audio assets or FFmpeg needed."""

import csv
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from director.sync import load, read
from director.timeline import export, resolve
from director.verify import checksum

from .assemble import sound, verify
from .check import cadence, check_movie
from .handoff import load_pack
from .run import HERE, PIN, SOURCE, ranges


class Film(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        export(resolve(read(SOURCE), source=SOURCE.name), self.root / "cut")
        self.cut, _ = load(self.root / "cut", False, PIN)

    @unittest.skipUnless(shutil.which("ffprobe"), "requires ffprobe")
    def test_published_movie(self):
        check_movie(HERE / "proof", self.cut)

    @unittest.skipUnless(shutil.which("clang++"), "requires C++17")
    def test_aim_is_opt_in(self):
        from examples.lastdrop.check import motion
        from examples.lastdrop.run import export as export_camera

        export_camera(self.root)
        a = motion(self.root)
        export_camera(self.root, tracked=True)
        b = motion(self.root)
        self.assertEqual(a["paths"], b["paths"])
        changed = [
            i
            for i, (x, y) in enumerate(
                zip(a["camera_knots"], b["camera_knots"], strict=True)
            )
            if x != y
        ]
        self.assertEqual(changed, list(range(291, 588)))

    def test_published_pack(self):
        root = HERE / "proof"
        load_pack(root)
        report = read(root / "picture.json")
        self.assertEqual(report["revision"], PIN)
        self.assertEqual(report["frames_sha256"], checksum(root / "frames.csv"))
        with (root / "frames.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(
            [(int(row["frame"]), row["renderer"]) for row in rows],
            [
                (i, name)
                for name, (a, b, _) in ranges(self.cut).items()
                for i in range(a, b)
            ],
        )

    def test_partition(self):
        self.assertEqual(
            ranges(self.cut),
            {
                "motion": (0, 432, 456),
                "world": (432, 1016, 1032),
                "atmosphere": (1016, 1440, 1440),
            },
        )
        with self.assertRaisesRegex(ValueError, "stale export"):
            load(self.root / "cut", False, "0" * 64)
        self.cut["cues"]["world"]["frame_range"][0] += 1
        with self.assertRaisesRegex(ValueError, "range"):
            ranges(self.cut)

    def test_contact(self):
        self.cut["cues"]["drop.contact"]["points"][0]["frame"] = 264
        with self.assertRaisesRegex(ValueError, "drop.contact"):
            ranges(self.cut)

    def test_sound(self):
        spans = self.cut["cues"]
        self.assertEqual(spans["fall"]["frame_range"], [192, 263])
        self.assertEqual(spans["orbital.silence"]["frame_range"], [1300, 1324])
        self.assertEqual(spans["reveal"]["points"][0]["frame"], 1324)
        handoff = sound(self.cut)
        cues = handoff["cues"]
        self.assertEqual(cues["slide"], [0, 384000])
        self.assertEqual(cues["fall"], [384000, 526000])
        for name in ("piano", "splash", "drop.contact", "ripple.first"):
            self.assertEqual(cues[name], [526000])
        self.assertEqual(cues["drop.impact"], [528000])
        self.assertEqual(
            [
                cues[k][0]
                for k in (
                    "storm",
                    "cloud",
                    "thunder",
                    "breakthrough",
                    "space",
                    "reveal",
                )
            ],
            [1920000, 1952000, 1992000, 2057000, 2360000, 2648000],
        )
        self.assertEqual(
            cues["discharge"][0] + handoff["thunder"]["delay_samples"],
            cues["thunder"][0],
        )
        self.assertEqual(cues["orbital.silence"], [2600000, 2648000])

    def test_cadence(self):
        probe = {
            "streams": [
                {
                    "codec_name": "h264",
                    "width": 960,
                    "height": 402,
                    "pix_fmt": "yuv420p",
                    "time_base": "1/48",
                    "duration_ts": 2880,
                }
            ],
            "format": {"tags": {"comment": PIN}},
            "frames": [{"pts": 2 * i, "duration": 2} for i in range(1440)],
        }
        cadence(probe, self.cut)
        probe["frames"][432]["pts"] -= 2
        with self.assertRaisesRegex(ValueError, "PTS 432"):
            cadence(probe, self.cut)

    @patch("examples.integration.assemble.SIZE", 1)
    def test_tail_and_receipts(self):
        plan = {"a": (0, 2, 3), "b": (2, 4, 4)}
        records = {}
        for name, data in (("a", b"123"), ("b", b"34")):
            path = self.root / (name + ".rgba")
            trace = self.root / (name + ".trace")
            path.write_bytes(data)
            trace.write_bytes(b"")
            a, b, c = plan[name]
            records[name] = {
                "frames": [a, b],
                "handle": [b, c],
                "revision": PIN,
                "rgba_sha256": checksum(path),
                "trace_sha256": checksum(trace),
            }
        verify(self.root, plan, records)
        path.write_bytes(b"44")
        with self.assertRaisesRegex(ValueError, "raw b"):
            verify(self.root, plan, records)
        records["b"]["rgba_sha256"] = checksum(path)
        with self.assertRaisesRegex(ValueError, "handle mismatch"):
            verify(self.root, plan, records)
        records["b"]["revision"] = "old"
        with self.assertRaisesRegex(ValueError, "revision"):
            verify(self.root, plan, records)
