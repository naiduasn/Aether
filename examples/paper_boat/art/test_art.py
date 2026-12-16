"""Data-only Paper Boat art tests. Build the SVG helper per director/cartoon_art.md.

Set PAPER_BOAT_VERIFICATION_DIR to retain the build attempts and prepared project inputs.
The default uses a temporary directory under ~/.aether/verification.
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from director import cartoon, cartoon_kit
from examples.biscuit import kit_art, listener_art
from examples.paper_boat.art import build


MANIFEST = build.MANIFEST
STAGE = MANIFEST["stage"]
STORY = json.loads((build.HERE.parent / "story" / "story.json").read_bytes())


def read_json(path):
    return json.loads(path.read_bytes())


def json_tree(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*.json")}


class PaperBoatArtTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parent = Path(os.environ.get("PAPER_BOAT_VERIFICATION_DIR", Path.home() / ".aether/verification"))
        parent.mkdir(parents=True, exist_ok=True)
        if "PAPER_BOAT_VERIFICATION_DIR" in os.environ:
            cls.folder = Path(tempfile.mkdtemp(prefix="art-tests-", dir=parent))
            print(f"Paper Boat verification files: {cls.folder}", flush=True)
        else:
            scratch = tempfile.TemporaryDirectory(prefix="paper-boat-art-", dir=parent)
            cls.addClassCleanup(scratch.cleanup)
            cls.folder = Path(scratch.name)

        cls.proof = cls.folder / "project-proof"
        cls.root = cls.proof / "library"
        build.build_library(cls.root)

    def item_path(self, ref):
        return self.root / cartoon.item_path(ref)[1]

    def item(self, ref):
        return read_json(self.item_path(ref))

    def prepare(self, project):
        prepared = cartoon.prepare(self.root, project, *STAGE["output"])
        self.assertEqual(prepared["lock"], project["library"])
        self.assertEqual(prepared["sound"], [])
        self.assertEqual(prepared["schedule"]["fps"], [STAGE["fps"], 1])
        self.assertEqual(prepared["schedule"]["sample_rate_hz"], STAGE["sample_rate"])
        self.assertEqual(prepared["schedule"]["frames"], project["duration_s"] * STAGE["fps"])
        return prepared["picture"]

    def project_picture(self, name, project):
        path = self.proof / f"{name}.json"
        picture = self.prepare(project)
        path.write_text(json.dumps(project, indent=1) + "\n")
        return picture

    def test_complete_cli_build_is_deterministic(self):
        destinations = [self.folder / "complete", self.folder / "repeat"]
        complete = []
        for folder in destinations:
            with self.subTest(build=folder.name):
                result = subprocess.run(
                    [sys.executable, "-B", str(build.HERE / "build.py"), str(folder)],
                    cwd=build.ROOT, capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                complete.append(folder)
        if len(complete) == 2:
            first, second = map(json_tree, complete)
            self.assertEqual(first, second)
            self.assertEqual({str(path) for path in first if len(path.parts) == 1},
                             {"anchors.json", "sheet_cast.json", "sheet_props.json",
                              *(f"stage_{name}.json" for name in MANIFEST["sets"])})
            anchors = read_json(complete[0] / "anchors.json")
            self.assertEqual(anchors["kit_anchors"], 1)
            built = {ref: cartoon_kit.anchors(self.item(ref))
                     for ref in self.refs()}
            self.assertEqual(anchors["items"], built)
            self.assertEqual(json_tree(complete[0] / "library"), json_tree(self.root))

    def refs(self):
        yield from build.PIECES
        yield from build.LAYOUTS
        for spec in MANIFEST["cast"].values():
            yield spec["ref"]
            yield spec["contract_ref"]

    def test_library_metadata_and_provenance(self):
        header = read_json(self.root / "library.json")
        self.assertEqual(header["cartoon_library"], 1)
        self.assertEqual(header["title"], "The Paper Boat art library")
        self.assertEqual(header["rights"]["license"], "CC0-1.0")
        for ref, (source, _, _, suffix) in build.PIECES.items():
            with self.subTest(ref=ref):
                rights = self.item(ref)["rights"]
                self.assertEqual(rights["license"], "CC0-1.0")
                self.assertEqual(rights["author"], "Aether contributors")
                self.assertTrue(rights["note"].startswith(build.PIECES[ref][2] + suffix))
                self.assertIn("SVG SHA-256 " + sha256(source.encode()).hexdigest(), rights["note"])
                self.assertIn("aether-svg-art " + cartoon_kit.helper_digest()[:16], rights["note"])
        for ref, pieces in build.LAYOUTS.items():
            with self.subTest(layout=ref):
                rights = self.item(ref)["rights"]
                self.assertEqual(rights["license"], "CC0-1.0")
                for _, piece, _, _ in pieces:
                    digest = sha256(self.item_path(piece).read_bytes()).hexdigest()
                    self.assertIn(f"{piece} sha256 {digest}", rights["note"])
        for ref in ("sets/table@1", "sets/lamp@1"):
            source, z, note = kit_art.PIECES[ref]
            rights = dict(kit_art.RIGHTS, note=note + ". Original art, examples/biscuit/kit_art.py")
            original = cartoon_kit.piece(source.encode(), ref, rights, z)
            self.assertEqual(self.item_path(ref).read_bytes(), cartoon_kit.dumps(original), ref)

    def test_all_boat_variants(self):
        self.assertEqual(set(MANIFEST["props"]), {
            "paper_boat", "paper_boat_damp", "galleon", "galleon_bent",
            "galleon_soggy", "small_boat", "small_boat_tipped",
        })
        for name, spec in MANIFEST["props"].items():
            with self.subTest(variant=name):
                ref = spec["ref"]
                # SVG import rejects self-intersections and degenerate contours.
                item = self.item(ref)
                self.assertEqual(item["kind"], "prop")
                self.assertEqual(len(item["parts"]), 1)
                self.assertEqual(next(iter(item["parts"].values()))["at"], [0, 0])
                anchors = cartoon_kit.anchors(item)
                self.assertSetEqual(set(anchors["sockets"]), set(spec["sockets"]))
                (left, top, right, bottom), = anchors["bounds"].values()
                self.assertLess(left, 0)
                self.assertGreater(right, 0)
                self.assertAlmostEqual(bottom, 0, delta=1)
                self.assertAlmostEqual(-top, spec["height_units"], delta=2)
                self.assertAlmostEqual(right - left, spec["width_units"], delta=2)
                for swap in spec["swaps_with"]:
                    self.assertIn(name, MANIFEST["props"][swap]["swaps_with"])

    def test_cast_sheet_has_all_views_and_preserves_listener_rigs(self):
        picture = self.project_picture("sheet_cast", build.sheet_cast(self.root))
        first, last = (cartoon.worlds(picture, frame) for frame in (1, 23))
        for actor, spec in MANIFEST["cast"].items():
            with self.subTest(actor=actor):
                listener = self.item(spec["contract_ref"])
                self.assertEqual(self.item_path(spec["contract_ref"]).read_bytes(),
                                 cartoon_kit.dumps(listener_art.listener(actor)))
                adapted = self.item(spec["ref"])
                for key in ("parts", "drawings", "poses"):
                    self.assertEqual(adapted[key], listener[key])
                self.assertEqual(set(adapted["sockets"]) - set(listener["sockets"]), {"chest", "paw_r"})
                self.assertEqual({k: adapted["sockets"][k] for k in listener["sockets"]}, listener["sockets"])
                self.assertEqual(adapted["sockets"]["paw_r"]["part"], "fore_r")
                self.assertEqual(adapted["sockets"]["chest"]["part"], "body")
                self.assertEqual(adapted["rights"]["license"], listener["rights"]["license"])
                self.assertTrue(adapted["rights"]["note"].startswith(listener["rights"]["note"]))
                for view in spec["views"]:
                    instance = f"{actor}_{view}"
                    self.assertEqual(first[f"{instance}/root"]["world"][-1], STAGE["feet_line"])
                    for part, drawing in listener_art.bundle(view).items():
                        track = f"{instance}/{part}"
                        expected = f"{instance}/{drawing}"
                        self.assertEqual(first[track]["drawing"], expected)
                        self.assertEqual(last[track]["drawing"], expected)

    def test_prop_sheet_prepares_every_boat_at_its_grip(self):
        props = MANIFEST["props"]
        picture = self.project_picture("sheet_props", build.sheet_props(self.root))
        evaluated = cartoon.evaluate(picture, 23)
        for name, spec in props.items():
            with self.subTest(variant=name):
                owner = f"room.board_{spec['sheet_slot']}"
                self.assertEqual(evaluated["owners"][name], owner)
                root, = [layer for layer in evaluated["layers"] if layer["id"].startswith(f"{name}/")]
                self.assertEqual(root["world"], cartoon.socket_world(picture, owner, 23))

    def test_three_stages_match_anchors_marks_and_boat_owners(self):
        self.assertEqual(MANIFEST["sets"]["porch"]["sockets"], MANIFEST["sets"]["porch_evening"]["sockets"])
        self.assertEqual(MANIFEST["sets"]["porch"]["marks"], MANIFEST["sets"]["porch_evening"]["marks"])
        self.assertGreaterEqual(cartoon_kit.max_zoom(STAGE["output"][0], STAGE["canvas"][0]), STAGE["max_zoom"])
        for name, spec in MANIFEST["sets"].items():
            with self.subTest(stage=name):
                picture = self.project_picture(f"stage_{name}", build.staging(self.root, name))
                state = cartoon.worlds(picture, 23)
                anchors = cartoon_kit.anchors(self.item(spec["ref"]))
                self.assertEqual(anchors["sockets"], spec["sockets"])
                for socket, point in spec["sockets"].items():
                    self.assertEqual(cartoon.socket_world(picture, f"room.{socket}", 23)[-2:], point)
                for actor, mark in spec["default_marks"].items():
                    self.assertEqual(state[f"{actor}/root"]["world"][-2:], spec["marks"][mark])
                self.assertEqual(cartoon.evaluate(picture, 23)["owners"], {"boat": spec["boat_socket"]})
                self.assertEqual(state["boat/paper_boat"]["world"],
                                 cartoon.socket_world(picture, spec["boat_socket"], 23))

    def test_pond_waterline_geometry_and_paint_order(self):
        spec = MANIFEST["sets"]["pond"]
        pond = self.item(spec["ref"])
        lip, bank = pond["drawings"]["pond_water_front"][:2]
        width, height = STAGE["canvas"]
        lip_y = spec["water"]["lip_top_y"]
        self.assertEqual(lip["poly"][:2], [[0, lip_y], [width, lip_y]])
        self.assertEqual(lip["poly"][2:], bank["poly"][:-2][::-1])
        self.assertEqual(bank["poly"][-2:], [[width, height], [0, height]])
        self.assertEqual(lip["fill"], MANIFEST["palette"]["water"])
        self.assertEqual(bank["fill"], MANIFEST["palette"]["bank"])
        picture = self.prepare(build.staging(self.root, "pond"))
        layers = {layer["id"]: layer for layer in picture["layers"]}
        self.assertEqual(layers["room/pond_water_front"]["z"], spec["water"]["lip_z"])
        for name in ("water", "reeds"):
            socket = f"room.{name}"
            self.assertEqual(picture["sockets"][socket]["part"], "room/pond_surface")
            self.assertEqual(cartoon.socket_world(picture, socket, 0)[-1], lip_y + 4)
        draw = [layer["id"] for layer in cartoon.evaluate(picture, 0)["layers"]]
        expected = ["room/pond_surface", "boat/paper_boat", "room/pond_water_front", "room/stone", "milo/root"]
        self.assertEqual(sorted(expected, key=draw.index), expected)

    def test_merged_story_rescue_has_a_free_right_paw(self):
        self.assertEqual(STORY["film_id"], MANIFEST["film_id"])
        self.assertEqual([STORY["width"], STORY["height"]], STAGE["output"])
        self.assertEqual((STORY["fps"], STORY["sample_rate"]), (STAGE["fps"], STAGE["sample_rate"]))
        for actor, spec in MANIFEST["cast"].items():
            self.assertEqual(STORY["cast"][actor]["ref"], spec["contract_ref"])
        for name, spec in MANIFEST["sets"].items():
            key = "evening_ref" if name == "porch_evening" else "ref"
            self.assertEqual(STORY["sets"][spec["story_set"]][key], spec["ref"])
        self.assertEqual({spec["story_prop"]: spec["ref"] for spec in MANIFEST["props"].values()
                          if spec["story_prop"]}, {k: v["ref"] for k, v in STORY["props"].items()})
        contact = next(c for c in STORY["contacts"] if c["id"] == "tail_grab")
        frame = STORY["cues"]["tail_grab"]
        self.assertEqual(contact, {"id": "tail_grab", "frame": 3120, "kind": "touch",
                                   "from": "juniper.paw_r", "to": "milo.paw_l"})
        self.assertEqual(frame, contact["frame"])
        for shot in STORY["shots"]:
            if shot["start"] <= frame < shot["end"]:
                self.assertEqual(shot["set"], "pond")
                break
        else:
            self.fail("Rescue cue is outside the story shots")
        boat_transfers = [c for c in STORY["contacts"]
                          if c.get("prop") == "paper_boat" and c["frame"] <= frame]
        owner = boat_transfers[-1]["to"]
        self.assertEqual(owner, "juniper.paw_l")
        project = build.staging(self.root, "pond")
        self.assertEqual(project["refs"]["juniper"], "cast/juniper_pb@1")
        project["duration_s"] = STORY["frames"] // STORY["fps"]
        project["cues"] = {"tail_grab": frame}
        project["props"] = {"boat": owner}
        picture = self.prepare(project)
        self.assertEqual(cartoon.evaluate(picture, frame)["owners"], {"boat": owner})
        self.assertNotEqual(picture["sockets"][owner]["part"], picture["sockets"][contact["from"]]["part"])
        self.assertNotEqual(cartoon.socket_world(picture, owner, frame),
                            cartoon.socket_world(picture, contact["from"], frame))
        self.assertIn(contact["to"], picture["sockets"])
        self.assertEqual(picture["sockets"][contact["to"]]["part"], "milo/paw_l")


if __name__ == "__main__":
    unittest.main()
