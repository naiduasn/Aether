"""Fixed local render operations. No command, executable or install path comes from a job."""

import fcntl
import hashlib
import http.client
import io
import json
import math
import os
import re
import shutil
import signal
import stat
import subprocess
import threading
import time
import wave
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path

from .probe import output
from .transfer import Refused, check, digest_name, pull, push, relative, sha


class Cancelled(Exception):
    """The coordinator fenced this attempt. Stop without reporting."""


# Fixed argument lists only. The submission cannot select flags or repeat counts.
BENCHMARKS = {
    "benchmark": "examples.integration.benchmark",
    "benchmark-long": "examples.integration.longrun",
    "benchmark-scale": "examples.integration.longrun",
}
GPU_DISK = {"benchmark": 2, "benchmark-long": 50, "benchmark-scale": 36, "benchmark-film": 32}
# Director's frame cache and finished attempt workspaces live under the scratch volume.
# Both grow without bound otherwise: a 2560x1440 RGBA frame alone is about 14 MiB.
CACHE_LIMIT = 24 * 1024**3
STALE_ATTEMPT = 48 * 3600


def head(root):
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()


def engine_revision(root):
    # The farm itself may be under development. Render inputs must match Git.
    changes = subprocess.check_output(
        [
            "git",
            "status",
            "--porcelain",
            "--untracked-files=normal",
            "--",
            "engine",
            "director",
            "examples",
            "resonance/src",
            "Makefile",
        ],
        cwd=root,
    )
    check(not changes, "render source changes detected, use a clean checkout")
    return head(root)


def load(path):
    return json.loads(path.read_bytes())


# Cartoon asset bundles. Standard library only: the coordinator, editor and portable worker share it.
# ponytail: lives in render.py because older workers self-update a fixed module list.
BACKENDS = ("synthetic", "godot", "thorvg")
CARTOON = 1  # cartoon project, Library and lock format
LIBRARY_PATH = re.compile(
    r"library\.json|(cast|sets|props|dialogue)/[a-z][a-z0-9_]*(/[a-z0-9][a-z0-9_-]*)*"
    r"/[a-z0-9][a-z0-9_-]*\.(json|wav|svg)"
)


def strict_json(data, label):
    """One JSON object, without duplicate keys or non-finite numbers."""

    def unique(pairs):
        out = dict(pairs)
        check(len(out) == len(pairs), f"{label}: duplicate key")
        return out

    def constant(name):
        raise ValueError(f"{label}: non-finite number {name}")

    def finite(token):
        number = float(token)
        if not math.isfinite(number):
            constant(token)
        return number

    try:
        value = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=unique,
            parse_constant=constant,
            parse_float=finite,
        )
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label}: not UTF-8") from exc
    check(isinstance(value, dict), f"{label}: expected a JSON object")
    return value


def digest(value):
    """Same canonical digest as director.revision, which workers and the coordinator cannot import."""
    text = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(text.encode()).hexdigest()


def check_wav(data, label):
    """A complete 16-bit PCM WAV whose header agrees with its bytes."""
    try:
        with wave.open(io.BytesIO(data)) as clip:
            width, channels, count = clip.getsampwidth(), clip.getnchannels(), clip.getnframes()
            check(
                clip.getcomptype() == "NONE" and width == 2 and 1 <= channels <= 2,
                f"{label}: expected 16-bit PCM",
            )
            check(count > 0 and clip.getframerate() > 0, f"{label}: empty WAV or invalid rate")
            check(
                len(clip.readframes(count + 1)) == count * width * channels, f"{label}: truncated"
            )
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"{label}: damaged WAV ({exc})") from None


SVG = "{http://www.w3.org/2000/svg}"
# Inside a value or text: any url() outside the file, CSS at-rules, image-set(), schemes and links.
EXTERNAL = re.compile(r"url\(\s*(?!['\"]?\s*#)|@|image-set|javascript:|://", re.IGNORECASE)
# Stylesheets and SMIL animation can rewrite attributes after parsing, so neither is static artwork.
ACTIVE = {
    "script",
    "foreignObject",
    "iframe",
    "embed",
    "object",
    "style",
    "set",
    "animate",
    "animateMotion",
    "animateTransform",
    "animateColor",
    "discard",
    "handler",
    "listener",
}


def check_svg(data, label):
    """Static, self-contained UTF-8 SVG: no DTD, entities, scripts, styles, animation or outside refs."""
    import xml.etree.ElementTree as ET

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{label}: SVG must be UTF-8") from None
    # A backslash is a CSS or XML escape. Static artwork never needs one, and it hides the checks.
    check("\x00" not in text and "\\" not in text, f"{label}: NUL or escape")
    lowered = text.lower()
    check("<!doctype" not in lowered and "<!entity" not in lowered, f"{label}: DTD or entity")
    declared = re.match(r"\s*<\?xml\s[^?]*\?>", text)
    encoding = declared and re.search(r"encoding\s*=\s*[\"']([^\"']*)", declared[0])
    check(
        lowered.count("<?") == (1 if declared else 0)
        and (not encoding or encoding[1].lower() == "utf-8"),
        f"{label}: processing instruction or non-UTF-8 declaration",
    )
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError(f"{label}: damaged SVG ({exc})") from None
    check(root.tag == SVG + "svg", f"{label}: expected an svg root")
    for node in root.iter():
        check(
            isinstance(node.tag, str) and node.tag.startswith(SVG),
            f"{label}: element outside the SVG namespace",
        )
        tag = node.tag.removeprefix(SVG)
        check(tag not in ACTIVE, f"{label}: <{tag}> not allowed")
        for words in (node.text, node.tail):
            check(not EXTERNAL.search(words or ""), f"{label}: external reference near <{tag}>")
        for key, value in node.attrib.items():
            local = key.rsplit("}", 1)[-1]
            check(not local.lower().startswith("on"), f"{label}: event handler {local}")
            check(local != "base", f"{label}: xml:base")
            check(
                local not in ("href", "src") or value.strip().startswith("#"),
                f"{label}: external reference {value[:80]!r}",
            )
            check(not EXTERNAL.search(value), f"{label}: external reference in {local}")


def library_pins(projects):
    """Union of the exact pins of every cartoon project. Two locks cannot pin one file differently."""
    pins = {}
    for name, project in projects.items():
        check(
            type(project.get("cartoon")) is int and project["cartoon"] == CARTOON,
            f"{name}: cartoon version",
        )
        lock = project.get("library")
        check(
            isinstance(lock, dict)
            and set(lock) == {"cartoon_lock", "files", "digest"}
            and type(lock["cartoon_lock"]) is int
            and lock["cartoon_lock"] == CARTOON
            and isinstance(lock["files"], dict)
            and lock["files"],
            f"{name}: missing or unknown cartoon Library lock",
        )
        check(digest(lock["files"]) == lock["digest"], f"{name}: tampered Library lock")
        for rel, h in lock["files"].items():
            check(
                isinstance(rel, str) and LIBRARY_PATH.fullmatch(rel),
                f"{name}: unsafe Library path {rel!r}",
            )
            digest_name(h)
            check(pins.setdefault(rel, h) == h, f"{rel}: pinned differently by two projects")
    check("library.json" in pins, "lock does not pin library.json")
    return pins


def check_library(folder, pins):
    """folder holds exactly the pinned files, each intact and of an allowed, inert kind."""
    actual = {}
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder).as_posix()
        check(not path.is_symlink(), f"link in Library: {rel}")
        if path.is_dir():
            continue
        check(path.is_file(), f"not a regular file: {rel}")
        actual[rel] = path
    check(
        set(actual) == set(pins),
        f"Library differs from its lock: extra {sorted(set(actual) - set(pins))[:5]}, "
        f"missing {sorted(set(pins) - set(actual))[:5]}",
    )
    for rel, path in actual.items():
        check_asset(rel, path.read_bytes(), pins[rel])


def check_asset(rel, data, pin):
    """One pinned Library file: its exact bytes and an inert, well-formed kind."""
    check(hashlib.sha256(data).hexdigest() == pin, f"{rel}: damaged or substituted")
    if rel.endswith(".json"):
        item = strict_json(data, rel)
        if rel == "library.json":
            check(
                type(item.get("cartoon_library")) is int and item["cartoon_library"] == CARTOON,
                "library.json: unknown cartoon Library version",
            )
    elif rel.endswith(".wav"):
        check(rel.startswith("dialogue/"), f"{rel}: audio outside dialogue")
        check_wav(data, rel)
    else:
        check(not rel.startswith("dialogue/"), f"{rel}: artwork inside dialogue")
        check_svg(data, rel)


def frame_height(width, aspect):
    """director.preview.frame_height: the nearest even height."""
    aw, ah = aspect
    return 2 * ((width * ah + aw) // (2 * aw))


class LogStream:
    """Send new render.log bytes to the coordinator. Safe to call from both worker threads."""

    def __init__(self, call, base, path):
        self.call, self.base, self.path = call, base, path
        self.sent = 0
        self.lock = threading.Lock()

    def flush(self):
        with self.lock:
            while self.path.exists() and self.path.stat().st_size > self.sent:
                with self.path.open("rb") as stream:
                    stream.seek(self.sent)
                    data = stream.read(1024 * 1024)
                reply = self.call(
                    "POST",
                    self.base + "/log",
                    data=data,
                    headers={"Upload-Offset": str(self.sent)},
                )
                self.sent = reply["offset"]


def toolchain():
    """Rebuild when the compiler, Metal toolchain or macOS build changes, not just the sources."""
    versions = [
        output("clang++", "--version"),
        output("xcrun", "-sdk", "macosx", "metal", "--version"),
        output("sw_vers", "-buildVersion"),
    ]
    return hashlib.sha256("\n".join(versions).encode()).hexdigest()


def build(run, engine, spec, record, python):
    """Reuse the trusted checkout's binary when its sources and toolchain are unchanged."""
    tool = toolchain()
    start = time.monotonic()
    if spec["operation"] in ("production", *GPU_DISK):
        binary = engine / "build/core"
        mark = engine / "build/core.farm"
        h = hashlib.sha256(tool.encode())
        for name in ("engine/core.mm", "Makefile"):
            h.update((engine / name).read_bytes())
        key = h.hexdigest()
        hit = binary.is_file() and mark.is_file() and mark.read_text() == key + sha(binary)
        if not hit:
            run("make", "-B", "build/core")
            mark.write_text(key + sha(binary))
    else:
        # Director keys build/preview by its sources and flags. Add the toolchain here.
        binary = engine / "build/preview"
        mark = engine / "build/preview.toolchain"
        if not binary.is_file() or not mark.is_file() or mark.read_text() != tool + sha(binary):
            (engine / "build/preview.sources").unlink(missing_ok=True)
        before = binary.stat().st_mtime_ns if binary.is_file() else None
        run(python, "-c", "from director import preview; preview.build()")
        hit = before == binary.stat().st_mtime_ns
        mark.write_text(tool + sha(binary))
    record["build"] = {
        "target": binary.name,
        "hit": hit,
        "toolchain": tool,
        "seconds": round(time.monotonic() - start, 3),
    }


def backend_identity(python, engine, env, backend):
    """Ask the trusted checkout's dispatcher. A missing or broken backend fails the attempt."""
    check(backend in BACKENDS, "unknown cartoon backend")
    shown = subprocess.run(
        [python, "-B", "-m", "director.cartoon_backend", "identity", backend],
        cwd=engine,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    value = shown.stdout.strip()
    check(
        shown.returncode == 0 and re.fullmatch("[0-9a-f]{64}", value),
        f"cartoon backend {backend} unavailable: {shown.stderr.strip()[-300:]}",
    )
    return value


def backends(python, engine):
    """Advertised capabilities: {cartoon_NAME: identity} for each backend this checkout can run."""
    env = {
        **os.environ,
        "PYTHONPATH": str(engine) + os.pathsep + str(engine / "resonance/src"),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    try:
        shown = subprocess.run(
            [python, "-B", "-m", "director.cartoon_backend", "available"],
            cwd=engine,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            check=True,
        )
        found = json.loads(shown.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    found = {
        "cartoon_" + k: v
        for k, v in found.items()
        if k in BACKENDS and isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
    }
    if "cartoon_godot" in found:
        # The identity pins the binary but cannot prove a window draws: SSH, a locked screen or
        # no display would claim jobs and burn retries. Probe once; drop only godot on failure.
        try:
            subprocess.run(
                [python, "-B", "-m", "director.cartoon_godot", "probe"],
                cwd=engine,
                env=env,
                capture_output=True,
                text=True,
                # Longer than the probe's own Godot timeouts (60 + 600 s), so Godot is reaped by its parent.
                timeout=700,
                check=True,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            why = " ".join(str(getattr(exc, "stderr", None) or exc).split())[-240:]
            print(f"Godot cannot draw here, not advertising it: {why}", flush=True)
            del found["cartoon_godot"]
    return found


def refresh_engine(engine):
    """Fast-forward the trusted engine checkout before startup discovery. Errors are returned, never raised."""
    try:
        subprocess.run(
            ["/bin/zsh", Path(__file__).resolve().parents[1] / "Prepare-Aether-Worker.command", "--refresh-engine"],
            env={**os.environ, "AETHER_ENGINE": str(engine)},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=300,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        return " ".join((exc.stderr or exc.stdout or str(exc)).split())[-240:]
    except (OSError, subprocess.SubprocessError) as exc:
        return " ".join(str(exc).split())[-240:]
    return None


def supervise(argv, cwd, env, log_path, stop):
    """Run one fixed command in its own process group. stop ends the whole group."""
    if stop.is_set():
        raise Cancelled()
    with log_path.open("ab") as log:
        process = subprocess.Popen(
            [str(a) for a in argv],
            cwd=cwd,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            while process.poll() is None:
                if stop.is_set():
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGTERM)
                    with suppress(subprocess.TimeoutExpired):
                        process.wait(15)
                    raise Cancelled()
                with suppress(subprocess.TimeoutExpired):
                    process.wait(0.5)
        finally:
            # Also reap descendants left in the group after a cancel or worker error.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, argv)


def production_cache(cache, job, identity):
    """Same job and renderer identity resume one folder. Any other renderer starts fresh."""
    folder = cache / "production" / (job + "-" + identity[:16])
    return folder, "resumed" if (folder / "render.json").exists() else "fresh"


def wait_for_writer(folder, stop, timeout=300):
    """A surviving range driver may still be sealing EXRs after its worker died."""
    lock = folder / ".lock"
    if not lock.exists():
        return
    deadline = time.monotonic() + timeout
    with lock.open("rb") as stream:
        while not stop.is_set():
            try:
                # The driver reacquires this lock for the actual write, even after a race.
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("previous renderer still holds the range lock") from None
                stop.wait(0.5)
    raise Cancelled()


def renderer_identity(engine):
    """The production driver's own renderer identity: device, compiler, flags and binary."""
    shown = subprocess.check_output([engine / "build/core", "--identity"], cwd=engine, timeout=120)
    return hashlib.sha256(shown + sha(engine / "build/core").encode()).hexdigest()


def stem_files(out):
    """Keep the shot directory so identically named stems from different clips survive."""
    files = {}
    for path in sorted(out.rglob("*.wav")):
        parts = path.relative_to(out).parts
        if "stems" in parts:
            i = parts.index("stems")
            name = "/".join(("stems", *parts[:i], *parts[i + 1 :]))
            check(name not in files, "duplicate stem path")
            files[name] = path
    check(files, "no stems were produced")
    return files


BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"


def stamps(folder):
    found = {}
    for path in folder.rglob("*"):
        if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts:
            info = path.stat()
            found[path] = (info.st_ino, info.st_size, info.st_mtime_ns)
    return found


def blender_job(args, work, spec, stop, record):
    """Run the editor's Blender arguments in a copy of its project. Returns new or changed files.

    Unlike every other operation this executes editor-supplied scripts, so the worker opts in.
    """
    check(getattr(args, "allow_blender", False), "worker was not started with --allow-blender")
    check(load(work / "inputs/job.json") == spec, "job manifest differs")
    start = time.monotonic()
    project = work / "project"
    previous = rendered_before(args.scratch, work, spec)
    if previous:
        # An earlier attempt of this job rendered here but never published (upload or lease failed).
        # Reuse its output instead of rendering again.
        names = load(previous / "rendered.json")
        (previous / "project").rename(project)
        discard(previous)
        with (work / "render.log").open("a") as stream:
            stream.write(f"Reused {len(names)} files rendered by {previous.name}\n")
    else:
        # A writable APFS clone: inputs are hard links into the blob cache and Blender saves in place.
        subprocess.run(["cp", "-Rc", work / "inputs/blender", project], check=True)
        cwd = project / spec["blender"]["cwd"]
        cwd.mkdir(parents=True, exist_ok=True)
        argv = [BLENDER, "-b", "--factory-startup", "--python-exit-code", "1"]
        argv += spec["blender"]["args"]
        if "--" not in argv:
            argv += ["--", "--cycles-device", "METAL"]
        before = stamps(project)
        supervise(argv, cwd, dict(os.environ), work / "render.log", stop)
        names = [
            path.relative_to(project).as_posix()
            for path, stamp in stamps(project).items()
            if before.get(path) != stamp
        ]
    # Marks a finished render: a failed upload keeps this workspace for the next attempt.
    (work / "rendered.json").write_text(json.dumps(names))
    returned = {"blender/" + name: project / name for name in names}
    (work / "farm.json").write_text(json.dumps(spec))
    returned["farm.json"] = work / "farm.json"
    record["seconds"]["render"] = round(time.monotonic() - start, 3)
    return returned


def run_job(args, work, spec, cache, stop, record):
    if spec["operation"] == "blender":
        return blender_job(args, work, spec, stop, record)
    engine = args.engine
    inputs = work / "inputs"
    out = work / "output"
    op = spec["operation"]
    start = time.monotonic()
    env = {
        **os.environ,
        "PYTHONPATH": str(engine) + os.pathsep + str(engine / "resonance/src"),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }

    def run(*argv):
        supervise(argv, engine, env, work / "render.log", stop)

    env["AETHER_ENGINE"] = str(engine)
    if args.library:
        env["AETHER_LIBRARY"] = str(args.library)
    run(
        "/bin/zsh",
        Path(__file__).resolve().parents[1] / "Prepare-Aether-Worker.command",
        "--refresh" if args.library else "--refresh-engine",
    )
    check(
        engine_revision(engine) == spec["engine"],
        "main changed since submission. Resubmit this job",
    )
    library_revision = head(args.library) if args.library else None
    check(load(inputs / "job.json") == spec, "job manifest differs")
    python = args.production_python if op in ("production", *GPU_DISK) else args.preview_python
    cartoon = spec.get("cartoon")
    if cartoon:
        # No Metal build. Recheck the shipped bytes here, then pin the backend that will draw them.
        projects = {}
        for name in spec["files"]:
            if name.startswith("project/") and name != "project/" + spec["project"]:
                projects[name] = load(inputs / relative(name))
        if op == "preview":
            projects = {spec["project"]: load(inputs / "project" / relative(spec["project"]))}
        check_library(inputs / "library", library_pins(projects))
        identity = backend_identity(python, engine, env, cartoon["backend"])
        check(
            cartoon["identity"] in (None, identity), "backend identity differs from the job's pin"
        )
        record["cartoon"] = {"backend": cartoon["backend"], "identity": identity}
        record["build"] = {"target": None, "hit": None, "seconds": 0}
    else:
        build(run, engine, spec, record, python)
    record["seconds"]["build"] = record["build"]["seconds"]
    returned = {}
    if op in ("preview", "sequence"):
        project = inputs / "project" / relative(spec["project"])
        check(cartoon or args.library is not None, "worker needs --library")
        cmd = [
            args.preview_python,
            "-m",
            "director." + op,
            inputs / "library" if cartoon else args.library,
            project,
            out,
            "--width",
            str(spec["width"]),
            "--samples",
            str(spec["samples"]),
            "--cache",
            cache / "director",
        ]
        if spec["frames"]:
            cmd += ["--frames", ":".join(map(str, spec["frames"]))]
        if cartoon:
            cmd += ["--aspect", "{}:{}".format(*cartoon["aspect"]), "--backend", cartoon["backend"]]
        if (inputs / "instruments").is_dir():
            cmd += ["--instruments", inputs / "instruments"]
        run(*cmd)
        receipt = load(out / "receipt.json")
        check(receipt["decoded"]["failures"] == [], "decoded media failed")
        if cartoon:
            shown = receipt["engine"]["build_sha256"] if op == "preview" else receipt["cartoon"]
            check(shown == record["cartoon"]["identity"], "backend changed during render")
        movie = next(out.glob("*.mp4"))
        files = ["receipt.json", "timing.json"]
        if op == "sequence":
            files.append("frames.json")
        if "stems" in spec.get("outputs", []):
            returned.update(stem_files(out))
    elif op in BENCHMARKS:
        check(
            spec["frames"] == []
            and spec["width"] == 1920
            and spec["samples"] == 2
            and spec["project"] is None
            and spec["files"] == {},
            "invalid benchmark",
        )
        flags = ["--scale"] if op == "benchmark-scale" else []
        run(args.production_python, "-m", BENCHMARKS[op], out, *flags)
        (out / "timing.json").write_text(json.dumps({"total": time.monotonic() - start}))
        files = ["comparison.json", "timing.json"]
    elif op in ("production", "benchmark-film"):
        first, stop_frame = spec["frames"]
        if op == "benchmark-film":
            workdir = out
            movie = out / "movie.mp4"
            processes = spec.get("film_processes", 4)
            check(processes in (4, 8), "unsupported film process count")
            flags = ["--processes", "8"] if processes == 8 else []
            run(
                args.production_python,
                "-m",
                "examples.integration.longrun",
                out,
                "--film-from",
                inputs / "comparison.json",
                *flags,
            )
        else:
            identity = renderer_identity(engine)
            workdir, state = production_cache(cache, record["job"], identity)
            record["renderer"] = identity
            record["production_cache"] = {"folder": workdir.name, "state": state}
            workdir.parent.mkdir(parents=True, exist_ok=True)
            out.symlink_to(workdir, target_is_directory=True)
            py = args.production_python
            recover = [
                py,
                "-m",
                "examples.integration.recovery",
                workdir,
                "--range",
                str(first),
                str(stop_frame),
                "--spp",
                str(spec["samples"]),
            ]
            wait_for_writer(workdir, stop)
            run(*recover)
            run(*recover, "--verify")
            movie = work / "movie.mp4"
            run(
                py,
                "-m",
                "examples.integration.excerpt",
                workdir,
                workdir / "ready.jsonl",
                str(first),
                str(stop_frame),
                movie,
                "--spp",
                str(spec["samples"]),
            )
        run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", movie, "-f", "null", "-")
        count = int(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=nb_read_frames",
                    "-of",
                    "csv=p=0",
                    movie,
                ]
            )
        )
        check(count == stop_frame - first, "production movie frame count differs")
        rows = [json.loads(line) for line in (workdir / "ready.jsonl").read_bytes().splitlines()]
        if op == "production":
            record["production_cache"]["reused_rows"] = sum(bool(r["reused"]) for r in rows)
            record["production_cache"]["rendered_rows"] = sum(not r["reused"] for r in rows)
        receipt = {
            "frames": [first, stop_frame],
            "decoded_frames": count,
            "mp4_sha256": sha(movie),
            "ready_sha256": sha(workdir / "ready.jsonl"),
            "render_sha256": sha(workdir / "render.json"),
        }
        (work / "receipt.json").write_text(json.dumps(receipt))
        (work / "timing.json").write_text(json.dumps({"total": time.monotonic() - start}))
        files = ["receipt.json", "timing.json", "render.json", "ready.jsonl"]
        out = work
        for name in ("render.json", "ready.jsonl"):
            (work / name).write_bytes((workdir / name).read_bytes())
        if "exr" in spec.get("outputs", []):
            for r in rows:
                returned[f"exr/{r['key']}/linear.exr"] = workdir / r["key"] / "linear.exr"
    else:
        raise ValueError("unknown operation")
    check(engine_revision(engine) == spec["engine"], "Aether changed during render")
    if args.library:
        check(head(args.library) == library_revision, "Library changed during render")
    if op not in BENCHMARKS:
        returned["movie.mp4"] = movie
    for name in files:
        returned[name] = out / name
    (work / "farm.json").write_text(json.dumps(spec))
    returned["farm.json"] = work / "farm.json"
    record["seconds"]["render"] = round(time.monotonic() - start, 3)
    return returned


def fetch_inputs(call, base, spec, work, cache, record):
    """Link each input from the local blob cache, downloading only what is missing."""
    blobs = cache / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    inputs = work / "inputs"
    inputs.mkdir()
    received = hits = 0
    for name, h in sorted(spec["files"].items()):
        target = blobs / digest_name(h)
        if target.is_file() and sha(target) == h:
            hits += 1
        else:
            target.unlink(missing_ok=True)
            received += pull(call, f"{base}/blobs/{h}", h, target)
        dest = inputs / relative(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.link(target, dest)
    (inputs / "job.json").write_text(json.dumps(spec))
    record["inputs"] = {"files": len(spec["files"]), "cached": hits, "bytes": received}


def workspace(args, claim):
    attempt = claim["attempt"]
    check(len(attempt) == 32 and all(c in "0123456789abcdef" for c in attempt), "invalid ID")
    return args.scratch / ("aether-attempt-" + attempt)


def rendered_before(scratch, work, spec):
    """A kept workspace from an earlier attempt of the same Blender job whose render finished."""
    for path in scratch.glob("aether-attempt-*"):
        try:
            if path != work and (path / "rendered.json").is_file():
                if load(path / "inputs/job.json") == spec:
                    return path
        except (OSError, ValueError):
            continue
    return None


def discard_unless_rendered(work):
    """Discard a failed attempt, but keep a finished Blender render for the job's next attempt.

    ponytail: only a retry on this same worker reuses it; housekeeping drops it after STALE_ATTEMPT.
    """
    if (work / "rendered.json").is_file():
        print(f"Kept {work} so a retry can upload it without rendering again", flush=True)
        return False
    return discard(work)


def discard(work):
    """Best-effort removal of a finished attempt workspace. Published outputs already left it."""
    try:
        if not stat.S_ISDIR(work.lstat().st_mode):
            return False
        shutil.rmtree(work)
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        print(f"Could not remove {work}: {exc}", flush=True)
        return False


def prune_cache(cache, limit):
    """Drop the oldest cached frames until Director's picture cache fits the byte limit."""
    pictures = cache / "director" / "pictures"
    if limit <= 0:
        return 0
    try:
        shards = list(os.scandir(pictures))
    except OSError:
        return 0
    entries, total = [], 0
    for shard in shards:
        if shard.is_symlink() or not shard.is_dir(follow_symlinks=False):
            continue
        with os.scandir(shard.path) as frames:
            for frame in frames:
                try:
                    info = frame.stat(follow_symlinks=False)
                except OSError:
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue
                entries.append((info.st_mtime_ns, info.st_size, Path(frame.path)))
                total += info.st_size
    freed = 0
    for _, size, path in sorted(entries):
        if total <= limit:
            break
        try:
            path.unlink()
        except OSError:
            continue
        total -= size
        freed += size
    return freed


def housekeeping(args, keep=None, now=None):
    """Reclaim scratch between jobs: stale attempt workspaces, then the frame cache."""
    now = time.time() if now is None else now
    removed = 0
    for path in args.scratch.glob("aether-attempt-*"):
        try:
            info = path.lstat()
            if keep and path.name == "aether-attempt-" + keep:
                continue
            if not stat.S_ISDIR(info.st_mode) or now - info.st_mtime < STALE_ATTEMPT:
                continue
            if discard(path):
                removed += 1
        except OSError:
            continue
    limit = getattr(args, "cache_limit", CACHE_LIMIT)
    freed = prune_cache(args.scratch / "aether-cache", limit)
    print(f"Housekeeping: removed {removed} workspaces and {freed} cached bytes", flush=True)
    return {"workspaces": removed, "bytes": freed}


def execute(args, claim, call, stop, log):
    """Run one attempt in a fresh workspace. Returns True only after publication."""
    attempt, spec = claim["attempt"], claim["spec"]
    work = workspace(args, claim)
    cache = args.scratch / "aether-cache"
    base = "/v1/work/" + attempt
    record = {
        "attempt": attempt,
        "job": claim["job"],
        "worker": claim["worker"],
        "seconds": {},
    }
    print(f"Attempt {attempt} of job {claim['job']} in {work}", flush=True)
    try:
        work.mkdir(mode=0o700)
        started = time.monotonic()
        fetch_inputs(call, base, spec, work, cache, record)
        if claim.get("reference"):
            ref = digest_name(claim["reference"])
            pull(call, base + "/blobs/" + ref, ref, work / "inputs/comparison.json")
        record["seconds"]["inputs"] = round(time.monotonic() - started, 3)
        returned = run_job(args, work, spec, cache, stop, record)
        (work / "attempt.json").write_text(json.dumps(record, indent=1))
        returned["attempt.json"] = work / "attempt.json"
        hashes = {name: sha(path) for name, path in returned.items()}
        sent = push(call, base, {hashes[n]: p for n, p in returned.items()})
        with (work / "render.log").open("a") as stream:
            stream.write(f"Uploaded {sent['bytes']} bytes, reused {sent['reused']} files\n")
        log.flush()
        files = {
            name: {"sha256": hashes[name], "size": path.stat().st_size}
            for name, path in returned.items()
        }
        call("POST", base + "/result", data={"files": files})
    except Cancelled:
        print(f"Stopped attempt {attempt}. The coordinator withdrew it.", flush=True)
        discard_unless_rendered(work)
        return False
    except Refused as exc:
        # A fenced attempt cannot report or publish. The coordinator already decided.
        print(exc, flush=True)
        if exc.status == 409:
            discard_unless_rendered(work)
            return False
        report_failure(call, base, work, exc, False, log)
        discard_unless_rendered(work)
        return False
    except (
        ValueError,
        OSError,
        RuntimeError,
        KeyError,
        subprocess.SubprocessError,
        http.client.HTTPException,
        StopIteration,
    ) as exc:
        report_failure(call, base, work, exc, not isinstance(exc, ValueError), log)
        discard_unless_rendered(work)
        return False
    # Benchmarks keep their workspace for the coordinator's verified EXR cleanup.
    if spec["operation"] not in BENCHMARKS:
        discard(work)
    print(f"Published attempt {attempt}", flush=True)
    return True


def report_failure(call, base, work, exc, retry, stream):
    error = str(exc)
    log = work / "render.log"
    if log.exists():
        with log.open("rb") as f:
            f.seek(max(0, log.stat().st_size - 1200))
            error += "\n" + f.read().decode(errors="replace")
    print(error, flush=True)
    try:
        stream.flush()
        call("POST", base + "/failure", data={"error": error[-2000:], "retry": retry})
    except (Refused, OSError, http.client.HTTPException) as again:
        print(f"Could not report the failure: {again}", flush=True)


@contextmanager
def directory(parent, name):
    """Anchor each descent to its open parent, never following cache symlinks."""
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def regular(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    stream = os.fdopen(fd, "rb")
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        stream.close()
        raise ValueError("expected regular file")
    return stream


def remove_frame(cache, row, counts):
    with directory(cache, digest_name(row["key"])) as folder:
        try:
            stream = regular(folder, "linear.exr")
        except FileNotFoundError:
            counts["missing"] += 1  # Replay after a lost acknowledgement.
            return
        with stream:
            before = os.fstat(stream.fileno())
            h = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
            current = os.stat("linear.exr", dir_fd=folder, follow_symlinks=False)
            check(
                current.st_nlink == 1
                and os.path.samestat(before, current)
                and before.st_ctime_ns == current.st_ctime_ns
                and h.hexdigest() == row["sha256"],
                "changed EXR",
            )
            os.unlink("linear.exr", dir_fd=folder)
            counts["removed"] += 1
            counts["bytes"] += before.st_size


def benchmark_chunks(report, op):
    for i, trial in enumerate(report["trials"], 1):
        if op in ("benchmark-long", "benchmark-scale"):
            mode = trial["mode"]
            allowed = (
                ("p1", "p4", "p6", "p8")
                if op == "benchmark-scale"
                else ("p1", "p2", "p4", "f1", "f2", "f3")
            )
            check(mode in allowed, "unknown mode")
            name = f"trial-{i:02d}-{mode}"
        else:
            name = f"trial-1-p{int(trial['processes'])}"
        for chunk in trial["chunks"]:
            a, b = chunk["spec"]["range"]
            yield name, f"{int(a)}-{int(b)}", chunk["rows"]


@contextmanager
def locked_cache(out, name, span):
    with ExitStack() as stack:
        root = stack.enter_context(directory(out, name))
        chunk = stack.enter_context(directory(root, span))
        cache = stack.enter_context(directory(chunk, "cache"))
        lock = stack.enter_context(regular(cache, ".lock"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield cache


def clean_benchmark(args, claim, call, stop):
    """Only the published attempt's verified scratch EXRs are disposable."""
    counts = {"removed": 0, "bytes": 0, "missing": 0, "skipped": 0}
    try:
        op = claim["operation"]
        check(op in BENCHMARKS, "not a benchmark")
        with directory(None, workspace(args, claim)) as work, directory(work, "output") as out:
            with regular(work, "attempt.json") as f:
                record = json.load(f)
                check(
                    all(record[k] == claim[k] for k in ("worker", "job", "attempt")),
                    "wrong attempt",
                )
            with regular(work, "farm.json") as f:
                check(json.load(f)["operation"] == op, "wrong operation")
            with regular(out, "comparison.json") as f:
                raw = f.read()
                check(hashlib.sha256(raw).hexdigest() == claim["cleanup"], "wrong report")
            report = json.loads(raw)
            check(report["matched_serial"] is True, "unverified benchmark")
            for name, span, rows in benchmark_chunks(report, op):
                try:
                    with locked_cache(out, name, span) as cache:
                        for row in rows:
                            if stop.is_set():
                                return False
                            try:
                                remove_frame(cache, row, counts)
                            except (OSError, ValueError):
                                counts["skipped"] += 1
                except (OSError, ValueError):
                    counts["skipped"] += len(rows)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Cleanup stopped: {exc}", flush=True)
        counts["skipped"] += 1
    print(f"Benchmark cleanup {claim['job']}: {counts}", flush=True)
    call("POST", "/v1/cleanup/" + claim["attempt"], data=counts)
    return True
