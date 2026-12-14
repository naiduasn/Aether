"""Run the real-film controls only with an explicit LASTDROP_REVIEW_PACK."""

from copy import deepcopy
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from director import encoded, late


PACK = os.environ.get("LASTDROP_REVIEW_PACK")
PIN = "3ccce360f387c6d8354f83b00436ddeea571105bbd86e1c971f650cc05077007"
OLD = "ca29576d3964f1194a224bb335755046fee999e616ea5625166eea8414c9d89f"
ROOT = Path(__file__).resolve().parents[1]
PICTURE = ROOT / "examples/integration/proof/flight.mp4"


class Timing(unittest.TestCase):
    def test_aac(self):
        packets = [dict(pts=i, dts=i, duration=min(1024, 1536-i))
                   for i in (-1024, 0, 1024)]
        frames = [dict(pts=i, duration=n, nb_samples=n, channels=2)
                  for i, n in [(0, 1024), (1024, 512)]]
        packets[0]["side_data_list"] = [dict(side_data_type="Skip Samples", skip_samples=1024,
                                             discard_padding=0)]
        packets[2]["side_data_list"] = [dict(side_data_type="Skip Samples", skip_samples=0,
                                             discard_padding=512)]
        self.assertEqual(encoded.audio(packets, frames, 1536), 0)
        for i, changes in [(0, dict(side_data_list=[])), (1, dict(pts=1)),
                           (1, dict(side_data_list=packets[0]["side_data_list"])),
                           (2, dict(duration=1024)), (2, dict(side_data_list=packets[0]["side_data_list"]))]:
            bad = deepcopy(packets)
            bad[i].update(changes)
            with self.subTest(i=i, changes=changes), self.assertRaises(ValueError):
                encoded.audio(bad, frames, 1536)
        for changes in (dict(pts=1023), dict(channels=1), dict(nb_samples=511), dict(nb_samples=1024)):
            with self.assertRaises(ValueError):
                encoded.audio(packets, [frames[0], dict(frames[1], **changes)], 1536)
        del packets[2]["side_data_list"]
        frames[1]["nb_samples"] = 1024
        self.assertEqual(encoded.audio(packets, frames, 1536), 512)
        with self.assertRaises(ValueError):
            encoded.audio(packets, frames[:-1], 1536)

    def test_picture(self):
        frames = [dict(pts=i*512, duration=512, width=960, height=402) for i in range(2)]
        src = dict(streams=[dict(extradata_hash="config")],
                   packets=[dict(data_hash="a"), dict(data_hash="b")])

        def check(rows, dst):
            with patch.object(encoded, "probe", side_effect=[src, dst]):
                encoded.video("movie", "original", dict(time_base="1/12288"), rows,
                              dict(fps=[24, 1], frames=2))

        check(frames, src)
        for rows in (frames[:-1], frames[::-1], [frames[0]]*2,
                     [dict(frames[0], duration=511), frames[1]]):
            with self.assertRaises(ValueError):
                check(rows, src)
        for dst in (dict(src, packets=src["packets"][::-1]),
                    dict(src, packets=src["packets"][:1]*2),
                    dict(src, streams=[dict(extradata_hash="other")])):
            with self.assertRaises(ValueError):
                check(frames, dst)

    def test_old_revision_even_with_unchanged_media(self):
        info = {"format": {"tags": {"comment": OLD}}}
        with patch.object(encoded, "probe", return_value=info), self.assertRaisesRegex(
                ValueError, "movie revision"):
            encoded.mux(None, None, None)

    def test_confidence_and_direction(self):
        rng = random.Random(7)
        signal = [rng.uniform(-.2, .2) for _ in range(12000)]
        for lag in (0, -101, 93):
            search = [0.] * (200+lag) + signal + [0.] * (200-lag)
            result = encoded.match(signal, search, 200)
            self.assertEqual(result["lag"], lag)
            self.assertEqual(result["ok"], lag == 0)
        for x in ([0.] * 12000, [.1] * 12000, [.1, -.1]*6000, [v/1000 for v in signal]):
            result = encoded.match(x, [0.]*200 + x + [0.]*200, 200)
            self.assertIsNone(result["lag"])
            self.assertFalse(result["ok"])
        for gain in (0, .25, -1):
            self.assertFalse(encoded.match(signal, [0.]*200 + [v*gain for v in signal]
                                           + [0.]*200, 200)["ok"])

    def test_hush(self):
        cues = dict(storm=15000, thunder=15000, splash=15000, reveal=78000)
        cues["orbital.silence"] = [30000, 78000]
        master = [.1]*60000 + [0.]*96000 + [.1]*30000
        decoded = master.copy()
        with patch.object(encoded, "match", return_value=dict(lag=0, ok=True)):
            decoded[60000] = .00001
            self.assertTrue(encoded.compare(master, decoded, cues)["ok"])
            decoded[80001] = .00001
            result = encoded.compare(master, decoded, cues)
            self.assertFalse(result["ok"])
            self.assertEqual(result["silence"]["first_violation"], 40000)
            master[60000] = 1e-7
            with self.assertRaisesRegex(ValueError, "exact zero"):
                encoded.compare(master, decoded, cues)


@unittest.skipUnless(PACK, "set LASTDROP_REVIEW_PACK to the independent R1.0 preview")
class Film(unittest.TestCase):
    def test_local_slip(self):
        pack = Path(PACK).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            defect = Path(tmp) / "late.mp4"
            late.delay(pack, defect)
            for movie, status in ((pack / "lastdrop.mp4", 0), (defect, 1)):
                result = subprocess.run([sys.executable, "-S", str(ROOT / "director/encoded.py"),
                                         str(movie), "--pack", str(pack), "--picture", str(PICTURE),
                                         "--trusted-pcm-sha256", PIN], capture_output=True)
                self.assertEqual(result.returncode, status, result.stderr or result.stdout)
                report = json.loads(result.stdout)
                self.assertGreater(report["global_correlation"], .995)
                self.assertTrue(report["silence"]["ok"])
                if status == 0:
                    self.assertTrue(report["coverage"]["ok"])
                    self.assertLessEqual(report["stems"]["max_error_pcm24_steps"], 1.5)
                    for name, start in (("splash", 526000), ("thunder", 1992000)):
                        match = report["effects"][name]
                        self.assertTrue(match["confident"])
                        self.assertEqual((match["expected"], match["observed"]), (start, start))
                self.assertEqual(set(report["mix_windows"]),
                                 {"contact", "storm", "thunder", "fade", "reveal"})
                self.assertEqual(report["mix_windows"]["contact"]["expected"], 526000)
                for name, window in report["mix_windows"].items():
                    lag = 960 if status and name == "thunder" else 0
                    self.assertEqual(window["ok"], lag == 0)
                    for ch in window["channels"]:
                        self.assertEqual(ch["observed"], window["expected"] + lag)

    def test_retagged_movie(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "stale.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(Path(PACK) / "lastdrop.mp4"),
                            "-map", "0", "-c", "copy", "-metadata", "comment=" + OLD, str(old)],
                           check=True)
            with self.assertRaisesRegex(ValueError, "movie revision"):
                encoded.mux(old, PICTURE, None)

    def test_changed_display_aspect_with_identical_packets(self):
        cut = encoded.resolve(encoded.read_json(encoded.TIMELINE))
        with tempfile.TemporaryDirectory() as tmp:
            square = Path(tmp) / "square.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(Path(PACK) / "lastdrop.mp4"),
                            "-map", "0", "-c", "copy", "-aspect:v", "1:1", str(square)],
                           check=True)
            with self.assertRaisesRegex(ValueError, "display geometry"):
                encoded.mux(square, PICTURE, cut)

    def test_substitutions(self):
        cut = encoded.resolve(encoded.read_json(encoded.TIMELINE))
        pack = Path(PACK)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = folder / "production-report.json"
            sheet = folder / "production-cues.csv"
            shutil.copyfile(pack / report.name, report)
            with self.assertRaisesRegex(ValueError, "master receipt"):
                encoded.sources(folder, "0"*64, cut)
            sheet.write_bytes((pack / sheet.name).read_bytes().replace(b"72000,", b"72001,"))
            with self.assertRaisesRegex(ValueError, "cue sheet"):
                encoded.sources(folder, PIN, cut)
            shutil.copyfile(pack / sheet.name, sheet)
            master = folder / "lastdrop-master.wav"
            shutil.copyfile(pack / master.name, master)
            with master.open("r+b") as f:
                f.seek(-6, 2)
                value = f.read(1)[0]
                f.seek(-1, 1)
                f.write(bytes([value ^ 1]))
            with self.assertRaisesRegex(ValueError, "master PCM"):
                encoded.sources(folder, PIN, cut)
            with self.assertRaisesRegex(ValueError, "original picture"):
                encoded.review(None, pack / "lastdrop.mp4", folder, PIN)
