"""Run from the repository root: uv run --frozen --project resonance python -m unittest discover resonance/tests
The Windward and Lantern checks need the instruments from `make score` and are skipped without them.
Set RESONANCE_REQUIRE_INSTRUMENTS=1 to fail instead of skipping."""

import ast
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf
from resonance import (Bank, Mixer, drift, env, filt, hall, hall_ir, master, pcm_sha256, pitch_of, reverberate,
                       stream, stream_digest, time, write)

ROOT = Path(__file__).resolve().parents[2]
MUSIC = ROOT / "examples" / "windward" / "music"
WINDWARD = "fce7100c46bd3b5d4f8bcea3ad3012eefefdf514696e01cbe8dac87c7362ae77"  # legacy shared generator
WINDWARD_V1 = "489170b9d2a7691fb51f599f8a9b44490d5c452bec2be00740fd9b2c3f76e7e8"  # stream contract v1
LANTERN = "9e79cc6bd12bc9b82c47a6ca0ea62cab2964d3e456d2f2c8c45079ce27c1b07f"
have_instruments = (MUSIC / "instruments").is_dir()
if os.environ.get("RESONANCE_REQUIRE_INSTRUMENTS") and not have_instruments:
    raise RuntimeError("RESONANCE_REQUIRE_INSTRUMENTS is set but the instruments are missing: run `make score`")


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

    def test_per_sample_gain_and_pan_accept_columns_and_reject_other_shapes(self):
        m = Mixer(1, 48)
        ramp = m.curve([0, 1], [0, 1])
        m.add(-0.5, np.ones(48), ramp, pan=ramp * 0, send=0.5)
        self.assertEqual(m.dry.shape, (48, 2))
        self.assertTrue(np.array_equal(m.dry[:24, 0], ramp[24:, 0]))
        self.assertFalse(m.dry[24:].any())
        self.assertTrue(np.array_equal(m.send, 0.5 * m.dry))
        for bad in (np.ones((48, 2)), np.ones(47), np.ones((48, 1, 1))):
            with self.assertRaises(ValueError):
                m.add(0, np.ones(48), bad)
            with self.assertRaises(ValueError):
                m.add(0, np.ones(48), 1, pan=bad)
        with self.assertRaises(ValueError):
            m.add(0, np.ones((48, 3)), 1)

    def test_play_normalizes_column_gain_before_applying_envelope(self):
        m = Mixer(1, 48)
        ramp = m.curve([0, 1], [0, 1])
        m.play((np.ones((49, 2)), 48), 0, 1, 1, ramp, [0] * 48, 0, 0, 0, 0)
        self.assertTrue(np.array_equal(m.dry[:-1, 0], ramp[:-1, 0]))
        self.assertFalse(m.dry[-1].any())

    def test_zero_attack_or_release_is_a_step_without_nans(self):
        t = time(0.001)
        self.assertTrue(np.array_equal(env(t, 0, 0), (t < t[-1]) * 1.0))
        self.assertAlmostEqual(env(t, 0, 0.0005)[0], 1)

    def test_short_taps_load_and_silent_or_empty_samples_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            sf.write(Path(d) / "tap.wav", np.full((100, 2), 0.1), 48000)
            sf.write(Path(d) / "zero.wav", np.zeros((4000, 2)), 48000)
            sf.write(Path(d) / "empty.wav", np.zeros((0, 2)), 48000)
            late = np.zeros(48000 * 6 + 1)
            late[-1] = 0.5
            sf.write(Path(d) / "late.wav", late, 48000)
            bank = Bank(d)
            x, _ = bank.load("tap")
            self.assertTrue(np.isfinite(x).all() and np.allclose(x, 1))
            for name in ("zero", "empty", "late"):
                for _ in range(2):  # a refused sample is never cached
                    with self.assertRaises(ValueError):
                        bank.load(name)
            self.assertEqual(list(bank._cache), ["tap"])

    def test_short_hall_drops_reflections_outside_the_response_and_keeps_draws(self):
        a, b = np.random.default_rng(5), np.random.default_rng(5)
        send = np.zeros((480, 2))
        send[0] = 1
        wet = hall(send, a, length=0.1, reflections=((0.001, 0.5), (0.117, 0.11)))
        self.assertTrue(np.isfinite(wet).all() and wet.any())
        for _ in range(2):
            b.standard_normal(3 * 4800)
            for _ in range(2):
                b.uniform(-0.004, 0.004)
                b.choice([-1, 1])
        self.assertEqual(a.random(), b.random())
        for length in (0, 2 / 48000):
            with self.assertRaises(ValueError):
                hall(send, a, length=length)

    def test_pcm_hash_refuses_other_subtypes_with_a_clear_error(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "f.wav"
            sf.write(path, np.zeros((10, 2)), 48000, subtype="FLOAT")
            with self.assertRaisesRegex(ValueError, "not 24-bit PCM"):
                pcm_sha256(path)

    def test_pan_out_of_range_cannot_contaminate_the_mix(self):
        m = Mixer(1, 48)
        for pan in (1.01, -1.01, np.nan, np.full(48, 2)):
            with self.assertRaisesRegex(ValueError, "pan"):
                m.add(0, np.ones(48), 1, pan)
        self.assertFalse(m.dry.any() or m.send.any())

    def test_master_limits_a_hot_transient_on_both_channels(self):
        signal = np.zeros((48000, 2))
        signal[24000] = [12, -9]
        self.assertGreater(np.max(np.abs(master(signal, ceiling=1))), 0.858)
        limited = master(signal)
        self.assertAlmostEqual(np.max(np.abs(limited)), 0.858, places=10)
        self.assertLess(limited[24000, 1], 0)

    def test_pitch_names(self):
        self.assertEqual(pitch_of("UR1_C4_pp_RR1"), 60)
        self.assertEqual(pitch_of("VlnEns_v1_F#3_take"), 66)
        self.assertIsNone(pitch_of("VlnEns_v1_take"))
        self.assertEqual(pitch_of("VlnEns_susVib_F#3_v1"), 66)
        self.assertIsNone(pitch_of("gong_hit_f"))

    def test_hall_is_reverberate_over_hall_ir(self):
        send = np.zeros((4800, 2))
        send[10] = [1, -0.5]
        a, b = np.random.default_rng(9), np.random.default_rng(9)
        self.assertEqual(hall(send, a, length=0.05).tobytes(), reverberate(send, hall_ir(b, length=0.05)).tobytes())
        self.assertEqual(a.random(), b.random())

    def test_negative_reflection_indices_are_dropped_not_wrapped_to_the_tail(self):
        # delays well below zero give negative indices, which Python would otherwise add at ir[k] from the end
        def ir(reflections):
            return hall_ir(np.random.default_rng(11), length=0.1, reflections=reflections)

        silent = ir(((-0.03, 0.0), (-0.0201, 0.0), (0.01, 0.0)))
        for level in (0.5, -0.5):
            loud = ir(((-0.03, level), (-0.0201, level), (0.01, 0.0)))
            self.assertEqual(loud.tobytes(), silent.tobytes())
        # a tap is placed at int(delay * rate) after a jitter within +/-4 ms, so a 10 ms reflection always lands
        placed = ir(((-0.03, 0.0), (-0.0201, 0.0), (0.01, 0.5)))
        moved = np.flatnonzero(np.any(placed != silent, axis=1))
        self.assertEqual(len(moved), 2)  # one sample per channel
        self.assertTrue(all(0.006 * 48000 <= k <= 0.014 * 48000 for k in moved))
        self.assertTrue(np.allclose(np.abs((placed - silent)[moved].sum(axis=1)), 0.5))


class Streams(unittest.TestCase):
    def test_v1_digest_and_first_draw_are_pinned(self):
        # SHA-256(b"resonance.stream" || u64be 1 || u64be len || field for "1961", "room.hall", "impulse")
        enc = b"resonance.stream" + (1).to_bytes(8, "big")
        for field in (b"1961", b"room.hall", b"impulse"):
            enc += len(field).to_bytes(8, "big") + field
        self.assertEqual(stream_digest(1961, "room.hall", "impulse"), hashlib.sha256(enc).digest())
        self.assertEqual(stream_digest(1961, "room.hall", "impulse").hex(),
                         "686980261ee84d83d38591a898e704687621824226aecbb73c22eb25841b9f03")
        self.assertEqual(stream(1961, "room.hall", "impulse").random(), 0.6326763215782332)

    def test_encoding_is_unambiguous(self):
        keys = [(1, "ab", "c"), (1, "a", "bc"), (11, "a", "c"), (1, "1a", "c"), (1, "a\x00", "c"), (1, "a", "\x00c")]
        self.assertEqual(len({stream_digest(*k) for k in keys}), len(keys))

    def test_streams_do_not_share_draws(self):
        a = stream(7, "tap.1", "tuning")
        a.random(1000)
        self.assertEqual(stream(7, "tap.2", "tuning").random(), stream(7, "tap.2", "tuning").random())
        self.assertNotEqual(stream(7, "tap.1", "tuning").random(), stream(7, "tap.1", "timing").random())

    def test_inputs_are_validated(self):
        for seed in (-1, True, 1.0, "1", None):
            with self.assertRaisesRegex(ValueError, "seed"):
                stream_digest(seed, "a", "b")
        for name in ("", 3, None, b"a", "e\u0301", "\ud800"):
            with self.assertRaises(ValueError):
                stream_digest(1, name, "b")
            with self.assertRaises(ValueError):
                stream_digest(1, "a", name)
        stream_digest(1, "\u00e9", "b")  # NFC is accepted

    def test_digest_ignores_python_hash_seed_and_working_directory(self):
        code = "from resonance import stream_digest; print(stream_digest(1961, 'pass.gate.2', 'noise').hex())"
        outs = set()
        with tempfile.TemporaryDirectory() as d:
            for seed, cwd in (("0", ROOT), ("12345", d)):
                env = dict(os.environ, PYTHONHASHSEED=seed)
                outs.add(subprocess.run([sys.executable, "-c", code], cwd=cwd, env=env, capture_output=True,
                                        text=True, check=True).stdout)
        self.assertEqual(outs, {stream_digest(1961, "pass.gate.2", "noise").hex() + "\n"})


class Fetch(unittest.TestCase):
    """fetch.py checks size and SHA-256 unconditionally. Offline: downloads are faked."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("windward_fetch", MUSIC / "fetch.py")
        self.fetch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.fetch)
        self.dir = tempfile.TemporaryDirectory()
        self.fetch.folder = Path(self.dir.name)
        self.good = b"RIFF" + bytes(100)
        self.entry = {"path": "Keys/x.wav", "bytes": len(self.good), "sha256": hashlib.sha256(self.good).hexdigest()}

    def tearDown(self):
        self.dir.cleanup()

    def run_fetch(self, body):
        with mock.patch.object(self.fetch.rq, "urlopen", return_value=io.BytesIO(body)) as get, \
             mock.patch.object(self.fetch.time, "sleep"), mock.patch("builtins.print"):
            self.fetch.fetch(self.entry)
        return get.call_count

    def test_verified_download_is_written(self):
        self.assertEqual(self.run_fetch(self.good), 1)
        self.assertEqual((self.fetch.folder / "x.wav").read_bytes(), self.good)
        self.assertEqual(self.run_fetch(self.good), 0)

    def test_wrong_content_or_size_is_never_written(self):
        for body in (self.good[:-1] + b"x", self.good + b"x"):
            with self.assertRaises(RuntimeError):
                self.run_fetch(body)
            self.assertFalse((self.fetch.folder / "x.wav").exists())

    def test_damaged_cache_is_replaced(self):
        (self.fetch.folder / "x.wav").write_bytes(self.good[:-1] + b"x")
        self.assertEqual(self.run_fetch(self.good), 1)
        self.assertEqual((self.fetch.folder / "x.wav").read_bytes(), self.good)

    def test_check_is_not_an_assert(self):
        self.assertNotIn("assert", (MUSIC / "fetch.py").read_text())


def render(cmd, cwd):
    subprocess.run([sys.executable, *cmd], cwd=cwd, check=True, stdout=subprocess.DEVNULL)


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

    def test_windward_reproduces_both_reference_pcms(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "instruments").symlink_to(MUSIC / "instruments")
            shutil.copy(MUSIC / "score.py", d)
            render(["score.py", "--streams", "legacy", "--out", "legacy.wav"], d)
            render(["score.py"], d)
            self.assertEqual(pcm_sha256(Path(d) / "legacy.wav"), (WINDWARD, 1728000))
            self.assertEqual(pcm_sha256(Path(d) / "score.wav"), (WINDWARD_V1, 1728000))

    def test_one_cue_edits_leave_unrelated_windward_events_and_the_room_unchanged(self):
        spec = importlib.util.spec_from_file_location("windward_edits", MUSIC / "edits.py")
        edits = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(edits)
        lsb = 2.0**-23
        bases = {m: edits.run(m, instruments=MUSIC / "instruments") for m in ("legacy", "v1")}
        # A closing bar listed first used to terminate the loop, dropping 284 events.
        def closing_first(cues):
            cues["bars"].insert(0, cues["bars"].pop())

        with mock.patch.dict(edits.EDITS, {"closing_first": (closing_first, [])}):
            moved = edits.run("v1", "closing_first", MUSIC / "instruments")
        self.assertEqual(moved["events"], bases["v1"]["events"])
        self.assertEqual(moved["ir"].tobytes(), bases["v1"]["ir"].tobytes())
        del moved["events"]["bar.A.bass"]
        self.assertEqual(edits.compare(bases["v1"], moved, [])["unaffected_changed"], 1)
        del moved
        for name, (_, ids) in edits.EDITS.items():
            for mode, base in bases.items():
                with self.subTest(edit=name, streams=mode):
                    edited = edits.run(mode, name, MUSIC / "instruments")
                    if mode == "v1" and name == "retime":
                        # Two grid steps fall inside the mute. Every surviving part keeps its performance.
                        before, after = base["bar_e"], edited["bar_e"]
                        self.assertEqual(len(before), 25)
                        self.assertEqual(len(after), 23)
                        self.assertEqual(sum(map(len, after.values())), 27)
                        for eid, parts in after.items():
                            self.assertEqual(parts, [(at + 14400, *rest) for at, *rest in before[eid]])
                    r = edits.compare(base, edited, ids)
                    del edited
                    self.assertGreater(r["unaffected_events"], 500 if name != "retime" else 450)
                    if mode == "v1":
                        self.assertEqual(r["unaffected_changed"], 0)
                        self.assertTrue(r["room_ir_identical"])
                        if r["edit_onset_seconds"] is None:
                            self.assertEqual(r["premaster_max_abs_difference"], 0)
                        else:  # only FFT roundoff precedes the edit
                            self.assertLess(r["premaster_max_abs_difference_before_onset"], lsb)
                            self.assertGreaterEqual(r["premaster_first_difference_above_1_lsb_seconds"], r["edit_onset_seconds"])
                    else:  # the shared generator changes unrelated sound
                        self.assertGreater(r["unaffected_changed"], 10)
                        self.assertEqual(r["room_ir_identical"], name == "reorder")

    def test_duplicate_piano_id_is_rejected_even_without_random_draws(self):
        spec = importlib.util.spec_from_file_location("windward_score", MUSIC / "score.py")
        score = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(score)
        row = score.CUES["intro"][0]
        with self.assertRaisesRegex(ValueError, "duplicate event ID: intro.1"):
            score.render({"intro": [row, row]})

    def test_lantern_is_reproducible(self):
        with tempfile.TemporaryDirectory() as d:
            render([ROOT / "examples" / "lantern" / "cue.py"], d)
            self.assertEqual(pcm_sha256(Path(d) / "lantern.wav"), (LANTERN, 576000))


if __name__ == "__main__":
    unittest.main()
