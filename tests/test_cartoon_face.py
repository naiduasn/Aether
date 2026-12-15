"""Data-only tests for face schedules, speech placement, and baked gaze."""
import hashlib
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

from director import cartoon, cartoon_acting, cartoon_art, cartoon_face as face, cartoon_godot
from examples.biscuit import face_demo, listener_art

REPO = Path(__file__).resolve().parents[1]
# A Library holding the pinned Tea-cake WAVs (examples/biscuit/scene_voices.py). Demo tests skip without them.
VOICES = Path(os.environ.get("AETHER_VOICES", "/Users/sabarim/.aether/verification/film13fg.F82kaBor/library"))
FACE_PARTS = ("head", "eyes", "brow", "ear_l", "ear_r", "mouth")
OFFSETS = {
    "milo": {"profile": (0, 0), "quarter": (-11, -5), "front": (-26, -5)},
    "juniper": {"profile": (0, 0), "quarter": (10, -6), "front": (26, -6)},
}


def read(path):
    return json.loads(path.read_text())


def prepare(root, project):
    return cartoon.prepare(root, project, project["canvas"]["width"], project["canvas"]["height"])


def pin(root, project):
    return dict(project, library=cartoon.resolve(root, project, pinned=False)[1].lock())


def view_at(keys, frame):
    return next((row["view"] for row in reversed(keys) if row["at"] <= frame), "profile")


def changes(before, after):
    return {lid for lid in before if before[lid] != after[lid]}


def shape_bounds(shapes, dx, dy):
    points = []
    for shape in shapes:
        if "poly" in shape:
            points.extend(shape["poly"])
        else:
            x, y, rx, ry = shape["ellipse"]
            points.extend(((x - rx, y - ry), (x + rx, y + ry)))
    xs, ys = zip(*points)
    return min(xs) + dx, min(ys) + dy, max(xs) + dx, max(ys) + dy


def face_layers(actor):
    return {f"{actor}/{part}" for part in FACE_PARTS}


def require_helper():
    if not cartoon_art.HELPER.is_file():
        raise unittest.SkipTest(f"SVG import helper unavailable: {cartoon_art.HELPER}")


class FaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_helper()
        tmp = TemporaryDirectory(prefix="aether-face-")
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.root = cls.folder / "library"
        shutil.copytree(listener_art.LIBRARY, cls.root)
        listener_art.write_library(cls.folder / "listener")
        shutil.copytree(cls.folder / "listener" / "cast", cls.root / "cast", dirs_exist_ok=True)

    def project(self, actions=(), **updates):
        source = dict(cartoon=1, title="Face keys", fps=24, sample_rate=48000, duration_s=3,
                      time_unit="source_frame", canvas=dict(width=960, height=540, background="#fff1cf"),
                      refs={a: f"cast/{a}_listener@1" for a in listener_art.CAST},
                      props={}, cues={"reply": 10}, camera=[dict(at=0, center=[480, 270], zoom=1)],
                      actions=list(actions), attachments=[], dialogue=[], sounds=[])
        return pin(self.root, dict(source, **updates))

    def refuse(self, message, views, source=None, faces=None):
        with self.assertRaisesRegex(ValueError, re.escape(message)):
            face.expand(self.root, self.project() if source is None else source, views, faces)

    def test_turn_helper_and_cue_keys(self):
        self.assertEqual(face.turn(10), [{"at": 10, "view": "quarter"}, {"at": 12, "view": "front"}])
        path = ("front", "quarter", "profile")
        self.assertEqual(face.turn(23, path, every=4),
                         [{"at": 23, "view": "quarter"}, {"at": 27, "view": "profile"}])
        with self.assertRaisesRegex(ValueError, "positive hold"):
            face.turn(10, every=0)
        _, report = face.expand(self.root, self.project(),
                                {"milo": [{"at": "reply", "view": "quarter"},
                                          {"after": "reply", "offset_frames": 3, "view": "front"}]})
        self.assertEqual(report["actors"][0]["views"], [[10, "quarter"], [13, "front"]])

    def test_refuses_bad_schedules(self):
        for name, views, message in (
            ("actor", {"missing": face.turn(10)}, "views.missing: unknown actor 'missing'"),
            ("view", {"milo": [{"at": 10, "view": "back"}]}, "views.milo[0]: unknown view 'back'"),
            ("order", {"milo": face.turn(10)[:1] + [{"at": 10, "view": "front"}]},
             "views.milo[1]: view keys must increase, frame 10 follows 10"),
            ("skip", {"milo": [{"at": 10, "view": "front"}]}, "profile to front skips or repeats a view"),
            ("range", {"milo": face.turn(72)}, "frame 72 lies outside [0, 72)"),
            ("cue", {"milo": [{"after": "missing", "offset_frames": 1, "view": "quarter"}]},
             "views.milo[0]: expected a known cue and integer offset_frames"),
        ):
            with self.subTest(name=name):
                self.refuse(message, views)
        self.refuse("cast/milo@4 has no face table", {"milo": face.turn(10)},
                    self.project(refs={"milo": "cast/milo@4"}))

    def test_refuses_preangled_drawings_and_other_mouth_writers(self):
        views = {"milo": face.turn(10)}
        for part, drawing in (("head", "head_quarter"), ("eyes", "eyes_front_quarter"),
                              ("mouth", "mouth_rest_quarter")):
            with self.subTest(part=part):
                self.refuse(f"{part} shows {drawing!r} at frame 7; key profile drawings", views,
                            self.project([dict(actor="milo", at=7, drawings={part: drawing})]))
        bundle = self.project([dict(actor="milo", at=7, drawings=listener_art.bundle("front"))])
        self.refuse("head shows 'head_front' at frame 7; key profile drawings", views, bundle)
        for channel in ("x", "y", "z"):
            with self.subTest(channel=channel):
                self.refuse(f"mouth.{channel} is keyed elsewhere; the view owns the mouth placement", views,
                            self.project([dict(actor="milo", at=7, joints={"mouth": {channel: 1}})]))

    def test_refuses_unexpanded_actions_and_missing_combination(self):
        views = {"milo": face.turn(10)}
        for action in (dict(beat="listen"), dict(blink=3)):
            with self.subTest(action=action):
                self.refuse("actions[0]: expand beats and bake the performance before resolving views", views,
                            self.project([dict(actor="milo", at=7, **action)]))
        faces = face.load_faces()
        faces["rigs"]["cast/milo_listener@1"]["drawings"]["head"] = "{drawing}_missing_{view}"
        self.refuse("no quarter drawing 'head_missing_quarter' for head showing 'head' at frame 10",
                    views, faces=faces)

    def test_cheek_handoff_guard_includes_both_six_frame_boundaries(self):
        source = self.project(refs={"milo": "cast/milo_listener@1", "biscuit": "props/biscuit_left@1"},
                              props={"biscuit": "milo.paw_l"}, attachments=[
                                  {"prop": "biscuit", "from": "milo.paw_l", "to": "milo.cheek", "at": 30},
                                  {"prop": "biscuit", "from": "milo.cheek", "to": "milo.paw_l", "at": 40},
                              ])
        for at in (24, 35, 46):
            with self.subTest(at=at):
                self.refuse(f"biscuit rests on milo.cheek over [24, 46], but the face is turned at frame {at}",
                            {"milo": [{"at": at, "view": "quarter"}, {"at": at + 1, "view": "profile"}]},
                            source)
        out, _ = face.expand(self.root, source, {"milo": [{"at": 23, "view": "quarter"},
                                                        {"at": 24, "view": "profile"},
                                                        {"at": 47, "view": "quarter"}]})
        picture = prepare(self.root, out)["picture"]
        self.assertEqual(picture["ownership"], prepare(self.root, source)["picture"]["ownership"])
        self.assertEqual(cartoon.worlds(picture, 47)["milo/head"]["drawing"], "milo/head_quarter")

    def test_blink_and_listen_during_turn(self):
        source = self.project([dict(actor="milo", at=10, beat="listen", intensity=0.8)] + [
            dict(actor="juniper", at=f, drawings={"eyes": f"eyes_{drawing}"})
            for f, drawing in ((10, "half"), (11, "closed"), (12, "half"), (13, "front"))
        ])
        control, _ = cartoon_acting.expand(self.root, source)
        out, _ = face.expand(self.root, control, {"milo": face.turn(11), "juniper": face.turn(10, every=1)})
        picture = prepare(self.root, out)["picture"]
        for actor, rows in {
            "milo": ((10, "eyes_front"), (11, "eyes_front_quarter"), (12, "eyes_half_quarter"),
                     (13, "eyes_half_front"), (14, "eyes_front_front")),
            "juniper": ((9, "eyes_front"), (10, "eyes_half_quarter"), (11, "eyes_closed_front"),
                        (12, "eyes_half_front"), (13, "eyes_front_front")),
        }.items():
            for f, drawing in rows:
                with self.subTest(actor=actor, frame=f):
                    self.assertEqual(cartoon.worlds(picture, f)[f"{actor}/eyes"]["drawing"], f"{actor}/{drawing}")

    def test_mouth_geometry_in_head_coordinates(self):
        self.maxDiff = None
        mouths = ("rest", *"abcdefx")
        actions = [dict(actor=actor, at=first + i, drawings={"mouth": f"mouth_{shape}"})
                   for actor in listener_art.CAST for first in (0, 8, 16, 24) for i, shape in enumerate(mouths)]
        source = self.project(actions)
        out, _ = face.expand(self.root, source, {
            actor: [*face.turn(8, every=8), {"at": 24, "view": "quarter"}, {"at": 32, "view": "profile"}]
            for actor in listener_art.CAST
        })
        control, picture = (prepare(self.root, p)["picture"] for p in (source, out))
        for actor, offsets in OFFSETS.items():
            head_id, mouth_id = f"{actor}/head", f"{actor}/mouth"
            for first, view in ((0, "profile"), (8, "quarter"), (16, "front")):
                violations = []
                for frame, shape in enumerate(mouths, first):
                    state = cartoon.worlds(picture, frame)
                    head, mouth = state[head_id], state[mouth_id]
                    self.assertEqual(mouth["drawing"], f"{actor}/mouth_{shape}")
                    local = cartoon.mul(cartoon.inverse(head["world"]), mouth["world"])
                    base = cartoon.worlds(control, frame)[mouth_id]
                    baseline = cartoon.mul(cartoon.inverse(head["world"]), base["world"])
                    ox, oy = offsets[view]
                    self.assertAlmostEqual(local[4], baseline[4] + ox, delta=1e-6)
                    self.assertAlmostEqual(local[5], baseline[5] + oy, delta=1e-6)
                    if actor == "juniper" and view != "profile":
                        self.assertEqual(mouth["z"], 5.45)
                        self.assertLess(head["z"], mouth["z"])
                        self.assertLess(mouth["z"], state["juniper/scarf"]["z"])
                    else:
                        self.assertEqual(mouth["z"], base["z"])
                    if view == "profile":
                        continue  # legacy placement, checked unchanged above
                    head_shapes = picture["drawings"][head["drawing"]]["shapes"]
                    nose_fill = {"milo": "#2b1a12", "juniper": "#381d26"}[actor]
                    nx, ny, _, nry = next(s["ellipse"] for s in head_shapes if s["fill"] == nose_fill)
                    left, top, right, bottom = shape_bounds(picture["drawings"][mouth["drawing"]]["shapes"],
                                                            *local[4:])
                    distance = abs((left + right) / 2 - nx)
                    if distance > 3 + 1e-6:
                        violations.append(f"{shape}: centre is {distance:g} units from nose")
                    if shape == "rest" and top < ny + nry - 1e-6:
                        violations.append(f"rest: top {top:g} is above nose bottom {ny + nry:g}")
                    # On the face: its centre lies on a head shape (skull or muzzle), its box inside the drawing's.
                    cx, cy = (left + right) / 2, (top + bottom) / 2
                    if not any(((cx - ex) / erx)**2 + ((cy - ey) / ery)**2 <= 1
                               for ex, ey, erx, ery in (s["ellipse"] for s in head_shapes if "ellipse" in s)):
                        violations.append(f"{shape}: centre ({cx:g}, {cy:g}) is off the face")
                    hl, ht, hr, hb = shape_bounds(head_shapes, 0, 0)
                    if left < hl or right > hr or top < ht or bottom > hb:
                        bbox = ", ".join(f"{v:g}" for v in (left, top, right, bottom))
                        violations.append(f"{shape}: bbox ({bbox}) leaves the head drawing")
                with self.subTest(actor=actor, view=view):
                    self.assertEqual(violations, [])
            self.assertEqual(cartoon.worlds(picture, 32)[mouth_id], cartoon.worlds(control, 32)[mouth_id])

    def test_legacy_picture_is_preserved_with_no_views(self):
        source = self.project([dict(actor="milo", at=0, pose="look_right"),
                               dict(actor="juniper", at=5, drawings={"eyes": "eyes_down"})],
                              refs={"milo": "cast/milo@4", "juniper": "cast/juniper@3"})
        out, report = face.expand(self.root, source, {})
        self.assertEqual(report["actors"], [])
        self.assertEqual(prepare(self.root, source)["picture"], prepare(self.root, out)["picture"])

    def test_turn_preserves_explicit_joint_override_on_pose(self):
        source = self.project([dict(actor="milo", at=0, pose="look_right", joints={"head": {"x": 2}})])
        out, _ = face.expand(self.root, source, {"milo": face.turn(10)})
        control, turned = (prepare(self.root, p)["picture"] for p in (source, out))
        self.assertEqual(cartoon.worlds(turned, 0)["milo/head"]["world"],
                         cartoon.worlds(control, 0)["milo/head"]["world"])
        self.assertEqual(cartoon.worlds(turned, 10)["milo/head"]["drawing"], "milo/head_quarter")

    def test_baked_gaze_and_cheek_contact(self):
        try:
            cartoon_godot.runtime()
        except ValueError as exc:
            self.skipTest(f"pinned Godot unavailable: {exc}")
        source = read(listener_art.LIBRARY.parent / "contact.json")
        source["refs"]["juniper"] = "cast/juniper_listener@1"
        # Establish a visible eye change at the gaze onset, even if the last authored pose looks down.
        source["actions"].extend([
            dict(actor="juniper", at=149, drawings={"eyes": "eyes_front"}),
            dict(actor="juniper", at=150, until=175,
                 gaze=dict(target={"part": "milo.head", "offset": [0, 200]}, lead=2, frames=6)),
        ])
        source["attachments"].extend([
            {"prop": "biscuit_right", "from": "juniper.paw_l", "to": "juniper.cheek", "at": 260},
            {"prop": "biscuit_right", "from": "juniper.cheek", "to": "juniper.paw_l", "at": 270},
        ])
        src, dst = self.folder / "performance.json", self.folder / "baked.json"
        src.write_text(json.dumps(pin(self.root, source)))
        baked = subprocess.run([sys.executable, "-B", "-m", "director.cartoon_perform", "bake",
                                str(self.root), str(src), str(dst)], cwd=REPO, capture_output=True,
                               text=True, timeout=120)
        self.assertEqual(baked.returncode, 0, baked.stderr)
        control = read(dst)
        out, _ = face.expand(self.root, control, {"juniper": [{"at": 154, "view": "quarter"},
                                                           {"at": 174, "view": "profile"}]})
        base = prepare(self.root, control)
        turned = prepare(self.root, out)
        self.assertEqual(base["schedule"], turned["schedule"])
        self.assertEqual(base["sound"], turned["sound"])
        self.assertEqual(base["picture"]["ownership"], turned["picture"]["ownership"])
        for f in range(149, 175):
            with self.subTest(frame=f):
                a, b = (cartoon.worlds(p["picture"], f) for p in (base, turned))
                drawing = "juniper/eyes_front" if f == 149 else "juniper/eyes_down"
                self.assertEqual(a["juniper/eyes"]["drawing"], drawing)
                self.assertEqual(b["juniper/eyes"]["drawing"], drawing + ("_quarter" if 154 <= f < 174 else ""))
                self.assertEqual(a["juniper/head"]["world"], b["juniper/head"]["world"])
        self.refuse("biscuit_right rests on juniper.cheek over [254, 276], but the face is turned at frame 254",
                    {"juniper": [{"at": 254, "view": "quarter"}, {"at": 277, "view": "profile"}]}, control)


class FaceDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_helper()
        missing = [str(VOICES / f"dialogue/{clip}/1.wav") for _, clip, _ in face_demo.LINES
                   if not (VOICES / f"dialogue/{clip}/1.wav").is_file()]
        if missing:
            raise unittest.SkipTest(f"pinned demo WAVs unavailable: {', '.join(missing)}")
        tmp = TemporaryDirectory(prefix="aether-face-demo-")
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name) / "demo"
        face_demo.write(cls.folder, VOICES)
        cls.root = cls.folder / "library"
        cls.projects = {name: read(cls.folder / f"{name}.json")
                        for name in ("control", "turned", "expression", "retimed")}
        cls.prepared = {name: prepare(cls.root, p) for name, p in cls.projects.items()}
        cls.pictures = {name: p["picture"] for name, p in cls.prepared.items()}
        cls.frames = range(cls.pictures["turned"]["clock"]["frames"])
        cls.views = read(cls.folder / "views-turned.json")
        cls.states = {name: [cartoon.worlds(pic, f) for f in cls.frames] for name, pic in cls.pictures.items()}

    def assert_same_timing(self, name):
        base, other = self.prepared["turned"], self.prepared[name]
        for field in ("sound", "schedule"):
            self.assertEqual(base[field], other[field])
        self.assertEqual(base["picture"]["mouth"], other["picture"]["mouth"])
        self.assertEqual(self.projects["turned"]["dialogue"], self.projects[name]["dialogue"])

    def test_turn_isolates_face_layers_and_preserves_dialogue(self):
        self.assert_same_timing("control")
        observed = set()
        for f in self.frames:
            allowed = set()
            for actor, rows in self.views.items():
                if view_at(rows, f) != "profile" or any(row["at"] == f for row in rows):
                    allowed.update(face_layers(actor))
            a, b = (self.states[name][f] for name in ("control", "turned"))
            self.assertEqual(a.keys(), b.keys())
            changed = changes(a, b)
            self.assertLessEqual(changed, allowed, f"frame {f}")
            observed.update(changed)
        self.assertEqual(observed, face_layers("milo") | face_layers("juniper"))

        def clips(name):
            result = []
            for line in prepare(self.root, self.projects[name])["sound"]:
                data = cartoon.CLIPS[line["sha256"]]
                self.assertEqual(hashlib.sha256(data).hexdigest(), line["sha256"])
                with wave.open(io.BytesIO(data), "rb") as clip:
                    self.assertEqual(clip.getnframes(), line["samples"])
                    result.append(clip.readframes(clip.getnframes()))
            return result

        control_pcm = clips("control")
        self.assertEqual(len(control_pcm), len(face_demo.LINES))
        self.assertEqual(control_pcm, clips("turned"))

    def test_speech_and_face_view_are_coherent_on_every_frame(self):
        spans = {d["speaker"]: range(d["at"], d["end"]) for d in self.projects["turned"]["dialogue"]}
        heard = {a: set() for a in spans}
        for f in self.frames:
            control, turned = (self.states[name][f] for name in ("control", "turned"))
            for actor, keys in self.views.items():
                view = view_at(keys, f)
                a, b = (state[f"{actor}/mouth"] for state in (control, turned))
                if f in spans[actor] and view != "profile":
                    heard[actor].add(b["drawing"])
                self.assertEqual(a["drawing"], b["drawing"], (actor, f))
                dx, dy = OFFSETS[actor][view]
                h = control[f"{actor}/head"]["world"]
                self.assertEqual(a["world"][:4], b["world"][:4], (actor, f))
                self.assertAlmostEqual(b["world"][4], a["world"][4] + h[0] * dx + h[2] * dy, delta=1e-6)
                self.assertAlmostEqual(b["world"][5], a["world"][5] + h[1] * dx + h[3] * dy, delta=1e-6)
                for part in FACE_PARTS[:-1]:
                    lid = f"{actor}/{part}"
                    expected = control[lid]["drawing"]
                    if view != "profile":
                        if part.startswith("ear_"):
                            expected = lid
                        expected += f"_{view}"
                    self.assertEqual(turned[lid]["drawing"], expected, (actor, f, part))
        for actor, drawings in heard.items():
            self.assertGreater(len(drawings & {f"{actor}/mouth_{s}" for s in "abcdef"}), 1)

    def test_seeks_and_truncated_schedule(self):
        picture = self.pictures["turned"]
        sequential = [cartoon.evaluate(picture, f) for f in self.frames]
        shuffled = list(self.frames)
        random.Random(1704).shuffle(shuffled)
        for order in (reversed(self.frames), shuffled):
            for f in order:
                self.assertEqual(cartoon.evaluate(picture, f), sequential[f], f"seek to {f}")
        # Each seek starts with a new picture and visits no earlier frames.
        for f in shuffled:
            fresh = prepare(self.root, self.projects["turned"])["picture"]
            self.assertEqual(cartoon.evaluate(fresh, f), sequential[f], f"fresh seek to {f}")

        for cutoff in (18, 48, 104, 132):
            with self.subTest(cutoff=cutoff):
                prefix = {actor: [row for row in keys if row["at"] < cutoff] for actor, keys in self.views.items()}
                short, _ = face.expand(self.root, self.projects["control"],
                                       {actor: rows for actor, rows in prefix.items() if rows})
                truncated = prepare(self.root, short)["picture"]
                for f in range(cutoff):
                    self.assertEqual(cartoon.evaluate(truncated, f), sequential[f], f"seek to {f}")
                self.assertNotEqual(cartoon.evaluate(truncated, cutoff), sequential[cutoff])

    def test_expression_edit_changes_only_milos_eye_drawing(self):
        self.assert_same_timing("expression")
        self.assertEqual(self.views, read(self.folder / "views-expression.json"))
        base_report = read(self.folder / "report-turned.json")
        edit_report = read(self.folder / "report-expression.json")
        self.assertEqual([a["views"] for a in base_report["actors"]], [a["views"] for a in edit_report["actors"]])
        drawings, unexpected = [], {}
        for f in self.frames:
            a, b = (self.states[name][f] for name in ("turned", "expression"))
            for lid in sorted(changes(a, b)):
                if lid != "milo/eyes" or {**a[lid], "drawing": b[lid]["drawing"]} != b[lid]:
                    unexpected.setdefault(lid, []).append(f)
            if a["milo/eyes"]["drawing"] != b["milo/eyes"]["drawing"]:
                drawings.append(f)
                self.assertEqual(b["milo/eyes"]["drawing"], "milo/eyes_wide_quarter")
        self.assertEqual(drawings, list(range(104, 110)))
        self.assertEqual({lid: (min(fs), max(fs)) for lid, fs in unexpected.items()}, {})

    def test_retiming_isolated_to_junipers_shifted_turn(self):
        self.assert_same_timing("retimed")
        old, new = self.views, read(self.folder / "views-retimed.json")
        self.assertEqual(face_demo.SHIFT, 6)
        self.assertEqual(new["milo"], old["milo"])
        self.assertEqual(new["juniper"][:2], old["juniper"][:2])
        self.assertEqual(new["juniper"][2:], [dict(row, at=row["at"] + face_demo.SHIFT)
                                              for row in old["juniper"][2:]])
        lo = min(v["juniper"][2]["at"] for v in (old, new))
        hi = max(v["juniper"][-1]["at"] for v in (old, new))
        changed_frames = set()
        for f in self.frames:
            a, b = (self.states[name][f] for name in ("turned", "retimed"))
            changed = changes(a, b)
            if changed:
                self.assertLessEqual(changed, face_layers("juniper"), f"frame {f}")
                changed_frames.add(f)
        self.assertTrue(changed_frames <= set(range(lo, hi + 1)))
        self.assertEqual(changed_frames, {f for f in self.frames
                                         if view_at(old["juniper"], f) != view_at(new["juniper"], f)})

    def test_demo_json_and_reports_are_byte_deterministic(self):
        with TemporaryDirectory(prefix="aether-face-repeat-") as tmp:
            other = Path(tmp) / "demo"
            face_demo.write(other, VOICES)
            names = {p.name for p in self.folder.glob("*.json")}
            self.assertIn("report-turned.json", names)
            self.assertEqual(names, {p.name for p in other.glob("*.json")})
            for name in sorted(names):
                with self.subTest(name=name):
                    self.assertEqual((self.folder / name).read_bytes(), (other / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
