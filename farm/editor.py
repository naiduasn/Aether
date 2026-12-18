"""Editing Mac CLI. This credential can submit, follow and fetch jobs, never enroll workers."""

import json
import secrets
import ssl
import sys
import time
from contextlib import suppress
from pathlib import Path

from .bundle import result_kind, snapshot, verify
from .registry import digest
from .render import load
from .transfer import check, pull, push, relative, request, sha


def commands(parser, group):
    parser.add_argument("--editor", type=Path, help="editor credential exported by the coordinator")
    group.add_parser("editor").add_argument("output", type=Path)
    group.add_parser("jobs")
    submit = group.add_parser("submit")
    submit.add_argument(
        "operation",
        choices=(
            "preview",
            "sequence",
            "production",
            "benchmark",
            "benchmark-long",
            "benchmark-scale",
            "benchmark-film",
            "blender",
        ),
    )
    submit.add_argument("project", nargs="?", type=Path)
    submit.add_argument("--cwd", default="", help="blender: folder inside the project to run in")
    submit.add_argument(
        "--arg", action="append", help="blender: one Blender argument, repeated (--arg=-P)"
    )
    submit.add_argument("--worker", help="run only on this worker (default: any eligible worker)")
    submit.add_argument("--frames", help="absolute first:stop, exclusive stop")
    submit.add_argument("--samples", type=int, default=2)
    submit.add_argument(
        "--processes", type=int, choices=(4, 8), help="benchmark-film only (default: 4)"
    )
    submit.add_argument("--width", type=int)
    submit.add_argument("--instruments", type=Path)
    submit.add_argument("--library", type=Path, help="cartoon Library folder (cartoon projects)")
    submit.add_argument(
        "--backend",
        choices=("synthetic", "godot", "thorvg"),
        help="cartoon picture backend (default synthetic)",
    )
    submit.add_argument(
        "--backend-identity", help="require this exact backend identity (see workers --json)"
    )
    submit.add_argument("--priority", type=int, default=0, help="-100 to 100, higher runs first")
    submit.add_argument("--retries", type=int, default=1, help="automatic retries, 0 to 5")
    submit.add_argument(
        "--outputs",
        action="append",
        choices=("exr", "stems"),
        default=[],
        help="also return production EXRs or preview stems (repeatable)",
    )
    fetch = group.add_parser("fetch")
    fetch.add_argument("id")
    fetch.add_argument("output", type=Path)
    fetch.add_argument("--exr", action="store_true", help="also download returned EXRs")
    fetch.add_argument("--stems", action="store_true", help="also download returned stems")
    group.add_parser("status").add_argument("id")
    logs = group.add_parser("logs")
    logs.add_argument("id")
    logs.add_argument("--follow", action="store_true")
    logs.add_argument("--attempt")
    group.add_parser("cancel").add_argument("id")
    priority = group.add_parser("priority")
    priority.add_argument("id")
    priority.add_argument("priority", type=int)


ACTIONS = ("submit", "jobs", "fetch", "status", "logs", "cancel", "priority")


def issue(root, config, output):
    key = secrets.token_urlsafe(32)
    with output.open("x") as f:
        json.dump(dict(config, token=key, cert=(root / "coordinator.pem").read_text()), f)
    (root / "editor.sha256").write_text(digest("Bearer " + key))
    print(f"Keep {output} private. Previous editor credentials have been invalidated.")


def job_id(value):
    check(len(value) == 32 and all(c in "0123456789abcdef" for c in value), "invalid job ID")
    return value


def run(args):
    config = load(args.editor or args.state / "editor.json")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=config["cert"])

    def call(method, path, **kwargs):
        return request(config, context, config["token"], method, path, **kwargs)

    if args.action == "jobs":
        print(json.dumps(call("GET", "/v1/jobs"), indent=2))
    elif args.action == "status":
        print(json.dumps(call("GET", "/v1/jobs/" + job_id(args.id)), indent=2))
    elif args.action == "cancel":
        call("POST", f"/v1/jobs/{job_id(args.id)}/cancel")
        print(f"Cancelled {args.id}")
    elif args.action == "priority":
        call("POST", f"/v1/jobs/{job_id(args.id)}/priority", data={"priority": args.priority})
        print(f"Priority {args.priority} for {args.id}")
    elif args.action == "submit":
        start = time.monotonic()
        spec, paths = snapshot(args)
        stats = push(call, "/v1", {spec.files[name]: path for name, path in paths.items()})
        reply = call(
            "POST",
            "/v1/jobs",
            data={
                "spec": spec.model_dump(),
                "priority": args.priority,
                "retries": args.retries,
            },
        )
        stats["seconds"] = round(time.monotonic() - start, 3)
        print(json.dumps({"submitted": reply["id"], "transfer": stats}), file=sys.stderr)
        print(reply["id"])
    elif args.action == "logs":
        offset, attempt = 0, args.attempt
        while True:
            query = f"?offset={offset}" + (f"&attempt={attempt}" if attempt else "")
            reply = call("GET", f"/v1/jobs/{job_id(args.id)}/log{query}")
            if attempt is None and reply["attempt"]:
                attempt = reply["attempt"]
            sys.stdout.write(reply["text"])
            sys.stdout.flush()
            offset = reply["offset"]
            if reply["text"]:
                continue
            if not args.follow or reply["state"] not in ("queued", "running"):
                break
            if not reply["running"] and reply["attempts"] and reply["attempts"][-1] != attempt:
                # A retry started. Follow the new attempt from its beginning.
                attempt, offset = reply["attempts"][-1], 0
                print(f"\n--- attempt {attempt} ---", flush=True)
            time.sleep(2)
    else:
        fetch(args, call)


def fetch(args, call):
    """Download the requested artifacts into a resumable staging folder, verify, then rename."""
    job = job_id(args.id)
    check(not args.output.exists(), "choose a fresh destination")
    start = time.monotonic()
    status = call("GET", "/v1/jobs/" + job)
    check(status["state"] == "published" and status["result"], f"job is {status['state']}")
    spec, files = status["spec"], status["result"]
    wanted = {"review"} | {k for k, on in (("exr", args.exr), ("stems", args.stems)) if on}
    selected = {n: f for n, f in files.items() if result_kind(n, spec) in wanted}
    for kind in wanted - {"review"}:
        check(
            any(result_kind(n, spec) == kind for n in files),
            f"job returned no {kind}. Request it with submit --outputs {kind}",
        )
    # Keep partial downloads beside the destination so a rerun resumes them.
    selection = "-".join(sorted(wanted))
    partial = args.output.parent / f".{args.output.name}.{job}.partial"
    partial.mkdir(exist_ok=True)
    stage = partial / selection
    stage.mkdir(exist_ok=True)
    received = 0
    for name, item in sorted(selected.items()):
        target = stage / relative(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and sha(target) == item["sha256"]:
            continue
        received += pull(call, "/v1/blobs/" + item["sha256"], item["sha256"], target)
    verify(stage, spec, {n: f["sha256"] for n, f in files.items()})
    stage.rename(args.output)
    with suppress(OSError):
        partial.rmdir()  # Interrupted downloads of other selections may still exist.
    stats = {
        "files": len(selected),
        "bytes": received,
        "total": sum(f["size"] for f in selected.values()),
        "seconds": round(time.monotonic() - start, 3),
    }
    print(json.dumps({"fetched": job, "transfer": stats}), file=sys.stderr)
    if spec["operation"] == "blender":
        print(args.output / "blender")
    else:
        print(args.output / ("comparison.json" if "comparison.json" in files else "movie.mp4"))
