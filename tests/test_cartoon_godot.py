"""F1 cutout adapter contract and fresh-process Movie Maker renders of The Biscuit.

    export PYTHONPATH="$PWD:$PWD/resonance/src"
    uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_godot -v
"""

from bisect import bisect_right
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from director import cartoon, cartoon_godot

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/biscuit"
W, H = 320, 180
FRAME_BYTES = W * H * 4


class BiscuitFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        project = json.loads((FIXTURE / "biscuit.json").read_text())
        cls.picture = cartoon.prepare(FIXTURE / "library", project, W, H)["picture"]
        cls.picture_path = cls.write_picture("picture.json", cls.picture)

    @classmethod
    def write_picture(cls, name, picture):
        path = cls.tmp / name
        with path.open("w") as out:
            json.dump(picture, out)
        return path


class SceneContract(BiscuitFixture):
    def assert_blend(self, keys, rows, end, base, scale, label):
        fps = self.picture["clock"]["fps"]
        times, values = zip(*keys)
        self.assertEqual(list(times), sorted(set(times)), label)
        for frame in range(end):
            time = frame / fps
            right = bisect_right(times, time)
            if right == 0:
                actual = values[0]
            elif right == len(keys):
                actual = values[-1]
            else:
                t0, t1 = times[right - 1:right + 1]
                v0, v1 = values[right - 1:right + 1]
                actual = v0 + (v1 - v0) * (time - t0) / (t1 - t0)
            expected = base + scale * cartoon.value(rows, frame, 0)
            self.assertAlmostEqual(actual, expected, delta=1e-9, msg=f"{label}, frame {frame}")

    def test_biscuit_pose_clip_interpolates_every_blended_track(self):
        clip = cartoon_godot.scene(self.picture, W, H, 0, 1)["clip"]
        fps = self.picture["clock"]["fps"]
        for layer in self.picture["layers"]:
            lid = layer["id"]
            x, y = layer["at"]
            tracks = self.picture["tracks"].get(lid, {})
            for channel, (base, scale) in {"angle": (0, math.pi / 180), "x": (x, 1), "y": (y, 1)}.items():
                if channel in tracks:
                    with self.subTest(layer=lid, channel=channel):
                        rows = tracks[channel]
                        keys = cartoon_godot.breakpoints(rows, fps, base, scale, self.picture["clock"]["frames"])
                        self.assertEqual(clip[lid][channel], keys)
                        self.assert_blend(keys, rows, 360, base, scale, f"{lid}.{channel}")

    def test_breakpoint_edge_cases(self):
        fps = self.picture["clock"]["fps"]
        cases = {
            "starts at zero": [[0, 4, 12]],
            "interrupted blend": [[2, 10, 40], [5, 3, -8]],
            "blend continues beyond shot": [[2, 30, 100]],
            "single-frame blends": [[2, 1, 8], [3, 1, -4], [8, 1, 2]],
        }
        for label, rows in cases.items():
            with self.subTest(case=label):
                keys = cartoon_godot.breakpoints(rows, fps, 17, 1, 16)
                self.assertLessEqual(keys[-1][0], 15 / fps)
                self.assert_blend(keys, rows, 16, 17, 1, label)

    def test_expected_discrete_state(self):
        expected = json.loads((FIXTURE / "expected.json").read_text())
        scale = W / self.picture["canvas"]["width"]
        frames = cartoon_godot.scene(self.picture, W, H, 167, 221)["frames"]
        for frame in (167, 168, 220):
            with self.subTest(frame=frame):
                state = frames[frame - 167]
                want = expected[str(frame)]
                self.assertEqual(state["frame"], frame)
                self.assertEqual({p: hold[0] for p, hold in state["owners"].items()}, want["owners"])
                sx, shear_y, shear_x, sy, tx, ty = state["view"]
                self.assertEqual((shear_y, shear_x), (0, 0))
                self.assertAlmostEqual(sx, sy, delta=1e-9)
                self.assertAlmostEqual(sx / scale, want["camera"]["zoom"], delta=1e-9)
                cx, cy = want["camera"]["center"]
                self.assertAlmostEqual((W / 2 - tx) / sx, cx, delta=1e-9)
                self.assertAlmostEqual((H / 2 - ty) / sy, cy, delta=1e-9)
                for lid, drawing in want["drawings"].items():
                    self.assertEqual(state["drawings"][lid], drawing, lid)
                biscuit = state["order"].index("biscuit/biscuit")
                self.assertGreater(biscuit, 0)
                self.assertEqual(state["order"][biscuit - 1], want["biscuit_draws_after"])

    def test_single_frame_scene_matches_full_scene(self):
        full = cartoon_godot.scene(self.picture, W, H, 0, 360)
        with patch.object(cartoon, "evaluate", wraps=cartoon.evaluate) as evaluate:
            single = cartoon_godot.scene(self.picture, W, H, 220, 221)
        evaluate.assert_called_once_with(self.picture, 220)
        self.assertEqual(single["frames"], [full["frames"][220]])

    def test_scene_collapses_exact_consecutive_and_closing_vertices(self):
        picture = deepcopy(cartoon_godot.SMOKE)
        # The park hedge has this exact repeated corner after SVG coordinate quantization.
        a, b, c, d = [-65.783095, 25.82321], [-70.0, 26.0], [-74.216905, 25.82321], [-70.0, 20.0]
        original = [a, b, b, c, d, a, a]
        drawing = picture["drawings"]["box/box"]
        drawing["shapes"][0]["poly"] = original
        drawing["sha256"] = cartoon.digest(drawing["shapes"])
        scene = cartoon_godot.scene(picture, W, H, 0, 1)
        self.assertEqual(scene["drawings"]["box/box"][0][0], [a, b, c, d])
        self.assertEqual(drawing["shapes"][0]["poly"], original)
        self.assertEqual(drawing["sha256"], cartoon.digest(drawing["shapes"]))

    def test_polygon_refusals_survive_duplicate_normalization(self):
        a, b, c, d = [0, 0], [8, 9], [0, 9], [8, 0]
        for points in ([a, a, b, c, d, a], [a, b, c, a, d]):
            with self.subTest(points=points), self.assertRaisesRegex(ValueError, "self-intersecting polygon"):
                cartoon_godot.simple(points, "test drawing")
        with self.assertRaisesRegex(ValueError, "at least three distinct corners"):
            cartoon_godot.simple([a, b, b, a], "test drawing")
        with self.assertRaisesRegex(ValueError, "polygon has zero area"):
            cartoon_godot.simple([a, a, [4, 0], d, a], "test drawing")

    def test_main_refuses_invalid_picture_or_range(self):
        wrong_version = self.write_picture("wrong-version.json", dict(self.picture, cartoon_picture=2))
        cases = [
            (self.picture_path, W, H - 1, 0, 1, "output aspect differs from the canvas"),
            (self.picture_path, W, H, 1, 1, "frames outside the shot"),
            (self.picture_path, W, H, 2, 1, "frames outside the shot"),
            (self.picture_path, W, H, 359, 361, "frames outside the shot"),
            (wrong_version, W, H, 0, 1, f"is not a version {cartoon.FORMAT} cartoon picture"),
        ]
        for path, width, height, first, end, reason in cases:
            with self.subTest(path=path.name, size=(width, height), first=first, end=end):
                stdout, stderr = io.BytesIO(), io.StringIO()
                with redirect_stdout(io.TextIOWrapper(stdout)) as out, redirect_stderr(stderr):
                    code = cartoon_godot.main(["render", str(path), str(width), str(height), str(first), str(end)])
                    out.flush()
                    self.assertEqual(stdout.getvalue(), b"")
                self.assertEqual(code, 2, stderr.getvalue())
                self.assertIn("invalid: ", stderr.getvalue())
                self.assertIn(reason, stderr.getvalue())


class GodotRuntime(BiscuitFixture):
    @classmethod
    def setUpClass(cls):
        try:
            cartoon_godot.runtime()
        except (ValueError, OSError) as exc:
            reason = f"pinned Godot runtime unavailable: {exc}"
            if os.environ.get("AETHER_REQUIRE_GODOT") == "1":
                raise AssertionError(reason) from exc
            raise unittest.SkipTest(reason) from exc
        super().setUpClass()

    def run_render(self, picture_path, first, end, env=None):
        command = [
            sys.executable, "-B", "-m", "director.cartoon_godot", "render", str(picture_path),
            str(W), str(H), str(first), str(end),
        ]
        return subprocess.run(command, cwd=ROOT, env=env, capture_output=True, timeout=cartoon_godot.TIMEOUT_S + 60)

    def render(self, first, end):
        result = self.run_render(self.picture_path, first, end)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        raw = result.stdout
        self.assertEqual(len(raw), (end - first) * FRAME_BYTES)
        self.assertEqual(raw[3::4].count(255), (end - first) * W * H)
        return raw

    def assert_refusal(self, result, reason):
        stderr = result.stderr.decode(errors="replace")
        self.assertEqual(result.returncode, 2, stderr)
        self.assertIn("invalid: ", stderr)
        self.assertIn(reason, stderr)
        self.assertEqual(len(result.stdout), 0)

    def test_fresh_mid_action_range_matches_contiguous_render(self):
        contiguous = self.render(160, 176)
        seek = self.render(166, 170)
        for index, frame in enumerate(range(166, 170)):
            with self.subTest(frame=frame):
                expected_index = frame - 160
                self.assertTrue(seek[index * FRAME_BYTES:(index + 1) * FRAME_BYTES] ==
                                contiguous[expected_index * FRAME_BYTES:(expected_index + 1) * FRAME_BYTES])

    def test_resolves_mixed_aperture_groups_to_source_frames(self):
        focused = dict(self.picture, focus=[[167, dict(depth=0, radius=12)], [168, dict(depth=0, radius=0)]])
        path = self.write_picture("focus.json", focused)
        full = self.run_render(path, 166, 169)
        self.assertEqual(full.returncode, 0, full.stderr.decode(errors="replace"))
        self.assertEqual(len(full.stdout), 3 * FRAME_BYTES)
        flat = self.render(166, 169)
        for index, frame in enumerate(range(166, 169)):
            span = slice(index * FRAME_BYTES, (index + 1) * FRAME_BYTES)
            one = self.run_render(path, frame, frame + 1)
            self.assertEqual(one.returncode, 0, one.stderr.decode(errors="replace"))
            self.assertTrue(one.stdout == full.stdout[span], frame)
            self.assertEqual(full.stdout[span] == flat[span], frame != 167, frame)

    def test_shuffled_single_frame_seeks_match_full_render(self):
        full = self.render(0, 360)
        frames = [167, 220, 168, 0, 359, 192]
        random.Random(1).shuffle(frames)
        for frame in frames:
            with self.subTest(frame=frame):
                seek = self.render(frame, frame + 1)
                self.assertTrue(seek == full[frame * FRAME_BYTES:(frame + 1) * FRAME_BYTES])

    def test_blend_continuing_past_shot_keeps_its_speed(self):
        picture = deepcopy(cartoon_godot.SMOKE)
        picture["clock"]["frames"] = 8
        picture["layers"] = picture["layers"][:1]
        picture["tracks"] = {"box/box": {"x": [[0, 20, 8]]}}
        path = self.write_picture("unfinished.json", picture)
        expected = b"".join(cartoon.raster(picture, W, H, frame) for frame in range(8))
        for first, end in [(0, 8), (3, 6)]:
            result = self.run_render(path, first, end)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            self.assertTrue(result.stdout == expected[first * FRAME_BYTES:end * FRAME_BYTES])

    def test_self_intersecting_polygons_refused_before_writing_raw_frames(self):
        # The bowtie fails Godot's triangulation; the crossing outline triangulates but Godot would fill the hole
        # that Director's even-odd rule leaves, so both are refused before Godot starts.
        for name, poly in [("bowtie", [[0, 0], [8, 9], [0, 9], [8, 0]]),
                           ("crossing", [[2, 2], [12, 2], [12, 7], [6, 7], [6, 1], [8, 1], [8, 8], [2, 8]])]:
            with self.subTest(name):
                picture = deepcopy(cartoon_godot.SMOKE)
                drawing = picture["drawings"]["box/box"]
                drawing["shapes"][0]["poly"] = poly
                drawing["sha256"] = cartoon.digest(drawing["shapes"])
                path = self.write_picture(f"{name}.json", picture)
                self.assert_refusal(self.run_render(path, 0, 1), "self-intersecting polygon")

    def test_more_layers_than_godot_z_ranks_refused(self):
        picture = deepcopy(cartoon_godot.SMOKE)
        picture["layers"] = [dict(picture["layers"][0], id=f"box/l{i}", order=[0, i]) for i in range(4097)]
        path = self.write_picture("layers.json", picture)
        self.assert_refusal(self.run_render(path, 0, 1), "more than 4096 layers")

    def test_non_pinned_godot_override_refused(self):
        env = dict(os.environ, AETHER_GODOT="/bin/sh")
        result = self.run_render(self.picture_path, 0, 1, env=env)
        self.assert_refusal(result, f"is not the pinned Godot {cartoon_godot.GODOT_VERSION}")

    def test_probe_reports_pinned_version(self):
        self.assertEqual(cartoon_godot.probe()["version"], cartoon_godot.GODOT_VERSION)


class RuntimeSelection(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.managed = home / "Applications/aether/Godot-4.7.1.app/Contents/MacOS/Godot"
        self.on_path = home / "bin/godot"
        self.override = home / "override"
        self.enterContext(patch.dict(os.environ, HOME=str(home), PATH=str(self.on_path.parent)))
        os.environ.pop("AETHER_GODOT", None)
        self.binary = b"pinned Godot fixture"
        self.enterContext(patch.object(cartoon_godot, "GODOT_SHA256", sha256(self.binary).hexdigest()))

    def write_binary(self, path, data=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.binary if data is None else data)
        path.chmod(0o700)

    def test_managed_binary_wins_over_path(self):
        self.write_binary(self.managed)
        self.write_binary(self.on_path)
        self.assertEqual(cartoon_godot.runtime(), self.managed)

    def test_override_wins_over_managed_binary(self):
        self.write_binary(self.managed)
        self.write_binary(self.override)
        with patch.dict(os.environ, AETHER_GODOT=str(self.override)):
            self.assertEqual(cartoon_godot.runtime(), self.override)

    def test_wrong_managed_hash_is_refused_even_with_pinned_binary_on_path(self):
        self.write_binary(self.managed, b"wrong Godot binary")
        self.write_binary(self.on_path)
        with self.assertRaisesRegex(ValueError, "is not the pinned Godot"):
            cartoon_godot.runtime()

    def test_incomplete_managed_bundle_blocks_path_fallback(self):
        self.write_binary(self.on_path)
        self.managed.parent.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "not a Godot binary"):
            cartoon_godot.runtime()
        self.write_binary(self.managed)
        self.managed.chmod(0o600)
        with self.assertRaisesRegex(ValueError, "not executable"):
            cartoon_godot.runtime()

    def test_broken_bundle_link_blocks_path_fallback(self):
        self.write_binary(self.on_path)
        bundle = cartoon_godot.app()
        bundle.parent.mkdir(parents=True)
        bundle.symlink_to("missing.app")
        with self.assertRaisesRegex(ValueError, "symlink"):
            cartoon_godot.runtime()

    def test_absent_managed_bundle_falls_back_to_path(self):
        self.write_binary(self.on_path)
        self.assertEqual(cartoon_godot.runtime(), self.on_path)


if __name__ == "__main__":
    unittest.main()
