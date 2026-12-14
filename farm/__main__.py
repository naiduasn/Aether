"""Local administration of an Aether LAN coordinator."""

import argparse
import http.client
import ipaddress
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import zipfile
from pathlib import Path

import uvicorn

from . import editor
from .model import GIB, TOOLS
from .registry import Registry, app
from .upgrade import MODULES


def initialize(root, host, port):
    if not host:
        host = (
            subprocess.check_output(["scutil", "--get", "LocalHostName"], text=True).strip()
            + ".local"
        )
    if not 1 <= port <= 65535:
        raise ValueError("invalid port")
    try:
        san = f"IP:{ipaddress.IPv4Address(host)}"
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,251}[A-Za-z0-9]", host):
            raise ValueError("expected a LAN hostname or IPv4 address") from None
        san = "DNS:" + host
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError("choose an empty coordinator directory")
    with tempfile.TemporaryDirectory(dir=root) as folder:
        stage = Path(folder)
        cfg = stage / "openssl.cnf"
        cfg.write_text(f"""[req]
prompt = no
distinguished_name = subject
x509_extensions = authority
[subject]
CN = Aether Farm Authority
[authority]
basicConstraints = critical,CA:TRUE,pathlen:0
keyUsage = critical,keyCertSign
subjectKeyIdentifier = hash
[extensions]
subjectAltName = {san}
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
""")

        def openssl(*args):
            subprocess.run(["openssl", *args], cwd=stage, check=True, capture_output=True)

        # Only this leaf is signed. Discard the CA key with the staging directory.
        openssl(
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-sha256",
            "-days",
            "366",
            "-config",
            "openssl.cnf",
            "-keyout",
            "ca.key",
            "-out",
            "coordinator.pem",
        )
        openssl(
            "req",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-config",
            "openssl.cnf",
            "-subj",
            "/CN=Aether LAN Coordinator",
            "-keyout",
            "server.key",
            "-out",
            "server.csr",
        )
        openssl(
            "x509",
            "-req",
            "-in",
            "server.csr",
            "-CA",
            "coordinator.pem",
            "-CAkey",
            "ca.key",
            "-CAcreateserial",
            "-days",
            "365",
            "-sha256",
            "-extfile",
            "openssl.cnf",
            "-extensions",
            "extensions",
            "-out",
            "server.pem",
        )
        (stage / "server.json").write_text(json.dumps({"host": host, "port": port}))
        for filename in ("server.key", "server.pem", "coordinator.pem", "server.json"):
            (stage / filename).rename(root / filename)
    print(f"Initialized https://{host}:{port} in {root}")


def worker_files(archive, base):
    src = Path(__file__).parent
    for filename in MODULES:
        archive.write(src / filename, base + "farm/" + filename)
    for launcher in (
        "Start-Worker.command",
        "Start-Render-Worker.command",
        "Prepare-Aether-Worker.command",
    ):
        archive.write(src / launcher, base + launcher)


def package(root, registry, config, name, output):
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        tmp = Path(folder) / "worker.zip"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
            base = f"Aether-{name}/"
            worker_files(archive, base)
            launcher = Path(__file__).with_name("Setup-And-Start.command")
            archive.write(launcher, base + launcher.name)
            archive.write(root / "coordinator.pem", base + "coordinator.pem")
            token = registry.invite(name)
            archive.writestr(base + "worker.json", json.dumps(dict(config, invitation=token)))
        tmp.chmod(0o600)
        os.link(tmp, output)
    print(f"Send {output} privately to one Mac. Its invitation is single use.")


def prerequisites(output):
    with output.open("xb") as stream:
        stream.write(Path(__file__).with_name("Prepare-Aether-Worker.command").read_bytes())
    output.chmod(0o700)
    print(f"Prepared {output}. Each run updates both repositories from main.")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=Path.home() / ".aether" / "farm")
    commands = parser.add_subparsers(dest="action", required=True)
    editor.commands(parser, commands)
    setup = commands.add_parser("prerequisites", help="export a standalone setup script")
    setup.add_argument("output", type=Path)
    commands.add_parser(
        "worker-update", help="export worker code without credentials"
    ).add_argument("output", type=Path)
    init = commands.add_parser("init", help="create a coordinator certificate and settings")
    init.add_argument("--host", help="LAN hostname (default MacName.local) or IPv4 address")
    init.add_argument("--port", type=int, default=8443)
    serve = commands.add_parser("serve")
    serve.add_argument("--bind", required=True, type=ipaddress.IPv4Address)
    bundle = commands.add_parser("package")
    bundle.add_argument("name")
    bundle.add_argument("output", type=Path)
    commands.add_parser(
        "upgrade-worker", help="request an idle worker update to current main"
    ).add_argument("name")
    commands.add_parser("revoke").add_argument("name")
    workers = commands.add_parser("workers")
    workers.add_argument("--json", action="store_true")
    check = commands.add_parser("check")
    check.add_argument("name")
    check.add_argument("profile", choices=TOOLS)
    check.add_argument("--disk-gib", type=int, required=True)
    check.add_argument("--memory-gib", type=int, required=True)
    args = parser.parse_args()
    root = args.state
    try:
        if args.action == "prerequisites":
            prerequisites(args.output)
            return
        if args.action == "worker-update":
            with zipfile.ZipFile(args.output, "x", zipfile.ZIP_DEFLATED) as archive:
                base = "Aether-Worker-Update/"
                worker_files(archive, base + ".payload/")
                if (root / "server.json").is_file() and (root / "coordinator.pem").is_file():
                    server = json.loads((root / "server.json").read_text())
                    archive.writestr(
                        base + ".payload/server.json",
                        json.dumps({k: server[k] for k in ("host", "port")}),
                    )
                    archive.write(root / "coordinator.pem", base + ".payload/coordinator.pem")
                archive.write(
                    Path(__file__).with_name("Install-Worker-Update.command"),
                    "Aether-Worker-Update/Install-Worker-Update.command",
                )
            print(args.output)
            return
        if args.action in ("submit", "jobs", "fetch"):
            editor.run(args)
            return
        if args.action == "init":
            initialize(root, args.host, args.port)
            return
        config = json.loads((root / "server.json").read_text())
        registry = Registry(root)
        if args.action == "editor":
            editor.issue(root, config, args.output)
        elif args.action == "serve":
            if args.bind.is_unspecified or args.bind.is_multicast or not args.bind.is_private:
                parser.error("bind to a specific private LAN or loopback address")
            uvicorn.run(
                app(registry),
                host=str(args.bind),
                port=config["port"],
                ssl_certfile=str(root / "server.pem"),
                ssl_keyfile=str(root / "server.key"),
                proxy_headers=False,
                access_log=False,
            )
        elif args.action == "package":
            if args.output.exists():
                parser.error("choose a new zip path")
            package(root, registry, config, args.name, args.output)
        elif args.action == "upgrade-worker":
            from .bundle import main_revision

            revision = main_revision()
            registry.request_upgrade(args.name, revision)
            print(
                f"Requested {revision} for {args.name}. Check workers --json for worker_revision."
            )
        elif args.action == "revoke":
            registry.revoke(args.name)
            print(f"Revoked {args.name}")
        elif args.action == "check":
            row = registry.workers(args.name, args.disk_gib * GIB, args.memory_gib * GIB)[0]
            reasons = row["blocked"][args.profile]
            print("; ".join(reasons) or "ready")
            if reasons:
                raise SystemExit(1)
        else:
            rows = registry.workers()
            if args.json:
                print(json.dumps(rows, indent=2))
                return
            for row in rows:
                print(row["name"], row["state"], (row["report"] or {}).get("gpu") or "-")
                for profile, reasons in row["blocked"].items():
                    print(f"  {profile}: {', '.join(reasons) or 'ready'}")
    except subprocess.CalledProcessError as exc:
        parser.error(exc.stderr.decode() if exc.stderr else str(exc))
    except (
        ValueError,
        OSError,
        sqlite3.Error,
        RuntimeError,
        http.client.HTTPException,
        KeyError,
        TypeError,
        zipfile.BadZipFile,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
