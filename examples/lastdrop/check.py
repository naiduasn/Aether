"""Compare exported positions with the post-dispatch host trace and check decoded cadence."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile

if __package__:
    from .run import CLOCK, FRAME_ID, FRAMES, HERE, build
else:
    from run import CLOCK, FRAME_ID, FRAMES, HERE, build


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def motion(directory):
    raw = (directory / "motion.json").read_bytes()
    require(sha256(raw).hexdigest() == (directory / "motion.sha256").read_text().split()[0],
            "motion checksum")
    data = json.loads(raw)
    require(data["format"] == "aether.cinema.1" and data["illustrative"] is True, "format")
    require(all(data[k] == v for k, v in CLOCK.items()), "clock")
    require(data["projection"] == dict(model="pinhole", raster_px=[960, 402], pixel_aspect=[1, 1],
                                       focal_widths=1.05, up=[0, 1, 0]), "projection")
    require(data["markers"] == {"drop.impact": [11, 1]}, "impact time")
    paths = data["paths"]
    require(set(paths) == {"camera", "listener", "drop"}, "paths")
    require(paths["camera"] == paths["listener"], "listener follows eye")
    times = [list(Fraction(i, 48).as_integer_ratio()) for i in range(2*FRAMES+1)]
    for name, path in paths.items():
        rows = path["intervals"]
        require(path["unit"] == "m" and path["frame_id"] == FRAME_ID, name)
        require(len(rows) == len(times)-1, name)
        for i, (a, b, start, end) in enumerate(rows):
            require([a, b] == times[i:i+2], f"{name} time {i}")
            require(i == 0 or rows[i-1][3] == start, f"{name} gap {i}")
            require(len(start) == len(end) == 3 and all(map(math.isfinite, start+end)), name)
    drop = paths["drop"]["intervals"]
    impact = times.index(data["markers"]["drop.impact"])
    require(all(row[2][1] > 6371000 for row in drop[:impact]) and
            all(row[2][1] == row[3][1] == 6371000 for row in drop[impact:]), "impact contact")
    knots = data["camera_knots"]
    require([k["seconds"] for k in knots] == times, "camera grid")
    for i, k in enumerate(knots):
        require(abs(math.hypot(*k["forward"])-1) < 1e-12, f"direction {i}")
        if i:
            prev = knots[i-1]
            require(math.dist(prev["forward"], k["forward"]) < .01, f"turn {i}")
            require(abs(k["exposure"]-prev["exposure"]) < .002, f"exposure {i}")
            require(0.99999 < k["focus_m"]/prev["focus_m"] < 1.025, f"focus {i}")
            row = paths["camera"]["intervals"][i-1]
            require(math.dist(*row[2:])/k["focus_m"] < .05, f"position {i}")
    return data


def lateral_acceleration(data):
    """Project the eye's second difference onto camera right at focus depth."""
    path = data["paths"]["camera"]["intervals"]
    lens = data["camera_knots"]
    projection = data["projection"]
    focal_px = projection["raster_px"][0] * projection["focal_widths"]
    peak = 0.
    for frame in range(32 * 24, 44 * 24):
        tick = 2 * frame + 1
        a, b, c = (path[tick + dt][2] for dt in (-2, 0, 2))
        x, _, z = lens[tick]["forward"]
        dx, _, dz = [p - 2*q + r for p, q, r in zip(a, b, c)]
        lateral = abs(dx*z - dz*x) / math.hypot(x, z)
        peak = max(peak, lateral * focal_px / lens[tick]["focus_m"])
    return peak


def check_boundaries(directory, changes, *, atmosphere=False):
    """Measure paired raw pixels, independently of temporal motion and compression."""
    first = 960 if atmosphere else 0
    flag = "--atmosphere-pairs" if atmosphere else "--boundary-pairs"
    trace = (directory / ("flight.trace" if atmosphere else "journey.trace")).read_text().splitlines()
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as raw:
        paired = Path(tmp) / "paired.trace"
        subprocess.run([build(directory, True), str(first + 1 if atmosphere else first), str(FRAMES), "1", paired, flag],
                       cwd=directory if atmosphere else HERE, stdout=raw, check=True)
        rows = paired.read_text().splitlines()
        require(len(rows) == 2*len(changes), "missing boundary pair")
        raw.seek(0)
        changed = over_one = peak = 0
        size = 960 * 402 * 4
        for i, frame in enumerate(changes):
            require(rows[2*i] == trace[frame - first], f"current grid {frame}")
            other = rows[2*i+1].split()
            require(other[0] == str(frame) and other[1:4] == trace[frame - first - 1].split()[1:4],
                    f"previous grid {frame}")
            a, b = raw.read(size), raw.read(size)
            require(len(a) == len(b) == size, f"short pair {frame}")
            if a == b:
                continue
            for j, (u, v) in enumerate(zip(memoryview(a).cast("I"), memoryview(b).cast("I"))):
                if u != v:
                    changed += 1
                    delta = max(abs(a[k] - b[k]) for k in range(4*j, 4*j+3))
                    over_one += delta > 1
                    peak = max(peak, delta)
        require(not raw.read(1), "trailing boundary pixels")
    total = len(changes)*960*402
    print(f"Rebase pairs: {changed}/{total} changed pixels, {over_one} above one code, peak {peak}")
    require(over_one / total < 1e-5, "inspect grid-dependent changes")


def compare(data, trace, first=0, end=FRAMES):
    rows = trace.read_text().splitlines()
    require(len(rows) == end - first, "incomplete trace")
    previous = None
    changes = []
    maxima = {}
    for frame, line in enumerate(rows, first):
        tick = 2*frame+1
        k = data["camera_knots"][tick]
        index, *values = map(float, line.split())
        require(index == frame and len(values) == 19, f"trace frame {frame}")
        origin, uniforms = values[:3], values[3:]
        eye = data["paths"]["camera"]["intervals"][tick][2]
        source = data["paths"]["drop"]["intervals"][tick][2]
        focus = k["focus_m"]
        cell = 2**math.floor(math.log2(focus))
        require(origin == [cell*round(v/cell) for v in eye], f"origin {frame}")

        def local(point):
            return [v-o for v, o in zip(point, origin)]

        expected = [*local(eye), focus, *k["forward"], k["exposure"],
                    *local([0, 6371000, 0]), data["projection"]["focal_widths"], *local(source), tick/48]
        require(uniforms == list(map(f32, expected)), f"Metal input {frame}")
        error = math.dist(uniforms[:3], expected[:3])
        relative = math.dist([a-b for a, b in zip(uniforms[12:15], uniforms[:3])],
                             [a-b for a, b in zip(source, eye)])/focus
        metrics = dict(eye_m=error, eye_over_focus=error/focus, source_over_focus=relative,
                       direction=math.dist(uniforms[4:7], k["forward"]),
                       focus_relative=abs(uniforms[3]/focus-1),
                       exposure=abs(uniforms[7]-k["exposure"]),
                       time_s=abs(uniforms[15]-tick/48))
        if previous is not None and previous != origin:
            changes.append(frame)
            metrics["boundary_eye_over_focus"] = error/focus
        if frame < 192:
            metrics["macro_eye_m"] = error
            metrics["world_float_eye_m"] = math.dist(eye, list(map(f32, eye)))
        previous = origin
        for name, value in metrics.items():
            maxima[name] = max(maxima.get(name, 0), value)
    require(changes and maxima["source_over_focus"] < 2e-7, "relative precision")
    print(len(changes), "rebases", changes)
    print(maxima)
    return changes


def decoded(movie, changes):
    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v", "-show_streams",
        "-show_entries", "frame=best_effort_timestamp", "-of", "json", movie]))
    stream, = probe["streams"]
    require((stream["width"], stream["height"], Fraction(stream["duration"])) == (960, 402, 60),
            "decoded size or duration")
    require([f["best_effort_timestamp"]*Fraction(stream["time_base"]) for f in probe["frames"]]
            == [Fraction(i, 24) for i in range(FRAMES)], "presentation timestamps")
    # Sample the bright cyan rim across the horizontal centreline in both bookends.
    rgb = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", movie, "-vf",
        "select='eq(n,0)+eq(n,1439)',crop=960:2:0:200", "-fps_mode", "passthrough",
        "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    require(len(rgb) == 960*2*3*2, "bookend decode")
    for offset in (0, 960*2*3):
        blue = rgb[offset+2:offset+960*3:3]
        left = next(x for x in range(260, 410) if blue[x] > 200)
        right = next(x for x in range(700, 550, -1) if blue[x] > 200)
        print("rim", left, right, "width", right-left+1)
        require(abs(left+right-959) < 8 and 290 < right-left < 325, "bookend silhouette")
    stats = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", movie, "-vf",
        "signalstats,metadata=print:key=lavfi.signalstats.YDIF:file=-", "-f", "null", "-"],
        text=True)
    diffs = [float(line.split("=")[1]) for line in stats.splitlines() if "YDIF=" in line]
    require(len(diffs) == FRAMES, "missing decoded frames")
    require(max(diffs) < 20, "large picture change, inspect transition")
    for start, end in zip([0, 192, 264, 480, 768, 1008, 1152, 1320],
                          [192, 264, 480, 768, 1008, 1152, 1320, FRAMES]):
        peak = max(range(start, end), key=diffs.__getitem__)
        print(f"[{start},{end}) peak YDIF {diffs[peak]} at {peak}")
    print("peak YDIF at origin change", max(diffs[i] for i in changes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--boundaries", action="store_true", help="render paired origins with Metal")
    args = parser.parse_args()
    root = args.directory.resolve()
    data = motion(root)
    print("valley lateral acceleration (px/frame²)", lateral_acceleration(data))
    changes = compare(data, root / "journey.trace")
    decoded(root / "journey.mp4", changes)
    if args.boundaries:
        check_boundaries(root, changes)
