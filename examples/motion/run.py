"""Render the opening against Cinema's unchanged camera."""

import argparse
import json
from pathlib import Path

from examples.atmosphere.run import render
from examples.motion.profile import Motion
from examples.world.run import shader

HERE = Path(__file__).resolve().parent


def source(model, control=False):
    return (
        ("#define CONTROL\n" if control else "")
        + "#define MOTION\n"
        + model.metal()
        + (HERE / "water.metal").read_text()
        + shader()
        + (HERE / "macro.metal").read_text()
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--first", type=int, default=0)
    ap.add_argument("--end", type=int, default=456)
    ap.add_argument("--export", action="store_true")
    args = ap.parse_args()
    model = Motion()
    args.root.mkdir(parents=True, exist_ok=True)
    (args.root / "markers.json").write_text(
        json.dumps(model.markers(), indent=2) + "\n"
    )
    if not args.export:
        render(args.root.resolve(), args.stride, args.first, args.end, source(model))
