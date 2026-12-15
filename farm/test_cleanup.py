"""Worker scratch boundaries for published benchmark attempts."""

import fcntl
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from .render import clean_benchmark, workspace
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
