"""F0 cartoon contract on The Biscuit: lock, absolute poses, ownership, a linked edit, refusals, restore, and the
real preview and trimmed sequence paths with the synthetic renderer and FFmpeg.

    export PYTHONPATH="$PWD:$PWD/resonance/src"
    uv run --frozen --project resonance python -B -m unittest tests.test_cartoon -v
"""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
import math
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from director import cartoon, preview, sequence

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/biscuit"
LIB = FIXTURE / "library"
W, H = 320, 180


def load(path):
    return json.loads(Path(path).read_text())


def run(main, *args):
    err = io.StringIO()
    with redirect_stderr(err), redirect_stdout(io.StringIO()):
        code = main([str(a) for a in args])
    return code, err.getvalue()


def render(picture_path, first, end, width=160, height=90):
    return subprocess.run([sys.executable, "-B", "-m", "director.cartoon", "render", str(picture_path),
                           str(width), str(height), str(first), str(end)],
                          cwd=ROOT, check=True, capture_output=True).stdout


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = load(FIXTURE / "biscuit.json")
        cls.result = cartoon.prepare(LIB, cls.project, W, H)
        cls.picture = cls.result["picture"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def layers(self, frame, picture=None):
        return {layer["id"]: layer for layer in cartoon.evaluate(picture or self.picture, frame)["layers"]}

    def test_fixture_clock_lock_and_picture(self):
        s = self.result["schedule"]
        self.assertEqual((s["fps"], s["sample_rate_hz"], s["frames"], s["samples_per_channel"]),
                         ([24, 1], 48000, 360, 720000))
        self.assertEqual(self.result["lock"], self.project["library"])
        p = self.picture
        self.assertEqual((p["cartoon_picture"], p["canvas"]["width"], p["canvas"]["height"]), (1, 960, 540))
        self.assertEqual(p["cast"]["milo"], "cast/milo@1")
        for d in p["drawings"].values():
            self.assertEqual(d["sha256"], cartoon.digest(d["shapes"]))
        line = next(e for e in self.result["sound"] if e["call"] == "director.clip" and e["speaker"] == "mum")
        self.assertEqual((line["start_sample"], line["samples"]), (408000, 24000))

    def test_expected_poses_167_168_220(self):
        for frame, e in load(FIXTURE / "expected.json").items():
            state = cartoon.evaluate(self.picture, int(frame))
            self.assertEqual(state["owners"], e["owners"], frame)
            self.assertEqual(state["camera"], e["camera"], frame)
            ids = [layer["id"] for layer in state["layers"]]
            self.assertEqual(ids[ids.index("biscuit/biscuit") - 1], e["biscuit_draws_after"], frame)
            layers = self.layers(int(frame))
            for lid, drawing in e["drawings"].items():
                self.assertEqual(layers[lid]["drawing"], drawing, frame)
            for lid, world in e["world"].items():
                for got, want in zip(layers[lid]["world"], world):
                    self.assertAlmostEqual(got, want, places=5, msg=f"{frame} {lid}")

    def test_pickup_keeps_world_transform_and_matches_hand_chain(self):
        p = self.picture
        plate = cartoon.socket_world(p, "table.plate", 167)
        self.assertEqual(plate[4:], [612, 363])  # table (590, 372) + plate (22, 0) + socket (0, -9)
        rows = p["ownership"]["biscuit"]
        self.assertEqual([(r["at"], r["owner"]) for r in rows], [(0, "table.plate"), (168, "milo.paw_l")])
        held = cartoon.mul(cartoon.socket_world(p, "table.plate", 168), rows[0]["grip"])
        for f in (167, 168):
            self.assertLess(max(abs(a - b) for a, b in zip(self.layers(f)["biscuit/biscuit"]["world"], held)), 1e-9)

        def T(x, y):
            return [1, 0, 0, 1, x, y]

        def R(deg):
            r = math.radians(deg)
            return [math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0, 0]

        chain = T(560, 470)  # root; body -3 (freeze), arm_l -40 (lift), then paw and socket offsets
        for m in (T(0, -46), R(-3), T(10, -58), R(-40), T(0, 38), T(0, 4)):
            chain = cartoon.mul(chain, m)
        got = cartoon.socket_world(p, "milo.paw_l", 220)
        self.assertLess(max(abs(a - b) for a, b in zip(got, chain)), 1e-9)

    def test_shuffled_and_fresh_process_seeks(self):
        forward = [cartoon.evaluate(self.picture, f) for f in range(360)]
        frames = list(range(360))
        random.Random(1).shuffle(frames)
        for f in frames:
            self.assertEqual(cartoon.evaluate(self.picture, f), forward[f])
        path = self.tmp / "picture.json"
        path.write_text(preview.scene_source(self.result)[1])
        full = render(path, 0, 360)
        size = 160 * 90 * 4
        self.assertEqual(len(full), 360 * size)
        for f in (167, 168, 220, 359, 0):
            self.assertEqual(render(path, f, f + 1), full[f * size:(f + 1) * size], f)
        self.assertEqual(render(path, 192, 264), full[192 * size:264 * size])
        pose = subprocess.run([sys.executable, "-B", "-m", "director.cartoon", "pose", str(path), "220"],
                              cwd=ROOT, check=True, capture_output=True, text=True).stdout
        self.assertEqual(json.loads(pose), json.loads(json.dumps(forward[220])))

    def test_mum_calls_204_to_216_moves_only_the_linked_reaction(self):
        import numpy as np
        import soundfile as sf

        edited = deepcopy(self.project)
        edited["cues"]["mum_calls"] = 216
        a, b = self.result, cartoon.prepare(LIB, edited, W, H)
        line = lambda r: next(e for e in r["sound"] if e.get("speaker") == "mum")
        self.assertEqual((line(a)["start_sample"], line(b)["start_sample"]), (408000, 432000))
        ears = lambda r: [k[0] for k in r["picture"]["tracks"]["milo/ear_l"]["y"]]
        body = lambda r: [k[0] for k in r["picture"]["tracks"]["milo/body"]["angle"]]
        self.assertIn(207, ears(a))
        self.assertEqual(ears(b), [219 if f == 207 else f for f in ears(a)])
        self.assertEqual(body(b), [222 if f == 210 else f for f in body(a)])
        pa, pb = a["picture"], b["picture"]
        self.assertEqual(pa["ownership"], pb["ownership"])  # pickup stays at 168
        self.assertEqual(pa["camera"], pb["camera"])  # cuts stay at 96, 192, 264
        self.assertEqual([e for e in a["sound"] if e.get("speaker") != "mum"],
                         [e for e in b["sound"] if e.get("speaker") != "mum"])
        changed = [f for f in range(360) if cartoon.raster(pa, 160, 90, f) != cartoon.raster(pb, 160, 90, f)]
        self.assertTrue(changed)
        self.assertGreaterEqual(min(changed), 207)  # earlier pictures, the pickup and the first two cuts are unchanged
        self.assertLess(max(changed), 273)  # both takes settle once smile completes

        stems = {}
        for key, r in (("a", a), ("b", b)):
            preview.score(r["sound"], 15, 48000, None, self.tmp / key)
            stems[key] = {n: sf.read(self.tmp / key / f"stem-{n}.wav", dtype="float32")[0]
                          for n in ("effects", "ambience", "music", "dialogue")}
        for n in ("effects", "ambience", "music"):
            self.assertTrue(np.array_equal(stems["a"][n], stems["b"][n]), n)  # plate tap, steps and room tone
        da, db = stems["a"]["dialogue"], stems["b"]["dialogue"]
        self.assertTrue(np.array_equal(db[432000:456000], da[408000:432000]))
        self.assertFalse(np.any(db[:432000]))
        self.assertTrue(np.array_equal(db[456000:], da[456000:]))  # Milo's reply is untouched

    def write(self, project, name="project.json"):
        path = self.tmp / name
        path.write_text(json.dumps(project))
        return path

    def refused(self, project, phrase, library=LIB, aspect="16:9"):
        out = self.tmp / "out"
        code, err = run(preview.main, library, self.write(project), out, "--check", "--aspect", aspect,
                        "--width", W)
        self.assertEqual(code, 2, err)
        self.assertIn(phrase, err)
        self.assertFalse(out.exists())  # refused before writing or rendering anything

    def test_refusals_before_rendering(self):
        p = self.project

        def edit(change):
            q = deepcopy(p)
            change(q)
            return q

        self.refused(edit(lambda q: q["cues"].update(mum_calls=256)), "overruns its span by 8000 samples")
        self.refused(edit(lambda q: q["actions"].append(dict(actor="milo", at=300, drawings=dict(eyes="eyes_cross")))),
                     "missing drawing 'eyes_cross'")
        self.refused(edit(lambda q: q["actions"].append(dict(actor="milo", at=300, joints=dict(whisker=dict(angle=3))))),
                     "unknown joint 'whisker'")
        self.refused(edit(lambda q: q["attachments"][0].update(to="milo.paw_x")), "unknown joint or socket 'milo.paw_x'")
        self.refused(edit(lambda q: q["attachments"].append(dict(q["attachments"][0], to="milo.paw_l"))),
                     "ambiguous ownership of biscuit at frame 168")
        self.refused(edit(lambda q: q["attachments"].append(dict(prop="biscuit", **{"from": "table.plate"},
                                                                  to="milo.paw_l", at=300))),
                     "ambiguous ownership, biscuit belongs to milo.paw_l")
        self.refused(edit(lambda q: q["library"].update(digest="0" * 64)), "tampered pin")
        self.refused(p, "does not match the 960:540 canvas", aspect="160:67")
        self.refused(edit(lambda q: q.update(cartoon=2)), "expected cartoon 1")
        self.refused(edit(lambda q: q.update(cartoon=True)), "expected cartoon 1")
        self.refused(edit(lambda q: q["library"].update(cartoon_lock=True)), "unknown cartoon lock")
        self.refused(edit(lambda q: q["cues"].update(line_0_mum_call_01=1)), "cue conflicts")
        self.refused(edit(lambda q: q["sounds"][0]["args"].pop("seconds")), "wind requires seconds")
        self.refused(edit(lambda q: q["sounds"][0].update(stem="bogus")), "a stem in")
        self.refused(edit(lambda q: q["sounds"][0].update(args=[])), "an args object")
        self.refused(edit(lambda q: q["actions"][0].update(at=[])), "lies outside")
        self.refused(edit(lambda q: q["sounds"][1]["args"].update(bogus=1)), "impact takes no ['bogus']")
        self.refused(edit(lambda q: q["dialogue"][0].update(pan=5)), "pan must lie in [-1, 1]")
        self.refused(edit(lambda q: q["sounds"][2].update(id="step_1")), "duplicate sound id 'step_1'")

        lib = self.tmp / "lib"
        shutil.copytree(LIB, lib)
        wav = lib / "dialogue/mum_call_01/1.wav"
        data = bytearray(wav.read_bytes())
        data[-1] ^= 1
        wav.write_bytes(bytes(data))
        self.refused(p, "dialogue/mum_call_01/1.wav does not match the project's pin", library=lib)
        # Relocking cannot launder damaged audio: the item records its clip hash.
        with self.assertRaisesRegex(ValueError, "does not match its recorded clip hash"):
            cartoon.prepare(lib, p, W, H, pinned=False)
        # A truncated body under an intact header is refused even when its hashes are recorded.
        wav.write_bytes(bytes(data[:-4000]))
        item = lib / "dialogue/mum_call_01/1.json"
        meta = load(item)
        meta["audio_sha256"] = cartoon.sha256(wav.read_bytes()).hexdigest()
        item.write_text(json.dumps(meta))
        with self.assertRaisesRegex(ValueError, "truncated WAV"):
            cartoon.prepare(lib, p, W, H, pinned=False)

    def test_rig_refusals_unpinned(self):
        lib = self.tmp / "lib"
        shutil.copytree(LIB, lib)
        rig_path = lib / "cast/milo/1.json"
        rig = load(rig_path)
        for change, phrase in [
            (lambda r: r["parts"]["head"].update(parent="eyes"), "cyclic parents"),
            (lambda r: r["parts"]["head"].update(parent="neck"), "unknown joint 'neck'"),
            (lambda r: r["parts"]["head"].update(drawing="head_big"), "missing drawing 'head_big'"),
            (lambda r: r["poses"]["smile"]["joints"].update(tail_tip=dict(angle=1)), "unknown joint 'tail_tip'"),
            (lambda r: r["sockets"]["paw_l"].update(part="paw_x"), "unknown joint 'paw_x'"),
        ]:
            broken = deepcopy(rig)
            change(broken)
            rig_path.write_text(json.dumps(broken))
            with self.assertRaisesRegex(ValueError, phrase):
                cartoon.prepare(lib, self.project, W, H, pinned=False)
            with self.assertRaisesRegex(ValueError, "cast/milo/1.json does not match the project's pin"):
                cartoon.prepare(lib, self.project, W, H)

    def test_restore_preserves_unrelated_sibling_and_refuses_unused_pin(self):
        sibling = self.tmp / ".restored.partial"
        sibling.mkdir()
        marker = sibling / "my_file"
        marker.write_bytes(b"keep")
        cartoon.restore(LIB, FIXTURE / "biscuit.json", self.tmp / "restored")
        self.assertEqual(marker.read_bytes(), b"keep")

        lib = self.tmp / "lib"
        shutil.copytree(LIB, lib)
        (lib / "extra").write_bytes(b"abc")
        project = deepcopy(self.project)
        lock = project["library"]
        lock["files"]["extra"] = cartoon.sha256(b"abc").hexdigest()
        lock["digest"] = cartoon.digest(lock["files"])
        with self.assertRaisesRegex(ValueError, "unused files"):
            cartoon.restore(lib, self.write(project), self.tmp / "other")
        self.assertFalse((self.tmp / "other").exists())

    def test_offline_restore_reproduces_inputs(self):
        dest = self.tmp / "restored"
        self.assertEqual(cartoon.restore(LIB, FIXTURE / "biscuit.json", dest), self.project["library"]["digest"])
        files = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
        self.assertEqual(files, sorted(self.project["library"]["files"]))
        again = cartoon.prepare(dest, self.project, W, H)
        for k in ("picture", "sound", "lock", "schedule"):
            self.assertEqual(again[k], self.result[k], k)
        (dest / "props/biscuit/1.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "props/biscuit/1.json does not match"):
            cartoon.restore(dest, FIXTURE / "biscuit.json", self.tmp / "again")
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["restored"])  # nothing partial left


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
class Export(unittest.TestCase):
    """The real Director preview and trimmed sequence CLIs, with the synthetic renderer and FFmpeg."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def seq(self, out, *opts, library=LIB):
        code, err = run(sequence.main, library, FIXTURE / "film.json", self.tmp / out,
                        "--width", W, "--aspect", "16:9", *opts)
        self.assertEqual(code, 0, err)
        return load(self.tmp / out / "receipt.json"), load(self.tmp / out / "frames.json")

    def pcm(self, path):
        import soundfile as sf
        return sf.read(path, dtype="int32")[0]

    def test_preview_sequence_trim_and_restore(self):
        import numpy as np

        code, err = run(preview.main, LIB, FIXTURE / "biscuit.json", self.tmp / "shot", "--width", W, "--aspect", "16:9")
        self.assertEqual(code, 0, err)
        shot = load(self.tmp / "shot/receipt.json")
        self.assertEqual(shot["decoded"]["failures"], [])
        self.assertEqual(shot["decoded"]["video"][1:4], [W, H, 360])
        self.assertEqual(shot["decoded"]["audio"], ["aac", 2, 48000, 720000])
        self.assertEqual({o["instance"]: o["scheduled_sample"] for o in shot["onsets"]}["line_0_mum_call_01"], 408000)

        full, frames = self.seq("full")
        trim, range_frames = self.seq("range", "--frames", "192:264")
        self.assertEqual(range_frames, frames[192:264])  # raw RGBA per frame, before lossy encoding
        self.assertEqual(trim["samples"], 72 * 2000)
        a, b = self.pcm(self.tmp / "full/range.wav"), self.pcm(self.tmp / "range/range.wav")
        self.assertTrue(np.array_equal(b, a[192 * 2000:264 * 2000]))
        # Four cuts of one source clock reassemble the single-shot score exactly.
        self.assertTrue(np.array_equal(a, self.pcm(self.tmp / "shot/range.wav")))

        restored = self.tmp / "restored"
        cartoon.restore(LIB, FIXTURE / "biscuit.json", restored)
        again, again_frames = self.seq("restored-range", "--frames", "192:264", library=restored)
        self.assertEqual(again_frames, range_frames)
        for k in ("rgba_sha256", "range_pcm_sha256", "sources", "plan"):
            self.assertEqual(again[k], trim[k], k)
        self.seq("repeat", "--frames", "192:264", "--expect", self.tmp / "range/receipt.json")


if __name__ == "__main__":
    unittest.main()
