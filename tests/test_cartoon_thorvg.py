"""F2 ThorVG adapter: constrained SVG, scene stream and refusals always; real linked runtime checks when installed.

    export PYTHONPATH="$PWD:$PWD/resonance/src"
    uv run --frozen --project resonance python -B -m director.cartoon_thorvg install   # once per worker
    uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_thorvg -v

Runtime tests skip, and say so, when no verified runtime is installed. AETHER_THORVG_REQUIRED=1 turns that skip
into a failure on workers that must have it.
"""

from contextlib import redirect_stderr
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
from xml.etree import ElementTree as ET

import numpy as np

from director import cartoon, cartoon_thorvg as tv

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/biscuit"
W, H = 320, 180

try:
    tv.runtime()
    MISSING = None
except tv.Unavailable as e:
    MISSING = str(e)
    if os.environ.get("AETHER_THORVG_REQUIRED") == "1":
        raise


def picture():
    return cartoon.prepare(FIXTURE / "library", json.loads((FIXTURE / "biscuit.json").read_text()), W, H)["picture"]


class Svg(unittest.TestCase):
    def test_subset_to_shapes(self):
        art = b"""<?xml version="1.0"?><!-- ok --><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">
          <g id="a"><ellipse cx="0" cy="-1.5" rx="4" ry="2" fill="#8B5a33"/><circle cx="1" cy="2" r="3" fill="#abc"
          fill-opacity="0.5"/></g><rect x="1" y="2" width="3" height="4" fill="#000000"/>
          <polygon points="0,0 4,0 4,4" fill="#ffffff"/><path d="M0 0 l4 0 V4 h-4 z" fill="#010203"/></svg>"""
        self.assertEqual(tv.svg(art), [
            {"ellipse": [0.0, -1.5, 4.0, 2.0], "fill": "#8b5a33"},
            {"ellipse": [1.0, 2.0, 3.0, 3.0], "fill": "#aabbcc80"},
            {"poly": [[1.0, 2.0], [4.0, 2.0], [4.0, 6.0], [1.0, 6.0]], "fill": "#000000"},
            {"poly": [[0.0, 0.0], [4.0, 0.0], [4.0, 4.0]], "fill": "#ffffff"},
            {"poly": [[0.0, 0.0], [4.0, 0.0], [4.0, 4.0], [0.0, 4.0]], "fill": "#010203"}])

    def test_path_coordinate_modes(self):
        points = [[1.25, -2], [4.25, -2], [4.25, 1], [2, 1], [2, -1]]
        for path in ("M1.25e0,-2E0 4.25,-2\nL4.25,1 H+2 V-1 Z",
                     "m1.25,-2 3,0\nl0,3 h-2.25 v-2 z"):
            with self.subTest(path=path):
                self.assertEqual(tv.svg_path(path, "path"), points)

    def test_fill_opacity_boundaries(self):
        element = ET.Element("path", fill=" #AbC ")
        self.assertEqual(tv.svg_fill(element, "path"), "#aabbcc")
        for opacity, fill in [("0", "#aabbcc00"), ("1", "#aabbcc"), (".5e0", "#aabbcc80")]:
            with self.subTest(opacity=opacity):
                element.set("fill-opacity", opacity)
                self.assertEqual(tv.svg_fill(element, "path"), fill)
        for opacity in ("-.001", "1.001"):
            with self.subTest(opacity=opacity), self.assertRaisesRegex(ValueError, "fill-opacity"):
                element.set("fill-opacity", opacity)
                tv.svg_fill(element, "path")

    def test_nested_groups_keep_paint_order(self):
        art = b'''<svg xmlns="http://www.w3.org/2000/svg">
          <g id="outer"><g id="inner"><polygon points=".5e1,+2 6,2&#x9;6,3" fill="#AbC"/></g>
          <circle cx="1" cy="2" r="3" fill="#def"/></g>
        </svg>'''
        self.assertEqual(tv.svg(art), [
            {"poly": [[5, 2], [6, 2], [6, 3]], "fill": "#aabbcc"},
            {"ellipse": [1, 2, 3, 3], "fill": "#ddeeff"},
        ])

    def test_refuses_invalid_structure_and_geometry(self):
        head = b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="urn:other">'
        for body, why in [
            (b'<g><svg/></g>', "unsupported element"),
            (b'<g>text</g>', "text content"),
            (b'<g/>text', "text content"),
            (b'<circle cx="0" cy="0" r="1" fill="#abc"><g/></circle>', "shapes have no children"),
            (b'<polygon points="0,0 2,0 2" fill="#abc"/>', "odd number of coordinates"),
            (b'<polygon points="0,0 2,0" fill="#abc"/>', "at least three points"),
            (b'<ellipse cx="0" cy="0" rx="2" fill="#abc"/>', "missing geometry attributes"),
            (b'<circle cx="0" r="1" fill="#abc"/>', "missing geometry attributes"),
            (b'<rect x="0" y="0" height="1" fill="#abc"/>', "missing geometry attributes"),
            (b'<polygon fill="#abc"/>', "at least three points"),
            (b'<path fill="#abc"/>', "at least three points"),
            (b'<path d="M0 0 L1 x" fill="#abc"/>', "L needs x y"),
            (b'<path d="M0 0 L1 @" fill="#abc"/>', "unreadable path data"),
            (b'<path d="0 0 L1 0 L1 1" fill="#abc"/>', "path must start with M"),
            (b'<g x:otherhref="#a"/>', "references"),
            (b'<g id="\xff"/>', "must be UTF-8"),
            (b'<g></path>', "mismatched tag"),
        ]:
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, why):
                tv.svg(head + body + b'</svg>')
        with self.assertRaisesRegex(ValueError, "unsupported element"):
            tv.svg(b'<g xmlns="http://www.w3.org/2000/svg"><svg/></g>')

    def test_path_rejects_initial_lineto(self):
        # A leading L supplies vertices without ever performing the required moveto.
        with self.assertRaises(ValueError):
            tv.svg_path("L0 0 1 0 1 1", "path")

    def test_path_rejects_trailing_command_without_coordinates(self):
        # The token loop reaches EOF after reading the last L without checking its operands.
        with self.assertRaises(ValueError):
            tv.svg_path("M0 0 L1 0 L1 1 L", "path")

    def test_svg_rejects_non_utf8_document(self):
        # ElementTree auto-detects UTF-16 when the adapter passes it the raw bytes.
        art = '<svg xmlns="http://www.w3.org/2000/svg"><circle cx="0" cy="0" r="1" fill="#abc"/></svg>'
        with self.assertRaises(ValueError):
            tv.svg(art.encode("utf-16"))

    def test_refusals(self):
        head = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="http://www.w3.org/1999/xlink">'
        for body, why in [
            ('<image x:href="http://e/x.png"/>', "references"),
            ('<use href="#a"/>', "references"),
            ('<rect x="0" y="0" width="1" height="1" fill="url(#g)"/>', "references"),
            ('<script>alert(1)</script>', "unsupported element"),
            ('<style>rect{}</style>', "unsupported element"),
            ('<text>hi</text>', "unsupported element"),
            ('<path d="M0 0 C1 1 2 2 3 3 Z" fill="#000"/>', "curves"),
            ('<path d="M0 0 L1 0 L1 1 Z M2 2 L3 2 L3 3 Z" fill="#000"/>', "one subpath"),
            ('<rect x="0" y="0" width="1" height="1" fill="red"/>', "unsupported fill"),
            ('<rect x="0" y="0" width="1" height="1" fill="none"/>', "unsupported fill"),
            ('<rect x="0" y="0" width="1" height="1"/>', "fill is required"),
            ('<rect x="0" y="0" width="1px" height="1" fill="#000"/>', "plain number"),
            ('<rect x="0" y="0" width="1" height="1" fill="#000" stroke="#000"/>', "unsupported attribute"),
            ('<rect x="0" y="0" width="1" height="1" fill="#000" transform="scale(2)"/>', "unsupported attribute"),
            ('<g clip-path="url(#c)"/>', "references"),
            ('<rect x="0" y="0" width="1" height="1" fill="#000" onclick="x()"/>', "unsupported attribute"),
            ('<ellipse cx="0" cy="0" rx="0" ry="1" fill="#000"/>', "radii must be positive"),
            ('<ellipse cx="0" cy="0" rx="nan" ry="1" fill="#000"/>', "plain number"),
        ]:
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, why):
                tv.svg((head + body + "</svg>").encode())
        for data, why in [(b'<!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg"/>', "DOCTYPE"),
                          (b'<svg/>', "unsupported element"), (b'<svg', "svg"), (b' ' * (1 << 20) + b'x', "1 MiB")]:
            with self.subTest(data=data[:40]), self.assertRaisesRegex(ValueError, why):
                tv.svg(data)


class Scene(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picture = picture()

    def test_stream_poses_through_director(self):
        text = b"".join(tv.scene(self.picture, W, H, [220])).decode().split("\n")
        self.assertEqual(text[0], f"aether-thorvg 1 {W} {H}")
        frame = text.index(next(t for t in text if t.startswith("f ")))
        state = cartoon.evaluate(self.picture, 220)
        drawn = [layer for layer in state["layers"] if layer["drawing"] is not None]
        self.assertEqual(text[frame], f"f 242 220 179 {len(drawn)}")
        names = sorted(self.picture["drawings"])
        self.assertEqual(text[-2:], ["end 1", ""])
        self.assertEqual([names[int(t.split()[1])] for t in text[frame + 1:-2]], [layer["drawing"] for layer in drawn])

    def test_stream_matrices_round_trip_at_both_sizes(self):
        cameras = json.loads((FIXTURE / "expected.json").read_text())
        drawings = self.picture["drawings"]
        pic = dict(self.picture, drawings={key: drawings[key] for key in sorted(drawings, reverse=True)})
        indices = {key: index for index, key in enumerate(sorted(drawings))}
        frames = [167, 168, 220]
        for width, height in [(960, 540), (1920, 1080)]:
            head, *stream, end = tv.scene(pic, width, height, frames)
            self.assertEqual(head.splitlines()[0], f"aether-thorvg 1 {width} {height}".encode())
            self.assertEqual(end, b"end 3\n")
            for frame, chunk in zip(frames, stream, strict=True):
                with self.subTest(frame=frame, width=width, height=height):
                    camera = cameras[str(frame)]["camera"]
                    cx, cy = camera["center"]
                    scale = width / pic["canvas"]["width"] * camera["zoom"]
                    view = [scale, 0, 0, scale, width / 2 - scale * cx, height / 2 - scale * cy]
                    layers = [layer for layer in cartoon.evaluate(pic, frame)["layers"] if layer["drawing"] is not None]
                    header, *lines = chunk.decode().splitlines()
                    self.assertEqual(header, f"f 242 220 179 {len(layers)}")
                    self.assertEqual(len(lines), len(layers))
                    for layer, line in zip(layers, lines):
                        tag, index, *matrix, mask = line.split()
                        self.assertEqual((tag, int(index), mask), ("l", indices[layer["drawing"]], "-1"), layer["id"])
                        self.assertEqual(list(map(float, matrix)), cartoon.mul(view, layer["world"]), layer["id"])

    def test_stream_drawing_counts_coordinates_and_rgba(self):
        ellipse = {"ellipse": [0.12345678901234568, -2.5, 3.25, 1e-10], "fill": "#12345678"}
        triangle = {"poly": [[-0.75, 1], [2, 3.5], [4.5, -6]], "fill": "#abcdef"}
        square = {"poly": [[0, 0], [1, 0], [1, 1], [0, 1]], "fill": "#fedcba09"}
        drawings = {key: dict(shapes=shapes, sha256=cartoon.digest(shapes))
                    for key, shapes in [("z", [square]), ("a", [ellipse, triangle])]}
        pic = dict(self.picture, drawings=drawings)
        drawing_chunk, end = tv.scene(pic, W, H, [])
        self.assertEqual(end, b"end 0\n")
        header, first, e, p, second, q = drawing_chunk.decode().splitlines()
        self.assertEqual((header, first, second), (f"aether-thorvg 1 {W} {H}", "d 0 2", "d 1 1"))
        self.assertEqual(e.split()[0], "e")
        self.assertEqual(list(map(float, e.split()[1:-4])), ellipse["ellipse"])
        self.assertEqual(e.split()[-4:], ["18", "52", "86", "120"])
        for line, shape, rgba in [(p, triangle, [171, 205, 239, 255]), (q, square, [254, 220, 186, 9])]:
            with self.subTest(line=line):
                tag, count, *values = line.split()
                self.assertEqual((tag, int(count)), ("p", len(shape["poly"])))
                self.assertEqual(list(map(float, values[:-4])), [v for point in shape["poly"] for v in point])
                self.assertEqual(list(map(int, values[-4:])), rgba)

    def test_stream_preserves_frame_order_and_duplicates(self):
        _, first, middle, last, _ = tv.scene(self.picture, W, H, [220, 0, 220])
        _, frame_zero, _ = tv.scene(self.picture, W, H, [0])
        _, frame_220, _ = tv.scene(self.picture, W, H, [220])
        self.assertNotEqual(frame_zero, frame_220)
        self.assertEqual([first, middle, last], [frame_220, frame_zero, frame_220])

    def test_stream_preflights_aperture_sample_limit(self):
        focused = dict(self.picture, focus=[[167, dict(depth=0, radius=12)], [168, dict(depth=0, radius=0)]])
        with mock.patch.object(tv, "MAX_SAMPLES", 10):
            self.assertEqual(list(tv.scene(focused, W, H, [166, 167]))[-1], b"end 10\n")
            with self.assertRaisesRegex(ValueError, "exceeds 10 samples"):
                next(tv.scene(focused, W, H, [166, 167, 168]))

    def test_refuses_unsupported_art_size_and_tampering(self):
        bad = json.loads(json.dumps(self.picture))
        key = sorted(bad["drawings"])[0]
        bad["drawings"][key]["shapes"][0] = {"path": "M0 0", "fill": "#000000"}
        with self.assertRaisesRegex(ValueError, "fields"):
            b"".join(tv.scene(bad, W, H, [0]))
        bad = json.loads(json.dumps(self.picture))
        bad["drawings"][key]["shapes"][0]["fill"] = "#123456"
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            b"".join(tv.scene(bad, W, H, [0]))
        for w, h in [(W, H + 1), (0, 0), (W * 1.0, H)]:
            with self.assertRaises(ValueError):
                b"".join(tv.scene(self.picture, w, h, [0]))
        with self.assertRaisesRegex(ValueError, "outside"):
            b"".join(tv.scene(self.picture, W, H, [360]))

    def test_identity_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"AETHER_THORVG_HOME": tmp}):
            with self.assertRaises(tv.Unavailable):
                tv.identity()
            path = Path(tmp) / "picture.json"
            path.write_text(json.dumps(self.picture))
            for args in (["render", path, 160, 90, 0, 1], ["hashes", path, 160, 90, 0], ["probe"]):
                out = subprocess.run([sys.executable, "-B", "-m", "director.cartoon_thorvg", *map(str, args)],
                                     cwd=ROOT, capture_output=True, env=dict(os.environ, AETHER_THORVG_HOME=tmp))
                self.assertEqual((out.returncode, out.stdout), (3, b""), args)
                self.assertIn(b"unavailable", out.stderr)


@unittest.skipIf(MISSING, f"no ThorVG runtime: {MISSING}")
class Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picture = picture()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.tmp.name) / "picture.json"
        cls.path.write_text(json.dumps(cls.picture))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-m", "director.cartoon_thorvg", *map(str, args)], cwd=ROOT,
                              capture_output=True)

    def frames(self, frames, w=W, h=H):
        return list(tv.rgba_frames(self.picture, w, h, frames))

    def image(self, data, w=W, h=H):
        return np.frombuffer(data, np.uint8).reshape(h, w, 4).astype(int)

    def test_empty_frame_stream_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least one frame"):
            self.frames([])

    def test_cli_bytes_identity_and_fresh_seeks(self):
        out = self.cli("render", self.path, W, H, 166, 170)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(out.stdout), 4 * W * H * 4)
        frames = [out.stdout[i * W * H * 4:(i + 1) * W * H * 4] for i in range(4)]
        for f in (167, 168):  # a fresh process seeking straight to the frame draws the same bytes
            one = self.cli("render", self.path, W, H, f, f + 1).stdout
            self.assertEqual(one, frames[f - 166])
        self.assertTrue(all(self.image(f)[..., 3].min() == 255 for f in frames))
        self.assertEqual(len(tv.identity()), 64)

    def test_full_range_and_shuffled_seeks_match(self):
        full = [sha256(f).hexdigest() for f in self.frames(range(360), 96, 54)]
        order = list(range(360))
        random.Random(13).shuffle(order)
        shuffled = dict(zip(order, (sha256(f).hexdigest() for f in self.frames(order, 96, 54))))
        self.assertEqual([shuffled[f] for f in range(360)], full)
        self.assertEqual([sha256(f).hexdigest() for f in self.frames(range(192, 264), 96, 54)], full[192:264])

    def test_resolves_mixed_aperture_groups_to_source_frames(self):
        path = Path(self.tmp.name) / "focus.json"
        focused = dict(self.picture, focus=[[167, dict(depth=0, radius=12)], [168, dict(depth=0, radius=0)]])
        path.write_text(json.dumps(focused))
        full = self.cli("render", path, W, H, 166, 169)
        flat = self.cli("render", self.path, W, H, 166, 169)
        size = W * H * 4
        self.assertEqual(full.returncode, 0, full.stderr)
        self.assertEqual(flat.returncode, 0, flat.stderr)
        self.assertEqual(len(full.stdout), 3 * size)
        for index, frame in enumerate(range(166, 169)):
            span = slice(index * size, (index + 1) * size)
            one = self.cli("render", path, W, H, frame, frame + 1)
            self.assertEqual(one.returncode, 0, one.stderr)
            self.assertTrue(one.stdout == full.stdout[span], frame)
            self.assertEqual(full.stdout[span] == flat.stdout[span], frame != 167, frame)

    def test_matches_synthetic_poses_owners_camera_and_order(self):
        # Rasterizers differ only at anti-aliased edges. Wrong poses, owners, camera or order change whole regions.
        for f in (167, 168, 220, 236, 240):
            ours = self.image(self.frames([f])[0])
            ref = self.image(cartoon.raster(self.picture, W, H, f))
            wrong = (np.abs(ours - ref).max(-1) > 32).mean()
            self.assertLess(wrong, .01, f)
        # Negative controls prove the metric sees ownership and stacking: keep the biscuit on the plate past the
        # pickup at 168, or paint frame 240 (after the hide at 236) in reverse order.
        stuck = json.loads(json.dumps(self.picture))
        stuck["ownership"]["biscuit"] = stuck["ownership"]["biscuit"][:1]
        bad = self.image(next(tv.rgba_frames(stuck, W, H, [220])))
        self.assertGreater((np.abs(bad - self.image(cartoon.raster(self.picture, W, H, 220))).max(-1) > 32).mean(),
                           .002)
        text = b"".join(tv.scene(self.picture, W, H, [240])).decode().rstrip("\n").split("\n")
        end = text.pop()
        f = next(i for i, t in enumerate(text) if t.startswith("f "))
        text[f + 2:] = text[:f + 1:-1]  # keep the backdrop layer first, reverse the rest
        text.append(end)
        binary, _ = tv.runtime()
        out = subprocess.run([str(binary), "render"], input="\n".join(text).encode(), capture_output=True, check=True)
        self.assertGreater((np.abs(self.image(out.stdout) - self.image(cartoon.raster(self.picture, W, H, 240)))
                            .max(-1) > 32).mean(), .02)

    def test_matrix_mapping_and_alpha_pixels(self):
        width, height = 16, 16
        scene = b"""aether-thorvg 1 16 16
d 0 1
p 4 0 0 1 0 1 1 0 1 220 99 35 255
d 1 1
e 1 -1 2 3 220 99 35 255
d 2 1
p 4 1 2 7 2 7 5 1 5 220 99 35 255
d 3 1
p 4 0 0 1 0 1 1 0 1 220 99 35 128
f 19 71 151 1
l 0 6 0 0 4 3 5 -1
f 19 71 151 1
l 1 2 0 0 1 6 8 -1
f 19 71 151 1
l 2 0 1 -1 0 11 3 -1
f 19 71 151 1
l 3 6 0 0 4 3 5 -1
end 4
"""
        binary, _ = tv.runtime()
        out = subprocess.run([str(binary), "render"], input=scene, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(out.stdout), 4 * width * height * 4)
        scaled, ellipse, rotated, translucent = np.frombuffer(out.stdout, np.uint8).reshape(4, height, width, 4)
        back, fill = [19, 71, 151, 255], [220, 99, 35, 255]

        for frame, x, y in [(scaled, slice(3, 9), slice(5, 9)), (rotated, slice(6, 9), slice(4, 10))]:
            with self.subTest(x=x, y=y):
                expected = np.empty_like(frame)
                expected[:] = back
                expected[y, x] = fill
                np.testing.assert_array_equal(frame, expected)

        # The ellipse maps to center (8, 7) with radii (4, 3). Probe away from anti-aliased edges.
        for x, y, expected in [(8, 7, fill), (5, 7, fill), (10, 7, fill), (8, 5, fill),
                               (12, 7, back), (8, 3, back), (4, 4, back)]:
            with self.subTest(x=x, y=y):
                self.assertEqual(ellipse[y, x].tolist(), expected)

        alpha = 128
        blend = [(src * alpha + dst * (255 - alpha) + 127) // 255 for src, dst in zip(fill[:3], back[:3])]
        delta = np.abs(translucent[5:9, 3:9, :3].astype(int) - blend)
        self.assertLessEqual(delta.max(), 1, translucent[6, 4].tolist())
        self.assertEqual(translucent[6, 2].tolist(), back)
        self.assertTrue(np.all(translucent[..., 3] == 255))

    def test_mask_and_malformed_scenes(self):
        binary, _ = tv.runtime()

        def adapter(text):
            return subprocess.run([str(binary), "render"], input=text.encode(), capture_output=True)

        head = "aether-thorvg 1 4 4\nd 0 1\np 4 0 0 4 0 4 4 0 4 255 0 0 255\nd 1 1\np 4 0 0 2 0 2 4 0 4 0 0 0 255\n"
        out = adapter(head + "f 0 0 255 1\nl 0 1 0 0 1 0 0 1 1 0 0 1 0 0\nend 1\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        px = np.frombuffer(out.stdout, np.uint8).reshape(4, 4, 4)
        self.assertEqual(px[1, 0].tolist(), [255, 0, 0, 255])  # inside the mask: red layer
        self.assertEqual(px[1, 3].tolist(), [0, 0, 255, 255])  # outside: background
        far = adapter(head + "f 0 0 255 1\nl 0 1 0 0 1 5000 5000 -1\nend 1\n")  # wholly offscreen: skipped
        self.assertEqual((far.returncode, set(far.stdout[2::4])), (0, {255}), far.stderr)
        for bad in ["", "aether-thorvg 2 4 4\n", "aether-thorvg 1 0 4\n", head + "f 0 0 0 1\nl 2 1 0 0 1 0 0 -1\n",
                    head + "f 0 0 0 1\nl 0 nan 0 0 1 0 0 -1\n", head + "f 0 0 0 1\nl 0 1 0 0 1 0 0\n",
                    "aether-thorvg 1 4 4\nd 1 1\n", "aether-thorvg 1 4 4\nd 0 1\nq 1 2 3\n",
                    "aether-thorvg 1 4 4\nd 0 1\ne 0 0 0 1 0 0 0 255\n", head + "f 0 0 256 0\n",
                    "aether-thorvg 1 4 4\nd 0 1\np 2 0 0 1 1 0 0 0 255\n", head + "x\n",
                    head + "f 0 0 0 0\n", head + "f 0 0 0 0\nend 2\n", head + "f 0 0 0 0\nend 1\nf 0 0 0 0\n",
                    head + "f 0 0 0 1\nl 0 0x1p0 0 0 1 0 0 -1\nend 1\n",
                    head + "f 0 0 0 1\nl 0 1e7 0 0 1e7 0 0 -1\nend 1\n",
                    head + "f 0 0 0 1\nl 0 1 0 0 1 0 0 1 1e7 0 0 1e7 0 0\nend 1\n"]:
            with self.subTest(bad=bad[-40:]):
                out = adapter(bad)
                self.assertEqual(out.returncode, 2, out.stderr)
                self.assertIn(b"invalid", out.stderr)


@unittest.skipIf(MISSING, f"no ThorVG runtime: {MISSING}")
class MidStream(unittest.TestCase):
    def test_scene_error_after_first_frame_is_not_a_short_success(self):
        pic, real = picture(), cartoon.evaluate

        def evaluate(p, frame):
            if frame == 1:
                raise ValueError("boom")
            return real(p, frame)

        with mock.patch.object(cartoon, "evaluate", evaluate):
            with self.assertRaisesRegex(ValueError, "boom"):
                list(tv.rgba_frames(pic, 96, 54, [0, 1, 2]))
            with tempfile.TemporaryFile() as out, self.assertRaisesRegex(ValueError, "boom"):
                tv.render(pic, 96, 54, [0, 1, 2], out)


@unittest.skipIf(MISSING, f"no ThorVG runtime: {MISSING}")
class FailClosed(unittest.TestCase):
    """Sonnet's end-to-end findings on 10c32e4: bad pictures must exit nonzero with no stdout and never hang."""

    def cli(self, *args, env=None):
        return subprocess.run([sys.executable, "-B", "-m", "director.cartoon_thorvg", *map(str, args)], cwd=ROOT,
                              capture_output=True, timeout=60, env=env)

    def test_bad_pictures_refuse_before_any_frame(self):
        base = picture()
        layer = next(lid for lid, t in base["tracks"].items() if t.get("angle"))
        cases = {"background": lambda p: p["canvas"].update(background="red"),
                 "infinite angle": lambda p: p["tracks"][layer]["angle"].append([5, 1, float("inf")]),
                 "string zoom": lambda p: p["camera"][0].update(zoom="2"),
                 "short grip": lambda p: p["ownership"]["biscuit"][0].update(grip=[1, 0, 0]),
                 "zero canvas": lambda p: p["canvas"].update(width=0)}
        with tempfile.TemporaryDirectory() as tmp:
            for why, edit in cases.items():
                bad = json.loads(json.dumps(base))
                edit(bad)
                path = Path(tmp) / "bad.json"
                path.write_text(json.dumps(bad))
                for args in (["render", path, W, H, 0, 10], ["hashes", path, W, H, "0:10"]):
                    with self.subTest(why=why, verb=args[0]):
                        out = self.cli(*args)
                        self.assertEqual((out.returncode, out.stdout), (2, b""), out.stderr[-300:])

    def test_build_record_must_match_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = tv.home()
            dest = Path(tmp) / src.name
            shutil.copytree(src, dest)
            record = json.loads((dest / "build.json").read_text())
            for key, value in [("thorvg", "1.1.5"), ("tarball_sha256", "0" * 64), ("meson", [])]:
                with self.subTest(key=key):
                    (dest / "build.json").write_text(json.dumps(dict(record, **{key: value})))
                    out = self.cli("probe", env=dict(os.environ, AETHER_THORVG_HOME=tmp))
                    self.assertEqual((out.returncode, out.stdout), (3, b""))
            (dest / "build.json").write_text("[]")
            self.assertEqual(self.cli("probe", env=dict(os.environ, AETHER_THORVG_HOME=tmp)).returncode, 3)


class SvgLimits(unittest.TestCase):
    def test_more_refusals(self):
        head = '<svg xmlns="http://www.w3.org/2000/svg">'
        for data, why in [
            ((head + '<rect x="0" y="0" width="-1" height="1" fill="#000"/></svg>').encode(), "positive"),
            ((head + '<rect x="0" y="0" width="0" height="1" fill="#000"/></svg>').encode(), "positive"),
            ((head + '<path d="M999999 0 h10 v10 Z" fill="#000"/></svg>').encode(), "1e6"),
            ((head + '<rect x="0" y="999999" width="1" height="2" fill="#000"/></svg>').encode(), "1e6"),
            ((head + '<circle cx="1e300" cy="0" r="1" fill="#000"/></svg>').encode(), "1e6"),
            ((head + '<path d="M0 0 L1 0 L1 1 H" fill="#000"/></svg>').encode(), "coordinates"),
            ((head + '<path d="M0 0 L\u0663 0 L1 1 Z" fill="#000"/></svg>').encode(), "unreadable"),
            ((head + '<circle cx="\u0663" cy="0" r="1" fill="#000"/></svg>').encode(), "plain number"),
            (b'<?xml-stylesheet href="x.css"?>' + head.encode() + b'</svg>', "processing instructions"),
            (b'<?xml version="1.0" encoding="latin-1"?>' + head.encode() + b'</svg>', "UTF-8"),
            ((head + "<g>" * 40 + "</g>" * 40 + "</svg>").encode(), "deeper"),
            ('<!DOCTYPE svg [<!ENTITY n "7">]><svg xmlns="http://www.w3.org/2000/svg"/>'.encode("utf-16"), "UTF-8"),
        ]:
            with self.subTest(data=data[:60]), self.assertRaisesRegex(ValueError, why):
                tv.svg(data)


class InstallRepair(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, AETHER_THORVG_HOME=str(self.tmp / "cache")))
        self.archive = self.tmp / "thorvg.tar.gz"
        license_file = self.tmp / "LICENSE"
        license_file.write_text("ThorVG test license")
        with tarfile.open(self.archive, "w:gz") as archive:
            archive.add(license_file, arcname=f"thorvg-{tv.THORVG}/LICENSE")
        self.enterContext(mock.patch.object(tv, "TARBALL_SHA256", tv.file_sha(self.archive)))
        self.enterContext(mock.patch.object(tv.urllib.request, "urlopen", side_effect=AssertionError("network access")))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.run_command = self.enterContext(mock.patch.object(tv.subprocess, "run", side_effect=self.build_command))
        self.root = tv.home()
        self.root.mkdir(parents=True)
        self.record = self.root / "build.json"
        self.record.write_text("broken build record")

    def build_command(self, args, **kwargs):
        if "-o" in args:
            Path(args[-1]).write_bytes(b"built adapter")
        stdout = f"thorvg {tv.THORVG}" if args[-1] == "probe" else "test compiler"
        return subprocess.CompletedProcess(args, 0, stdout=stdout)

    def backups(self):
        return list(self.root.parent.glob(f"{self.root.name}.broken-*"))

    def test_corrupt_install_is_moved_aside_and_rebuilt(self):
        self.assertEqual(tv.install(self.archive), self.root)
        backups = self.backups()
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "build.json").read_text(), "broken build record")
        self.assertEqual((self.root / tv.BINARY).read_bytes(), b"built adapter")
        self.assertEqual(self.run_command.call_args.args[0], [str(self.root / tv.BINARY), "probe"])

    def test_valid_install_returns_without_building(self):
        with mock.patch.object(tv, "runtime", return_value=(self.root / tv.BINARY, {})) as runtime:
            self.assertEqual(tv.install(), self.root)
        runtime.assert_called_once_with()
        self.run_command.assert_not_called()
        self.assertEqual(self.backups(), [])

    def test_failed_build_preserves_original_folder(self):
        self.run_command.side_effect = subprocess.CalledProcessError(1, "venv")
        with self.assertRaises(subprocess.CalledProcessError):
            tv.install(self.archive)
        self.run_command.assert_called_once()
        self.assertEqual(self.record.read_text(), "broken build record")
        self.assertEqual(self.backups(), [])

    def test_new_build_failing_its_probe_is_never_swapped_in(self):
        def bad_probe(args, **kwargs):
            done = self.build_command(args, **kwargs)
            if args[-1] == "probe" and f"/runtime/{tv.BINARY}" in args[0]:
                done.stdout = "garbage"  # the staged build, before it would replace the old folder
            return done
        self.run_command.side_effect = bad_probe
        with self.assertRaises(tv.Unavailable):
            tv.install(self.archive)
        self.assertEqual(self.record.read_text(), "broken build record")
        self.assertEqual(self.backups(), [])


if __name__ == "__main__":
    unittest.main()
