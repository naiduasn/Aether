"""Build a silent take. Resume from verified parts on the same volume."""

import argparse
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from director.sync import load, read
from director.timeline import export, resolve
from director.verify import equal

from .assemble import assemble
from .cache import takes
from .run import PIN, SOURCE


def preview(root, cache, timeline=SOURCE, revision=PIN, handoff=False, reuse=False):
    start = time.monotonic()
    if handoff and revision != PIN:
        raise ValueError("sound handoff requires the pinned score revision")
    if root.exists():
        if not reuse:
            raise FileExistsError("use --reuse or a fresh output directory")
        prior = read(root / "picture.json")
        equal("preview", "lastdrop.picture.2", prior["format"])
        equal("revision", revision, prior["revision"])
        load(root / "cut", False, revision)
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp)
        export(resolve(read(timeline), source=timeline.name), stage / "cut")
        cut, _ = load(stage / "cut", False, revision)
        records = takes(stage, cache, cut)
        assemble(stage, revision, records, time.monotonic() - start, handoff)
        # Publish only deliverables. The scratch executables never become build inputs.
        out = stage / "out"
        out.mkdir()
        for path in stage.iterdir():
            if path.name == "cut" or path.suffix in {
                ".rgba",
                ".trace",
                ".gz",
                ".mp4",
                ".json",
                ".sha256",
            }:
                path.rename(out / path.name)
        if not root.exists():
            out.rename(root)
        else:
            # Keep the previous movie until assembly succeeds. Invalidate its
            # completion marker and derivatives before replacing any sources.
            for name in (
                "picture.json",
                "sound.json",
                "frames.csv",
                "compare.mp4",
                "landing.png",
                "joins.png",
                "comparison.png",
            ):
                (root / name).unlink(missing_ok=True)
            for path in out.iterdir():
                if path.name not in {"cut", "picture.json"}:
                    path.replace(root / path.name)
            (out / "picture.json").replace(root / "picture.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--cache", type=Path, help="shared take directory (default DIRECTORY.takes)"
    )
    parser.add_argument(
        "--reuse",
        action="store_true",
        help="allow replacing a completed v2 preview at the same revision",
    )
    parser.add_argument(
        "--handoff", action="store_true", help="also write the optional sound cue sheet"
    )
    parser.add_argument("--timeline", type=Path, default=SOURCE)
    parser.add_argument("--expected-revision", default=PIN)
    args = parser.parse_args()
    root = args.directory.resolve()
    cache = args.cache.resolve() if args.cache else root.with_name(root.name + ".takes")
    preview(
        root, cache, args.timeline, args.expected_revision, args.handoff, args.reuse
    )
