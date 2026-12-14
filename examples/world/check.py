"""Check the actual Metal shell, optical controls, handoff and decoded movie."""

import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

from examples.atmosphere.run import prepare
from examples.lastdrop.check import compare, motion, require
from examples.lastdrop.run import HERE, build, export
from examples.world.run import END, FIRST, shader

# Use the same host to read float2 intervals packed into two RGBA pixels.
PROBE = """
#undef picture
kernel void picture(device float2* out [[buffer(0)]], uint2 pixel [[thread_position_in_grid]]) {
    if (pixel.y || pixel.x >= 8) return;
    uint i = pixel.x;
    float h = i < 2 ? 500. : i < 4 ? 2000. : i < 6 ? 4000. : 500.;
    float3 d = float3(0, i % 2 == 0 ? 1. : -1., 0);
    if (i == 7) d = float3(0,.6,.8);
    out[i] = cloudInterval(float3(0,planet+h,0), d, i == 6 ? 1100. : 10000.);
}
"""


def raw(root, extra, first, end, probe="", stride=1):
    prepare(root, extra)
    if probe:
        with (root / "flight.metal").open("a") as f:
            f.write(probe)
    return subprocess.check_output(
        [
            build(root, True),
            str(first),
            str(end),
            str(stride),
            "probe.trace",
            "--atmosphere",
        ],
        cwd=root,
    )


def coverage(work):
    probe = Path(__file__).with_name("coverage.metal").read_text()
    frames = range(432, 817, 24)
    data = raw(
        work,
        shader() + "#define picture originalPicture\n",
        frames.start,
        frames.stop,
        probe,
        frames.step,
    )
    rows = np.frombuffer(data, "<f4").reshape(len(frames), 402 * 960)
    samples = rows[:, : 24000 * 4].reshape(len(frames), 24000, 4)
    require(
        np.isfinite(samples).all() and samples[:, :, 0].min() >= 0,
        "incomplete reference",
    )
    errors = (samples[:, :, :2] > 0.05).mean(axis=1)
    for i, frame in enumerate(frames):
        print(frame, "depth >5% terrain/with forest (%)", 100 * errors[i])
    rays = samples[:, :, 2:]
    rays = rays[rays[:, :, 0] < 2]
    below = (rays < 0).sum(axis=0)
    print(len(rays), "mirror rays, below before/after", below)
    require(below[0] > 0 and rays[:, 1].min() > 0, "submerged mirror ray")
    require(np.all(errors[frames.index(576)] < [0.008, 0.005]), "inspect bank coverage")
    require(errors[frames.index(744), 1] < 0.01, "inspect valley coverage")


def controls(root):
    work = root / "probes"
    values = raw(work, "#define picture originalPicture\n", 960, 961, PROBE)
    rays = np.frombuffer(values, "<f4", 16).reshape(-1, 2)
    for i, expected in {
        0: (850, 3050),
        2: (0, 1550),
        3: (0, 650),
        5: (450, 2650),
        6: (850, 1100),
    }.items():
        np.testing.assert_allclose(rays[i], expected, atol=1)
    for i in (1, 4):
        require(rays[i, 1] <= rays[i, 0], "empty interval")
    r = 6371500
    slant = [
        np.sqrt((6371000 + h) ** 2 - (0.8 * r) ** 2) - 0.6 * r for h in (1350, 3550)
    ]
    np.testing.assert_allclose(rays[7], slant, atol=2)
    print("Metal intervals", rays.tolist())

    # Keep all controls at the same shutter, including the flow phase.
    panels = []
    for mode in (None, "STRAIGHT", "CLEAR"):
        pixels = raw(work, shader(mode), 442, 443)
        panels.append(np.frombuffer(pixels, np.uint8).reshape(402, 960, 4)[:, :, :3])
    for control in panels[1:]:
        error = np.abs(panels[0].astype(np.int16) - control)
        print("optical control mean RGB change", error.mean())
        require(error.mean() > 1, "inactive optical control")
    Image.fromarray(np.vstack(panels)).save(root / "water.jpg", quality=95)

    a = raw(work, shader(), 1016, END)
    b = raw(work, "", 1016, END)
    require(a == b, "raw Atmosphere mismatch")
    print("16 final poses match Atmosphere byte for byte")


def inspect(movie):
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_entries",
                "frame=best_effort_timestamp",
                "-of",
                "json",
                movie,
            ]
        )
    )
    (stream,) = probe["streams"]
    require(
        (stream["codec_name"], stream["width"], stream["height"]) == ("h264", 960, 402),
        "stream",
    )
    times = [
        f["best_effort_timestamp"] * Fraction(stream["time_base"])
        for f in probe["frames"]
    ]
    require(times == [Fraction(i, 24) for i in range(END - FIRST)], "cadence")
    levels, changes, reversals = [], [], []
    last = delta = None
    with subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            movie,
            "-vf",
            "extractplanes=y",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ],
        stdout=subprocess.PIPE,
    ) as proc:
        for i in range(FIRST, END):
            y = (
                np.frombuffer(proc.stdout.read(960 * 402), np.uint8)
                .reshape(402, 960)
                .astype(np.int16)
            )
            levels.append(y.mean())
            if last is not None:
                step = y - last
                changes.append(np.abs(step).mean())
                if delta is not None:
                    flip = ((step > 24) & (delta < -24)) | ((step < -24) & (delta > 24))
                    reversals.append([flip[:, 320:640].mean(), flip[:, 640:].mean()])
                delta = step
            last = y
        require(not proc.stdout.read() and proc.wait() == 0, "decode")
    acceleration = np.abs(np.diff(levels, 2))
    print(
        "adjacent mean/peak/frame",
        np.mean(changes),
        max(changes),
        FIRST + 1 + np.argmax(changes),
    )
    print("959→960 and neighbours", changes[958 - FIRST : 961 - FIRST])
    print(
        "mean luma acceleration peak/frame",
        max(acceleration),
        FIRST + 1 + np.argmax(acceleration),
    )
    require(
        min(changes) > 0 and max(changes) < 30 and max(acceleration) < 4,
        "inspect freeze/cut/flash",
    )
    for start in (432, 552, 600, 660, 672, 727, 792, 936, 984):
        region = reversals[start - FIRST : start - FIRST + 46]
        print(
            start, "48 frames, reversal % centre/right", 100 * np.mean(region, axis=0)
        )


def decoded_overlap(root):
    # Encoders see different leading frames. Inspect the separately compressed
    # tails as well as testing equality before compression.
    def tail(movie, first):
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                movie,
                "-vf",
                f"trim=start_frame={1016 - first}:end_frame={END - first},extractplanes=y",
                "-pix_fmt",
                "gray",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        return np.frombuffer(raw, np.uint8).reshape(16, 402, 960).astype(np.int16)

    world = tail(root / "flight.mp4", FIRST)
    air = tail(HERE.parent / "atmosphere/proof/flight.mp4", 960)
    error = np.abs(world - air)
    print("encoded overlap luma mean/peak", error.mean(), error.max())
    require(error.mean() < 3, "inspect encoded overlap")


def comparison(root):
    frames = [442, 570, 710, 865, 959, 999]
    sheet = Image.new("RGB", (960, len(frames) * 201))
    for column, (movie, offset) in enumerate(
        [(HERE / "proof/journey.mp4", 0), (root / "flight.mp4", FIRST)]
    ):
        pick = "+".join(f"eq(n\\,{i - offset})" for i in frames)
        rgb = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                movie,
                "-vf",
                f"select={pick},scale=480:201:flags=lanczos",
                "-fps_mode",
                "passthrough",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        sheet.paste(Image.frombytes("RGB", (480, sheet.height), rgb), (480 * column, 0))
    sheet.save(root / "compare.jpg", quality=94)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-ss",
            str(FIRST // 24),
            "-i",
            HERE / "proof/journey.mp4",
            "-i",
            root / "flight.mp4",
            "-filter_complex",
            "[0:v][1:v]hstack=shortest=1,scale=960:201:flags=lanczos,format=yuv444p,pad=960:202",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            root / "compare.mp4",
        ],
        check=True,
    )


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    export(root)
    compare(motion(root), root / "flight.trace", FIRST, END)
    inspect(root / "flight.mp4")
    comparison(root)
    decoded_overlap(root)
    controls(root)
    coverage(root / "probes")
