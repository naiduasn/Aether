"""Black-box handoff checks. The consumer needs only the published files."""

import csv
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "director/windward.json"


def consume(directory, track, *, review=False):
    data = json.loads((directory / f"{track}.json").read_text(encoding="utf-8"))
    if data["export_version"] != 1 or data["track"] != track:
        raise ValueError("unsupported handoff")
    if data["warnings"] and not review:
        raise ValueError("review export requires explicit opt-in")
    frames, samples = {}, {}
    for name, cue in data["cues"].items():
        if cue["owner"] not in (track, "director"):
            raise ValueError(name)
        if track == "aether":
            for frame in range(*cue["frame_range"]):
                frames.setdefault(frame, []).append(name)
        else:
            for p in cue.get("ticks", cue["points"]):
                if not p.get("muted") and "cue_sample" in p:
                    samples.setdefault(p["cue_sample"], []).append(name)
    return data, frames, samples


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def publish(self, name, *args, source=FIXTURE, fails=False):
        dest = self.root / name
        command = [sys.executable, "-S", ROOT / "director/timeline.py", source, "--export", dest, *args]
        run = subprocess.run(command, cwd=self.root, capture_output=True, text=True)
        if fails:
            self.assertEqual(run.returncode, 2, run.stderr)
            self.assertFalse(dest.exists())
            self.assertEqual(run.stdout, "")
            return run.stderr
        self.assertEqual(run.returncode, 0, run.stderr)
        return dest

    def test_rejected_edits(self):
        early = self.publish("early", "--set", "sunrise", "20.80", fails=True)
        for text in ("bus.music.start 20.67", "bus.reverb.start 20.75", "bus.mix_attack.start 20.48",
                     "20.775 s inside grid.mute", "20.9625 s inside grid.mute"):
            self.assertIn(text, early)
        late = self.publish("late", "--set", "sunrise", "22.60", fails=True)
        self.assertIn("bus.mix_decay.end 23.87 s vs bus.mix_after.start 23.8 s", late)

    def test_edit(self):
        baseline = self.publish("before")
        edited = self.publish("after", "--set", "sunrise", "21.90")
        for folder, frame, sample, change in [
            (baseline, 513, 1027200, None),
            (edited, 525, 1051200, {"event": "sunrise", "original_seconds": [107, 5],
                                   "replacement_seconds": [219, 10]})
        ]:
            if change:
                for track in ("aether", "resonance"):
                    with self.assertRaisesRegex(ValueError, "review export"):
                        consume(folder, track)
            picture, frames, _ = consume(folder, "aether", review=change is not None)
            audio, _, samples = consume(folder, "resonance", review=change is not None)
            report = json.loads((folder / "report.json").read_text())
            self.assertEqual(report["cues"], picture["cues"] | audio["cues"])
            for data in (picture, audio, report):
                self.assertEqual(data["source_timeline"], "windward.json")
                self.assertEqual(data["edit"], change)
                self.assertEqual(data["warnings"], report["warnings"])
            self.assertIn("sunrise", frames[frame])
            self.assertIn("orchestra.bar", samples[sample])
            self.assertIn("pass.tower.1", samples[384000])
            self.assertIn("glider.climb", frames[504])
            self.assertEqual(len([s for s in samples if "sound.grid" in samples[s]]), 14)
            with (folder / "cues.csv").open(newline="") as stream:
                sheet = list(csv.DictReader(stream))
            self.assertEqual({row["id"] for row in sheet}, set(report["cues"]))
            self.assertEqual([row["sample"] for row in sheet if row["id"] == "sunrise"], [str(sample)])
        self.assertEqual(picture["cues"]["light.daylight"]["frame_range"], [489, 561])
        warnings = report["warnings"]
        self.assertEqual([w["code"] for w in warnings], ["phrase_overlap"] * 2 + ["late_tick"] * 2)
        self.assertEqual([w["overlap_seconds"] for w in warnings[:2]], [[1, 2], [11, 25]])
        ticks = audio["cues"]["sound.grid"]["ticks"]
        self.assertEqual([w["tick"] for w in warnings[2:]], [12, 13])
        self.assertEqual([p["seconds"] for p in ticks[-2:]], [[193, 8], [389, 16]])
        for pos in (1158000, 1167000):
            self.assertIn("sound.grid", samples[pos])

    def test_muted_review_and_json(self):
        source = self.root / "mute.json"
        data = json.loads(FIXTURE.read_text())
        mute = next(row for row in data["bindings"] if row["id"] == "grid.mute")
        mute["times_seconds"] = ["21.3", "21.5625"]
        source.write_text(json.dumps(data))
        folder = self.root / "review"
        run = subprocess.run([sys.executable, "-S", ROOT / "director/timeline.py", source,
                              "--export", folder, "--json"], capture_output=True, text=True, check=True)
        warning, = json.loads(run.stdout)["warnings"]
        self.assertEqual(warning["code"], "muted_tick")
        self.assertIn(warning["message"], run.stderr)
        with self.assertRaisesRegex(ValueError, "review export"):
            consume(folder, "resonance")
        _, _, samples = consume(folder, "resonance", review=True)
        self.assertEqual([s for s in samples if "sound.grid" in samples[s]],
                         [1026000 + 9000 * i for i in range(1, 14)])

    def test_refuse_existing_and_legacy(self):
        dest = self.publish("existing")
        before = {p.name: p.read_bytes() for p in dest.iterdir()}
        run = subprocess.run([sys.executable, "-S", ROOT / "director/timeline.py", FIXTURE,
                              "--export", dest, "--set", "sunrise", "21.9"],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertIn("new export directory", run.stderr)
        self.assertEqual(run.stdout, "")
        self.assertEqual(before, {p.name: p.read_bytes() for p in dest.iterdir()})
        source = self.root / "legacy.json"
        data = json.loads(FIXTURE.read_text())
        data.update(schema_version=1)
        del data["bindings"], data["checks"]
        source.write_text(json.dumps(data))
        self.assertIn("requires schema_version 2", self.publish("legacy", source=source, fails=True))

    def test_last_sample_and_ties(self):
        source = self.root / "ties.json"
        source.write_text(json.dumps({
            "schema_version": 2, "project": "ties", "duration_seconds": "1",
            "sample_rate_hz": 10, "fps": [5, 2],
            "events": [{"id": name, "time_seconds": t} for name, t in
                       [("even", "0.05"), ("odd", "0.15"), ("last", "0.9")]],
            "bindings": [{"id": "delay", "owner": "resonance", "kind": "point",
                          "event": "odd", "offsets_seconds": ["-0.05"]}],
            "checks": dict.fromkeys(("before", "joins", "phrases", "grids"), [])}))
        folder = self.publish("ties", source=source)
        _, _, samples = consume(folder, "resonance")
        self.assertEqual(samples, {0: ["even"], 2: ["odd", "delay"], 9: ["last"]})
        with self.assertRaisesRegex(ValueError, "unsupported handoff"):
            data = json.loads((folder / "resonance.json").read_text())
            data["export_version"] = 2
            (folder / "resonance.json").write_text(json.dumps(data))
            consume(folder, "resonance")
        self.assertIn("last: time_seconds", self.publish(
            "end", "--set", "last", "1", source=source, fails=True))

    def test_fractional_and_partial(self):
        source = self.root / "custom.json"
        for duration, rate, fps, frames, samples in [
            ("60.06", 48000, [24000, 1001], 1440, 2882880),
            ("1.05", 10, [24, 1], 26, 10),
        ]:
            source.write_text(json.dumps({
                "schema_version": 2, "project": "test", "duration_seconds": duration,
                "sample_rate_hz": rate, "fps": fps, "events": [{"id": "zero", "time_seconds": "0"}],
                "bindings": [{"id": "whole", "kind": "span", "owner": "aether",
                              "times_seconds": ["0", duration]},
                             {"id": "part", "kind": "span", "owner": "aether",
                              "times_seconds": ["0", "1.001"] if rate == 48000 else ["0", "0.5"]}],
                "checks": dict.fromkeys(("before", "joins", "phrases", "grids"), [])}))
            dest = self.publish(duration, source=source)
            data, index, _ = consume(dest, "aether")
            self.assertEqual(data["fps"], fps)
            self.assertEqual(Fraction(*data["duration_seconds"]), Fraction(duration))
            self.assertEqual((data["frames"], data["samples_per_channel"]), (frames, samples))
            self.assertEqual(set(index), set(range(frames)))
            self.assertEqual(data["cues"]["whole"]["points"][1]["sample_end_exclusive"], samples)
            self.assertEqual(data["cues"]["part"]["frame_range"], [0, 24 if rate == 48000 else 12])
