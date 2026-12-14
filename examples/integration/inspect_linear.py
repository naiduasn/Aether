"""Cross-read the 0.8 cost probe and time a separate silent viewing pass."""

import csv
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import OpenEXR
from PIL import Image

from director.sync import read
from director.timeline import resolve
from director.verify import checksum, equal
from engine.core import digest, encode

from .production import CAMERA, camera, pose
from .run import PIN, SOURCE, ranges

FRAMES = [
    0,
    189,
    263,
    264,
    431,
    432,
    455,
    589,
    790,
    945,
    996,
    1015,
    1016,
    1031,
    1040,
    1324,
    1439,
]
W, H = 1920, 804


def decode(path, row):
    # Reassemble Core's exact planar scanlines from the reference library's RGB.
    equal("file", row["sha256"], checksum(path))
    with OpenEXR.File(str(path)) as file:
        equal("channels", ["RGB"], list(file.channels()))
        a = file.channels()["RGB"].pixels
        equal("shape", (H, W, 3), a.shape)
        equal("type", np.dtype("float32"), a.dtype)
        equal("finite", True, np.isfinite(a).all())
        equal(
            "pixels", row["pixels"], digest(a[:, :, ::-1].transpose(0, 2, 1).tobytes())
        )
        return a


def view(a, exposure):
    y, x = np.ogrid[:H, :W]
    r2 = ((x + 0.5 - W / 2) ** 2 + (y + 0.5 - H / 2) ** 2) / W**2
    c = a * np.array([0.91, 1, 1.14], np.float32) * exposure
    c *= (0.87 - 0.65 * r2).astype(np.float32)[:, :, None]
    c = c * (2.51 * c + 0.03) / (c * (2.43 * c + 0.59) + 0.14)
    return np.rint(65535 * np.clip(c, 0, 1) ** (1 / 2.2)).astype("<u2")


def ledger(path, rows, stats, timing):
    # CORE_TIMING emits one line per fresh host invocation in render order.
    gpu = [
        float(line.split()[1])
        for line in timing.read_text().splitlines()
        if line.startswith("GPU ")
    ]
    equal("fresh run", False, any(r["reused"] for r in rows))
    equal("GPU timings", len(rows), len(gpu))
    if not all(np.isfinite(t) and t >= 0 for t in gpu):
        raise ValueError("invalid GPU timing")
    delivered = {}
    with path.open("x", newline="") as stream:
        out = csv.writer(stream, lineterminator="\n")
        out.writerow(
            [
                "frame",
                "part",
                "witness",
                "wall_s",
                "gpu_s",
                "min",
                "max",
                "over_one",
                "off_half_fraction",
                "key",
                "pixels_sha256",
                "exr_sha256",
            ]
        )
        for r, seconds, values in zip(rows, gpu, stats, strict=True):
            part = r["provenance"]["part"]
            out.writerow(
                [
                    r["frame"],
                    part,
                    r["witness"],
                    round(r["seconds"], 6),
                    seconds,
                    *values,
                    r["key"],
                    r["pixels"],
                    r["sha256"],
                ]
            )
            if not r["witness"]:
                delivered.setdefault(part, []).append((seconds, r["seconds"]))
    for part, times in delivered.items():
        device, wall = zip(*times)
        print(
            part,
            len(wall),
            "mean GPU",
            statistics.mean(device),
            "mean wall",
            statistics.mean(wall),
            "range",
            min(wall),
            max(wall),
        )


def inspect(cache, log, output, timing=None):
    output.mkdir()
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    cut = resolve(read(SOURCE), source=SOURCE.name)
    equal("cut", PIN, cut["revision"])
    plan = ranges(cut)
    expected = [
        (f, name, f >= stop)
        for f in FRAMES
        for name, (start, stop, end) in plan.items()
        if start <= f < end
    ]
    equal(
        "schedule",
        expected,
        [(r["frame"], r["provenance"]["part"], r["witness"]) for r in rows],
    )
    data = camera()
    poses = data["camera_knots"]
    shared = None
    shaders = {}
    paths = {}
    stats = []
    sheet = Image.new("RGB", (1440, 402))
    for row in rows:
        f = row["frame"]
        folder = cache / row["key"]
        record = json.loads((folder / "frame.json").read_bytes())
        equal("seal", record.pop("seal"), digest(encode(record)))
        key = record["key"]
        equal("inputs", row["key"], digest(encode(key)))
        equal("revision", PIN, row["provenance"]["revision"])
        equal("camera", CAMERA, row["provenance"]["camera"])
        equal("pose", digest(pose(data, f)), key["pose"])
        equal("picture", cut["input_sha256"]["aether"], key["picture"])
        equal("part", row["provenance"]["part"], key["part"])
        equal("shader", shaders.setdefault(key["part"], key["shader"]), key["shader"])
        common = {
            k: v for k, v in key.items() if k not in ("frame", "part", "shader", "pose")
        }
        if shared is None:
            shared = common
        equal("same run settings", shared, common)
        equal("settings", (f, 4, 15), (key["frame"], key["spp"], key["seed"]))
        for field in ("pixels", "sha256"):
            equal(field, record[field], row[field])
        path = folder / "linear.exr"
        a = decode(path, row)
        if f in paths:
            equal("overlap", checksum(paths[f]), checksum(path))
        paths[f] = path
        off_half = np.mean(a != a.astype(np.float16).astype(np.float32))
        if off_half < 0.9 or (f in (0, 589, 1040) and a.max() <= 1):
            raise ValueError(f"lost precision or highlight range at {f}")
        values = a.min(), a.max(), int((a > 1).sum()), round(float(off_half), 6)
        stats.append(values)
        print(f, key["part"], round(row["seconds"], 3), *values, row["pixels"])
        if f in (0, 589, 1439):
            for i, ev in enumerate((0, 1)):
                rgb = view(a, poses[2 * f + 1]["exposure"] * 2**ev)
                image = Image.fromarray((rgb >> 8).astype("uint8"))
                sheet.paste(
                    image.resize((480, 201), Image.Resampling.LANCZOS),
                    ((0, 589, 1439).index(f) * 480, i * 201),
                )
    if timing is not None:
        ledger(output / "linear.csv", rows, stats, timing)
    sheet.save(output / "exposure.png")
    # Include a second EXR read, grade, pipe and encoder flush. No audit or sheet time.
    start = time.monotonic()
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb48le",
        "-s",
        f"{W}x{H}",
        "-r",
        "24",
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "fast",
        "-crf",
        "17",
        "-pix_fmt",
        "yuv420p10le",
        output / "probe.mp4",
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        with proc.stdin as stream:
            for f in FRAMES:
                with OpenEXR.File(str(paths[f])) as file:
                    stream.write(
                        view(
                            file.channels()["RGB"].pixels, poses[2 * f + 1]["exposure"]
                        ).tobytes()
                    )
        equal("encoder", 0, proc.wait())
    print("view seconds", time.monotonic() - start)


if __name__ == "__main__":
    inspect(*map(Path, sys.argv[1:]))
