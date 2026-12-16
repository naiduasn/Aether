"""Godot cutout adapter for prepared cartoon pictures (Aether 1.3 · F1). See director/cartoon_godot.md.

Converts a prepared picture into a data-only scene for the trusted project in director/godot_cutout, runs the pinned
Godot under Movie Maker at the clock's fixed rate in a fresh process, and returns its PNG frames as opaque RGBA8.

    python -B -m director.cartoon_godot render PICTURE.json WIDTH HEIGHT FIRST END   raw RGBA8 frames to stdout
    python -B -m director.cartoon_godot probe                                         check the pinned runtime
"""

from hashlib import sha256
import io
from itertools import groupby
import json
import math
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import cartoon
from .revision import digest

GODOT_VERSION = "4.7.1.stable.official.a13da4feb"
GODOT_SHA256 = "ecc8da2d60100102cfca6e833d3860d7436b46ae062fa072ce89a6c95d664a3f"  # Godot.app/Contents/MacOS/Godot
PROJECT = Path(__file__).with_name("godot_cutout")
SEGMENTS = 128  # ellipse tessellation; Godot draws polygons only
SCENE = 1
TIMEOUT_S = 600


def app():
    """The managed install that farm/Prepare-Aether-Worker.command --cartoon maintains."""
    return Path.home() / "Applications/aether/Godot-4.7.1.app"


def runtime():
    """The pinned Godot binary, or ValueError. AETHER_GODOT wins, then the managed app, then godot on PATH.
    A managed app that exists but fails the pin is refused rather than skipped."""
    path = os.environ.get("AETHER_GODOT")
    if not path:
        bundle = app()
        if bundle.is_symlink():
            raise ValueError(f"{bundle} is a symlink; rerun worker setup")
        path = bundle / "Contents/MacOS/Godot" if bundle.exists() else shutil.which("godot")
    if not path:
        raise ValueError("Godot is not installed; see director/cartoon_godot.md (set AETHER_GODOT)")
    real = Path(path).resolve()
    if not real.is_file():
        raise ValueError(f"{path} is not a Godot binary")
    if not os.access(real, os.X_OK):
        raise ValueError(f"{path} is not executable")
    h = sha256(real.read_bytes()).hexdigest()
    if h != GODOT_SHA256:
        raise ValueError(f"{real} is not the pinned Godot {GODOT_VERSION} (sha256 {h})")
    return real


def machine():
    chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip()
    return dict(os=platform.platform(), machine=platform.machine(), chip=chip)


def ffmpeg():
    path = shutil.which("ffmpeg")
    if not path:
        raise ValueError("FFmpeg is not installed")
    return subprocess.run([path, "-version"], capture_output=True, text=True, check=True).stdout.splitlines()[0]


def identity():
    """Backend, pinned runtime, adapter code, evaluator, PNG decoder, settings and machine. Fails closed."""
    runtime()
    project = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(PROJECT.iterdir()) if p.is_file()}
    return digest(dict(adapter="godot", format=cartoon.FORMAT, scene=SCENE, godot=GODOT_VERSION, binary=GODOT_SHA256,
                       code=sha256(Path(__file__).read_bytes()).hexdigest(), project=project,
                       evaluator=sha256(Path(cartoon.__file__).read_bytes()).hexdigest(), decoder=ffmpeg(),
                       settings=dict(segments=SEGMENTS, renderer="gl_compatibility", msaa=0, antialiased=False),
                       numpy=cartoon.aperture_numpy_version(), python=sys.version.split()[0], host=machine()))


def polygon(shape):
    if "poly" in shape:
        return shape["poly"]
    cx, cy, rx, ry = shape["ellipse"]
    return [[cx + rx * math.cos(2 * math.pi * i / SEGMENTS), cy + ry * math.sin(2 * math.pi * i / SEGMENTS)]
            for i in range(SEGMENTS)]


def simple(points, label):
    """Refuse a polygon whose edges touch or cross other than at shared corners. Director fills even-odd, Godot
    triangulates, and the two disagree on any self-intersecting outline."""
    # SVG quantization can make consecutive vertices identical. Remove zero-length edges
    # before checking intersections or sending the implicitly closed contour to Godot.
    points = [point for point, _ in groupby(points)]
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    if len(points) < 3:
        raise ValueError(f"{label}: polygon needs at least three distinct corners")

    def side(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return (v > 0) - (v < 0)

    # A triangle has no nonadjacent edge pair to catch collinear corners.
    if len(points) == 3 and not side(*points):
        raise ValueError(f"{label}: polygon has zero area")

    def on(a, b, c):  # c on segment ab, given collinear
        return min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= c[1] <= max(a[1], b[1])

    edges = list(zip(points, points[1:] + points[:1]))
    n = len(edges)
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue  # neighbors share a corner
            (a, b), (c, d) = edges[i], edges[j]
            s1, s2, s3, s4 = side(a, b, c), side(a, b, d), side(c, d, a), side(c, d, b)
            if (s1 != s2 and s3 != s4) or (not s1 and on(a, b, c)) or (not s2 and on(a, b, d)) or \
                    (not s3 and on(c, d, a)) or (not s4 and on(c, d, b)):
                raise ValueError(f"{label}: self-intersecting polygon; Godot draws simple polygons only")
    return points


def breakpoints(rows, fps, base, scale, frame_count):
    """Linear keys that reproduce Director's blend at every integer frame: each key's start, its first frame and
    where it reaches its value or the next key takes over."""
    frames = set()
    for i, (at, blend, _) in enumerate(rows):
        reach = at + blend - 1 if i + 1 == len(rows) else min(at + blend - 1, rows[i + 1][0] - 1)
        # Godot ignores keys beyond the animation length. Sample an unfinished blend at the
        # last source frame instead, preserving its original slope for every requested trim.
        frames |= {at - 1, at, min(reach, frame_count - 1)}
    return [[f / fps, base + scale * cartoon.value(rows, f, 0)] for f in sorted(frames) if f >= 0]


def scene(picture, width, height, first, end):
    """The data-only Godot scene: rigs, drawings, the pose clip and Director's discrete state on every frame."""
    canvas, clock = picture["canvas"], picture["clock"]
    if width * canvas["height"] != height * canvas["width"]:
        raise ValueError("output aspect differs from the canvas")
    if not 0 <= first < end <= clock["frames"]:
        raise ValueError("frames outside the shot")
    fps = clock["fps"]
    if len(picture["layers"]) > 4096:  # draw order uses Godot's z_index ranks, at most 4096
        raise ValueError("more than 4096 layers")
    known = set(picture["drawings"])
    ids = {layer["id"] for layer in picture["layers"]}
    figures = {}
    for layer in picture["layers"]:
        fig = figures.setdefault(layer["instance"], dict(id=layer["instance"], prop=layer["kind"] == "prop",
                                                         layers=[], sockets=[]))
        shown = {layer["drawing"]} | {r[1] for r in picture["tracks"].get(layer["id"], {}).get("drawing", [])}
        if shown - known - {None} or (layer["parent"] is not None and layer["parent"] not in ids):
            raise ValueError(f"layer {layer['id']}: unknown drawing or parent")
        fig["layers"].append(dict(id=layer["id"], parent=layer["parent"], at=layer["at"],
                                  drawings=sorted(d for d in shown if d is not None)))
    for sid, s in picture["sockets"].items():
        figures[s["part"].split("/")[0]]["sockets"].append(dict(id=sid, part=s["part"], at=s["at"]))
    drawings = {k: [[simple(polygon(s), f"drawing {k}") if "poly" in s else polygon(s),
                     [*cartoon.rgb(s["fill"])[0], cartoon.rgb(s["fill"])[1]]] for s in d["shapes"]]
                for k, d in picture["drawings"].items()}
    at = {layer["id"]: layer["at"] for layer in picture["layers"]}
    clip = {}
    for lid, t in picture["tracks"].items():
        channels = {"angle": (0, math.pi / 180), "x": (at[lid][0], 1), "y": (at[lid][1], 1)}
        rows = {c: breakpoints(t[c], fps, *channels[c], clock["frames"]) for c in cartoon.BLENDED if c in t}
        if rows:
            clip[lid] = rows
    s = width / canvas["width"]
    frames = []
    for f in range(first, end):
        state = cartoon.evaluate(picture, f)
        owners = {}
        for prop, rows in picture["ownership"].items():
            hold = cartoon.stepped([[r["at"], r] for r in rows], f, None)
            owners[prop] = [hold["owner"], hold["grip"]]
        zoom, (cx, cy) = s * state["camera"]["zoom"], state["camera"]["center"]
        pose = dict(frame=f, time_s=f / fps, order=[layer["id"] for layer in state["layers"]],
                    drawings={layer["id"]: layer["drawing"] for layer in state["layers"]}, owners=owners,
                    view=[zoom, 0, 0, zoom, width / 2 - zoom * cx, height / 2 - zoom * cy])
        for projection in cartoon.aperture_projections(picture, state):
            frames.append(dict(pose, projection=projection) if projection else pose)
    bg = cartoon.rgb(canvas["background"])[0]
    return dict(cartoon_godot_scene=SCENE, size=[width, height], fps=fps, length_s=clock["frames"] / fps,
                background=bg, drawings=drawings, figures=list(figures.values()), clip=clip, frames=frames)


def png_rgba(path, width, height):
    """Refuse a frame that is not width x height 8-bit RGBA; Movie Maker writes the viewport with its alpha."""
    with open(path, "rb") as f:
        head = f.read(26)
    if (head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR" or head[24:26] != b"\x08\x06" or
            int.from_bytes(head[16:20], "big") != width or int.from_bytes(head[20:24], "big") != height):
        raise ValueError(f"{path.name} is not a {width}x{height} 8-bit RGBA PNG")


def render(picture, width, height, first, end, out):
    """Run Godot once for frames [first, end) and write opaque RGBA8 to the binary stream out."""
    data = scene(picture, width, height, first, end)
    expected = [pose["frame"] for pose in data["frames"]]
    godot = runtime()
    with TemporaryDirectory(prefix="aether-godot-") as tmp:
        tmp = Path(tmp)
        shutil.copytree(PROJECT, tmp / "project")
        # The stage renders at exactly the output size, independent of the window and the display.
        (tmp / "project/override.cfg").write_text(
            f"[display]\n\nwindow/size/viewport_width={width}\nwindow/size/viewport_height={height}\n")
        (tmp / "scene.json").write_text(json.dumps(data))
        (tmp / "movie").mkdir()
        (tmp / "home").mkdir()
        command = [str(godot), "--path", str(tmp / "project"), "--write-movie", str(tmp / "movie/frame.png"),
                   "--fixed-fps", str(data["fps"]), "--audio-driver", "Dummy",
                   # The stage is W x H whatever the window is: a small window, placed per process, stays visible
                   # beside other windows and allows output larger than the display.
                   "--resolution", "64x36", "--position", f"{os.getpid() % 16 * 72},{os.getpid() // 16 % 12 * 44}",
                   # A backstop: a broken script cannot quit, so Movie Maker would record forever.
                   "--quit-after", str(len(expected) + 2), "--", str(tmp / "scene.json")]
        env = dict(os.environ, HOME=str(tmp / "home"))
        done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=TIMEOUT_S)
        drawn = [line.split() for line in done.stdout.splitlines() if line.startswith("frame ")]
        sys.stderr.write(done.stderr)
        if done.returncode:
            raise ValueError(f"Godot exited with {done.returncode}")
        if any(line.startswith(("ERROR:", "SCRIPT ERROR:")) for line in done.stderr.splitlines()):
            raise ValueError("Godot reported an error")
        if [int(d[1]) for d in drawn] != expected:
            raise ValueError("Godot did not draw the requested frames in order")
        pngs = sorted((tmp / "movie").glob("frame*.png"))
        if len(pngs) != len(expected):
            raise ValueError(f"Godot wrote {len(pngs)} samples for {len(expected)}")
        for p in pngs:
            png_rgba(p, width, height)
        size = width * height * 4
        decode = ["ffmpeg", "-nostdin", "-v", "error", "-f", "image2", "-start_number", "0",
                  "-i", str(tmp / "movie/frame%08d.png"), "-f", "rawvideo", "-pix_fmt", "rgba", "pipe:1"]
        with subprocess.Popen(decode, stdout=subprocess.PIPE) as process:
            def samples():
                for frame in expected:
                    pixels = process.stdout.read(size)
                    if len(pixels) != size:
                        raise ValueError(f"truncated sample from the PNG decoder at frame {frame}")
                    if pixels[3::4].count(255) != width * height:
                        raise ValueError(f"frame {frame} is not opaque")
                    yield pixels

            raw = samples()
            try:
                for frame in range(first, end):
                    out.write(cartoon.resolve_aperture(raw, cartoon.aperture_count(picture, frame)))
                if process.stdout.read(1) or process.wait():
                    raise ValueError("PNG decoder failed or returned extra frames")
            finally:
                if process.poll() is None:
                    process.kill()
    out.flush()


# A two-frame smoke picture: an opaque box steps right by half the stage under a straight-alpha veil.
SMOKE = dict(
    cartoon_picture=cartoon.FORMAT, title="smoke", canvas=dict(width=16, height=9, background="#102030"),
    clock=dict(fps=24, frames=2, sample_rate=48000, samples_per_frame=2000), cast={}, mouth=[], ownership={},
    camera=[dict(at=0, center=[8, 4.5], zoom=1)], sockets={},
    drawings={"box/box": dict(sha256="", shapes=[dict(poly=[[0, 0], [8, 0], [8, 9], [0, 9]], fill="#c08040")]),
              "box/veil": dict(sha256="", shapes=[dict(poly=[[0, 3], [16, 3], [16, 6], [0, 6]], fill="#ffffff80")])},
    layers=[dict(id="box/box", instance="box", kind="set", order=[0, 0], parent=None, at=[0, 0], z=0,
                 drawing="box/box"),
            dict(id="box/veil", instance="box", kind="set", order=[0, 1], parent="box/box", at=[0, 0], z=1,
                 drawing="box/veil")],
    tracks={"box/box": {"x": [[1, 1, 8]]}, "box/veil": {"x": [[1, 1, -8]]}})


def smoke(width=64, height=36):
    """Render SMOKE through Godot and compare interior pixels with Director's reference rasterizer."""
    import numpy as np

    out = io.BytesIO()
    render(SMOKE, width, height, 0, 2, out)
    got = np.frombuffer(out.getvalue(), np.uint8).reshape(2, height, width, 4)
    for f in range(2):
        want = np.frombuffer(cartoon.raster(SMOKE, width, height, f), np.uint8).reshape(height, width, 4)
        for x, y in [(4, 4), (60, 4), (4, 18), (60, 18), (28, 30), (36, 30)]:  # away from every edge
            if (got[f, y, x] != want[y, x]).any():
                raise ValueError(f"smoke frame {f} pixel ({x}, {y}) is {got[f, y, x].tolist()}, "
                                 f"expected {want[y, x].tolist()}")
    return sha256(out.getvalue()).hexdigest()


def probe():
    godot = runtime()
    version = subprocess.run([str(godot), "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
    if version != GODOT_VERSION:
        raise ValueError(f"{godot} reports {version!r}, expected {GODOT_VERSION}")
    return dict(godot=str(godot), version=version, identity=identity(), smoke_rgba_sha256=smoke(),
                decoder=ffmpeg(), **machine())


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv[:1] == ["render"] and len(argv) == 6:
            picture = cartoon.load_picture(argv[1])
            render(picture, *map(int, argv[2:]), sys.stdout.buffer)
        elif argv == ["probe"]:
            print(json.dumps(probe(), indent=1))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except Exception as e:  # ponytail: any malformed picture or runtime failure is a refusal, never a traceback
        print(f"invalid: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    # SIGTERM unwinds like an exception: Godot is killed and the temporary directory removed.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    sys.exit(main())
