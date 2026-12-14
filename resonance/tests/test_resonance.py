"""Run from the repository root: uv run --frozen --project resonance python -m unittest discover resonance/tests
The Windward and Lantern checks need the instruments from `make score` and are skipped without them.
Set RESONANCE_REQUIRE_INSTRUMENTS=1 to fail instead of skipping."""

import ast
import copy
from dataclasses import replace
from fractions import Fraction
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
from resonance import (Arrangement, At, Bank, Caesura, Conductor, Harmony, Mood, Mixer, Motif, Phrasing, Tempo, Voice, bass, broken, bubble, drift,
                       drops, env, filt, flow, hall, hall_ir, impact, master, pad, pcm_sha256, pitch_of, rain, reverberate,
                       rustle, stream, stream_digest, thunder, time, wind, write)
from resonance.composer import DOM7, MAJOR, MINOR
from resonance.spatial import AIR, OPEN, SEA, WATER, Environment, Path as Track, Plane, delay_samples, place, underwater
from resonance import studio

ROOT = Path(__file__).resolve().parents[2]
MUSIC = ROOT / "examples" / "windward" / "music"
WINDWARD = "fce7100c46bd3b5d4f8bcea3ad3012eefefdf514696e01cbe8dac87c7362ae77"  # legacy shared generator
WINDWARD_V1 = "489170b9d2a7691fb51f599f8a9b44490d5c452bec2be00740fd9b2c3f76e7e8"  # stream contract v1
WINDWARD_TIMELINE = "41039cf37384d0dbffe938557000b56cec68132f42988dbeeb9f233bf62918fc"  # Director baseline export
WINDWARD_SUNRISE = "84794878e651d6c2d9cfe5b65d78df60a8a95f0f57894362d45bbb73d3276aa4"  # sunrise at 21.90
LANTERN = "9e79cc6bd12bc9b82c47a6ca0ea62cab2964d3e456d2f2c8c45079ce27c1b07f"
LASTDROP = {  # contact cue masters, R0.3
    ("leaf", 1): "edc9419daa9674ff690c690f98914f72cef461964ce75c1419f1142fef2aacb4",
    ("leaf", 2): "29bbcf014f723f689b2e1c5a8b643e613d199c0b719caae092b8e49e6c6287c1",
    ("stream", 1): "e00f273ccf48c25a85b8a6c6b9abafe5833f742056415ab55288228cd6896e0d",
    ("stream", 2): "4297a100def09881b80ec0d6d8523550952084dc03b3f0b649b759d4788c0558",
}
CLIMB = {  # storm-to-orbit masters, R0.6
    "before": "289d523912118f62c61ee03961c5e3656dadf372a2f1708709f77d92513db22e",
    "ascent": "21d3b643906c67659c0dc5de7b012b2fb5024e3ada2744cc53d760dae2fc0cb1",
    "release": "28526d91178108cdf26d4268e4e733a2d499d1aca6f9d24dc92b0eee37be5e70",
}
FOLEY = {  # Last Drop opening stems, float64, R0.4
    "effects": "ce4ea4f8e07cae80278af39abf100077b4ebcaf3a48f4c1f47afae1115f48285",
    "ambience": "c700759776b4ac8060bb919e22846442043d1761d23f1f98696c4718141344a9",
}
STUDIO = {  # Last Drop opening stems, float64, R0.7. Effects and ambience are R0.4's.
    "music": "7e1ccf2fd63f8fb59f19a7e0c109c77f855b65cd230f7ebc7c3e1df47c18ff4b",
    "effects": FOLEY["effects"], "ambience": FOLEY["ambience"],
    "reverb": "493c1925778ecda0f841d5dba98565e1b0f46596012943eb7f4ff00ff7a612af",
}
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

    def test_at_adds_signed_offsets_exactly_and_rounds_once_ties_to_even(self):
        half = Fraction(1, 20)  # half a sample at 10 Hz
        self.assertEqual([At(5, o).index(10) for o in (-3 * half, -half, half, 3 * half)], [3, 5, 5, 7])
        self.assertEqual((At(5) - half - half).index(10), 4)  # rounding each step would give 5
        self.assertEqual((At(5) - 0.26).index(10), 2)
        m = Mixer(1, 10)
        m.add(At(5) - 3 * half, np.ones(2), 1, send=0)
        self.assertEqual(np.flatnonzero(m.dry[:, 0]).tolist(), [3, 4])
        with self.assertRaises(TypeError):
            At(5) + At(1)
        with self.assertRaises(TypeError):
            At(5.0)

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


class Studio(unittest.TestCase):
    def stems(self):
        rng = np.random.default_rng(4)
        stems = {name: rng.standard_normal((4800, 2)) * 0.3 for name in studio.STEMS}
        bus = 0.0
        for x in stems.values():  # a different order from export's, as a renderer may sum its buses
            bus = x + bus
        return stems, bus

    def test_float32_stems_sum_to_the_float64_bus_and_remix_changes_one_stem_only(self):
        stems, bus = self.stems()
        with tempfile.TemporaryDirectory() as d:
            r = studio.export(d, stems, bus, 48000, "s")
            self.assertTrue(r["passed"])
            self.assertLess(r["float32_max_abs_error"], 1e-6)
            self.assertGreater(r["float32_max_abs_error"], r["float64_max_abs_error"])
            self.assertLess(r["float64_max_abs_error"], 1e-15)
            self.assertNotIn("float64_files", r)
            self.assertEqual(sf.info(r["files"]["music"]).subtype, "FLOAT")
            self.assertTrue(np.array_equal(sf.read(Path(d) / "s-bus-float64.wav", dtype="float64")[0], bus))
            files = r["files"]
            a, b = studio.remix(files), studio.remix(files, {"effects": 2.0})
            effects = studio.remix({"effects": files["effects"]})
            self.assertLess(np.abs(b - a - effects).max(), 1e-15)
            with self.assertRaisesRegex(ValueError, "unknown stems"):
                studio.remix(files, {"dialogue": 0.5})

    def test_a_stem_missing_from_the_bus_fails_and_float64_stems_locate_it(self):
        stems, bus = self.stems()
        bus[1234, 1] += 1e-3  # a contribution no stem carries
        with tempfile.TemporaryDirectory() as d:
            r = studio.export(d, stems, bus, 48000, "s")
            self.assertFalse(r["passed"])
            self.assertEqual(r["float32_worst"], [1234, 1])
            self.assertAlmostEqual(r["float64_files_max_abs_error"], 1e-3, delta=1e-12)
            self.assertEqual(r["float64_files_worst"], [1234, 1])
            self.assertEqual(sf.info(r["float64_files"]["music"]).subtype, "DOUBLE")
        with self.assertRaisesRegex(ValueError, "match the bus shape"), tempfile.TemporaryDirectory() as d:
            studio.export(d, {"music": np.zeros((3, 2))}, np.zeros((4, 2)))
        with self.assertRaisesRegex(ValueError, "non-finite"), tempfile.TemporaryDirectory() as d:
            studio.export(d, {"music": np.full((4, 2), np.nan)}, np.zeros((4, 2)))

    def test_remix_requires_matching_time_bases_and_finite_scalar_gains(self):
        with tempfile.TemporaryDirectory() as d:
            files = {k: Path(d) / f"{k}.wav" for k in ("a", "b")}
            sf.write(files["a"], np.ones((32, 2)), 48000)
            for frames, rate in ((1, 48000), (32, 44100)):
                sf.write(files["b"], np.ones((frames, 2)), rate)
                with self.assertRaisesRegex(ValueError, "sample rate and frame count"):
                    studio.remix(files)
            for gain in (np.nan, np.inf, [1, 2]):
                with self.assertRaisesRegex(ValueError, "finite scalar"):
                    studio.remix(files, {"a": gain})
            with self.assertRaises(ValueError):
                studio.remix({})

    def test_export_keeps_reference_and_stem_files_distinct(self):
        with tempfile.TemporaryDirectory() as d:
            bus = np.ones((32, 2))
            for keys in (("bus",), ("music", "music-float64"), ("stem", "STEM"), ("sub/music",)):
                with self.assertRaises(ValueError):
                    studio.export(d, dict.fromkeys(keys, bus), bus)
            self.assertFalse(list(Path(d).iterdir()))

    def test_check_reports_balance_mono_fold_clipping_and_tail(self):
        x = np.zeros((1000, 2))
        x[:500, 0], x[:500, 1] = 0.5, 0.25
        x[100, 0] = 1.0
        r = studio.check(x, 1000)
        self.assertEqual(r["samples_at_full_scale"], 1)
        self.assertGreater(r["left_minus_right_db"], 6)
        self.assertGreater(r["correlation"], 0.99)
        self.assertEqual(r["tail"]["last_frame_above_floor"], 499)
        self.assertEqual(r["tail"]["seconds_after"], 0.5)
        self.assertIsNone(r["tail"]["final_100_ms_peak_dbfs"])
        anti = np.stack([np.ones(10), -np.ones(10)], axis=1)
        self.assertEqual(studio.check(anti)["correlation"], -1.0)
        self.assertIsNone(studio.check(anti)["mono_fold_db"])  # cancels completely
        self.assertIsNone(studio.check(np.stack([np.ones(10), np.zeros(10)], axis=1))["left_minus_right_db"])

    def test_lag_on_short_and_silent_clips(self):
        click = np.array([0., 1., 0., 0.])
        late = np.pad(click, (2, 0))
        self.assertEqual(studio.lag(click, late), 2)
        self.assertEqual(studio.lag(late, click), -2)
        self.assertIsNone(studio.lag(click, np.zeros(4)))
        self.assertIsNone(studio.lag(click, np.column_stack([click, -click])))
        with self.assertRaises(ValueError):
            studio.lag(click, [])

    def test_lag_refuses_inverted_and_out_of_window_matches(self):
        x = np.random.default_rng(22).normal(size=12000)
        self.assertIsNone(studio.lag(x, -x))
        late = np.pad(x, (5000, 0))
        self.assertIsNone(studio.lag(x, late))
        self.assertEqual(studio.lag(x, late, 5000), 5000)

    def test_match_reports_strength_and_refuses_unrelated_clips(self):
        rng = np.random.default_rng(5)
        x = rng.standard_normal((24000, 2))
        r = studio.match(x, np.roll(x, 37, axis=0))
        self.assertEqual((r["offset"], r["accepted"]), (37, True))
        self.assertGreater(r["strength"], 0.99)
        noisy = studio.match(x, x + 2 * rng.standard_normal(x.shape))  # same clip under 2x noise: weak
        self.assertLess(noisy["strength"], 0.5)
        self.assertEqual((noisy["offset"], noisy["accepted"]), (None, False))
        self.assertGreater(studio.match(x, x + 2 * rng.standard_normal(x.shape), minimum=0.3)["strength"], 0.4)
        unrelated = studio.match(x, rng.standard_normal((24000, 2)))
        self.assertFalse(unrelated["accepted"])
        self.assertIsNone(unrelated["offset"])
        self.assertEqual(studio.match(x, -x), {"offset": None, "strength": None, "accepted": False})
        with self.assertRaises(ValueError):
            studio.match(x, x, minimum=0)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "file checks use FFmpeg")
    def test_check_file_names_valid_bits_and_refuses_anything_but_full_width_pcm(self):
        tone = 0.5 * np.sin(2 * np.pi * 1000 * np.arange(4800) / 48000)[:, None].repeat(2, axis=1)
        with tempfile.TemporaryDirectory() as d:
            full, short = Path(d) / "full.wav", Path(d) / "short.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=1000:d=0.1", "-ac", "2",
                            "-c:a", "pcm_s24le", str(full)], check=True)  # WAVE_FORMAT_EXTENSIBLE
            data = bytearray(full.read_bytes())
            self.assertEqual(studio.wav_format(full)["valid_bits"], 24)
            data[38:40] = (20).to_bytes(2, "little")  # wValidBitsPerSample: 20 bits in 24-bit storage
            short.write_bytes(bytes(data))
            self.assertEqual(studio.wav_format(short) | {"valid_bits": 24}, studio.wav_format(full))
            self.assertEqual(studio.check_file(full, pcm_bits=24)["format"],
                             {"codec": "pcm_s24le", "storage_bits": 24, "valid_bits": 24, "endpoints": "counted"})
            self.assertEqual(studio.check_file(short)["format"]["endpoints"], "unsupported: 20 valid bits in 24-bit storage")
            files = {"short": short}
            for subtype in ("FLOAT", "PCM_16", "PCM_32"):
                files[subtype] = Path(d) / f"{subtype}.wav"
                sf.write(files[subtype], tone, 48000, subtype=subtype)
            files["aac"] = Path(d) / "x.m4a"
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(full), "-c:a", "aac", str(files["aac"])], check=True)
            self.assertIsNone(studio.wav_format(files["aac"]))
            self.assertTrue(studio.check_file(files["aac"])["format"]["endpoints"].startswith("unsupported codec aac"))
            for name, path in files.items():
                with self.subTest(file=name), self.assertRaisesRegex(ValueError, "full-width 24-bit"):
                    studio.check_file(path, pcm_bits=24)

    def test_tail_distinguishes_a_cut_from_a_short_fade(self):
        cut = np.full((4800, 2), 0.25)
        fade = cut.copy()
        fade[-960:] *= np.linspace(1, 0, 960)[:, None]
        a, b = (studio.check(x)["tail"] for x in (cut, fade))
        self.assertEqual(a["final_100_ms_peak_dbfs"], b["final_100_ms_peak_dbfs"])
        self.assertLess(b["final_1_ms_peak_dbfs"], a["final_1_ms_peak_dbfs"] - 20)
        self.assertEqual(a["last_frame_peak_dbfs"], -12.04)
        self.assertIsNone(b["last_frame_peak_dbfs"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "file checks use FFmpeg")
    def test_cli_measures_native_channels_and_both_pcm_endpoints(self):
        with tempfile.TemporaryDirectory() as d:
            files = []
            for channels in (1, 2, 6):
                path = Path(d) / f"tone-{channels}.wav"
                tone = 0.5 * np.sin(2 * np.pi * 1000 * np.arange(48000) / 48000)
                sf.write(path, np.repeat(tone[:, None], channels, axis=1), 48000, subtype="PCM_24")
                files.append(str(path))
            for bits in (16, 24, 32):
                path = Path(d) / f"rail-{bits}.wav"
                signal = np.zeros((44100, 2))
                unit = 2.0 ** (1 - bits)
                signal[:10, 0] = 1 - unit
                signal[10, 1] = -1
                signal[11] = [1 - 2 * unit, -1 + unit]
                sf.write(path, signal, 44100, subtype=f"PCM_{bits}")
                files.append(str(path))
            result = subprocess.run([sys.executable, "-m", "resonance", "check", *files],
                                    capture_output=True, text=True, check=True)
            reports = json.loads(result.stdout)
            for name, channels in zip(files[:3], (1, 2, 6)):
                r = reports[name]
                self.assertEqual((r["channels"], r["frames"], r["sample_rate_hz"]), (channels, 48000, 48000))
                self.assertEqual((r["peak_dbfs"], r["samples_at_full_scale"]), (-6.02, 0))
                self.assertEqual(r["correlation"], 1.0 if channels == 2 else None)
                self.assertEqual(r["mono_fold_db"], 0.0 if channels == 2 else None)
            for name in files[3:]:
                r = reports[name]
                self.assertEqual((r["frames"], r["sample_rate_hz"], r["samples_at_full_scale"]), (44100, 44100, 11))

    def test_lag_finds_a_delay_or_advance(self):
        x = np.random.default_rng(1).standard_normal((8000, 2))
        self.assertEqual(studio.lag(x, x), 0)
        self.assertEqual(studio.lag(x, np.roll(x, 37, axis=0)), 37)
        self.assertEqual(studio.lag(x, np.roll(x, -5, axis=0)), -5)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg measures loudness")
    def test_loudness_and_decode_round_trip_through_ffmpeg(self):
        t = np.arange(48000) / 48000
        x = np.stack([0.1 * np.sin(2 * np.pi * 997 * t)] * 2, axis=1)
        with tempfile.TemporaryDirectory() as d:
            sf.write(Path(d) / "x.wav", x, 48000, subtype="FLOAT")
            r = studio.loudness(Path(d) / "x.wav")
            self.assertAlmostEqual(r["true_peak_dbtp"], -20, delta=0.2)
            self.assertLess(np.abs(studio.decode(Path(d) / "x.wav") - x).max(), 1e-7)
            out = subprocess.run([sys.executable, "-m", "resonance", "check", str(Path(d) / "x.wav")],
                                 capture_output=True, text=True, check=True).stdout
            self.assertEqual(json.loads(out)[str(Path(d) / "x.wav")]["samples_at_full_scale"], 0)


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


class Foley(unittest.TestCase):
    SOUNDS = {"water": lambda r: impact(r, "water", 0.7), "leaf": lambda r: impact(r, "leaf", 0.7),
              "rustle": lambda r: rustle(r, 0.5, 0.5), "flow": lambda r: flow(r, 3, 0.5), "wind": lambda r: wind(r, 3, 0.5),
              "rain": lambda r: rain(r, 1, 0.5, "water"), "thunder": lambda r: thunder(r, 3, 0.8)}

    def test_same_stream_repeats_and_another_seed_varies_every_sound(self):
        for name, make in self.SOUNDS.items():
            with self.subTest(name):
                a, b, c = (make(stream(seed, name, "foley")) for seed in (1, 1, 2))
                self.assertTrue(np.array_equal(a, b))
                self.assertFalse(np.array_equal(a, c))
                self.assertEqual(a.shape, c.shape)
                self.assertLess(np.abs(a).max(), 1)

    def test_impacts_sound_on_contact_and_follow_intensity_size_and_surface(self):
        water = impact(stream(1, "x", "foley"), "water", 0.6)
        self.assertNotEqual(water[0], 0)
        self.assertEqual(len(water), 14400)
        self.assertEqual(len(impact(stream(1, "x", "foley"), "water", 0.6, size=0.5)), round(0.19 * 48000))
        rms = lambda g: np.sqrt(np.mean(impact(stream(1, "x", "foley"), "leaf", g) ** 2))
        self.assertLess(rms(0.2), rms(0.5))
        self.assertLess(rms(0.5), rms(0.9))
        self.assertFalse(np.array_equal(impact(stream(1, "x", "foley"), "leaf"), impact(stream(1, "x", "foley"), "water")))
        with self.assertRaisesRegex(ValueError, "surface"):
            impact(stream(1, "x", "foley"), "stone")

    def test_foley_band_level_rejects_leakage_from_a_louder_piano_tone(self):
        sys.path.insert(0, str(ROOT / "examples" / "lastdrop"))
        try:
            from foley import band_db
        finally:
            sys.path.pop(0)
        t = np.arange(48000) / 48000
        low = 0.8 * np.sin(2 * np.pi * 293.66 * t)
        high = 0.01 * np.sin(2 * np.pi * 6000 * t)
        for start in (12000, 12120, 12240):
            window = start, start + 2400, 2000, 16000
            self.assertLess(band_db(low, *window), -100)
            stereo = np.column_stack((high + low, high + low))
            self.assertAlmostEqual(band_db(stereo, *window), -43.01, delta=0.05)

    def test_zero_intensity_and_short_durations(self):
        for make in (rustle, wind, flow, rain, thunder):
            with self.subTest(sound=make.__name__):
                rng = stream(2, "short", "foley")
                self.assertFalse(make(rng, 0.1, 0).any())
                with self.assertRaisesRegex(ValueError, "seconds"):
                    make(rng, 0)
                with self.assertRaisesRegex(ValueError, "intensity"):
                    make(rng, 0.1, float("nan"))
        for duration in (0.1, 1, 1.6):
            y = thunder(stream(1, "short", "foley"), duration)
            self.assertEqual(y.shape, (round(48000 * duration), 2))
            self.assertTrue(np.isfinite(y).all() and y.any())
            self.assertFalse(y[-1].any())

    def test_invalid_foley_controls_fail_before_random_draws(self):
        rng = stream(1, "invalid", "foley")
        with self.assertRaisesRegex(ValueError, "surface"):
            rain(rng, 0.1, 0, "stone")
        with self.assertRaisesRegex(ValueError, "size"):
            impact(rng, size=0)
        with self.assertRaisesRegex(ValueError, "radius"):
            bubble(np.arange(100), -1)
        self.assertEqual(rng.random(), stream(1, "invalid", "foley").random())

    def test_bubble_rings_at_the_minnaert_frequency_from_its_start(self):
        t = (np.arange(4800) - 100) / 48000
        y = bubble(t, 1e-3, rise=0)
        self.assertTrue(np.all(y[:101] == 0))
        crossings = np.flatnonzero(np.diff(np.signbit(y[101:300])))
        self.assertAlmostEqual(48000 / np.diff(crossings).mean() / 2, 3260, delta=150)

    def test_sustained_sounds_do_not_repeat_and_end_on_time(self):
        x = flow(stream(1, "flow", "foley"), 8, 0.5).mean(axis=1)
        spec = np.fft.rfft(x - x.mean(), 2 * len(x))
        ac = np.fft.irfft(spec * np.conj(spec))[: len(x)]
        self.assertLess(np.abs(ac[4800 : len(x) // 2] / ac[0]).max(), 0.05)
        looped = np.tile(x[:96000], 4)
        spec = np.fft.rfft(looped - looped.mean(), 2 * len(looped))
        ac = np.fft.irfft(spec * np.conj(spec))[: len(looped)]
        self.assertGreater(ac[96000] / ac[0], 0.7)
        self.assertEqual(thunder(stream(1, "t", "foley"), 2.5, 0.9).shape, (120000, 2))
        self.assertLess(np.abs(thunder(stream(1, "t", "foley"), 2.5, 0.9)[-1]).max(), 1e-9)


class FakeBank:
    """Every key and pitch plays one second of a constant stereo sample at 1 kHz."""

    def nearest(self, key, p):
        return (np.ones((1000, 2)), 1000), 1.0


def tiny(phrasing=None):
    motif = Motif("m", [(0, 4, 1), (1, 2, 1), (2, 0, 2)])
    return Arrangement("t", motif, Harmony(60, [(-2, 7, DOM7), (0, 0, MAJOR), (1, 7, MAJOR), (2, 0, MAJOR)], end=4),
                       Tempo(Fraction(60), At(1500), cue_beat=2),
                       voices={r: Voice(r, release=0.01, cut=0) for r in ("melody", "pad", "arp", "bass", "drops")},
                       parts={"pad": pad(55, 72), "arp": broken(Fraction(1, 2), 48, 67), "bass": bass(1, 36),
                              "drops": drops(Fraction(1, 2), 72, 84, 0.5)},
                       phrasing=phrasing if phrasing is not None else
                       {r: Phrasing(humanize=0.01, jitter=0.1) for r in ("pad", "arp", "bass", "drops")})


class Composer(unittest.TestCase):
    def test_a_locked_motif_refuses_any_edit_and_beats_must_be_exact(self):
        rows = [(0, 4, 1), (1, 2, 1), (2, 0, 2)]
        lock = Motif("m", rows).digest
        self.assertEqual(Motif("m", rows, lock).digest, lock)
        for edit in ([(0, 4, 1), (1, 2, 1), (2, 1, 2)], [(0, 4, 1), (1, 2, 1), (2, 0, 3)], rows[:2]):
            with self.assertRaisesRegex(ValueError, "locked"):
                Motif("m", edit, lock)
        with self.assertRaises(TypeError):
            Motif("m", [(0.5, 0, 1)])
        with self.assertRaisesRegex(ValueError, "beat order"):
            Motif("m", [(1, 0, 1), (0, 0, 1)])

    def test_motif_cannot_be_rewritten_or_silently_truncated(self):
        phrase = Motif("m", [(0, 7, 1)])
        with self.assertRaises(AttributeError):
            phrase.rows = ()
        for pitch in (7.5, True, "7"):
            with self.assertRaises(TypeError):
                Motif("m", [(0, pitch, 1)], lock=phrase.digest)

    def test_humanized_melody_is_independent_of_accompaniment_seed(self):
        a = tiny({"melody": Phrasing(humanize=.02, jitter=.25)})
        rows = []
        for seed in (1, 2):
            notes = [n for n in a.compose(seed) if n.role == a.melody]
            rows.append(a.perform(notes, seed, Mixer(4, 1000), FakeBank()))
        self.assertEqual(rows[0], rows[1])
        self.assertNotEqual(rows[0][0][-1], 1)
        self.assertEqual(rows[0][-1][2], 1500)
        a.parts[a.melody] = pad(55, 72)
        with self.assertRaisesRegex(ValueError, "melody role"):
            a.compose(1)

    def test_invalid_clock_and_step(self):
        for bpm, meter in ((0, 4), (-60, 4), (60, 0)):
            with self.assertRaises(ValueError):
                Tempo(bpm, At(0), beats_per_bar=meter)
        for step in (0, -1):
            a = tiny()
            a.parts["arp"] = broken(step, 48, 67)
            with self.assertRaisesRegex(ValueError, "step"):
                a.compose(1)

    def test_tempo_pins_the_cue_beat_and_rounds_each_beat_once_ties_to_even(self):
        t = Tempo(Fraction(60 * 96000), At(100), cue_beat=4)  # half a sample per beat at 48 kHz
        self.assertEqual([t.at(b).index(48000) for b in (4, 5, 6, 7, 3, 1)], [100, 100, 101, 102, 100, 98])
        self.assertEqual(Tempo(Fraction(72), At(528000), 8).at(0).index(48000), 528000 - 8 * 40000)

    def test_a_seed_varies_the_accompaniment_and_never_the_melody(self):
        a = tiny()
        one, again, two = a.compose(1), a.compose(1), a.compose(2)
        self.assertEqual(one, again)
        melody = lambda notes: [n for n in notes if n.role == "melody"]
        self.assertEqual(melody(one), melody(two))
        self.assertEqual([(n.pitch, n.beat) for n in melody(one)], [(64, 0), (62, 1), (60, 2)])
        self.assertNotEqual(one, two)
        # spans shorter than a step are cut, never dropped or spilled into the next chord
        self.assertEqual([(n.beat, n.beats) for n in one if n.id.startswith("bass.1.")], [(0, 1)])

    def test_sparse_drops_keep_their_step_ids_across_rests(self):
        a = tiny()
        a.parts = {"drops": drops("1/2", 72, 84, 1)}
        grid = {n.beat: n.id for n in a.compose(1) if n.role == "drops"}
        a.parts = {"drops": drops("1/2", 72, 84, 0.5)}
        for seed in range(8):
            selected = {n.beat: n.id for n in a.compose(seed) if n.role == "drops"}
            self.assertLess(len(selected), len(grid))
            self.assertEqual(selected, {beat: grid[beat] for beat in selected})

    def test_bad_pattern_ranges_fail_even_when_every_step_rests(self):
        with self.assertRaisesRegex(TypeError, "At position"):
            Tempo(60, 100)
        a = tiny()
        for pattern in (drops(1, 61, 61, 0), broken(1, 61, 61), pad(60, 65, voices=4)):
            a.parts = {"bad": pattern}
            with self.assertRaisesRegex(ValueError, "pitch range"):
                a.compose(1)

    def test_each_chord_span_draws_from_its_own_stream(self):
        a = tiny()
        base = {n.id: n for n in a.compose(5)}
        a.harmony.rows[1] = (0, 9, MINOR, 9)  # reharmonize one chord
        edited = {n.id: n for n in a.compose(5)}
        changed = {i.split(".")[1] for i in base if i.count(".") == 2 and base[i] != edited.get(i)}
        self.assertEqual(changed, {"1"})

    def test_perform_places_the_cue_beat_exactly_and_humanizes_the_rest(self):
        a = tiny()
        rows = {}
        for seed in (1, 2):
            m = Mixer(4, 1000)
            rows[seed] = {r[0]: r for r in a.perform(a.compose(seed), seed, m, FakeBank())}
        for seed, r in rows.items():
            cue = [row for row in r.values() if row[2] == 1500]
            self.assertTrue({"m.2", "pad.3.0", "bass.3.0", "arp.3.0"} <= {row[0] for row in cue})
            self.assertEqual([r[f"m.{i}"][2] for i in range(3)], [-500, 500, 1500])  # 1 s per beat, cue at beat 2
        self.assertEqual([rows[1][f"m.{i}"] for i in range(3)], [rows[2][f"m.{i}"] for i in range(3)])
        off_beat = [i for i in rows[1] if not i.startswith("m.") and rows[1][i][2] != 1500 and i in rows[2]]
        self.assertTrue(any(rows[1][i] != rows[2][i] for i in off_beat))
        # without humanize or jitter nothing is drawn and every note sits on its beat
        plain = tiny({})
        for n_row, n in zip(plain.perform(plain.compose(1), 1, Mixer(4, 1000), FakeBank()), plain.compose(1)):
            self.assertEqual(n_row[2], 1500 + int((n.beat - 2) * 1000))


def conducted(phrasing=None, hold=0):
    """tiny() on a 1 kHz picture clock: beats 0, 1, 2 at samples 500, 1500, 2500 (less hold before beat 2)."""
    a = tiny(phrasing)
    a.harmony = Harmony(60, [(0, 0, MAJOR), (1, 7, MAJOR), (2, 0, MAJOR)], end=4)
    a.tempo = Caesura(Fraction(60), At(2500), cue_beat=2, hold=Fraction(hold))
    return a


CUES = {"open": 0, "lift": 1000, "reveal": 2500}
MOODS = {"open": Mood(0.5, {"melody": 1.0, "pad": 1.0, "bass": 0.5}),
         "lift": Mood(1.0, {"melody": 1.0, "arp": 1.0}, {"arp": Voice("arp2", release=0.01, cut=0)}),
         "reveal": Mood(0.8, {"melody": 1.0, "pad": 1.0}, subito=True)}


def conduct(a, moods=MOODS, silences=((2000, 2500),), fade=200, seed=1, tap=None):
    c = Conductor(CUES, "reveal", silences, fade)
    mixers = [Mixer(4, 1000) for _ in range(len(c.silences) + 1)]
    rows, dropped = [], []
    for n in a.compose(seed):
        for m in mixers:
            m.tap = tap and (lambda bus, x, pair, send, i=n.id, m=m: bus is m.dry and tap(i, x, pair))
        r, d = c.conduct(a, moods, seed, mixers, FakeBank(), [n])
        rows, dropped = rows + r, dropped + d
    return c, rows, dropped, c.hush([m.dry for m in mixers])


class Conducting(unittest.TestCase):
    def test_moods_choose_roles_instruments_and_dynamics_on_the_picture_clock(self):
        c, rows, dropped, mix = conduct(conducted({}))
        by = {r[0]: r for r in rows}
        self.assertEqual(by["m.0"][6:], ("open", "melody", 0.75))  # ramps 0.5 -> 1.0 toward lift; halfway at 500
        self.assertEqual(by["pad.0.0"][6:], ("open", "pad", 0.75))
        self.assertEqual(by["bass.0.0"][6:], ("open", "bass", 0.375))  # balance 0.5
        self.assertEqual(by["m.1"][6:], ("lift", "melody", 1.0))  # reveal is subito: lift holds its level
        self.assertEqual(by["arp.1.0"][6:], ("lift", "arp2", 1.0))  # re-orchestrated
        self.assertEqual(by["m.2"][2], 2500)
        self.assertEqual(by["m.2"][6:], ("reveal", "melody", 0.8))
        self.assertEqual({(d[1], d[2], d[4]) for d in dropped},
                         {("arp", "open", "tacet"), ("bass", "lift", "tacet"), ("pad", "lift", "tacet"),
                          ("arp", "lift", "silence"), ("bass", "reveal", "tacet"),
                          ("arp", "reveal", "tacet"), ("drops", "reveal", "tacet")})
        self.assertTrue(all(d[3] == 2000 for d in dropped if d[4] == "silence"))
        self.assertEqual([c.level(MOODS, s) for s in (0, 500, 1000, 2499, 2500, 3999)], [0.5, 0.75, 1.0, 1.0, 0.8, 0.8])

    def test_a_caesura_moves_only_the_beats_before_the_cue(self):
        t = Caesura(Fraction(60), At(2500), cue_beat=2, hold=Fraction(1, 2))
        self.assertEqual([t.at(b).index(1000) for b in (0, "3/2", 2, 3)], [0, 1500, 2500, 3500])
        self.assertEqual(Caesura(Fraction(60), At(2500), cue_beat=2).at(0).index(1000), 500)
        with self.assertRaisesRegex(ValueError, "negative"):
            Caesura(Fraction(60), At(0), hold=Fraction(-1))

    def test_silence_is_exact_zero_and_cuts_tails_and_later_segments_on_both_sides(self):
        c = Conductor(CUES, "reveal", [(2000, 2500)], 200)
        early, late = np.ones((4000, 2)), np.ones((4000, 2))
        mix = c.hush([early, late])
        self.assertTrue(np.array_equal(mix[:1800], early[:1800]))  # only the earlier segment before the fade
        self.assertTrue(np.all(np.diff(mix[1800:2000, 0]) < 0) and 0 < mix[1999, 0] < 1e-3)
        self.assertFalse(mix[2000:2500].any())
        self.assertTrue(np.array_equal(mix[2500:], late[2500:]))  # the earlier tail never returns
        self.assertTrue(np.array_equal(c.hush([early, late], origin=-1000)[1000:2800], early[1000:2800]))
        for parts in ([early], [early, late, late], [early, late[:-1]], [early[:, 0], late[:, 0]]):
            with self.assertRaisesRegex(ValueError, "segment"):
                c.hush(parts)
        with self.assertRaisesRegex(ValueError, "one per segment"):
            c.conduct(conducted({}), MOODS, 1, [Mixer(4, 1000)], FakeBank())
        _, rows, _, mix = conduct(conducted({}))
        self.assertTrue(mix[:2000].any() and mix[2500:].any())
        self.assertFalse(mix[2000:2500].any())

    def test_segment_clocks_agree_and_rows_report_requested_length(self):
        c = Conductor(CUES, "reveal", [(1501, 2500)])
        with self.assertRaisesRegex(ValueError, "share a sample rate"):
            c.conduct(conducted({}), MOODS, 1, [Mixer(4, 1000), Mixer(4, 2000)], FakeBank())
        _, rows, _, mix = conduct(conducted({}), silences=[(1501, 2500)], fade=0)
        note = next(row for row in rows if row[0] == "m.1")
        self.assertEqual(note[2:4], (1500, 1010))
        self.assertFalse(mix[1501:2500].any())

    def test_locked_melody_onsets_refuse_silence_and_zero_gain(self):
        a = conducted({})
        lost = {"tacet": dict(MOODS, lift=Mood(1.0, {"arp": 1.0})),
                "zero gain": dict(MOODS, lift=Mood(1.0, {"melody": 0.0, "arp": 1.0})),
                "zero gain ": dict(MOODS, lift=Mood(1.0, {"melody": 1.0}, {"melody": Voice("melody", gain=0)})),
                "zero gain  ": dict(MOODS, open=Mood(0.0, {"melody": 1.0}), lift=replace(MOODS["lift"], subito=True))}
        for why, moods in lost.items():
            with self.subTest(why=why), self.assertRaisesRegex(ValueError, f"m\\.[01] .* lost to {why.strip()}"):
                conduct(a, moods)
        with self.assertRaisesRegex(ValueError, "m\\.1 .* lost to silence"):
            conduct(a, silences=[(1400, 1600)], fade=0)
        with self.assertRaisesRegex(ValueError, "m\\.1 .* lost to the fade"):
            conduct(a, silences=[(1600, 1700)], fade=200)

    def test_the_heard_onset_decides_whether_a_humanized_note_crosses_a_silence_edge(self):
        for role in ("melody", "arp"):
            a = conducted({role: Phrasing(humanize=0.2)})
            n = next(n for n in a.compose(1) if n.role == role and n.beat == 1)
            s, heard = a.tempo.at(n.beat).index(1000), a.onset(n, 1)[0].index(1000)
            self.assertNotEqual(s, heard)
            edge = [(heard, s)] if heard < s else [(s + 1, heard + 1)]  # scheduled outside, heard inside
            with self.subTest(role=role):
                if role == "melody":
                    with self.assertRaisesRegex(ValueError, f"{n.id} scheduled at sample {s}, heard at {heard}"):
                        conduct(a, silences=edge, fade=0)
                else:
                    _, rows, dropped, _ = conduct(a, silences=edge, fade=0)
                    self.assertIn((n.id, "silence"), {(d[0], d[4]) for d in dropped})
                    self.assertNotIn(n.id, {r[0] for r in rows})

    def test_an_edit_to_one_mood_reaches_only_its_section_and_the_ramp_into_it(self):
        def run(moods):
            taps = {}
            _, rows, dropped, mix = conduct(conducted(), moods, tap=lambda i, x, pair: taps.setdefault(i, []).append(
                (x, pair.tobytes())))
            where = {r[0]: r[6] for r in rows} | {d[0]: d[2] for d in dropped}
            return taps, where

        base, where = run(MOODS)
        arp = Voice("arp2", gain=0.5, release=0.01, cut=0)
        for edit, reached in ((dict(MOODS, lift=replace(MOODS["lift"], voices={"arp": arp})), {"lift"}),
                              (dict(MOODS, reveal=replace(MOODS["reveal"], level=0.4)), {"reveal"}),
                              (dict(MOODS, lift=replace(MOODS["lift"], level=0.6)), {"open", "lift"})):
            taps, w = run(edit)
            changed = {i for i in base.keys() | taps.keys() if base.get(i) != taps.get(i)}
            self.assertTrue(changed)
            self.assertEqual({(where | w)[i] for i in changed}, reached)

    def test_bad_cues_moods_and_clocks_are_refused(self):
        bad = [
            (TypeError, "integer samples", lambda: Conductor({"a": 0.0, "r": 10}, "r")),
            (TypeError, "integer samples", lambda: Conductor({}, "r")),
            (ValueError, "increasing", lambda: Conductor({"a": 10, "r": 10}, "r")),
            (ValueError, "not a cue", lambda: Conductor(CUES, "end")),
            (ValueError, "contain the reveal", lambda: Conductor(CUES, "reveal", [(2400, 2600)])),
            (ValueError, "start < end", lambda: Conductor(CUES, "reveal", [(2000, 2000)])),
            (ValueError, "ordered", lambda: Conductor(CUES, "reveal", [(1500, 1800), (1700, 2000)])),
            (ValueError, "ordered", lambda: Conductor(CUES, "reveal", [(100, 200)], fade=200)),
            (ValueError, "fade", lambda: Conductor(CUES, "reveal", fade=-1)),
            (ValueError, "finite", lambda: Mood(float("nan"), {})),
            (ValueError, "finite", lambda: Mood(1.0, {"melody": -1})),
            (ValueError, "finite", lambda: Mood(True, {})),
            (TypeError, "Voice", lambda: Mood(1.0, {}, {"melody": "pn"})),
            (ValueError, "must match cues", lambda: conduct(conducted({}), {k: MOODS[k] for k in ("open", "lift")})),
            (ValueError, "unknown roles", lambda: conduct(conducted({}), dict(MOODS, lift=Mood(1.0, {"melody": 1, "harp": 1})))),
        ]
        for error, text, call in bad:
            with self.subTest(text=text), self.assertRaisesRegex(error, text):
                call()
        for cue in (At(2400), At(2500, Fraction(1, 1000))):
            a = conducted({})
            a.tempo = Caesura(Fraction(60), cue, cue_beat=2)
            with self.assertRaisesRegex(ValueError, "pin beat 2 to the reveal"):
                conduct(a)
        c = Conductor({"open": 1000, "lift": 1200, "reveal": 2500}, "reveal")
        with self.assertRaisesRegex(ValueError, "before the first cue"):
            c.conduct(conducted({}), {"open": MOODS["open"], "lift": MOODS["lift"], "reveal": MOODS["reveal"]}, 1,
                      [Mixer(4, 1000)], FakeBank())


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


def load(name):
    """A Windward module by file. sunrise imports edits and score from the music folder."""
    sys.path.insert(0, str(MUSIC))
    spec = importlib.util.spec_from_file_location(f"windward_{name}", MUSIC / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def zero_crossing_hz(y, a, b, rate=48000):
    s = y[a:b]
    z = np.flatnonzero((s[:-1] < 0) & (s[1:] >= 0))
    f = z + -s[z] / (s[z + 1] - s[z])
    return (len(f) - 1) / ((f[-1] - f[0]) / rate)


class Spatial(unittest.TestCase):
    R = 48000

    def test_a_known_distance_lightning_marker_arrives_once_on_directors_rounded_sample(self):
        # Director's flash 5.00003125 s and delay 0.12503125 s are both half-sample ties: 240001.5 and 6001.5.
        # 42.88571875 m at 343 m/s is exactly that delay. Each is rounded to even, then added.
        click = np.zeros(8)
        click[0] = 1
        self.assertEqual(delay_samples("42.88571875", self.R, AIR), 6002)
        first, y = place(click, At(240002), Track.still(("42.88571875", 0, 0)), Track.still((0, 0, 0)), self.R)
        heard = first + np.flatnonzero(np.abs(y).sum(axis=1))
        self.assertEqual(list(heard), [246004])  # not 246003 (sum rounded) nor 252006 (delay added twice)
        self.assertAlmostEqual(np.hypot(*y[heard[0] - first]), np.sqrt(2) / 42.88571875)  # Mixer: L² + R² = 2 g²
        self.assertEqual(y[heard[0] - first, 0], 0)  # on the listener's +x axis: right channel only
        self.assertEqual(place(click, 240002 / self.R, Track.still((343, 0, 0)), Track.still((0, 0, 0)), self.R)[0],
                         240002)

    def test_a_moving_listener_hears_doppler_one_over_r_and_its_side(self):
        f0, R = 1000.0, self.R
        t = np.arange(16 * R) / R
        ear = Track([0, 16], [(0, 0, 0), (0, 0, 160)])  # 10 m/s along +z, past a tower 10 m to the right at 8 s
        first, y = place(np.sin(2 * np.pi * f0 * t), 0, Track.still((10, 0, 80)), ear, R, width=0.8)
        self.assertEqual(first, 0)
        self.assertTrue(np.isfinite(y).all())
        for at in (6, 7, 9, 10):
            u = np.array([10, 0, 80 - 10 * at]) / np.hypot(10, 80 - 10 * at)
            with self.subTest(at=at):
                self.assertAlmostEqual(zero_crossing_hz(y.sum(axis=1), at * R - 2400, at * R + 2400),
                                       f0 * (1 + 10 * u[2] / AIR), delta=0.02)
        power = lambda at: np.mean((y[at * R - 2400:at * R + 2400] ** 2).sum(axis=1))
        self.assertAlmostEqual(10 * np.log10(power(8) / power(6)), 20 * np.log10(np.hypot(10, 20) / 10), delta=0.01)
        left, right = (np.sqrt(np.mean(y[8 * R - 240:8 * R + 240, i] ** 2)) for i in (0, 1))
        self.assertAlmostEqual(20 * np.log10(right / left), 10 * np.log10(1.8 / 0.2), delta=0.01)

    def test_a_moving_source_uses_its_emission_time(self):
        f0, R = 500.0, self.R
        t = np.arange(8 * R) / R
        for z0, z1, expected in ((260, 20, f0 / (1 - 30 / AIR)), (20, 260, f0 / (1 + 30 / AIR))):
            source = Track([0, 8], [(0, 0, z0), (0, 0, z1)])  # 30 m/s straight toward or away from the listener
            with self.subTest(z0=z0):
                first, y = place(np.sin(2 * np.pi * f0 * t), 0, source, Track.still((0, 0, 0)), R)
                self.assertAlmostEqual(zero_crossing_hz(y[:, 0], 4 * R, 5 * R), expected, delta=0.005)

    def test_a_retime_moves_the_output_by_exactly_the_same_samples_and_repeats_are_identical(self):
        x = np.sin(np.arange(3 * self.R) * 0.05) * np.hanning(3 * self.R)
        a = place(x, At(96000), Track([2, 5], [(4, 1, -30), (4, 1, 30)]), Track.still((0, 1, 0)), self.R,
                  environment=SEA)
        b = place(x, At(120000), Track([Fraction(5, 2), Fraction(11, 2)], [(4, 1, -30), (4, 1, 30)]),
                  Track.still((0, 1, 0)), self.R, environment=SEA)
        self.assertEqual(b[0] - a[0], 24000)
        self.assertTrue(np.array_equal(a[1], b[1]))
        again = place(x, At(96000), Track([2, 5], [(4, 1, -30), (4, 1, 30)]), Track.still((0, 1, 0)), self.R,
                      environment=SEA)
        self.assertTrue(np.array_equal(a[1], again[1]))
        # The tail is kept: the last emitted sample arrives inside the output, after the moving source's delay.
        last = int(np.flatnonzero(np.abs(a[1]).sum(axis=1) > 0)[-1])
        self.assertGreaterEqual(last, len(x) - 1 + round(np.hypot(4, 30) / AIR * self.R) - 2)
        self.assertTrue(np.isfinite(a[1]).all())

    def test_a_reflection_arrives_from_its_image_with_its_coefficient(self):
        click = np.zeros(8)
        click[0] = 1
        flat = Environment("test", AIR, (Plane(1, 0, 0.5),))
        first, y = place(click, 0, Track.still((0, 2, 10)), Track.still((0, 2, 0)), self.R, environment=flat)
        hits = np.flatnonzero(y[:, 0])
        image = np.sqrt(100 + 16)
        self.assertEqual(list(hits), [delay_samples(10, self.R), delay_samples(image, self.R)])
        self.assertTrue(np.allclose(y[hits, 0], [1 / 10, 0.5 / image]))  # straight ahead: centred, unit pan law
        self.assertTrue(np.array_equal(y[:, 0], y[:, 1]))

    def test_under_water_sound_is_faster_inverted_at_the_surface_and_low_passed(self):
        click = np.zeros(8)
        click[0] = 1
        source, ear = Track.still((0, -1, 3)), Track.still((0, -1, 0))
        surface = Environment("surface only", WATER, (Plane(1, 0, -0.9),))
        y = place(click, 0, source, ear, self.R, environment=surface)[1][:, 0]
        hits = np.flatnonzero(y)
        self.assertEqual(list(hits), [delay_samples(3, self.R, WATER), delay_samples(np.sqrt(13), self.R, WATER)])
        self.assertLess(y[hits[1]], 0)
        self.assertEqual(hits[0], 97)  # 3 m: 97.2 samples in water, 419.8 in air
        tone = np.sin(2 * np.pi * 4000 * np.arange(self.R) / self.R)
        level = lambda env: np.sqrt(np.mean(place(tone, 0, source, ear, self.R, environment=env)[1][4800:-4800] ** 2))
        self.assertLess(20 * np.log10(level(underwater(0, -4)) / level(OPEN)), -20)
        self.assertEqual(np.flatnonzero(place(click, 0, source, ear, self.R, environment=underwater(0, -4))[1][:, 0])[0], 97)

    def test_a_lone_sample_read_between_two_output_samples_is_kept(self):
        # The listener moves, so the single sample arrives between output samples; it splits, never vanishes.
        first, y = place([1], 0, Track.still((1, 0, 0)), Track([0, 1], [(0, 0, 0), (0, 1, 0)]), self.R)
        hits = np.flatnonzero(np.abs(y).sum(axis=1))
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[1], hits[0] + 1)
        self.assertAlmostEqual(y[hits, 1].sum(), np.sqrt(2) / np.hypot(1, 0) * 1.0, delta=0.01)  # pan right, 1/r at 1 m
        self.assertTrue(np.isfinite(y).all())

    def test_right_axis_cannot_reverse_between_samples(self):
        source, ear = Track.still((1, 0, 0)), Track.still((0, 0, 0))
        for n in (4801, 47999):
            times = [0, Fraction(n, self.R)]
            axis = Track(times, [(1, 0, 0), (-1, 0, 0)])
            with self.subTest(n=n), self.assertRaisesRegex(ValueError, "reverse"):
                place(np.ones(n), 0, source, ear, self.R, right=axis)
        turn = Track(times, [(1, 0, 0), (0, 0, 1)])
        self.assertTrue(np.isfinite(place(np.ones(n), 0, source, ear, self.R, right=turn)[1]).all())

    def test_refuses_malformed_paths_parameters_and_degenerate_axes_cleanly(self):
        here, there = Track.still((1, 0, 0)), Track.still((0, 0, 0))
        bad = [lambda: Track([0], [(1, 2)]), lambda: Track([0], [("a", 0, 0)]), lambda: Track([0], [(np.nan, 0, 0)]),
               lambda: Track([0], [(True, 0, 0)]), lambda: Track([0], [(1e400, 0, 0)]), lambda: Track([0, 1], [(0, 0, 0)]),
               lambda: Track([1, 1], [(0, 0, 0), (0, 0, 1)]), lambda: Track([], []),
               lambda: Environment("still", 0), lambda: Environment("x", float("inf")), lambda: Environment("x", -343),
               lambda: Environment("x", AIR, cutoff=float("nan")), lambda: Plane(3, 0, 0.5), lambda: Plane(1, 0, 1.5),
               lambda: Plane(1, float("nan"), 0.5), lambda: Plane(1, 0, 0.5, 0),
               lambda: place([1], 0, here, there, right=(0, 0, 0)),
               lambda: place([1], 0, here, there, right=(1, 0)),
               lambda: place([1], 0, here, there, right=Track([0, 1], [(1, 0, 0), (0, 0, 0)])),
               lambda: place(np.ones(48000), 0, here, there, right=Track([0, 1], [(1, 0, 0), (-1, 0, 0)])),
               lambda: place([1], 0, here, there, reference=float("nan")), lambda: place([1], 0, here, there, reference=0),
               lambda: place([1], 0, here, there, width=float("inf")), lambda: place([1], 0, here, there, width=1.5),
               lambda: place([1], float("nan"), here, there), lambda: place([1], 0, here, there, rate=0),
               lambda: place([1], 0, here, there, rate=48000.5), lambda: place([np.inf], 0, here, there),
               lambda: place([], 0, here, there), lambda: place([1], 0, (1, 0, 0), there),
               lambda: place([1], 0, here, there, environment=Environment("x", AIR, cutoff=30000))]
        for i, call in enumerate(bad):
            with self.subTest(i=i), self.assertRaises(ValueError):
                call()

    def test_refuses_orbital_speeds_inexact_times_and_broken_intervals(self):
        with self.assertRaisesRegex(ValueError, "subsonic"):
            place(np.ones(4), 0, Track([0, 1], [(0, 0, 0), (0, 0, 200)]), Track.still((5, 0, 0)), self.R)
        with self.assertRaisesRegex(ValueError, "subsonic"):  # 800 m/s is fine in water, not in air
            place(np.ones(4), 0, Track.still((0, 0, 9)), Track([0, 1], [(0, 0, 0), (0, 0, 800)]), self.R)
        place(np.ones(4), 0, Track.still((0, 0, 900)), Track([0, 1], [(0, 0, 0), (0, 0, 700)]), self.R,
              environment=underwater(10, -10))
        with self.assertRaises(TypeError):
            Track([0, 0.5], [(0, 0, 0), (0, 0, 1)])
        with self.assertRaisesRegex(ValueError, "does not start"):
            Track.intervals([["0", "1", [0, 0, 0], [0, 0, 1]], ["1", "2", [0, 0, 2], [0, 0, 3]]])
        p = Track.intervals([["0", "8", [0, 3, 0], [0, 3, 80]], [[8, 1], [11, 1], [0, 3, 80], [0, 3, 110]]])
        self.assertEqual((p.times, p.speed()), ([0, 8, 11], 10.0))

    @unittest.skipUnless(shutil.which("clang++"), "the Windward CPU path export needs clang++")
    def test_windward_cpu_export_pins_its_sources_and_passes_only_directors_real_path_profile(self):
        sys.path.insert(0, str(ROOT / "examples" / "windward"))
        try:
            import paths
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as d:
            motion, verdict = paths.export(Path(d))
            view = json.loads((Path(d) / "paths.json").read_bytes())
        self.assertEqual(motion["sources"], paths.SOURCES)
        self.assertIn("examples/windward/paths.cpp", paths.SOURCES)
        self.assertEqual(motion["frame_id"], "windward.world.x-right.y-up.z-forward")
        self.assertEqual(view["paths"]["camera"]["frame_id"], "windward.demo.x-right.y-up.z-forward")
        self.assertEqual(len(motion["camera_knots"]), 36 * 48 + 1)
        self.assertEqual([round(t["camera_crossing_seconds"] * 48000) for t in motion["towers"].values()],
                         [384375, 530943, 675686])
        self.assertEqual(view["paths"]["pass.tower.2"]["intervals"][0][2], [-14, 2, -213])
        self.assertEqual((verdict["d0.3"]["exit_status"], verdict["d0.3"]["accepted"]), (2, False))
        # argparse's prog prefix varies with the Python version: compare the message after it.
        self.assertEqual(verdict["d0.3"]["stderr"].split("error: ", 1)[1],
                         "pass.tower.2: camera at z=-213 expected at 11 s, got no knot")
        self.assertTrue(verdict["windward.aether.1"]["accepted"])
        self.assertEqual([p["crossing_minus_cue_samples"] for p in verdict["windward.aether.1"]["report"]["passes"].values()],
                         [375, 2943, 3686])
        for stale in ("examples/windward/world.metal", "examples/windward/paths.cpp"):
            with mock.patch.dict(paths.SOURCES, {stale: "0" * 64}):
                with self.assertRaisesRegex(ValueError, f"source changed.*{stale}"):
                    paths.source_pins()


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

    def test_director_sunrise_edit_moves_every_linked_event_and_knot_by_24000_samples(self):
        sunrise = load("sunrise")
        with tempfile.TemporaryDirectory() as d:
            r = sunrise.prove(Path(d) / "out", instruments=MUSIC / "instruments")
        self.assertEqual(r["master_pcm_sha256"]["default"], WINDWARD_V1)
        self.assertEqual(r["master_pcm_sha256"]["before"], WINDWARD_TIMELINE)
        self.assertEqual(r["master_pcm_sha256"]["after"], WINDWARD_SUNRISE)
        self.assertEqual(len(r["warnings"]), 4)  # kept: two overlaps and two late ticks still play
        self.assertIn("--review", r["unreviewed_export_refused"])
        for cut, sample in (("before", 1027200), ("after", 1051200)):
            self.assertEqual(r["director"][cut], {"sunrise_sample": sample, "grid_tick0_lead": -1200, "crash_lead": -480,
                                                  "gong_lead": -480, "reveal_ticks_sounding": [0, 3, *range(6, 14)]})
        linked, fixed = r["linked"], r["fixed"]
        self.assertEqual((linked["events"], linked["moved_exactly_24000_samples"], linked["contributions"]), (40, 40, 48))
        self.assertEqual((fixed["events"], fixed["identical"]), (501, 501))
        self.assertTrue(all(a == b > 0 for a, b in fixed["identical_of_group"].values()))
        self.assertTrue(fixed["room_ir_identical"])
        self.assertEqual({k: (v["moved_24000"], v["other"]) for k, v in r["knots"].items()},
                         {"music": (2, 0), "wet": (2, 0), "mix": (3, 0)})
        pre = r["premaster"]
        self.assertLess(pre["mix_max_abs_difference_before_onset"], 2.0**-23)  # FFT roundoff only
        self.assertGreaterEqual(pre["first_mix_difference_above_1_lsb_sample"], pre["onset_sample"])
        same = r["timeline_baseline_vs_default"]
        self.assertEqual((same["events_identical"], same["differ"]), (541, []))
        self.assertLess(same["mix_max_abs_difference"], 2.0**-23)

    def test_moving_the_reveal_row_keeps_its_grid_lead_and_late_violas(self):
        edits = load("edits")

        def later(cues):
            rows = cues["bars"]
            i = next(k for k, row in enumerate(rows) if row[0] == "orchestra.bar")
            rows[i] = (rows[i][0], 21.90, *rows[i][2:])

        with mock.patch.dict(edits.EDITS, {"later": (later, [])}):
            before, after = (edits.run("v1", e, MUSIC / "instruments")["parts"] for e in (None, "later"))
        ticks = sorted(int(e.rsplit(".", 1)[1]) for e in after if e.startswith("orchestra.bar.tick."))
        self.assertEqual(ticks, [0, 3, *range(6, 14)])  # R0.1a added violas on 0-5 and lost the 25 ms lead
        for eid, parts in after.items():
            if eid.startswith("orchestra.bar."):
                self.assertEqual(parts, [(a + 24000, *rest) for a, *rest in before[eid]], eid)

    def test_director_mute_is_honored_and_bad_exports_are_refused(self):
        score = load("score")
        sunrise = load("sunrise")
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)

            def cut(name, change=None, *edit):
                data = json.loads((ROOT / "director/windward.json").read_text())
                if change:
                    change({row["id"]: row for row in data["bindings"]}, data)
                (d / f"{name}.json").write_text(json.dumps(data))
                subprocess.run([sys.executable, "-S", ROOT / "director/timeline.py", d / f"{name}.json", "--export",
                                d / name, *edit], check=True, capture_output=True)
                return d / name

            sunrise.export(d / "before")
            sunrise.export(d / "after", "--set", "sunrise", "21.90")
            for args, message in [((d / "after",), "pass --review"),
                                  ((d / "after", None, sunrise.BASELINE), "stale export"),
                                  ((d / "after", sunrise.SUNRISE, ""), "different revisions"),
                                  ((d / "after", "", sunrise.SUNRISE), "different revisions"),
                                  ((d / "before", sunrise.SUNRISE), "stale export"),
                                  ((d / "before", sunrise.BASELINE, sunrise.SUNRISE), "different revisions"),
                                  ((d / "missing",), "manifest.json")]:
                with self.subTest(args=args), self.assertRaisesRegex(ValueError, message):
                    score.timeline(*args)
            score.timeline(d / "after", sunrise.SUNRISE, sunrise.SUNRISE)
            tampered = d / "after" / "resonance.json"
            tampered.write_bytes(tampered.read_bytes().replace(b"1051200", b"1051201", 1))
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                score.timeline(d / "after", reviewed=sunrise.SUNRISE)

            def drop_crash(bindings, data):
                data["bindings"].remove(bindings["sound.crash"])

            def split_mix(bindings, data):
                data["checks"]["joins"] = []
                bindings["bus.mix_decay"]["offsets_seconds"][0] = "0.10"

            for name, change, message in [
                ("nogrid", lambda b, data: data["checks"].update(grids=[]), "sound.grid needs 14"),
                ("shortgrid", lambda b, data: data["checks"]["grids"][0].update(count=13), "sound.grid needs 14"),
                ("gap", split_mix, "must share a knot"),
                ("rate", lambda b, data: data.update(sample_rate_hz=44100), "unsupported clock"),
                ("long", lambda b, data: data.update(duration_seconds="37"), "unsupported clock"),
                ("crash", drop_crash, r"missing.*sound\.crash"),
                ("kind", lambda b, data: b["sound.drum"].update(kind="span", offsets_seconds=["0", "+0.1"]), "sound.drum"),
                ("span", lambda b, data: b["orchestra.bar"].update(offsets_seconds=["0", "+2.50"]), "spans 120000"),
            ]:
                with self.subTest(name), mock.patch.object(score, "Bank") as bank:
                    with self.assertRaisesRegex(ValueError, message):
                        score.render(timeline=score.timeline(cut(name, change)), instruments=MUSIC / "instruments")
                    bank.assert_not_called()

            # A mute ending at project end carries sample_end_exclusive instead of cue_sample.
            end = cut("end", lambda b, data: b["grid.mute"].update(times_seconds=["34", "36"]))
            with mock.patch.object(score, "Bank", side_effect=RuntimeError("ready to load")):
                with self.assertRaisesRegex(RuntimeError, "ready to load"):
                    score.render(timeline=score.timeline(end))

            def mute(bindings, data):
                bindings["grid.mute"]["times_seconds"] = ["21.3", "21.5625"]  # open: tick 1 sits on the end

            folder = cut("mute", mute)
            revision = json.loads((folder / "report.json").read_text())["revision"]
            with self.assertRaisesRegex(ValueError, "pass --review"):
                score.timeline(folder)
            heard = set()
            score.render(tap=lambda eid, *rest: heard.add(eid), instruments=MUSIC / "instruments",
                         timeline=score.timeline(folder, reviewed=revision))
            ticks = sorted(int(e.rsplit(".", 1)[1]) for e in heard if e.startswith("orchestra.bar.tick."))
            self.assertEqual(ticks, [3, *range(6, 14)])

    def test_performance_ids_from_two_sources_are_rejected_but_layers_are_not(self):
        score = load("score")
        for eid, source in (("chimes", "fixed"), ("bar.A.bass", "bars")):
            cues = copy.deepcopy(score.CUES)
            cues["intro"].append((eid, 1.0, 60, 0.2, 1))
            with self.subTest(eid), self.assertRaisesRegex(ValueError, f"'{eid}' comes from both .*{source}"):
                score.render(cues, instruments=MUSIC / "instruments")
        cues = copy.deepcopy(score.CUES)
        cues["intro"].append(("bar.A.layer", 1.0, 60, 0.2, 1))  # a new performance beside bar.A, not a collision
        heard = set()
        score.render(cues, tap=lambda eid, *rest: heard.add(eid), instruments=MUSIC / "instruments")
        self.assertTrue({"bar.A.layer", "bar.A.bass", "sound.air_high.left", "sound.air_high.right"} <= heard)

    def test_duplicate_piano_id_is_rejected_even_without_random_draws(self):
        score = load("score")
        row = score.CUES["intro"][0]
        with self.assertRaisesRegex(ValueError, "duplicate event ID: intro.1"):
            score.render({"intro": [row, row]})

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg measures the Last Drop masters")
    def test_lastdrop_locks_the_motif_varies_the_accompaniment_and_resolves_on_crossing(self):
        sys.path.insert(0, str(ROOT / "examples" / "lastdrop"))
        try:
            import prove
        finally:
            sys.path.pop(0)

        r = prove.prove()
        for name, arr in r["arrangements"].items():
            v = arr["seed_1_vs_2"]
            self.assertTrue(v["melody_notes_identical"] and v["melody_performance_identical"])
            self.assertTrue(v["melody_contributions_identical"])
            self.assertEqual((v["accompaniment_shared"], v["accompaniment_pitches_changed"],
                              v["accompaniment_ids_in_one_only"]), (69, 44, 0) if name == "leaf" else (84, 45, 12))
            for seed, run in arr["seeds"].items():
                with self.subTest(name=name, seed=seed):
                    self.assertEqual(run["master_pcm_sha256"], LASTDROP[name, seed])
                    self.assertEqual(run["repeat"], {"note_sequence_identical": True, "premaster_identical": True})
                    res, lv = run["resolution"], run["levels"]
                    self.assertEqual(res["scheduled_start_samples"], [528000])
                    self.assertIn("drop.10", res["notes"])
                    attack = res["melody_attack_samples_after_cue"]
                    self.assertEqual(attack["first_nonzero"], 1)
                    self.assertEqual((attack["minus_20_db"], attack["minus_6_db"]),
                                     (97, 364) if name == "leaf" else (3809, 6108))
                    if name == "stream":
                        self.assertLess(res["group_attack_samples_after_cue"]["minus_20_db"], attack["minus_20_db"])
                    self.assertEqual(res["chroma_after"]["loudest_pitch_class"], "D")
                    self.assertGreater(res["chroma_after"]["d_major_triad"], 0.75)
                    self.assertEqual(lv["frames"], 768000)
                    self.assertEqual(lv["premaster_samples_at_or_above_full_scale"], 0)
                    self.assertEqual(lv["master_samples_at_or_above_full_scale"], 0)
                    self.assertLess(lv["master_true_peak_dbtp"], -1)
                    self.assertLess(lv["last_100_ms_peak_dbfs"], -80)
        self.assertTrue(r["leaf_vs_stream"]["melody_beats_pitches_lengths_identical"])
        self.assertEqual({k: v[-1] for k, v in r["leaf_vs_stream"]["melody_start_samples"].items()},
                         {"leaf": 528000, "stream": 528000})

    @unittest.skipUnless(shutil.which("clang++"), "the Cinema export needs clang++")
    def test_lastdrop_climb_scores_two_ways_on_one_picture_and_keeps_motif_reveal_and_silence(self):
        sys.path.insert(0, str(ROOT / "examples" / "lastdrop"))
        try:
            import climb
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, "-S", "run.py", "export", d], cwd=ROOT / "examples" / "lastdrop", check=True,
                           stdout=subprocess.DEVNULL)
            r = climb.prove(Path(d) / "motion.json")
        self.assertEqual({k: v["sample"] for k, v in r["cues"].items()}, climb.CUES)
        self.assertEqual({k: v["frame"] for k, v in r["cues"].items()},
                         {"storm": 960, "cloud": 976, "breakthrough": 1028, "space": 1180, "reveal": 1324})
        self.assertEqual(r["motif"], {"digest": climb.cue.MOTIF.digest, "identical_rows": True, "notes": 11})
        before = r["before"]
        self.assertEqual(before["silence_nonzero_premaster"], 96000)  # the composer alone plays through it
        self.assertGreater(before["silence_peak_dbfs"], -6)
        self.assertEqual(before["sections"]["storm"]["playing"], [])
        for name in ("before", "ascent", "release"):
            with self.subTest(name=name):
                x = r[name]
                self.assertEqual(x["master_pcm_sha256"], CLIMB[name])
                self.assertEqual(x["melody_final_d_sample"], 2648000)
                self.assertIn("drop.10", {n.split(":")[0] for n in x["notes_on_reveal"]})
                if name == "before":
                    continue
                self.assertEqual((x["silence_nonzero_premaster"], x["silence_nonzero_master"]), (0, 0))
                self.assertEqual(x["dropped_in_silence"], 0)
                self.assertEqual(x["first_audible_after_silence"], 2648004)
                self.assertTrue(x["repeat_identical"] and x["seed2_melody_identical"])
                self.assertGreater(x["seed2_accompaniment_changed"], 0)
                self.assertEqual(x["seed2_silence_nonzero"], 0)
                self.assertLess(x["premaster_peak_dbfs"], -1)
        self.assertEqual(before["first_note_sample"], 2167080)
        for name in ("before", "ascent", "release"):
            windows = r[name]["equal_windows"]
            self.assertEqual([row["samples"] for row in windows.values()],
                             [[1920000, 1952000], [2360000, 2392000], [2556000, 2588000], [2648000, 2680000]])
        rms = {n: {k: v["rms_dbfs"] for k, v in r[n]["equal_windows"].items()} for n in ("ascent", "release")}
        self.assertGreater(rms["ascent"]["space"] - rms["ascent"]["storm"], 15)
        self.assertGreater(rms["release"]["storm"] - rms["release"]["reveal"], 3)
        self.assertGreater(rms["release"]["reveal"], rms["release"]["before_fade"])
        self.assertEqual((r["ascent"]["melody_instrument"], r["release"]["melody_instrument"]), ("hn1", "pn"))
        self.assertIn("pulse", r["ascent"]["sections"]["space"]["tacet"])
        self.assertEqual(r["ascent"]["sections"]["cloud"]["playing"], ["low:tb", "pad:vn1", "pulse:cs1"])
        iso = r["isolation"]
        self.assertEqual(iso["orchestration"]["changed_by_section"], {"space": 11})
        self.assertEqual(set(iso["level"]["changed_by_section"]), {"breakthrough", "space"})  # breakthrough ramps into space
        for edit in iso.values():
            self.assertLess(edit["premaster_max_difference_before_first_change"], 2 ** -23)
            self.assertEqual(edit["silence_nonzero"], 0)

    @unittest.skipUnless(shutil.which("clang++") and shutil.which("ffmpeg"), "the Cinema export needs clang++")
    def test_lastdrop_foley_follows_cinema_cues_keeps_layers_independent_and_leaves_the_piano_clear(self):
        sys.path.insert(0, str(ROOT / "examples" / "lastdrop"))
        try:
            import foley
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, "-S", "run.py", "export", d], cwd=ROOT / "examples" / "lastdrop", check=True,
                           stdout=subprocess.DEVNULL)
            motion = Path(d) / "motion.json"
            r = foley.prove(motion, Path(d) / "clips")
            self.assertLess(r["stems_float32_recombined_max_abs_error"], 1e-7)
            self.assertEqual(r["decoded"]["aac_frames"], 768000)
            for source in ("isolated", "aac", "24_bit_wav"):
                offset = r["decoded"]["contact_quarter_peak_offset_" + source]
                self.assertLessEqual(abs(offset - 2), 2)
            for clip in r["clips"]:
                self.assertEqual(clip["samples_at_full_scale"], 0)
                self.assertLess(clip["aac_true_peak_dbtp"], 0)
            data = json.loads(motion.read_bytes())
            data["paths"]["drop"]["intervals"][5][0] = [1, 2]
            motion.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "checksum"):
                foley.cues(motion)
            (Path(d) / "motion.sha256").write_text(hashlib.sha256(motion.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, "drop time"):
                foley.cues(motion)
        self.assertEqual(r["cues"], {"release": 384000, "contact": 518000, "centre": 528000})
        self.assertEqual(r["stem_sha256"], FOLEY)
        self.assertEqual(r["repeat"], {"effects": True, "ambience": True, "mix": True})
        self.assertTrue(r["seed_2_changes_every_event"])
        for attacks in (r["attacks"], r["attacks_seed_2"]):
            hit = attacks["bead.contact"]
            self.assertEqual(hit["first_nonzero"], 0)
            self.assertLessEqual(hit["minus_20_db"], 24)  # within 0.5 ms of first contact
            self.assertEqual(attacks["leaf.release"]["first_nonzero"], 1)
            self.assertLessEqual(attacks["leaf.release"]["minus_20_db"], 24)
        self.assertEqual(r["attacks"]["bead.contact"]["first_nonzero_from_centre"], -10000)
        self.assertLess(r["bead_fall_last_nonzero"], 0)
        for name in ("stream.flow", "air.breeze", "ambience"):
            self.assertLess(r["continuity"][name]["autocorrelation_max"], 0.05)
            self.assertLess(r["continuity"][name]["block_rms_step_max_db"], 3)
        self.assertGreater(r["continuity"]["control_4_s_loop"]["autocorrelation_max"], 0.5)
        e = r["edit"]
        self.assertEqual((e["first_changed_sample"], e["last_changed_sample"]), (518000, 532399))
        self.assertEqual(len(e["unchanged_events"]), 5)
        self.assertTrue(e["ambience_stem_identical"] and e["mix_identical_outside_change"])
        self.assertGreater(e["contact_peak_dbfs"][1] - e["contact_peak_dbfs"][0], 3)
        for level in r["levels"].values():
            self.assertEqual(level["samples_at_full_scale"], 0)
        m = r["leaf_seed_1"]
        landing, contact = m["piano_landing_0_to_800_ms_200_to_5000_hz_dbfs"], m["first_contact_0_to_50_ms_2_to_16_khz_dbfs"]
        self.assertGreater(landing["music"] - landing["foley"], 25)
        self.assertGreater(contact["both"] - contact["music"], 15)
        self.assertEqual(m["samples_at_full_scale"], 0)
        self.assertLess(m["peak_dbfs"], -3)
        self.assertLess(abs(m["balance"]["foley"]["left_minus_right_db"]), 0.5)
        self.assertGreater(m["balance"]["both"]["mono_fold_db"], -3)

    @unittest.skipUnless(shutil.which("clang++") and shutil.which("ffmpeg"), "the Cinema export needs clang++")
    def test_lastdrop_studio_stems_sum_to_the_bus_and_one_stem_changes_without_resynthesis(self):
        sys.path.insert(0, str(ROOT / "examples" / "lastdrop"))
        try:
            import studio as example
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, "-S", "run.py", "export", d], cwd=ROOT / "examples" / "lastdrop", check=True,
                           stdout=subprocess.DEVNULL)
            with self.assertRaisesRegex(ValueError, "clay picture"):
                example.cues(Path(d) / "trajectory.json")
            r = example.prove(Path(d) / "motion.json", Path(d) / "out", clips=True)
        self.assertEqual({k: v["sample"] for k, v in r["cues"].items()}, {"release": 384000, "contact": 518000, "centre": 528000})
        self.assertEqual({k: v["frame"] for k, v in r["cues"].items()}, {"release": 192, "contact": 259, "centre": 264})
        self.assertEqual(r["stem_sha256_float64"], STUDIO)
        e = r["export"]
        self.assertTrue(e["passed"])
        self.assertLess(e["float32_max_abs_error"], 1e-7)
        self.assertLess(e["float64_max_abs_error"], 1e-15)
        ab = r["ab"]
        self.assertLess(ab["b_minus_a_vs_scaled_stem_max_abs"], 1e-15)
        self.assertLess(ab["reverb_recovery_max_abs"], 1e-15)
        self.assertIsNone(r["stems"]["ambience"]["tail"]["last_frame_peak_dbfs"])
        self.assertLess(r["stems"]["ambience"]["tail"]["final_1_ms_peak_dbfs"], -70)
        self.assertAlmostEqual(r["tails"]["reverb_outlasts_music_seconds"], 0.36, delta=0.01)
        self.assertEqual(ab["changed_frames"], ab["effects_sounding_frames"])
        self.assertEqual(ab["changed_frames"][1], 532399)
        self.assertAlmostEqual(ab["contact_effects_peak_dbfs"][1] - ab["contact_effects_peak_dbfs"][0], 6, delta=0.02)
        self.assertGreater(ab["contact_2_to_16_khz_first_50_ms_dbfs"][1] - ab["contact_2_to_16_khz_first_50_ms_dbfs"][0], 5)
        c = r["clips"]
        picture = c.pop("picture")["framemd5_sha256"]
        for name, clip in c.items():
            with self.subTest(clip=name):
                self.assertEqual(clip["aac_lag_samples"], 0)
                self.assertAlmostEqual(clip["wav"]["lufs"], clip["aac"]["lufs"], delta=0.11)
                for form in ("wav", "aac"):
                    self.assertEqual(clip[form]["samples_at_full_scale"], 0)
                    self.assertLess(clip[form]["true_peak_dbtp"], -1)
                    self.assertGreater(clip[form]["mono_fold_db"], -3)
                if "movie" in clip:
                    self.assertEqual(clip["picture_framemd5_sha256"], picture)
                    self.assertEqual((clip["aac_frames"], clip["movie_aac_frames"]), (768000, 768000))
        self.assertEqual(c["studio-effects"]["contact_quarter_peak_from_cue"], {"float64_stem": 2, "aac": 2})
        self.assertLess(abs(c["studio-a"]["wav"]["lufs"] + 18), 0.5)

    @unittest.skipUnless(shutil.which("clang++") and shutil.which("ffmpeg"), "the CPU path exports need clang++")
    def test_windward_passes_follow_director_and_aether_paths(self):
        sys.path.insert(0, str(MUSIC))
        try:
            import spatial
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as d:
            r = spatial.prove(Path(d))
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), sorted(
                ["spatial.json", "lastdrop-underwater.m4a", "windward-spatial-passes.m4a", "windward-spatial-sea-control.m4a",
                 *(f"windward-spatial-{v}.m4a" for v in ("authored", "fixture", "aether"))]))
        lightning = r["lightning"]
        self.assertEqual((lightning["flash_sample"], lightning["delay_samples"], lightning["director_arrival_sample"],
                          lightning["click_first_nonzero_sample"]), (240002, 6002, 246004, 246004))
        self.assertEqual(lightning["thunder_first_nonzero_sample"], 246004 + lightning["thunder_dry_first_nonzero_offset"])
        self.assertTrue(r["orbit"]["refused"])
        self.assertFalse(r["director"]["aether_d0.3_strict_fixture"]["accepted"])
        self.assertIn("pass.tower.2: camera at z=-213 expected at 11 s", r["director"]["aether_d0.3_strict_fixture"]["stderr"])
        handoff = r["director"]["aether_windward.aether.1"]
        self.assertEqual(handoff["profile"], "windward.aether.1")
        self.assertEqual([(p["cue_sample"], p["crossing_sample"], p["crossing_minus_cue_samples"]) for p in handoff["passes"].values()],
                         [(384000, 384375, 375), (528000, 530943, 2943), (672000, 675686, 3686)])
        for name in spatial.TOWERS:  # the sea image is a comb on odd multiples of c / 2Δ
            for row in r["sea_control"][name]["rows"]:
                self.assertLess(abs(row["deepest_vs_predicted_percent"]), 12)
                self.assertGreater(row["peak_to_notch_db"], 15)
        self.assertTrue(r["repeat_fixture_identical"])
        for variant, row in r["passes"].items():
            with self.subTest(variant=variant):
                self.assertTrue(row["other_contributions_identical_to_authored"])
                self.assertEqual(row["other_contributions"], 757)
                self.assertTrue(row["all_finite"])
                self.assertLess(row["last_nonzero_tower_sample"], 36 * 48000)
                self.assertEqual([p["side"] for p in row["passes"].values()], ["right", "left", "right"])
                for name, d in row.get("doppler", {}).items():
                    for h in d["before_and_after"]:
                        self.assertLess(abs(h["measured_hz"] - h["expected_hz"]), 0.2)
                    self.assertLessEqual(abs(d["pitch_null_sample"] - d["closest_sample"]), 48)
                    rise = d["level_rise_last_second_db"]
                    self.assertLess(abs(rise["measured"] - rise["expected_1_over_r"]), 0.05)
        for p in r["passes"]["fixture"]["passes"].values():  # open air: the pan law alone
            self.assertLess(abs(p["right_minus_left_db_at_cue"] - p["expected_db"]), 0.05)
        self.assertEqual((r["passes"]["fixture"]["environment"], r["passes"]["aether"]["environment"]),
                         ("open air", "open air"))  # real against fixture, both in open air; the sea is a control
        for p in r["passes"]["aether"]["passes"].values():
            self.assertLess(abs(p["right_minus_left_db_at_cue"] - p["expected_db"]), 0.1)
        self.assert_matches_committed_proof(r)
        self.assertEqual([d["closest_sample"] for d in r["passes"]["fixture"]["doppler"].values()], [384000, 528000, 672000])
        w = r["under_water"]
        self.assertEqual((w["air"]["first_arrival_sample"], w["under_water"]["first_arrival_sample"]), (82, 19))
        self.assertLess(w["under_water"]["centroid_hz"], w["air"]["centroid_hz"] / 2)
        for clip in r["clips"]:
            self.assertEqual(clip["samples_at_full_scale"], 0)
            self.assertLess(clip["aac_true_peak_dbtp"], 0)
            self.assertGreater(clip["balance"]["mono_fold_db"], -1.5)
            if clip["clip"].startswith("windward"):  # matched with a float probe, then checked after encoding
                self.assertLess(abs(clip["aac_lufs"] - r["clip_lufs_target"]), 0.3)
                self.assertGreater(clip["balance"]["mono_fold_db"], -0.7)

    def assert_matches_committed_proof(self, fresh):
        """The fresh report against proof/spatial.json on fields that do not hash or print libm doubles."""
        committed = json.loads((MUSIC / "proof" / "spatial.json").read_text())
        for key in ("lightning", "repeat_fixture_identical", "clip_lufs_target"):
            self.assertEqual(fresh[key], committed[key], key)
        self.assertEqual(fresh["aether_export"]["sources"], committed["aether_export"]["sources"])
        self.assertEqual(fresh["director"]["fixture_revision"], committed["director"]["fixture_revision"])
        self.assertEqual(fresh["director"]["fixture_passes"], committed["director"]["fixture_passes"])
        stable = ("side", "cue_sample", "crossing_sample", "crossing_minus_cue_samples", "crossing_knots",
                  "closest_knot", "closest_sample")
        for name, row in committed["director"]["aether_windward.aether.1"]["passes"].items():
            new = fresh["director"]["aether_windward.aether.1"]["passes"][name]
            self.assertEqual({k: new[k] for k in stable}, {k: row[k] for k in stable}, name)
            for k in ("crossing_distance_m", "lateral_right_axis_m", "closest_distance_m"):
                self.assertAlmostEqual(new[k], row[k], delta=0.002)
        for variant, row in committed["passes"].items():
            new = fresh["passes"][variant]
            self.assertEqual((new["other_contributions"], new.get("environment")),
                             (row["other_contributions"], row.get("environment")), variant)
            for name, p in row["passes"].items():
                self.assertEqual(new["passes"][name]["side"], p["side"])
                self.assertAlmostEqual(new["passes"][name]["right_minus_left_db_at_cue"],
                                       p["right_minus_left_db_at_cue"], delta=0.05)
            for name, d in row.get("doppler", {}).items():
                self.assertEqual(new["doppler"][name]["closest_sample"], d["closest_sample"])
                self.assertLessEqual(abs(new["doppler"][name]["pitch_null_sample"] - d["pitch_null_sample"]), 2)
        self.assertEqual([c["clip"] for c in fresh["clips"]], [c["clip"] for c in committed["clips"]])
        for name in ("pass.tower.1", "pass.tower.2", "pass.tower.3"):
            self.assertEqual([x["odd_multiple"] for x in fresh["sea_control"][name]["rows"]],
                             [x["odd_multiple"] for x in committed["sea_control"][name]["rows"]])
        self.assertEqual(fresh["under_water"]["air"]["first_arrival_sample"],
                         committed["under_water"]["air"]["first_arrival_sample"])
        self.assertEqual(fresh["under_water"]["under_water"]["first_arrival_sample"],
                         committed["under_water"]["under_water"]["first_arrival_sample"])

    def test_lantern_is_reproducible(self):
        with tempfile.TemporaryDirectory() as d:
            render([ROOT / "examples" / "lantern" / "cue.py"], d)
            self.assertEqual(pcm_sha256(Path(d) / "lantern.wav"), (LANTERN, 576000))


if __name__ == "__main__":
    unittest.main()
