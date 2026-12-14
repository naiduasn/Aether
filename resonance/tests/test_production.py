"""The Last Drop production soundtrack against Aether 0.8's first-mix pack, merged in #21.

LASTDROP_PACK may name another checkout holding the same pinned pack; a missing pack is then an error.
The render checks also need the instruments, as in test_resonance.py."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

from resonance import studio, write

ROOT = Path(__file__).resolve().parents[2]
PACK = Path(os.environ.get("LASTDROP_PACK", ROOT))
PROOF = Path("examples/integration/proof")
have_pack = (PACK / PROOF / "sound.json").is_file()
if os.environ.get("LASTDROP_PACK") and not have_pack:
    raise RuntimeError(f"LASTDROP_PACK={PACK} has no {PROOF}/sound.json")
have_instruments = (ROOT / "examples" / "windward" / "music" / "instruments").is_dir()

sys.path.insert(0, str(ROOT / "examples" / "lastdrop"))
try:
    import production
finally:
    sys.path.pop(0)


class Drift(unittest.TestCase):
    def test_missing_window_keeps_valid_offsets_but_cannot_establish_drift(self):
        rate = production.RATE
        ref = np.random.default_rng(1).normal(size=(2 * rate, 2))
        copy = ref.copy()
        copy[rate:] = 0
        result = production.drift(ref, copy, [0, rate])
        self.assertEqual(result["offsets"], [0])
        self.assertIsNone(result["windows"][1]["offset"])
        self.assertIsNone(result["drift_samples"])
        copy[:] = 0
        self.assertEqual(production.drift(ref, copy, [0, rate])["offsets"], [])


def copy_pack(d):
    """A writable copy: small files copied, the movie linked."""
    root = Path(d)
    (root / PROOF).mkdir(parents=True)
    (root / "director").mkdir()
    shutil.copy(PACK / production.TIMELINE, root / production.TIMELINE)
    for f in (PACK / PROOF).iterdir():
        if f.suffix == ".mp4":
            (root / PROOF / f.name).symlink_to(f.resolve())
        else:
            shutil.copy(f, root / PROOF / f.name)
    return root


def edit_json(path, change):
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data, indent=2) + "\n")


@unittest.skipUnless(have_pack, "no Aether 0.8 first-mix pack in this checkout")
class Pack(unittest.TestCase):
    def test_pinned_pack_gives_the_cues_this_score_binds_to(self):
        p = production.pack(PACK)
        c = p["cues"]
        self.assertEqual(p["director_revision"], production.PIN["revision"])
        self.assertEqual((c["piano"], c["splash"], c["drop.contact"], c["drop.impact"]), (526000, 526000, 526000, 528000))
        self.assertEqual((c["discharge"], c["thunder"], c["orbital.silence"], c["reveal"]),
                         (1920000, 1992000, (2600000, 2648000), 2648000))
        self.assertEqual((p["spans"]["world"], p["spans"]["atmosphere"]), ([864000, 2032000], [2032000, 2880000]))
        self.assertEqual(len(p["height"]), 2880000)
        self.assertLess(p["height"][0], 0.1)
        self.assertGreater(p["height"][c["space"]], 90000)

    def test_mismatched_packs_are_refused(self):
        def refused(change, pattern, repin=False):
            with tempfile.TemporaryDirectory() as d:
                root = copy_pack(d)
                change(root)
                pin = dict(production.PIN)
                if repin:  # a deliberately re-pinned pack still has to agree with Director and itself
                    pin["sound.json"] = production.checksum(root / PROOF / "sound.json")
                with mock.patch.dict(production.PIN, pin), self.assertRaisesRegex(ValueError, pattern):
                    production.pack(root)

        sound = lambda root: root / PROOF / "sound.json"

        def cue(name, value):
            return lambda root: edit_json(sound(root), lambda s: s["cues"].__setitem__(name, value))

        refused(cue("piano", [528000]), "differs from the pinned")
        refused(lambda root: (root / PROOF / "markers.json").write_text("{}"), "markers.json does not match")
        def move_cloud(t):
            next(b for b in t["bindings"] if b["id"] == "cloud")["times_seconds"] = ["40.75"]

        refused(lambda root: edit_json(root / production.TIMELINE, move_cloud), "Director revision")
        refused(cue("splash", [528000]), "cue splash .* does not match Director", repin=True)
        refused(lambda root: edit_json(sound(root), lambda s: s["thunder"].__setitem__("delay_samples", 36000)),
                "one fixed delay", repin=True)
        refused(lambda root: edit_json(sound(root), lambda s: s["thunder"].__setitem__("visible_flash", True)),
                "one fixed delay", repin=True)
        with tempfile.TemporaryDirectory() as d, self.assertRaisesRegex(ValueError, "checkout at or after"):
            production.pack(d)


@unittest.skipUnless(have_pack, "no Aether 0.8 first-mix pack in this checkout")
class Remix(unittest.TestCase):
    """--remix on a stand-in proof folder: four noise stems as float32 files and, as in a real proof, a 24-bit master
    quantized from their float64 sum rather than from the files."""

    def folder(self, d, n=48000):
        rng = np.random.default_rng(9)
        root = Path(d)
        (root / "stems").mkdir()
        stems = {k: 0.12 * rng.uniform(-1, 1, (n, 2)) for k in studio.STEMS}
        stems["effects"][:n // 2] = 0
        for k, x in stems.items():
            sf.write(root / "stems" / f"lastdrop-{k}.wav", x.astype(np.float32), 48000, subtype="FLOAT")
        files = {k: root / "stems" / f"lastdrop-{k}.wav" for k in studio.STEMS}
        self.master(root, 10 ** (-0.9 / 20) * sum(stems.values()))
        report = {"pack": {k: production.PIN[k] for k in ("sound.json", "revision", "commit")},
                  "stems": {"file_sha256": {f.name: production.checksum(f) for f in files.values()}},
                  "master_gain": {"gain_db": -0.9}}
        (root / "production-report.json").write_text(json.dumps(report))
        self.master(root, None)
        pins = json.loads((root / "production-report.json").read_text())
        pins["stems"]["audio_sha256"] = {f.name: production.sha(sf.read(f)[0]) for f in files.values()}
        self.enterContext(mock.patch.object(production, "REFERENCE", pins))
        return root

    def master(self, root, x, codes=None):
        """Write x as the master, or exact 24-bit codes, then record its hashes as a proof would."""
        path = root / "lastdrop-master.wav"
        if x is not None:
            write(path, x)
        if codes is not None:
            sf.write(path, (codes << 8).astype(np.int32), 48000, subtype="PCM_24")
        report_path = root / "production-report.json"
        if report_path.exists():
            edit_json(report_path, lambda r: r.__setitem__("master", {
                "file": path.name, "file_sha256": production.checksum(path), "pcm_sha256": production.pcm_sha256(path)[0]}))

    def test_an_edit_moves_only_its_stem_and_keeps_the_picture(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.folder(d)
            files = {k: root / "stems" / f"lastdrop-{k}.wav" for k in studio.STEMS}
            unity = 10 ** (-0.9 / 20) * studio.remix(files)
            master = sf.read(root / "lastdrop-master.wav", dtype="float64")[0]
            # Mixed precision: compared as floats, float32 stems against a master quantized from float64 miss by
            # more than one step. The writer's own codes differ by at most one.
            self.assertGreater(np.abs(unity - master).max(), 2.0 ** -23)
            r = production.remix(root, {"effects": 3.0}, PACK)
        self.assertEqual(r["changed_frames_vs_unity"][0], 24000)
        self.assertEqual(r["unity_vs_master_max_lsb"], 1)
        self.assertGreater(r["unity_vs_master_differing_samples"], 0)
        self.assertTrue(r["picture_unchanged"])

    def test_redistributing_stems_and_rehashing_the_export_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.folder(d)
            for part, sign in (("effects", 1), ("music", -1)):
                path = root / "stems" / f"lastdrop-{part}.wav"
                x, rate = sf.read(path)
                x[30000, 0] += sign / 1024
                sf.write(path, x, rate, subtype="FLOAT")
                edit_json(root / "production-report.json",
                          lambda r: r["stems"]["file_sha256"].update({path.name: production.checksum(path)}))
            with self.assertRaisesRegex(ValueError, "audio differs from the published stem"):
                production.remix(root, {"effects": -3}, PACK)
            self.assertFalse(list(root.glob("lastdrop-remix*")))

    def test_hot_remix_never_replaces_an_existing_audition(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.folder(d)
            output = root / "lastdrop-remix.wav"
            output.write_bytes(b"previous")
            with mock.patch.object(studio, "check_file", return_value={"true_peak_dbtp": -0.2}):
                with self.assertRaisesRegex(ValueError, "remix true peak"):
                    production.remix(root, {"music": 1}, PACK)
            self.assertEqual(output.read_bytes(), b"previous")
            self.assertFalse(list(root.glob("lastdrop-remix.m*")))

    def test_a_master_two_steps_off_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.folder(d)
            codes = sf.read(root / "lastdrop-master.wav", dtype="int32")[0] >> 8
            codes[1000, 0] += 2
            self.master(root, None, codes)
            with self.assertRaisesRegex(ValueError, "do not rebuild the reference master"):
                production.remix(root, {}, PACK)
            self.assertFalse(list(root.glob("lastdrop-remix*")))

    def test_stale_or_unrelated_proofs_and_bad_gains_write_nothing(self):
        def refused(change, pattern, gains=None):
            with tempfile.TemporaryDirectory() as d:
                root = self.folder(d)
                change(root)
                with self.assertRaisesRegex(ValueError, pattern):
                    production.remix(root, gains or {"effects": 3.0}, PACK)
                self.assertFalse(list(root.glob("lastdrop-remix*")))

        report = lambda root, key, value: edit_json(root / "production-report.json",
                                                    lambda r: r["pack"].__setitem__(key, value))
        refused(lambda root: report(root, "sound.json", "99677e02" + "0" * 56), "another pack or revision")
        refused(lambda root: report(root, "revision", "ca29576d" + "0" * 56), "another pack or revision")
        refused(lambda root: report(root, "commit", "eb8b58c90dc68b6afd7e7e5803e907d6c46046c1"), "another pack or revision")
        refused(lambda root: (root / "stems" / "lastdrop-music.wav").write_bytes(b"RIFF"), "lastdrop-music.wav differs")
        refused(lambda root: (root / "lastdrop-master.wav").write_bytes(b"RIFF"), "reference master differs")
        # An unrelated master, recorded with matching hashes, is still not what these stems make.
        refused(lambda root: self.master(root, 0.1 * np.random.default_rng(1).standard_normal((48000, 2))),
                "do not rebuild the reference master")
        refused(lambda root: edit_json(root / "production-report.json",
                                       lambda r: r["master_gain"].__setitem__("gain_db", 0.0)),
                "do not rebuild the reference master")
        for gains in ({"effects": float("nan")}, {"music": float("inf")}, {"effects": True}, {"effects": "3"}):
            refused(lambda root: None, "finite numbers", gains)
        refused(lambda root: None, "unknown stems", {"dialogue": 1.0})
        refused(lambda root: None, "full scale", {"music": 40.0})


@unittest.skipUnless(have_pack and have_instruments, "needs the #21 pack and the instruments")
class Score(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = production.pack(PACK)
        cls.r = production.render(cls.pack)

    def test_published_stems_and_master(self):
        report = production.REFERENCE
        self.assertEqual({k: production.sha(v) for k, v in self.r["stems"].items()},
                         report["stem_sha256_float64"])
        with tempfile.TemporaryDirectory() as d:
            master = Path(d) / "master.wav"
            write(master, self.r["bus"] * 10 ** (report["master_gain"]["gain_db"] / 20), production.RATE)
            self.assertEqual(production.pcm_sha256(master)[0], report["master"]["pcm_sha256"])

    def test_cues_land_where_the_pack_puts_them(self):
        s = production.sync_report(self.pack, self.r)
        self.assertTrue(s["splash_and_d_together"])
        self.assertTrue(s["centre_has_no_event"])
        self.assertEqual((s["river_first_melody_note"], s["valley_final_d"], s["ascent_final_d"]), (864000, 1920000, 2648000))
        t = s["thunder"]
        self.assertEqual((t["scheduled"], t["mixed_at"], t["first_nonzero"]), (1920000, 1992000, 1992001))
        self.assertEqual(s["leaf_release_first_nonzero"], 384001)
        self.assertNotIn("Metal", " ".join(sys.modules))

    def test_hush_is_exact_zero_in_every_stem_and_the_film_ends_on_zero(self):
        a, b = self.pack["cues"]["orbital.silence"]
        for name, x in self.r["stems"].items():
            with self.subTest(stem=name):
                self.assertFalse(x[a:b].any())
                self.assertFalse(x[-1].any())
        self.assertEqual(production.first_nonzero(self.r["bus"], b), b)  # the reveal's D, on its sample
        self.assertEqual(sum(self.r["stems"].values()).tobytes(), self.r["bus"].tobytes())

    def test_opening_effects_are_r04_motion_take_at_its_original_gain(self):
        sys.path.insert(0, str(ROOT / "examples" / "lastdrop"))
        try:
            import foley
        finally:
            sys.path.pop(0)
        fx = foley.build(self.pack["motion"], 1)["effects"]
        np.testing.assert_array_equal(self.r["stems"]["effects"][:len(fx)], fx)

    def test_the_ambience_follows_the_camera(self):
        beds, c = self.r["beds"], self.pack["cues"]
        world = self.pack["spans"]["world"][0]
        self.assertGreater(beds["water.river"][world], 0.08)  # the river has arrived on the join
        self.assertLess(beds["water.river"][c["storm"]], 0.005)
        self.assertEqual(beds["air.high"][c["space"]], 0)
        self.assertEqual(beds["air.high"][c["cloud"]], beds["air.high"].max())  # strongest inside the cloud


if __name__ == "__main__":
    unittest.main()
