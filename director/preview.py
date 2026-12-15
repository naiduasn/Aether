"""Local scored preview of an editable project: validate, render with Metal, score with Resonance, mux, check.

    python -m director.preview LIBRARY PROJECT.json OUT --lock            pin the installed library, then stop
    python -m director.preview LIBRARY PROJECT.json OUT --check           validate and compose only
    python -m director.preview LIBRARY PROJECT.json OUT --instruments DIR [--frames 72:144] [--expect RECEIPT]

LIBRARY is an installed Aether Library (its tools/aetherlib.py composes). Every project, legacy or connected,
goes through director.connected.prepare. An opt-in cartoon project ("cartoon": 1) instead resolves against a
cartoon Library folder through director.cartoon. See director/preview.md and director/cartoon.md.
"""

import argparse
from fractions import Fraction
from hashlib import sha256
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
import wave

from .revision import canonical, digest
from .timeline import unique_object, positive

ROOT = Path(__file__).resolve().parents[1]
SAMPLES_JSON = ROOT / "examples/windward/music/samples.json"
SOURCES = [ROOT / "engine/preview.cpp", ROOT / "engine/aether.mm", ROOT / "engine/aether.hpp"]
FLAGS = ["-O3", "-std=c++17", "-Iengine", "-Wall", "-Wextra", "-fobjc-arc"]
BINARY = ROOT / "build/preview"
STEMS = ("effects", "music", "ambience")
DIALOGUE = "dialogue"  # only cartoon plans carry speech; legacy scores keep exactly the three stems above
AMBIENCE = {"wind", "rain", "flow"}  # beds; every other Foley generator is a discrete effect


def sha(path):
    checksum = sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def _constant(name):
    raise ValueError(f"non-finite number {name}")


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        _constant(text)
    return value


def _parse_project(raw):
    project = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                         parse_constant=_constant, parse_float=_finite_float)
    if not isinstance(project, dict):
        raise ValueError("a project must be a JSON object")
    return project


def load_project(path):
    """Read a JSON object, rejecting duplicate keys and non-finite numbers."""
    return _parse_project(Path(path).read_bytes())


def library(root):
    """The installed library's own aetherlib, loaded fresh from root/tools without writing bytecode there."""
    path = Path(root) / "tools/aetherlib.py"
    if not path.is_file():
        raise ValueError(f"{root} is not an installed Aether Library (no tools/aetherlib.py)")
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("aetherlib", path)
    lib = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.resolve().parent))
    try:
        spec.loader.exec_module(lib)
    finally:
        sys.path.pop(0)
    return lib


def prepare(root, project, width, pinned=True, verify_seeks=False, *, aspect=(160, 67), samples=2, shutter=None):
    """Check the package and compose through Director. Returns the package, compose result and warnings."""
    from . import connected

    if "cartoon" in project:
        from . import cartoon
        if verify_seeks:
            raise ValueError("--seeks applies to connected projects; cartoon frames are evaluated directly")
        return None, cartoon.prepare(root, project, width, frame_height(width, aspect), pinned), []
    lib = library(root)
    pkg = lib.check_package(Path(root), project.get("extensions", []))
    kw = {} if pinned else {"pinned": False}
    if verify_seeks:
        if "connected" not in project:
            raise ValueError("--seeks requires a connected project")
        kw["verify_seeks"] = True
    if "camera" in project.get("connected", {}):
        kw.update(height=frame_height(width, aspect), samples=samples, shutter=.48 if shutter is None else shutter)
    result = connected.prepare(project, lib, pkg, width, **kw)
    missing = {"metal", "sound", "controls", "lock", "schedule"} - set(result)
    if missing:
        raise ValueError(f"prepare returned no {sorted(missing)}")
    if not result["metal"]:
        raise ValueError(f"{project.get('title')} has no visual instances")
    if sha(ROOT / "engine/base.metal") != pkg.manifest["engine"]["base_metal_sha256"]:
        raise ValueError("engine/base.metal differs from the package's base_metal_sha256; use the matching engine")
    warnings = []
    head = git(ROOT, "rev-parse", "HEAD")
    pin = project.get("engine", {}).get("commit")
    if pin and head and head != pin:
        warnings.append(f"Aether HEAD {head} differs from the project's engine commit {pin}")
    return pkg, result, warnings


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def lock(root, path, width, aspect="160:67"):
    """Write the installed library's lock into the project, keeping every other field. Returns the digest."""
    project = load_project(path)
    # Legacy locks keep their default preflight and never parse --aspect.
    kw = {"aspect": tuple(map(int, aspect.split(":")))} if "cartoon" in project else {}
    _, result, _ = prepare(root, project, width, pinned=False, **kw)
    project["library"] = result["lock"]
    tmp = Path(path).with_suffix(".lock-tmp")
    tmp.write_text(json.dumps(project, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return result["lock"]["digest"]


def scene_source(result):
    """File name and text of the prepared picture its shot adapter renders: Metal source or a cartoon picture."""
    if "picture" in result:
        return "picture.json", canonical(result["picture"]).decode()
    return "scene.metal", result["metal"]


def stem_of(event):
    if event["call"] == "director.clip":
        return DIALOGUE
    stem = event.get("stem")
    if stem is None:
        if event["call"] == "resonance.sampler" or event["call"].startswith("resonance.tune."):
            stem = "music"
        else:
            stem = "ambience" if event["call"].rsplit(".", 1)[1] in AMBIENCE else "effects"
    if stem not in STEMS:
        raise ValueError(f"{event['instance']}: unknown stem {stem!r}")
    return stem


def frame_range(text, frames, fps, rate):
    """[first, end) from 'A:B', inside the film and on whole audio samples."""
    first, end = (0, frames) if text is None else map(int, text.split(":"))
    if not 0 <= first < end <= frames:
        raise ValueError(f"frames must lie in [0, {frames}]")
    if first * rate % fps or end * rate % fps:
        raise ValueError(f"frame boundaries must fall on whole samples at {rate} Hz and {fps} fps")
    return first, end


def in_range(schedule, first, end, fps, rate):
    """Scheduled events inside the range, with their positions relative to its first frame and sample."""
    offset = first * rate // fps
    return {k: dict(e, range_frame=e["frame"] - first, range_sample=e["cue_sample"] - offset)
            for k, e in sorted(schedule.get("events", {}).items()) if "frame" in e and first <= e["frame"] < end}


def verified_bank(plan, instruments):
    """Check the pinned manifest and every selected sample, even on a score hit."""
    from resonance import Bank

    bank = manifest = None
    verified = set()
    for ev in plan:
        if ev["call"] != "resonance.sampler":
            continue
        if manifest is None:
            manifest = SAMPLES_JSON.read_bytes()
            manifest_sha = sha256(manifest).hexdigest()
        if ev["samples_sha256"] != manifest_sha:
            raise ValueError(f"{ev['instance']}: samples.json does not match the component's pinned manifest")
        if bank is None:
            if not instruments:
                raise ValueError("--instruments is required for sampled music")
            files = sorted(json.loads(manifest)["files"], key=lambda e: Path(e["path"]).name)
            pins = {Path(e["path"]).stem: e["sha256"] for e in files if "key" in e}
            bank = Bank(instruments, sample_sha256=pins)
            for e in files:
                if "key" in e:  # unpitched percussion has none
                    bank.keys.setdefault(e["key"], {})[e["pitch"]] = Path(e["path"]).stem
        for note in ev["notes"]:
            pitches = bank.keys[ev["instrument"]]
            name = pitches[min(pitches, key=lambda p: abs(note["pitch"] - p))]
            if name not in verified:
                if sha(Path(instruments) / f"{name}.wav") != pins[name]:
                    raise ValueError(f"{name}.wav does not match samples.json; run the Windward fetch")
                verified.add(name)
    return bank


def verified_clips(plan, rate):
    """Each dialogue event's samples from the exact bytes prepare verified in this process. Checked on every
    score and on every cache lookup, so a cached dialogue stem is never reused for unverified audio."""
    import numpy as np
    from .cartoon import CLIPS

    clips = {}
    for ev in plan:
        if ev["call"] != "director.clip":
            continue
        data = CLIPS.get(ev["sha256"])
        if data is None or sha256(data).hexdigest() != ev["sha256"]:
            raise ValueError(f"{ev['instance']}: dialogue clip {ev['clip']} was not verified by prepare")
        with wave.open(io.BytesIO(data)) as w:
            if w.getframerate() != rate or w.getsampwidth() != 2 or w.getnframes() != ev["samples"]:
                raise ValueError(f"{ev['instance']}: clip format differs from its plan")
            clips[ev["instance"]] = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, w.getnchannels()) / 32768
    return clips


def score(plan, seconds, rate, instruments, folder):
    """Mix each stem separately, export the pre-master stems, master their sum. Returns (master, stem report)."""
    import numpy as np
    from resonance import At, Mixer, foley, master, stream, tune
    from resonance.studio import export

    names = STEMS + ((DIALOGUE,) if any(stem_of(ev) == DIALOGUE for ev in plan) else ())
    mixers = {name: Mixer(seconds, rate) for name in names}
    bank = verified_bank(plan, instruments)
    clips = verified_clips(plan, rate)
    onsets = []

    def observe(bus, start, pair, send):
        hits = np.flatnonzero(np.max(np.abs(pair), axis=1) >= 1e-4)
        onsets.append(dict(instance=ev["instance"], scheduled_sample=start,
                           onset_sample=start + int(hits[0]) if hits.size else None,
                           contribution_sha256=sha256(pair.astype("<f4").tobytes()).hexdigest()))

    for ev in plan:
        mixer = mixers[stem_of(ev)]
        mixer.tap = observe
        pan = ev.get("pan", 0)
        gain = 10 ** (ev["gain_db"] / 20)
        if ev["call"].startswith(("resonance.foley.", "resonance.tune.")):
            span = ev["end_sample"] - ev["start_sample"]
            if span <= 0:
                raise ValueError(f"{ev['instance']}: empty or reversed Foley span")
            module = tune if ev["call"].startswith("resonance.tune.") else foley
            x = getattr(module, ev["call"].rsplit(".", 1)[1])(stream(ev["seed"], ev["instance"], "foley"), rate=rate, **ev["args"])
            # A fixed-duration generator can outlast the scheduled window. Fade inside it.
            x = x[:span]
            ramp = np.ones(len(x))
            fi, fo = min(ev["fade_in_samples"], len(x)), min(ev["fade_out_samples"], len(x))
            ramp[:fi] *= np.linspace(0, 1, fi)
            ramp[len(x) - fo:] *= np.linspace(1, 0, fo)
            mixer.add(At(ev["start_sample"]), x, gain * ramp, pan=pan, send=0)
        elif ev["call"] == "director.clip":
            mixer.add(At(ev["start_sample"]), clips[ev["instance"]], gain, pan=pan, send=0)
        elif ev["call"] == "resonance.sampler":
            for note in ev["notes"]:
                sample, ratio = bank.nearest(ev["instrument"], note["pitch"])
                d = note["length_samples"] / rate
                mixer.play(sample, At(note["start_sample"]), ratio, d, note["velocity"] * gain, pan, 0.01, min(0.3, d / 2), 0, None)
        else:
            raise ValueError(f"unknown sound call {ev['call']}")
    stems = {name: m.dry for name, m in mixers.items()}
    bus = sum(stems.values())
    report = export(folder, stems, bus, rate)
    if not report["passed"]:
        raise ValueError(f"stems do not sum to the bus: {report['float32_max_abs_error']}")
    if len(onsets) != sum(len(ev.get("notes", [None])) for ev in plan):
        raise ValueError("missing scheduled sound contribution")
    return (master(bus, rate) if np.any(bus) else bus), dict(report, onsets=onsets)


def build():
    """Compile engine/preview.cpp once per source and flag digest. Returns that digest."""
    key = digest({"flags": FLAGS, "sources": {p.name: sha(p) for p in SOURCES}})
    stamp = BINARY.with_suffix(".sources")
    if not (BINARY.exists() and stamp.exists() and stamp.read_text() == key):
        BINARY.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["clang++", *FLAGS, "engine/aether.mm", "engine/preview.cpp", "-framework", "Metal",
                        "-framework", "Foundation", "-o", str(BINARY)], cwd=ROOT, check=True)
        stamp.write_text(key)
    return key


def metal_check(scene):
    """Compile the composed scene against base.metal before any frame is rendered."""
    src = b"\n".join(p.read_bytes() for p in (
        ROOT / "engine/base.metal", scene, ROOT / "engine/sample.metal", ROOT / "engine/finish.metal"))
    subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-std=metal3.0", "-Werror", "-Wno-unused-const-variable",
                    "-x", "metal", "-c", "-", "-o", "/dev/null"], input=src, check=True)


def frame_height(width, aspect):
    # Match the renderer's nearest even height, rounding positive half ties up.
    aw, ah = aspect
    return 2 * ((width * ah + aw) // (2 * aw))


def encoder_command(width, height, fps, ffmpeg_out):
    return ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo",
            "-pix_fmt", "rgba", "-s:v", f"{width}x{height}", "-r", str(fps),
            "-i", "pipe:0", *ffmpeg_out]


def render(scene, aspect, fps, width, first, end, samples, shutter, ffmpeg_out, backend=None):
    height = frame_height(width, aspect)
    if scene.suffix == ".json":  # a prepared cartoon picture: the selected adapter, in a fresh process
        from . import cartoon_backend
        renderer = cartoon_backend.command(backend or cartoon_backend.DEFAULT, scene.resolve(), width, height, first, end)
    else:
        args = [*aspect, fps, width, first, end, samples, "-", shutter]
        renderer = [BINARY, scene.resolve(), *(str(n) for n in args if n is not None)]
    encoder = encoder_command(width, height, fps, ffmpeg_out)
    # Close our copy of the pipe even when the encoder fails to start.
    with subprocess.Popen(renderer, cwd=ROOT, stdout=subprocess.PIPE) as process:
        with process.stdout:
            subprocess.run(encoder, stdin=process.stdout, check=True)
        status = process.wait()
        if status:
            raise subprocess.CalledProcessError(status, renderer)
    return height


def decoded(mp4, wav, frames, fps, width, height, rate):
    """Decode the delivered MP4 and compare it with what was meant to be in it."""
    import numpy as np
    import soundfile as sf

    def run(*a):
        return subprocess.check_output(a)

    v, a = json.loads(run("ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(mp4)))["streams"]
    pts = [float(f["best_effort_timestamp_time"]) for f in json.loads(run(
        "ffprobe", "-v", "error", "-select_streams", "v", "-show_frames", "-show_entries",
        "frame=best_effort_timestamp_time", "-of", "json", str(mp4)))["frames"]]
    ref, sr = sf.read(wav)
    raw = np.frombuffer(run("ffmpeg", "-v", "error", "-i", str(mp4), "-f", "f32le", "-"), np.float32).reshape(-1, 2)
    n = len(ref)
    def correlation(x, y):
        if not np.any(y):
            return 1.0 if not np.any(x) else 0.0
        if np.std(x) == 0 or np.std(y) == 0:
            return 0.0
        return float(np.corrcoef(x, y)[0, 1])

    corr = [correlation(raw[:n, i], ref[:, i]) for i in (0, 1)] if len(raw) >= n else [0.0, 0.0]
    out = {"video": [v["codec_name"], v["width"], v["height"], int(v["nb_read_frames"]), v["pix_fmt"]],
           "audio": [a["codec_name"], a["channels"], int(a["sample_rate"]), len(raw)],
           "max_pts_error": max(abs(t - i / fps) for i, t in enumerate(pts)), "audio_correlation": corr}
    failures = []
    if out["video"][1:4] != [width, height, frames] or len(pts) != frames:
        failures.append(f"video {out['video']} is not {width}x{height} with {frames} frames")
    if out["max_pts_error"] > 1e-6:
        failures.append("frame timestamps drift")
    if a["channels"] != 2 or int(a["sample_rate"]) != rate or sr != rate or not n <= len(raw) < n + 1024:
        failures.append(f"audio {out['audio']} is not {n} stereo samples at {rate} Hz")
    if not all(c > 0.98 for c in corr):
        failures.append(f"decoded audio correlation {corr} with the score")
    out["failures"] = failures
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("library", type=Path, help="installed Aether Library")
    ap.add_argument("project", type=Path, help="project JSON")
    ap.add_argument("out", type=Path, help="output folder for this project's preview")
    ap.add_argument("--cache", type=Path, help="local reusable score and source frame directory")
    ap.add_argument("--instruments", type=Path, help="Windward instruments (VSCO samples from samples.json)")
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--samples", type=int, default=2, help="samples per pixel")
    ap.add_argument("--aspect", default="160:67", help="frame aspect W:H")
    ap.add_argument("--shutter", type=float, help="shutter fraction; the engine default when omitted")
    ap.add_argument("--frames", help="render only frames A:B (end exclusive), e.g. a revision loop")
    ap.add_argument("--expect", type=Path, help="a previous receipt this run must reproduce")
    ap.add_argument("--lock", action="store_true", help="pin the installed library into the project, then stop")
    ap.add_argument("--seeks", action="store_true", help="compare CPU boundary poses with shuffled seeks")
    ap.add_argument("--check", action="store_true", help="validate and compose only")
    ap.add_argument("--backend", help="cartoon picture backend: synthetic (default), godot or thorvg")
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    timing = {}

    def lap(name, start):
        timing[name] = round(time.monotonic() - start, 3)

    try:
        if a.lock:
            print(lock(a.library, a.project, a.width, a.aspect))
            return 0
        source = a.project.read_bytes()
        project = _parse_project(source)
        fps, seconds, rate = project["fps"], project["duration_s"], project.get("sample_rate", 48000)
        if not positive(fps) or not positive(rate) or type(seconds) not in (int, float) or seconds <= 0:
            raise ValueError("expected positive fps, rate and duration")
        duration = Fraction(str(seconds))
        if (duration * fps).denominator != 1 or (duration * rate).denominator != 1:
            raise ValueError("preview needs a whole number of frames and samples")
        frames = int(duration * fps)
        if frames > 10_000_001 or fps > 2**32 - 1 or rate > 2**31 - 1 or duration * rate > sys.maxsize:
            raise ValueError("preview clock exceeds the renderer or audio sample range")
        first, end = frame_range(a.frames, frames, fps, rate)
        aspect = tuple(map(int, a.aspect.split(":")))
        if len(aspect) != 2 or min(aspect) <= 0:
            raise ValueError("expected a positive aspect ratio")
        if (a.width % 2 or not 64 <= a.width <= 16384 or
                not 64 <= frame_height(a.width, aspect) <= 16384 or
                not 1 <= a.samples <= 128 or a.shutter is not None and not 0 <= a.shutter <= 1):
            raise ValueError("invalid dimensions, sample count or shutter")
        if a.backend is not None and "cartoon" not in project:
            raise ValueError("--backend applies to cartoon projects")
        # A named backend is checked even by --check. A missing one fails before any output.
        if "cartoon" in project and (a.backend is not None or not a.check):
            from . import cartoon_backend
            backend_id = cartoon_backend.identity(a.backend or cartoon_backend.DEFAULT)
        pkg, result, warnings = prepare(a.library, project, a.width, verify_seeks=a.seeks,
                                        aspect=aspect, samples=a.samples, shutter=a.shutter)
        if result["schedule"].get("frames", frames) != frames:
            raise ValueError("schedule duration disagrees with project")
        before = json.loads(a.expect.read_text()) if a.expect else None
        if a.expect and not isinstance(before, dict):
            raise ValueError("expected a receipt object")
        if (a.out / "receipt.json").exists():
            raise ValueError("use a fresh output folder to preserve the accepted take")
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    a.out.mkdir(parents=True, exist_ok=True)
    name, text = scene_source(result)
    scene = a.out / name
    scene.write_text(text)
    files = {"plan.json": {"sound": result["sound"], "controls": result["controls"], "lock": result["lock"]},
             "schedule.json": result["schedule"]}
    for name, value in files.items():
        (a.out / name).write_text(json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    for w in warnings:
        print("warning:", w, file=sys.stderr)
    for issue in result["schedule"].get("camera", {}).get("ranges", []):
        print("{severity}: {subject} {reason} frames {start}:{end}".format(**issue), file=sys.stderr)
    events = in_range(result["schedule"], first, end, fps, rate)
    print(f"{project.get('title')}: frames {first}:{end} at {fps} fps, {len(result['sound'])} sound events, "
          f"{len(events)} scheduled events in range, library {result['lock']['digest']}")
    lap("compose", t0)
    if a.check:
        return 0

    t = time.monotonic()
    if scene.suffix == ".metal":
        metal_check(scene)
        engine = build()
    else:
        engine = backend_id
    lap("metal_and_build", t)
    t = time.monotonic()
    from resonance import pcm_sha256, write

    from .score_cache import ScoreCache

    instruments = a.instruments and a.instruments.resolve()
    if a.cache is None:
        mix, stems = score(result["sound"], seconds, rate, instruments, a.out / "stems")
        write(a.out / "score.wav", mix, rate)
    else:
        mix, stems, timing["score_cache"] = ScoreCache(a.cache).materialize(
            result["sound"], seconds, rate, instruments, a.out)
    lo, hi = first * rate // fps, end * rate // fps
    wav = a.out / "range.wav"
    write(wav, mix[lo:hi], rate)
    lap("score", t)
    t = time.monotonic()
    tag = f"{a.width}px-{a.samples}spp-{first}-{end}"
    mp4 = a.out / f"{a.project.stem}-{tag}.mp4"
    encode = [
        "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0",
        "-c:a", "aac", "-b:a", "320k", "-c:v", "libx264",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p",
        "-color_primaries", "bt709", "-colorspace", "bt709", "-color_trc", "bt709",
        "-preset", "fast", "-crf", "15", "-g", str(2 * fps), "-movflags", "+faststart", "-map_metadata", "-1",
        "-metadata", f"title={project.get('title', '')}", str(mp4)]
    if a.cache is None:
        height = render(scene, aspect, fps, a.width, first, end, a.samples, a.shutter, encode,
                        **({"backend": a.backend} if a.backend else {}))
    else:
        from tempfile import TemporaryDirectory
        from . import picture_cache

        height = frame_height(a.width, aspect)
        settings = dict(width=a.width, height=height, aspect=aspect, samples=a.samples, shutter=a.shutter)
        with TemporaryDirectory(dir=a.out) as tmp:
            raw = Path(tmp) / "source.rgba"
            timing["reused_frames"] = picture_cache.render(a.cache, scene, settings, fps, first, end, raw,
                                                           **({"backend": a.backend} if a.backend else {}))
            lap("source_frames", t)
            with raw.open("rb") as stream:
                subprocess.run(encoder_command(a.width, height, fps, encode), stdin=stream, check=True)
    lap("render_and_mux", t)
    t = time.monotonic()
    check = decoded(mp4, wav, end - first, fps, a.width, height, rate)
    lap("verify", t)
    timing["total"] = round(time.monotonic() - t0, 3)

    receipt = {  # inputs, settings and outputs only: two runs of the same request write the same receipt
        "preview": 1, "project": {"name": a.project.name, "sha256": sha256(source).hexdigest()},
        "library": {"commit": git(a.library, "rev-parse", "HEAD"), "lock": result["lock"]},
        "engine": {"head": git(ROOT, "rev-parse", "HEAD"), "build_sha256": engine,
                   "shaders": {name: sha(ROOT / "engine" / name)
                               for name in ("base.metal", "sample.metal", "finish.metal")}},
        "ffmpeg": subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[0],
        "settings": {"width": a.width, "height": height, "samples": a.samples, "aspect": a.aspect, "shutter": a.shutter,
                     "fps": fps, "sample_rate": rate, "frames": [first, end], "samples_range": [lo, hi]},
        "schedule_sha256": digest(result["schedule"]), "controls_sha256": digest(result["controls"]),
        "plan_sha256": digest(result["sound"]), "scene_sha256": sha(scene), "events": events,
        "stems": {k: pcm_sha(v) for k, v in stems["files"].items()},
        "onsets": stems["onsets"], "onset_threshold": 1e-4,
        "stem_sum_max_abs_error": stems["float32_max_abs_error"],
        "score_pcm_sha256": pcm_sha256(a.out / "score.wav")[0], "range_pcm_sha256": pcm_sha256(wav)[0],
        "mp4": {"name": mp4.name, "sha256": sha(mp4)}, "decoded": check, "warnings": warnings}
    if a.backend not in (None, "synthetic"):  # synthetic receipts stay byte-identical to F0
        receipt["cartoon_backend"] = a.backend
    if "camera" in result["schedule"]:
        receipt["camera"] = result["schedule"]["camera"]
    (a.out / "timing.json").write_text(json.dumps(timing, indent=1) + "\n")
    print(mp4)
    failed = list(check["failures"])
    if a.expect:
        failed += [f"receipt {k} differs from {a.expect.name}" for k in sorted(set(before) | set(receipt))
                   if before.get(k) != receipt.get(k)]
    for f in failed:
        print("failed:", f, file=sys.stderr)
    if failed:
        return 1
    (a.out / "receipt.json").write_text(json.dumps(receipt, indent=1, sort_keys=True) + "\n")
    return 0


def pcm_sha(path):
    """SHA-256 of a float stem's samples, header excluded."""
    import soundfile as sf

    return sha256(sf.read(path, dtype="float32")[0].tobytes()).hexdigest()


if __name__ == "__main__":
    sys.exit(main())
