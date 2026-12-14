"""Run with LASTDROP_MASTER to include the Metal join and real ALAC controls."""

import json
import os
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from engine import core

from . import audit_delivery as audit
from . import delivery as d
from . import test_recovery as recovery


class Audit(unittest.TestCase):
    def test_anamorphic_remux(self):
        source = Path(__file__).parent / "proof/contact-hevc.mp4"
        with tempfile.TemporaryDirectory() as tmp:
            movie = Path(tmp) / "squeezed.mp4"
            subprocess.run(
                d.FF
                + [
                    "-i",
                    source,
                    "-c",
                    "copy",
                    "-aspect",
                    "4:3",
                    "-tag:v",
                    "hvc1",
                    movie,
                ],
                check=True,
            )
            with self.assertRaisesRegex(ValueError, "pixel aspect"):
                d.probe(movie, 12, Fraction(24), 24000, first=257)

    def test_fractional_rotation(self):
        source = Path(__file__).parent / "proof/contact-hevc.mp4"
        with tempfile.TemporaryDirectory() as tmp:
            movie = Path(tmp) / "rotated.mp4"
            subprocess.run(
                d.FF
                + [
                    "-display_rotation:v:0",
                    "0.5",
                    "-i",
                    source,
                    "-c",
                    "copy",
                    "-tag:v",
                    "hvc1",
                    movie,
                ],
                check=True,
            )
            with self.assertRaisesRegex(ValueError, "video: unexpected display matrix"):
                d.probe(movie, 12, Fraction(24), 24000, first=257)

    def test_clock_and_tags(self):
        movie = Path(__file__).parent / "proof/contact-hevc.mp4"
        info = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_streams",
                    "-show_frames",
                    "-of",
                    "json",
                    movie,
                ]
            )
        )
        video = [f for f in info["frames"] if f["media_type"] == "video"]
        audio = [f for f in info["frames"] if f["media_type"] == "audio"]
        for target, field, value, label in (
            (video[1], "pts", 0, "frame 258 PTS"),
            (video[2], "sample_aspect_ratio", "2:1", "frame 259 pixel aspect"),
            (
                video[3],
                "side_data_list",
                [{"side_data_type": "Display Matrix", "rotation": 0}],
                "frame 260: unexpected display matrix",
            ),
            (audio[-1], "duration", 1, "audio sample .* duration"),
            (video[-1], "color_transfer", "unknown", "frame 268 color_transfer"),
            (info["streams"][0], "profile", "Main", "profile"),
        ):
            broken = dict(target, **{field: value})
            with (
                patch.dict(target, broken),
                patch.object(
                    subprocess, "check_output", return_value=json.dumps(info).encode()
                ),
                self.assertRaisesRegex(ValueError, label),
            ):
                d.probe(movie, 12, Fraction(24), 24000, first=257)

    @unittest.skipUnless(
        os.getenv("LASTDROP_MASTER"), "set LASTDROP_MASTER to pinned WAV"
    )
    def test_join(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        master = Path(os.environ["LASTDROP_MASTER"])
        clean, resume = root / "clean", root / "resume"
        ready = resume / "ready.jsonl"
        recover = core.recover

        def interrupt(output, key, *args, **kwargs):
            if (key["frame"], key["part"]) == (432, "world"):
                raise KeyboardInterrupt
            return recover(output, key, *args, **kwargs)

        def render(job):
            return recovery.cli(job, "--range", 431, 434, "--spp", 1)

        with (
            patch.object(core, "recover", interrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            render(resume)
        self.assertFalse(ready.exists())
        reports = []
        for job in (clean, resume):
            code, rows, err = render(job)
            self.assertEqual(code, 0, err)
            self.assertEqual(
                [r["reused"] for r in rows], [job == resume] * 2 + [False] * 3
            )
            movie = job.with_suffix(".mp4")
            args = (job, job / "ready.jsonl", master, 431, 434)
            d.export(*args, movie)
            reports.append(audit.audit(*args, movie, 1))
        self.assertEqual(reports[0]["content_sha256"], reports[1]["content_sha256"])
        self.assertEqual(reports[0]["movie_sha256"], reports[1]["movie_sha256"])
        self.assertEqual(reports[1]["content"]["audio"]["samples"], [862000, 868000])

        with self.assertRaisesRegex(ValueError, "settings"):
            audit.audit(*args, movie, 2)
        good = ready.read_bytes()
        ready.write_bytes(b"".join(good.splitlines(True)[i] for i in (0, 2, 3, 4)))
        with self.assertRaisesRegex(ValueError, "schedule row 1"):
            audit.audit(*args, movie, 1)
        ready.write_bytes(good)
        witness = rows[1]
        receipt = (
            resume
            / witness["key"]
            / (core.digest(core.encode(witness["provenance"])) + ".json")
        )
        original = receipt.read_bytes()
        receipt.unlink()
        with self.assertRaisesRegex(ValueError, "432 motion.*receipt"):
            audit.audit(*args, movie, 1)
        self.assertFalse(receipt.exists())
        receipt.write_bytes(original)

        # Keep duration, codec, tags and local timestamps identical.
        silent, shifted = root / "video.mp4", root / "shifted.mp4"
        subprocess.run(d.FF + ["-i", movie, "-an", "-c:v", "copy", silent], check=True)
        cut = d.resolve(d.read(d.SOURCE), source=d.SOURCE.name)
        pcm, _ = d.soundtrack(master, cut, 431, 435)
        d.mux(silent, pcm[6:36006], shifted)
        with self.assertRaisesRegex(ValueError, "decoded PCM"):
            audit.audit(*args, shifted, 1)
        raw, reverse, wrong = (
            root / "reverse.yuv",
            root / "reverse.mp4",
            root / "wrong.mp4",
        )
        with raw.open("wb") as stream:
            for frame in reversed(list(d.pixels(movie))):
                frame.tofile(stream)
        d.encode(raw, reverse, Fraction(24))
        d.mux(reverse, pcm[:36000], wrong)
        with self.assertRaisesRegex(ValueError, "frame 431.*MAE"):
            audit.audit(*args, wrong, 1)
