"""Picture cache fault injection and invalidation with a synthetic renderer."""

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from director import picture_cache, preview

SIZE = 8 * 6 * 4
SETTINGS = dict(width=8, height=6, aspect=(4, 3), samples=2, shutter=.5)


def pixels(frame, level=0):
    return bytes([(frame + level) % 256]) * SIZE


class PictureCache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / "cache"
        self.scene = self.root / "scene.metal"
        self.scene.write_bytes(b"scene")
        self.calls, self.level, self.runs = [], 0, 0

        def renderer(scene, aspect, fps, width, first, end, samples, shutter, args):
            self.calls.append((first, end))
            Path(args[-1]).write_bytes(b"".join(pixels(f, self.level) for f in range(first, end)))

        self.renderer = renderer
        self.enterContext(patch.object(preview, "render", lambda *a: self.renderer(*a)))
        self.identity = self.enterContext(
            patch.object(picture_cache, "renderer_identity", return_value="fake"))

    def run_range(self, first, end, *, scene=None, settings=SETTINGS, fps=24, cache=None):
        """Return (reused, renderer ranges) and check every output byte."""
        self.calls.clear()
        self.runs += 1
        raw = self.root / f"out-{self.runs}.rgba"
        reused = picture_cache.render(cache or self.cache, scene or self.scene, settings,
                                      fps, first, end, raw)
        self.assertEqual(raw.read_bytes(),
                         b"".join(pixels(f, self.level) for f in range(first, end)))
        return reused, list(self.calls)

    def entries(self):
        return sorted(self.cache.glob("pictures/*/*.rgba"))

    def entry(self, frame):
        found = [p for p in self.entries() if p.read_bytes()[:SIZE] == pixels(frame)]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_layout_and_absolute_frame_overlap(self):
        self.assertEqual(self.run_range(4, 8), (0, [(4, 8)]))
        self.assertEqual(len(self.entries()), 4)
        for path in self.entries():
            data = path.read_bytes()
            self.assertEqual(len(data), SIZE + 32)
            self.assertEqual(data[SIZE:], sha256(bytes.fromhex(path.stem) + data[:SIZE]).digest())
            self.assertTrue(path.stem.startswith(path.parent.name))
        self.assertEqual(self.run_range(4, 8), (4, []))
        self.assertEqual(self.run_range(6, 11), (2, [(8, 11)]))
        self.assertEqual(self.run_range(2, 12), (7, [(2, 4), (11, 12)]))

    def test_corrupt_and_missing_entries_are_rendered_again(self):
        self.run_range(0, 8)
        flip = lambda data, i: data[:i] + bytes([data[i] ^ 1]) + data[i + 1:]
        faults = {1: lambda d: flip(d, 0), 2: lambda d: flip(d, len(d) - 1),
                  3: lambda d: d[:-1], 5: lambda d: d + b"x", 6: lambda d: b""}
        paths = {f: self.entry(f) for f in [*faults, 7]}
        good = {f: p.read_bytes() for f, p in paths.items()}
        for frame, fault in faults.items():
            paths[frame].write_bytes(fault(good[frame]))
        paths[7].unlink()
        self.assertEqual(self.run_range(0, 8), (2, [(1, 4), (5, 8)]))
        for frame, path in paths.items():
            self.assertEqual(path.read_bytes(), good[frame])

    def test_swapped_intact_frames_and_mutated_output(self):
        self.run_range(0, 3)
        (self.root / "out-1.rgba").write_bytes(b"changed")
        self.assertEqual(self.run_range(0, 3), (3, []))
        a, b = self.entry(0), self.entry(1)
        a.write_bytes(b.read_bytes())
        self.assertEqual(self.run_range(0, 3), (2, [(0, 1)]))

    def test_unavailable_store_falls_back(self):
        self.cache.write_bytes(b"file")
        self.assertEqual(self.run_range(0, 3), (0, [(0, 3)]))
        self.assertEqual(self.cache.read_bytes(), b"file")

    def test_interrupted_renderer_publishes_nothing_broken(self):
        complete = self.renderer
        for error in (RuntimeError, KeyboardInterrupt):
            def interrupted(*args):
                Path(args[-1][-1]).write_bytes(pixels(args[4]) + b"partial")
                raise error("interrupted")

            self.renderer = interrupted
            with self.assertRaises(error):
                self.run_range(0, 4)
            self.assertEqual(self.entries(), [])
        self.renderer = complete
        self.assertEqual(self.run_range(0, 4), (0, [(0, 4)]))

    def test_changed_scene_during_render_does_not_publish_frames(self):
        render = self.renderer

        def change_scene(*args):
            render(*args)
            self.scene.write_bytes(b"edited during render")

        self.renderer = change_scene
        with self.assertRaisesRegex(ValueError, "render inputs changed"):
            self.run_range(0, 4)
        self.assertEqual(self.entries(), [])
        self.renderer = render
        self.scene.write_bytes(b"scene")
        self.assertEqual(self.run_range(0, 4), (0, [(0, 4)]))

    def test_short_or_long_renderer_output_is_rejected(self):
        complete = self.renderer
        for size in (0, SIZE * 4 - 1, SIZE * 4 + 1):
            self.renderer = lambda *args: Path(args[-1][-1]).write_bytes(bytes(size))
            with self.assertRaises((ValueError, RuntimeError, OSError)):
                self.run_range(0, 4)
            self.assertEqual(self.entries(), [])
        self.renderer = complete
        self.assertEqual(self.run_range(0, 4), (0, [(0, 4)]))

    def test_every_render_input_invalidates(self):
        self.run_range(0, 3)
        changes = [dict(fps=25)]
        changes += [dict(settings=dict(SETTINGS, **c)) for c in
                    (dict(aspect=(1, 1)), dict(samples=3), dict(shutter=.4))]
        for change in changes:
            with self.subTest(**change):
                self.assertEqual(self.run_range(0, 3, **change), (0, [(0, 3)]))
        self.identity.return_value = "other"
        self.assertEqual(self.run_range(0, 3), (0, [(0, 3)]))
        self.identity.return_value = "fake"
        self.scene.write_bytes(b"other")
        self.assertEqual(self.run_range(0, 3), (0, [(0, 3)]))
        self.scene.write_bytes(b"scene")
        self.assertEqual(self.run_range(0, 3), (3, []))

    def test_missing_scene_fails_even_when_cached(self):
        self.run_range(0, 3)
        self.scene.unlink()
        with self.assertRaises((ValueError, OSError)):
            self.run_range(0, 3)
        self.assertEqual(self.calls, [])

    def test_path_aliases_share_entries(self):
        self.run_range(0, 3)
        copy = self.root / "copy.metal"
        copy.write_bytes(self.scene.read_bytes())
        link = self.root / "link.metal"
        link.symlink_to(self.scene)
        alias = self.root / "alias"
        alias.symlink_to(self.cache, target_is_directory=True)
        for options in (dict(scene=copy), dict(scene=link), dict(cache=alias)):
            with self.subTest(**options):
                self.assertEqual(self.run_range(0, 3, **options), (3, []))


if __name__ == "__main__":
    unittest.main()
