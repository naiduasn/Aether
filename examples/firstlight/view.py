"""Read the JSON lines from a complete Core range and encode a viewing copy."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

cache, log, output = map(Path, sys.argv[1:])
rows = [json.loads(line) for line in log.read_text().splitlines()]
first = json.loads((cache / rows[0]["key"] / "frame.json").read_text())["key"]
n, d = first["fps"]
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
