"""Data-only contract checks for Paper Boat 1.5E.

Set PAPER_BOAT_STAGED to D's result directory and PAPER_BOAT_ANCHORS to B's
anchors.json to include the real Library, silent dialogue and headless Godot.
Set TMPDIR to an existing scratch directory under ~/.aether/verification.
"""

import copy
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

from examples.paper_boat.performance import build


VERIFICATION = Path.home() / ".aether" / "verification"
STAGED = os.environ.get("PAPER_BOAT_STAGED")
ANCHORS = os.environ.get("PAPER_BOAT_ANCHORS")
SETTINGS = dict(width=960, aspect=(16, 9), samples=1, shutter=None)


class PerformanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = build.context(build.STORY)
        cls.story = cls.ctx["story"]
        cls.shots = {shot["id"]: shot for shot in cls.story["shots"]}

    def source(self, sid, ctx=None):
        ctx = self.ctx if ctx is None else ctx
        return build.source(ctx["story"], ctx["perf"], self.shots[sid], ctx)

    def test_contact_metrics_exclude_standing_and_include_walk_after_pause(self):
        from director.cartoon_perform import walk_contacts

        self.assertEqual(walk_contacts({"stand": True, "contacts": [109, 117, 125]}), [])
        walk = {"contacts": [8, 16, 24]}
        self.assertEqual(walk_contacts(walk), [8, 16, 24])
        walk["then"] = [{"contacts": [128, 136, 144]}]
        self.assertEqual(walk_contacts(walk), [8, 16, 24, 128, 136, 144])

    def test_all_shots_have_absolute_source_and_sequence_trims(self):
        clips = build.sequence(self.story)["clips"]
        self.assertEqual(len(clips), 32)
        edge = 0
        for index, (shot, clip) in enumerate(zip(self.story["shots"], clips)):
            sid = shot["id"]
            with self.subTest(shot=sid):
                self.assertEqual((clip["id"], clip["project"]), (sid, f"{sid}.json"))
                self.assertEqual((clip["first"], clip["end"]), (edge, shot["end"]))
                self.assertEqual(clip.get("transition"), None if not index else {
                    "kind": "cut", "frames": 0, "audio": "incoming",
                })
                self.assertEqual(clip.get("continuity"), None if not index else {
                    "camera": "reset", "subjects": {},
                })
                bundle, _ = self.source(sid)
                p = bundle["project"]
                self.assertEqual((p["duration_s"], p["fps"], p["sample_rate"]), (300, 24, 48000))
                self.assertEqual(p["time_unit"], "source_frame")
                self.assertEqual({name: p["cues"][name] for name in self.story["cues"]},
                                 self.story["cues"])
                for action in p["actions"]:
                    at = action["at"]
                    self.assertTrue(at == 0 or edge <= at < shot["end"], action)
                for keys in bundle["views"].values():
                    self.assertTrue(all(edge <= key["at"] < shot["end"] for key in keys))
            edge = shot["end"]
        self.assertEqual(edge, 7200)

    def test_every_story_prop_contact_changes_the_in_shot_owner(self):
        for contact in self.story["contacts"]:
            if contact["kind"] != "prop":
                continue
            at = contact["frame"]
            sid = next(s["id"] for s in self.shots.values() if s["start"] <= at < s["end"])
            with self.subTest(contact=contact["id"], shot=sid):
                bundle, _ = self.source(sid)
                project = bundle["project"]
                prop = contact["prop"]
                for sw in self.ctx["perf"].get("swaps", []):  # a carried variant is the story's prop from its swap on
                    if sw.get("carries") and sw["out"] == prop and \
                            build.film_frame(sw["at"], build.cue_table(self.story), "swap") < at:
                        prop = sw["in"]
                old = "float.hold" if contact["from"] == "room.water" else contact["from"]
                new = "float.hold" if contact["to"] == "room.water" else contact["to"]
                owner = project["props"][prop]
                rows = [a for a in project["attachments"] if a["prop"] == prop]
                for action in rows:
                    self.assertEqual(action["from"], owner, action)
                    owner = action["to"]
                self.assertIn({"prop": prop, "at": at, "from": old, "to": new}, rows)

    def test_prop_ownership_rejects_a_transfer_from_the_wrong_paw(self):
        story = copy.deepcopy(self.story)
        handoff = next(c for c in story["contacts"] if c["id"] == "handoff")
        handoff["from"] = "juniper.paw_r"
        with self.assertRaisesRegex(ValueError, r"handoff at 4440.*juniper\.paw_l holds it"):
            build.owners(story, self.ctx["perf"])

    def test_rescue_uses_junipers_right_paw_while_left_holds_boat(self):
        contact = next(c for c in self.story["contacts"] if c["id"] == "tail_grab")
        self.assertEqual((contact["frame"], contact["from"], contact["to"]),
                         (3120, "juniper.paw_r", "milo.paw_l"))
        bundle, report = self.source("wobble")
        self.assertEqual(report["owners"]["paper_boat"], [[2976, "juniper.paw_l"]])
        rescue = [
            action["ik"] for action in bundle["project"]["actions"]
            if action["actor"] == "juniper"
            and any(isinstance(point, dict) and point.get("socket") == "milo.paw_l"
                    and point.get("at") == 3120 for point in action.get("path", []))
        ]
        self.assertEqual(rescue, ["arm_r"])

    def test_float_and_stash_swap_both_variants_on_the_same_frame(self):
        for sid, at, old, new, owner in (
            ("galleon_stuck", 1756, "galleon", "galleon_bent", "milo.paw_l"),
            ("sink_one", 2652, "galleon_bent", "galleon_soggy", "float.hold"),
            ("tip_over", 6528, "small_boat", "small_boat_tipped", "room.table_top"),
        ):
            with self.subTest(shot=sid):
                bundle, _ = self.source(sid)
                p = bundle["project"]
                self.assertEqual({prop: p["props"][prop] for prop in (old, new)},
                                 {old: owner, new: "stash.hold"})
                self.assertCountEqual(p["attachments"], [
                    {"prop": old, "from": owner, "to": "stash.hold", "at": at},
                    {"prop": new, "from": "stash.hold", "to": owner, "at": at},
                ])
                roots = [(a["actor"], a["at"], a.get("joints", {}).get("root", {}))
                         for a in p["actions"]]
                self.assertTrue(any(actor == "stash" and at == 0 and root.get("x", 0) < -100
                                    for actor, at, root in roots))
                if sid == "sink_one":
                    self.assertIn(("float", 0, {"z": -3}), roots)

    def test_opening_marks_walk_stops_and_camera_framing_plan(self):
        bundle, _ = self.source("pond_morning")
        p = bundle["project"]
        grounds = {a["actor"]: a["joints"]["root"] for a in p["actions"] if a.get("pose")}
        self.assertEqual(grounds, {"milo": {"x": -120, "y": 470}, "juniper": {"x": 1020, "y": 470}})
        walks = [(a["actor"], a["walk"]["to_x"], a["until"], p["cues"][a["walk"]["sync"][-1]])
                 for a in p["actions"] if "walk" in a]
        self.assertEqual(walks, [("milo", 400, 2036, 2036), ("juniper", 556, 2100, 2100)])
        camera = bundle["camera"]
        self.assertEqual(camera["shots"][0], {"name": "before_pond_morning", "at": 0, "keep": True})
        self.assertEqual(camera["shots"][-1]["at"], 1920)
        self.assertEqual(camera["defaults"]["headroom"], 0.08)
        bundle, _ = self.source("porch_morning")
        self.assertEqual(bundle["camera"]["shots"][-1]["keys"][1]["at"], 336)

    def test_cards_are_actor_free_on_the_shared_clock(self):
        for sid in ("title", "credits"):
            with self.subTest(shot=sid):
                bundle, report = self.source(sid)
                p = bundle["project"]
                self.assertEqual(report, {"card": True})
                self.assertIsNone(bundle["camera"])
                self.assertEqual(bundle["views"], {})
                self.assertEqual((p["actions"], p["props"], p["attachments"]), ([], {}, []))
                self.assertEqual(set(p["refs"]), {line["id"] for line in self.story["lines"]})

    def test_an_acting_edit_changes_only_its_shot_bundle(self):
        edited = copy.deepcopy(self.ctx)
        edited["perf_shots"]["pond_morning"]["blocking"]["milo"]["x"] -= 15
        for sid in ("title", "porch_morning", "pond_morning", "wobble", "credits"):
            with self.subTest(shot=sid):
                base, _ = self.source(sid)
                changed, _ = self.source(sid, edited)
                if sid == "pond_morning":
                    expected = copy.deepcopy(base)
                    expected["project"]["actions"][0]["joints"]["root"]["x"] -= 15
                    self.assertEqual(changed, expected)
                else:
                    self.assertEqual(changed, base)


    def test_float_keys_ease_and_refuse_overlapping_moves(self):
        keys = build.eased_keys("float", [(0, {"x": 0}, 1), (10, {"x": 100}, 4), (20, {"x": 0}, 2)])
        self.assertEqual([k["at"] for k in keys], [0, 10, 11, 12, 13, 20, 21])
        self.assertEqual([k["joints"]["root"]["x"] for k in keys], [0, 14.645, 50.0, 85.355, 100, 50.0, 0])
        with self.assertRaisesRegex(ValueError, "before the previous one lands"):
            build.eased_keys("float", [(10, {"x": 100}, 4), (13, {"x": 0}, 2)])

@unittest.skipUnless(STAGED and ANCHORS, "Set PAPER_BOAT_STAGED and PAPER_BOAT_ANCHORS for staged checks")
class StagedPerformanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        staged = Path(STAGED)
        cls.library = staged / "library"
        cls.inputs = dict(anchors=Path(ANCHORS), voices=staged / "voices" / "dialogue.json",
                          boards=staged / "boards" / "shot_plan.json")
        cls.ctx = build.context(build.STORY, **cls.inputs)
        cls.story = cls.ctx["story"]

    def test_silent_dialogue_preflight_keeps_all_sample_placements(self):
        from director import preview
        from examples.biscuit.film_check import lock

        card, _ = build.source(self.story, self.ctx["perf"], self.story["shots"][0], self.ctx)
        p = lock(self.library, card["project"])
        d = build.read(self.inputs["voices"])
        self.assertEqual(p["dialogue"], d["dialogue"])
        self.assertEqual(p["refs"], d["refs"])
        self.assertEqual(p["mouth_overrides"], d["mouth_overrides"])
        _, result, warnings = preview.prepare(self.library, p, 960, aspect=(16, 9), samples=1)
        self.assertEqual(warnings, [])
        self.assertEqual(len(result["sound"]), len(self.story["lines"]))
        for index, (story, row) in enumerate(zip(self.story["lines"], result["sound"])):
            with self.subTest(line=story["id"]):
                self.assertEqual(row["instance"], f"line_{index}_{story['id']}")
                self.assertEqual(row["speaker"], story["speaker"])
                self.assertEqual(row["start_sample"], story["start"] * 2000)
                self.assertEqual(row["samples"], (story["end"] - story["start"]) * 2000)
                stem, version = row["clip"].split("@")
                self.assertTrue(stem.endswith("_silent"))
                item = build.read(self.library / stem / f"{version}.json")
                self.assertEqual(item["mouth"], [])
                with wave.open(str(self.library / stem / item["audio"]), "rb") as wav:
                    self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()),
                                     (48000, 1, 2))
                    self.assertFalse(any(wav.readframes(wav.getnframes())))

    def test_staged_anchors_and_board_camera_are_on_the_shot_clock(self):
        shot = next(s for s in self.story["shots"] if s["id"] == "sink_one")
        bundle, _ = build.source(self.story, self.ctx["perf"], shot, self.ctx)
        p = bundle["project"]
        room = p["refs"]["room"]
        water = build.read(self.inputs["anchors"])["items"][room]["sockets"]["water"]
        first = next(a for a in p["actions"] if a["actor"] == "float" and "x" in a["joints"]["root"])
        timing, dx, dy, _, _ = self.ctx["perf_shots"]["sink_one"]["float"][0]
        self.assertEqual((timing, first["at"]), (0, 0))
        self.assertEqual([first["joints"]["root"][key] for key in ("x", "y")],
                         [water[0] + dx, water[1] + dy])

        ctx = copy.deepcopy(self.ctx)
        shot = next(s for s in self.story["shots"] if s["id"] == "porch_morning")
        ctx["perf_shots"][shot["id"]].pop("camera")
        bundle, _ = build.source(self.story, ctx["perf"], shot, ctx)
        camera = bundle["camera"]["shots"][-1]
        board = next(s for s in build.read(self.inputs["boards"])["shots"] if s["id"] == shot["id"])
        self.assertEqual(camera["at"], shot["start"])
        self.assertEqual(camera["keys"][0], board["camera"][0])
        self.assertEqual(camera["keys"][1],
                         dict(board["camera"][1], at=shot["start"] + board["camera"][1]["at"]))

    def test_card_lock_preserves_rebuilds_and_rejects_an_edit(self):
        with tempfile.TemporaryDirectory(dir=VERIFICATION) as tmp:
            out = Path(tmp)
            path = out / "locks.json"
            build.write(path, {"locks": {}})
            with patch.object(build, "LOCKS", path):
                def bake(story=build.STORY, unlock=()):
                    build.cmd_bake(self.library, out, story, only=["title"], unlock=unlock, **self.inputs)

                bake()
                build.cmd_lock(out, ["title"], build.STORY, **self.inputs)
                title = out / "title.json"
                original = build.sha_file(title)
                stamp = title.stat().st_mtime_ns
                bake()
                self.assertEqual(title.stat().st_mtime_ns, stamp)
                title.unlink()
                bake()
                self.assertEqual(build.sha_file(title), original)
                self.assertEqual(build.read(out / "report.json")["status"],
                                 {"title": "locked, rebaked identically"})
                changed = copy.deepcopy(self.story)
                changed["shots"][0]["action"] += " Hold on the title."
                story = out / "story.json"
                build.write(story, changed)
                with self.assertRaisesRegex(ValueError, "title is locked and its source changed"):
                    bake(story)
                self.assertEqual(build.sha_file(title), original)
                bake(story, {"title"})
                self.assertNotEqual(build.sha_file(title), original)
                self.assertEqual(build.read(out / "sequence.json"), build.sequence(self.story))

    def test_solver_requests_for_right_paw_standing_rigs_and_keyed_carriers(self):
        """Data only, no Godot: the solver additions engage only where a shot asks for them."""
        STILL = lambda spec, f: [0.0, 0.0, 0.0] if "part" in spec else [0.0, 0.0]  # stands in for the scene solve
        from director import cartoon, cartoon_perform as cp

        shots = {shot["id"]: shot for shot in self.story["shots"]}
        bundle, _ = build.source(self.story, self.ctx["perf"], shots["wobble"], self.ctx)
        p, _, _, _, d = build.acted(self.library, bundle, shots["wobble"])
        items = cartoon.resolve(self.library, p)[0]
        self.assertEqual(cp.keyed_carriers(p, items), {"float"})
        self.assertEqual(sorted(cp.scene(p, items)[0]), ["juniper", "milo"])
        milo = cp.request(self.library, p, "milo")
        self.assertNotIn("arm_r", milo)  # a one-arm request is unchanged
        self.assertNotIn("ik_r", milo)
        juniper = cp.request(self.library, p, "juniper", where=STILL)
        self.assertEqual(juniper["arm_r"]["upper"], "arm_r")
        self.assertEqual([row["at"] for row in juniper["ik_r"]], [3102 - d, 3160 - d])
        # Milo stands his ground: the synthesized walk starts after the bake and goes nowhere. Juniper hurries in.
        self.assertGreater(milo["walk"]["start"], milo["frames"])
        self.assertEqual(milo["walk"]["to_x"], milo["walk"]["from_x"])
        self.assertEqual((juniper["walk"]["from_x"], juniper["walk"]["to_x"]), (760, 482))

        self.assertNotIn("then", juniper["walk"])  # a single walk's request is unchanged
        # galleon_stuck: Milo walks into the lamp snag, then on out; the second walk starts where the first stopped
        bundle, _ = build.source(self.story, self.ctx["perf"], shots["galleon_stuck"], self.ctx)
        p2, _, _, _, d2 = build.acted(self.library, bundle, shots["galleon_stuck"])
        walk = cp.request(self.library, p2, "milo")["walk"]
        self.assertEqual((walk["from_x"], walk["to_x"], walk["contacts"][-1] + d2),
                         (404, 672, self.story["cues"]["mast_snag"]))
        self.assertEqual([(w["from_x"], w["to_x"], w["start"] + d2) for w in walk["then"]],
                         [(672, 1160, self.story["cues"]["mast_snag"] + 96)])

        rig = copy.deepcopy(items["juniper"])
        del rig["sockets"]["paw_r"]
        with self.assertRaisesRegex(ValueError, "paw_r socket"):
            cp.right_arm(rig)
        behind = copy.deepcopy(p)
        next(a for a in behind["actions"] if a.get("ik") == "arm_r")["behind"] = "body"
        with self.assertRaisesRegex(ValueError, "behind is for arm_l only"):
            cp.request(self.library, behind, "juniper", where=STILL)
        fallen = copy.deepcopy(p)
        fallen["actions"].append({"actor": "float", "at": 30, "fall": {"to": [0, 0]}})
        self.assertEqual(cp.keyed_carriers(fallen, items), set())  # a fall keeps the existing carrier rules

    STEP = 6  # staging sample spacing, frames

    def check_staging(self, sid, shot, picture, canvas):
        """Geometry from keys, sampled every STEP frames: faces are seen, heads never pass through each other, the
        sailing boat stays in frame, Juniper's silent choice is hers alone, and no face or prop hangs as a
        fragment (under half in view) longer than an entrance or exit (24 frames); the soggy lump parked on the bank
        may be cropped. Then the props: held boats touch the paw, afloat ones sit on the water line, the lump stays
        put on the bank, swaps replace in place out of sight, and the snag and the rescue read."""
        from examples.paper_boat.performance.staging import ACTORS, FACE, Shot

        s = Shot(picture, canvas)
        self.check_props(sid, shot, s)
        runs = {}
        for f in range(shot["start"], shot["end"], self.STEP):
            owners = s.state(f)["owners"]
            ids = {l["id"].split("/")[0] for l in s.state(f)["layers"]} - {"room", "float", "stash", "rest"}
            cast = [actor for actor in ACTORS if actor in ids]
            if not cast:
                continue  # title and credits cards
            view = s.view(f)
            for actor in cast:
                hidden = s.face_hidden(f, actor) > 0.2
                runs[actor] = runs.get(actor, 0) + self.STEP if hidden else 0
                self.assertLessEqual(runs[actor], 24, f"{actor} face hidden at {f}")
            if len(cast) == 2:
                self.assertLessEqual(s.faces_meet(f, *ACTORS), 0.02, f"heads meet at {f}")
            if sid in ("it_floats", "toward_reeds"):
                self.assertEqual(s.in_view(f, "paper_boat", view=view), 1.0, f"boat cut at {f}")
            if sid in ("gentle_launch", "sailing_away", "breeze_turns", "boat_returns"):  # the hero boat, after entries
                out = s.in_view(f, "paper_boat", view=view) != 1.0
                runs["hero"] = runs.get("hero", 0) + self.STEP if out else 0
                self.assertLessEqual(runs["hero"], 24, f"hero boat out of view at {f}")
            if sid == "the_choice":
                self.assertIn(s.in_view(f, "milo", view=view), (0.0, None), f"Milo in the close-up at {f}")
            for iid in ids:
                if owners.get(iid) == "room.bank":
                    continue  # the parked lump: a close shot may crop it, it never moves
                share = s.in_view(f, iid, FACE if iid in ACTORS else None, view)  # close-ups crop bodies
                cut = share is not None and 0 < share < 0.5  # a stray fragment, not a cropped hold
                runs[iid, "cut"] = runs.get((iid, "cut"), 0) + self.STEP if cut else 0
                self.assertLessEqual(runs[iid, "cut"], 24, f"{iid} a fragment at the frame edge at {f}")

    def check_props(self, sid, shot, s):
        from director import cartoon

        pic, cues, room = s.pic, self.story["cues"], "room/" + shot["set"]
        drop = next(c["frame"] for c in self.story["contacts"] if c["id"] == "galleon_drop")
        afloat = None
        for f in range(shot["start"], shot["end"], 2):
            owners = s.state(f)["owners"]
            o = owners.get("paper_boat")
            if o and o.split(".")[0] in ("milo", "juniper") and f % self.STEP == 0:
                self.assertLessEqual(s.gap(f, "paper_boat", o), 2.0, f"{o} not touching the boat at {f}")
            afloat = (afloat if afloat is not None else f) if o == "float.hold" else None
            if afloat is not None and f - afloat >= 24:  # the water line, once a launch has settled
                bottom = s.subj.box(list(s.ids(f, "paper_boat")), set(), False, f)[3]
                self.assertTrue(436 <= bottom <= 446, f"paper boat hull bottom {bottom} off the water at {f}")
            if shot["set"] == "pond" and f >= drop:  # the lump stays on the bank for the rest of the pond
                self.assertEqual(owners.get("galleon_soggy"), "room.bank", f"soggy lump left the bank at {f}")
                at = cartoon.worlds(pic, f)["galleon_soggy/galleon_soggy"]["world"]
                bank = cartoon.socket_world(pic, "room.bank", f)
                self.assertLess(max(abs(a - b) for a, b in zip(at, bank)), 0.05, f"soggy lump moved at {f}")
        for prop, rows in pic["ownership"].items():  # swaps: in place, and the outgoing variant behind the set
            for r in rows[1:]:
                f = r["at"]
                if r["owner"] != "stash.hold" or not shot["start"] <= f < shot["end"]:
                    continue
                new = next(q for q, rr in pic["ownership"].items() if any(x["at"] == f for x in rr[1:]) and q != prop)
                w0 = cartoon.worlds(pic, f - 1)[f"{prop}/{prop}"]["world"]
                w1 = cartoon.worlds(pic, f)[f"{new}/{new}"]["world"]
                self.assertLess(max(abs(a - b) for a, b in zip(w0, w1)), 0.1, f"{new} swaps in off {prop}'s pose")
                order = [l["id"] for l in s.state(f)["layers"]]
                self.assertLess(order.index(f"{prop}/{prop}"), order.index(room), f"{prop} seen on its swap frame")
        if sid == "galleon_stuck":  # the mast catches the lamp at the cue and holds there through the tugs
            lamp = s.subj.box(["room/lamp"], set(), False, cues["mast_snag"])
            bent = next(r["at"] for r in pic["ownership"]["galleon_bent"][1:] if r["owner"] == "milo.paw_l")
            self.assertEqual(bent, cues["mast_snag"] + 56)
            for f in range(cues["mast_snag"], bent):
                tip = cartoon.socket_world(pic, "galleon.mast_tip", f)[4:]
                self.assertLessEqual(abs(tip[0] - lamp[0]), 10, f"mast tip {tip} off the lamp {lamp} at {f}")
                self.assertLessEqual(tip[1], lamp[1], f)
            for f in range(bent, bent + 40):
                tip = cartoon.socket_world(pic, "galleon_bent.mast_tip", f)[4:]
                self.assertTrue(lamp[0] <= tip[0] <= lamp[2] + 30 and lamp[1] <= tip[1] <= lamp[1] + 45,
                                f"bent mast tip {tip} not over the lamp {lamp} at {f}")
        if sid == "wobble":  # the clasp is in view and clear of the boat Juniper holds
            for f in range(cues["tail_grab"], cues["tail_grab"] + 37, 4):
                for actor, parts in (("milo", ("fore_l", "paw_l")), ("juniper", ("fore_r",))):
                    self.assertEqual(s.covered(f, actor, parts, by="paper_boat"), 0, f"{actor}'s grab under the boat")
                    self.assertLessEqual(s.covered(f, actor, parts, by=actor), 0.1, f"{actor}'s grab behind the body")
                    self.assertEqual(s.in_view(f, actor, parts), 1.0, f"{actor}'s grab out of view at {f}")

    def test_headless_bake_and_director_preflight_for_each_shot(self):
        from director import cartoon, cartoon_camera, cartoon_godot, preview, sequence
        from examples.biscuit.film_check import lock

        cartoon_godot.runtime()
        with tempfile.TemporaryDirectory(dir=VERIFICATION) as tmp:
            out = Path(tmp)
            for shot in self.story["shots"]:
                sid = shot["id"]
                with self.subTest(shot=sid):
                    bundle, _ = build.source(self.story, self.ctx["perf"], shot, self.ctx)
                    if bundle["camera"] is None:
                        final = lock(self.library, bundle["project"])
                    else:
                        final, _ = build.direct(self.library, bundle, shot)
                    _, result, warnings = preview.prepare(self.library, final, 960, aspect=(16, 9), samples=1)
                    self.assertEqual(warnings, [])
                    self.assertEqual(result["schedule"]["frames"], 7200)
                    picture = result["picture"]
                    self.check_staging(sid, shot, picture, final["canvas"])
                    for attachment in bundle["project"]["attachments"]:
                        at, prop = attachment["at"], attachment["prop"]
                        with self.subTest(contact=prop, frame=at):
                            self.assertEqual(cartoon.evaluate(picture, at - 1)["owners"][prop],
                                             attachment["from"])
                            self.assertEqual(cartoon.evaluate(picture, at)["owners"][prop],
                                             attachment["to"])
                    if sid == "porch_morning":
                        at = 408
                        subjects = cartoon_camera.Subjects(picture)
                        layers = subjects.layers({"juniper": "head"}, sid)
                        box = subjects.box(layers, {"juniper"}, False, at)
                        view = cartoon.evaluate(picture, at)["camera"]
                        shown = cartoon_camera.view(view["center"], view["zoom"], final["canvas"])
                        self.assertGreaterEqual(cartoon_camera.margins(box, shown)[1], 0.08)
                    if sid == "wobble":
                        at = self.story["cues"]["tail_grab"]
                        paw = cartoon.socket_world(picture, "juniper.paw_r", at)[4:]
                        target = cartoon.socket_world(picture, "milo.paw_l", at)[4:]
                        self.assertLessEqual(math.dist(paw, target), 8.0)
                        for f in range(at, at + 37, 4):  # the rescue holds before the haul
                            paw = cartoon.socket_world(picture, "juniper.paw_r", f)[4:]
                            target = cartoon.socket_world(picture, "milo.paw_l", f)[4:]
                            self.assertLessEqual(math.dist(paw, target), 8.0, f)
                        self.assertEqual(cartoon.evaluate(picture, at)["owners"]["paper_boat"],
                                         "juniper.paw_l")
                    if sid == "sink_one":
                        layers = [layer["id"] for layer in cartoon.evaluate(picture, 2651)["layers"]]
                        self.assertLess(layers.index("galleon_bent/galleon_bent"),
                                        layers.index("room/pond_water_front"))
                        self.assertEqual(cartoon.evaluate(picture, 2652)["owners"]["galleon_soggy"], "float.hold")
                    build.write(out / f"{sid}.json", final)
            if all((out / f"{shot['id']}.json").is_file() for shot in self.story["shots"]):
                path = out / "sequence.json"
                build.write(path, build.sequence(self.story))
                _, report = sequence.prepare(self.library, path, SETTINGS)
                self.assertEqual(report["frames"], [0, 7200])
                self.assertEqual(report["samples_range"], [0, 14_400_000])
                self.assertEqual([(clip["first"], clip["end"]) for clip in report["edit"]["clips"]],
                                 [(shot["start"], shot["end"]) for shot in self.story["shots"]])
