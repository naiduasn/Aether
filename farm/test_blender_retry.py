"""A Blender render that finished but never published is reused by the job's next attempt."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from . import render

SPEC = {"operation": "blender", "blender": {"cwd": "", "args": ["-P", "a.py"]}}


def attempt(scratch, name):
    work = scratch / ("aether-attempt-" + name * 32)
    (work / "inputs/blender").mkdir(parents=True)
    (work / "inputs/blender/a.py").write_text("print()")
    (work / "inputs/job.json").write_text(json.dumps(SPEC))
    return work


class BlenderRetry(unittest.TestCase):
    def test_retry_reuses_finished_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            args = SimpleNamespace(allow_blender=True, scratch=scratch)

            def blender(argv, cwd, env, log, stop):
                (Path(cwd) / "frame.png").write_bytes(b"png")

            first = attempt(scratch, "a")
            with patch.object(render, "supervise", blender):
                render.blender_job(args, first, SPEC, None, {"seconds": {}})
            # The upload failed: the finished render survives the failure path.
            self.assertFalse(render.discard_unless_rendered(first))
            self.assertTrue((first / "project/frame.png").is_file())

            second = attempt(scratch, "b")
            with patch.object(render, "supervise", side_effect=AssertionError("rendered again")):
                returned = render.blender_job(args, second, SPEC, None, {"seconds": {}})
            self.assertEqual(returned["blender/frame.png"].read_bytes(), b"png")
            self.assertNotIn("blender/a.py", returned)
            self.assertFalse(first.exists())
            # A failure before any render is still discarded.
            self.assertTrue(render.discard_unless_rendered(attempt(scratch, "c")))


if __name__ == "__main__":
    unittest.main()
