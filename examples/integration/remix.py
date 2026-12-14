"""Time the optional effects edit on the verified #21 picture and R1.0 files."""

import argparse
import json
import subprocess
import time
import wave
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from director.sync import read
from director.timeline import resolve
from director.verify import checksum, equal

from .assemble import overlaps
from .cache import takes
from .handoff import load_pack
from .run import HERE, PIN, SOURCE, ranges, save

PROOF = HERE / "proof"
REPORT = "9e336e60ce408b629ee195a01e34ddc9b022f4f1a00f53ab63e49d8bceb5dcf1"


def preflight(stage, cache, audio, report_sha):
    report = read(audio / "production-report.json", report_sha)
    pack = report["pack"]
    equal("revision", PIN, pack["revision"])
    equal("handoff", checksum(PROOF / "sound.json"), pack["sound.json"])
    load_pack(PROOF)
    equal("files", read(PROOF / "sound.json")["sha256"], pack["files"])
    equal(
        "master",
        report["master"]["file_sha256"],
        checksum(audio / "lastdrop-master.wav"),
    )
    # A rebuilt pack can change WAV timestamps, never the reviewed cut.
    equal(
        "original film",
        "8f6f241ab67d6ea8866794a54dc44c0e48b40e57187ffc0d9cbd3b8b7e30716f",
        checksum(audio / "lastdrop.mp4"),
    )
    for part in ("music", "effects", "ambience", "reverb"):
        name = f"lastdrop-{part}.wav"
        equal(
            name, report["stems"]["file_sha256"][name], checksum(audio / "stems" / name)
        )

    cut = resolve(read(SOURCE), source=SOURCE.name)
    equal("current timeline", PIN, cut["revision"])
    proof = read(
        PROOF / "picture.json",
        "45b9f5a76aa003a790a90172e7309df6d5c8c2d0fb523aa417fb686d3f968fcc",
    )
    equal("picture", PIN, proof["revision"])
    equal("movie", pack["files"]["flight.mp4"], proof["flight_sha256"])
    if cache is None:
        # Explicit frozen-picture audition. No local render or take is consumed.
        return {}
    records = takes(stage, cache, cut, require_hits=True)
    for name, record in records.items():
        for key in ("rgba_sha256", "trace_sha256", "frames", "handle"):
            equal(name + " " + key, proof["parts"][name][key], record[key])
    overlaps(stage, ranges(cut), records)
    return records


def packets(path):
    data = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v",
                "-show_packets",
                "-show_data_hash",
                "sha256",
                "-show_entries",
                (
                    "packet=pts,dts,duration,data_hash,flags:"
                    "stream=time_base,extradata_hash,sample_aspect_ratio,display_aspect_ratio:"
                    "stream_side_data:format_tags=comment"
                ),
                "-of",
                "json",
                path,
            ]
        )
    )
    equal("revision", PIN, data["format"]["tags"]["comment"])
    equal("frames", 1440, len(data["packets"]))
    equal("time base", "1/12288", data["streams"][0]["time_base"])
    if sorted(p["pts"] for p in data["packets"]) != list(range(0, 737280, 512)) or any(
        p["duration"] != 512 for p in data["packets"]
    ):
        raise ValueError("unexpected video cadence")
    return data


def decode(path):
    data = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", path]
        )
    )
    video, audio = data["streams"]
    equal("video", "h264", video["codec_name"])
    equal(
        "audio",
        ["aac", 2, "48000", "1/48000", 0, 2880000],
        [
            audio[k]
            for k in (
                "codec_name",
                "channels",
                "sample_rate",
                "time_base",
                "start_pts",
                "duration_ts",
            )
        ],
    )
    return samples_from(path)


def samples_from(path):
    buf = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-i",
            path,
            "-map",
            "0:a:0",
            "-f",
            "f32le",
            "-",
        ]
    )
    samples = np.frombuffer(buf, "<f4").reshape(-1, 2)
    equal("audio samples", (2880000, 2), samples.shape)
    if not np.isfinite(samples).all():
        raise ValueError("nonfinite samples")
    return samples


def check_mix(master, decoded):
    """Limit AAC residual per channel in each quarter second of this preview."""

    def rms(x):
        blocks = x.reshape(-1, 12000, 2)
        return np.sqrt(np.mean(blocks * blocks, axis=1))

    error = rms(decoded - master) / np.maximum(rms(master), 0.001)
    if np.any(error > 0.25):
        block, channel = np.unravel_index(np.argmax(error), error.shape)
        raise ValueError(
            f"edited audio mismatch at sample {block * 12000}, channel {channel}"
        )
    return float(error.max())


def review(audio):
    movie = audio / "lastdrop-remix.mp4"
    original = audio / "lastdrop.mp4"
    with wave.open(str(audio / "lastdrop-remix.wav")) as wav:
        equal("master clock", (2, 3, 48000, 2880000), wav.getparams()[:4])
        pcm = wav.readframes(2880000)
        equal("PCM payload bytes", 2880000 * 6, len(pcm))
        if any(pcm[2600000 * 6 : 2648000 * 6]):
            raise ValueError("nonzero PCM hush")
    source = packets(PROOF / "flight.mp4")
    for path in (original, movie):
        if packets(path) != source:
            raise ValueError("picture packets changed")
    a, b = decode(original), decode(movie)
    if not np.array_equal(b, samples_from(audio / "lastdrop-remix.m4a")):
        raise ValueError("movie differs from the edited AAC")
    error = check_mix(samples_from(audio / "lastdrop-remix.wav"), b)
    if np.array_equal(a, b):
        raise ValueError("unchanged audio")
    hush = b[2600000:2648000]
    if np.any(hush[2048:-2048]):
        raise ValueError("hush interior")

    def rms(x):
        return float(np.sqrt(np.mean(x * x)))

    windows = {}
    for frame in (263, 996, 1324):
        span = slice(frame * 2000, (frame + 1) * 2000)
        windows[frame] = [rms(a[span]), rms(b[span]), rms(b[span] - a[span])]
    if min(windows[k][2] for k in (263, 996)) <= 0:
        raise ValueError("missing effects edit")
    return {
        "movie_sha256": checksum(movie),
        "max_block_error_ratio": error,
        "pcm_sha256": sha256(pcm).hexdigest(),
        "frame_rms_before_after_difference": windows,
        "hush_peak": float(np.max(np.abs(hush))),
        "hush_nonzero": int(np.any(hush, axis=1).sum()),
    }


if __name__ == "__main__":
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--cache",
        type=Path,
        help="also verify the current renderer and all local raw takes",
    )
    mode.add_argument(
        "--published", action="store_true", help="edit only the frozen #21 picture"
    )
    parser.add_argument("scratch", type=Path, help="writable copy of the sound proof")
    parser.add_argument("python", type=Path, help="Resonance environment Python")
    parser.add_argument("production", type=Path, help="external production.py")
    parser.add_argument(
        "--report-sha256", default=REPORT, help="independently trusted R1.0 report hash"
    )
    args = parser.parse_args()
    audio = args.scratch.resolve()
    out = audio / "audition"
    if out.exists():
        raise FileExistsError("move the existing audition before running another edit")
    with TemporaryDirectory(dir=audio) as tmp:
        records = preflight(
            Path(tmp),
            args.cache.resolve() if args.cache else None,
            audio,
            args.report_sha256,
        )
        work = Path(tmp) / "audition"
        work.mkdir()
        for name in ("production-report.json", "lastdrop-master.wav", "lastdrop.mp4"):
            (work / name).hardlink_to(audio / name)
        (work / "stems").symlink_to(audio / "stems", target_is_directory=True)
        cli_sha = checksum(args.production)
        checked = time.monotonic()
        result = json.loads(
            subprocess.check_output(
                [
                    args.python,
                    args.production,
                    "--pack",
                    HERE.parents[1],
                    "--remix",
                    work,
                    "--gain",
                    "effects=-3",
                ]
            )
        )
        finished = time.monotonic()
        equal("remix CLI", cli_sha, checksum(args.production))
        equal("edit", {"effects": -3}, result["gains_db"])
        equal("decoded picture", True, result["picture_unchanged"])
        evidence = review(work)
        equal("remix PCM", result["pcm_sha256"], evidence["pcm_sha256"])
        equal(
            "published effects edit",
            "0c2682525f2301f49ccbf608c7b62796d18fc935866d650e850a36159e77f51e",
            evidence["pcm_sha256"],
        )
        evidence.update(
            revision=PIN,
            report_sha256=args.report_sha256,
            production_py_sha256=cli_sha,
            picture_sha256=checksum(PROOF / "flight.mp4"),
            audited_local_takes=bool(records),
            inputs={k: v["input_sha256"] for k, v in records.items()},
            preflight_seconds=checked - start,
            through_cli_seconds=finished - start,
            remix=result,
            through_review_seconds=time.monotonic() - start,
        )
        save(work / "review.json", evidence)
        for leaf in (
            "production-report.json",
            "lastdrop-master.wav",
            "lastdrop.mp4",
            "stems",
        ):
            (work / leaf).unlink()
        work.rename(out)
        print(evidence)
