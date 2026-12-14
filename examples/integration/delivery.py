"""Export a short, consecutive Last Drop cut from a read-only Core cache."""

import argparse
import json
import os
import subprocess
import tempfile
import wave
from fractions import Fraction
from pathlib import Path
from time import monotonic

import numpy as np

from director.sync import read
from director.timeline import resolve
from director.verify import equal
from engine import core, linear

from .inspect_linear import H, W, decode
from .production import CAMERA, camera, pose
from .run import PIN, SOURCE, ranges

MASTER = "3ccce360f387c6d8354f83b00436ddeea571105bbd86e1c971f650cc05077007"
FF = ["ffmpeg", "-v", "error", "-xerror", "-nostdin"]
WORDS = W * H * 3 // 2


def soundtrack(path, cut, first, stop):
    rate = cut["sample_rate_hz"]
    step = rate / Fraction(*cut["fps"])
    start, end = round(first * step), round(stop * step)
    with wave.open(str(path)) as wav:
        equal(
            "master format",
            (2, 3, rate, cut["samples_per_channel"], "NONE"),
            wav.getparams()[:5],
        )
        pcm = wav.readframes(wav.getnframes())
    equal("master PCM", MASTER, core.digest(pcm))
    return pcm[start * 6 : end * 6], [start, end]


def frames(cache, log, cut, first, stop):
    plan = ranges(cut)
    data = camera()
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    selected = [r for r in rows if first <= r["frame"] < stop and r["witness"] is False]
    equal("schedule", list(range(first, stop)), [r["frame"] for r in selected])
    shared, shaders = None, {}
    for row in selected:
        f = row["frame"]
        part = next(name for name, (a, b, _) in plan.items() if a <= f < b)
        folder = cache / row["key"]
        record = folder / "frame.json"
        key = json.loads(record.read_bytes())["key"]
        equal("key", row["key"], core.digest(core.encode(key)))
        for field, value in {
            "frame": f,
            "part": part,
            "width": W,
            "height": H,
            "fps": cut["fps"],
            "picture": cut["input_sha256"]["aether"],
            "channels": list(linear.RGB),
            "pose": core.digest(pose(data, f)),
        }.items():
            equal(field, value, key[field])
        equal("shader", shaders.setdefault(part, key["shader"]), key["shader"])
        settings = {
            k: v for k, v in key.items() if k not in ("frame", "part", "shader", "pose")
        }
        if shared is None:
            shared = settings
        equal("settings", shared, settings)
        path = folder / "linear.exr"
        saved = core.cached(path, record, key, W, H)
        if saved is None:
            raise ValueError(f"invalid Core frame {f}")
        for provenance in (saved["created"], row["provenance"]):
            equal(
                "origin",
                (PIN, CAMERA, part),
                tuple(provenance[k] for k in ("revision", "camera", "part")),
            )
        yield decode(path, row), data["camera_knots"][2 * f + 1]["exposure"]


def grade(rgb, exposure):
    # Same balance, vignette and film curve as the linear probe, before transfer.
    y, x = np.ogrid[:H, :W]
    r2 = ((x + 0.5 - W / 2) ** 2 + (y + 0.5 - H / 2) ** 2) / W**2
    c = rgb * np.array([0.91, 1, 1.14], np.float32) * exposure
    c *= (0.87 - 0.65 * r2).astype(np.float32)[:, :, None]
    return np.clip(c * (2.51 * c + 0.03) / (c * (2.43 * c + 0.59) + 0.14), 0, 1)


def yuv(rgb):
    # BT.709 OETF, non-constant luminance matrix, centered 2x2 box chroma.
    r, g, b = np.where(rgb < 0.018, 4.5 * rgb, 1.099 * rgb**0.45 - 0.099).transpose(
        2, 0, 1
    )
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b

    def chroma(diff, weight):
        return 512 + (448 / (1 - weight)) * diff.reshape(H // 2, 2, W // 2, 2).mean(
            (1, 3)
        )

    return np.rint(
        np.concatenate(
            [
                p.ravel()
                for p in (64 + 876 * y, chroma(b - y, 0.0722), chroma(r - y, 0.2126))
            ]
        )
    ).astype("<u2")


DEFAULT_CRF = 10
CRF_CHOICES = (10, 8)


def add_crf(parser):
    parser.add_argument(
        "--crf",
        type=int,
        choices=CRF_CHOICES,
        default=DEFAULT_CRF,
        help="x265 quality (default 10, use 8 for higher fidelity and larger files)",
    )


def encode(raw, movie, fps, *, crf=DEFAULT_CRF):
    if type(crf) is not int or crf not in CRF_CHOICES:
        raise ValueError(f"expected integer CRF in {CRF_CHOICES}")
    # Label the raw input too. Output tags alone can trigger a second matrix conversion.
    color = [
        "-color_range",
        "tv",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-chroma_sample_location",
        "center",
    ]
    subprocess.run(
        FF
        + [
            "-f",
            "rawvideo",
            "-pix_fmt",
            "yuv420p10le",
            "-s",
            f"{W}x{H}",
            *color,
            "-r",
            str(fps),
            "-i",
            raw,
            "-c:v",
            "libx265",
            "-preset",
            "fast",
            "-crf",
            str(crf),
            "-x265-params",
            "log-level=error:pools=4:chromaloc=1:colorprim=bt709:transfer=bt709:colormatrix=bt709:range=limited",
            "-tag:v",
            "hvc1",
            *color,
            movie,
        ],
        check=True,
    )


def mux(video, pcm, movie):
    subprocess.run(
        FF
        + [
            "-i",
            video,
            "-f",
            "s24le",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-i",
            "pipe:0",
            "-c:v",
            "copy",
            "-tag:v",
            "hvc1",
            "-c:a",
            "alac",
            "-movflags",
            "+faststart",
            movie,
        ],
        input=pcm,
        check=True,
    )


def check_geometry(label, metadata):
    # A fractional rotation can round to zero in FFprobe's rotation field.
    # The production encoder writes no display matrix and can omit SAR.
    if any(
        side.get("side_data_type") == "Display Matrix"
        for side in metadata.get("side_data_list", [])
    ):
        raise ValueError(f"{label}: unexpected display matrix")
    equal(label + " pixel aspect", "1:1", metadata.get("sample_aspect_ratio", "1:1"))


def probe(movie, count, fps, samples, *, first=0, rate_hz=48000):
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_frames",
                "-of",
                "json",
                movie,
            ]
        )
    )
    equal("stream count", 2, len(info["streams"]))
    video, audio = info["streams"]
    check_geometry("video", video)
    for stream, expected, length, rate in (
        (
            video,
            {
                "codec_name": "hevc",
                "profile": "Main 10",
                "codec_tag_string": "hvc1",
                "width": W,
                "height": H,
                "pix_fmt": "yuv420p10le",
                "color_range": "tv",
                "color_space": "bt709",
                "color_transfer": "bt709",
                "color_primaries": "bt709",
                "chroma_location": "center",
            },
            count,
            fps,
        ),
        (
            audio,
            {
                "codec_name": "alac",
                "codec_tag_string": "alac",
                "sample_rate": str(rate_hz),
                "channels": 2,
                "bits_per_raw_sample": "24",
                "channel_layout": "stereo",
            },
            samples,
            Fraction(rate_hz),
        ),
    ):
        for k, value in expected.items():
            equal(k, value, stream.get(k))
        tick = Fraction(stream["time_base"]) * rate
        equal("origin", 0, stream["start_pts"])
        equal("duration", length, stream["duration_ts"] * tick)
        cursor = 0
        for frame in info["frames"]:
            if frame["stream_index"] == stream["index"]:
                if stream is video:
                    label = f"frame {first + cursor}"
                    check_geometry(label, frame)
                    size = 1
                    for field in (
                        "width",
                        "height",
                        "pix_fmt",
                        "color_range",
                        "color_space",
                        "color_transfer",
                        "color_primaries",
                        "chroma_location",
                    ):
                        equal(f"{label} {field}", expected[field], frame.get(field))
                else:
                    label = f"audio sample {cursor}"
                    size = core.integer(frame["nb_samples"], 1)
                equal(label + " PTS", cursor, frame["pts"] * tick)
                equal(label + " duration", size, frame["duration"] * tick)
                cursor += size
        equal("decoded length", length, cursor)
    equal("fps", fps, Fraction(video["avg_frame_rate"]))


def pixels(movie):
    with subprocess.Popen(
        FF
        + [
            "-i",
            movie,
            "-an",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "yuv420p10le",
            "-",
        ],
        stdout=subprocess.PIPE,
    ) as proc:
        with proc.stdout as stream:
            try:
                while buf := stream.read(WORDS * 2):
                    yield np.frombuffer(buf, "<u2").reshape(WORDS)
            except GeneratorExit:
                # A downstream comparison failed. Stop our decoder before closing the pipe.
                proc.kill()
                raise
        equal("decode", 0, proc.wait())


def plane_errors(a, b):
    diff = np.abs(a.astype(np.int32) - b)
    return [float(d.mean()) for d in np.split(diff, [W * H, W * H * 5 // 4])]


def verify(movie, raw, fps, pcm):
    source = np.memmap(raw, dtype="<u2", mode="r").reshape(-1, WORDS)
    probe(movie, len(source), fps, len(pcm) // 6)
    decoded = subprocess.check_output(FF + ["-i", movie, "-vn", "-f", "s24le", "-"])
    equal("decoded PCM", core.digest(pcm), core.digest(decoded))
    errors, levels = [], []
    for a, b in zip(source, pixels(movie), strict=True):
        errors.append(plane_errors(a, b))
        levels.append([int(b[: W * H].min()), int(b[: W * H].max())])
    if np.max(errors) > 3:
        raise ValueError(f"decoded plane error {np.max(errors)} exceeds 3 codes")
    return {
        "max_plane_mae": np.max(errors, axis=0).tolist(),
        "luma": [min(x for x, y in levels), max(y for x, y in levels)],
        "pcm": core.digest(decoded),
    }


def export(cache, log, master, first, stop, output, *, crf=DEFAULT_CRF):
    cut = resolve(read(SOURCE), source=SOURCE.name)
    equal("revision", PIN, cut["revision"])
    core.integer(first, 0, cut["frames"] - 1)
    core.integer(stop, first + 1, cut["frames"])
    fps = Fraction(*cut["fps"])
    pcm, interval = soundtrack(master, cut, first, stop)
    times = {"audit": 0, "grade": 0}
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        raw, video, movie = (
            Path(tmp) / name for name in ("source.yuv", "silent.mp4", "cut.mp4")
        )
        with raw.open("wb") as file:
            t = monotonic()
            for rgb, exposure in frames(cache, log, cut, first, stop):
                now = monotonic()
                times["audit"] += now - t
                yuv(grade(rgb, exposure)).tofile(file)
                t = monotonic()
                times["grade"] += t - now
        encode(raw, video, fps, crf=crf)
        now = monotonic()
        times["encode"] = now - t
        mux(video, pcm, movie)
        t = monotonic()
        times["mux"] = t - now
        result = verify(movie, raw, fps, pcm)
        times["verify"] = monotonic() - t
        os.link(movie, output)  # Atomic, never replace an existing name.
    return dict(
        frames=[first, stop], samples=interval, crf=crf, seconds=times, **result
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_crf(parser)
    for name in ("cache", "log", "master", "first", "stop", "output"):
        parser.add_argument(name, type=int if name in ("first", "stop") else Path)
    print(json.dumps(export(**vars(parser.parse_args())), indent=2))
