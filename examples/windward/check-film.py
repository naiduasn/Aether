"""Audit encoded video PTS, frame cadence, and content. No image assets are produced by this script."""

from pathlib import Path
import json
import sys
import subprocess as sp
from statistics import median
from array import array


def get(*args):
    return sp.check_output(args)


if len(sys.argv) < 2:
    sys.exit("Pass one or more scored Windward MP4 files.")

for film in sys.argv[1:]:
    print(film, flush=True)
    info = json.loads(
        get(
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            film,
        )
    )
    v, a = info["streams"]
    for stream in (v, a):
        print(
            {
                k: stream.get(k)
                for k in [
                    "codec_name",
                    "width",
                    "height",
                    "channels",
                    "sample_rate",
                    "duration",
                    "start_time",
                    "nb_frames",
                    "avg_frame_rate",
                    "color_space",
                ]
                if k in stream
            }
        )
    assert v["avg_frame_rate"] == "24/1" and int(v["nb_frames"]) == 864
    assert a["channels"] == 2 and int(a["sample_rate"]) == 48000
    assert all(abs(float(s["duration"]) - 36) < 0.002 for s in [v, a])
    assert float(v["start_time"]) == float(a["start_time"]) == 0
    print("MB", round(Path(film).stat().st_size / 1e6, 2))
    pts = json.loads(
        get(
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v",
            "-show_entries",
            "packet=pts_time",
            "-of",
            "json",
            film,
        )
    )
    pts = sorted(float(p["pts_time"]) for p in pts["packets"])
    assert len(pts) == 864 and all(
        abs(t - i / 24) < 0.000001 for i, t in enumerate(pts)
    )
    f = get(
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-i",
        film,
        "-map",
        "0:v",
        "-vf",
        "scale=192:80:flags=area",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "gray",
        "-",
    )
    size = 192 * 80
    assert len(f) == 864 * size
    frames = [f[i : i + size] for i in range(0, len(f), size)]
    luma = [sum(a) / size for a in frames]
    motion = [
        (sum(abs(x - y) for x, y in zip(a, b)) / size, i + 1)
        for i, (a, b) in enumerate(zip(frames, frames[1:]))
    ]
    print(
        "mean luma range",
        round(min(luma), 2),
        round(max(luma), 2),
        "median motion",
        round(median(m[0] for m in motion), 2),
    )
    print(
        "largest frame differences",
        [(round(m, 2), i) for m, i in sorted(motion, reverse=True)[:12]],
    )
    print("smallest difference", min(motion))
    assert min(motion)[0] > 0 and min(luma) > 4
    audio = array(
        "h",
        get(
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-i",
            film,
            "-map",
            "0:a",
            "-ac",
            "1",
            "-ar",
            "12000",
            "-f",
            "s16le",
            "-",
        ),
    )
    ref = array(
        "h",
        get(
            "ffmpeg",
            "-v",
            "error",
            "-i",
            Path(__file__).resolve().parent / "music/score.wav",
            "-ac",
            "1",
            "-ar",
            "12000",
            "-f",
            "s16le",
            "-",
        ),
    )
    corr = (
        sum(a * b for a, b in zip(audio, ref))
        / (sum(a * a for a in audio) * sum(a * a for a in ref)) ** 0.5
    )
    print("zero lag audio correlation", round(corr, 6))
    assert corr > 0.985
    print("passed", flush=True)
