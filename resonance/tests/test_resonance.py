"""Run from the repository root: uv run --frozen --project resonance python -m unittest discover resonance/tests
The Windward and Lantern checks need the instruments from `make score` and are skipped without them."""

import ast
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from resonance import Bank, Mixer, drift, filt, hall, master, pcm_sha256, pitch_of, time, write

ROOT = Path(__file__).resolve().parents[2]
MUSIC = ROOT / "examples" / "windward" / "music"
WINDWARD = "fce7100c46bd3b5d4f8bcea3ad3012eefefdf514696e01cbe8dac87c7362ae77"
LANTERN = "9e79cc6bd12bc9b82c47a6ca0ea62cab2964d3e456d2f2c8c45079ce27c1b07f"
have_instruments = (MUSIC / "instruments").is_dir()


class Package(unittest.TestCase):
    def test_add_pans_with_constant_power_and_drops_audio_outside_the_buses(self):
        m = Mixer(1, 100)
        m.add(-0.05, np.ones(10), 1, pan=0.5, send=0.25)
        self.assertTrue(np.allclose(m.dry[:5], [np.sqrt(0.5), np.sqrt(1.5)]))
        self.assertFalse(m.dry[5:].any())
        self.assertTrue(np.allclose(m.send[:5], 0.25 * m.dry[:5]))
        m.add(0.97, np.ones(10), 1, send=0)
        self.assertEqual(np.count_nonzero(m.dry[:, 0]), 8)

    def test_play_at_unity_ratio_returns_the_sample_under_its_envelope(self):
        m = Mixer(1, 1000)
        x = np.stack([np.linspace(0, 1, 1000)] * 2, axis=1)
        m.play((x, 1000), 0.1, 1, 0.5, 1, 0, 0.001, 0.001, 0, 0)
        self.assertTrue(np.allclose(m.dry[150:550, 0], x[50:450, 0]))

    def test_random_draws_follow_a_fixed_order(self):
        a, b = np.random.default_rng(7), np.random.default_rng(7)
        drift(time(0.01), 220, [1, 0.5, 0.25], a)
        b.random(6)
        self.assertEqual(a.random(), b.random())
        hall(np.zeros((48000, 2)), a, length=0.5)
        for _ in range(2):  # per channel: three band noises, then a jitter and a sign per reflection
            b.standard_normal(3 * 24000)
            for _ in range(6):
                b.uniform(-0.004, 0.004)
                b.choice([-1, 1])
        self.assertEqual(a.random(), b.random())

    def test_same_seed_renders_identical_pcm(self):
        hashes = []
        with tempfile.TemporaryDirectory() as d:
            for i in range(2):
                rng = np.random.default_rng(3)
                m = Mixer(1)
                m.add(0.1, filt(rng.standard_normal(20000), [200, 900], "band"), 0.3, 0.2)
                path = Path(d) / f"{i}.wav"
                write(path, master(m.dry + 0.5 * hall(m.send, rng, length=0.4)))
                hashes.append(pcm_sha256(path))
        self.assertEqual(hashes[0], hashes[1])
        self.assertEqual(hashes[0][1], 48000)

    def test_pcm_hash_covers_interleaved_24_bit_little_endian_samples(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x.wav"
            write(path, np.array([[0.5, -0.5], [2.0**-23, -1.0]]))
            expected = bytes.fromhex("000040" "0000c0" "010000" "000080")
            self.assertEqual(pcm_sha256(path), (hashlib.sha256(expected).hexdigest(), 2))
            if shutil.which("ffmpeg"):
                out = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s24le", "-"], capture_output=True, check=True)
                self.assertEqual(out.stdout, expected)

    def test_pitch_names(self):
        self.assertEqual(pitch_of("UR1_C4_pp_RR1"), 72)
        self.assertEqual(pitch_of("VlnEns_susVib_F#3_v1"), 66)
        self.assertIsNone(pitch_of("gong_hit_f"))


def render(cmd, cwd):
    subprocess.run([sys.executable, *cmd], cwd=cwd, check=True, capture_output=True)


@unittest.skipUnless(have_instruments, "run `make score` to fetch the instruments")
class Examples(unittest.TestCase):
    def test_manifest_matches_windward_mapping(self):
        source = (MUSIC / "score.py").read_text()
        fn = next(n for n in ast.parse(source).body if getattr(n, "name", "") == "classify")
        ns = {}
        exec(ast.get_source_segment(source, fn), ns)
        bank = Bank(MUSIC / "instruments")
        keys = bank.index(ns["classify"])
        files = json.loads((MUSIC / "samples.json").read_text())["files"]
        recorded = {}
        for e in files:
            if "key" in e:
                recorded.setdefault(e["key"], {})[e["pitch"]] = Path(e["path"]).stem
        self.assertEqual(keys, recorded)
        self.assertEqual(sorted(p.name for p in bank.folder.glob("*.wav")), sorted(Path(e["path"]).name for e in files))

    def test_windward_reproduces_the_reference_pcm(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "instruments").symlink_to(MUSIC / "instruments")
            shutil.copy(MUSIC / "score.py", d)
            render(["score.py"], d)
            self.assertEqual(pcm_sha256(Path(d) / "score.wav"), (WINDWARD, 1728000))

    def test_lantern_is_reproducible(self):
        with tempfile.TemporaryDirectory() as d:
            render([ROOT / "examples" / "lantern" / "cue.py"], d)
            self.assertEqual(pcm_sha256(Path(d) / "lantern.wav"), (LANTERN, 576000))


if __name__ == "__main__":
    unittest.main()
