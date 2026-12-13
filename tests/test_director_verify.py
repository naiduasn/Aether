"""End-to-end review-master tests. Use separate processes across the resume boundary."""

from array import array
from fractions import Fraction
from hashlib import sha256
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

    def test_resumed_content_needs_independent_reference(self):
        fresh, split = self.root / "control", self.root / "restart"
        self.cli("pulse", fresh, "fresh")
        self.cli("pulse", split, "pause")
        self.cli("pulse", split, "resume")
        reference = fresh / "report.json"
        reference.write_text(json.dumps(self.check(fresh)))
        self.assertIsNone(self.check(split)["reference_comparison"])

        def compare(movie, ledger, status):
            output = self.cli("verify", split / "cut", movie, ledger, "--pulse",
                              "--expected-revision", PIN, "--reference-report", reference, status=status)
            return json.loads(output)

        ok = compare(split / "pulse.mov", split / "ledger.json", 0)
        self.assertTrue(ok["reference_comparison"]["passed"])
        previous = read(reference)
        reference.write_text(json.dumps(dict(previous, revision="wrong")))
        err = self.cli("verify", split / "cut", split / "pulse.mov", split / "ledger.json",
                       "--expected-revision", PIN, "--reference-report", reference, status=2)
        self.assertIn("reference revision", err)
        reference.write_text(json.dumps(previous))
        # Repeat frame 23 across the splice and invert post-checkpoint thunder.
        # Even an accurate ledger of this faulty render agrees with its MOV.
        rgb = (split / "frames").read_bytes()
        stride = 64 * 64 * 3
        rgb = rgb[:24 * stride] + rgb[23 * stride:-stride]
        pcm = array("h", (split / "samples").read_bytes())
        for i in range(48048 * 2 + 1, len(pcm), 2):
            pcm[i] = -pcm[i]
        ledger = read(split / "ledger.json")
        for key, raw in (("frames", rgb), ("samples", pcm.tobytes())):
            (split / key).write_bytes(raw)
            ledger[key][1]["sha256"] = sha256(raw[len(raw) // 2:]).hexdigest()
        (split / "bad.json").write_text(json.dumps(ledger))
        subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format", "rgb24",
                        "-video_size", "64x64", "-framerate", "24000/1001", "-i", "frames",
                        "-f", "s16le", "-ar", "48000", "-ac", "2", "-i", "samples",
                        "-c:v", "png", "-c:a", "pcm_s16le", "-metadata", f"comment={PIN}",
                        "bad.mov"], cwd=split, check=True)
        bad = compare(split / "bad.mov", split / "bad.json", 1)
        self.assertFalse(bad["passed"])
        self.assertEqual(bad["hash_mismatches"], [])
        self.assertTrue(all(r["passed"] for r in bad["observations"]))
        self.assertEqual(bad["reference_comparison"]["changed_tracks"], ["frames", "samples"])

    def test_generic_pcm24_preserves_low_bits_and_reports_scope(self):
        root = self.root / "pcm24"
        self.cli("pulse", root, "fresh", "--late")
        pcm = (root / "samples").read_bytes()
        # A nonzero low byte distinguishes true packed PCM24 from a PCM16 round trip.
        raw = b"".join(bytes([i % 251]) + pcm[i:i+2] for i in range(0, len(pcm), 2))
        (root / "s24").write_bytes(raw)
        subprocess.run(["ffmpeg", "-v", "error", "-i", "pulse.mov", "-f", "s24le", "-ac", "2",
                        "-ar", "48000", "-i", "s24", "-map", "0:v:0", "-map", "1:a:0",
                        "-c", "copy", "master.mov"], cwd=root, check=True)
        ledger = read(root / "ledger.json")
        ledger["samples"][0]["sha256"] = sha256(raw).hexdigest()
        (root / "ledger.json").write_text(json.dumps(ledger))
        data = json.loads(self.cli("verify", root / "cut", root / "master.mov", root / "ledger.json",
                                   "--expected-revision", PIN))
        self.assertTrue(data["passed"])
        self.assertEqual(data["audio_codec"], "pcm_s24le")
        self.assertEqual(data["decoded_sha256"]["samples"], sha256(raw).hexdigest())
        self.assertEqual(data["cue_checks"], "not_checked")
        self.assertFalse(data["film_approval"])
        self.assertEqual(data["observations"], [])
        self.assertIn("Pulse codec", self.check(root, movie=root / "master.mov", status=2))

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
        shifted = a / "audio-offset.mov"
        subprocess.run(["ffmpeg", "-v", "error", "-i", movie, "-itsoffset", "0.1", "-i", movie,
                        "-map", "0:v", "-map", "1:a", "-c", "copy", shifted], check=True)
        self.assertIn("audio start", self.check(a, movie=shifted, status=2))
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
