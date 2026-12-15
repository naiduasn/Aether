"""Sequential export through the shot adapters. Only the assembled film uses lossy encoding."""

from contextlib import ExitStack
from hashlib import sha256
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from . import picture_cache, preview
from .score_cache import ScoreCache
from .revision import canonical
from .sequence_clock import mix, seek


def write_json(path, data):
    with path.open("xb") as stream:
        stream.write(canonical(data) + b"\n")


def picture(layers):
    """Interpolate display RGBA channels before conversion to subsampled YUV."""
    import numpy as np

    if len(layers) == 1:
        return layers[0][0]
    (a, _), (b, w) = layers
    x, y = np.frombuffer(a, np.uint8), np.frombuffer(b, np.uint8)
    return np.rint(x * (1 - w) + y * w).astype(np.uint8).tobytes()


def mux(report, files, wav, movie):
    settings, edit = report["settings"], report["edit"]
    fps = edit["fps"]
    size = settings["width"] * settings["height"] * 4
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "rawvideo", "-pix_fmt", "rgba",
               "-s:v", f'{settings["width"]}x{settings["height"]}', "-r", str(fps), "-i", "pipe:0",
               "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "320k",
               "-c:v", "libx264", "-vf",
               "scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p",
               "-color_primaries", "bt709", "-colorspace", "bt709", "-color_trc", "bt709",
               "-preset", "fast", "-crf", "15", "-g", str(2 * fps), "-movflags", "+faststart",
               "-map_metadata", "-1", str(movie)]
    checksum = sha256()
    frames = []
    with ExitStack() as stack:
        streams = {key: stack.enter_context(path.open("rb")) for key, (path, _) in files.items()}
        with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
            with encoder.stdin:
                for frame in range(*report["frames"]):
                    layers = []
                    for key, source, w in seek(edit, frame):
                        stream = streams[key]
                        if stream.tell() != (source - files[key][1]) * size:
                            raise ValueError(f"{key}: source frame mismatch")
                        pixels = stream.read(size)
                        if len(pixels) != size:
                            raise ValueError(f"{key}: incomplete frame")
                        layers.append((pixels, w))
                    data = picture(layers)
                    frames.append(sha256(data).hexdigest())
                    checksum.update(data)
                    encoder.stdin.write(data)
            if encoder.wait():
                raise subprocess.CalledProcessError(encoder.returncode, command)
    return checksum.hexdigest(), frames


def export(shots, report, out, library, instruments, start, cache=None, backend=None):
    from resonance import pcm_sha256, write

    settings, edit = report["settings"], report["edit"]
    first, end = report["frames"]
    lo, hi = report["samples_range"]
    fps, rate = edit["fps"], edit["rate"]
    width, height = settings["width"], settings["height"]
    timing = {"compose": monotonic() - start, "shots": {}}
    bank = ScoreCache(cache, scratch=out)
    scores, sources, scenes = {}, {}, {}
    # Validate and score every source before starting the renderer.
    for index, (key, shot) in enumerate(shots.items()):
        t = monotonic()
        folder = out / f"shot-{index:04d}"
        folder.mkdir()
        result = shot["result"]
        name, text = preview.scene_source(result)
        scene = scenes[key] = folder / name
        scene.write_text(text, encoding="utf-8")
        write_json(folder / "schedule.json", result["schedule"])
        write_json(folder / "plan.json", {k: result[k] for k in ("lock", "sound", "controls")})
        seconds = shot["project"]["duration_s"]
        score, stems, status = bank.materialize(result["sound"], seconds, rate, instruments, folder)
        if len(score) != round(seconds * rate):
            raise ValueError(f"{key}: wrong score length")
        scores[key] = score
        sources[key] = dict(shot_sha256=report["shots"][key]["sha256"],
                            onsets=stems["onsets"], **stems["pcm"])
        timing["shots"][key] = dict(score=monotonic() - t, score_cache=status)
    t = monotonic()
    wav, movie = out / "range.wav", out / "film.mp4"
    write(wav, mix(edit, scores)[lo:hi], rate)
    pcm, count = pcm_sha256(wav)
    if count != hi - lo:
        raise ValueError("incorrect assembled sample count")
    timing["audio_assembly"] = monotonic() - t
    t = monotonic()
    checked = set()
    metal = [scene for scene in scenes.values() if scene.suffix == ".metal"]
    for scene in metal:
        code = preview.sha(scene)
        if code not in checked:
            preview.metal_check(scene)
            checked.add(code)
    engine = preview.build() if metal else None  # cartoon pictures need no Metal build
    if len(metal) < len(scenes):  # check the cartoon backend before any frame renders
        from . import cartoon_backend
        cartoon = cartoon_backend.identity(backend or cartoon_backend.DEFAULT)
    elif backend is not None:
        raise ValueError("--backend applies to cartoon shots")
    timing["metal_and_build"] = monotonic() - t
    with TemporaryDirectory(dir=out) as tmp:
        files = {}
        for i, clip in enumerate(edit["clips"]):
            key = clip["id"]
            a, b = max(first, clip["start"]), min(end, clip["stop"])
            if a >= b:
                continue
            t = monotonic()
            offset = clip["first"] - clip["start"]
            raw = Path(tmp) / f"{i}.rgba"
            reused = picture_cache.render(cache, scenes[key], settings, fps, a + offset, b + offset, raw,
                                          **({"backend": backend} if backend else {}))
            timing["shots"][key]["reused_frames"] = reused
            files[key] = raw, a + offset
            sources[key].update(frames=[a + offset, b + offset], rgba_sha256=preview.sha(raw))
            timing["shots"][key]["render_and_hash"] = monotonic() - t
        t = monotonic()
        picture_hash, hashes = mux(report, files, wav, movie)
        write_json(out / "frames.json", hashes)
        timing["assemble_and_mux"] = monotonic() - t
    t = monotonic()
    check = preview.decoded(movie, wav, end - first, fps, width, height, rate)
    timing.update(verify=monotonic() - t, total=monotonic() - start)
    write_json(out / "timing.json", timing)
    if check["failures"]:
        raise ValueError(str(check["failures"]))
    extra = {}
    if len(metal) < len(scenes):
        extra["cartoon"] = cartoon
        if backend not in (None, "synthetic"):  # synthetic receipts stay byte-identical to F0
            extra["cartoon_backend"] = backend
    return dict(extra, plan=report, frames_sha256=preview.sha(out / "frames.json"), sources=sources, decoded=check, rgba_sha256=picture_hash,
                range_pcm_sha256=pcm, samples=count, mp4_sha256=preview.sha(movie),
                engine=dict(head=preview.git(preview.ROOT, "rev-parse", "HEAD"), build_sha256=engine,
                            shaders={k: preview.sha(preview.ROOT / "engine" / k)
                                     for k in ("base.metal", "sample.metal", "finish.metal")}),
                library_commit=preview.git(library, "rev-parse", "HEAD"),
                ffmpeg=subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[0])
