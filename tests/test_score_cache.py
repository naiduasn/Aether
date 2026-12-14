"""Offline checks for director.score_cache: synthetic Foley plans only, CPU, no instruments or GPU."""

import fcntl
import importlib.util
import os
import json
from pathlib import Path
import tempfile
import shutil
import unittest
from unittest import mock

from director import preview


@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("resonance"), "needs Resonance")
class ScoreCacheTest(unittest.TestCase):
    PLAN = [
        {"instance": "tap", "call": "resonance.foley.impact", "args": {"intensity": 0.5}, "start_sample": 4800,
         "end_sample": 9600, "fade_in_samples": 0, "fade_out_samples": 480, "gain_db": -6, "seed": 1},
        {"instance": "air", "call": "resonance.foley.wind", "args": {"intensity": 0.3, "seconds": 0.5},
         "start_sample": 0, "end_sample": 24000, "fade_in_samples": 480, "fade_out_samples": 480,
         "gain_db": -12, "seed": 2},
    ]

    def setUp(self):
        from director.score_cache import ScoreCache
        self.Cache = ScoreCache
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def files(self, folder):
        return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}

    # Outputs are compared with what the cache was given, not with a fresh score, so these tests do not
    # depend on preview.score being bit-repeatable across calls (test_preview pins that separately).
    def direct(self, plan=None):
        from resonance import write
        folder = self.tmp / "direct"
        mix, report = preview.score(plan or self.PLAN, 1, 48000, None, folder / "stems")
        write(folder / "score.wav", mix, 48000)
        return mix, report, folder

    def run_(self, cache, name, plan=None):
        return cache.materialize(plan or self.PLAN, 1, 48000, None, self.tmp / name)

    def test_shared_within_run_matches_direct_score_exactly(self):
        mix, report, folder = self.direct()
        cache = self.Cache(None)
        a, ra, sa = self.run_(cache, "a")
        first = a.copy()
        a[:] = 7  # the caller may scribble on what it got
        ra["onsets"].clear()
        ra["files"]["music"] = "elsewhere"
        b, rb, sb = self.run_(cache, "b")
        self.assertEqual((sa, sb), ("computed", "shared"))
        self.assertEqual(b.dtype, mix.dtype)
        self.assertEqual(b.tobytes(), first.tobytes())
        self.assertEqual(self.files(self.tmp / "b"), self.files(self.tmp / "a"))
        self.assertEqual(set(self.files(self.tmp / "a")), set(self.files(folder)))
        expect = json.loads(json.dumps(report).replace(str(folder), str(self.tmp / "b")))
        from resonance import pcm_sha256
        self.assertEqual(rb.pop("pcm"), dict(score_pcm_sha256=pcm_sha256(self.tmp / "b/score.wav")[0],
                                             stems={k: preview.pcm_sha(v) for k, v in rb["files"].items()}))
        self.assertEqual(rb, expect)
        self.assertTrue(all(Path(p).parent == self.tmp / "b" / "stems" for p in rb["files"].values()))
        c, rc, _ = self.run_(cache, "c")
        self.assertIsNot(c, b)
        self.assertIsNot(rc["onsets"], rb["onsets"])

    def test_persistent_store_and_invalidation(self):
        store = self.tmp / "store"
        self.assertEqual(self.run_(self.Cache(store), "a")[2], "computed")
        fresh = self.Cache(store)
        self.assertEqual(self.run_(fresh, "b")[2], "cached")
        self.assertEqual(self.files(self.tmp / "a"), self.files(self.tmp / "b"))
        louder = [dict(self.PLAN[0], gain_db=-3), self.PLAN[1]]
        self.assertEqual(self.run_(fresh, "c", louder)[2], "computed")
        other = self.Cache(store)
        other._code = dict(other.code(), preview="changed")
        self.assertEqual(self.run_(other, "d")[2], "computed")

    def test_rates_remain_distinct_in_the_same_store(self):
        store = self.tmp / "store"
        for i, rate in enumerate((48000, 44100, 48000, 44100)):
            with self.subTest(rate=rate, run=i):
                mix, _, status = self.Cache(store).materialize(
                    self.PLAN, 1, rate, None, self.tmp / str(i))
                self.assertEqual(status, "computed" if i < 2 else "cached")
                self.assertEqual(len(mix), rate)

    def test_corrupt_or_partial_entries_are_recomputed(self):
        store = self.tmp / "store"
        cache = self.Cache(store)
        self.run_(cache, "a")
        entry = next(p for p in (store / "score-v1").iterdir() if not p.name.startswith("."))
        def edit_report():
            obj = json.loads((entry / "meta.json").read_bytes())
            obj["meta"]["report"]["onsets"].clear()
            (entry / "meta.json").write_text(json.dumps(obj))

        for damage in (edit_report, lambda: (entry / "stems/stem-effects.wav").write_bytes(b"junk"),
                       lambda: (entry / "mix.npy").unlink(),
                       lambda: (entry / "meta.json").write_text("{"),
                       lambda: (entry / "meta.json").unlink()):
            damage()
            mix, report, status = self.run_(self.Cache(store), "x")
            self.assertEqual(status, "computed")
            self.assertTrue(report["passed"])
            again, _, cached = self.run_(self.Cache(store), "y")
            self.assertEqual(cached, "cached")
            self.assertEqual(again.tobytes(), mix.tobytes())
            self.assertEqual(self.files(self.tmp / "y"), self.files(self.tmp / "x"))
        (store / "score-v1" / ".tmp-interrupted").mkdir()  # a writer killed mid-stage is ignored
        self.assertEqual(self.run_(self.Cache(store), "z")[2], "cached")

    def test_delayed_repair_preserves_a_concurrent_replacement(self):
        store = self.tmp / "store"
        slow = self.Cache(store)
        self.run_(slow, "original")
        entry = slow.root / slow.key(self.PLAN, 1, 48000, None)
        (entry / "meta.json").write_bytes(b"{")
        publish = slow._store
        replacements = []

        def delayed(*args):
            # Another process finishes repair after our miss, before we publish.
            self.assertTrue(entry.is_dir())  # a reader never quarantines stale data
            mix, _, status = self.run_(self.Cache(store), "fast")
            self.assertEqual(status, "computed")
            replacements.append((entry.stat().st_ino, mix.tobytes()))
            publish(*args)

        with mock.patch.object(slow, "_store", delayed):
            self.assertEqual(self.run_(slow, "slow")[2], "computed")
        self.assertEqual(replacements[0][0], entry.stat().st_ino)
        reader = self.Cache(store)
        copy = reader._copy_out

        def check_lease(*args):
            fd = os.open(reader.root, os.O_RDONLY)
            try:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(fd)
            return copy(*args)

        with mock.patch.object(reader, "_copy_out", check_lease):
            mix, _, status = self.run_(reader, "reader")
        self.assertEqual(status, "cached")
        self.assertEqual(self.files(self.tmp / "fast"), self.files(self.tmp / "reader"))
        self.assertEqual(mix.tobytes(), replacements[0][1])

    def test_regular_file_at_key_is_repaired(self):
        store = self.tmp / "store"
        cache = self.Cache(store)
        entry = cache.root / cache.key(self.PLAN, 1, 48000, None)
        entry.write_bytes(b"interrupted")
        self.assertEqual(self.run_(cache, "a")[2], "computed")
        self.assertEqual(self.run_(self.Cache(store), "b")[2], "cached")
        self.assertEqual(self.files(self.tmp / "a"), self.files(self.tmp / "b"))

    def test_failures_are_not_cached_and_store_errors_do_not_fail(self):
        plan = [{"instance": "n", "call": "resonance.sampler", "instrument": "pf", "gain_db": 0, "notes": [],
                 "samples_sha256": preview.sha(preview.SAMPLES_JSON)}]
        cache = self.Cache(self.tmp / "store")
        for name in "ab":
            with self.assertRaisesRegex(ValueError, "--instruments"):
                cache.materialize(plan, 1, 48000, None, self.tmp / name)
        self.assertEqual([p for p in (self.tmp / "store" / "score-v1").iterdir()], [])
        with mock.patch("numpy.save", side_effect=OSError("disk full")):
            mix, report, status = self.run_(cache, "c")
        self.assertEqual(status, "computed")
        self.assertTrue((self.tmp / "c" / "score.wav").is_file())
        self.assertEqual([p for p in (self.tmp / "store" / "score-v1").iterdir()], [])

    def sampled_plan(self):
        import numpy as np
        import soundfile as sf
        sample = self.tmp / "tone.wav"
        sf.write(sample, np.sin(np.arange(4800) / 20), 48000)
        manifest = self.tmp / "samples.json"
        manifest.write_text(json.dumps(dict(files=[dict(path="tone.wav", key="pf", pitch=60,
                                                        sha256=preview.sha(sample))])))
        plan = [dict(instance="n", call="resonance.sampler", instrument="pf", gain_db=0,
                     samples_sha256=preview.sha(manifest),
                     notes=[dict(pitch=61, length_samples=2400, start_sample=0, velocity=.5)])]
        return sample, manifest, plan

    def test_sample_swap_during_load_cannot_poison_cache(self):
        import numpy as np
        import soundfile as sf
        from resonance import Bank
        sample, manifest, plan = self.sampled_plan()
        cache = self.Cache(self.tmp / "store")
        good = sample.read_bytes()
        load = Bank.load

        def swap(bank, name):
            sf.write(sample, np.sin(np.arange(4800) / 8), 48000)
            try:
                return load(bank, name)
            finally:
                sample.write_bytes(good)

        with mock.patch.object(preview, "SAMPLES_JSON", manifest):
            with mock.patch.object(Bank, "load", swap), self.assertRaisesRegex(ValueError, "tone.wav"):
                cache.materialize(plan, 1, 48000, self.tmp, self.tmp / "bad")
            self.assertEqual(list(cache.root.iterdir()), [])
            mix, _, status = cache.materialize(plan, 1, 48000, self.tmp, self.tmp / "good")
            self.assertEqual(status, "computed")
            hit, _, status = cache.materialize(plan, 1, 48000, self.tmp, self.tmp / "hit")
            self.assertEqual(status, "shared")
            self.assertEqual(mix.tobytes(), hit.tobytes())

    def test_sampled_hit_rechecks_selected_instrument(self):
        sample, manifest, plan = self.sampled_plan()
        cache = self.Cache(self.tmp / "store")
        with mock.patch.object(preview, "SAMPLES_JSON", manifest):
            for name, status in (("a", "computed"), ("b", "shared")):
                self.assertEqual(cache.materialize(plan, 1, 48000, self.tmp, self.tmp / name)[2], status)
            sample.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "does not match"):
                cache.materialize(plan, 1, 48000, self.tmp, self.tmp / "c")
            sample.unlink()
            with self.assertRaises(FileNotFoundError):
                cache.materialize(plan, 1, 48000, self.tmp, self.tmp / "d")


if __name__ == "__main__":
    unittest.main()
