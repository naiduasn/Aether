"""F2 ThorVG adapter: constrained SVG, scene stream and refusals always; real linked runtime checks when installed.

    export PYTHONPATH="$PWD:$PWD/resonance/src"
    uv run --frozen --project resonance python -B -m director.cartoon_thorvg install   # once per worker
    uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_thorvg -v

Runtime tests skip, and say so, when no verified runtime is installed. AETHER_THORVG_REQUIRED=1 turns that skip
into a failure on workers that must have it.
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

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
        self.assertEqual([names[int(t.split()[1])] for t in text[frame + 1:-1]], [layer["drawing"] for layer in drawn])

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
        f = next(i for i, t in enumerate(text) if t.startswith("f "))
        text[f + 2:] = text[:f + 1:-1]  # keep the backdrop layer first, reverse the rest
        binary, _ = tv.runtime()
        out = subprocess.run([str(binary), "render"], input="\n".join(text).encode(), capture_output=True, check=True)
        self.assertGreater((np.abs(self.image(out.stdout) - self.image(cartoon.raster(self.picture, W, H, 240)))
                            .max(-1) > 32).mean(), .02)

    def test_mask_and_malformed_scenes(self):
        binary, _ = tv.runtime()

        def adapter(text):
            return subprocess.run([str(binary), "render"], input=text.encode(), capture_output=True)

        head = "aether-thorvg 1 4 4\nd 0 1\np 4 0 0 4 0 4 4 0 4 255 0 0 255\nd 1 1\np 4 0 0 2 0 2 4 0 4 0 0 0 255\n"
        out = adapter(head + "f 0 0 255 1\nl 0 1 0 0 1 0 0 1 1 0 0 1 0 0\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        px = np.frombuffer(out.stdout, np.uint8).reshape(4, 4, 4)
        self.assertEqual(px[1, 0].tolist(), [255, 0, 0, 255])  # inside the mask: red layer
        self.assertEqual(px[1, 3].tolist(), [0, 0, 255, 255])  # outside: background
        for bad in ["", "aether-thorvg 2 4 4\n", "aether-thorvg 1 0 4\n", head + "f 0 0 0 1\nl 2 1 0 0 1 0 0 -1\n",
                    head + "f 0 0 0 1\nl 0 nan 0 0 1 0 0 -1\n", head + "f 0 0 0 1\nl 0 1 0 0 1 0 0\n",
                    "aether-thorvg 1 4 4\nd 1 1\n", "aether-thorvg 1 4 4\nd 0 1\nq 1 2 3\n",
                    "aether-thorvg 1 4 4\nd 0 1\ne 0 0 0 1 0 0 0 255\n", head + "f 0 0 256 0\n",
                    "aether-thorvg 1 4 4\nd 0 1\np 2 0 0 1 1 0 0 0 255\n", head + "x\n"]:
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


if __name__ == "__main__":
    unittest.main()
