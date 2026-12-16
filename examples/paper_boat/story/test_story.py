"""Data-only checks for The Paper Boat's screenplay and timeline."""

from copy import deepcopy
import json
from pathlib import Path
import re
import unittest


STORY = Path(__file__).resolve().parent
SNAKE_CASE = r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*"
LINE_IDS = """
    milo_look_what juniper_very_big milo_its_a_ship milo_race_you
    juniper_grandma_folded milo_be_careful milo_launch_one milo_launch_two
    milo_best_boat juniper_you_launch milo_grandmas juniper_for_sailing
    milo_it_floats juniper_go_on milo_thank_you milo_smaller_one
    juniper_perfect juniper_tomorrow
""".split()

# The screenplay names shots, while cues name particular beats within them.
CUES_BY_SHOT = {
    "title": "title_in",
    "porch_morning": "porch_open",
    "milo_bursts_in": "milo_enters",
    "galleon_reveal": "mast_droop",
    "grandma_boat": "boat_pickup",
    "careful_promise": "promise_nod",
    "galleon_stuck": "mast_snag",
    "pond_morning": "pond_open",
    "launch_one": "launch_one",
    "sink_one": "sink_one glug",
    "launch_two": "retrieve launch_two sink_two",
    "wobble": "wobble tail_grab",
    "soggy_lump": "fish_out galleon_drop",
    "best_boat": "slump",
    "the_choice": "choice",
    "offer": "offer",
    "for_sailing": "handoff",
    "gentle_launch": "gentle_launch",
    "it_floats": "floats",
    "sailing_away": "cheer",
    "toward_reeds": "drift_worry",
    "breeze_turns": "breeze_turn",
    "boat_returns": "return_bank return_handoff",
    "porch_evening": "evening_open boat_down",
    "small_boat": "gift",
    "two_boats": "boats_set",
    "tip_over": "tip_over laugh",
    "credits": "credits_in black",
}

# Each contact agrees with a screenplay beat even when its ID differs from the cue.
CONTACT_CUES = {
    "boat_pickup": "boat_pickup",
    "galleon_launch_one": "launch_one",
    "galleon_retrieve": "retrieve",
    "galleon_launch_two": "launch_two",
    "tail_grab": "tail_grab",
    "galleon_fish_out": "fish_out",
    "galleon_drop": "galleon_drop",
    "handoff": "handoff",
    "gentle_launch": "gentle_launch",
    "return_lift": "return_bank",
    "return_handoff": "return_handoff",
    "boat_down": "boat_down",
    "small_boat_down": "boats_set",
}

OPENING_CUES = {"title_in", "porch_open", "pond_open", "choice", "evening_open", "credits_in"}

MILO = "milo.paw_l"
JUNIPER = "juniper.paw_l"
TABLE = "room.table_top"
WATER = "room.water"
BANK = "room.bank"

# Starting owners come from the screenplay and README. The soggy asset starts
# hidden at WATER. Visibility swaps themselves have no structured story fields.
INITIAL_OWNERS = {
    "paper_boat": TABLE,
    "galleon": MILO,
    "galleon_soggy": WATER,
    "small_boat": MILO,
}


class StoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.story = json.loads((STORY / "story.json").read_text(encoding="utf-8"))
        screenplay = (STORY / "story.md").read_text(encoding="utf-8")
        cls.screenplay = screenplay.split("## Screenplay\n", 1)[1]
        headers = list(re.finditer(
            r"^(?:\*\*(?P<card>TITLE|CREDITS) — |"
            r"\x60(?P<shot>[a-z0-9_]+)\x60 )(?P<start>\d+)–(?P<end>\d+)",
            cls.screenplay,
            re.MULTILINE,
        ))
        cls.script_shots = [
            (
                header["shot"] or header["card"].lower(),
                int(header["start"]),
                int(header["end"]),
                cls.screenplay[
                    header.end():headers[index + 1].start()
                    if index + 1 < len(headers) else len(cls.screenplay)
                ],
            )
            for index, header in enumerate(headers)
        ]
        cls.shots = {shot["id"]: shot for shot in cls.story["shots"]}

    def assert_ids(self, ids):
        ids = list(ids)
        self.assertEqual(len(ids), len(set(ids)), ids)
        for item_id in ids:
            self.assertRegex(item_id, rf"^{SNAKE_CASE}$")

    def assert_ranges(self, rows, start, end, *, contiguous=False):
        previous_end = start
        self.assert_ids(row["id"] for row in rows)
        for row in rows:
            begin, stop = row["start"], row["end"]
            self.assertIs(type(begin), int, row)
            self.assertIs(type(stop), int, row)
            if contiguous:
                self.assertEqual(begin, previous_end, f"{row['id']} breaks shot continuity")
            else:
                self.assertGreaterEqual(begin, previous_end, f"{row['id']} overlaps")
            self.assertLess(begin, stop, row)
            self.assertLessEqual(stop, end, row)
            previous_end = stop
        if contiguous:
            self.assertEqual(previous_end, end)

    def test_clock(self):
        self.assertEqual(self.story["film_id"], "paper_boat")
        for key, value in {
            "fps": 24, "frames": 7200, "sample_rate": 48000,
            "samples_per_frame": 2000, "width": 1920, "height": 1080, "channels": 2,
        }.items():
            with self.subTest(field=key):
                self.assertIs(type(self.story[key]), int)
                self.assertEqual(self.story[key], value)
        self.assertEqual(self.story["frames"], 300 * self.story["fps"])
        self.assertEqual(self.story["samples_per_frame"] * self.story["fps"],
                         self.story["sample_rate"])

    def test_contiguous_shots_match_screenplay(self):
        shots = self.story["shots"]
        self.assertEqual(len(shots), 32)
        self.assert_ranges(shots, 0, self.story["frames"], contiguous=True)
        self.assertEqual(
            [(shot["id"], shot["start"], shot["end"]) for shot in shots],
            [(shot_id, start, end) for shot_id, start, end, _ in self.script_shots],
        )
        for shot in shots:
            self.assertTrue(shot["action"].strip(), shot["id"])
        choice = self.shots["the_choice"]
        self.assertEqual(choice["end"] - choice["start"], 12 * self.story["fps"])

    def test_sets_follow_the_act_boundaries(self):
        sets = self.story["sets"]
        self.assertEqual({key: value["ref"] for key, value in sets.items()}, {
            "card": None, "porch": "sets/paper_porch@1", "pond": "sets/paper_pond@1",
        })
        self.assertEqual(sets["porch"]["evening_ref"], "sets/paper_porch_evening@1")
        acts = [
            ("card", 0, 240), ("porch", 240, 1920), ("pond", 1920, 5760),
            ("porch", 5760, 6720), ("card", 6720, 7200),
        ]
        for shot in self.story["shots"]:
            with self.subTest(shot=shot["id"]):
                self.assertIn(shot["set"], sets)
                self.assertIn(
                    shot["set"],
                    [name for name, start, end in acts if start <= shot["start"] < shot["end"] <= end],
                )
        self.assertEqual(self.shots["porch_evening"]["start"], 5760)
        self.assertEqual(self.story["cues"]["evening_open"], self.shots["porch_evening"]["start"])

    def assert_dialogue(self, lines):
        self.assert_ranges(lines, 0, self.story["frames"])
        for line in lines:
            self.assertIn(line["speaker"], self.story["cast"], line)
            self.assertTrue(line["id"].startswith(line["speaker"] + "_"), line)
            containing_shots = [
                shot["id"] for shot in self.story["shots"]
                if shot["start"] <= line["start"] < line["end"] <= shot["end"]
            ]
            self.assertEqual(len(containing_shots), 1, f"{line['id']} must fit inside one shot")
            self.assertNotIn(containing_shots[0], {"title", "credits", "the_choice"}, line)
            self.assert_speech_budget(line)

    def assert_speech_budget(self, line):
        # The PR's 2.5 words/s planning rate. Contractions count as one word.
        words = re.findall(r"[^\W_]+(?:['’][^\W_]+)*", line["text"])
        frames = line["end"] - line["start"]
        self.assertTrue(words, line["id"])
        self.assertLessEqual(
            2 * len(words) * self.story["fps"], 5 * frames,
            f"{line['id']} exceeds 2.5 words/s ({len(words)} words in {frames} frames)",
        )

    def test_dialogue_ids_timing_and_budget(self):
        self.assertEqual([line["id"] for line in self.story["lines"]], LINE_IDS)
        self.assert_dialogue(self.story["lines"])

    def test_dialogue_matches_each_screenplay_shot(self):
        for shot_id, start, end, body in self.script_shots:
            with self.subTest(shot=shot_id):
                script_lines = [
                    (speaker.lower(), int(begin), int(stop), text)
                    for speaker, begin, stop, text in re.findall(
                        r"^> ([A-Z]+) \((\d+)–(\d+)\): (.+)$", body, re.MULTILINE
                    )
                ]
                json_lines = [
                    (line["speaker"], line["start"], line["end"], line["text"])
                    for line in self.story["lines"] if start <= line["start"] < end
                ]
                self.assertEqual(json_lines, script_lines)

    def test_dialogue_controls_reject_cut_crossing_and_over_budget(self):
        line = self.story["lines"][0]
        crossing = dict(line, start=620, end=692)
        with self.assertRaisesRegex(AssertionError, "must fit inside one shot"):
            self.assert_dialogue([crossing])
        rushed = dict(line, end=line["start"] + self.story["fps"])
        with self.assertRaisesRegex(AssertionError, "exceeds 2.5 words/s"):
            self.assert_speech_budget(rushed)

    def test_cues_match_screenplay_beats(self):
        cues = self.story["cues"]
        self.assert_ids(cues)
        self.assertEqual(set(cues), {
            cue for names in CUES_BY_SHOT.values() for cue in names.split()
        })
        for shot_id, start, end, body in self.script_shots:
            names = CUES_BY_SHOT.get(shot_id, "").split()
            with self.subTest(shot=shot_id):
                for cue in names:
                    frame = cues[cue]
                    self.assertIs(type(frame), int, cue)
                    self.assertLessEqual(start, frame, cue)
                    self.assertLess(frame, end, cue)
                    if cue in OPENING_CUES:
                        self.assertEqual(frame, start, cue)
                # Ignore dialogue and card text timings when reading acting beats.
                # The black cue is checked against the screenplay's final credit.
                if shot_id not in {"title", "credits"}:
                    action = re.sub(r"^> .*$", "", body, flags=re.MULTILINE)
                    beats = [int(frame) for frame in re.findall(r"(?<!\d)\d{3,4}(?!\d)", action)]
                    self.assertEqual([cues[cue] for cue in names if cue not in OPENING_CUES], beats)

    def test_cast_and_prop_identities(self):
        cast = self.story["cast"]
        self.assertEqual({key: value["ref"] for key, value in cast.items()}, {
            "milo": "cast/milo_listener@1", "juniper": "cast/juniper_listener@1",
        })
        props = self.story["props"]
        self.assertEqual(set(props), {*INITIAL_OWNERS, "small_boat_tipped"})
        for prop, details in props.items():
            self.assertEqual(details["ref"], f"props/{prop}@1")

    def assert_ownership(self, contacts):
        owners = INITIAL_OWNERS.copy()
        previous_frame = -1
        moves = set()
        for contact in contacts:
            frame = contact["frame"]
            self.assertIs(type(frame), int, contact)
            self.assertGreaterEqual(frame, 0, contact)
            self.assertLessEqual(previous_frame, frame, contact)
            self.assertLess(frame, self.story["frames"], contact)
            previous_frame = frame
            if contact["kind"] == "touch":
                self.assertNotIn("prop", contact)
                self.assertNotEqual(contact["from"], owners["paper_boat"], "boat paw is occupied")
                self.assertEqual((contact["from"], contact["to"]), ("juniper.paw_r", MILO))
                continue
            self.assertEqual(contact["kind"], "prop")
            prop = contact["prop"]
            self.assertIn(prop, owners, contact)
            self.assertNotIn((prop, frame), moves, contact)
            moves.add((prop, frame))
            self.assertEqual(owners[prop], contact["from"], f"{contact['id']} breaks the owner chain")
            self.assertIn(contact["to"], {MILO, JUNIPER, TABLE, WATER, BANK}, contact)
            self.assertNotEqual(contact["from"], contact["to"], contact)
            owners[prop] = contact["to"]
        return owners

    def test_contacts_follow_cues_and_prop_ownership(self):
        contacts = self.story["contacts"]
        self.assert_ids(contact["id"] for contact in contacts)
        self.assertEqual({contact["id"] for contact in contacts}, set(CONTACT_CUES))
        for contact in contacts:
            with self.subTest(contact=contact["id"]):
                self.assertEqual(contact["frame"], self.story["cues"][CONTACT_CUES[contact["id"]]])
        self.assertEqual(self.assert_ownership(contacts), {
            "paper_boat": TABLE, "galleon": WATER, "galleon_soggy": BANK, "small_boat": TABLE,
        })
        self.assertEqual(
            [(c["id"], c["from"], c["to"]) for c in contacts if c.get("prop") == "paper_boat"],
            [
                ("boat_pickup", TABLE, JUNIPER), ("handoff", JUNIPER, MILO),
                ("gentle_launch", MILO, WATER), ("return_lift", WATER, MILO),
                ("return_handoff", MILO, JUNIPER), ("boat_down", JUNIPER, TABLE),
            ],
        )
        self.assertEqual(
            [(c["id"], c["prop"], c["from"], c["to"]) for c in contacts
             if c.get("prop") in {"galleon", "galleon_soggy"}],
            [
                ("galleon_launch_one", "galleon", MILO, WATER),
                ("galleon_retrieve", "galleon_soggy", WATER, MILO),
                ("galleon_launch_two", "galleon_soggy", MILO, WATER),
                ("galleon_fish_out", "galleon_soggy", WATER, MILO),
                ("galleon_drop", "galleon_soggy", MILO, BANK),
            ],
        )
        self.assertEqual([c["id"] for c in contacts if c["kind"] == "touch"], ["tail_grab"])

    def test_rescue_requires_a_free_paw(self):
        contacts = deepcopy(self.story["contacts"])
        next(c for c in contacts if c["id"] == "tail_grab")["from"] = JUNIPER
        with self.assertRaisesRegex(AssertionError, "boat paw is occupied"):
            self.assert_ownership(contacts)

    def test_ownership_controls_reject_missing_fish_out_and_wrong_variant(self):
        contacts = self.story["contacts"]
        missing = [contact for contact in contacts if contact["id"] != "galleon_fish_out"]
        with self.assertRaisesRegex(AssertionError, "galleon_drop breaks the owner chain"):
            self.assert_ownership(missing)
        wrong = deepcopy(contacts)
        next(c for c in wrong if c["id"] == "galleon_launch_two")["prop"] = "galleon"
        with self.assertRaisesRegex(AssertionError, "galleon_launch_two breaks the owner chain"):
            self.assert_ownership(wrong)

    def test_title_and_credits_match_screenplay(self):
        for field, shot_id, ids in [
            ("titles", "title", ["title_main"]),
            ("credits", "credits", ["credits_cast", "credits_made"]),
        ]:
            with self.subTest(field=field):
                rows = self.story[field]
                shot = self.shots[shot_id]
                self.assertEqual([row["id"] for row in rows], ids)
                self.assert_ranges(rows, shot["start"], shot["end"])
                body = next(body for key, _, _, body in self.script_shots if key == shot_id)
                self.assertEqual(
                    [(row["text"].casefold(), row["start"], row["end"]) for row in rows],
                    [
                        (" ".join(text.split()).casefold(), int(start), int(end))
                        for text, start, end in re.findall(r"\*([^*]+)\* \((\d+)–(\d+)\)", body)
                    ],
                )
        self.assertEqual(self.story["titles"][0]["text"], self.story["title"])
        first, last = self.story["credits"]
        self.assertEqual(first["end"], last["start"])
        self.assertEqual(last["end"], self.story["cues"]["black"])


if __name__ == "__main__":
    unittest.main()
