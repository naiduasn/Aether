"""Data-only SVG kit checks. Build the helper to enable geometry tests."""
import copy
import json
from hashlib import sha256
from math import cos, hypot, radians, sin
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from director import cartoon, cartoon_art as art, cartoon_godot, cartoon_kit as kit
from examples.biscuit import kit_art
from tests.test_cartoon_art import BACK, FRONT, RIGHTS, svg


REF = "sets/test_piece@1"
GEOMETRY = unittest.skipUnless(art.HELPER.is_file(), "build director/svg_art per director/cartoon_art.md")


def item_file(root, ref):
    return root / cartoon.item_path(ref)[1]


def read_json(path):
    return json.loads(path.read_bytes())


def file_tree(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class Preflight(unittest.TestCase):
    def test_piece_refusals(self):
        cases = {
            "external href": (svg(BACK.replace("<rect ", '<rect href="https://example.invalid/shape" ')),
                              "unsupported attribute href"),
            "use": (svg('<g id="x"><use href="https://example.invalid/a.svg#mark"/></g>'),
                    "unsupported element or complexity: use"),
            "image": (svg('<g id="x"><image href="file:///example.png"/></g>'),
                      "unsupported element or complexity: image"),
            "DTD and entity": (b'<!DOCTYPE svg [<!ENTITY mark "red">]>' + svg(BACK),
                               "DTD, entities and processing instructions are refused"),
            "text": (svg('<g id="x"><text>label</text></g>'), "unsupported element or complexity: text"),
            "gradient": (svg('<g id="x"><linearGradient id="paint"/></g>'),
                         "unsupported element or complexity: linearGradient"),
            "url paint": (svg(BACK.replace("#da7", "url(#paint)")), "expected solid hex paint or none"),
            "CSS": (svg(BACK.replace("<rect ", '<rect style="fill:red" ')), "unsupported attribute style"),
            "duplicate": (svg(BACK + BACK), "duplicate id tray"),
            "missing pivot": (svg(BACK.replace('<circle id="pivot_tray" display="none" cx="2" cy="1" r="1"/>',
                                               "")), "tray: missing pivot"),
            "oversize": (b" " * (2**20 + 1), "expected UTF-8 SVG up to 1 MiB"),
            "element limit": (svg(BACK.replace("</g>", "<g/>" * 4096 + "</g>")), "too many elements"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, message):
                kit.piece(data, REF, RIGHTS)
        with self.assertRaisesRegex(ValueError, "single-layer prop"):
            kit.piece(svg(BACK + FRONT), "props/test_piece@1", RIGHTS)
        with self.assertRaisesRegex(ValueError, "sets and props only"):
            kit.piece(svg(BACK), "cast/test_piece@1", RIGHTS)

    def test_write_is_immutable(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "no library.json"):
                kit.write(root, REF, {"kind": "set"})
            self.assertEqual(file_tree(root), {})
            library = kit_art.HERE / "library" / "library.json"
            (root / library.name).write_bytes(library.read_bytes())
            # Use an existing figure so the storage contract can run without the helper.
            item = read_json(item_file(library.parent, kit_art.CAST["milo"]))
            ref = kit_art.CAST["milo"]
            dest = kit.write(root, ref, item)
            self.assertEqual(dest, item_file(root, ref))
            original = dest.read_bytes()
            self.assertEqual(original, kit.dumps(item))
            self.assertEqual(kit.write(root, ref, item), dest)
            with self.assertRaisesRegex(ValueError, "different bytes; versions are immutable"):
                kit.write(root, ref, dict(item, rights=dict(item["rights"], note="changed")))
            self.assertEqual(dest.read_bytes(), original)

    def test_concurrent_publication_keeps_first_version(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "library.json").write_text("{}")
            dest = item_file(root, REF)

            def publish_first(source, target):
                Path(target).write_bytes(kit.dumps({"version": "first"}))
                raise FileExistsError(target)

            with patch.object(kit.os, "link", side_effect=publish_first):
                with self.assertRaisesRegex(ValueError, "versions are immutable"):
                    kit.write(root, REF, {"version": "second"})
            self.assertEqual(read_json(dest), {"version": "first"})
            self.assertEqual(list(dest.parent.iterdir()), [dest])

    def test_original_library_assets_match_head(self):
        repo = Path(__file__).resolve().parents[1]
        library = kit_art.HERE / "library"
        paths = [library / "library.json", *(item_file(library, ref) for ref in kit_art.CAST.values())]
        for path in paths:
            rel = path.relative_to(repo).as_posix()
            with self.subTest(path=rel):
                self.assertEqual(path.read_bytes(), subprocess.check_output(
                    ["git", "show", f"HEAD:{rel}"], cwd=repo))


@GEOMETRY
class Geometry(unittest.TestCase):
    def test_park_optics_match_the_staged_control_and_isolate_each_effect(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "park"
            kit_art.write(folder, optics=True)
            control = read_json(folder / "park_crossing_staged.json")
            haze, far, near, seek = [read_json(folder / f"park_optics_{name}.json")
                                     for name in ("haze", "far", "near", "seek")]
            self.assertEqual(control, {k: v for k, v in haze.items() if k != "atmosphere"})
            for take, depth in ((far, 0), (near, 1)):
                self.assertEqual(haze, {k: v for k, v in take.items() if k != "focus"})
                self.assertEqual(take["focus"], [dict(at=0, depth=depth, radius=6)])
            self.assertEqual(near, dict(seek, title=near["title"]))
            prepared = [cartoon.prepare(folder / "library", take, 960, 540)
                        for take in (control, haze, far, near, seek)]
            for field in ("sound", "schedule", "lock"):
                self.assertTrue(all(take[field] == prepared[0][field] for take in prepared))

    def test_park_staging_changes_visible_occlusion_and_preserves_contacts(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "park"
            kit_art.write(folder, staging=True)
            root = folder / "library"
            control, staged, seek = [read_json(folder / f"park_crossing_{name}.json")
                                     for name in ("control", "staged", "seek")]
            self.assertEqual(control, {k: v for k, v in staged.items() if k != "staging"})
            self.assertEqual(staged, dict(seek, title=staged["title"]))
            a, b = [cartoon.prepare(root, take, 960, 540) for take in (control, staged)]
            for field in ("sound", "schedule", "lock"):
                self.assertEqual(a[field], b[field])
            picture = b["picture"]
            for frame in range(96):
                with self.subTest(frame=frame):
                    state = cartoon.evaluate(picture, frame)
                    order = [layer["id"] for layer in state["layers"]]
                    self.assertEqual(order.index("room/table") > order.index("milo/foot_f"), frame >= 18)
                    self.assertGreater(order.index("room/hedge_right"), order.index("juniper/foot_f"))
                    self.assertEqual(order.index("cup/mug"), order.index("room/table") + 1)
                    self.assertEqual(order.index("flower/flower"), order.index("juniper/paw_l") + 1)
                    for actor in ("milo", "juniper"):
                        for part in ("head", "eyes", "mouth", "brow", "ear_l", "ear_r", "paw_l"):
                            self.assertGreater(order.index(f"{actor}/{part}"), order.index("room/hedge_right"))
                            self.assertGreater(order.index(f"{actor}/{part}"), order.index("cup/mug"))
                    projection = state.get("projection", {})
                    for prop, layer_id in (("cup", "cup/mug"), ("flower", "flower/flower")):
                        owner = state["owners"][prop]
                        self.assertNotIn(picture["sockets"][owner]["part"], projection)
                        layer = state["layers"][order.index(layer_id)]
                        self.assertEqual(cartoon.projected_world(layer, projection)[4:],
                                         cartoon.socket_world(picture, owner, frame)[4:])

            def pixel(source, frame, x, y):
                camera = cartoon.evaluate(source, frame)["camera"]
                cx, cy = camera["center"]
                zoom = camera["zoom"]
                px, py = int(480 + (x - cx) * zoom), int(270 + (y - cy) * zoom)
                offset = (py * 960 + px) * 4
                return cartoon.raster(source, 960, 540, frame)[offset:offset + 3].hex()

            # Sample inside the overlapping shapes, away from their edges.
            self.assertEqual(pixel(a["picture"], 56, 484, 467), "5a361d")
            self.assertEqual(pixel(picture, 56, 484, 467), "7d878a")
            # Milo has stopped by this hold, but his tail still overlaps the tabletop.
            for frame in (79, 80, 95):
                self.assertEqual(pixel(a["picture"], frame, 480, 412), "6e4426", frame)
                self.assertEqual(pixel(picture, frame, 480, 412), "f4f1ea", frame)
            unoccluded = copy.deepcopy(picture)
            next(layer for layer in unoccluded["layers"] if layer["id"] == "room/hedge_right")["drawing"] = None
            self.assertEqual(pixel(unoccluded, 66, 655, 468), "783024")
            self.assertEqual(pixel(picture, 66, 655, 468), "5e9550")

            for take in (a, b):
                data = take["picture"]
                prepared = copy.deepcopy(data)
                full = cartoon_godot.scene(data, 960, 540, 0, 96)
                seek_data = cartoon_godot.scene(data, 960, 540, 56, 57)
                self.assertEqual(seek_data["frames"], [full["frames"][56]])
                self.assertEqual(data, prepared)
                self.assertEqual(len(full["drawings"]["room/hedge_right"]),
                                 len(data["drawings"]["room/hedge_right"]["shapes"]))

    def test_park_parallax_demo_has_matched_cameras_and_backdrop_coverage(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "park"
            kit_art.write(folder, parallax=True)
            flat = read_json(folder / "park_flat.json")
            spatial = read_json(folder / "park_parallax.json")
            self.assertEqual({k: v for k, v in flat.items() if k != "camera"},
                             {k: v for k, v in spatial.items() if k != "camera"})
            self.assertEqual(flat["camera"], [{k: v for k, v in key.items() if k != "parallax"}
                                              for key in spatial["camera"]])
            root = folder / "library"
            for project in (flat, spatial):
                picture = cartoon.prepare(root, project, 960, 540)["picture"]
                for frame in range(96):
                    state = cartoon.evaluate(picture, frame)
                    backdrop = next(layer for layer in state["layers"] if layer["id"] == "room/park")
                    sx, _, _, sy, tx, ty = cartoon.projected_world(backdrop, state.get("projection", {}))
                    cx, cy = state["camera"]["center"]
                    zoom = state["camera"]["zoom"]
                    x0, y0 = 480 + zoom * (tx - cx), 270 + zoom * (ty - cy)
                    self.assertLessEqual(max(x0, y0), 0, frame)
                    self.assertGreaterEqual(x0 + zoom * sx * 960, 960, frame)
                    self.assertGreaterEqual(y0 + zoom * sy * 540, 540, frame)

    def test_geometry_refusals(self):
        with self.assertRaisesRegex(ValueError, r"z: .*unexpected fields \['missing'\]"):
            kit.piece(svg(BACK), REF, RIGHTS, z={"missing": 1})
        closed_stroke = BACK.replace(
            '<rect id="board" x="2" y="1" width="20" height="3" fill="#da7"/>',
            '<path id="board" d="M2 1H22V4H2Z" fill="none" stroke="#da7"/>',
        )
        with self.assertRaisesRegex(ValueError, r"board: compound contour \(including a closed stroke\)"):
            kit.piece(svg(closed_stroke), REF, RIGHTS)

    def test_piece_determinism_and_preservation(self):
        data = svg(BACK + FRONT)
        item = kit.piece(data, REF, RIGHTS, z={"cup": 2.5})
        self.assertEqual(kit.dumps(item), kit.dumps(kit.piece(data, REF, RIGHTS, z={"cup": 2.5})))
        self.assertEqual(list(item["parts"]), ["tray", "cup"])
        self.assertEqual(item["parts"], {
            "tray": dict(parent=None, at=[0, 0], z=0, drawing="tray"),
            "cup": dict(parent="tray", at=[20, 0], z=2.5, drawing="cup"),
        })
        self.assertEqual(item["sockets"], {"grip": dict(part="cup", at=[12, -2])})
        self.assertEqual([s["fill"] for s in item["drawings"]["cup"]], ["#996633", "#aa112280"])
        for field in ("license", "author"):
            self.assertEqual(item["rights"][field], RIGHTS[field])
        self.assertIn(RIGHTS["note"], item["rights"]["note"])
        self.assertIn("SVG SHA-256 " + sha256(data).hexdigest(), item["rights"]["note"])
        helper = sha256(b"".join(p.read_bytes() for p in kit.HELPER_SOURCES)).hexdigest()
        self.assertIn("aether-svg-art " + helper[:16], item["rights"]["note"])

    def test_depth_manifest(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "library.json").write_bytes((kit_art.HERE / "library/library.json").read_bytes())
            source, manifest = root / "art.svg", root / "manifest.json"
            source.write_bytes(svg(BACK))
            manifest.write_bytes(kit.dumps(dict(ref=REF, rights=RIGHTS, depth={"tray": 0})))
            cli = [sys.executable, "-B", "-m", "director.cartoon_kit"]
            imported = subprocess.check_output([*cli, "import", source, manifest, root])
            self.assertEqual(json.loads(imported)["depth"], {"tray": 0})
            self.assertEqual(imported, subprocess.check_output([*cli, "anchors", root, REF]))

    def test_depth_roundtrip_and_override(self):
        item = kit.piece(svg(BACK + FRONT), REF, RIGHTS, z={"cup": 0}, depth={"cup": 0.1, "tray": 1})
        self.assertEqual(list(item["parts"]), ["tray", "cup"])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "library.json").write_bytes((kit_art.HERE / "library/library.json").read_bytes())
            dest = kit.write(root, REF, item)
            placement = dict(id="a", ref=REF, at=[0, 0], z=-3, depth={"cup": 0})
            spec = dict(ref="sets/test_room@1", pieces=[placement, dict(id="b", ref=REF, at=[20, 0])])
            _, room = kit.layout(root, spec)
            self.assertEqual(read_json(dest), item)
            self.assertEqual(kit.anchors(room)["depth"], {"a": 1, "a_cup": 0, "b": 1, "b_cup": 0.1})
            self.assertEqual(list(room["parts"]), ["stage", "a", "a_cup", "b", "b_cup"])
            self.assertEqual(room["parts"]["a_cup"]["z"], -3)
            for bad in (None, [], {"missing": 1}, {"cup": True}, {"cup": "0.1"}, {"cup": None},
                        {"cup": -0.1}, {"cup": 1.1}, {"cup": float("nan")}, {"cup": float("inf")}):
                placement["depth"] = bad
                with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "depth"):
                    kit.layout(root, spec)
        with self.assertRaisesRegex(ValueError, "depth"):
            kit.piece(svg(BACK), REF, RIGHTS, depth={"missing": 1})

    def test_original_import_fixture(self):
        item = art.import_art(svg(BACK + FRONT), RIGHTS)
        data = json.dumps(item, separators=(",", ":"), ensure_ascii=True).encode()
        # Canonical JSON digest of the full #59 fixture result at e59a399.
        self.assertEqual(sha256(data).hexdigest(),
                         "bae110d2d63447d00719b8281c7e0d3b5c1f0bb4742a39c9172121cacf2633d7")


@GEOMETRY
class BiscuitKit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name) / "kit"
        kit_art.write(cls.folder)
        cls.root = cls.folder / "library"

    def item(self, ref):
        return read_json(item_file(self.root, ref))

    def prepared(self, name):
        project = read_json(self.folder / f"{name}.json")
        prepared = cartoon.prepare(self.root, project, 1920, 1080)
        self.assertEqual(prepared["lock"], project["library"])
        return prepared

    def test_spatial_park(self):
        folder = self.folder.with_name("spatial")
        kit_art.write(folder, spatial=True)
        root = folder / "library"
        project = read_json(folder / "park.json")
        picture = cartoon.prepare(root, project, 1920, 1080)["picture"]
        legacy = self.prepared("park")["picture"]
        self.assertFalse(any("depth" in layer for layer in legacy["layers"]))
        self.assertNotIn("depth", kit.anchors(self.item("sets/park_scene@1")))
        depths = {layer["id"]: layer["depth"] for layer in picture["layers"] if "depth" in layer}
        self.assertEqual(depths, {"room/park": 0, "room/tree": 0.2, "room/lamp": 0.3, "room/bench": 0.3,
                                  "room/table": 0.5, "room/hedge": 0.9, "room/hedge_right": 1, "cup/mug": 0.5})
        for frame in [95, 0, 48, 1, 95]:
            self.assertEqual(cartoon.evaluate(picture, frame), cartoon.evaluate(legacy, frame))
        dest = item_file(root, project["refs"]["room"])
        room = read_json(dest)
        room["parts"]["tree"]["depth"] = 0.4
        dest.write_bytes(kit.dumps(room))
        with self.assertRaisesRegex(ValueError, "stale lock"):
            cartoon.resolve(root, project)
        room["parts"]["tree"]["depth"] = 2
        dest.write_bytes(kit.dumps(room))
        with self.assertRaisesRegex(ValueError, "depth"):
            cartoon.resolve(root, project, pinned=False)

    def test_demo_tree_determinism(self):
        another = self.folder.with_name("another")
        kit_art.write(another)
        self.assertEqual(file_tree(self.folder), file_tree(another))
        self.assertEqual({p.name for p in self.folder.glob("*.json")},
                         {"park.json", "park_swap.json", "park_close.json", "porch.json", "film.json", "anchors.json"})
        src = kit_art.HERE / "library"
        self.assertEqual((self.root / "library.json").read_bytes(), (src / "library.json").read_bytes())
        for ref in kit_art.CAST.values():
            self.assertEqual(item_file(self.root, ref).read_bytes(), item_file(src, ref).read_bytes())

    def test_authored_transform_and_paint_order(self):
        flower = self.item("props/flower@1")
        self.assertEqual(flower["parts"]["flower"]["at"], [0, 0])
        heart = flower["drawings"]["flower"][-1]
        self.assertEqual(heart["fill"], "#ffd45a")
        # The heart starts 50 units directly above the stem pivot. Ellipse
        # bounds recover its transformed centre within the flattening tolerance.
        angle = radians(-40)
        for axis, expected in enumerate((50 * sin(angle), -50 * cos(angle))):
            coords = [point[axis] for point in heart["poly"]]
            self.assertAlmostEqual((min(coords) + max(coords)) / 2, expected, delta=kit.TOLERANCE)
        bench = self.item("sets/bench@1")
        self.assertEqual(bench["sockets"], {"seat": dict(part="bench", at=[0, -50])})
        # The crest's interior and outline occupy adjacent entries before the slat and seat.
        self.assertEqual([shape["fill"] for shape in bench["drawings"]["bench"]],
                         ["#5b3a24"] * 4 + ["#c58448", "#6e4426", "#c58448", "#b8733e"])

    def test_layout_reuse_and_provenance(self):
        park = self.item("sets/park_scene@1")
        porch = self.item("sets/porch_scene@1")
        self.assertEqual(park["parts"]["stage"], dict(parent=None, at=[0, 0], z=-21, drawing=None))
        self.assertEqual(park["parts"]["hedge"], dict(parent="stage", at=[0, 512], z=20, drawing="hedge"))
        self.assertEqual(park["parts"]["hedge_right"],
                         dict(parent="hedge", at=[760, 0], z=20.5, drawing="hedge_right"))
        self.assertEqual(park["sockets"]["table_top"], dict(part="table", at=[0, -62]))
        for name in ("bench", "lamp", "table"):
            with self.subTest(piece=name):
                ref = f"sets/{name}@1"
                source = item_file(self.root, ref).read_bytes()
                drawing = kit.dumps(park["drawings"][name])
                self.assertEqual(drawing, kit.dumps(porch["drawings"][name]))
                self.assertEqual(drawing, kit.dumps(json.loads(source)["drawings"][name]))
                for layout in (park, porch):
                    self.assertIn(f"{ref} sha256 {sha256(source).hexdigest()}", layout["rights"]["note"])
                    self.assertEqual(layout["rights"]["license"], "CC0-1.0")

    def test_moving_piece_changes_only_its_root_position(self):
        ref = "sets/park_scene@1"
        pieces = [dict(id=i, ref=r, at=at, z=z) for i, r, at, z in kit_art.LAYOUTS[ref]]
        self.assertEqual(kit.layout(self.root, dict(ref=ref, pieces=pieces)), (ref, self.item(ref)))
        moved = [dict(p, at=[30, 530]) if p["id"] == "hedge" else p for p in pieces]
        _, item = kit.layout(self.root, dict(ref=ref, pieces=moved))
        expected = self.item(ref)
        expected["parts"]["hedge"]["at"] = [30, 530]
        self.assertEqual(item, expected)

    def test_layout_refusals(self):
        piece = dict(id="bench", ref="sets/bench@1", at=[0, 0])
        with self.assertRaisesRegex(ValueError, "part 'bench' collides"):
            kit.layout(self.root, dict(ref=REF, pieces=[piece, piece]))
        with self.assertRaisesRegex(ValueError, "pieces are sets; attach props"):
            kit.layout(self.root, dict(ref=REF, pieces=[dict(piece, ref="props/mug@1")]))
        with self.assertRaisesRegex(ValueError, "a layout produces a set"):
            kit.layout(self.root, dict(ref="props/test_piece@1", pieces=[piece]))
        limit = kit.LIMITS["pieces"]
        with self.assertRaisesRegex(ValueError, f"expected 1-{limit} pieces"):
            kit.layout(self.root, dict(ref=REF, pieces=[piece] * (limit + 1)))
        for limit in ("parts", "vertices"):
            with self.subTest(limit=limit), patch.dict(kit.LIMITS, {limit: 1}):
                with self.assertRaisesRegex(ValueError, r"layout: over \d+ parts or \d+ vertices"):
                    kit.layout(self.root, dict(ref=REF, pieces=[piece]))

    def test_prop_swap_changes_only_cup_and_its_pins(self):
        park, swap = (self.prepared(name) for name in ("park", "park_swap"))
        a, b = park["picture"], swap["picture"]
        self.assertEqual((a["cast"]["cup"], b["cast"]["cup"]), ("props/mug@1", "props/teapot@1"))
        self.assertNotEqual(a["drawings"]["cup/mug"]["shapes"], b["drawings"]["cup/teapot"]["shapes"])
        for result, picture in ((park, a), (swap, b)):
            path = cartoon.item_path(picture["cast"]["cup"])[1]
            self.assertEqual(result["lock"]["files"].pop(path), sha256((self.root / path).read_bytes()).hexdigest())
            result["lock"].pop("digest")
            del picture["cast"]["cup"]
            cup_layer, = [s for s in picture["layers"] if s["instance"] == "cup"]
            cup_drawing = cup_layer.pop("drawing")
            self.assertEqual(cup_layer.pop("id"), cup_drawing)
            del picture["drawings"][cup_drawing]
        # Each shot carries its own title; everything else must match.
        self.assertEqual((a.pop("title"), b.pop("title")), ("Kit · park", "Kit · park_swap"))
        self.assertEqual(park, swap)

    def test_prop_alignment_and_random_access(self):
        for name in ("park", "park_swap"):
            picture = self.prepared(name)["picture"]
            frames = list(range(96))
            self.assertEqual(picture["clock"]["frames"], len(frames))
            forward = [cartoon.evaluate(picture, frame) for frame in frames]
            shuffled = frames[:]
            Random(14).shuffle(shuffled)
            for frame in [*reversed(frames), *shuffled]:
                with self.subTest(shot=name, frame=frame):
                    state = cartoon.evaluate(picture, frame)
                    self.assertEqual(state, forward[frame])
                    by_instance = {layer["id"].split("/")[0]: layer for layer in state["layers"]}
                    for prop, owner in (("cup", "room.table_top"), ("flower", "juniper.paw_l")):
                        self.assertEqual(by_instance[prop]["world"][4:],
                                         cartoon.socket_world(picture, owner, frame)[4:])

    def test_foreground_occlusion_order(self):
        park, porch = (self.prepared(name)["picture"] for name in ("park", "porch"))
        for frame in range(96):
            with self.subTest(frame=frame):
                ids = [s["id"] for s in cartoon.evaluate(park, frame)["layers"] if s["drawing"]]
                actors = [i for i, key in enumerate(ids) if key.startswith(("milo/", "juniper/", "flower/"))]
                self.assertTrue(all(any(key.startswith(prefix + "/") for key in ids)
                                    for prefix in ("milo", "juniper", "flower")))
                for layer in ("park", "tree", "lamp", "bench", "table"):
                    self.assertLess(ids.index("room/" + layer), min(actors), layer)
                for layer in ("hedge", "hedge_right"):
                    self.assertGreater(ids.index("room/" + layer), max(actors), layer)
                draw = [s["id"] for s in cartoon.evaluate(porch, frame)["layers"] if s["drawing"]]
                self.assertEqual(draw[-1], "room/railing")

    def test_closeup_flattening_error(self):
        picture = self.prepared("park_close")["picture"]
        zoom = cartoon.evaluate(picture, 0)["camera"]["zoom"]
        self.assertEqual(len(picture["camera"]), 1)
        self.assertEqual(zoom, 4)
        self.assertLessEqual(zoom, kit.max_zoom(1920, 960))
        sun, = [shape["poly"] for shape in self.item("sets/park@1")["drawings"]["park"]
                if shape["fill"] == "#ffe28a"]
        self.assertGreater(len(sun), 3)
        points = [(x - 812, y - 92) for x, y in sun]
        error = max(abs(hypot(x, y) - 38) for x, y in points)
        # Check chord interiors too: vertices can lie on the circle even when
        # the flattened polygon misses it between samples.
        for (x, y), (end_x, end_y) in zip(points, points[1:] + points[:1]):
            dx, dy = end_x - x, end_y - y
            length_sq = dx * dx + dy * dy
            if length_sq:
                t = max(0, min(1, -(x * dx + y * dy) / length_sq))
                error = max(error, abs(hypot(x + t * dx, y + t * dy) - 38))
        self.assertLessEqual(error, kit.TOLERANCE + 1e-6)
        self.assertLessEqual(error * zoom * 1920 / 960, 0.5)

    def test_anchor_report_and_world_sockets(self):
        refs = [*kit_art.PIECES, *kit_art.LAYOUTS]
        report = read_json(self.folder / "anchors.json")
        self.assertEqual(report, dict(kit_anchors=1, items={ref: kit.anchors(self.item(ref)) for ref in refs}))
        picture = self.prepared("park")["picture"]
        sockets = report["items"]["sets/park_scene@1"]["sockets"]
        self.assertEqual(sockets["table_top"], [486, 408])
        self.assertEqual(set(sockets), {key.split(".")[1] for key in picture["sockets"] if key.startswith("room.")})
        for name, point in sockets.items():
            with self.subTest(socket=name):
                self.assertEqual(cartoon.socket_world(picture, f"room.{name}", 0)[4:], point)


if __name__ == "__main__":
    unittest.main()
