"""Data regressions for Quite calmly, including a pinned no-draw Godot bake."""

import copy
import os
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from director import cartoon, cartoon_art, cartoon_face, cartoon_godot
from examples.biscuit import short_check as short


VOICES = Path(os.environ.get("AETHER_VOICES", short.HERE / "library")).expanduser()
TURNED = ("_quarter", "_front")
FACE_PARTS = ("head", "eyes", "brow", "ear_l", "ear_r", "mouth")


def view_drawings(project, actor=None, since=0):
    cues = project["cues"]
    names = set()
    for action in project["actions"]:
        if actor is not None and action["actor"] != actor:
            continue
        if "after" in action:
            frame = cues[action["after"]] + action["offset_frames"]
        else:
            frame = cues.get(action["at"], action["at"])
        if frame >= since:
            names.update(name for name in action.get("drawings", {}).values() if name)
    # eyes_front is the profile expression for looking forward.
    return {name for name in names if name != "eyes_front" and name.endswith(TURNED)}


class ShortSourceTests(unittest.TestCase):
    def test_six_film_shots_tile_the_source_clock_and_reset_camera(self):
        self.assertEqual(len(short.SHOTS), 6)
        self.assertEqual(len({name for name, _, _ in short.SHOTS}), 6)
        self.assertEqual(short.FRAMES, 720)
        self.assertEqual([frame for _, first, end in short.SHOTS for frame in range(first, end)],
                         list(range(720)))
        for name, first, end in short.SHOTS:
            self.assertLess(first, end, name)

        film = short.film()
        self.assertEqual(film["sequence"], 1)
        self.assertEqual(len(film["clips"]), 6)
        for index, (clip, (name, first, end)) in enumerate(zip(film["clips"], short.SHOTS)):
            with self.subTest(shot=name):
                expected = dict(id=name, project="short.json", first=first, end=end)
                if index:
                    expected.update(transition=dict(kind="cut", frames=0, audio="incoming"),
                                    continuity=dict(camera="reset", subjects={}))
                self.assertEqual(clip, expected)

    def test_edit_shifts_only_milos_look_paw_keys(self):
        views = short.read(short.HERE / "short_views.json")
        views["juniper"].append(dict(after="look_paw", offset_frames=16, view="quarter"))
        views["milo"].append(dict(after="button", offset_frames=1, view="quarter"))
        original = copy.deepcopy(views)
        edited = short.edited(views)
        self.assertEqual(views, original)
        self.assertEqual(short.EDIT_SHIFT, 6)
        shifted = [key for key in original["milo"] if key.get("after") == "look_paw"]
        self.assertTrue(shifted)
        expected = dict(original, milo=[
            dict(key, offset_frames=key["offset_frames"] + short.EDIT_SHIFT)
            if key.get("after") == "look_paw" else key for key in original["milo"]
        ])
        self.assertEqual(edited, expected)


class ShortBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not cartoon_art.HELPER.is_file():
            raise unittest.SkipTest(f"SVG import helper unavailable: {cartoon_art.HELPER}")
        missing = [clip for clip in short.LINES if not (VOICES / "dialogue" / clip / "1.wav").is_file()]
        if missing:
            raise unittest.SkipTest(f"pinned short WAVs unavailable in {VOICES}: {', '.join(missing)}")
        try:
            cartoon_godot.runtime()
        except ValueError as exc:
            raise unittest.SkipTest(f"pinned Godot unavailable: {exc}") from exc

        temp = TemporaryDirectory(prefix="aether-cartoon-short-")
        cls.addClassCleanup(temp.cleanup)
        folder = Path(temp.name)
        cls.library = short.build_library(folder / "library", VOICES)
        cls.out = folder / "build"
        short.build(cls.library, cls.out)
        cls.projects = {name: short.read(cls.out / name / "short.json") for name in short.FILMS}
        cls.control = cls.projects["control"]
        cls.directed = cls.projects["directed"]
        canvas = cls.directed["canvas"]
        cls.picture = cartoon.prepare(cls.library, cls.directed, canvas["width"], canvas["height"])["picture"]
        cls.predicted = short.read(cls.out / "predicted.json")

    def test_control_and_directed_share_timing_sound_and_attachments(self):
        for field in ("fps", "sample_rate", "duration_s", "dialogue", "sounds", "mouth_overrides", "attachments"):
            with self.subTest(field=field):
                self.assertEqual(self.control[field], self.directed[field])
        self.assertEqual(self.directed["duration_s"], 30)

    def test_control_stays_static_and_in_profile(self):
        self.assertEqual(len(self.control["camera"]), 1)
        self.assertEqual(self.control["camera"][0]["at"], 0)
        self.assertEqual(view_drawings(self.control), set())

    def test_directed_uses_turned_drawings(self):
        self.assertTrue({"head_quarter", "head_front"} <= view_drawings(self.directed, actor="milo"))
        self.assertIn("head_quarter", view_drawings(self.directed, actor="juniper"))

    def test_predicted_edit_is_confined_to_the_empty_paw_shot(self):
        changed = self.predicted["edit_vs_directed"]
        self.assertTrue(changed)
        self.assertLessEqual(set(changed), set(range(456, 576)))

    def test_bite_piece_is_inside_the_head(self):
        bites = self.predicted["bites"]
        self.assertEqual(set(bites), {"muffin_right_bite_1@414"})
        self.assertGreater(bites["muffin_right_bite_1@414"], 0)

    def test_camera_report_has_no_jump_cuts(self):
        cuts = self.predicted["camera"]["cuts"]
        self.assertEqual([cut["frame"] for cut in cuts], [120, 240, 372, 456, 576])
        self.assertEqual([cut["frame"] for cut in cuts if cut["jump"]], [])

    def test_fresh_differs_only_in_title(self):
        fresh = self.projects["fresh"]
        self.assertNotEqual(fresh["title"], self.directed["title"])
        self.assertEqual(dict(fresh, title=self.directed["title"]), self.directed)

    def test_muffin_and_bite_ownership_at_every_frame(self):
        for frame in range(720):
            owners = cartoon.evaluate(self.picture, frame)["owners"]
            if frame < 198:
                socket = "room.stand_top"
            elif frame < 392:
                socket = "milo.paw_l"
            else:
                socket = "juniper.paw_l"
            expected = dict.fromkeys(short.MUFFIN, socket)
            if frame >= 414:
                expected["muffin_right_bite_1"] = "juniper.cheek"
            self.assertEqual(owners, expected, f"frame {frame}")
            if 392 <= frame < 540:
                self.assertNotIn("milo.paw_l", owners.values(), f"frame {frame}")

    def test_juniper_remains_in_profile_from_the_bite_guard_onward(self):
        self.assertEqual(view_drawings(self.directed, actor="juniper", since=408), set())
        face_ids = {f"juniper/{part}" for part in FACE_PARTS}
        for frame in range(408, 720):
            for layer in cartoon.evaluate(self.picture, frame)["layers"]:
                drawing = layer["drawing"]
                if layer["id"] in face_ids and drawing and drawing != "juniper/eyes_front":
                    self.assertFalse(drawing.endswith(TURNED), f"frame {frame}: {drawing}")

    def test_milo_mouth_position_keys_match_only_the_view_transitions(self):
        views = short.read(short.HERE / "short_views.json")["milo"]
        offsets = {"profile": (0, 0), "quarter": (-11, -5), "front": (-26, -5)}
        expected = {"x": [], "y": []}
        previous = offsets["profile"]
        for key in views:
            frame = key.get("at")
            if frame is None:
                frame = self.directed["cues"][key["after"]] + key["offset_frames"]
            offset = offsets[key["view"]]
            for channel, before, after in zip(expected, previous, offset):
                if before != after:
                    expected[channel].append([frame, 1, after])
            previous = offset
        tracks = self.picture["tracks"]["milo/mouth"]
        self.assertEqual({channel: tracks.get(channel, []) for channel in expected}, expected)

    def test_directed_captions_match_committed_bytes(self):
        rows = short.cues_of(self.directed, self.library)
        for ext, body in zip(("srt", "vtt"), short.caption_files(rows)):
            with self.subTest(ext=ext):
                self.assertEqual(body.encode("utf-8"), (short.HERE / f"short.{ext}").read_bytes())

    def test_forward_reverse_and_shuffled_seeks_across_empty_paw_cut(self):
        frames = range(440, 470)
        forward = {frame: cartoon.evaluate(self.picture, frame) for frame in frames}
        shuffled = list(frames)
        random.Random(14).shuffle(shuffled)
        for order in (reversed(frames), shuffled):
            for frame in order:
                self.assertEqual(cartoon.evaluate(self.picture, frame), forward[frame], f"frame {frame}")

    def test_face_expansion_refuses_a_quarter_view_within_six_frames_of_bite(self):
        # The turn is over before frame 414, but is inside the pre-contact guard.
        views = {"juniper": [{"at": 410, "view": "quarter"}, {"at": 411, "view": "profile"}]}
        with self.assertRaisesRegex(ValueError, r"muffin_right_bite_1 rests on juniper\.cheek.*turned at frame 410"):
            cartoon_face.expand(self.library, self.control, views)

    def test_rebuild_reproduces_directed_project_bytes(self):
        again = self.out.parent / "repeat"
        short.build(self.library, again)
        relative = Path("directed/short.json")
        self.assertEqual((again / relative).read_bytes(), (self.out / relative).read_bytes())


if __name__ == "__main__":
    unittest.main()
