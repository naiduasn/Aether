"""Render the silent film, or assemble it again from verified RGBA files."""

import argparse
from pathlib import Path

from .assemble import assemble
from .run import render

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--reuse", action="store_true", help="recheck raw receipts and re-encode"
    )
    parser.add_argument(
        "--handoff", action="store_true", help="also write the optional sound cue sheet"
    )
    args = parser.parse_args()
    root = args.directory.resolve()
    if not args.reuse:
        render(root)
    assemble(root, args.handoff)
