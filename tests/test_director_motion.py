"""Run the offline CLI and inspect only its published JSON for playback evidence."""

import ast
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from director.motion import timeline_stamp
from director.timeline import resolve


ROOT = Path(__file__).resolve().parents[1]
DIRECTOR = ROOT / "director"
DELAY = "0.12503125"


class Motion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.timeline = json.loads((DIRECTOR / "windward.json").read_text())
        self.data = json.loads((DIRECTOR / "paths.json").read_text())
        self.paths = self.data["paths"]
        self.contract = json.loads((DIRECTOR / "contract.json").read_text())

    def publish(self, name="out", *, delay=DELAY, error=None, original=False, pin=True):
        dest = self.root / name
        source = DIRECTOR if original else self.root
        if not original:
            raw = json.dumps(self.data).encode()
            if pin:
                self.contract["paths_sha256"] = sha256(raw).hexdigest()
            (source / "windward.json").write_text(json.dumps(self.timeline))
            (source / "paths.json").write_bytes(raw)
            (source / "contract.json").write_text(json.dumps(self.contract))
        run = subprocess.run([sys.executable, "-S", "-m", "director.motion", source / "windward.json",
                              source / "paths.json", source / "contract.json", "--delay-seconds", delay,
                              "--export", dest], cwd=ROOT, capture_output=True, text=True)
        if error:
            self.assertEqual(run.returncode, 2, run.stderr)
            self.assertIn(error, run.stderr)
            self.assertEqual(run.stdout, "")
            self.assertFalse(dest.exists())
            return
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        for track in ("report", "aether", "resonance"):
            payload = json.loads((dest / f"{track}.json").read_text())
            self.assertEqual(payload["motion"], report["motion"])
            self.assertEqual(payload["warnings"], report["warnings"])
            for warning in payload["warnings"]:
                self.assertIn(warning["message"], run.stderr)
        return payload

    def test_handoff(self):
        audio = self.publish(original=True)
        motion = audio["motion"]
        self.assertTrue(motion["illustrative"])
        self.assertEqual(motion["motion_version"], 1)
        self.assertEqual(motion["paths_sha256"], sha256((DIRECTOR / "paths.json").read_bytes()).hexdigest())
        self.assertEqual(len(motion["passes"]), 3)
        for i, (t, side) in enumerate([(8, "right"), (11, "left"), (14, "right")], 1):
            name = f"pass.tower.{i}"
            marker = motion["passes"][name]
            self.assertEqual(marker["side"], side)
            point = audio["cues"][name]["points"][0]
            self.assertEqual(point, {"seconds": [t, 1], "frame": t * 24, "cue_sample": t * 48000})
            self.assertEqual({k: marker[k] for k in point}, point)
            x, _, z = motion["paths"][name]["intervals"][0][2]
            for observer in ("listener", "camera"):
                rows = motion["paths"][observer]["intervals"]
                crossing, = [row for row in rows if row[3][2] == z]
                self.assertEqual(Fraction(crossing[1]), t)
                self.assertEqual(marker["lateral_m"][observer], x - crossing[3][0])
                self.assertEqual(side, "right" if x > crossing[3][0] else "left")

        doc = (DIRECTOR / "README.md").read_text()
        excerpt = json.loads(doc.split("from `resonance.json`.")[1].split("```json")[1].split("```")[0])
        self.assertEqual(excerpt, {key: motion[key] for key in ("lightning", "delay_seconds", "arrival_sample")})
        zero = self.publish("zero", original=True, delay="0")["motion"]
        self.assertEqual(zero["lightning"], motion["lightning"])
        self.assertEqual(zero["arrival_sample"], 240002)
        self.assertEqual(motion["lightning"], {"seconds": [160001, 32000], "frame": 120,
                                               "cue_sample": 240002})
        delay = Fraction(*motion["delay_seconds"])
        self.assertEqual(delay, Fraction(DELAY))
        self.assertEqual(motion["arrival_sample"], 246004)
        self.assertEqual(round((Fraction(160001, 32000) + delay) * audio["sample_rate_hz"]), 246003)

    def test_score_reference(self):
        # Inspect literals without importing a score that loads samples and renders audio.
        score = ast.parse((ROOT / "examples/windward/music/score.py").read_text())
        # Named performance events may be reordered. The original score
        # stored these same passes in chronological order without IDs.
        towers = []
        for node in ast.walk(score):
            if not isinstance(node, ast.Tuple) or not node.elts:
                continue
            first = node.elts[0]
            if (isinstance(first, ast.Constant) and isinstance(first.value, str)
                    and first.value.startswith("pass.tower.")):
                towers.append(ast.literal_eval(node)[:3])
        if not towers:
            loop, = [node for node in score.body if isinstance(node, ast.For)
                     and ast.unparse(node.target) == "(at, side, g, w, p)"]
            towers = [(f"pass.tower.{i}", t, side)
                      for i, (t, side, *_) in enumerate(ast.literal_eval(loop.iter), 1)]
        passes = self.publish(original=True)["motion"]["passes"]
        self.assertCountEqual(towers, [(name, Fraction(*marker["seconds"]),
                                        1 if marker["side"] == "right" else -1)
                                       for name, marker in passes.items()])

    def test_bad_paths_even_with_new_pin(self):
        for role in self.paths:
            with self.subTest(role=role):
                path = self.paths[role]
                for key, bad in (("frame_id", "world"), ("unit", "cm")):
                    old = path[key]
                    path[key] = bad
                    self.publish(error=f"{role}.{key}")
                    path[key] = old
                rows = path["intervals"]
                missing = rows.pop(1)
                self.publish(error=f"{role}.intervals[1]: start_seconds: expected 8, got 11")
                rows.insert(1, missing)
                tail = rows.pop()
                self.publish(error=f"{role}.intervals: expected coverage through 36, got 14")
                rows.append(tail)
                rows[1][2][0] += 1
                self.publish(error=f"{role}.intervals[1]: from_xyz")
                rows[1][2][0] -= 1
        del self.paths["listener"]
        self.publish(error="missing fields ['listener']")

    def test_mismatched_grid_and_malformed_knots(self):
        rows = self.paths["listener"]["intervals"]
        rows[0][1] = rows[1][0] = "8.00000000000000001"
        self.publish(error="listener.intervals[0]: end_seconds: expected camera knot 8")
        rows[0][1] = "8"
        for value, error in [("7", "expected 8, got 7"), (8, "decimal-string")]:
            rows[1][0] = value
            self.publish(error=error)
        rows[1][0] = "8"
        rows[1][1] = "8"
        self.publish(error="listener.intervals[1]: end_seconds")
        rows[1][1] = "11"
        for bad in ([True, 2, 3], [1, 2], [1, 2, 3.5]):
            rows[1][3] = bad
            self.publish(error="listener.intervals[1]: to_xyz")

    def test_geometry_and_cue_disagree(self):
        for row in self.paths["pass.tower.2"]["intervals"]:
            for xyz in row[2:]:
                xyz[2] = 140
        self.publish(error="pass.tower.2: camera at z=140 expected at 11 s, got 14")
        for row in self.paths["pass.tower.2"]["intervals"]:
            for xyz in row[2:]:
                xyz[2], xyz[0] = 110, 11
        self.publish(error="pass.tower.2: camera expected left, got right")
        rows = self.paths["listener"]["intervals"]
        rows[0][3][0] = rows[1][2][0] = 12
        self.publish(error="pass.tower.1: listener expected right, got left")
        rows[0][3][2] = rows[1][2][2] = 81
        self.publish(error="pass.tower.1: listener at z=80 expected at 8 s, got no knot")
        cue = next(c for c in self.timeline["bindings"] if c["id"] == "pass.tower.1")
        cue["times_seconds"] = ["8.000001"]
        self.publish(error="pass.tower.1: expected 8 seconds")

    def test_wrong_motion(self):
        rows = self.paths["camera"]["intervals"]
        rows[0][3][2] = 0
        self.publish(error="camera.intervals[0]: expected increasing z")
        rows[0][3][2] = 80
        self.paths["pass.tower.3"]["intervals"][0][3][0] += 1
        self.publish(error="pass.tower.3.intervals[0]: expected stationary tower")

    def test_stale(self):
        # Pin a valid earlier file using the same serialization as the modified file.
        self.contract["paths_sha256"] = sha256(json.dumps(self.data).encode()).hexdigest()
        self.paths["camera"]["intervals"][0][2][1] += 1
        self.publish(pin=False, error="stale paths_sha256")
        self.timeline["fps"] = [24000, 1001]
        self.publish(error="stale timeline_sha256")
        self.data["timeline_sha256"] = timeline_stamp(resolve(self.timeline))
        audio = self.publish()
        self.assertEqual(audio["motion"]["passes"]["pass.tower.1"]["frame"], 191)

    def test_delays_and_review(self):
        for delay in ("-1", "31", "nan"):
            self.publish(delay=delay, error="delay_seconds")
        self.contract["lightning_seconds"] = "36"
        self.publish(error="lightning_seconds")
        self.contract["lightning_seconds"] = "5"
        self.timeline["events"][0]["time_seconds"] = "21.9"
        self.publish(error="stale timeline_sha256")
        self.data["timeline_sha256"] = timeline_stamp(resolve(self.timeline))
        self.assertEqual(len(self.publish()["warnings"]), 4)
