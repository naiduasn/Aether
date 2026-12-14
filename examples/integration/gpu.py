"""Profile one verified production range without changing Core or its cache identity."""

import argparse
import math
import os
import signal
import subprocess
import sys
from contextlib import ExitStack
from functools import partial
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
            value = float(lines[0][len(prefix) :])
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


def profile(output, bounds, spp=2, seed=15, batch=1, flights=0):
    # Only socket exchange runs on worker threads. All cache and publication
    # instrumentation stays on the caller, scoped to this standalone CLI.
    core.integer(flights, 0, 3)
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
        return record(original(*args, **kwargs))

    def record(receipt):
        samples[receipt["key"]] = {
            "native_s": None,
            "gpu_s": None,
            "exr_s": None,
            **costs,
        }
        return receipt

    def schedule(items, identity, timeout):
        renderer = resident.Renderer(core.HOST, identity, flights)

        def submit(pool, lane, item):
            start, outgoing, args = item
            directory, key, provenance, _, layout, payload = args
            costs.clear()
            request, finish = core.prepare(directory, key, provenance, layout, payload)
            lookup = costs.copy()
            result = renderer.submit(pool, lane, request, timeout) if request else None

            def consume():
                costs.clear()
                costs.update(lookup)
                pixels = None
                if result:
                    pixels, metrics = result()
                    costs.update(metrics)
                return start, outgoing, record(finish(pixels))

            return consume

        return renderer.schedule(items, submit)

    start = monotonic()
    job = recovery.plan(bounds)
    with ExitStack() as stack:
        stack.enter_context(patch.object(recovery, "verify", capture))
        if flights:
            production = recovery.p
            stack.enter_context(
                patch.object(
                    production, "render", partial(production.render, scheduler=schedule)
                )
            )
        else:
            stack.enter_context(patch.object(core, "subprocess", Native(costs)))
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
    parser.add_argument("--flights", type=int, choices=range(4), default=0)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, recovery.terminate)
    if args.report.exists() or args.report.resolve().is_relative_to(
        args.output.resolve()
    ):
        parser.error("choose a new report outside the recovery directory")
    report = profile(
        args.output, args.range, args.spp, args.seed, args.batch, args.flights
    )
    core.publish_json(args.report, report)


if __name__ == "__main__":
    main()
