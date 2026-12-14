"""Idle-only worker releases. The coordinator supplies a main commit, never code or a URL."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

MODULES = (
    "__init__.py",
    "worker.py",
    "probe.py",
    "probe.mm",
    "render.py",
    "transfer.py",
    "upgrade.py",
)
ACTIVE = ".active-worker"


def release(root, revision):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("invalid worker revision")
    return root / (".worker-" + revision)


def launch(root, revision):
    directory = release(root, revision)
    # Keep the original working directory for relative CLI arguments on restart.
    cwd = Path.cwd()
    env = dict(os.environ, AETHER_REGISTRATION=str(root), AETHER_LAUNCH_DIR=str(cwd))
    os.chdir(directory)
    try:
        os.execve(
            sys.executable,
            [sys.executable, "-E", "-s", "-B", "-m", "farm.worker", *sys.argv[1:]],
            env,
        )
    finally:
        os.chdir(cwd)


def registration():
    code = Path(__file__).resolve().parents[1]
    original = os.environ.pop("AETHER_REGISTRATION", None)
    if original:
        root = Path(original)
        os.chdir(os.environ.pop("AETHER_LAUNCH_DIR"))
        revision = code.name.removeprefix(".worker-")
        if release(root, revision) != code:
            raise ValueError("wrong worker release directory")
        return root, revision
    if (code / ACTIVE).is_file():
        launch(code, (code / ACTIVE).read_text().strip())
    return code, "bundled"


def activate(root, revision):
    if revision == "bundled":
        return
    marker = root / ACTIVE
    if marker.exists() and marker.read_text() == revision:
        return
    with tempfile.NamedTemporaryFile(dir=root, mode="w", delete=False) as f:
        f.write(revision)
    Path(f.name).replace(marker)


def stage(root, engine, revision):
    directory = release(root, revision)

    # Fetch only the same trusted GitHub main used by production jobs. Read
    # committed blobs directly, never worker files from the mutable checkout.
    def git(*args):
        return subprocess.check_output(["git", "-C", str(engine), *args], timeout=90)

    git("fetch", "--no-tags", "https://github.com/naiduasn/Aether.git", "refs/heads/main")
    if git("rev-parse", "FETCH_HEAD").decode().strip() != revision:
        raise ValueError("main moved, request a new update")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        candidate = Path(tmp) / "release"
        (candidate / "farm").mkdir(parents=True)
        for name in (*MODULES, "Prepare-Aether-Worker.command"):
            path = candidate / name if name.endswith(".command") else candidate / "farm" / name
            data = git("show", revision + ":farm/" + name)
            path.write_bytes(data)
            if (
                directory.exists()
                and (directory / path.relative_to(candidate)).read_bytes() != data
            ):
                raise ValueError("existing release differs from Git")
        subprocess.run(
            [sys.executable, "-E", "-s", "-B", "-m", "farm.worker", "--help"],
            cwd=candidate,
            stdout=subprocess.DEVNULL,
            timeout=30,
            check=True,
        )
        if not directory.exists():
            candidate.rename(directory)
    return directory
