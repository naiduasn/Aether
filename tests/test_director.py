from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import unittest

from director.timeline import Clock, resolve, seconds, unique_object


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "director/windward.json"


def times(cue):
    return [Fraction(*point["seconds"]) for point in cue["points"]]


class Windward(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.original = resolve(self.data)
        self.before = self.original["cues"]
        self.after = resolve(self.data, ("sunrise", "21.90"))["cues"]

    def test_cli(self):
        command = [sys.executable, "-S", ROOT / "director/timeline.py", FIXTURE]
        grid = []
        for edit, exact, frame, sample in [
            ([], [107, 5], 513, 1027200),
            (["--set", "sunrise", "21.90"], [219, 10], 525, 1051200),
        ]:
            result = json.loads(subprocess.check_output(command + edit + ["--json"]))
            self.assertEqual((result["frames"], result["samples_per_channel"]), (864, 1728000))
            self.assertEqual(result["cues"]["sunrise"]["points"], [
                {"seconds": exact, "frame": frame, "cue_sample": sample}
            ])
            grid.append(result["cues"]["sound.grid"])
            table = subprocess.check_output(command + edit, text=True)
            self.assertIn("light.daylight", table)
            self.assertIn(str(sample), table)
        example = (ROOT / "director/README.md").read_text(encoding="utf-8")
        self.assertEqual(grid, json.loads(example.split("```json")[1].split("```")[0]))
        self.assertEqual(1027200 - 513 * 2000, 1200)

    def test_file_owns_clock(self):
        self.data.update(duration_seconds="60.06", fps=[24000, 1001], sample_rate_hz=1000)
        result = resolve(self.data)
        self.assertEqual((result["frames"], result["samples_per_channel"]), (1440, 60060))
        self.assertEqual(result["cues"]["sound.grid"]["points"][0]["cue_sample"], 21375)
        for key in ["duration_seconds", "fps", "sample_rate_hz"]:
            with self.assertRaises(ValueError):
                resolve({k: v for k, v in self.data.items() if k != key})

    def test_one_edit(self):
        self.data["events"][0]["time_seconds"] = "21.90"
        self.assertEqual(resolve(self.data)["cues"], self.after)
        linked = {
            "light.sun": "17 27", "light.daylight": "19.90 22.85",
            "orchestra.bar": "21.4 24", "sound.melody": "21.4 22.44",
            "sound.drum": "21.4", "sound.cymbal": "21.4", "sound.bass_release": "21.4",
            "sound.grid": "21.375", "sound.crash": "21.39", "sound.gong": "21.39",
            "sound.air_high": "21.34", "sound.air_low": "21.34",
            "sound.air_swell": "20.97", "sound.noise_swell": "20.99",
            "bus.music": "21.27 21.4", "bus.reverb": "21.35 21.80",
            "bus.mix_attack": "21.08 21.36", "bus.mix_decay": "21.36 22.67",
        }
        self.assertEqual(self.before.keys(), self.after.keys())
        self.assertEqual(len(self.before), 50)
        for name, old in self.before.items():
            new = self.after[name]
            if name == "sunrise":
                continue
            if name not in linked:
                self.assertEqual(new, old, name)
                continue
            expected = list(map(Fraction, linked.pop(name).split()))
            self.assertEqual(times(old), expected, name)
            self.assertEqual(times(new), [t + Fraction(1, 2) for t in expected], name)
            self.assertEqual(new["kind"], old["kind"])
            self.assertEqual(new["event"], "sunrise")
            self.assertEqual(new["offsets_seconds"], old["offsets_seconds"])
            for a, b in zip(old["points"], new["points"], strict=True):
                self.assertEqual(b["frame"] - a["frame"], 12)
                self.assertEqual(b["cue_sample"] - a["cue_sample"], 24000)
        self.assertFalse(linked)
        self.assertEqual(self.after["light.daylight"]["kind"], "smoothstep")
        self.assertEqual(times(self.after["light.daylight"]), [Fraction("20.40"), Fraction("23.35")])
        self.assertEqual(times(self.after["glider.climb"]), [21, 34])
        self.assertEqual(times(self.after["camera.launch"]), [21, 30])
        for group, values in [("tower", "8 11 14"), ("gate", "19 19.66 20.31"),
                              ("fleet", "24.1 25.38 26.46 28.27 30.32")]:
            for index, value in enumerate(values.split(), 1):
                self.assertEqual(times(self.after[f"pass.{group}.{index}"]), [Fraction(value)])

    def test_nominal_overlap(self):
        for cues, bar, melody in [(self.before, "0", "-0.06"), (self.after, "0.5", "0.44")]:
            self.assertEqual(times(cues["orchestra.bar"])[1] - times(cues["orchestra.next"])[0],
                             Fraction(bar))
            self.assertEqual(times(cues["sound.melody"])[1] - times(cues["melody.next"])[0],
                             Fraction(melody))

    def test_invalid_bindings(self):
        for edit in [("missing", "1"), ("sunrise", "4.39"), ("sunrise", "30.40")]:
            with self.assertRaises(ValueError):
                resolve(self.data, edit)
        self.data["bindings"][0]["event"] = "unknown"
        with self.assertRaisesRegex(ValueError, "light.sun"):
            resolve(self.data)
        self.data["events"] *= 2
        with self.assertRaisesRegex(ValueError, "duplicate id"):
            resolve(self.data)
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            json.loads('{"fps": 1, "fps": 2}', object_pairs_hook=unique_object)


class ClockTests(unittest.TestCase):
    def test_absolute_rational_positions(self):
        clock = Clock(Fraction("60.06"), Fraction(24000, 1001), 48000)
        self.assertEqual((clock.frames, clock.samples), (1440, 2882880))
        self.assertEqual(clock.position(Fraction("1.001"))["frame"], 24)
        self.assertEqual(clock.position(seconds("1.00099999999999999999"))["frame"], 23)
        for value in [21.4, "107/5", "1e2", True]:
            with self.assertRaises(ValueError):
                seconds(value)

    def test_bounds_and_signed_ties(self):
        clock = Clock(Fraction(1), Fraction(24), 10)
        for t, sample in [("0", 0), ("0.05", 0), ("0.15", 2), ("0.9", 9)]:
            self.assertEqual(clock.position(seconds(t))["cue_sample"], sample)
        # 3.5 rounds to 4 and -1.5 to -2. A -0.5 delay rounds to zero,
        # so the placement stays at 4 even though the exact time is 0.30.
        for delay, sample in [("-0.15", 2), ("-0.05", 4), ("+0.15", 6)]:
            point = clock.position(seconds("0.35"), seconds(delay))
            self.assertEqual(point["cue_sample"], sample)
        for t in ["-0.01", "0.95", "1"]:
            with self.assertRaises(ValueError):
                clock.position(seconds(t))
        with self.assertRaises(ValueError):
            clock.position(seconds("0.85"), seconds("-0.86"))
        with self.assertRaises(ValueError):
            clock.position(seconds("0.15"), seconds("+0.8"))
