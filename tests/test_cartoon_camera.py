"""Data-only tests for directing a cartoon camera into stepped F0 keys."""

import copy
import json
import math
from pathlib import Path
import random
import shutil
from tempfile import TemporaryDirectory
import unittest

from director import cartoon, cartoon_camera

SOURCE = Path(__file__).resolve().parents[1] / "examples/biscuit/library"
WIDTH, HEIGHT = 960, 540
FRAMES = range(120)


def project(library):
    p = dict(
        cartoon=1, title="camera test", fps=24, sample_rate=48000, duration_s=5,
        time_unit="source_frame", canvas=dict(width=WIDTH, height=HEIGHT, background="#f2dcb3"),
        refs=dict(milo="cast/milo@5", juniper="cast/juniper@4", kitchen="sets/kitchen@1",
                  muffin="props/muffin_left@1", line="dialogue/milo_reply_01@1"),
        props=dict(muffin="milo.paw_l"),
        cues=dict(push=12, cut=40, handoff=80, original_cut=60),
        camera=[dict(at=0, center=[480, 300], zoom=1),
                dict(at="original_cut", center=[510, 320], zoom=1.25),
                dict(at=72, center=[495, 302], zoom=1.5)],
        actions=[
            dict(actor="milo", at=0, pose="stand", joints=dict(root=dict(x=380, y=470))),
            dict(actor="juniper", at=0, pose="smile", joints=dict(root=dict(x=580, y=470))),
            dict(actor="milo", at=16, frames=8, joints=dict(root=dict(x=399), head=dict(angle=8))),
            dict(actor="milo", at=30, frames=6, joints=dict(ear_l=dict(angle=-14))),
            dict(actor="juniper", at=47, frames=8, joints=dict(root=dict(x=500, y=480), head=dict(angle=-12))),
        ],
        attachments=[dict(prop="muffin", at="handoff", **{"from": "milo.paw_l", "to": "juniper.paw_l"})],
        dialogue=[dict(speaker="milo", clip="line", at=84, end=120)],
        sounds=[],
    )
    p["library"] = cartoon.resolve(library, p, pinned=False)[1].lock()
    return p


WIDE = dict(center=[480, 300], zoom=1)
PUSHED = dict(center=[544, 268], zoom=2)
PULLED = dict(center=[512, 284], zoom=1.5)
CLOSE = dict(center=[360, 250], zoom=2.5)


def plan(*shots, **options):
    return dict(cartoon_camera=1, shots=list(shots), **options)


def motion_plan():
    return plan(
        dict(name="wide", at=0, keys=[
            dict(WIDE),
            dict(PUSHED, at="push", offset=-2, ease=8, curve="inout"),
            dict(PUSHED, at=24, ease=3),  # A move whose rounded value never changes.
        ]),
        dict(name="two", at="cut", keys=[
            dict(PUSHED), dict(PULLED, at=54, ease=8, curve="out"),
        ]),
        dict(name="close", at="handoff", keys=[dict(CLOSE)]),
    )


def head_plan(bounds=None, **spec):
    shots = [dict(at=0, keys=[dict(frame=dict(subjects={"milo": "head"}, **spec))]),
             dict(at="cut", keep=True)]
    return plan(*shots, **({"bounds": bounds} if bounds is not None else {}))


def without_camera(data):
    return {key: value for key, value in data.items() if key != "camera"}


def values(camera):
    return (*camera["center"], camera["zoom"])


def view(camera):
    x, y = camera["center"]
    dx, dy = WIDTH / (2 * camera["zoom"]), HEIGHT / (2 * camera["zoom"])
    return x - dx, y - dy, x + dx, y + dy


def clearance(box, shown):
    left, top, right, bottom = shown
    return box[0] - left, box[1] - top, right - box[2], bottom - box[3]


def envelope(boxes):
    left, top, right, bottom = zip(*boxes)
    return min(left), min(top), max(right), max(bottom)


def layer_box(picture, state, layer_ids):
    """Measure the drawn world geometry independently of the camera fitter."""
    boxes = []
    for layer in state["layers"]:
        if layer["id"] not in layer_ids or layer["drawing"] is None:
            continue
        a, b, c, d, tx, ty = layer["world"]
        for shape in picture["drawings"][layer["drawing"]]["shapes"]:
            if "poly" in shape:
                points = [(a * x + c * y + tx, b * x + d * y + ty) for x, y in shape["poly"]]
                xs, ys = zip(*points)
                boxes.append((min(xs), min(ys), max(xs), max(ys)))
            else:
                x, y, rx, ry = shape["ellipse"]
                cx, cy = a * x + c * y + tx, b * x + d * y + ty
                dx = math.sqrt((a * rx) ** 2 + (c * ry) ** 2)
                dy = math.sqrt((b * rx) ** 2 + (d * ry) ** 2)
                boxes.append((cx - dx, cy - dy, cx + dx, cy + dy))
    return envelope(boxes)


def subtree(picture, root):
    parents = {layer["id"]: layer["parent"] for layer in picture["layers"]}

    def belongs(layer):
        while layer is not None and layer != root:
            layer = parents[layer]
        return layer == root

    return {layer for layer in parents if belongs(layer)}


class CartoonCameraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory(prefix="aether-camera-test-")
        cls.addClassCleanup(tmp.cleanup)
        cls.library = Path(tmp.name) / "library"
        shutil.copytree(SOURCE, cls.library)
        cls.source = project(cls.library)
        cls.base = cls.prepare(cls.source)

    @classmethod
    def prepare(cls, p):
        return cartoon.prepare(cls.library, p, WIDTH, HEIGHT)

    def direct(self, p, source=None):
        return cartoon_camera.direct(self.library, self.source if source is None else source, p)

    def picture(self, p):
        return self.prepare(self.direct(p)[0])["picture"]

    def cameras(self, picture, frames=FRAMES):
        return [cartoon.evaluate(picture, f)["camera"] for f in frames]

    def head_data(self):
        picture = self.base["picture"]
        ids = subtree(picture, "milo/head")
        self.assertLessEqual({"milo/ear_l", "milo/ear_r"}, ids)
        states = [cartoon.evaluate(picture, f) for f in range(40)]
        return picture, ids, states

    def assert_safe(self, box, shown, safe):
        width, height = shown[2] - shown[0], shown[3] - shown[1]
        for actual, size in zip(clearance(box, shown), (width, height, width, height)):
            self.assertGreaterEqual(actual + 0.02, safe * size)

    def test_plain_f0_only_camera_changes(self):
        source = copy.deepcopy(self.source)
        original = copy.deepcopy(source)
        p = motion_plan()
        original_plan = copy.deepcopy(p)
        result, _ = self.direct(p, source)
        prepared = self.prepare(result)
        self.assertEqual(source, original)
        self.assertEqual(p, original_plan)
        self.assertNotEqual(result["camera"], original["camera"])
        self.assertEqual(without_camera(result), without_camera(original))
        self.assertTrue(self.base["sound"])
        self.assertEqual(prepared["sound"], self.base["sound"])
        self.assertEqual(prepared["schedule"], self.base["schedule"])
        self.assertEqual(without_camera(prepared["picture"]), without_camera(self.base["picture"]))

    def test_keys_only_at_rounded_changes_and_shot_starts(self):
        result, report = self.direct(motion_plan())
        keys = result["camera"]
        actual = [k["at"] for k in keys]
        starts = {0, 40, 80}
        self.assertEqual(actual[0], 0)
        self.assertTrue(all(type(f) is int for f in actual))
        self.assertEqual(actual, sorted(set(actual)))
        self.assertTrue(all(set(k) == {"at", "center", "zoom"} for k in keys))
        self.assertEqual(report["camera_keys"], len(keys))
        cameras = self.cameras(self.prepare(result)["picture"])
        changed = {f for f in FRAMES[1:] if cameras[f] != cameras[f - 1]}
        self.assertEqual(set(actual), starts | changed)
        self.assertEqual(actual, [0, *range(11, 19), 40, *range(55, 63), 80])

        # Slow easing can also produce a repeated value due to rounding alone.
        rounded = self.picture(plan(dict(at=0, keys=[
            dict(WIDE), dict(WIDE, at=5, ease=10, curve="in", center=[480.01, 300]),
        ])))
        self.assertEqual([k["at"] for k in rounded["camera"]], [0, 13])

    def test_holds_and_cut_boundaries(self):
        cameras = self.cameras(self.picture(motion_plan()))
        for start, end, target in [(0, 10, WIDE), (18, 24, PUSHED), (27, 40, PUSHED),
                                   (40, 54, PUSHED), (62, 80, PULLED), (80, 120, CLOSE)]:
            with self.subTest(hold=(start, end)):
                self.assertEqual(cameras[start:end], [target] * (end - start))
        self.assertEqual([cameras[f] for f in (39, 40, 79, 80)],
                         [PUSHED, PUSHED, PULLED, CLOSE])
        x, y, zoom = zip(*(values(c) for c in cameras[54:63]))
        self.assertEqual(list(x), sorted(x, reverse=True))
        self.assertEqual(list(y), sorted(y))
        self.assertEqual(list(zoom), sorted(zoom, reverse=True))

    def test_curves_move_monotonically_and_land_exactly(self):
        for curve, quarter in [("linear", 0.25), ("in", 0.0625), ("out", 0.4375), ("inout", 0.15625)]:
            with self.subTest(curve=curve):
                p = plan(dict(at=0, keys=[dict(WIDE), dict(PUSHED, at=10, ease=8, curve=curve)]))
                cameras = self.cameras(self.picture(p), range(10, 19))
                self.assertEqual(cameras[0], WIDE)
                self.assertEqual(cameras[-1], PUSHED)
                self.assertEqual(cameras[2], dict(center=[480 + 64 * quarter, 300 - 32 * quarter],
                                                  zoom=round(2 ** quarter, 4)))
                x, y, zoom = zip(*(values(c) for c in cameras))
                self.assertEqual(list(x), sorted(x))
                self.assertEqual(list(y), sorted(y, reverse=True))
                self.assertEqual(list(zoom), sorted(zoom))

    def test_moves_cannot_land_at_or_after_cut_or_next_key(self):
        for ease in (8, 9):
            with self.subTest(ease=ease, boundary="cut"):
                p = plan(dict(at=0, keys=[dict(WIDE), dict(PUSHED, at=32, ease=ease)]),
                         dict(at=40, keep=True))
                with self.assertRaisesRegex(ValueError, r"lands at (40|41).*cut at 40"):
                    self.direct(p)
            with self.subTest(ease=ease, boundary="next key"):
                p = plan(dict(at=0, keys=[dict(WIDE), dict(PUSHED, at=32, ease=ease),
                                           dict(CLOSE, at=40, ease=4)]))
                with self.assertRaisesRegex(ValueError, r"lands at (40|41).*next move"):
                    self.direct(p)

    def test_ease_only_on_later_keys_and_must_be_positive(self):
        with self.assertRaisesRegex(ValueError, "first key opens the shot with no ease"):
            self.direct(plan(dict(at=0, keys=[dict(WIDE, ease=1)])))
        with self.assertRaisesRegex(ValueError, "later key needs an ease of at least 1"):
            self.direct(plan(dict(at=0, keys=[dict(WIDE), dict(PUSHED, at=10, ease=0)])))

    def test_head_subtree_safe_margin_and_headroom_over_motion(self):
        source, ids, states = self.head_data()
        safe, headroom = 0.08, 0.12
        cameras = self.cameras(self.picture(head_plan(held=False, safe=safe, headroom=headroom)), range(40))
        boxes = [layer_box(source, state, ids) for state in states]
        self.assertNotEqual(boxes[0], boxes[-1])
        self.assertLess(boxes[0][1], layer_box(source, states[0], {"milo/head"})[1])
        self.assertEqual(cameras, [cameras[0]] * 40)
        shown = view(cameras[0])
        for f, box in enumerate(boxes):
            with self.subTest(frame=f):
                self.assert_safe(box, shown, safe)
                self.assertGreaterEqual(box[1] - shown[1] + 0.02, (safe + headroom) * (shown[3] - shown[1]))
        self.assertAlmostEqual(min(box[1] for box in boxes) - shown[1],
                               (safe + headroom) * (shown[3] - shown[1]), delta=0.02)

    def test_look_room_follows_sign(self):
        source, ids, states = self.head_data()
        box = envelope(layer_box(source, state, ids) for state in states)
        for look in (-0.2, 0.2):
            with self.subTest(look=look):
                picture = self.picture(head_plan(held=False, look=look, max_zoom=2))
                shown = view(cartoon.evaluate(picture, 0)["camera"])
                left, _, right, _ = clearance(box, shown)
                self.assertAlmostEqual(right - left, look * (shown[2] - shown[0]), delta=0.02)

    def test_framing_includes_held_prop_only_when_requested(self):
        source, ids, states = self.head_data()
        prop_ids = {layer["id"] for layer in source["layers"] if layer["instance"] == "muffin"}
        included = self.cameras(self.picture(head_plan(held=True)), range(40))
        excluded = self.cameras(self.picture(head_plan(held=False)), range(40))
        self.assertNotEqual(included[0], excluded[0])
        for f, state in enumerate(states):
            with self.subTest(frame=f):
                self.assertEqual(state["owners"]["muffin"], "milo.paw_l")
                self.assert_safe(layer_box(source, state, ids | prop_ids), view(included[f]), 0.05)
                self.assert_safe(layer_box(source, state, ids), view(excluded[f]), 0.05)
        self.assertLess(min(clearance(layer_box(source, states[0], prop_ids), view(excluded[0]))), 0)
        self.assertEqual(cartoon.evaluate(source, 80)["owners"]["muffin"], "juniper.paw_l")
        after_handoff = []
        for held in (True, False):
            picture = self.picture(plan(
                dict(at=0, keep=True),
                dict(at="handoff", keys=[dict(frame=dict(subjects={"milo": "head"}, held=held))]),
            ))
            after_handoff.append(self.cameras(picture, range(80, 120)))
        self.assertEqual(*after_handoff)

    def test_framing_clamps_min_and_max_zoom(self):
        natural_head = self.picture(head_plan(held=False))
        max_limited = self.picture(head_plan(held=False, max_zoom=2))
        self.assertGreater(cartoon.evaluate(natural_head, 0)["camera"]["zoom"], 2)
        self.assertEqual(cartoon.evaluate(max_limited, 0)["camera"]["zoom"], 2)

        # Fit from the wider opening spacing, then land after the actors move closer.
        def two_shot(**options):
            framing = dict(subjects={"milo": "head", "juniper": "head"}, held=False, over=[0, 10], **options)
            return plan(dict(at=0, keys=[dict(WIDE), dict(at=54, ease=8, frame=framing)]))

        natural = self.picture(two_shot())
        limited = self.picture(two_shot(min_zoom=3.8))
        self.assertLess(cartoon.evaluate(natural, 62)["camera"]["zoom"], 3.8)
        self.assertEqual(cartoon.evaluate(limited, 62)["camera"]["zoom"], 3.8)

    def test_bounds_contain_the_shown_rectangle(self):
        bounds = [170, 220, 650, 490]
        unbounded = self.picture(head_plan(held=False, max_zoom=2))
        self.assertNotEqual(view(cartoon.evaluate(unbounded, 0)["camera"]), tuple(bounds))
        scoped = head_plan(held=False, max_zoom=2)
        scoped["shots"][0]["keys"][0]["bounds"] = bounds
        bounded = self.picture(scoped)
        self.assertEqual([view(c) for c in self.cameras(bounded, range(40))], [tuple(bounds)] * 40)

    def test_bounds_respect_zoom_limit_and_kept_shots(self):
        bounds = [170, 220, 650, 490]
        with self.assertRaisesRegex(ValueError, "exceeding max_zoom"):
            self.direct(head_plan(held=False, max_zoom=1.9, bounds=bounds))
        with self.assertRaisesRegex(ValueError, "shows past the bounds"):
            self.direct(plan(dict(at=0, keep=True), bounds=bounds))
        with self.assertRaisesRegex(ValueError, "expected bounds"):
            self.direct(plan(dict(at=0, keep=True), bounds=[]))

    def test_impossible_framing_refuses_crop(self):
        with self.assertRaisesRegex(ValueError, "crops its subjects at frame"):
            self.direct(head_plan(held=False, min_zoom=8, max_zoom=8))

    def test_seek_order_and_serialized_output_are_deterministic(self):
        p = motion_plan()
        first = self.direct(p)
        second = self.direct(p)
        self.assertEqual(json.dumps(first, allow_nan=False).encode("utf-8"),
                         json.dumps(second, allow_nan=False).encode("utf-8"))
        picture = self.prepare(first[0])["picture"]
        expected = dict(zip(FRAMES, self.cameras(picture)))
        shuffled = list(FRAMES)
        random.Random(17).shuffle(shuffled)
        for order in (list(reversed(FRAMES)), shuffled):
            self.assertEqual(dict(zip(order, self.cameras(picture, order))), expected)

    def test_retiming_is_local_and_acting_is_identical(self):
        p = motion_plan()
        baseline = self.picture(p)
        p["shots"][1]["keys"][1]["at"] += 3
        edited = self.picture(p)
        changed = {f for f in FRAMES if cartoon.evaluate(baseline, f)["camera"] !=
                   cartoon.evaluate(edited, f)["camera"]}
        self.assertEqual(changed, set(range(55, 65)))
        source = self.base["picture"]
        for f in FRAMES:
            with self.subTest(frame=f):
                expected = without_camera(cartoon.evaluate(source, f))
                self.assertEqual(without_camera(cartoon.evaluate(baseline, f)), expected)
                self.assertEqual(without_camera(cartoon.evaluate(edited, f)), expected)

    def test_keep_copies_original_stepped_values_inside_shot(self):
        p = plan(dict(at=0, keys=[dict(CLOSE)]), dict(at=40, keep=True),
                 dict(at=80, keys=[dict(PUSHED)]))
        cameras = self.cameras(self.picture(p))
        self.assertEqual(cameras[40:80], self.cameras(self.base["picture"], range(40, 80)))
        self.assertEqual([cameras[f] for f in (39, 40, 59, 60, 71, 72, 79, 80)], [
            CLOSE, WIDE, WIDE, dict(center=[510, 320], zoom=1.25),
            dict(center=[510, 320], zoom=1.25), dict(center=[495, 302], zoom=1.5),
            dict(center=[495, 302], zoom=1.5), PUSHED,
        ])

    def test_keep_preserves_full_original_precision(self):
        source = copy.deepcopy(self.source)
        source["camera"][1].update(center=[510.12345, 320.54321], zoom=1.234567)
        p = plan(dict(at=0, keys=[dict(CLOSE)]), dict(at=40, keep=True))
        result, _ = self.direct(p, source)
        original = self.prepare(source)["picture"]
        kept = self.prepare(result)["picture"]
        self.assertEqual(cartoon.evaluate(kept, 60)["camera"], cartoon.evaluate(original, 60)["camera"])
        self.assertEqual(self.cameras(kept, range(40, 120)), self.cameras(original, range(40, 120)))

    def test_validation_refuses_malformed_plans(self):
        def single(**key_fields):
            return plan(dict(at=0, keys=[dict(WIDE, **key_fields)]))

        cases = [
            (dict(single(), surprise=True), "unknown fields"),
            (plan(dict(at=0, keep=True, surprise=True)), "shots"),
            (single(surprise=True), "expected at"),
            (head_plan(held=False, surprise=True), "frame takes"),
            (plan(dict(at=0, keys=[dict(frame=dict(subjects={"missing": "head"}))])), "unknown actor"),
            (plan(dict(at=0, keys=[dict(frame=dict(subjects={"milo": "missing"}))])), "has no part"),
            (plan(dict(at=1, keep=True)), "shots must start at frame 0"),
            (plan(*(dict(at=f, keep=True) for f in (0, 50, 40))), "and increase"),
            (plan(*(dict(at=f, keep=True) for f in (0, 40, 40))), "and increase"),
            (single(at="undefined"), "not a known cue"),
            (single(curve="bouncy"), "curve must be one of"),
        ]
        for p, error in cases:
            with self.subTest(plan=p):
                with self.assertRaisesRegex(ValueError, error):
                    self.direct(p)

    def test_validation_refuses_unknown_defaults_on_explicit_shot(self):
        p = plan(dict(at=0, keys=[dict(WIDE)]), defaults=dict(surprise=True))
        with self.assertRaises(ValueError):
            self.direct(p)

    def test_validation_refuses_empty_shot_keys(self):
        with self.assertRaises(ValueError):
            self.direct(plan(dict(at=0, keys=[])))

    def test_validation_refuses_wrong_types_with_value_error(self):
        cases = [
            plan(dict(at=0, keys=[dict(WIDE)]), defaults=[]),
            plan(dict(at=0, keys=[dict(frame="x")])),
            plan(dict(at=0, keys=[dict(WIDE), dict(WIDE, at=10, ease=4, curve=[1])])),
            plan(dict(at=0, keys=[dict(center=[480, 270])])),
            plan(dict(at=0, keys=[dict(center=[480, 270], zoom=1e-6)])),
            plan(dict(at=0, keep=1)),
            dict(plan(dict(at=0, keep=True)), cartoon_camera=True),
            plan(dict(at=0, keys=[dict(frame=dict(subjects={"milo": []}))])),
        ]
        for p in cases:
            with self.subTest(plan=p), self.assertRaises(ValueError):
                self.direct(p)

    def test_cut_report_distinguishes_jump_from_changed_framing(self):
        _, report = self.direct(motion_plan())
        cuts = report["cuts"]
        self.assertEqual([cut["frame"] for cut in cuts], [40, 80])
        self.assertEqual([cut["jump"] for cut in cuts], [True, False])
        self.assertEqual((cuts[0]["zoom_ratio"], cuts[0]["center_shift"]), (1.0, 0.0))


if __name__ == "__main__":
    unittest.main()
