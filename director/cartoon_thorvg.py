"""ThorVG CPU picture adapter for cartoon shots (Aether 1.3 F2). See director/cartoon_thorvg.md.

Director's evaluator (director.cartoon.evaluate) poses every layer at an absolute frame. This module streams the
posed draw list to a small C++ program linked against a pinned, statically built ThorVG, which rasterizes it on
the CPU. There is no fallback renderer: without a verified runtime every command except svg and install fails.

    python -B -m director.cartoon_thorvg install [TARBALL]                     build the pinned runtime
    python -B -m director.cartoon_thorvg probe                                 identity of the installed runtime
    python -B -m director.cartoon_thorvg render PICTURE.json W H FIRST END     raw RGBA8 frames to stdout
    python -B -m director.cartoon_thorvg hashes PICTURE.json W H SPEC...       frame SHA-256s; SPEC is F or A:B
    python -B -m director.cartoon_thorvg svg ART.svg                           constrained SVG to drawing shapes
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from tempfile import TemporaryDirectory
import urllib.request
import xml.etree.ElementTree as ET

from . import cartoon
from .revision import digest

FORMAT = 1
MAX_SAMPLES = 1 << 20  # version 1 native protocol's end count limit
THORVG = "1.1.4"
TARBALL_URL = f"https://github.com/thorvg/thorvg/archive/refs/tags/v{THORVG}.tar.gz"
TARBALL_SHA256 = "efd8162187992d2ab33851a6da1668f05e2b5e725b307b344d2c1bdff44d7b0d"
TOOLS = ("meson==1.6.1", "ninja==1.11.1.4")  # build-only, in a private venv
# CPU engine only, no file loaders, savers, threads, OpenMP or partial redraw: one synchronous pass per frame.
MESON = ("-Dengines=cpu", "-Dloaders=", "-Dsavers=", "-Dbindings=", "-Dtools=", "-Dextra=", "-Dfile=false",
         "-Dthreads=false", "-Dpartial=false", "-Dlog=false", "-Dsimd=true", "-Dstatic=true",
         "-Ddefault_library=static", "--buildtype=release")
CXXFLAGS = ("-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror")
SOURCE = Path(__file__).with_suffix(".cpp")
BINARY = "cartoon-thorvg"


class Unavailable(RuntimeError):
    """No verified ThorVG runtime for this adapter source. Never falls back."""


def file_sha(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def build_key():
    """Everything the build consumes. A change selects a new install folder, so stale builds are never reused."""
    return digest(dict(thorvg=THORVG, tarball=TARBALL_SHA256, tools=TOOLS, meson=MESON, cxxflags=CXXFLAGS,
                       adapter=file_sha(SOURCE), machine=platform.machine()))


def home():
    base = Path(os.environ.get("AETHER_THORVG_HOME") or Path.home() / "Library/Caches/aether/thorvg")
    return base / f"{THORVG}-{build_key()[:16]}"


def runtime():
    """The verified adapter binary and its build record, or Unavailable."""
    root = home()
    try:
        record = json.loads((root / "build.json").read_text())
        binary = root / BINARY
        pins = dict(build_key=build_key(), thorvg=THORVG, tarball_sha256=TARBALL_SHA256, tools=list(TOOLS),
                    meson=list(MESON), cxxflags=list(CXXFLAGS), machine=platform.machine(),
                    adapter_sha256=file_sha(SOURCE))
        if not isinstance(record, dict) or any(record.get(k) != v for k, v in pins.items()) \
                or record.get("binary_sha256") != file_sha(binary):
            raise Unavailable(f"{root}: build record does not match this adapter's pins; reinstall")
        out = subprocess.run([str(binary), "probe"], capture_output=True, text=True, timeout=30)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise Unavailable(f"no ThorVG {THORVG} runtime at {root} ({e}); run: python -B -m director.cartoon_thorvg "
                          "install") from None
    if out.returncode or out.stdout.strip() != f"thorvg {THORVG}":
        raise Unavailable(f"{binary}: probe answered {out.stdout.strip()!r}, expected thorvg {THORVG}")
    return binary, record


def identity():
    """SHA-256 hex binding backend, pinned ThorVG build, adapter binary and every output-affecting input."""
    binary, record = runtime()
    return digest(dict(adapter="thorvg", format=FORMAT, build=record,
                       code={p.name: file_sha(p) for p in (Path(__file__), SOURCE, Path(cartoon.__file__))},
                       numpy=cartoon.aperture_numpy_version(), python=sys.version.split()[0]))


def install(tarball=None):
    """Build ThorVG from the pinned tarball and link the adapter. Network is used only when TARBALL is omitted."""
    root = home()
    if root.exists() or root.is_symlink():
        try:
            runtime()
            return root
        except Unavailable as e:  # damaged or partial: rebuild, keeping the old folder aside for inspection
            print(f"rebuilding: {e}", file=sys.stderr)
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f".{root.name}.", dir=root.parent) as tmp:
        tmp = Path(tmp)
        archive = Path(tarball) if tarball else tmp / "thorvg.tar.gz"
        if not tarball:
            with urllib.request.urlopen(TARBALL_URL, timeout=120) as r:  # noqa: S310 - pinned https URL
                archive.write_bytes(r.read())
        if file_sha(archive) != TARBALL_SHA256:
            raise ValueError(f"{archive}: SHA-256 differs from the ThorVG {THORVG} pin")
        with tarfile.open(archive) as t:
            t.extractall(tmp / "src", filter="data")
        src = tmp / "src" / f"thorvg-{THORVG}"
        venv = tmp / "tools"
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        subprocess.run([str(venv / "bin/python"), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        *TOOLS], check=True)
        env = dict(os.environ, PATH=f"{venv / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}")
        build = tmp / "build"
        subprocess.run([str(venv / "bin/meson"), "setup", str(build), *MESON], cwd=src, env=env, check=True,
                       stdout=sys.stderr)
        subprocess.run([str(venv / "bin/ninja"), "-C", str(build)], env=env, check=True, stdout=sys.stderr)
        stage = tmp / "runtime"
        stage.mkdir()
        cxx = shutil.which("c++") or "c++"
        subprocess.run([cxx, *CXXFLAGS, f"-I{src / 'inc'}", str(SOURCE), str(build / "src/libthorvg-1.a"),
                        "-o", str(stage / BINARY)], check=True)
        shutil.copy2(src / "LICENSE", stage / "THORVG-LICENSE")
        compiler = subprocess.run([cxx, "--version"], capture_output=True, text=True, check=True).stdout
        (stage / "build.json").write_text(json.dumps(dict(
            build_key=build_key(), thorvg=THORVG, tarball_sha256=TARBALL_SHA256, tools=TOOLS, meson=MESON,
            cxxflags=CXXFLAGS, compiler=compiler.splitlines()[0], machine=platform.machine(),
            adapter_sha256=file_sha(SOURCE), binary_sha256=file_sha(stage / BINARY)), indent=1, sort_keys=True))
        probe = subprocess.run([str(stage / BINARY), "probe"], capture_output=True, text=True, timeout=30)
        if probe.returncode or probe.stdout.strip() != f"thorvg {THORVG}":  # never swap in a build that fails
            raise Unavailable(f"new build answered {probe.stdout.strip()!r}, expected thorvg {THORVG}")
        if root.exists() or root.is_symlink():
            root.rename(root.with_name(f"{root.name}.broken-{time.strftime('%Y%m%d%H%M%S')}-{os.getpid()}"))
        stage.rename(root)
    runtime()
    return root


def number(x):
    return repr(float(x)) if isinstance(x, float) else str(x)


def rgba(fill):
    (r, g, b), a = cartoon.rgb(fill)
    return f"{r} {g} {b} {a}"


def scene(picture, width, height, frames):
    """The adapter's text scene: every drawing once, then one posed draw list per frame, in the order given."""
    canvas = picture["canvas"]
    if type(width) is not int or type(height) is not int or width < 1 or height < 1:
        raise ValueError("output size must be positive integers")
    if width * canvas["height"] != height * canvas["width"]:
        raise ValueError("output aspect differs from the canvas")
    count = sum(cartoon.aperture_count(picture, frame) for frame in frames) if picture.get("focus") else len(frames)
    if count > MAX_SAMPLES:
        raise ValueError(f"ThorVG scene exceeds {MAX_SAMPLES} samples; split the render into smaller frame ranges")
    index = {}
    out = [f"aether-thorvg 1 {width} {height}"]
    for i, (key, drawing) in enumerate(sorted(picture["drawings"].items())):
        shapes = cartoon.shapes(drawing["shapes"], f"drawing {key}")  # ellipse and poly only; anything else refused
        if cartoon.digest(shapes) != drawing["sha256"]:
            raise ValueError(f"drawing {key}: shapes do not match their SHA-256")
        index[key] = i
        out.append(f"d {i} {len(shapes)}")
        for s in shapes:
            if "ellipse" in s:
                out.append("e " + " ".join(map(number, s["ellipse"])) + " " + rgba(s["fill"]))
            else:
                out.append(f"p {len(s['poly'])} " + " ".join(number(v) for p in s["poly"] for v in p) + " "
                           + rgba(s["fill"]))
    yield ("\n".join(out) + "\n").encode()
    back = " ".join(map(str, cartoon.rgb(canvas["background"])[0]))
    for frame in frames:
        state = cartoon.evaluate(picture, frame)
        zoom, (cx, cy) = state["camera"]["zoom"], state["camera"]["center"]
        s = width / canvas["width"] * zoom
        view = [s, 0, 0, s, width / 2 - s * cx, height / 2 - s * cy]  # same camera as director.cartoon.raster
        layers = [layer for layer in state["layers"] if layer["drawing"] is not None]
        for projection in cartoon.aperture_projections(picture, state):
            lines = [f"f {back} {len(layers)}"]
            for layer in layers:
                m = cartoon.mul(view, cartoon.projected_world(layer, projection))
                lines.append(f"l {index[layer['drawing']]} " + " ".join(map(number, m)) + " -1")
            yield ("\n".join(lines) + "\n").encode()
    yield f"end {count}\n".encode()


def frames_of(picture, first, end):
    total = picture["clock"]["frames"]
    if not 0 <= first < end <= total:
        raise ValueError(f"frames [{first}, {end}) outside the shot [0, {total})")
    return range(first, end)


def feed(proc, chunks):
    try:
        for chunk in chunks:
            proc.stdin.write(chunk)
        proc.stdin.close()
    except BrokenPipeError:  # the adapter refused the scene; its exit status and stderr say why
        pass


def render(picture, width, height, frames, stdout):
    """Stream native output directly when no aperture samples need resolving."""
    frames = list(frames)
    if any(cartoon.aperture_count(picture, frame) > 1 for frame in frames):
        for data in rgba_frames(picture, width, height, frames):
            stdout.write(data)
        stdout.flush()
        return
    binary, _ = runtime()
    chunks = list(scene(picture, width, height, frames))  # every pose is evaluated before any byte is written
    with subprocess.Popen([str(binary), "render"], stdin=subprocess.PIPE, stdout=stdout) as proc:
        feed(proc, chunks)
    if proc.returncode:
        raise ValueError(f"ThorVG adapter exited {proc.returncode}")


def rgba_frames(picture, width, height, frames):
    """Yield each frame's RGBA8 bytes in the order given, from one adapter process."""
    binary, _ = runtime()
    frames, size = list(frames), width * height * 4
    if not frames:
        raise ValueError("expected at least one frame")
    chunks = list(scene(picture, width, height, frames))
    with subprocess.Popen([str(binary), "render"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        writer = threading.Thread(target=feed, args=(proc, chunks), daemon=True)
        writer.start()
        def samples():
            while data := proc.stdout.read(size):
                if len(data) != size:
                    raise ValueError("ThorVG adapter returned a truncated frame")
                yield data

        raw = samples()
        try:
            for frame in frames:
                yield cartoon.resolve_aperture(raw, cartoon.aperture_count(picture, frame))
            if proc.stdout.read(1) or proc.wait():
                raise ValueError("ThorVG adapter failed or returned extra frames")
        finally:
            if proc.poll() is None:
                proc.kill()
            writer.join()


def spec(text, picture):
    a, sep, b = text.partition(":")
    return frames_of(picture, int(a), int(b)) if sep else frames_of(picture, int(a), int(a) + 1)


# Constrained SVG: flat filled shapes in a drawing's local units (origin = the part's pivot, y down).
SVG = "{http://www.w3.org/2000/svg}"
PAINT = {"fill", "fill-opacity", "id"}
ELEMENTS = {"svg": {"viewBox", "width", "height", "version", "id"}, "g": {"id"},
            "ellipse": {"cx", "cy", "rx", "ry"} | PAINT, "circle": {"cx", "cy", "r"} | PAINT,
            "rect": {"x", "y", "width", "height"} | PAINT, "polygon": {"points"} | PAINT, "path": {"d"} | PAINT}
NUMBER = r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"  # ASCII digits only


def svg_number(text, where):
    if not re.fullmatch(NUMBER, text.strip()):
        raise ValueError(f"{where}: expected a plain number, got {text!r}")
    v = cartoon.finite(float(text), where)
    if abs(v) > 1e6:
        raise ValueError(f"{where}: {text!r} exceeds 1e6 units")
    return v


def svg_fill(el, where):
    fill = el.get("fill")
    if fill is None:
        raise ValueError(f"{where}: fill is required")
    m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", fill.strip())
    if not m:
        raise ValueError(f"{where}: unsupported fill {fill!r}; use #rgb or #rrggbb (no none, url(), names)")
    h = m[1].lower()
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    if "fill-opacity" in el.attrib:
        o = svg_number(el.get("fill-opacity"), where)
        if not 0 <= o <= 1:
            raise ValueError(f"{where}: fill-opacity must lie in [0, 1]")
        if o < 1:
            h += f"{round(o * 255):02x}"
    return "#" + h


def svg_path(d, where):
    tokens = re.findall(rf"[A-Za-z]|{NUMBER}", d)
    if "".join(tokens).replace(" ", "") != re.sub(r"[\s,]", "", d):
        raise ValueError(f"{where}: unreadable path data")
    pts, cmd, i, x, y, pending = [], None, 0, 0.0, 0.0, False
    while i < len(tokens):
        if tokens[i].isalpha():
            if pending:
                raise ValueError(f"{where}: {cmd} needs coordinates")
            cmd = tokens[i]
            i += 1
            if not pts and cmd not in "Mm":
                raise ValueError(f"{where}: path must start with M")
            pending = cmd not in "Zz"
            if cmd not in "MmLlHhVvZz":
                raise ValueError(f"{where}: path command {cmd!r} unsupported; curves and arcs are refused")
            if cmd in "Mm" and pts:
                raise ValueError(f"{where}: one subpath per path")
            if cmd in "Zz":
                if i != len(tokens):
                    raise ValueError(f"{where}: one subpath per path; nothing may follow Z")
                break
            continue
        if cmd is None:
            raise ValueError(f"{where}: path must start with M")
        rel, pending = cmd.islower(), False
        if cmd in "MmLl":
            if i + 1 >= len(tokens) or tokens[i + 1].isalpha():
                raise ValueError(f"{where}: {cmd} needs x y")
            dx, dy = svg_number(tokens[i], where), svg_number(tokens[i + 1], where)
            x, y = (x + dx, y + dy) if rel else (dx, dy)
            i += 2
            cmd = {"M": "L", "m": "l"}.get(cmd, cmd)  # extra M pairs are implicit L
        else:
            v = svg_number(tokens[i], where)
            i += 1
            if cmd in "Hh":
                x = x + v if rel else v
            else:
                y = y + v if rel else v
        pts.append([x, y])
    if pending:
        raise ValueError(f"{where}: {cmd} needs coordinates")
    return pts


def svg(data, label="svg"):
    """Shapes for one Library drawing, from a constrained SVG. Refuses anything outside the documented subset."""
    if len(data) > 1 << 20:
        raise ValueError(f"{label}: larger than 1 MiB")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{label}: SVG must be UTF-8") from None
    m = re.match(rb"<\?xml[^>]*encoding=[\"']([^\"']*)", data)
    if m and m[1].lower() not in (b"utf-8", b"utf8"):
        raise ValueError(f"{label}: SVG must be UTF-8")
    if b"<?" in re.sub(rb"\A<\?xml\s[^>]*\?>", b"", data):  # only a leading XML declaration
        raise ValueError(f"{label}: processing instructions are refused")
    if re.search(rb"<!(DOCTYPE|ENTITY)", data, re.I):
        raise ValueError(f"{label}: DOCTYPE and entities are refused")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ValueError(f"{label}: {e}") from None
    shapes = []

    def walk(el, depth):
        if depth > 32:
            raise ValueError(f"{label}: nested deeper than 32 elements")
        tag = el.tag[len(SVG):] if el.tag.startswith(SVG) else None
        where = f"{label} <{tag or el.tag}>"
        for k in el.attrib:
            if k.endswith("href") or "url(" in el.attrib[k]:
                raise ValueError(f"{where}: external or internal references are refused ({k})")
        if tag not in ELEMENTS or (tag == "svg") != (depth == 0):
            raise ValueError(f"{where}: unsupported element")
        for k in el.attrib:
            if k not in ELEMENTS[tag]:
                raise ValueError(f"{where}: unsupported attribute {k!r}")
        if (el.text or "").strip() or (depth and (el.tail or "").strip()):
            raise ValueError(f"{where}: text content is refused")
        if tag in ("svg", "g"):
            for child in el:
                walk(child, depth + 1)
            return
        if len(el):
            raise ValueError(f"{where}: shapes have no children")
        n = {k: svg_number(v, where) for k, v in el.attrib.items() if k not in PAINT and k != "points" and k != "d"}
        if tag == "ellipse":
            shape = {"ellipse": [n["cx"], n["cy"], n["rx"], n["ry"]]} if n.keys() == {"cx", "cy", "rx", "ry"} else None
        elif tag == "circle":
            shape = {"ellipse": [n["cx"], n["cy"], n["r"], n["r"]]} if n.keys() == {"cx", "cy", "r"} else None
        elif tag == "rect":
            if n.keys() != {"x", "y", "width", "height"}:
                shape = None
            else:
                if n["width"] <= 0 or n["height"] <= 0:
                    raise ValueError(f"{where}: width and height must be positive")
                x0, y0, x1, y1 = n["x"], n["y"], n["x"] + n["width"], n["y"] + n["height"]
                shape = {"poly": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}
        elif tag == "polygon":
            vals = [svg_number(v, where) for v in re.split(r"[\s,]+", el.get("points", "").strip()) if v]
            if len(vals) % 2:
                raise ValueError(f"{where}: odd number of coordinates")
            shape = {"poly": [vals[i:i + 2] for i in range(0, len(vals), 2)]}
        else:
            shape = {"poly": svg_path(el.get("d", ""), where)}
        if shape is None:
            raise ValueError(f"{where}: missing geometry attributes")
        # Relative commands and rectangle corners can exceed the bound after conversion.
        if any(abs(coord) > 1e6 for point in shape.get("poly", ()) for coord in point):
            raise ValueError(f"{where}: resolved coordinate exceeds 1e6 units")
        shape["fill"] = svg_fill(el, where)
        shapes.append(shape)

    walk(root, 0)
    return cartoon.shapes(shapes, label)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv[:1] == ["render"] and len(argv) == 6:
            picture = cartoon.load_picture(argv[1])
            width, height, first, end = map(int, argv[2:])
            sys.stdout.flush()
            render(picture, width, height, frames_of(picture, first, end), sys.stdout.buffer)
        elif argv[:1] == ["hashes"] and len(argv) >= 5:
            picture = cartoon.load_picture(argv[1])
            width, height = int(argv[2]), int(argv[3])
            frames = [f for s in argv[4:] for f in spec(s, picture)]
            for data, f in zip(rgba_frames(picture, width, height, frames), frames):
                print(f, sha256(data).hexdigest(), flush=True)
        elif argv[:1] == ["probe"] and len(argv) == 1:
            _, record = runtime()
            print(json.dumps(dict(identity=identity(), build=record), indent=1, sort_keys=True))
        elif argv[:1] == ["install"] and len(argv) <= 2:
            print(install(*argv[1:]))
        elif argv[:1] == ["svg"] and len(argv) == 2:
            print(json.dumps(svg(Path(argv[1]).read_bytes(), argv[1])))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except Unavailable as e:
        print(f"unavailable: {e}", file=sys.stderr)
        return 3
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, RecursionError, OSError,
            subprocess.CalledProcessError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
