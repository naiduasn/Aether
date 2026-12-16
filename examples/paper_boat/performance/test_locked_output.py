"""A failed recovery must never expose an unverified shot to sequence readers."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from examples.paper_boat.performance import build


class LockedOutputTest(unittest.TestCase):
    def test_mismatched_rebake_does_not_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            locks = out / "locks.json"
            bundle = {"camera": None, "project": {}}
            build.write(out / "source/title.json", bundle)
            pin = {"source": build.digest([bundle, {}]), "baked": "0" * 64}
            build.write(locks, {"locks": {"title": pin}})
            ctx = {"story": {"shots": [{"id": "title"}]}, "inputs": {}}
            dest = out / "title.json"
            with patch.object(build, "LOCKS", locks), \
                    patch.object(build, "cmd_source", return_value=(ctx, {"title": {}})), \
                    patch("examples.biscuit.film_check.lock", return_value={"unexpected": True}):
                for existing in (None, b"previous output"):
                    with self.subTest(existing=existing):
                        if existing is not None:
                            dest.write_bytes(existing)
                        with self.assertRaisesRegex(ValueError, "rebaked to a different result"):
                            build.cmd_bake(out, out, build.STORY, only=["title"])
                        self.assertEqual(dest.read_bytes() if dest.exists() else None, existing)
