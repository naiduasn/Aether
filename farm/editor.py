"""Editing Mac CLI. This credential can submit and fetch jobs, never enroll workers."""

import json
import secrets
import ssl
import tempfile
from pathlib import Path

from .bundle import snapshot, verify
from .registry import digest
from .render import load
from .transfer import check, request, sha, unpack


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
            "benchmark-film",
        ),
    )
    submit.add_argument("project", nargs="?", type=Path)
    submit.add_argument("--worker", required=True)
    submit.add_argument("--frames", help="absolute first:stop, exclusive stop")
    submit.add_argument("--samples", type=int, default=2)
    submit.add_argument("--width", type=int)
    submit.add_argument("--instruments", type=Path)
    fetch = group.add_parser("fetch")
    fetch.add_argument("id")
    fetch.add_argument("output", type=Path)


def issue(root, config, output):
    key = secrets.token_urlsafe(32)
    with output.open("x") as f:
        json.dump(dict(config, token=key, cert=(root / "coordinator.pem").read_text()), f)
    (root / "editor.sha256").write_text(digest("Bearer " + key))
    print(f"Keep {output} private. Previous editor credentials have been invalidated.")


def run(args):
    config = load(args.editor or args.state / "editor.json")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=config["cert"])

    def call(method, path, **kwargs):
        return request(config, context, config["token"], method, "/v1/jobs" + path, **kwargs)

    if args.action == "jobs":
        print(json.dumps(call("GET", ""), indent=2))
    elif args.action == "submit":
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.zip"
            snapshot(args, path)
            reply = call("POST", "", upload=path)
            check(reply["sha256"] == sha(path), "submission hash differs")
            print(reply["id"])
    else:
        check(
            len(args.id) == 32 and all(c in "0123456789abcdef" for c in args.id), "invalid job ID"
        )
        check(not args.output.exists(), "choose a fresh destination")
        with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
            path = Path(tmp) / "result.zip"
            call("GET", "/" + args.id, download=path)
            folder = Path(tmp) / "result"
            unpack(path, folder, result=True)
            verify(folder, load(folder / "farm.json"))
            folder.rename(args.output)
        print(
            args.output
            / ("comparison.json" if (args.output / "comparison.json").is_file() else "movie.mp4")
        )
