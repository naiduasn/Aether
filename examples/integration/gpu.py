"""Profile one verified production range without changing Core or its cache identity."""

import argparse
import math
import os
import signal
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from statistics import median
from time import monotonic
from unittest.mock import patch

from engine import core, resident

from . import recovery
from .run import PARTS


def gpu_seconds(stderr, wall, prefix=b"GPU "):
    # One Core invocation per miss. Never shift a missing sample onto the next ID.
    lines = [line for line in stderr.splitlines() if line.startswith(prefix)]
    if len(lines) == 1:
        try:
            value = float(lines[0][len(prefix):])
            if 0 < value <= wall:
                return value
        except ValueError:
            pass
    return None


def distribution(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return {"n": 0, "median": None, "p95": None}
    return {
        "n": len(values),
        "median": median(values),
        "p95": values[math.ceil(0.95 * len(values)) - 1],
    }


def scenes(rows):
    result = {}
    for part in PARTS:
        fresh = [r for r in rows if r["part"] == part and not r["reused"]]
        if fresh:
            result[part] = {
                field: distribution(r[field] for r in fresh)
                for field in ("seconds", "gpu_s", "native_s", "exr_s")
            }
    return result


def timed(fn, totals, name):
    def call(*args, **kwargs):
        start = monotonic()
        try:
            return fn(*args, **kwargs)
        finally:
            totals[name] = totals.get(name, 0) + monotonic() - start

    return call


class Native:
    """Scoped substitute for core.subprocess. Production's identity probes stay untouched."""

    def __init__(self, costs):
        self.costs = costs

    def check_output(self, command, **kwargs):
        if command != [core.HOST, "--volume"]:
            return subprocess.check_output(command, **kwargs)
        start = monotonic()
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            env=dict(os.environ, CORE_TIMING="1", CORE_SETUP="1"),
            **kwargs,
        )
        wall = monotonic() - start
        sys.stderr.buffer.write(result.stderr)
        result.check_returncode()
        self.costs.update(native_s=wall, gpu_s=gpu_seconds(result.stderr, wall))
        self.costs["setup_s"] = gpu_seconds(result.stderr, wall, b"SETUP ")
        return result.stdout


class Persistent(Native):
    renderer = None

    def check_output(self, command, **kwargs):
        if command != [core.HOST, "--volume"]:
            return super().check_output(command, **kwargs)
        if self.renderer is None:
            identity = subprocess.check_output([core.HOST, "--identity"], timeout=kwargs["timeout"])
            self.renderer = resident.Renderer(core.HOST, identity)
        pixels, metrics = self.renderer.render(kwargs["input"], kwargs["timeout"])
        self.costs.update(metrics)
        return self.renderer.identity + pixels

    def close(self):
        if self.renderer:
            self.renderer.close()


def profile(output, bounds, spp=2, seed=15, batch=1, flights=0):
    # Single-threaded CLI only. Observe existing boundaries for the duration of
    # this run, including fsync and round-trip verification inside publish_frame.
    stages, costs, samples = {}, {}, {}
    original = core.recover
    verify = recovery.verify
    verified = {}

    def capture(directory, spec, rows):
        verify(directory, spec, rows)
        # Retain the values under recovery's lock. Use only after successful publication.
        verified.update(spec=spec, rows=rows)

    def observe(*args, **kwargs):
        costs.clear()
        receipt = original(*args, **kwargs)
        samples[receipt["key"]] = {
            "native_s": None,
            "gpu_s": None,
            "exr_s": None,
            **costs,
        }
        return receipt

    start = monotonic()
    job = recovery.plan(bounds)
    with ExitStack() as stack:
        stack.enter_context(patch.object(recovery, "verify", capture))
        native = Persistent(costs) if flights else Native(costs)
        if flights:
            stack.callback(native.close)
        stack.enter_context(patch.object(core, "subprocess", native))
        stack.enter_context(patch.object(core, "recover", observe))
        for module, field, totals, name in [
            (core, "cached", costs, "cache_s"),
            (core, "publish_frame", costs, "exr_s"),
            (core, "publish_json", costs, "records_s"),
            (recovery, "manifest", stages, "manifests_s"),
            (recovery, "render", stages, "render_s"),
            (recovery, "verify", stages, "verify_s"),
        ]:
            stack.enter_context(
                patch.object(module, field, timed(getattr(module, field), totals, name))
            )
        recovery.run(output, job, spp, seed, batch, 0, False)
    elapsed = monotonic() - start
    rows = []
    for row in verified["rows"]:
        rows.append(
            dict(row, part=row["provenance"]["part"], **samples.pop(row["key"]))
        )
    spec = verified["spec"]
    return {
        "spec": spec,
        "flights": flights,
        "elapsed_s": elapsed,
        "incoming_fps": job["incoming"] / elapsed,
        "stages": stages,
        "scenes": scenes(rows),
        "rows": rows,
        "encoding_s": None,
        "gpu_overlap_s": None,
        "gpu_utilization": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--range", nargs=2, type=int, required=True)
    parser.add_argument("--spp", type=int, default=2)
    parser.add_argument("--seed", type=int, default=15)
    parser.add_argument("--batch", type=int, default=1)
    parser.add_argument("--flights", type=int, choices=(0, 1), default=0)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, recovery.terminate)
    if args.report.exists() or args.report.resolve().is_relative_to(
        args.output.resolve()
    ):
        parser.error("choose a new report outside the recovery directory")
    report = profile(args.output, args.range, args.spp, args.seed, args.batch, args.flights)
    core.publish_json(args.report, report)


if __name__ == "__main__":
    main()
