"""Real Metal join failure, ordered publication and compatible serial recovery."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import core, resident
from examples.integration import benchmark, gpu


@unittest.skipUnless(core.HOST.exists(), "make build/core first")
class Flights(unittest.TestCase):
    def test_resume(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            cache = Path(tmp) / "join"
            exchange = resident.Renderer.exchange

            def fail(renderer, lane, ticket, *args):
                if ticket == 2:
                    raise ValueError("bad reply")
                return exchange(renderer, lane, ticket, *args)

            with (
                patch.object(resident.Renderer, "exchange", fail),
                self.assertRaisesRegex(ValueError, "bad reply"),
            ):
                gpu.profile(cache, [432, 434], flights=3)
            self.assertFalse((cache / "ready.jsonl").exists())
            self.assertEqual(len(list(cache.glob("*/frame.json"))), 1)
            resumed = gpu.profile(cache, [432, 434], flights=0)
            self.assertEqual(
                [r["reused"] for r in resumed["rows"]], [True, False, False, False]
            )
            with patch.object(resident.Renderer, "start", side_effect=AssertionError):
                warm = gpu.profile(cache, [432, 434], flights=3)
            self.assertEqual(
                benchmark.identities(resumed["rows"]),
                benchmark.identities(warm["rows"]),
            )
            self.assertTrue(
                all(r["reused"] and r["gpu_s"] is None for r in warm["rows"])
            )

    def test_reversed_replies(self):
        from threading import Event

        second = Event()
        exchange = resident.Renderer.exchange
        completed = []

        def reverse(renderer, lane, ticket, *args):
            result = exchange(renderer, lane, ticket, *args)
            if ticket == 1:
                self.assertTrue(second.wait(30))
            completed.append(ticket)
            if ticket == 2:
                second.set()
            return result

        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.redirect_stdout(io.StringIO()),
            patch.object(resident.Renderer, "exchange", reverse),
        ):
            report = gpu.profile(Path(tmp) / "join", [1016, 1017], flights=2)
            self.assertEqual(completed, [2, 1])
            self.assertEqual([r["ticket"] for r in report["rows"]], [1, 2])
            self.assertEqual([r["witness"] for r in report["rows"]], [True, False])
