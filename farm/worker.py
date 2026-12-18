"""Portable outbound-only worker. Requires only Python 3.9+ and macOS tools."""

import argparse
import http.client
import json
import os
import secrets
import ssl
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from functools import partial
from pathlib import Path

from . import upgrade
from .probe import capabilities, output, report
from .render import (
    BLENDER,
    CACHE_LIMIT,
    LogStream,
    backends,
    clean_benchmark,
    execute,
    housekeeping,
    refresh_engine,
    workspace,
)
from .transfer import Refused, request


def device_key(folder):
    path = folder / "device.key"
    if not path.exists():
        with path.open("x") as stream:
            stream.write(secrets.token_urlsafe(32))
    return path.read_text().strip()


def send(config, context, key, payload):
    connection = http.client.HTTPSConnection(
        config["host"], config["port"], context=context, timeout=10
    )
    try:
        headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
        if config.get("invitation"):
            headers["Invitation"] = config["invitation"]
        connection.request("POST", "/v1/heartbeat", json.dumps(payload), headers)
        response = connection.getresponse()
        if response.status in (401, 403):
            raise SystemExit(
                "Worker denied. Check revocation or request a new package for this Mac."
            )
        if response.status != 200:
            raise RuntimeError(f"heartbeat returned HTTP {response.status}")
        return json.load(response)
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--engine", type=Path, help="opt into rendering from this trusted Aether checkout"
    )
    parser.add_argument("--library", type=Path, help="installed trusted Aether Library")
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--allow-blender",
        action="store_true",
        # The environment also reaches a self-updated release through an older launcher,
        # which would reject the unknown flag.
        default=os.environ.get("AETHER_ALLOW_BLENDER") == "1",
        help="run Blender jobs (or AETHER_ALLOW_BLENDER=1): editor scripts execute on this Mac",
    )
    parser.add_argument("--allow-battery", action="store_true")
    parser.add_argument("--scratch", type=Path, default=Path.home())
    parser.add_argument(
        "--cache-limit",
        type=int,
        default=CACHE_LIMIT,
        metavar="BYTES",
        help="cap the Director frame cache under the scratch volume (0 keeps every frame)",
    )
    parser.add_argument("--preview-python", default="resonance/.venv/bin/python")
    parser.add_argument("--production-python", default="build/linear/bin/python")
    args = parser.parse_args()
    if not args.scratch.is_dir():
        parser.error("--scratch must be an existing directory")
    if args.engine:
        args.engine = args.engine.resolve(strict=True)
        args.scratch = args.scratch.resolve()
        if args.library:
            args.library = args.library.resolve(strict=True)
        args.preview_python = str(args.engine / args.preview_python)
        args.production_python = str(args.engine / args.production_python)
    os.umask(0o077)
    root, revision = upgrade.registration()
    args.registration = root
    if not (root / "worker.json").is_file():
        raise SystemExit(
            f"Missing worker.json in {root}. Run Install-Worker-Update.command "
            "and select the original worker folder containing device.key, "
            "or extract a new enrollment package for a new worker."
        )
    try:
        housekeeping(args)
    except (OSError, TypeError, ValueError) as exc:
        print(f"Housekeeping skipped: {exc}", flush=True)
    config = json.loads((root / "worker.json").read_text())
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cafile=str(root / "coordinator.pem"))
    key = device_key(root)
    print(f"Checking Metal and tools for {config['host']} …", flush=True)
    if not args.once:
        print("Keep this window open to stay connected. Press Control-C to stop.", flush=True)
    static = capabilities(args.preview_python, args.production_python)
    if args.engine:
        static["tools"].update(
            gpu_benchmark="1",
            gpu_benchmark_long="1",
            gpu_benchmark_scale="1",
            gpu_benchmark_film="1",
            gpu_benchmark_film_8="1",
            benchmark_cleanup="1",
        )
        # Advertise what current main can run, not what the checkout had at the last job.
        failed = refresh_engine(args.engine)
        if failed:
            print(f"Engine refresh failed, advertising the current checkout: {failed}", flush=True)
        # Only backends whose trusted adapter reports a pinned identity. Sampled at startup.
        static["tools"].update(backends(args.preview_python, args.engine))
        if not args.once:
            static["tools"]["worker_revision"] = revision
    if args.allow_blender:
        version = output(BLENDER, "--version")
        if not args.engine or not version:
            raise SystemExit(f"--allow-blender needs a render worker and {BLENDER}")
        static["tools"]["blender"] = version.splitlines()[0][:256]
    call = partial(request, config, context, key)
    with ThreadPoolExecutor(max_workers=1) as pool:
        stop = threading.Event()
        try:
            poll(args, config, context, key, static, call, pool, stop)
        finally:
            # Stop the isolated renderer group before waiting for the pool on Control-C.
            stop.set()


def poll(args, config, context, key, static, call, pool, stop=None):
    stop = stop or threading.Event()
    pending = claim = log = None
    attempted = None
    previous = None
    while True:
        try:
            payload = report(static, args.scratch, not args.allow_battery)
            if pending is not None and claim.get("spec", {}).get("operation") in (
                "benchmark-long",
                "benchmark-scale",
                "benchmark-film",
            ):
                output = workspace(args, claim) / "output"
                if claim["spec"]["operation"] != "benchmark-film":
                    total = 12 if claim["spec"]["operation"] == "benchmark-scale" else 18
                    progress = (
                        f"{sum(1 for _ in output.glob('trial-*/result.json'))}/{total} trials"
                    )
                else:
                    progress = f"{sum(1 for _ in output.glob('*-*/cache/*/frame.json'))}/1480 rows"
                payload["tools"] = dict(static["tools"], benchmark_progress=progress)
            status = send(config, context, key, payload)
            config.pop("invitation", None)
            tools = static["tools"]
            if "worker_revision" in tools:
                upgrade.activate(args.registration, tools["worker_revision"])
                update = status.get("upgrade")
                if pending is None and update and update["request_id"] != attempted:
                    attempted = update["request_id"]
                    try:
                        upgrade.stage(args.registration, args.engine, update["revision"])
                        upgrade.launch(args.registration, update["revision"])
                    except (OSError, ValueError, subprocess.SubprocessError) as exc:
                        tools["upgrade_error"] = " ".join(str(exc).split())[:240] or "update failed"
                        print(tools["upgrade_error"], flush=True)

            message = [f"{status['name']} • {status['state']} • {static['gpu'] or 'no GPU'}"]
            for profile, reasons in status["blocked"].items():
                message.append(f"{profile}: {', '.join(reasons) or 'ready'}")
            summary = "\n".join(message)
            if args.engine and pending is None:
                claim = call(
                    "POST",
                    "/v1/claim",
                    headers={
                        "Library": "1" if args.library else "0",
                        "Benchmark-Cleanup": "0" if args.once else "1",
                        "GPU-Benchmark": "1",
                        "GPU-Benchmark-Long": "1",
                        "GPU-Benchmark-Scale": "1",
                        "GPU-Benchmark-Film": "1",
                    },
                )
                if claim and "cleanup" in claim:
                    stop.clear()
                    pending = pool.submit(clean_benchmark, args, claim, call, stop)
                elif claim:
                    stop.clear()
                    base = "/v1/work/" + claim["attempt"]
                    log = LogStream(call, base, workspace(args, claim) / "render.log")
                    pending = pool.submit(execute, args, claim, call, stop, log)
            elif pending is not None and "cleanup" not in claim and not pending.done():
                try:
                    call("POST", "/v1/work/" + claim["attempt"] + "/renew")
                    log.flush()
                except Refused as exc:
                    # Cancelled, drained to battery, expired or superseded. Stop rendering now.
                    if exc.status == 409:
                        stop.set()
                    summary = f"Attempt withdrawn: {exc}"
        except ssl.SSLCertVerificationError:
            raise SystemExit(
                "Coordinator certificate mismatch. Check the host and package."
            ) from None
        except (OSError, http.client.HTTPException, RuntimeError) as exc:
            if args.once and pending is None:
                raise SystemExit(str(exc)) from None
            summary = f"Disconnected: {exc}. Retrying in 10 seconds."
        if summary != previous:
            print(summary, flush=True)
            previous = summary
        if pending is not None:
            if not wait([pending], timeout=10).done:
                continue
            try:
                success = pending.result()
            except (RuntimeError, OSError, http.client.HTTPException) as error:
                print(error, flush=True)
                success = False
            pending = None
            try:
                housekeeping(args, keep=claim.get("attempt"))
            except (OSError, TypeError, ValueError) as exc:
                print(f"Housekeeping skipped: {exc}", flush=True)
            if args.once:
                raise SystemExit(0 if success else 1)
        elif args.once:
            return
        else:
            time.sleep(10)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
