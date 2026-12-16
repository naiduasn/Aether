"""Multiplane camera behavior at the project, evaluator and backend boundaries."""

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from director import cartoon, cartoon_camera, cartoon_godot, cartoon_thorvg


WIDTH, HEIGHT = 120, 80
OPEN = dict(center=[60, 40], zoom=1)
PAN = dict(center=[80, 50], zoom=1)
PUSH = dict(center=[80, 50], zoom=2)
RIGHTS = dict(license="CC0-1.0", author="Aether contributors", note="Test fixture")


def plan(*shots):
    return dict(cartoon_camera=1, shots=list(shots))


def part(x, y, z, *, parent=None, depth=None):
    result = dict(parent=parent, at=[x, y], z=z, drawing="mark")
    if depth is not None:
        result["depth"] = depth
    return result


def library_item(root, ref, kind, parts, sockets, **fields):
    path = root / cartoon.item_path(ref)[1]
    path.parent.mkdir(parents=True)
    drawing = dict(poly=[[-3, -3], [3, -3], [3, 3], [-3, 3]], fill="#2468aa")
    path.write_text(json.dumps(dict(kind=kind, rights=RIGHTS, drawings=dict(mark=[drawing]),
                                    parts=parts, sockets=sockets, **fields)))


class CartoonParallaxTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "library.json").write_text(json.dumps(dict(cartoon_library=1, title="Test", rights=RIGHTS)))
        library_item(self.root, "sets/room@1", "set", dict(
            far=part(47, 28, -10, depth=0), near=part(30, 12, 4, parent="far", depth=1),
            flat=part(31, 25, -1, parent="far"), table=part(10, 28, -2, parent="far", depth=0.9),
            shelf=part(50, 0, -3, parent="far", depth=0.2),
        ), dict(top=dict(part="table", at=[1, 0]), upper=dict(part="shelf", at=[1, 0])))
        library_item(self.root, "cast/actor@1", "rig", dict(body=part(70, 50, 0)),
                     dict(hand=dict(part="body", at=[-12, 6])), poses={})
        library_item(self.root, "props/cup@1", "prop", dict(cup=part(0, 0, 0, depth=1)), {})
        self.project = dict(
            cartoon=1, title="Parallax test", fps=24, sample_rate=48000, duration_s=1, time_unit="source_frame",
            canvas=dict(width=WIDTH, height=HEIGHT, background="#ffffff"),
            refs=dict(room="sets/room@1", actor="cast/actor@1", cup="props/cup@1"),
            props=dict(cup="room.top"), cues=dict(pickup=7), camera=[dict(at=0, **OPEN)],
            actions=[dict(actor="actor", at=8, joints=dict(body=dict(x=11)))], dialogue=[],
            attachments=[dict(prop="cup", at="pickup", **{"from": "room.top", "to": "actor.hand"}),
                         dict(prop="cup", at=10, **{"from": "actor.hand", "to": "room.upper"})],
            sounds=[dict(id="wind", generator="wind", at=0, frames=24, seed=15, args=dict(seconds=1))],
        )
        self.project["library"] = cartoon.resolve(self.root, self.project, pinned=False)[1].lock()
        self.plan = plan(dict(at=0, parallax=0.75, keys=[OPEN, dict(at=1, ease=4, **PAN), dict(at=6, ease=3, **PUSH)]),
                         dict(at=12, parallax=0.75, keys=[PUSH]))

    def prepare(self, project):
        return cartoon.prepare(self.root, project, WIDTH, HEIGHT)

    def takes(self):
        flat = copy.deepcopy(self.plan)
        for shot in flat["shots"]:
            del shot["parallax"]
        return [cartoon_camera.direct(self.root, self.project, p)[0] for p in (flat, self.plan)]

    def test_depth_response_pan_push_hold_and_cut(self):
        flat, spatial = (self.prepare(p)["picture"] for p in self.takes())
        self.assertEqual(cartoon.evaluate(flat, 0), cartoon.evaluate(spatial, 0))
        pan = cartoon.evaluate(spatial, 5)["projection"]
        self.assertEqual(pan, {"room/far": [1, 0, 0, 1, 15, 7.5], "room/near": [1, 0, 0, 1, -15, -7.5]})
        push = cartoon.evaluate(spatial, 9)["projection"]
        self.assertAlmostEqual(push["room/far"][0], 2 ** -0.75)
        self.assertAlmostEqual(push["room/near"][0], 2 ** 0.75)
        self.assertEqual(push, cartoon.evaluate(spatial, 11)["projection"])
        self.assertEqual(cartoon.evaluate(flat, 12), cartoon.evaluate(spatial, 12))
        self.assertEqual(cartoon.evaluate(flat, 23), cartoon.evaluate(spatial, 23))

    def test_transfers_poses_order_and_sound_use_the_original_world(self):
        flat, spatial = (self.prepare(p) for p in self.takes())
        for field in ("lock", "sound", "schedule"):
            self.assertEqual(flat[field], spatial[field])
        self.assertTrue(spatial["sound"])
        a, b = flat["picture"], spatial["picture"]
        for frame in range(24):
            expected, shown = cartoon.evaluate(a, frame), cartoon.evaluate(b, frame)
            projection = shown.pop("projection", {})
            self.assertEqual(expected, shown)
            for layer in shown["layers"]:
                if layer["id"] not in {"room/near", "room/far"}:
                    self.assertEqual(cartoon.projected_world(layer, projection), layer["world"])
        for frame, socket in ((7, "actor.hand"), (10, "room.upper")):
            live, prior = b, copy.deepcopy(b)
            prior["ownership"]["cup"] = [hold for hold in prior["ownership"]["cup"] if hold["at"] < frame]
            self.assertEqual(cartoon.evaluate(live, frame)["owners"]["cup"], socket)
            self.assertEqual(cartoon.worlds(live, frame)["cup/cup"], cartoon.worlds(prior, frame)["cup/cup"])

    def test_absolute_seek_and_all_adapter_inputs(self):
        flat, spatial = (self.prepare(p)["picture"] for p in self.takes())
        spatial = json.loads(json.dumps(spatial))
        states = [cartoon.evaluate(spatial, f) for f in range(24)]
        godot = cartoon_godot.scene(spatial, WIDTH, HEIGHT, 0, 24)["frames"]
        for f in (23, 5, 0, 9, 12, 11, 5):
            self.assertEqual(cartoon.evaluate(spatial, f), states[f])
            frame = cartoon_godot.scene(spatial, WIDTH, HEIGHT, f, f + 1)["frames"][0]
            self.assertEqual(frame, godot[f])
            self.assertEqual(frame.get("projection"), states[f].get("projection"))
        for f in (0, 5, 9, 12):
            a, b = [cartoon.raster(p, WIDTH, HEIGHT, f) for p in (flat, spatial)]
            self.assertEqual(a == b, f in {0, 12})
            a, b = [list(cartoon_thorvg.scene(p, WIDTH, HEIGHT, range(f, f + 1))) for p in (flat, spatial)]
            self.assertEqual(a[0], b[0])  # same drawing definitions
            self.assertEqual(a[1] == b[1], f in {0, 12})

    def test_keep_preserves_baked_projection_and_explicit_zero_removes_it(self):
        flat, spatial = self.takes()
        preserved, _ = cartoon_camera.direct(self.root, spatial, plan(dict(at=0, keep=True)))
        disabled, _ = cartoon_camera.direct(self.root, spatial, plan(dict(at=0, keep=True, parallax=0)))
        self.assertEqual(spatial["camera"], preserved["camera"])
        a, b = (self.prepare(p)["picture"] for p in (flat, disabled))
        for f in range(24):
            self.assertEqual(cartoon.evaluate(a, f), cartoon.evaluate(b, f))

    def test_invalid_strength_and_baked_anchor(self):
        for strength in (True, -0.01, 1.01, "1", float("nan")):
            with self.subTest(strength=strength), self.assertRaisesRegex(ValueError, "parallax.*strength"):
                cartoon_camera.direct(self.root, self.project, plan(dict(at=0, keep=True, parallax=strength)))
        for replacement in (dict(zoom=0), dict(zoom=float("inf")), dict(center=[60]), dict(strength=False), dict(extra=1)):
            source = copy.deepcopy(self.project)
            source["camera"][0]["parallax"] = dict(dict(OPEN, strength=1), **replacement)
            with self.subTest(replacement=replacement), self.assertRaisesRegex(ValueError, "parallax"):
                self.prepare(source)

    def test_staging_steps_paint_only_and_keeps_props_next_to_their_owner(self):
        project = self.takes()[1]
        control = self.prepare(project)
        self.assertEqual(self.prepare(dict(project, staging=[])), control)
        staged = self.prepare(dict(project, staging=[
            {"set": "room", "at": 9, "z": {"near": 4, "table": -2, "shelf": -3}},
            {"set": "room", "at": 5, "z": {"near": -11, "table": 3, "shelf": 2}},
        ]))
        for field in ("sound", "schedule", "lock"):
            self.assertEqual(staged[field], control[field])
        picture = json.loads(json.dumps(staged["picture"]))
        godot = cartoon_godot.scene(picture, WIDTH, HEIGHT, 0, 24)["frames"]
        for frame in (23, 6, 5, 4, 0, 9, 10, 7, 8, 5):
            with self.subTest(frame=frame):
                a = cartoon.evaluate(control["picture"], frame)
                b = cartoon.evaluate(picture, frame)
                before, after = a.pop("layers"), b.pop("layers")
                self.assertEqual(a, b)
                self.assertCountEqual(before, after)
                ids = [layer["id"] for layer in after]
                staged_front = 5 <= frame < 9
                self.assertEqual(ids.index("room/near") < ids.index("actor/body"), staged_front)
                self.assertEqual(ids.index("room/table") > ids.index("actor/body"), staged_front)
                owner_part = picture["sockets"][b["owners"]["cup"]]["part"]
                self.assertEqual(ids.index("cup/cup"), ids.index(owner_part) + 1)
                self.assertEqual(ids, godot[frame]["order"])
                self.assertEqual(godot[frame], cartoon_godot.scene(picture, WIDTH, HEIGHT, frame, frame + 1)["frames"][0])
                baseline, altered = [list(cartoon_thorvg.scene(p, WIDTH, HEIGHT, [frame]))[1].splitlines()
                                     for p in (control["picture"], picture)]
                self.assertCountEqual(baseline, altered)  # same drawing matrices, different order
                self.assertEqual(baseline != altered, staged_front)

    def test_staging_rejects_ambiguous_or_invalid_keys(self):
        row = {"set": "room", "at": 7, "z": {"near": 3}}
        for staging, message in (
            (None, "expected a list"),
            ([dict(row, set="actor")], "unknown set"),
            ([dict(row, set=[])], "unknown set"),
            ([dict(row, at=24)], "outside"),
            ([dict(row, z={})], "at least one set part"),
            ([dict(row, z={"missing": 1})], "unexpected fields"),
            ([dict(row, z={"near": True})], "finite number"),
            ([dict(row, z={"near": float("inf")})], "finite number"),
            ([row, dict(row, at="pickup")], "two keys for room/near.z at frame 7"),
        ):
            with self.subTest(staging=staging), self.assertRaisesRegex(ValueError, message):
                self.prepare(dict(self.project, staging=staging))

    def test_focus_keeps_the_selected_plane_sharp_and_blends_the_other_edge(self):
        project = dict(self.project, focus=[dict(at=0, depth=0, radius=6), dict(at=1, depth=1, radius=6),
                                            dict(at="pickup", depth=1, radius=0)])
        control = self.prepare(self.project)["picture"]
        picture = self.prepare(project)["picture"]

        def pixel(data, x, y):
            offset = (y * WIDTH + x) * 4
            return data[offset:offset + 4]

        baseline = cartoon.raster(control, WIDTH, HEIGHT, 0)
        far, near = [cartoon.raster(picture, WIDTH, HEIGHT, f) for f in (0, 1)]
        for x, y, sharp, blurred in ((43, 28, far, near), (73, 40, near, far)):
            self.assertEqual(pixel(sharp, x, y), pixel(baseline, x, y))
            self.assertLess(pixel(blurred, x, y)[0], 255)
            self.assertGreater(pixel(blurred, x, y)[0], 36)
            self.assertEqual(pixel(blurred, x, y)[3], 255)
        self.assertEqual(cartoon.raster(picture, WIDTH, HEIGHT, 7), cartoon.raster(control, WIDTH, HEIGHT, 7))
        self.assertEqual(cartoon.raster(picture, WIDTH, HEIGHT, 0), far)

    def test_optics_preserve_contact_projection_and_render_schedule(self):
        project = self.takes()[1]
        control = self.prepare(project)
        focused = self.prepare(dict(project, focus=[dict(at="pickup", depth=1, radius=6)]))
        picture = focused["picture"]
        for field in ("sound", "schedule", "lock"):
            self.assertEqual(control[field], focused[field])
        for f in (6, 7, 9, 10, 23):
            base = cartoon.evaluate(control["picture"], f)
            self.assertEqual(cartoon.evaluate(picture, f), base)
            projections = list(cartoon.aperture_projections(picture, base))
            for projection in projections:
                support = picture["sockets"][base["owners"]["cup"]]["part"]
                self.assertEqual(projection.get("cup/cup"), projection.get(support))
            self.assertEqual(len(projections), 1 if f < 7 else len(cartoon.APERTURE))
        godot = cartoon_godot.scene(picture, WIDTH, HEIGHT, 6, 9)["frames"]
        self.assertEqual([pose["frame"] for pose in godot], [6] + [7] * 9 + [8] * 9)
        self.assertEqual(godot[1:10], cartoon_godot.scene(picture, WIDTH, HEIGHT, 7, 8)["frames"])
        thor = list(cartoon_thorvg.scene(picture, WIDTH, HEIGHT, [6, 7, 8]))
        seek = list(cartoon_thorvg.scene(picture, WIDTH, HEIGHT, [7]))
        self.assertEqual(thor[-1], b"end 19\n")
        self.assertEqual(thor[2:11], seek[1:-1])

    def test_atmosphere_bakes_depth_falloff_without_changing_geometry_or_alpha(self):
        project = dict(self.project, actions=self.project["actions"] + [
            dict(actor="actor", at=2, drawings=dict(body="mark")),
            dict(actor="actor", at=3, drawings=dict(body=None)),
        ])
        path = self.root / cartoon.item_path("sets/room@1")[1]
        room = json.loads(path.read_bytes())
        room["drawings"]["mark"][0]["fill"] = "#2468aa80"
        path.write_text(json.dumps(room))
        project["library"] = cartoon.resolve(self.root, project, pinned=False)[1].lock()
        control = self.prepare(project)
        self.assertEqual(self.prepare(dict(project, focus=[dict(at=0, depth=1, radius=0)],
                                           atmosphere=dict(color="#ffffff", strength=0))), control)
        hazed = self.prepare(dict(project, atmosphere=dict(color="#ffffff", strength=1)))
        a, b = [take["picture"] for take in (control, hazed)]
        for field in ("lock", "sound", "schedule"):
            self.assertEqual(control[field], hazed[field])
        expected = {"room/far": "#ffffff80", "room/near": "#2468aa80", "room/flat": "#92b4d480",
                    "room/table": "#92b4d480", "room/shelf": "#92b4d480",
                    "cup/cup": "#92b4d4", "actor/body": "#92b4d4"}
        for f in (0, 2, 3, 7, 10):
            old, new = [cartoon.evaluate(p, f)["layers"] for p in (a, b)]
            for before, after in zip(old, new, strict=True):
                self.assertEqual(after["id"], before["id"])
                self.assertEqual(after["world"], before["world"])
                if before["drawing"] is None:
                    self.assertIsNone(after["drawing"])
                    continue
                original = a["drawings"][before["drawing"]]["shapes"][0]
                tinted = b["drawings"][after["drawing"]]["shapes"][0]
                self.assertEqual(tinted, dict(original, fill=expected[after["id"]]))

    def test_invalid_optical_settings_are_refused(self):
        row = dict(at=0, depth=0.5, radius=6)
        for focus in (None, [dict(row, depth=True)], [dict(row, radius=float("inf"))], [dict(row, radius=13)],
                      [dict(row, at=24)], [row, dict(row, at=0)]):
            with self.subTest(focus=focus), self.assertRaisesRegex(ValueError, "focus"):
                self.prepare(dict(self.project, focus=focus))
        for atmosphere in (None, dict(color="#ffffff80", strength=0.5), dict(color="#ffffff", strength=-1)):
            with self.subTest(atmosphere=atmosphere), self.assertRaisesRegex(ValueError, "atmosphere"):
                self.prepare(dict(self.project, atmosphere=atmosphere))
