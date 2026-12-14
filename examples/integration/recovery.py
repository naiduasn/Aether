"""Plan, resume or verify one contiguous Last Drop production render."""

import argparse
import errno
import fcntl
import json
import signal
import subprocess
import sys
from pathlib import Path

from director.sync import read
from director.timeline import resolve
from director.verify import equal
from engine import core, linear
from engine.core import digest, encode, integer

from . import production as p
from .excerpt import schedule

DEFAULT_TIMEOUT = 300


def timeout_seconds(value):
    seconds = float(value)
    if not 0 < seconds <= 3600:
        raise ValueError("require 0 < renderer timeout <= 3600 seconds")
    return seconds


class RendererTimeout(ValueError):
    """No retries left for a stalled renderer."""


class Timeouts:
    """One budget across probes and frames, even after a successful retry."""

    def __init__(self, seconds, retries):
        self.seconds = seconds
        self.remaining = retries

    def expired(self, operation, *, can_retry=True):
        message = f"{operation}: renderer timed out after {self.seconds:g} seconds"
        if not self.remaining or not can_retry:
            raise RendererTimeout(
                f"{message}. Check the renderer or increase --renderer-timeout-seconds "
                "and repeat the same command. Do not deliver this run."
            ) from None
        self.remaining -= 1
        print(f"{message}, retrying", file=sys.stderr)

    def identity(self, stage):
        while True:
            try:
                return subprocess.check_output(
                    [core.HOST, "--identity"], text=True, timeout=self.seconds
                ).strip()
            except subprocess.TimeoutExpired:
                self.expired(f"{stage} identity")


def plan(bounds=None):
    cut = resolve(read(p.SOURCE), source=p.SOURCE.name)
    equal("revision", p.PIN, cut["revision"])
    parts = p.ranges(cut)
    first, stop = bounds if bounds is not None else (0, cut["frames"])
    integer(first, 0, cut["frames"] - 1)
    integer(stop, first + 1, cut["frames"])
    return {
        "revision": p.PIN,
        "picture": cut["input_sha256"]["aether"],
        "fps": cut["fps"],
        "parts": parts,
        "range": [first, stop],
        "incoming": stop - first,
        "witnesses": sum(
            max(0, min(stop, end) - max(first, tail)) for _, tail, end in parts.values()
        ),
    }


def manifest(job, spp, seed, batch):
    # Independently reconstruct production's keys. Keep the hashed adapter intact
    # and allow verification without calling recover (which can repair a miss).
    model = p.Motion()
    kernel = core.KERNEL.read_bytes()
    first, stop = job["range"]
    shaders = {
        name: digest((p.flight(p.scene(name, model)) + p.RETURN).encode() + kernel)
        for name, (start, _, end) in job["parts"].items()
        if start < stop and first < end
    }
    shared = {
        "picture": job["picture"],
        "fps": job["fps"],
        "width": 1920,
        "height": 804,
        "channels": list(linear.RGB),
        "seed": integer(seed),
        "spp": integer(spp, 1, 64),
        "sampler": "philox4x32-10-v1",
        "shutter": "0",
        "host": digest(core.HOST.read_bytes()),
        "os": subprocess.check_output(["sw_vers", "-buildVersion"], text=True).strip(),
        "driver": digest(Path(core.__file__).read_bytes()),
        "format": digest(Path(linear.__file__).read_bytes()),
        "adapter": digest(Path(p.__file__).read_bytes()),
        "volume": digest(p.noise().tobytes()),
    }
    return dict(
        job, camera=p.CAMERA, shared=shared, shaders=shaders, batch=integer(batch, 1, 2)
    )


def verify(output, spec, rows):
    schedule(spec["parts"], rows, range(*spec["range"]))
    data = p.camera()
    for row in rows:
        frame = integer(row["frame"])
        part = row["provenance"]["part"]
        start, stop, end = spec["parts"][part]
        provenance = {
            "revision": p.PIN,
            "camera": p.CAMERA,
            "batch": spec["batch"],
            "part": part,
            "frames": [start, stop],
            "handle": [stop, end],
        }
        key = dict(
            spec["shared"],
            frame=frame,
            part=part,
            shader=spec["shaders"][part],
            pose=digest(p.pose(data, frame)),
        )
        name = digest(encode(key))
        label = f"frame {frame} {part}"
        equal(label + " key", name, row["key"])
        equal(label + " provenance", encode(provenance), encode(row["provenance"]))
        if row["witness"] is not (frame >= stop):
            raise ValueError(f"{label}: invalid witness flag")
        folder = output / name
        saved = core.cached(
            folder / "linear.exr",
            folder / "frame.json",
            key,
            key["width"],
            key["height"],
        )
        if saved is None:
            raise ValueError(f"{label}: damaged or missing cache entry")
        # Core allows reuse across batch sizes. The original owner and camera
        # must still agree with the downstream delivery reader.
        integer(saved["created"]["batch"], 1, 2)
        for field in ("revision", "camera", "part", "frames", "handle"):
            equal(
                label + " origin " + field, provenance[field], saved["created"][field]
            )
        for field in ("sha256", "pixels"):
            equal(label + " " + field, saved[field], row[field])


def render(output, spec, retries, timeouts):
    # Keep production's expensive shared setup across successes. If its generator
    # dies, restart at the failed absolute ID, including any committed witness.
    first, stop = spec["range"]
    stream = None
    rows, failed = [], []
    for frame in range(first, stop):
        parts = [
            name for name, (a, _, b) in spec["parts"].items() if a <= frame < b
        ]
        for attempt in range(retries + 1):
            if stream is None:
                stream = p.render(
                    output,
                    range(frame, stop),
                    batch=spec["batch"],
                    spp=spec["shared"]["spp"],
                    seed=spec["shared"]["seed"],
                    renderer_timeout=timeouts.seconds,
                )
            try:
                group = []
                for part in parts:
                    group.append(next(stream))
            except subprocess.TimeoutExpired as exc:
                stream = None
                operation = "render identity" if "--identity" in exc.cmd else f"render {part}"
                timeouts.expired(f"frame {frame} {operation}", can_retry=attempt < retries)
                continue
            except (subprocess.CalledProcessError, OSError) as exc:
                # A full disk or inaccessible cache is a job failure. Retrying
                # across every remaining frame cannot repair it.
                if isinstance(exc, OSError) and exc.errno not in (
                    None,
                    errno.EIO,
                    errno.EAGAIN,
                    errno.EINTR,
                    errno.ETIMEDOUT,
                ):
                    raise OSError(f"frame {frame}: {exc}") from exc
                stream = None
                print(f"frame {frame} attempt {attempt + 1}: {exc}", file=sys.stderr)
                if attempt == retries:
                    failed.append(frame)
                continue
            except (ValueError, StopIteration) as exc:
                raise ValueError(
                    f"frame {frame}: invalid production result: {exc}"
                ) from exc
            schedule(spec["parts"], group, [frame])
            rows.extend(group)
            for row in group:
                print(json.dumps(row), flush=True)
            break
    if failed:
        raise ValueError(f"failed frames: {failed}")
    return rows


def run(output, job, spp, seed, batch, retries, check, timeout=DEFAULT_TIMEOUT):
    timeouts = Timeouts(timeout_seconds(timeout), integer(retries, 0, 3))
    if not check:
        output.mkdir(parents=True, exist_ok=True)
    with (output / ".lock").open("rb" if check else "ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        settings = output / "render.json"
        ready = output / "ready.jsonl"
        spec = manifest(job, spp, seed, batch)
        try:
            spec["shared"]["renderer"] = timeouts.identity("verify" if check else "setup")
        except (RendererTimeout, subprocess.CalledProcessError, OSError):
            if not check and ready.exists() and settings.exists():
                # Only withdraw an earlier log for the same static inputs.
                # Never use a saved renderer identity to authorize a render.
                saved = settings.read_bytes()
                spec["shared"]["renderer"] = json.loads(saved)["shared"]["renderer"]
                if saved == encode(spec):
                    ready.unlink()
            raise
        if check or settings.exists() or ready.exists():
            if settings.read_bytes() != encode(spec):
                raise ValueError(
                    "render settings or inputs changed, use another output"
                )
        else:
            core.publish_json(settings, spec)
        if check:
            rows = [json.loads(line) for line in ready.read_bytes().splitlines()]
        else:
            ready.unlink(missing_ok=True)
            rows = render(output, spec, retries, timeouts)
        verify(output, spec, rows)
        current = manifest(plan(job["range"]), spp, seed, batch)
        current["shared"]["renderer"] = timeouts.identity("final verification")
        if current != spec or settings.read_bytes() != encode(spec):
            raise ValueError("render inputs changed during run")
        if not check:
            core.publish(ready, lambda f: f.writelines(encode(r) + b"\n" for r in rows))
        print(f"verified {len(rows)} rows in {ready}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--verify", action="store_true")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--range", nargs=2, type=int, metavar=("FIRST", "STOP"))
    scope.add_argument("--full", action="store_true")
    parser.add_argument("--spp", type=int)
    parser.add_argument("--seed", type=int, default=15)
    parser.add_argument("--batch", type=int, default=1)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument(
        "--renderer-timeout-seconds",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="seconds per native renderer call (default %(default)s, maximum 3600)",
    )
    a = parser.parse_args()
    try:
        job = plan(a.range)
        if a.plan:
            timeout_seconds(a.renderer_timeout_seconds)
            print(json.dumps(job))
            return
        if a.output is None or a.spp is None or not (a.range or a.full):
            parser.error(
                "require output, --spp and either --range FIRST STOP or --full"
            )
        run(
            a.output, job, a.spp, a.seed, a.batch, a.retries, a.verify,
            a.renderer_timeout_seconds,
        )
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        parser.error(str(exc))


def terminate(signum, _frame):
    # Unwind subprocess.run so it kills and waits for its direct child.
    signal.signal(signum, signal.SIG_IGN)
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, terminate)
    main()
