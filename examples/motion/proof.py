"""Verify the delivered picture and make text-free comparisons."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from examples.lastdrop.check import compare as check_poses
from examples.lastdrop.check import motion
from examples.lastdrop.run import export
from examples.motion.profile import Motion
from examples.motion.trajectory import read

HERE = Path(__file__).resolve().parent
SHA = "1d0863dce2ed25da1dedb05edf1084f474fa8aa0e8c766e79b7ac45c4999f1cf"


def verify(path, w, h, n):
    info = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", path]
        )
    )
    (stream,) = info["streams"]
    assert (
        stream["codec_name"],
        stream["width"],
        stream["height"],
        stream["avg_frame_rate"],
        int(stream["nb_frames"]),
    ) == ("h264", w, h, "24/1", n)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-xerror", "-i", path, "-f", "null", "-"], check=True
    )


def compare(left, right, graph, path, frames, h):
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            left,
            "-i",
            right,
            "-filter_complex",
            graph,
            "-frames:v",
            str(frames),
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            path,
        ],
        check=True,
    )
    verify(path, 960, h, frames)


def decode(path, first, count, box):
    w, h, x, y = box
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
            "-vf",
            f"trim=start_frame={first}:end_frame={first + count},crop={w}:{h}:{x}:{y}",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    return np.frombuffer(data, np.uint8).reshape(count, h, w, 3)


def cadence(film):
    """Scan all decoded pictures for holds and large jumps at quarter resolution."""
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            film,
            "-vf",
            "scale=240:100",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    frames = np.frombuffer(data, np.uint8).reshape(456, 100, 240).astype(np.int16)
    step = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))
    assert np.all(step > 0)
    print(
        "decoded luma change min/max, largest step into",
        step.min(),
        step.max(),
        step.argmax() + 1,
    )


def proof(root, reference):
    film = root / "flight.mp4"
    verify(film, 960, 402, 456)
    cadence(film)
    cinema = root / "cinema"
    cinema.mkdir(exist_ok=True)
    export(cinema)
    check_poses(motion(cinema), root / "flight.trace", 0, 456)
    model = Motion()
    read(root, model)
    assert model.metal() in (root / "flight.metal").read_text()
    compare(
        HERE / "../lastdrop/proof/journey.mp4",
        film,
        "[0:v][1:v]vstack=shortest=1",
        root / "compare.mp4",
        456,
        804,
    )
    assert hashlib.sha256(reference.read_bytes()).hexdigest() == SHA
    compare(
        reference,
        film,
        "[0:v]trim=start_frame=137,setpts=PTS-STARTPTS,crop=320:320:40:100,setsar=1,scale=480:480,fps=24[a];"
        "[1:v]trim=start_frame=168,setpts=PTS-STARTPTS,crop=302:302:344:100,scale=480:480[b];"
        "[a][b]hstack",
        root / "release.mp4",
        48,
        480,
    )
    ref = decode(reference, 162, 10, (144, 144, 128, 228))
    # Find the first resolved gap in the source crop. Require a full
    # bright scanline through both edges of the filament.
    gaps = np.any(np.all(ref[:, :110, :, 0] > 165, axis=2), axis=1)
    assert np.flatnonzero(gaps)[0] + 162 == 167
    print("reference dark widths at y=288", np.sum(ref[:, 60, :, 0] < 120, axis=1))
    print(
        "wet diameter mm",
        [round(2 * model.shape(f + 0.5).area[0] ** 0.5, 4) for f in range(187, 193)],
    )
    drop = decode(film, 187, 10, (144, 144, 392, 222))
    Image.fromarray(np.vstack([np.hstack(ref), np.hstack(drop)])).save(
        root / "release.png"
    )
    impact = decode(film, 260, 8, (144, 144, 408, 130))
    Image.fromarray(np.hstack(impact)).save(root / "landing.png")
    end = decode(film, 428, 28, (960, 402, 0, 0)).astype(int)
    world = decode(HERE / "../world/proof/flight.mp4", 0, 24, (960, 402, 0, 0)).astype(
        int
    )
    print(
        "join MAE within film, to published World, overlap",
        np.abs(end[3] - end[4]).mean(),
        np.abs(end[3] - world[0]).mean(),
        np.abs(end[4:] - world).mean(),
    )
    print(
        "adjacent MAE around join",
        np.abs(np.diff(end[:9], axis=0)).mean(axis=(1, 2, 3)),
    )


if __name__ == "__main__":
    proof(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
