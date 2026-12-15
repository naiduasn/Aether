"""Cartoon backend dispatch and cache isolation without a GPU."""

import importlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from director import cartoon, cartoon_backend, picture_cache, preview

from tests.test_cartoon import FIXTURE, LIB, run



def hidden(test):
    """Hide installed adapters (F1 Godot is on main), so absence is tested whatever this Mac has.
    Only these two entries change: restoring all of sys.modules would unload NumPy mid-run."""

    def wrapper(self):
        names = ("director.cartoon_godot", "director.cartoon_thorvg")
        saved = {n: sys.modules[n] for n in names if n in sys.modules}
        sys.modules.update(dict.fromkeys(names))
        try:
            return test(self)
        finally:
            for n in names:
                sys.modules.pop(n)
            sys.modules.update(saved)

    return wrapper


class Dispatch(unittest.TestCase):
    def test_unknown_backend_is_refused(self):
        with self.assertRaisesRegex(ValueError, "unknown cartoon backend"):
            cartoon_backend.identity("custom")
        with self.assertRaisesRegex(ValueError, "unknown cartoon backend"):
            cartoon_backend.command("custom", "picture.json", 320, 180, 2, 5)

    @hidden
    def test_missing_adapters_are_unavailable_without_fallback(self):
        for backend in ("godot", "thorvg"):
            with self.subTest(backend=backend), self.assertRaisesRegex(ValueError, "unavailable"):
                cartoon_backend.identity(backend)
        self.assertEqual(cartoon_backend.available(), {"synthetic": cartoon.identity()})

    def test_non_hex_and_broken_adapter_are_refused(self):
        def broken():
            raise RuntimeError("runtime cannot be pinned")

        adapter = SimpleNamespace()

        def import_module(name):
            return adapter if name == "director.cartoon_godot" else importlib.import_module(name)

        for label, identity, error in (
            ("non-hex", lambda: "g" * 64, "invalid identity"),
            ("runtime error", broken, "unavailable.*runtime cannot be pinned"),
        ):
            adapter.identity = identity
            with self.subTest(label=label), patch.object(
                cartoon_backend, "importlib", SimpleNamespace(import_module=import_module)
            ):
                with self.assertRaisesRegex(ValueError, error):
                    cartoon_backend.identity("godot")
                self.assertNotIn("godot", cartoon_backend.available())

    def test_command_uses_fixed_module_and_range(self):
        for backend, module in (
            ("synthetic", "director.cartoon"),
            ("godot", "director.cartoon_godot"),
            ("thorvg", "director.cartoon_thorvg"),
        ):
            with self.subTest(backend=backend):
                argv = cartoon_backend.command(backend, Path("some picture.json"), 320, 180, 2, 5)
                self.assertEqual(argv, [sys.executable, "-B", "-m", module, "render",
                                        "some picture.json", "320", "180", "2", "5"])


class PreviewBackend(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def preview(self, out, *options, project=FIXTURE / "biscuit.json"):
        return run(preview.main, LIB, project, out, "--width", 160, "--aspect", "16:9",
                   "--frames", "0:24", *options)

    @hidden
    def test_preview_missing_backend_writes_no_receipt(self):
        out = self.root / "missing"
        code, error = self.preview(out, "--backend", "godot")
        self.assertEqual(code, 2, error)
        self.assertIn("cartoon backend godot is unavailable", error)
        self.assertFalse((out / "receipt.json").exists())

    @hidden
    def test_preview_check_rejects_missing_backend(self):
        out = self.root / "check"
        code, error = self.preview(out, "--check", "--backend", "godot")
        self.assertEqual(code, 2, error)
        self.assertIn("cartoon backend godot is unavailable", error)

    def test_preview_rejects_backend_option_on_legacy_project(self):
        project = self.root / "legacy.json"
        project.write_text(json.dumps({"fps": 24, "duration_s": 1, "library": {"digest": "pin"}}))
        out = self.root / "legacy"
        code, error = self.preview(out, "--backend", "synthetic", project=project)
        self.assertEqual(code, 2, error)
        self.assertIn("--backend applies to cartoon projects", error)
        self.assertFalse(out.exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_synthetic_receipt_is_identical_with_or_without_backend_option(self):
        receipts = []
        for name, options in (("default", ()), ("explicit", ("--backend", "synthetic"))):
            out = self.root / name
            code, error = self.preview(out, *options)
            self.assertEqual(code, 0, error)
            receipts.append((out / "receipt.json").read_bytes())
        self.assertNotIn("cartoon_backend", json.loads(receipts[0]))
        self.assertEqual(*receipts)


class BackendCache(unittest.TestCase):
    def test_frame_keys_separate_backends_and_share_default_synthetic(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        scene, cache, raw = root / "picture.json", root / "cache", root / "frames.rgba"
        scene.write_text("{}")
        settings = dict(width=8, height=6, aspect=(4, 3), samples=2, shutter=None)
        identities = {"synthetic": "a" * 64, "godot": "b" * 64, "thorvg": "c" * 64}
        pixels = {name: bytes.fromhex(identity)[:1] * (8 * 6 * 4)
                  for name, identity in identities.items()}

        def render(scene, aspect, fps, width, first, end, samples, shutter, args, *, backend=None):
            Path(args[-1]).write_bytes(pixels[backend or "synthetic"])

        with (patch.object(cartoon_backend, "identity", side_effect=identities.__getitem__),
              patch.object(preview, "render", side_effect=render) as draw):
            for options, backend, hits, entries in (
                ({}, "synthetic", 0, 1),
                ({"backend": "synthetic"}, "synthetic", 1, 1),
                ({"backend": "godot"}, "godot", 0, 2),
                ({"backend": "thorvg"}, "thorvg", 0, 3),
                ({"backend": "godot"}, "godot", 1, 3),
            ):
                with self.subTest(options=options, hits=hits):
                    draw.reset_mock()
                    raw.unlink(missing_ok=True)
                    reused = picture_cache.render(cache, scene, settings, 24, 5, 6, raw, **options)
                    self.assertEqual(reused, hits)
                    self.assertEqual(raw.read_bytes(), pixels[backend])
                    self.assertEqual(len(list(cache.glob("pictures/*/*.rgba"))), entries)
                    if not hits:
                        self.assertEqual(draw.call_args.kwargs, options)
