"""End-to-end review-master tests. Use separate processes across the resume boundary."""

from array import array
from fractions import Fraction
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from director.markers import Pulse
from director.sync import read
from director.timeline import Clock, resolve
from director.pulse import SOURCE
from director.verify import coverage, probe


ROOT = Path(__file__).resolve().parents[1]
PIN = "53529c2401a6be8ff57a08501c1b7e4903a5cb606834c2cac7d0d1881f6ff391"


class Intervals(unittest.TestCase):
    def test_ordered_exact_partition(self):
        for track in ("frames", "samples"):
            for spans in ([], [(0, 4)], [(0, 2), (3, 5)], [(0, 3), (2, 5)],
                          [(0, 2), (0, 2), (2, 5)], [(2, 5), (0, 2)], [(0, 6)],
                          [(False, 5)], [(0, 2.0), (2, 5)], [(0, 0), (0, 5)]):
                rows = [dict(start=a, stop=b, revision=PIN, sha256="0" * 64) for a, b in spans]
                with self.subTest(track=track, spans=spans), self.assertRaises(ValueError):
                    coverage(rows, 5, PIN, track)

    def test_silence_and_missing_markers(self):
        markers = Pulse(resolve(read(SOURCE)), 2)
        markers.audio(71999, bytes(6) + b"\x01\x00")
        rows = markers.report()
        self.assertEqual(rows[-1]["first_nonzero_sample"], 72000)
        self.assertFalse(rows[-1]["passed"])
        self.assertEqual(rows[0]["diagnosis"], "missing")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class Master(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cli(self, module, *args, status=0):
        result = subprocess.run([sys.executable, "-S", "-m", "director." + module, *args],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr if status == 2 else result.stdout

    def check(self, folder, *, status=0, pin=PIN, ledger=None, movie=None):
        output = self.cli("verify", folder / "cut", movie or folder / "pulse.mov",
                          ledger or folder / "ledger.json", "--expected-revision", pin,
                          "--pulse", status=status)
        return output if status == 2 else json.loads(output)

    def test_resume(self):
        a, b = self.root / "fresh", self.root / "split"
        self.cli("pulse", a, "fresh")
        self.cli("pulse", b, "pause")
        saved = {name: (b / name).read_bytes() for name in ("frames", "samples")}
        self.cli("pulse", b, "resume")
        fresh, split = self.check(a), self.check(b)
        self.assertTrue(fresh["passed"] and split["passed"])
        self.assertEqual(fresh["observations"], split["observations"])
        self.assertEqual(split["fps"], [24000, 1001])
        for key, end in (("frames", 48), ("samples", 96096)):
            self.assertEqual([r["stop"] for r in split["source_intervals"][key]], [end // 2, end])
            data = (b / key).read_bytes()
            self.assertTrue(data.startswith(saved[key]))
            self.assertEqual(data, (a / key).read_bytes())
        contact, flash, strike, thunder, silence = split["observations"]
        self.assertEqual([r["observed"] for r in (contact, flash, strike, thunder)],
                         [[8], [20], [18000], [54004]])
        self.assertEqual(thunder["observed_delay_samples"], [12002])
        self.assertEqual(silence["expected_silent_samples"], [72000, 96096])
        self.assertIn("stale export", self.check(b, pin="wrong", status=2))
        ledger = read(b / "ledger.json")
        ledger["samples"][1]["revision"] = "stale"
        (b / "ledger.json").write_text(json.dumps(ledger))
        self.assertIn("samples[1] revision", self.check(b, status=2))

    def test_bad_checkpoint_does_not_append_picture(self):
        b = self.root / "split"
        self.cli("pulse", b, "pause")
        saved = (b / "frames").read_bytes()
        samples = b / "samples"
        samples.write_bytes(b"x" + samples.read_bytes()[1:])
        self.assertIn("checksum", self.cli("pulse", b, "resume", status=2))
        self.assertEqual(saved, (b / "frames").read_bytes())
        self.assertFalse((b / "pulse.mov").exists())

    def test_late_despite_valid_source_hashes(self):
        a, b = self.root / "fresh", self.root / "late"
        self.cli("pulse", a, "fresh")
        self.cli("pulse", b, "fresh", "--late")
        self.assertEqual((a / "cut/manifest.json").read_bytes(), (b / "cut/manifest.json").read_bytes())
        # Reproduce just the Windward correlation criterion, with the clean MOV as reference.
        def mono(folder):
            raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", folder / "pulse.mov",
                                           "-ac", "1", "-ar", "12000", "-f", "s16le", "-"])
            return array("h", raw)

        x, y = mono(a), mono(b)
        correlation = sum(i*j for i, j in zip(x, y, strict=True)) / math.sqrt(
            sum(i*i for i in x) * sum(j*j for j in y))
        self.assertGreater(correlation, 0.985)
        failure = self.check(b, status=1)
        self.assertFalse(failure["passed"])
        self.assertEqual(failure["hash_mismatches"], [])
        row, = [r for r in failure["observations"] if not r["passed"]]
        self.assertEqual((row["cue"], row["diagnosis"], row["delta"]), ("thunder", "late", [1]))
        self.assertEqual(row["expected_seconds"], [13501, 12000])
        self.assertEqual(row["observed_seconds"], [[10801, 9600]])
        wrong = self.check(b, ledger=a / "ledger.json", status=1)
        self.assertEqual(wrong["hash_mismatches"][0]["unit"], "sample")
        self.assertEqual(wrong["observations"], failure["observations"])

    def test_duplicate_frame_and_reordered_audio_with_valid_pts(self):
        a = self.root / "master"
        self.cli("pulse", a, "fresh")
        bad = a / "bad.mov"
        # Replace frame 6 with 5, swap stereo channels without touching the clock.
        subprocess.run(["ffmpeg", "-v", "error", "-i", a / "pulse.mov",
                        "-filter_complex", "[0:v]split[a][b];[a][b]freezeframes=first=6:last=6:replace=5",
                        "-af", "pan=stereo|c0=c1|c1=c0", "-c:v", "png", "-c:a", "pcm_s16le",
                        bad], check=True)
        result = self.check(a, movie=bad, status=1)
        self.assertEqual([r["unit"] for r in result["hash_mismatches"]], ["frame", "sample"])

    def test_movie_revision_and_timestamps(self):
        a = self.root / "fresh"
        self.cli("pulse", a, "fresh")
        movie = a / "pulse.mov"
        other = a / "stale.mov"
        subprocess.run(["ffmpeg", "-v", "error", "-i", movie, "-c", "copy",
                        "-metadata", "comment=wrong", other], check=True)
        self.assertIn("movie revision", self.check(a, movie=other, status=2))
        raw = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                       "-show_frames", "-show_format", "-of", "json", movie])
        clock = Clock(Fraction("2.002"), Fraction(24000, 1001), 48000)
        for track in ("audio", "video"):
            for field in ("pts", "duration"):
                info = json.loads(raw)
                frames = [f for f in info["frames"] if f["media_type"] == track]
                frames[2][field] = frames[1]["pts"] if field == "pts" else 1
                result = subprocess.CompletedProcess([], 0, stdout=json.dumps(info), stderr=b"")
                with patch("director.verify.subprocess.run", return_value=result):
                    with self.assertRaisesRegex(ValueError, track):
                        probe(movie, clock, PIN)
