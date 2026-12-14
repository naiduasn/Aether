"""Film-specific waveform checks. The external review pack is optional."""

from array import array
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import struct
import tempfile
import unittest
from unittest.mock import patch

from director import controls, effects, encoded


PACK = os.environ.get("LASTDROP_REVIEW_PACK")


class Measurements(unittest.TestCase):
    def test_unity(self):
        zeros = [0.]
        for steps in (0, 1.49):
            self.assertAlmostEqual(effects.unity([.5 + steps*effects.LSB], [.25], [.25],
                                                  [.25], [.25], .5), steps)
        with self.assertRaisesRegex(ValueError, "PCM24"):
            effects.unity([2*effects.LSB], zeros, zeros, zeros, zeros, 1)
        with self.assertRaises(ValueError):
            effects.unity([], zeros, zeros, zeros, zeros, 1)

    def test_reference_substitution(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "production-report.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "production report SHA256"):
                encoded.sources(folder, controls.PIN, {})
            (folder / "stems").mkdir()
            (folder / "stems" / "x.wav").write_bytes(b"wrong")
            receipt = dict(files={"effects": "x.wav"}, file_sha256={"x.wav": "0"*64})
            with self.assertRaisesRegex(ValueError, "effects stem SHA256"):
                effects.stem(folder, receipt, "effects")

    def test_rebuild_pin_covers_audio_and_gain(self):
        report = {"gain": -0.9, "stems": {"audio_sha256": {"fx.wav": "a"*64}}}
        canonical = json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
        with patch.object(effects, "REBUILD", sha256(canonical).hexdigest()):
            report["stems"]["file_sha256"] = {"fx.wav": "b"*64}
            effects.check_report(report, "new")
            with self.assertRaisesRegex(ValueError, "report SHA256"):
                effects.check_report(dict(report, gain=0), "new")
            del report["stems"]["audio_sha256"]
            with self.assertRaisesRegex(ValueError, "report SHA256"):
                effects.check_report(report, "new")

    def test_rebuild_sample_hash_is_little_endian_float64(self):
        values = array("f", [.1, -.25, 0.] * 22000)
        expected = sha256(struct.pack(f"<{len(values)}d", *values)).hexdigest()
        self.assertEqual(effects.audio_digest(values), expected)
        values[-1] = 1e-8
        self.assertNotEqual(effects.audio_digest(values), expected)

    def test_lags_and_uncertainty(self):
        rng = random.Random(15)
        ref = [rng.uniform(-.01, .01) for _ in range(6000)]
        radius = 200
        for lag in (-200, -3, 0, 2, 200):
            search = [0.] * (2*(radius+lag)) + ref + [0.] * (2*(radius-lag))
            result = effects.locate(ref, search, radius)
            self.assertEqual(result["lag"], lag)
            self.assertEqual(result["ok"], abs(lag) <= 2)
        for value in (0., .00001, .2):
            result = effects.locate([value]*6000, [value]*6800, radius)
            self.assertFalse(result["ok"])
            self.assertIsNone(result["lag"])

    def test_delta_preserves_other_audio_and_tail(self):
        base = array("f", [.125]*20)
        ref = array("f", [.25, -.25]*3)
        moved = controls.change(base, 2, ref, 1)
        self.assertEqual(moved[:4], base[:4])
        self.assertEqual(list(moved[4:6]), [-.125, .375])
        self.assertEqual(moved[6:10], base[6:10])
        self.assertEqual(list(moved[10:12]), [.375, -.125])
        self.assertEqual(moved[12:], base[12:])

    def test_early_effect_preserves_its_attack_and_removes_the_original_tail(self):
        base = array("f", [.125]*20)
        ref = array("f", [.25, -.25]*3)
        early = controls.change(base, 2, ref, -1)
        self.assertEqual(list(early[2:4]), [.375, -.125])
        self.assertEqual(list(early[8:10]), [-.125, .375])
        self.assertEqual(controls.change(early, 1, ref, 1), base)
        with self.assertRaisesRegex(ValueError, "outside master"):
            controls.change(base, 0, ref, -1)

    def test_quiet_and_partial_blocks(self):
        x = [0.]*20 + [4e-6]*24
        self.assertTrue(effects.coverage(x, x, 10)["ok"])
        for index in (1, 20, 41):
            y = x[:]
            y[index:index+20:2] = [0.01 if index == 1 else 0.] * len(y[index:index+20:2])
            result = effects.coverage(x, y, 10)
            self.assertFalse(result["ok"])
            self.assertEqual(result["first_failure"]["channel"], index % 2)
            self.assertEqual(result["first_failure"]["start"], index//20*10)


@unittest.skipUnless(PACK, "set LASTDROP_REVIEW_PACK to the independent R1.0 preview")
class Controls(unittest.TestCase):
    def test_rehashed_stem_cannot_substitute_samples(self):
        pack = Path(PACK)
        receipt = json.loads((pack / "production-report.json").read_bytes())["stems"]
        filename = receipt["files"]["effects"]
        samples = effects.stem(pack, receipt, "effects")
        receipt.setdefault("audio_sha256", {filename: effects.audio_digest(samples)})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "stems").mkdir()
            raw = bytearray((pack / "stems" / filename).read_bytes())
            raw[60] ^= 1  # PEAK timestamp
            for changed in (False, True):
                if changed:
                    raw[88 + 8 * 526000] ^= 1
                (folder / "stems" / filename).write_bytes(raw)
                receipt["file_sha256"][filename] = sha256(raw).hexdigest()
                if changed:
                    with self.assertRaisesRegex(ValueError, "effects stem audio SHA256"):
                        effects.stem(folder, receipt, "effects")
                else:
                    self.assertEqual(effects.stem(folder, receipt, "effects"), samples)

    def test_encoded_controls(self):
        pack = Path(PACK)
        picture = Path(__file__).resolve().parents[1] / "examples/integration/proof/flight.mp4"
        with tempfile.TemporaryDirectory() as tmp:
            for case, movie in controls.generate(pack, Path(tmp)):
                with self.subTest(case=case):
                    result = encoded.review(movie, picture, pack, controls.PIN)
                    self.assertTrue(result["mix_ok"])
                    if case == "brief":
                        # Diagnostic boundary only. A better detector may reject this.
                        continue
                    self.assertFalse(result["ok"])
                    if case in controls.CASES:
                        target, shift = controls.CASES[case]
                        for name, match in result["effects"].items():
                            lag = shift if name == target else 0
                            self.assertEqual(match["ok"], name != target)
                            self.assertEqual(match["observed"], None if lag is None
                                             else match["expected"] + lag)
                    else:
                        failure = result["coverage"]["first_failure"]
                        self.assertEqual(failure["start"], controls.MUTES[case][0])
