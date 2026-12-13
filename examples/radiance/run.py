"""Build a local snapshot and render the focus pull via Core from the repo root."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np

from engine.core import publish_json

from .bake import bake

HERE = Path(__file__).parent
W, H = 1920, 804


def prepare(root, *, lighting="", bake_options=None):
    """Only a complete bake and timeline may become a reusable scene."""
    root.parent.mkdir(parents=True, exist_ok=True)
    if root.exists():
        raise FileExistsError(root)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp) / "scene"
        stage.mkdir()
        _populate(stage, lighting, bake_options)
        stage.rename(root)


def _populate(root, lighting, bake_options):
    for name in ("white.txt", "scene.json", "drop.metal", "timeline.json"):
        shutil.copy(HERE / name, root)
    subprocess.run(
        [
            sys.executable,
            "director/timeline.py",
            root / "timeline.json",
            "--export",
            root / "clock",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    if lighting:
        shader = root / "drop.metal"
        shader.write_text(lighting + "\n" + shader.read_text())
    start = perf_counter()
    grid = bake(**(bake_options or {}))
    np.savetxt(root / "flux.txt", grid, fmt="%.8g")
    print(
        "bake seconds, peak, integral",
        perf_counter() - start,
        grid.max(),
        grid.sum() / 4096,
    )


def command(root, spp, seed, scene, start, end, cache):
    return [
        sys.executable,
        "-m",
        "engine.core",
        root / scene,
        root / "clock/aether.json",
        root / "timeline.json",
        cache,
        str(start),
        str(end),
        "--width",
        str(W),
        "--height",
        str(H),
        "--spp",
        str(spp),
        "--seed",
        str(seed),
        "--shutter",
        "0",
    ]


def render(root, spp, seed=15, scene="scene.json", start=0, end=48):
    cmd = command(root, spp, seed, scene, start, end, root / "cache")
    before = perf_counter()
    with subprocess.Popen(
        cmd, stdout=subprocess.PIPE, text=True, env=dict(os.environ, CORE_TIMING="1")
    ) as child:
        rows = []
        for line in child.stdout:
            now = perf_counter()
            row = json.loads(line)
            rows.append(row)
            print(
                spp,
                seed,
                row["frame"],
                round(now - before, 6),
                row["reused"],
                flush=True,
            )
            before = now
    if child.returncode or [r["frame"] for r in rows] != list(range(start, end)):
        raise RuntimeError("incomplete Core render")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("spp", type=int)
    args = parser.parse_args()
    if not args.root.exists():
        prepare(args.root)
    manifest = args.root / f"{args.spp}.json"
    manifest.unlink(missing_ok=True)
    rows = render(args.root, args.spp)
    publish_json(manifest, rows)
