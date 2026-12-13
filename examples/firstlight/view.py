"""Read the JSON lines from a complete Core range and encode a viewing copy."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def verified_range(cache, log):
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    if not rows:
        raise ValueError("empty frame log")
    provenance = rows[0]["provenance"]
    start, end = provenance["range"]
    if len(rows) != end - start:
        raise ValueError(f"expected {end - start} frames, found {len(rows)}")
    settings = None
    for frame, row in enumerate(rows, start):
        if row["frame"] != frame or row["provenance"] != provenance:
            raise ValueError(f"expected frame {frame} from the same render")
        folder = cache / row["key"]
        record = json.loads((folder / "frame.json").read_bytes())
        key = record["key"]
        encoded = json.dumps(key, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
        if hashlib.sha256(encoded).hexdigest() != row["key"]:
            raise ValueError(f"frame {frame} input key mismatch")
        common = {k: v for k, v in key.items() if k not in ("frame", "visual")}
        if settings is None:
            settings = common
        if key["frame"] != frame or common != settings:
            raise ValueError(f"frame {frame} has inconsistent render settings")
        with (folder / "linear.exr").open("rb") as source:
            checksum = hashlib.file_digest(source, "sha256").hexdigest()
        if checksum != row["sha256"] or checksum != record["sha256"]:
            raise ValueError(f"frame {frame} checksum mismatch")
    return rows, settings["fps"]


cache, log, output = map(Path, sys.argv[1:])
try:
    rows, (n, d) = verified_range(cache, log)
except (ValueError, KeyError, OSError, TypeError) as exc:
    sys.exit(f"Invalid render: {exc}. Repeat the full range with a fresh log.")
grade = ":".join(f"{c}=pow({c}(X\\,Y)\\,0.4545)" for c in "rgb")
with tempfile.TemporaryDirectory() as folder:
    for i, row in enumerate(rows):
        (Path(folder) / f"{i:06}.exr").symlink_to((cache / row["key"] / "linear.exr").resolve())
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-n",
            "-framerate",
            f"{n}/{d}",
            "-i",
            str(Path(folder) / "%06d.exr"),
            "-vf",
            "format=gbrpf32le,geq=" + grade,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "15",
            "-movflags",
            "+faststart",
            output,
        ],
        check=True,
    )
