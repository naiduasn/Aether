"""Reusable acting beats: clips, cast maps, expansion into F0 keys, refusals, local edits and seeks. Data only.

Uses the committed Biscuit Library (Milo @4, Juniper @3) in a temporary copy, adds the F–G brow rigs (Milo @5,
Juniper @4) and a short synthetic dialogue line there. The Godot round trip skips without the pinned Godot 4.7.1.
"""

import copy
import io
import json
from pathlib import Path
import random
import re
import shutil
from tempfile import TemporaryDirectory
import unittest
import wave

from director import cartoon, cartoon_acting as ca, cartoon_godot, cartoon_perform as cp

REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "examples/biscuit/library"


def brow(rig, at, mirror):
    """The F–G brow (examples/biscuit/film_art.py): a part over the eye, a child of the head at z 6.1."""
    arch = [[-6.5, 1.2], [-3.5, -1.4], [1, -2.2], [5.5, -1.2], [6.5, 0.6], [2, -0.4], [-3, 0.2], [-6, 2.4]]
    r = copy.deepcopy(rig)
    r["drawings"]["brow"] = [{"poly": [[-x, y] if mirror else [x, y] for x, y in arch], "fill": "#4a2c18"}]
    r["parts"]["brow"] = {"parent": "head", "at": at, "z": 6.1, "drawing": "brow"}
    return r


def setUpModule():
    global TMP, LIB, BEATS, CAST
    TMP = TemporaryDirectory(prefix="aether-acting-test-")
    LIB = Path(TMP.name) / "library"
    shutil.copytree(SOURCE, LIB)
    milo = json.loads((LIB / "cast/milo/4.json").read_text())
    juniper = json.loads((LIB / "cast/juniper/3.json").read_text())
    (LIB / "cast/milo/5.json").write_text(json.dumps(brow(milo, [14, -44], False)))
    (LIB / "cast/juniper/4.json").write_text(json.dumps(brow(juniper, [-14, -44], True)))
    pcm = io.BytesIO()
    with wave.open(pcm, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(b"\x01\x00" * 24000)  # half a second
    line = LIB / "dialogue/test_line"
    line.mkdir()
    (line / "test_line.wav").write_bytes(pcm.getvalue())
    from hashlib import sha256
    (line / "1.json").write_text(json.dumps(dict(
        kind="dialogue", rights=dict(license="CC0-1.0", author="test", note="synthetic"), speaker="juniper",
        script="Mm.", audio="test_line.wav", audio_sha256=sha256(pcm.getvalue()).hexdigest(),
        mouth=[[0, "open"], [6, "closed"]])))
    BEATS, CAST = ca.load_beats(), ca.load_cast()


def tearDownModule():
    TMP.cleanup()


def project(*beats, milo="cast/milo@4", juniper="cast/juniper@3", extra=()):
    """Five seconds: Milo stands, Juniper smiles, Milo hands her a muffin at 100, Juniper speaks at [80, 94)."""
    p = dict(cartoon=1, title="acting test", fps=24, sample_rate=48000, duration_s=5, time_unit="source_frame",
             canvas=dict(width=960, height=540, background="#f2dcb3"),
             refs=dict(milo=milo, juniper=juniper, muffin="props/muffin_left@1", line="dialogue/test_line@1"),
             props=dict(muffin="milo.paw_l"), cues=dict(look=10, handoff=100),
             camera=[dict(at=0, center=[480, 300], zoom=1)],
             actions=[dict(actor="milo", at=0, pose="stand", joints=dict(root=dict(x=380, y=470))),
                      dict(actor="juniper", at=0, pose="smile", joints=dict(root=dict(x=580, y=470))),
                      *extra, *beats],
             attachments=[{"prop": "muffin", "from": "milo.paw_l", "to": "juniper.paw_l", "at": "handoff"}],
             dialogue=[dict(speaker="juniper", clip="line", at=80, end=94)], sounds=[])
    p["library"] = cartoon.resolve(LIB, p, pinned=False)[1].lock()
    return p


def expand(p, beats=None, cast=None):
    return ca.expand(LIB, p, beats or BEATS, cast or CAST)


def picture(p):
    return cartoon.prepare(LIB, p, 960, 540)["picture"]


def channels(pic, frame):
    """Every keyed channel's local value at one frame, straight from the tracks."""
    out = {}
    for lid, t in pic["tracks"].items():
        layer = next(l for l in pic["layers"] if l["id"] == lid)
        for c, rows in t.items():
            out[(lid, c)] = cartoon.value(rows, frame, 0) if c in cartoon.BLENDED else \
                cartoon.stepped(rows, frame, layer["z"] if c == "z" else layer["drawing"])
    return out


def changes(a, b):
    """{(layer, channel): [frames]} where two pictures' channels differ."""
    out = {}
    for f in range(a["clock"]["frames"]):
        x, y = channels(a, f), channels(b, f)
        for k in x.keys() | y.keys():
            default = (0 if k[1] in cartoon.BLENDED else next(l for l in a["layers"] if l["id"] == k[0])["drawing"])
            if x.get(k, default) != y.get(k, default):
                out.setdefault(k, []).append(f)
    return out


def beat(actor, name, at, **kw):
    return dict(actor=actor, beat=name, at=at, **kw)


class LibraryTests(unittest.TestCase):
    def test_clips_are_distinct_and_mapped(self):
        clips = BEATS["clips"]
        self.assertGreaterEqual(set(clips), {"hesitate", "listen", "surprise", "nod", "sigh"})
        shapes = {k: json.dumps([sorted(c["tracks"]), c["markers"], c["length"]]) for k, c in clips.items()}
        self.assertEqual(len(set(shapes.values())), len(shapes))  # no two beats share channels and timing
        self.assertIn("arm_l.angle", clips["hesitate"]["tracks"])  # the aborted reach
        self.assertIn([9, "down"], clips["hesitate"]["tracks"]["eyes.drawing"])  # eyes averted while withholding
        for ref in ("cast/milo@4", "cast/juniper@3", "cast/milo@3", "cast/juniper@2"):
            rig = json.loads((SOURCE / cartoon.item_path(ref)[1]).read_text())
            m = ca.rig_map(CAST, ref)
            self.assertEqual(m["facing"] == "right", ca.facing_of(rig) == 1, ref)
            for table in m["views"].values():
                for states in table.values():
                    self.assertLessEqual(set(states.values()), set(rig["drawings"]), ref)
        self.assertEqual(ca.rig_map(CAST, "cast/milo@5")["parts"]["brow"], "brow")
        self.assertIsNone(ca.rig_map(CAST, "cast/milo@4")["parts"]["brow"])

    def test_clip_validation(self):
        good = BEATS["clips"]["nod"]
        for edit, why in [(lambda c: c["tracks"].update({"root.x": [[0, 0], [4, 1], [8, 0]]}), "may move"),
                          (lambda c: c["tracks"].update({"leg_f.angle": [[0, 0], [4, 1], [8, 0]]}), "may move"),
                          (lambda c: c["tracks"]["head.angle"].append([17, 0]), "no duplicates"),
                          (lambda c: c["tracks"]["head.angle"].__setitem__(-1, [17, 2]), "end at rest"),
                          (lambda c: c["tracks"]["head.angle"].__setitem__(0, [1, 0]), "start at frame 0"),
                          (lambda c: c["tracks"]["head.angle"].__setitem__(1, [2.5, -2]), "integers"),
                          (lambda c: c["markers"].update(hit=12), "hit comes before hold")]:
            c = copy.deepcopy(good)
            edit(c)
            with self.assertRaisesRegex(ValueError, why):
                ca.check_clip("nod", c)

    def test_trusted_resource_text(self):
        ca.trusted(ca.TRES.read_text(), "acting.tres")
        text = ca.TRES.read_text()
        for bad in ['   [ext_resource type="Texture2D" path="res://x.png" id="1"]',
                    'metadata/other = Resource ("res://other.tres")', 'metadata/other = Object (Resource)',
                    '[ext_resource type="Script" path="res://x.gd" id="1"]', 'script = ExtResource("1")',
                    '[sub_resource type="GDScript" id="x"]']:
            with self.assertRaisesRegex(ValueError, "only Animation"):
                ca.trusted(text.replace("\n\n", f"\n{bad}\n", 1), "edited.tres")


class ExpandTests(unittest.TestCase):
    def test_contract_determinism_and_untouched_plans(self):
        p = project(beat("milo", "hesitate", "look"), beat("juniper", "listen", 20, drop=["head"]))
        out, report = expand(p)
        self.assertEqual(expand(p), (out, report))  # identical keys across clean expansions
        self.assertTrue(all(set(a) <= {"actor", "at", "frames", "joints", "drawings"} for a in out["actions"][2:]))
        base = project()
        x, y = cartoon.prepare(LIB, base, 960, 540), cartoon.prepare(LIB, out, 960, 540)
        self.assertEqual(x["sound"], y["sound"])  # exact dialogue samples
        self.assertEqual(x["schedule"], y["schedule"])
        self.assertEqual(x["picture"]["mouth"], y["picture"]["mouth"])
        self.assertEqual(x["picture"]["ownership"], y["picture"]["ownership"])  # contact frames and owners
        self.assertEqual([b["beat"] for b in report["beats"]], ["hesitate", "listen"])
        self.assertEqual(report["beats"][0]["markers"]["hit"], 18)
        self.assertEqual(report["beats"][0]["absent"], ["brow.angle", "brow.y"])  # Milo @4 has no brow
        self.assertNotIn("head.angle", report["beats"][1]["channels"])

    def test_only_beat_channels_move_inside_the_beat(self):
        p = project(beat("milo", "hesitate", 20), beat("juniper", "surprise", 30))
        out, report = expand(p)
        a, b = picture(project()), picture(out)
        diff = changes(a, b)
        allowed = {}
        for e in report["beats"]:
            for ch in e["channels"]:
                part, c = ch.split(".")
                allowed[(f"{e['actor']}/{part}", c)] = (e["start"], e["end"])
        self.assertTrue(diff)
        for k, fs in diff.items():
            self.assertIn(k, allowed)
            lo, hi = allowed[k]
            self.assertTrue(lo <= min(fs) and max(fs) <= hi, (k, fs, lo, hi))
        for f in range(120):  # stance: roots and feet never move
            wa, wb = cartoon.worlds(a, f), cartoon.worlds(b, f)
            for lid in wa:
                if lid.split("/")[1] in ("root", "leg_f", "leg_b", "shin_f", "shin_b", "foot_f", "foot_b"):
                    self.assertEqual(wa[lid]["world"], wb[lid]["world"])

    def test_character_mapping_facing_and_rest(self):
        out, report = expand(project(beat("milo", "surprise", 30), beat("juniper", "surprise", 30)))
        pic = picture(out)
        milo, juniper = report["beats"]
        self.assertEqual((milo["markers"]["hit"], juniper["markers"]["hit"]), (36, 35))  # Juniper's quicker attack
        self.assertEqual((milo["markers"]["hold"], juniper["markers"]["hold"]), (46, 48))  # and longer pause
        head = lambda actor, f: cartoon.value(pic["tracks"][f"{actor}/head"]["angle"], f, 0)
        self.assertEqual(head("milo", 36), -7)
        self.assertAlmostEqual(head("juniper", 35), -6 + 0.9 * 7)  # from her smile's -6, mirrored and scaled
        self.assertEqual(head("juniper", juniper["end"]), -6)  # back to her own rest
        ear = lambda actor, f: cartoon.value(pic["tracks"][f"{actor}/ear_l"]["angle"], f, 0)
        self.assertEqual((ear("milo", 36), ear("juniper", 35)), (-12, 12))
        eyes = lambda actor, f: cartoon.stepped(pic["tracks"][f"{actor}/eyes"]["drawing"], f, None)
        self.assertEqual((eyes("milo", 36), eyes("milo", milo["end"])), ("milo/eyes_wide", "milo/eyes_front"))

    def test_brow_on_the_fg_rigs(self):
        p = project(beat("milo", "surprise", 30), beat("juniper", "surprise", 30),
                    milo="cast/milo@5", juniper="cast/juniper@4")
        out, report = expand(p)
        pic = picture(out)
        for e in report["beats"]:
            self.assertIn("brow.y", e["channels"])
            hit = e["markers"]["hit"]
            brow = pic["tracks"][f"{e['actor']}/brow"]
            self.assertEqual(cartoon.value(brow["y"], hit, 0), -5)  # up on both
            self.assertEqual(cartoon.value(brow["y"], e["end"], 0), 0)
        self.assertEqual([cartoon.value(pic["tracks"][f"{a}/brow"]["angle"], report["beats"][i]["markers"]["hit"], 0)
                          for i, a in enumerate(("milo", "juniper"))], [-4, 4])
        for k in changes(picture(project(milo="cast/milo@5", juniper="cast/juniper@4")), pic):
            self.assertNotIn(k[0].split("/")[1], ("root", "leg_f", "leg_b"))

    def test_move_by_six_frames_and_intensity_stay_local(self):
        base = picture(expand(project(beat("milo", "hesitate", 20)))[0])
        moved = picture(expand(project(beat("milo", "hesitate", 26)))[0])
        frames = {f for fs in changes(base, moved).values() for f in fs}
        self.assertTrue(frames and frames <= set(range(20, 20 + 31)) | set(range(26, 26 + 31)))
        softer, report = expand(project(beat("milo", "hesitate", 20, intensity=0.5)))
        softer = picture(softer)
        diff = changes(base, softer)
        self.assertTrue({f for fs in diff.values() for f in fs} <= set(range(20, 51)))
        self.assertNotIn(("milo/eyes", "drawing"), diff)  # the drawings keep their timing
        self.assertEqual(cartoon.value(softer["tracks"]["milo/head"]["angle"], 28, 0), -2)
        held = expand(project(beat("milo", "hesitate", 20, retime=dict(pause=4))))[1]["beats"][0]
        self.assertEqual((held["markers"]["hold"], held["end"]), (44, 54))
        with self.assertRaisesRegex(ValueError, "two .* keys on one frame"):
            expand(project(beat("milo", "hesitate", 20, retime=dict(attack=0.1))))

    def test_localized_clip_edit(self):
        edited = copy.deepcopy(BEATS)
        edited["clips"]["hesitate"]["tracks"]["head.angle"][3] = [20, -5]  # one key at the end of the hold
        a = picture(expand(project(beat("milo", "hesitate", 20)))[0])
        b = picture(expand(project(beat("milo", "hesitate", 20)), beats=edited)[0])
        diff = changes(a, b)
        self.assertEqual(list(diff), [("milo/head", "angle")])
        self.assertTrue(set(diff["milo/head", "angle"]) <= set(range(20 + 9, 20 + 28)))  # its interpolation spans

    def test_facing_back_swaps_direction_aware_drawings(self):
        out, report = expand(project(beat("milo", "listen", 20, facing="back")))
        pic = picture(out)
        eyes = [cartoon.stepped(pic["tracks"]["milo/eyes"]["drawing"], f, None) for f in range(20, 61)]
        self.assertIn("milo/eyes_back", eyes)
        self.assertNotIn("milo/eyes_front", eyes[4:-5])  # open eyes look back
        self.assertEqual(cartoon.value(pic["tracks"]["milo/head"]["angle"], 30, 0), 6)  # mirrored
        with self.assertRaisesRegex(ValueError, "no eyes drawing for 'wide' facing back"):
            expand(project(beat("milo", "surprise", 20, facing="back")))

    def test_shuffled_and_reverse_seeks(self):
        pic = picture(expand(project(beat("milo", "hesitate", 20), beat("juniper", "nod", 40)))[0])
        order = list(range(120))
        forward = {f: json.dumps(cartoon.evaluate(pic, f), sort_keys=True) for f in order}
        random.Random(7).shuffle(order)
        self.assertEqual({f: json.dumps(cartoon.evaluate(pic, f), sort_keys=True) for f in order}, forward)
        self.assertEqual({f: json.dumps(cartoon.evaluate(pic, f), sort_keys=True) for f in reversed(range(120))},
                         forward)

    def test_refusals(self):
        nudge = dict(actor="milo", at=25, joints=dict(head=dict(angle=3)))
        for p, why in [
                (project(beat("milo", "hesitate", 20), extra=[nudge]), "already keyed at frame 25"),
                (project(beat("milo", "hesitate", 20), beat("milo", "nod", 30)), "overlaps actions"),
                (project(beat("juniper", "listen", 50)), "speech"),
                (project(beat("milo", "hesitate", 80)), "contact at milo.paw_l"),
                (project(beat("milo", "dance", 20)), "unknown beat"),
                (project(beat("milo", "sigh", 100)), "past the shot"),
                (project(beat("milo", "nod", 20, intensity=3)), "intensity"),
                (project(beat("milo", "nod", 20, drop=["tail"])), "drop names"),
                (project(beat("milo", "nod", 20, retime=dict(pause=-1))), "pause")]:
            with self.assertRaisesRegex(ValueError, why):
                expand(p)
        expand(project(beat("juniper", "listen", 50, drop=["mouth"])))  # speech-safe once the mouth is left alone
        expand(project(beat("milo", "hesitate", 80, drop=["arm_l", "body"])))  # contact-safe without the paw's chain
        cast = copy.deepcopy(CAST)
        del cast["rigs"]["cast/juniper@3"]
        with self.assertRaisesRegex(ValueError, "no acting map"):
            expand(project(beat("juniper", "nod", 20)), cast=cast)
        cast = copy.deepcopy(CAST)
        cast["rigs"]["cast/milo@4"]["parts"]["brow"] = "brow"
        with self.assertRaisesRegex(ValueError, "no part for role 'brow'"):
            expand(project(beat("milo", "nod", 20)), cast=cast)
        cast = copy.deepcopy(CAST)
        cast["rigs"]["cast/milo@4"]["facing"] = "left"
        with self.assertRaisesRegex(ValueError, "faces left"):
            expand(project(beat("milo", "nod", 20)), cast=cast)

    def test_performance_expansion(self):
        perf = json.loads((REPO / "examples/biscuit/contact.json").read_text())
        perf["actions"].append(beat("juniper", "listen", 150))
        with self.assertRaisesRegex(ValueError, "timed by a cue the solve places"):
            ca.expand(SOURCE, perf, BEATS, CAST)  # her look_down follows the landing, which only the solve places
        perf["actions"][-1]["drop"] = ["head", "eyes"]
        gazing = copy.deepcopy(perf)
        gazing["actions"].insert(0, dict(actor="juniper", at=140, gaze=dict(target=[0, 0]), until=190))
        out, report = ca.expand(SOURCE, perf, BEATS, CAST)
        solver = [a for a in out["actions"] if any(k in a for k in ca.SOLVED)]
        self.assertEqual(solver, [a for a in perf["actions"] if any(k in a for k in ca.SOLVED)])
        self.assertNotIn("beat", json.dumps(out["actions"]))
        self.assertEqual(report["beats"][0]["channels"], ["body.angle", "ear_l.y", "ear_r.angle", "mouth.drawing"])
        items, _ = cartoon.resolve(SOURCE, out)
        placed = dict(out, cues=dict(out["cues"], **{n: 160 for n in ca.impacts(out)}))  # as the scene solve guesses
        req = cp.request(SOURCE, placed, "juniper", cp.locator(None, items))  # the solver accepts the keys as FK
        self.assertIn("body.angle", req["fk"])
        ca.expand(SOURCE, gazing, BEATS, CAST)  # head and eyes are dropped, so gaze keeps them
        gazing["actions"][-1]["drop"] = ["eyes"]
        with self.assertRaisesRegex(ValueError, "head.angle .* belongs to actions\\[0\\] gaze"):
            ca.expand(SOURCE, gazing, BEATS, CAST)

    def test_cli(self):
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            p = project(beat("milo", "nod", 20))
            (tmp / "p.json").write_text(json.dumps(p))
            self.assertEqual(ca.main(["expand", str(LIB), str(tmp / "p.json"), str(tmp / "o.json"),
                                      "--report", str(tmp / "r.json")]), 0)
            self.assertEqual(json.loads((tmp / "o.json").read_text()), expand(p)[0])
            self.assertEqual(json.loads((tmp / "r.json").read_text())["beats"][0]["beat"], "nod")
            (tmp / "p.json").write_text(json.dumps(project(beat("milo", "dance", 20))))
            self.assertEqual(ca.main(["expand", str(LIB), str(tmp / "p.json"), str(tmp / "o.json")]), 2)


class GodotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cartoon_godot.runtime()
        except ValueError as e:
            raise unittest.SkipTest(f"pinned Godot unavailable: {e}")

    def test_native_library_round_trip(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "acting.tres"
            self.assertEqual(ca.main(["author", str(out)]), 0)
            self.assertEqual(out.read_bytes(), ca.TRES.read_bytes())  # the committed library is current and repeatable
        self.assertEqual(ca.import_library(ca.TRES), ca.canon(BEATS["clips"]))

    def test_godot_edit_imports_locally(self):
        """Change one key in the AnimationLibrary as the Godot editor would save it, import it, and expand."""
        text = ca.TRES.read_text()
        start = text.index('id="hesitate"')
        head = text.index('NodePath("head:angle")', start)
        old = '"values": [0.0, 2.0, -4.0, -4.0, 0.0]'
        values = text.index(old, head)
        edited = text[:values] + old.replace("-4.0, 0.0", "-5.0, 0.0") + text[values + len(old):]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "edited.tres"
            path.write_text(edited)
            clips = ca.import_library(path)
            path.write_text(re.sub(r'(PackedFloat32Array\(0, )([0-9.]+)', lambda m: m[1] + str(float(m[2]) + 0.01),
                                   text, count=1))
            with self.assertRaisesRegex(ValueError, "not a whole frame"):
                ca.import_library(path)
        changed = [k for k in clips if clips[k] != ca.canon(BEATS["clips"])[k]]
        self.assertEqual(changed, ["hesitate"])
        a = picture(expand(project(beat("milo", "hesitate", 20)))[0])
        b = picture(expand(project(beat("milo", "hesitate", 20)), beats=dict(BEATS, clips=clips))[0])
        self.assertEqual(list(changes(a, b)), [("milo/head", "angle")])


if __name__ == "__main__":
    unittest.main()
