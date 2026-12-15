"""Worker scratch boundaries for published benchmark attempts."""

import fcntl
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from . import render
from .render import clean_benchmark, discard, housekeeping, prune_cache, workspace
from .transfer import sha


class Cleanup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.args = SimpleNamespace(scratch=Path(tmp.name))
        self.task = {
            "attempt": "a" * 32,
            "job": "b" * 32,
            "worker": "mini",
            "operation": "benchmark",
        }
        self.work = workspace(self.args, self.task)
        out = self.work / "output"
        self.cache = out / "trial-1-p1/1-2/cache"
        self.frame = self.cache / ("c" * 64) / "linear.exr"
        self.frame.parent.mkdir(parents=True)
        self.frame.write_bytes(b"frame")
        self.lock = self.cache / ".lock"
        self.lock.touch()
        (self.work / "attempt.json").write_text(json.dumps(self.task))
        (self.work / "farm.json").write_text(json.dumps(self.task))
        self.report = out / "comparison.json"
        row = {"key": self.frame.parent.name, "sha256": sha(self.frame)}
        chunk = {"spec": {"range": [1, 2]}, "rows": [row]}
        trial = {"processes": 1, "mode": "f3", "chunks": [chunk]}
        self.report.write_text(json.dumps({"matched_serial": True, "trials": [trial]}))
        self.task["cleanup"] = sha(self.report)

    def clean(self):
        call = Mock()
        clean_benchmark(self.args, self.task, call, threading.Event())
        return call.call_args.kwargs["data"]

    def test_verified_only_and_replay(self):
        other = self.frame.with_name("frame.json")
        other.touch()
        self.assertEqual(self.clean(), {"removed": 1, "bytes": 5, "missing": 0, "skipped": 0})
        self.assertFalse(self.frame.exists())
        self.assertTrue(other.exists() and self.report.exists() and self.lock.exists())
        self.assertEqual(self.clean()["missing"], 1)

    def test_scaling_layout(self):
        self.task["operation"] = "benchmark-scale"
        (self.work / "farm.json").write_text(json.dumps(self.task))
        self.cache.parent.parent.rename(self.report.parent / "trial-01-p8")
        self.report.write_text(self.report.read_text().replace('"f3"', '"p8"'))
        self.task["cleanup"] = sha(self.report)
        self.assertEqual(self.clean()["removed"], 1)

    def test_long_layout(self):
        self.task["operation"] = "benchmark-long"
        (self.work / "farm.json").write_text(json.dumps(self.task))
        self.cache.parent.parent.rename(self.report.parent / "trial-01-f3")
        self.assertEqual(self.clean()["removed"], 1)

    def test_preserve_busy_or_changed(self):
        with self.lock.open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.clean()["skipped"], 1)
        self.frame.write_bytes(b"changed")
        self.assertEqual(self.clean()["skipped"], 1)
        self.assertTrue(self.frame.exists())

    def test_preserve_linked_files_and_directories(self):
        external = self.args.scratch / "external"
        self.frame.rename(external)
        self.frame.symlink_to(external)
        self.assertEqual(self.clean()["skipped"], 1)
        self.assertTrue(self.frame.is_symlink())
        self.frame.unlink()
        external.rename(self.frame)
        self.cache.rename(external)
        self.cache.symlink_to(external)
        self.assertEqual(self.clean()["skipped"], 1)
        self.assertTrue(self.frame.exists())

    def test_reject_film_wrong_owner_and_unpublished_report(self):
        for changes in (
            {"operation": "benchmark-film"},
            {"worker": "other"},
            {"cleanup": "d" * 64},
        ):
            original = self.task
            self.task = original | changes
            self.assertEqual(self.clean()["skipped"], 1)
            self.assertTrue(self.frame.exists())
            self.task = original


class Reclaim(unittest.TestCase):
    """Scratch is reclaimed between jobs: stale workspaces and the frame cache."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scratch = Path(tmp.name)

    def attempt(self, name, age):
        path = self.scratch / ("aether-attempt-" + name)
        path.mkdir()
        (path / "attempt.json").write_text("{}")
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
        return path

    def frames(self, count):
        root = self.scratch / "aether-cache/director/pictures/ab"
        root.mkdir(parents=True)
        paths = []
        for i in range(count):
            path = root / (f"{i:064x}.rgba")
            path.write_bytes(b"x" * 10)
            os.utime(path, (1000 + i, 1000 + i))
            paths.append(path)
        return paths

    def test_only_stale_attempts_are_removed(self):
        old = self.attempt("a" * 32, 3 * 86400)
        fresh = self.attempt("b" * 32, 60)
        kept = self.attempt("c" * 32, 3 * 86400)
        counts = housekeeping(SimpleNamespace(scratch=self.scratch), keep="c" * 32, now=time.time())
        self.assertEqual(counts["workspaces"], 1)
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists() and kept.exists())

    def test_symlinked_workspace_is_not_followed(self):
        external = self.scratch / "external"
        external.mkdir()
        link = self.scratch / ("aether-attempt-" + "d" * 32)
        link.symlink_to(external, target_is_directory=True)
        self.assertFalse(discard(link))
        self.assertTrue(external.exists())

    def test_prune_cache_drops_oldest_first(self):
        paths = self.frames(5)
        freed = prune_cache(self.scratch / "aether-cache", 25)
        self.assertEqual(freed, 30)  # 50 bytes retained 20
        self.assertEqual([p.exists() for p in paths], [False, False, False, True, True])

    def test_prune_cache_respects_limit_and_symlinks(self):
        self.assertEqual(prune_cache(self.scratch / "aether-cache", 0), 0)
        self.frames(2)
        external = self.scratch / "external.rgba"
        external.write_bytes(b"x" * 100)
        (self.scratch / "aether-cache/director/pictures/ab" / ("e" * 64 + ".rgba")).symlink_to(
            external
        )
        self.assertEqual(prune_cache(self.scratch / "aether-cache", 1), 20)
        self.assertTrue(external.exists())


class Publish(unittest.TestCase):
    """Workspace lifetime follows publication, not the claim."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.args = SimpleNamespace(scratch=Path(tmp.name))
        self.stop = threading.Event()

    def run_once(self, operation, published):
        claim = {
            "attempt": "a" * 32,
            "job": "b" * 32,
            "worker": "mini",
            "spec": {"operation": operation},
        }
        work = workspace(self.args, claim)

        def job(*_):
            if not published:
                raise RuntimeError("boom")
            (work / "timing.json").write_text("{}")
            return {"timing.json": work / "timing.json"}

        with (
            patch.object(render, "fetch_inputs"),
            patch.object(render, "run_job", side_effect=job),
            patch.object(render, "push", return_value={"bytes": 0, "reused": 0}),
            patch.object(render, "sha", return_value="c" * 64),
            patch.object(render, "report_failure") as failure,
        ):
            result = render.execute(self.args, claim, Mock(), self.stop, Mock())
        return result, work, failure

    def test_published_preview_discards_workspace(self):
        result, work, _ = self.run_once("preview", True)
        self.assertTrue(result)
        self.assertFalse(work.exists())

    def test_published_benchmark_keeps_workspace_for_cleanup(self):
        result, work, _ = self.run_once("benchmark", True)
        self.assertTrue(result)
        self.assertTrue(work.exists())

    def test_failure_reports_then_discards_workspace(self):
        result, work, failure = self.run_once("preview", False)
        self.assertFalse(result)
        failure.assert_called_once()
        self.assertFalse(work.exists())
