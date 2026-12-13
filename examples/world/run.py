"""Render Cinema's stream through the weather handoff with the 0.5 host."""

import argparse
from pathlib import Path

from examples.atmosphere.run import render

HERE = Path(__file__).resolve().parent
FIRST, END = 432, 1032


def shader(control=None):
    return (
        "#define WORLD\n"
        + (f"#define {control}\n" if control else "")
        + (HERE / "../../engine/heightfield.metal").read_text()
        + (HERE / "river.metal").read_text()
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--stride", type=int, choices=[1, 12, 24, 48], default=1)
    args = parser.parse_args()
    render(args.directory.resolve(), args.stride, FIRST, END, shader())
