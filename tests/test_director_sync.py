"""Exercise D0.4 through published handoffs and actual local schedule files."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from director.motion import handoff
from director.revision import stamp
from director.sync import sync
from director.timeline import resolve


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "director"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


class Sync(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "schedules"
        self.data = load(SRC / "windward.json")
        self.paths = SRC / "paths.json"
        self.contract = SRC / "contract.json"

    def cli(self, module, *args, code=0):
        command = [sys.executable, "-S", "-m", f"director.{module}", *args]
        run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, code, run.stderr)
        if code == 2:
            self.assertFalse(run.stdout)
            self.assertNotIn("Traceback", run.stderr)
            return run.stderr
        return json.loads(run.stdout)

    def cut(self, name, *args, delay="0.12503125", code=0):
        source = self.root / f"{name}.json"
        source.write_text(json.dumps(self.data, sort_keys=True))
        dest = self.root / name
        result = self.cli("motion", source, self.paths, self.contract, "--delay-seconds",
                          delay, "--export", dest, *args, code=code)
        if code:
            self.assertFalse(dest.exists())
            return result
        self.assertEqual(result["revision"], load(dest / "report.json")["revision"])
        return dest

    def file(self, track):
        return self.out / f"{track}.schedule.json"

    def snapshot(self):
        return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes())
                for p in self.out.iterdir()}

    def test_retime_and_review(self):
        baseline = self.cut("base")
        edit = self.cut("edit", "--set", "sunrise", "21.90")
        old = self.cli("sync", baseline, self.out)
        before = self.snapshot()
        self.assertIn("--review", self.cli("sync", edit, self.out, code=2))
        self.assertEqual(before, self.snapshot())
        self.assertIn("--expected-revision", self.cli("sync", edit, self.out, "--review", code=2))
        pin = load(edit / "report.json")["revision"]
        new = self.cli("sync", edit, self.out, "--review", "--expected-revision", pin)
        self.assertEqual(len(new["warnings"]), 4)
        self.assertIn("--review", self.cli("sync", edit, self.out, "--check", code=2))
        self.assertNotEqual(old["revision"], new["revision"])
        self.assertEqual(before["motion.schedule.json"], self.snapshot()["motion.schedule.json"])
        self.assertEqual(new["outputs"]["motion"]["action"], "reuse")
        self.assertEqual(load(self.file("motion"))["schedule"]["timeline_sha256"],
                         load(self.paths)["timeline_sha256"])
        for track in ("aether", "resonance"):
            self.assertEqual(new["outputs"][track]["action"], "generate")
            self.assertIn("stale", new["outputs"][track]["reason"])
            workers = [load(folder / f"{track}.json") for folder in (baseline, edit)]
            self.assertEqual(workers[0]["motion"], workers[1]["motion"])
            self.assertEqual([w["revision"] for w in workers], [old["revision"], new["revision"]])
        picture = load(self.file("aether"))["schedule"]
        audio = load(self.file("resonance"))["schedule"]
        self.assertEqual(picture["cues"]["light.daylight"]["frame_range"], [489, 561])
        self.assertIn("orchestra.bar", audio["by_sample"]["1051200"])
        for name, cue in load(baseline / "resonance.json")["cues"].items():
            if name.startswith("pass."):
                self.assertEqual(cue["points"][0]["cue_sample"],
                                 audio["cues"][name]["points"][0]["cue_sample"])
        self.data["events"][0]["time_seconds"] = "21.900"
        authored = self.cut("authored")
        with patch("director.sync.schedule", side_effect=AssertionError):
            self.assertEqual(sync(authored, self.out, review=True, expected_revision=pin)["revision"], new["revision"])
            self.data["checks"]["phrases"].clear()
            replacement = self.cut("warnings")
            with self.assertRaisesRegex(ValueError, "stale export"):
                sync(replacement, self.out, review=True, expected_revision=pin)
            fewer = sync(replacement, self.out, review=True,
                         expected_revision=load(replacement / "report.json")["revision"])
            self.assertNotEqual(fewer["revision"], new["revision"])
            self.assertEqual(len(fewer["warnings"]), 2)

    def test_preflight_later_destination(self):
        cut = self.cut("base")
        self.out.mkdir()
        self.file("resonance").symlink_to(self.root / "absent")
        with self.assertRaisesRegex(ValueError, "symlink"):
            sync(cut, self.out)
        self.assertFalse(self.file("aether").exists())

    def test_rehashed_handoff_cannot_suppress_warnings(self):
        edit = self.cut("edit", "--set", "sunrise", "21.90")
        manifest = load(edit / "manifest.json")
        pin = manifest["revision"]
        for name in ("report.json", "aether.json", "resonance.json"):
            file = edit / name
            payload = load(file)
            self.assertEqual(len(payload["warnings"]), 4)
            payload["warnings"] = []
            file.write_text(json.dumps(payload))
            manifest["files"][name] = sha256(file.read_bytes()).hexdigest()
        (edit / "manifest.json").write_text(json.dumps(manifest))
        for args in ([], ["--review"]):
            error = self.cli("sync", edit, self.out, "--expected-revision", pin, *args, code=2)
            self.assertIn("pinned timing rules", error)
            self.assertFalse(self.out.exists())

    def test_mix_only(self):
        base = sync(self.cut("base"), self.out)
        before = self.snapshot()
        row = next(c for c in self.data["bindings"] if c["id"] == "bus.mix_attack")
        row["offsets_seconds"][0] = "-0.30"
        mixed = sync(self.cut("mix"), self.out)
        self.assertNotEqual(base["revision"], mixed["revision"])
        after = self.snapshot()
        self.assertEqual([k for k in before if before[k] != after[k]], ["resonance.schedule.json"])
        audio = load(self.file("resonance"))["schedule"]
        self.assertIn("bus.mix_attack", audio["by_sample"]["1012800"])
        self.assertNotIn("bus.mix_attack", audio["by_sample"].get("1011840", []))
        self.assertEqual(load(self.file("aether"))["schedule"]["frames"], 864)

    def test_equivalence_and_unrelated_event(self):
        first = sync(self.cut("a"), self.out)
        self.data["bindings"].reverse()
        self.data["fps"] = [48, 2]
        self.data["duration_seconds"] = "036.00"
        self.data["events"][0]["time_seconds"] = "+21.4"
        self.data["checks"]["grids"][0]["step_seconds"] = "0.18750"
        self.paths = self.root / "reformatted.json"
        self.paths.write_text((SRC / "paths.json").read_text().replace('"8"', '"8.00"'))
        contract = load(self.contract)
        contract["paths_sha256"] = sha256(self.paths.read_bytes()).hexdigest()
        self.contract = self.root / "contract.json"
        self.contract.write_text(json.dumps(contract))
        with patch("director.sync.schedule", side_effect=AssertionError):
            same = sync(self.cut("b", delay="0.125031250"), self.out)
            self.assertEqual(first["revision"], same["revision"])
            self.data["events"].append({"id": "unused", "time_seconds": "3"})
            changed = sync(self.cut("c"), self.out)
            self.assertNotEqual(first["revision"], changed["revision"])

    def test_dependencies(self):
        base = resolve(self.data)
        for field, value, changed in (("fps", [24000, 1001], "aether"),
                                      ("sample_rate_hz", 44100, "resonance")):
            other = resolve(dict(self.data, **{field: value}))
            self.assertNotEqual(base["revision"], other["revision"])
            self.assertEqual([k for k in base["input_sha256"]
                              if base["input_sha256"][k] != other["input_sha256"][k]], [changed])
            with self.assertRaisesRegex(ValueError, "stale timeline_sha256"):
                handoff(other, self.paths.read_bytes(), load(self.contract), "0")
        first = sync(self.cut("base"), self.out)
        delay = sync(self.cut("delay", delay="0"), self.out)
        self.assertEqual([k for k, v in delay["outputs"].items() if v["action"] == "generate"],
                         ["resonance"])
        self.data["bindings"][2]["times_seconds"][0] = "3.00001"
        visual = sync(self.cut("visual", delay="0"), self.out)
        self.assertEqual([k for k, v in visual["outputs"].items() if v["action"] == "generate"],
                         ["aether"])
        self.assertNotEqual(first["revision"], visual["revision"])
        camera = next(c for c in self.data["bindings"] if c["id"] == "camera.launch")
        camera["times_seconds"][0] = "21.00001"
        self.assertIn("stale timeline_sha256", self.cut("stale", code=2))

    def test_geometry(self):
        data = resolve(self.data)
        contract = load(self.contract)
        data["motion"] = handoff(data, self.paths.read_bytes(), contract, "0")
        stamp(data)
        for observer, track in (("listener", "resonance"), ("camera", "aether")):
            geometry = load(self.paths)
            geometry["paths"][observer]["intervals"][0][2][1] += 1
            changed = json.dumps(geometry).encode()
            with self.assertRaisesRegex(ValueError, "stale paths_sha256"):
                handoff(data, changed, contract, "0")
            reviewed = dict(contract, paths_sha256=sha256(changed).hexdigest())
            other = dict(data, motion=handoff(data, changed, reviewed, "0"))
            stamp(other)
            self.assertNotEqual(other["revision"], data["revision"])
            self.assertEqual({k for k in data["input_sha256"]
                              if data["input_sha256"][k] != other["input_sha256"][k]},
                             {track, "motion"})

    def test_demo_matches_checked_in_results(self):
        self.assertEqual(self.cli("demo", self.root / "example", "--review"),
                         load(SRC / "results.json"))

    def test_cue_only(self):
        dest = self.root / "cue"
        self.cli("timeline", SRC / "windward.json", "--export", dest, "--json")
        self.assertEqual(set(sync(dest, self.out)["outputs"]), {"aether", "resonance"})
        sync(self.cut("motion"), self.out)
        with self.assertRaisesRegex(ValueError, "cue-only"):
            sync(dest, self.out)
        (dest / "cues.csv").write_text("bad")
        self.assertIn("cues.csv", self.cli("sync", dest, self.out, code=2))

    def test_damage_and_repair(self):
        cut = self.cut("base")
        start = sync(cut, self.out)
        before = self.snapshot()
        path = self.file("resonance")
        valid = load(path)
        valid["schedule"]["by_sample"].clear()
        for reason, content in (("missing", None), ("wrong track", self.file("aether").read_bytes()),
                                ("corrupt", b"{"), ("corrupt checksum", json.dumps(valid).encode())):
            if content is None:
                path.unlink()
            else:
                path.write_bytes(content)
            damaged = self.snapshot()
            check = self.cli("sync", cut, self.out, "--check", code=1)
            self.assertIn(reason, check["outputs"]["resonance"]["reason"])
            self.assertEqual(damaged, self.snapshot())
            fixed = sync(cut, self.out)
            self.assertIn(reason, fixed["outputs"]["resonance"]["reason"])
            for key, value in self.snapshot().items():
                self.assertEqual(value[2], before[key][2])
                if key != path.name:
                    self.assertEqual(value, before[key])
        self.cli("sync", cut, self.out, "--check", "--expected-revision", start["revision"])
        self.assertIn("stale export", self.cli("sync", cut, self.out, "--expected-revision",
                                              "wrong", code=2))
        worker = cut / "resonance.json"
        for content in (b"bad", (cut / "aether.json").read_bytes(), None):
            if content is None:
                worker.unlink()
            else:
                worker.write_bytes(content)
            self.assertIn("resonance.json", self.cli("sync", cut, self.out, code=2))
