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
            encoded = subprocess.run(command + edit + ["--json"], text=True, capture_output=True, check=True)
            result = json.loads(encoded.stdout)
            self.assertEqual((result["frames"], result["samples_per_channel"]), (864, 1728000))
            self.assertEqual(result["cues"]["sunrise"]["points"], [
                {"seconds": exact, "frame": frame, "cue_sample": sample}
            ])
            sunrise = result["cues"]["sunrise"]["points"][0]
            frame_start = sunrise["frame"] / Fraction(*result["fps"])
            self.assertEqual(sunrise["cue_sample"] - frame_start * result["sample_rate_hz"], 1200)
            cue = result["cues"]["sound.grid"]
            grid.append({key: cue[key] for key in ("kind", "event", "offsets_seconds", "points")})
            run = subprocess.run(command + edit, text=True, capture_output=True, check=True)
            table = run.stdout
            self.assertNotIn("WARNING", table)
            self.assertEqual(run.stderr, encoded.stderr)
            self.assertEqual(run.stderr.splitlines(), ["WARNING " + w["message"] for w in result["warnings"]])
            self.assertIn("light.daylight", table)
            self.assertEqual(table.count("(exclusive end)"), 2)
            self.assertIn(str(sample), table)
        example = (ROOT / "director/README.md").read_text(encoding="utf-8")
        example = example.split('cues["sound.grid"]', 1)[1]
        self.assertEqual(grid, json.loads(example.split("```json")[1].split("```")[0]))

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
        self.assertEqual(len(self.before), 54)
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

    def test_project_end(self):
        end = {"seconds": [36, 1], "frame_end_exclusive": 864, "sample_end_exclusive": 1728000}
        for name, start in [("camera.end", 29), ("bus.reverb_extent", 0)]:
            self.assertEqual(times(self.after[name]), [start, 36])
            self.assertEqual(self.after[name]["points"][1], end)
        # Isolate the lighting bounds from independent score constraints.
        self.data["bindings"] = self.data["bindings"][:1]
        self.data["checks"] = dict.fromkeys(self.data["checks"], [])
        latest = resolve(self.data, ("sunrise", "30.40"))["cues"]
        self.assertEqual(latest["light.sun"]["points"][1], end)
        earliest = resolve(self.data, ("sunrise", "4.40"))["cues"]
        self.assertEqual(times(earliest["light.sun"])[0], 0)
        for value in ["30.400001", "4.399999"]:
            with self.assertRaisesRegex(ValueError, "light.sun"):
                resolve(self.data, ("sunrise", value))

    def test_grid_mute_excludes_both_endpoints(self):
        grid = next(row for row in self.data["bindings"] if row["id"] == "sound.grid")
        grid.pop("event")
        grid.pop("offsets_seconds")
        self.data["checks"]["grids"][0]["count"] = 1
        for t, muted in [("20.34", False), ("20.340001", True), ("20.999999", True), ("21", False)]:
            grid["times_seconds"] = [t]
            result = resolve(self.data)
            self.assertIs(result["cues"]["sound.grid"]["ticks"][0]["muted"], muted)
            self.assertEqual([w["code"] for w in result["warnings"]], ["muted_tick"] if muted else [])

    def test_rules_follow_data(self):
        self.assertEqual(self.original["warnings"], [])
        rows = {row["id"]: row for row in self.data["bindings"]}
        rows["bus.mix_after"]["times_seconds"] = ["22.67"]
        with self.assertRaisesRegex(ValueError, "bus.mix_decay.*bus.mix_after"):
            resolve(self.data)
        rows["bus.mix_after"]["times_seconds"] = ["22.670001"]
        with self.assertRaisesRegex(ValueError, "samples 1088160 vs 1088160"):
            resolve(self.data)
        rows["bus.mix_after"]["times_seconds"] = ["24"]
        rows["bus.mix_decay"]["offsets_seconds"][0] = "-0.03"
        with self.assertRaisesRegex(ValueError, "bus.mix_attack.*bus.mix_decay.*shared knot"):
            resolve(self.data)
        rows["bus.mix_decay"]["offsets_seconds"][0] = "-0.04"
        rows["orchestra.next"]["times_seconds"] = ["23.8125"]
        warnings = resolve(self.data)["warnings"]
        self.assertEqual([w["code"] for w in warnings], ["phrase_overlap", "late_tick"])
        self.assertEqual(warnings[-1]["tick"], 13)

    def test_bad_fields(self):
        for row, key, value, pattern in [
            (self.data["events"][0], "time_seconds", "36", "sunrise: time_seconds"),
            (self.data["bindings"][0], "owner", "other", "light.sun: owner"),
            (self.data["bindings"][0], "offsets_seconds", ["0", "bad"], r"light.sun: offsets_seconds\[1\]"),
            (self.data["checks"]["grids"][0], "mute", "missing", "checks.grids.*missing"),
            (self.data["checks"]["grids"][0], "count", True, "sound.grid.*count"),
        ]:
            old = row[key]
            row[key] = value
            with self.assertRaisesRegex(ValueError, pattern):
                resolve(self.data, ("sunrise", "21.9"))
            row[key] = old

    def test_malformed_edits(self):
        for edit in [(), [], ("sunrise",), ["sunrise", "21", "22"], "ab",
                     {"sunrise": "21"}, 1, ([], "21"), ("sunrise", 21)]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                resolve(self.data, edit)

    def test_invalid_bindings(self):
        for edit in [("missing", "1"), ("sunrise", "4.39"), ("sunrise", "36")]:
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
    def test_fractional_end_uses_project_counts(self):
        data = {"schema_version": 1, "project": "partial", "fps": [24, 1],
                "sample_rate_hz": 10, "duration_seconds": "1.05",
                "events": [{"id": "start", "time_seconds": "0.15"}],
                "bindings": [
                    {"id": "fixed", "kind": "linear", "times_seconds": ["0", "1.05"]},
                    {"id": "linked", "kind": "span", "event": "start",
                     "offsets_seconds": ["0", "0.90"]},
                ]}
        result = resolve(data)
        # 25.2 frames and 10.5 samples. Rounding 1.5 and 9 separately would give 11.
        self.assertEqual((result["frames"], result["samples_per_channel"]), (26, 10))
        for name in ["fixed", "linked"]:
            self.assertEqual(result["cues"][name]["points"][1], {
                "seconds": [21, 20], "frame_end_exclusive": 26, "sample_end_exclusive": 10})
        for t in ["-0.01", "0.95", "1.05"]:
            with self.assertRaisesRegex(ValueError, "start"):
                resolve(data, ("start", t))
            for kind, values in [("point", [t]), ("span", [t, "1.06"])]:
                data["bindings"] = [{"id": "invalid", "kind": kind, "times_seconds": values}]
                with self.assertRaisesRegex(ValueError, "invalid: .*outside project"):
                    resolve(data)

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
