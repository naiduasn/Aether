"""Build the full rotated report with synthetic timings and check the farm reader."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from examples.integration import benchmark, longrun
from farm.benchmark import PARTS, verify_report


def trial(root, windows, processes, flights):
    elapsed = 100 / (processes + flights)
    reports = []
    for span in windows:
        for first, stop in benchmark.chunks(*span, processes):
            spec = {
                "parts": PARTS,
                "shared": {
                    "width": 1920,
                    "height": 804,
                    "renderer": "fixture",
                    "seed": 15,
                    "spp": 2,
                },
                "batch": 1,
                "range": [first, stop],
            }
            rows = []
            for f in range(first, stop):
                for part, (a, b, c) in PARTS.items():
                    if a <= f < c:
                        rows.append(
                            {
                                "frame": f,
                                "part": part,
                                "provenance": {"part": part},
                                "witness": f >= b,
                                "key": "b" * 64,
                                "pixels": "a" * 64,
                                "sha256": "c" * 64,
                                "reused": False,
                                "seconds": 1,
                                "native_s": 0.5,
                                "gpu_s": 0.4,
                                "ticket": len(rows) + 1,
                                "lane": len(rows) % max(1, flights),
                            }
                        )
            reports.append(
                {
                    "spec": spec,
                    "rows": rows,
                    "flights": flights,
                    "elapsed_s": elapsed / 2,
                }
            )
    rows = [r for report in reports for r in report["rows"]]
    return {
        "processes": processes,
        "flights": flights,
        "elapsed_s": elapsed,
        "incoming": 96,
        "witnesses": 40,
        "incoming_fps": 96 / elapsed,
        "chunks": reports,
    }, benchmark.identities(rows)


class LongRun(unittest.TestCase):
    def test_film_defaults_to_four_and_accepts_eight(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(benchmark, "trial", trial),
        ):
            root = Path(tmp)
            longrun.compare(root / "comparison", scale=True)
            report = root / "comparison" / "comparison.json"
            shared = json.loads(report.read_bytes())["trials"][0]["chunks"][0]["spec"][
                "shared"
            ]
            output = root / "film"
            job = {"range": [0, 1440]}
            with (
                patch.object(longrun.recovery, "plan", return_value=job),
                patch.object(
                    longrun.recovery, "manifest", return_value={"shared": shared}
                ),
                patch.object(
                    longrun.recovery.Timeouts, "identity", return_value="other"
                ) as identity,
                patch.object(
                    benchmark, "trial", side_effect=ValueError("end fixture")
                ) as render,
            ):
                with self.assertRaisesRegex(
                    ValueError, "renderer or render inputs differ"
                ):
                    longrun.film(output, report)
                render.assert_not_called()

                identity.return_value = "fixture"
                with self.assertRaisesRegex(ValueError, "end fixture"):
                    longrun.film(output, report)
                render.assert_called_once_with(output, [[0, 1440]], 4, 0)
                render.reset_mock()
                with self.assertRaisesRegex(ValueError, "end fixture"):
                    longrun.film(output, report, processes=8)
                render.assert_called_once_with(output, [[0, 1440]], 8, 0)

    def test_matrix(self):
        for op in ("benchmark-long", "benchmark-scale"):
            with self.subTest(operation=op):
                self.check_matrix(op)

    def check_matrix(self, op):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(benchmark, "trial", trial),
        ):
            root = Path(tmp) / "test"
            longrun.compare(root, scale=op == "benchmark-scale")
            (root / "farm.json").write_text("{}")
            (root / "timing.json").write_text('{"total":2000}')
            verify_report(root, operation=op)
            path = root / "comparison.json"
            data = json.loads(path.read_bytes())
            data["trials"][-1]["chunks"][-1]["rows"][-1]["key"] = "0" * 64
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "differs from serial"):
                verify_report(root, operation=op)
