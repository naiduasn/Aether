"""Data-only checks for the Paper Boat 1.5C handoff."""

from collections import Counter
from hashlib import sha256
import unittest

from examples.paper_boat.boards import build


class BoardsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.story = build.read(build.STORY)
        cls.source = build.read(build.HERE / "board.json")
        cls.art = build.read(build.HERE.parent / "art" / "manifest.json")
        cls.board = build.Board(cls.story, cls.source)
        cls.shots = {shot["id"]: shot for shot in cls.board.shots}
        cls.digest = sha256(build.STORY.read_bytes()).hexdigest()
        cls.plan = build.shot_plan(cls.board, cls.digest)

    def test_board_has_no_validation_errors(self):
        self.assertEqual(self.board.problems, [])

    def test_all_cuts_follow_the_story_clock(self):
        self.assertEqual(len(self.story["shots"]), 32)
        self.assertEqual(set(self.shots), set(self.source["shots"]))
        self.assertEqual(
            (self.plan["film_id"], self.plan["fps"], self.plan["frames"], self.plan["story_sha256"]),
            ("paper_boat", 24, 7200, self.digest),
        )
        sequence = build.film(self.board)
        self.assertEqual(len(sequence["clips"]), 32)
        self.assertEqual(len(self.plan["shots"]), 32)
        self.assertEqual(
            Counter(shot["stage"] for shot in self.plan["shots"]),
            {"porch": 8, "pond": 19, "porch_evening": 5},
        )
        previous_end = 0
        for index, (story, shot, clip) in enumerate(zip(
            self.story["shots"], self.plan["shots"], sequence["clips"],
        )):
            with self.subTest(shot=story["id"]):
                self.assertEqual(story["start"], previous_end)
                self.assertGreater(story["end"], story["start"])
                for key in ("id", "start", "end", "set", "action"):
                    self.assertEqual(shot[key], story[key])
                stage = story["set"]
                if story["id"] == "title":
                    stage = "pond"
                elif story["start"] >= self.story["cues"]["evening_open"]:
                    stage = "porch_evening"
                self.assertEqual(shot["stage"], stage)
                self.assertEqual(shot["transition_in"], "cut")
                for key in ("size", "angle", "staging", "silent_read"):
                    self.assertTrue(shot[key].strip())
                self.assertEqual(
                    (clip["id"], clip["project"], clip["first"], clip["end"]),
                    (story["id"], f"animatic_{stage}.json", story["start"], story["end"]),
                )
                if index:
                    self.assertEqual(clip["transition"], {"kind": "cut", "frames": 0, "audio": "incoming"})
                    self.assertEqual(clip["continuity"], {"camera": "reset", "subjects": {}})
                else:
                    self.assertNotIn("transition", clip)
                    self.assertNotIn("continuity", clip)
                previous_end = story["end"]
        self.assertEqual(previous_end, 7200)

    def test_blocking_and_prop_marks_keep_absolute_time(self):
        for shot in self.plan["shots"]:
            start, end = shot["start"], shot["end"]
            for resolved, authored in (("blocking", "cast"), ("props", "props")):
                tracks = self.source["shots"][shot["id"]].get(authored, {})
                self.assertEqual(set(shot[resolved]), set(tracks))
                for name, marks in shot[resolved].items():
                    with self.subTest(shot=shot["id"], track=name):
                        self.assertEqual(len(marks), len(tracks[name]))
                        self.assertEqual([m["frame"] for m in marks], sorted(m["frame"] for m in marks))
                        for raw, mark in zip(tracks[name], marks):
                            if "cue" in raw:
                                expected = self.story["cues"][raw["cue"]] + raw.get("offset", 0)
                            else:
                                expected = start + round(raw.get("t", 0) * (end - start))
                            self.assertEqual(mark["frame"], min(expected, end - 2))
                            self.assertGreaterEqual(mark["frame"], start)
                            self.assertEqual(
                                {key: value for key, value in mark.items() if key != "frame"},
                                {key: value for key, value in raw.items() if key not in {"t", "cue", "offset"}},
                            )

    def test_animatic_refs_and_board_marks_match_merged_art(self):
        self.assertEqual(
            [self.plan["canvas"]["width"], self.plan["canvas"]["height"]],
            self.art["stage"]["canvas"],
        )
        for name, art in self.art["sets"].items():
            with self.subTest(stage=name):
                project = build.animatic(self.board, name, False)
                self.assertEqual(set(project["refs"]), {"room", *self.story["cast"]})
                self.assertEqual(project["refs"]["room"], art["ref"])
                for actor, spec in self.art["cast"].items():
                    self.assertEqual(self.story["cast"][actor]["ref"], spec["contract_ref"])
                    self.assertIn(project["refs"][actor], {spec["contract_ref"], spec["ref"]})
                self.assertEqual(self.source["sets"][name]["floor_y"], self.art["stage"]["feet_line"])
                self.assertEqual((project["duration_s"], project["fps"], project["sample_rate"]), (300, 24, 48000))
                self.assertEqual(project["time_unit"], "source_frame")
                self.assertEqual(project["cues"], self.story["cues"])
                self.assertEqual(project["props"], {})
                self.assertEqual(project["attachments"], [])
                owned = [shot for shot in self.board.shots if shot["stage"] == name]
                self.assertEqual(project["camera"][0]["at"], 0)
                self.assertEqual(
                    [key for key in project["camera"] if key["at"]],
                    [{"at": shot["start"], "center": shot["camera"][0]["center"], "zoom": shot["camera"][0]["zoom"]}
                     for shot in owned if shot["start"]],
                )
                for shot in owned:
                    if not shot["start"]:
                        continue
                    for actor in self.story["cast"]:
                        marks = shot["cast"].get(actor)
                        x = marks[0]["x"] if marks else build.OFFSTAGE
                        y = marks[0]["y"] if marks else self.art["stage"]["feet_line"]
                        opening = [
                            action["joints"]["root"] for action in project["actions"]
                            if action["actor"] == actor and action["at"] == shot["start"]
                        ]
                        self.assertEqual(opening, [{"x": x, "y": y}], (shot["id"], actor))
        for prop, spec in self.story["props"].items():
            self.assertEqual(spec["ref"], self.art["props"][prop]["ref"])
        for shot_id, kind, name, index, stage, group, anchor in (
            ("porch_morning", "cast", "juniper", 0, "porch", "marks", "juniper_table"),
            ("porch_morning", "props", "paper_boat", 0, "porch", "sockets", "table_top"),
            ("pond_morning", "cast", "milo", -1, "pond", "marks", "milo_stone"),
            ("pond_morning", "cast", "juniper", -1, "pond", "marks", "juniper_bank"),
            ("launch_one", "props", "galleon", 1, "pond", "sockets", "water"),
            ("gentle_launch", "props", "paper_boat", -1, "pond", "sockets", "water"),
            ("porch_evening", "props", "paper_boat", -1, "porch_evening", "sockets", "table_top"),
        ):
            with self.subTest(shot=shot_id, anchor=anchor):
                mark = self.shots[shot_id][kind][name][index]
                self.assertEqual([mark["x"], mark["y"]], self.art["sets"][stage][group][anchor])

    def test_rescue_beat_preserves_cue_and_revised_paw_ownership(self):
        cue = self.story["cues"]["tail_grab"]
        self.assertEqual(cue, 3120)
        contacts = self.story["contacts"]
        touch = next(contact for contact in contacts if contact["id"] == "tail_grab")
        self.assertEqual(touch, {
            "id": "tail_grab", "frame": cue, "kind": "touch",
            "from": "juniper.paw_r", "to": "milo.paw_l",
        })
        boat_moves = [contact for contact in contacts if contact.get("prop") == "paper_boat"]
        self.assertEqual([contact for contact in boat_moves if contact["frame"] <= cue][-1]["to"], "juniper.paw_l")
        self.assertEqual(self.art["cast"]["juniper"]["ref"], "cast/juniper_pb@1")
        self.assertIn("paw_r", self.art["cast"]["juniper"]["sockets"])
        self.assertIn("paw_l", self.art["cast"]["milo"]["sockets"])
        shot = self.shots["wobble"]
        catch = next(mark for mark in shot["cast"]["juniper"] if mark["frame"] == cue)
        for name, text in (("staging", shot["staging"]), ("catch mark", catch.get("note", ""))):
            with self.subTest(field=name):
                self.assertNotRegex(text, r"\b(?:his|Milo.s) tail\b")
                self.assertRegex(text, r"\bpaw\b")
        with self.subTest(field="boat blocking"):
            self.assertIn("paper_boat", shot["props"])

    def test_performance_handoffs_keep_the_story_contact_clock(self):
        contacts = {contact["id"]: contact for contact in self.story["contacts"]}
        shots = {shot["id"]: shot for shot in self.plan["shots"]}
        for shot_id, contact_id, prop, giver, taker in (
            ("grandma_boat", "boat_pickup", "paper_boat", "room.table_top", "juniper.paw_l"),
            ("for_sailing", "handoff", "paper_boat", "juniper.paw_l", "milo.paw_l"),
            ("gentle_launch", "gentle_launch", "paper_boat", "milo.paw_l", "room.water"),
            ("boat_returns", "return_handoff", "paper_boat", "milo.paw_l", "juniper.paw_l"),
            ("porch_evening", "boat_down", "paper_boat", "juniper.paw_l", "room.table_top"),
            ("two_boats", "small_boat_down", "small_boat", "milo.paw_l", "room.table_top"),
        ):
            with self.subTest(contact=contact_id):
                contact = contacts[contact_id]
                self.assertEqual(
                    (contact["kind"], contact["prop"], contact["from"], contact["to"]),
                    ("prop", prop, giver, taker),
                )
                self.assertIn(contact["frame"], [mark["frame"] for mark in shots[shot_id]["props"][prop]])

    def test_camera_keys_convert_between_shot_and_film_frames(self):
        for stage in self.art["sets"]:
            for framed, mode in ((False, "camera_drawn"), (True, "camera")):
                plan = build.camera_plan(self.board, stage, framed)
                self.assertEqual(plan["bounds"], [0, 0, 960, 540])
                self.assertEqual(len(plan["shots"]), 32)
                for shot, resolved, camera in zip(self.plan["shots"], self.board.shots, plan["shots"]):
                    with self.subTest(stage=stage, mode=mode, shot=shot["id"]):
                        opening = {"name": shot["id"], "at": shot["start"]}
                        if shot["stage"] != stage:
                            self.assertEqual(camera, dict(opening, keep=True))
                            continue
                        self.assertEqual({key: camera[key] for key in opening}, opening)
                        self.assertEqual(len(camera["keys"]), len(resolved["camera"]))
                        previous_land = shot["start"] - 1
                        for index, (absolute, relative, source) in enumerate(zip(
                            camera["keys"], shot[mode], resolved["camera"],
                        )):
                            self.assertGreater(source["start"], previous_land)
                            self.assertLess(source["land"], shot["end"])
                            if index:
                                self.assertEqual(relative["at"], source["start"] - shot["start"])
                                self.assertEqual(absolute, dict(relative, at=source["start"]))
                                self.assertEqual(relative["ease"], source["land"] - source["start"])
                            else:
                                self.assertEqual(source["start"], shot["start"])
                                self.assertNotIn("at", relative)
                                self.assertEqual(absolute, relative)
                            if framed and "frame" in source:
                                self.assertEqual(relative["frame"], source["frame"])
                                self.assertNotIn("center", relative)
                            else:
                                self.assertEqual((relative["center"], relative["zoom"]), (source["center"], source["zoom"]))
                            previous_land = source["land"]

    def test_drawn_keys_keep_headroom_for_standing_rigs(self):
        for shot in self.board.shots:
            if not shot["cast"]:
                continue
            for key in shot["camera"]:
                with self.subTest(shot=shot["id"], frame=key["start"]):
                    top = key["center"][1] - 270 / key["zoom"]
                    self.assertLessEqual(top, 252)  # Tallest ear is at y=261.

    def test_prop_pass_moves_boat_and_swaps_gift_on_cue(self):
        pond = build.animatic(self.board, "pond", False, props=True)
        self.assertEqual(pond["props"]["paper_boat"], "block_paper_boat.hold")
        turn = self.shots["breeze_turns"]
        keys = [a for a in pond["actions"] if a["actor"] == "block_paper_boat"
                and turn["start"] <= a["at"] < turn["end"]]
        self.assertEqual([a["joints"]["root"]["x"] for a in keys], [790, 790, 600])
        self.assertTrue(all(a["joints"]["root"]["z"] < -2 for a in keys))
        evening = build.animatic(self.board, "porch_evening", False, props=True)
        switch = {a["actor"]: a["joints"]["root"]["x"] for a in evening["actions"]
                  if a["at"] == self.story["cues"]["tip_over"]}
        self.assertEqual(switch["block_small_boat"], build.OFFSTAGE)
        self.assertEqual(switch["block_small_boat_tipped"], 494)
        self.assertFalse(self.shots["credits"]["cast"])

    def test_dialogue_rows_and_caption_clocks(self):
        lines = [line for shot in self.board.shots for line in shot["lines"]]
        self.assertEqual(len(lines), 18)
        self.assertEqual(
            [{key: value for key, value in line.items() if key != "on_screen"} for line in lines],
            self.story["lines"],
        )
        for stage in self.art["sets"]:
            project = build.animatic(self.board, stage, True)
            expected = []
            for shot in self.plan["shots"]:
                if shot["stage"] != stage:
                    continue
                for line in shot["lines"]:
                    self.assertGreaterEqual(line["start"], shot["start"])
                    self.assertLessEqual(line["end"], shot["end"])
                    self.assertIs(line["on_screen"], line["speaker"] in shot["blocking"])
                    self.assertEqual(project["refs"][line["id"]], f"dialogue/{line['id']}@1")
                    expected.append({"speaker": line["speaker"], "clip": line["id"],
                                     "at": line["start"], "end": line["end"]})
            self.assertEqual(project["dialogue"], expected)
        for source, label in (
            (lines, lambda line: f"{line['speaker'].upper()}: {line['text']}"),
            (self.board.shots, lambda shot: f"{shot['id']} · {shot['size']} · {shot['action']}"),
        ):
            rows = [(row["start"], row["end"], label(row)) for row in source]
            captions = build.srt(rows, 24).strip().split("\n\n")
            self.assertEqual(len(captions), len(rows))
            for index, ((start, end, text), caption) in enumerate(zip(rows, captions), 1):
                number, timing, actual = caption.splitlines()
                self.assertEqual((number, actual), (str(index), text))
                for frame, code in zip((start, end), timing.split(" --> ")):
                    hours, minutes, seconds, millis = map(int, code.replace(",", ":").split(":"))
                    self.assertEqual(((hours * 60 + minutes) * 60 + seconds) * 1000 + millis,
                                     frame * 1000 // 24)

    def test_animatic_includes_required_director_tracks(self):
        for stage in self.art["sets"]:
            for dialogue in (False, True):
                with self.subTest(stage=stage, dialogue=dialogue):
                    project = build.animatic(self.board, stage, dialogue)
                    required = {"sounds": []}
                    if not dialogue:
                        required["dialogue"] = []
                    self.assertEqual({key: project.get(key) for key in required}, required)


if __name__ == "__main__":
    unittest.main()
