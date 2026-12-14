"""Local entry point. Only render needs Metal and FFmpeg."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent
CLOCK = dict(project="lastdrop", duration_seconds=[60, 1], fps=[24, 1], sample_rate_hz=48000)
FRAMES = 1440
FRAME_ID = "lastdrop.planet-centre.x-right.y-up.z-forward"


def build(directory, render=False):
    source = "render.mm" if render else "export.cpp"
    flags = ["-fobjc-arc", "-framework", "Metal", "-framework", "Foundation"] if render else []
    exe = directory / Path(source).stem
    deps = [HERE / name for name in (source, "path.hpp", "../../engine/cinema.hpp")]
    if not exe.exists() or any(dep.stat().st_mtime_ns > exe.stat().st_mtime_ns for dep in deps):
        subprocess.run(["clang++", "-std=c++17", "-O3", *flags, source, "-o", exe],
                       cwd=HERE, check=True)
    return exe


def export(directory, *, tracked=False):
    args = [build(directory)]
    if tracked:
        args.append("--tracked")
    rows = subprocess.check_output(args, text=True).splitlines()
    focal, impact = rows[0].split()
    impact = int(impact)
    knots = [list(map(float, row.split())) for row in rows[1:]]
    if len(knots) != 2 * FRAMES + 1:
        raise ValueError("unexpected knot count")
    times = [Fraction(i, 48).as_integer_ratio() for i in range(len(knots))]
    paths = {}
    for name, start in (("camera", 0), ("listener", 0), ("drop", 6)):
        points = [row[start:start+3] for row in knots]
        paths[name] = dict(frame_id=FRAME_ID, unit="m", intervals=[
            [times[i], times[i+1], a, b]
            for i, (a, b) in enumerate(zip(points, points[1:]))])
    lens = [dict(seconds=t, forward=row[3:6], focus_m=row[9], exposure=row[10])
            for t, row in zip(times, knots)]
    projection = dict(model="pinhole", raster_px=[960, 402], pixel_aspect=[1, 1],
                      focal_widths=float(focal), up=[0, 1, 0])
    data = dict(format="aether.cinema.1", illustrative=True, **CLOCK, paths=paths,
                camera_knots=lens, projection=projection, markers={"drop.impact": [impact, 1]})
    raw = json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
    (directory / "motion.json").write_bytes(raw)
    (directory / "motion.sha256").write_text(sha256(raw).hexdigest()+"  motion.json\n")


def render(directory, stride):
    exe = build(directory, True)
    movie = directory / ("preview.mp4" if stride > 1 else "journey.mp4")
    with subprocess.Popen([exe, "0", str(FRAMES), str(stride), movie.with_suffix(".trace")],
                          cwd=HERE, stdout=subprocess.PIPE) as native:
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
                            "-s", "960x402", "-r", str(24 // stride), "-i", "-", "-an",
                            "-c:v", "libx264", "-threads", "3", "-preset", "veryfast", "-crf", "21",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", movie],
                           stdin=native.stdout, check=True)
        finally:
            native.stdout.close()
        if native.wait():
            raise RuntimeError("Metal render failed")


def comparison(directory):
    exe = build(directory, True)
    with subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
                           "-s", "960x402", "-i", "-", "-vf", "scale=480:201,tile=2x1",
                           "-frames:v", "1", directory / "comparison.png"],
                          stdin=subprocess.PIPE) as ffmpeg:
        for name, flags in (("world", ["--world-float"]), ("local", [])):
            subprocess.run([exe, "0", "1", "1", directory / (name + ".trace"), *flags],
                           cwd=HERE, stdout=ffmpeg.stdin, check=True)
        ffmpeg.stdin.close()
        if ffmpeg.wait():
            raise RuntimeError("comparison failed")


if __name__ == "__main__":
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("export", "preview", "render", "comparison"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if args.action == "export":
        export(directory)
    elif args.action == "comparison":
        comparison(directory)
    else:
        render(directory, 4 if args.action == "preview" else 1)
    print(f"{args.action} took {time.monotonic()-start:.3f}s")
