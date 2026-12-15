"""Data-only SVG import checks. Build the helper to enable geometry tests."""
import unittest

from director import cartoon_art as art

RIGHTS = dict(author="Aether contributors", license="CC0-1.0", note="Original test fixture")
BACK = """<g id="tray" transform="translate(10 5)">
<circle id="pivot_tray" display="none" cx="2" cy="1" r="1"/>
<rect id="board" x="2" y="1" width="20" height="3" fill="#da7"/>
</g>"""
FRONT = """<g id="cup" transform="translate(20 4)">
<g transform="scale(2 1)">
<circle id="pivot_cup" display="none" cx="1" cy="2" r="1"/>
<circle id="socket_grip" display="none" cx="4" cy="1" r="1"/>
<path id="body" fill="#963" d="M0 0 Q5 -5 10 0 A5 5 0 0 1 20 0L20 5L0 5Z"/>
<path id="accent" d="M1 1 C3 3 6 3 9 1" fill="none" stroke="#aa1122"
 stroke-width="1" stroke-linecap="round" stroke-opacity="0.5"/>
</g></g>"""


def svg(content):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 100 50">'
            + content + '</svg>').encode()


class Preflight(unittest.TestCase):
    def test_anchors_and_ids(self):
        xml, layers = art.preflight(svg(BACK + FRONT))
        self.assertNotIn(b"display", xml)
        self.assertEqual(layers, {"tray": ["pivot_tray", "board"],
                                  "cup": ["pivot_cup", "socket_grip", "body", "accent"]})

    def test_refuse_before_helper(self):
        for bad in [BACK + BACK, FRONT.replace("pivot_cup", "origin"), BACK.replace("pivot_tray", "pivot_x"),
                    BACK.replace("board", "socket_hand"), BACK.replace('id="board"', ''),
                    BACK.replace("#da7", "url(#remote)"), BACK.replace("<rect", '<rect style="fill:red"'),
                    BACK.replace("<rect", '<rect onclick="x"'), BACK.replace("<rect", '<rect opacity=".5"'),
                    '<g id="a"><image href="file:///x"/></g>', '<script/>', '<use/>', '<text/>',
                    BACK.replace('width="20"', 'width="NaN"'), '<g>' * 35 + BACK + '</g>' * 35]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                art.preflight(svg(bad))
        for data in [b'<!DOCTYPE svg>' + svg(BACK), b'<?xml-stylesheet?>' + svg(BACK), b' ' * (2**20 + 1)]:
            with self.assertRaises(ValueError):
                art.preflight(data)

    def test_metadata_required(self):
        with self.assertRaisesRegex(ValueError, "license"):
            art.import_art(svg(BACK), dict(RIGHTS, license=""))
        with self.assertRaisesRegex(ValueError, "single-layer"):
            art.import_art(svg(BACK + FRONT), RIGHTS, "prop")


@unittest.skipUnless(art.HELPER.is_file(), "build director/svg_art per director/cartoon_art.md")
class Geometry(unittest.TestCase):
    def test_layers(self):
        item = art.import_art(svg(BACK + FRONT), RIGHTS)
        self.assertEqual(item, art.import_art(svg(BACK + FRONT), RIGHTS))
        self.assertEqual(item["parts"]["cup"], dict(parent="tray", at=[20, 0], z=1, drawing="cup"))
        self.assertEqual(item["sockets"]["grip"], dict(part="cup", at=[12, -2]))
        self.assertEqual(item["drawings"]["tray"][0]["poly"], [[0, 0], [40, 0], [40, 6], [0, 6]])
        cup = item["drawings"]["cup"]
        self.assertEqual([s["fill"] for s in cup], ["#996633", "#aa112280"])
        self.assertGreater(len(cup[0]["poly"]), 12)
        self.assertIn("SHA-256", item["rights"]["note"])
        reordered = art.import_art(svg(FRONT + BACK), RIGHTS)
        self.assertEqual(item["drawings"], reordered["drawings"])
        self.assertEqual(reordered["parts"]["tray"]["at"], [-20, 0])
        self.assertEqual(art.import_art(svg(FRONT), RIGHTS, "prop")["parts"]["cup"]["at"], [0, 0])

    def test_no_partial_art(self):
        for path in ["M0 0L2 2L0 2L2 0Z", "M0 0L1", "M0 0L1 1L0 1Z M4 4L5 5L4 5Z", "M0 0L1 1L0 1Z?", "M0 0L1 1L0 1Z M0"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                art.import_art(svg(BACK.replace("<rect ", f'<path d="{path}" ').replace(
                    'x="2" y="1" width="20" height="3"', '')), RIGHTS)
        with self.assertRaises(ValueError):
            art.import_art(svg(BACK.replace("translate(10 5)", "oops(2)")), RIGHTS)

    def test_listener_turns(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from director import cartoon
        from examples.biscuit import listener_art as listener

        with TemporaryDirectory() as tmp:
            library = Path(tmp) / "cast_test"
            listener.write_library(library)
            actions = []
            for i, actor in enumerate(listener.CAST):
                rig = listener.listener(actor)
                for view in listener.VIEWS:
                    for eye in ("eyes_down", "eyes_front", "eyes_back", "eyes_closed", "eyes_wide", "eyes_half"):
                        for mouth in "abcdefx":
                            cartoon.motion({"drawings": listener.bundle(view, eye, "mouth_" + mouth)}, rig["parts"],
                                           lambda d, _: self.assertIn(d, rig["drawings"]), actor)
                actions.append(dict(actor=actor, at=0, joints={"root": {"x": 350 + i * 260, "y": 375}}))
                for frame, view, eye in [(10, "quarter", "eyes_half"), (12, "front", "eyes_closed"),
                                         (14, "front", "eyes_wide"), (32, "quarter", "eyes_back"),
                                         (36, "profile", "eyes_front")]:
                    actions.append(dict(actor=actor, at=frame, drawings=listener.bundle(view, eye)))
                actions.extend(listener.double_take(actor, 42 + 4 * i, hold=8 + 4 * i))
            project = dict(cartoon=1, title="Listener head turns", fps=24, sample_rate=48000,
                           duration_s=4, time_unit="source_frame", canvas=dict(width=960, height=540, background="#fffafa"),
                           refs={a: f"cast/{a}_listener@1" for a in listener.CAST}, props={}, cues={},
                           camera=[dict(at=0, center=[480, 270], zoom=1)], actions=actions, attachments=[], dialogue=[],
                           sounds=[])
            project["library"] = cartoon.prepare(library, project, 960, 540, pinned=False)["lock"]
            picture = cartoon.prepare(library, project, 960, 540)["picture"]
            states = [cartoon.evaluate(picture, f) for f in range(96)]
            for f in reversed(range(96)):
                self.assertEqual(states[f], cartoon.evaluate(picture, f))
                self.assertEqual([s["world"] for s in states[f]["layers"]], [s["world"] for s in states[0]["layers"]])
            self.assertEqual(states[0]["layers"], states[36]["layers"])
            self.assertEqual(states[0]["layers"], states[95]["layers"])
            def eyes(actor, f):
                return next(s["drawing"] for s in states[f]["layers"] if s["id"] == actor + "/eyes")
            self.assertEqual(eyes("milo", 48), "milo/eyes_wide_front")
            self.assertEqual(eyes("juniper", 48), "juniper/eyes_back")
            self.assertEqual(eyes("juniper", 52), "juniper/eyes_wide_front")
            for actor in listener.CAST:
                for key, drawing in listener.bundle("front", "eyes_closed").items():
                    row = next(r for r in states[12]["layers"] if r["id"] == actor + "/" + key)
                    self.assertEqual(row["drawing"], actor + "/" + drawing)

    def test_acting_demo(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from director import cartoon, cartoon_acting as acting
        from examples.biscuit import acting_demo

        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "demo"
            acting_demo.write(folder)
            root = folder / "library"
            source = json.loads((folder / "source.json").read_text())
            original = json.loads((folder / "expanded.json").read_text())
            report = json.loads((folder / "report.json").read_text())
            self.assertEqual((original, report), acting.expand(root, source))
            self.assertEqual([(b["start"], b["end"]) for b in report["beats"]], [(4, 34), (12, 55)])
            for name in acting.load_beats()["clips"]:
                for actor in source["refs"]:
                    take = dict(source, actions=source["actions"][:2] + [dict(actor=actor, beat=name, at=6)])
                    _, one = acting.expand(root, take)
                    self.assertEqual(one["beats"][0]["absent"], [])
            source["actions"][2]["at"] += 6
            edited, _ = acting.expand(root, source)
            first, second = [cartoon.prepare(root, p, 960, 540)["picture"] for p in (original, edited)]
            changed = set()
            for f in range(96):
                a, b = [cartoon.evaluate(pic, f)["layers"] for pic in (first, second)]
                for old, new in zip(a, b):
                    if old != new:
                        self.assertTrue(old["id"].startswith("milo/"))
                        self.assertNotIn(old["id"].split("/")[1], ("root", "foot_f", "foot_b"))
                        changed.add(f)
            self.assertTrue(changed and changed <= set(range(4, 41)))
