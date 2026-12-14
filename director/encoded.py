"""Opt-in review of the stream-copied Last Drop preview (Python 3.12+)."""

import argparse
from array import array
import csv
from fractions import Fraction
from hashlib import file_digest, sha256
import json
from math import sqrt, sumprod
from pathlib import Path
import subprocess
import sys
import wave

if __package__:
    from . import effects
    from .timeline import resolve, unique_object
else:
    import effects
    from timeline import resolve, unique_object


REVISION = "6bcaaee8faaef87dbf7d4a2e5ef33c1eca60aaa7ca0e1f1ae3c8e78cfbbbd356"
PICTURE = "e00ac93bf6d05f096628fcff1d65624c3391b8a315204ad3e033c9a84745e7c6"
SHEET = "c389c84a973f875a15522abbbb730206b4beb3ea88062359136349fb704b5859"
TIMELINE = Path(__file__).with_name("lastdrop.json")


def expect(label, observed, expected):
    if observed != expected:
        raise ValueError(f"{label}: expected {expected}, observed {observed}")


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_object)


def sources(pack, pin, cut):
    raw = (pack / "production-report.json").read_bytes()
    report = json.loads(raw, object_pairs_hook=unique_object)
    report_digest = sha256(raw).hexdigest()
    effects.check_report(report, report_digest)
    source = report["pack"]
    expect("pack revision", source["revision"], REVISION)
    expect("pack picture", source["files"]["flight.mp4"], PICTURE)
    expect("master receipt", report["master"]["pcm_sha256"], pin)
    sheet = pack / "production-cues.csv"
    expect("cue sheet SHA256", digest(sheet), SHEET)
    with sheet.open(newline="", encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    expected = [{k: "" if v is None else str(v) for k, v in row.items()}
                for row in report["cue_sheet"]]
    if rows != expected:
        raise ValueError("cue sheet differs from production report")
    cues = {}
    for name in ("discharge", "leaf.release", "drop.contact", "ripple.first", "drop.impact",
                 "slide", "fall", "piano", "splash", "storm", "cloud", "thunder",
                 "breakthrough", "space", "orbital.silence", "reveal"):
        points = [p["cue_sample"] for p in cut["cues"][name]["points"]]
        cues[name] = points[0] if len(points) == 1 else points
        expect(name, source["cues"][name], cues[name])
    for row in report["cue_sheet"]:
        binding = row["binding"]
        if binding in ("piano", "splash", "storm", "thunder", "reveal", "drop.impact"):
            expect(row["id"], row["scheduled_sample"] + row["delay_samples"], cues[binding])
        if binding == "orbital.silence":
            expect(binding, [row["first_sample"], row["end_sample"]], cues[binding])

    master = pack / "lastdrop-master.wav"
    with wave.open(str(master), "rb") as wav:
        n = cut["samples_per_channel"]
        expect("PCM24 WAV", wav.getparams()[:4], (2, 3, cut["sample_rate_hz"], n))
        pcm = wav.readframes(n)
        expect("PCM bytes", len(pcm), n * 6)
        expect("master PCM SHA256", sha256(pcm).hexdigest(), pin)
    # Decode exactly the bytes just hashed, without a second WAV parser.
    master = decode(["-f", "s24le", "-ar", str(cut["sample_rate_hz"]),
                     "-ac", "2", "-i", "pipe:0"], n, pcm)
    return report, report_digest, cues, master


def run(*args, data=None):
    result = subprocess.run(args, input=data, capture_output=True, check=True)
    if result.stderr:
        raise ValueError(result.stderr.decode(errors="replace")[:500])
    return result.stdout


def probe(movie, *options):
    return json.loads(run("ffprobe", "-v", "error", "-of", "json", *options, str(movie)))


def decode(inputs, n, data=None):
    # Preserve decoder output, including any tail still present after AAC skip metadata.
    raw = run("ffmpeg", "-nostdin", "-v", "error", "-xerror", *inputs,
              "-map", "0:a:0", "-f", "f32le", "-", data=data)
    expect("decoded stereo bytes", len(raw), n * 8)
    samples = array("f", raw)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def video(movie, original, stream, frames, cut):
    count = cut["frames"]
    step = 1 / Fraction(*cut["fps"]) / Fraction(stream["time_base"])
    expect("picture frames", len(frames), count)
    for i, frame in enumerate(frames):
        expect(f"picture frame {i}", (frame["pts"], frame["duration"], frame["width"],
                                     frame["height"]), (i * step, step, 960, 402))

    def packets(path):
        return probe(path, "-select_streams", "v", "-show_data_hash", "sha256",
                     "-show_entries", "stream=extradata_hash,time_base,sample_aspect_ratio,display_aspect_ratio:"
                     "stream_side_data:"
                     "packet=pts,dts,duration,data_hash,flags")

    src, dst = packets(original), packets(movie)
    if not src["streams"][0].get("extradata_hash"):
        raise ValueError("missing H.264 configuration hash")
    expect("H.264 configuration and display geometry", dst["streams"], src["streams"])
    expect("video packet count", len(dst["packets"]), count)
    for i, (before, after) in enumerate(zip(src["packets"], dst["packets"], strict=True)):
        if not before.get("data_hash"):
            raise ValueError("missing H.264 packet hash")
        expect(f"video packet {i}", after, before)


def audio(packets, frames, n):
    # One negative AAC-LC packet is skipped. Only the last access unit may be short.
    blocks = (n + 1023) // 1024
    padding = blocks * 1024 - n
    expect("AAC packets", len(packets), blocks + 1)
    expect("AAC frames", len(frames), blocks)
    for i, packet in enumerate(packets, -1):
        start = i * 1024
        size = min(1024, n - start)
        expect(f"AAC packet {i}", (packet["pts"], packet["dts"], packet["duration"]),
               (start, start, size))
        trims = [(s["skip_samples"], s["discard_padding"])
                 for s in packet.get("side_data_list", []) if s["side_data_type"] == "Skip Samples"]
        if i == -1:
            expect("AAC priming", trims, [(1024, 0)])
            continue
        last = i == blocks - 1
        if trims or not last:
            expect(f"AAC trim {i}", trims, [(0, padding)] if last else [])
        frame = frames[i]
        expect(f"audio sample {start}", (frame["pts"], frame["duration"], frame["channels"]),
               (start, size, 2))
        # Some decoders return the complete final block despite its short duration.
        decoded = frame["nb_samples"]
        if not (last and decoded == 1024 and not trims):
            expect(f"decoded samples at {start}", decoded, size)
    return frames[-1]["nb_samples"] - (1024 - padding)


def mux(movie, picture, cut):
    info = probe(movie, "-show_streams", "-show_format")
    expect("movie revision", info["format"]["tags"]["comment"], REVISION)
    v, a = info["streams"]
    expect("video", v["codec_name"], "h264")
    expect("audio", (a["codec_name"], a["profile"], a["channel_layout"], int(a["sample_rate"]),
                     Fraction(a["time_base"])), ("aac", "LC", "stereo", cut["sample_rate_hz"],
                                                 Fraction(1, cut["sample_rate_hz"])))
    for stream in (v, a):
        expect(stream["codec_name"] + " start", stream["start_pts"], 0)
        expect(stream["codec_name"] + " duration", stream["duration_ts"] * Fraction(stream["time_base"]),
               Fraction(*cut["duration_seconds"]))
    frames = probe(movie, "-show_entries", "frame=media_type,pts,duration,nb_samples,"
                   "channels,width,height")["frames"]
    video(movie, picture, v, [f for f in frames if f["media_type"] == "video"], cut)
    packets = probe(movie, "-select_streams", "a", "-show_entries",
                    "packet=pts,dts,duration:packet_side_data")["packets"]
    n = cut["samples_per_channel"]
    tail = audio(packets, [f for f in frames if f["media_type"] == "audio"], n)
    return decode(["-f", "mov", "-i", str(movie)], n + tail)[:2*n], tail


score = effects.cosine


def match(x, search, radius=2400):
    """Find a distinctive peak per channel. The caller supplies equal margins."""
    def at(lag, stride):
        start = radius + lag
        return score(x[::stride], search[start:start+len(x):stride])

    coarse = {lag: at(lag, 32) for lag in range(-radius, radius + 1)}
    peak = max(coarse, key=coarse.get)
    best, lag = max((at(i, 1), i) for i in range(max(-radius, peak-4), min(radius, peak+4)+1))
    rival = max(value for i, value in coarse.items() if abs(i-lag) >= 48)
    y = search[radius:radius+len(x)]
    rms = sqrt(sumprod(x, x) / len(x))
    actual = sqrt(sumprod(y, y) / len(y))
    confident = min(rms, actual) >= .001 and best >= .97 and best - rival >= .01
    return dict(confident=confident, lag=lag if confident else None, correlation=best, margin=best-rival,
                reference_rms=rms, decoded_rms=actual, zero_lag=score(x, y),
                ok=confident and abs(lag) <= 2 and .9*rms <= actual <= 1.1*rms)


def compare(master, decoded, cues):
    start, stop = cues["orbital.silence"]
    hush = decoded[2*start:2*stop]
    if any(master[2*start:2*stop]):
        raise ValueError("master orbital silence must be exact zero")
    peak = max(map(abs, hush))
    interior = max(map(abs, hush[2048:-2048]))
    leak = next((start + i // 2 for i, value in enumerate(hush)
                 if abs(value) > (.000001 if 2048 <= i < len(hush)-2048 else .0001)), None)
    silence = dict(expected=[start, stop], decoded_peak=peak, interior_peak=interior,
                   first_violation=leak, ok=leak is None)
    windows = {}
    for name, anchor in (("contact", cues["splash"]), ("storm", cues["storm"]),
                         ("thunder", cues["thunder"]), ("fade", start), ("reveal", stop)):
        left = anchor - 12000 if name == "fade" else anchor
        right = left + 12000
        channels = []
        for ch in range(2):
            result = match(list(master[2*left+ch:2*right:2]),
                           list(decoded[2*(left-2400)+ch:2*(right+2400):2]))
            lag = result["lag"]
            channels.append(dict(result, observed=None if lag is None else anchor + lag))
        windows[name] = dict(expected=anchor, interval=[left, right], channels=channels,
                             ok=all(c["ok"] for c in channels))
    overall = score(master, decoded)
    return dict(ok=silence["ok"] and all(w["ok"] for w in windows.values()) and overall >= .98,
                global_correlation=overall, silence=silence, mix_windows=windows)


def review(movie, picture, pack, pin):
    cut = resolve(read_json(TIMELINE))
    expect("timeline", cut["revision"], REVISION)
    expect("original picture", digest(picture), PICTURE)
    report, report_digest, cues, master = sources(pack, pin, cut)
    refs, provenance = effects.references(pack, report, master, cues)
    provenance["report_sha256"] = report_digest
    identity = digest(movie)
    decoded, tail = mux(movie, picture, cut)
    expect("movie changed during review", digest(movie), identity)
    mix = compare(master, decoded, cues)
    coverage = effects.coverage(master, decoded)
    matches = {name: effects.measure(master, decoded, cues[name], refs[name])
               for name in ("splash", "thunder")}
    mix["mix_ok"] = mix["ok"]
    mix["ok"] = mix["ok"] and coverage["ok"] and all(r["ok"] for r in matches.values())
    return dict(revision=REVISION, movie_sha256=identity, picture_sha256=PICTURE,
                pcm_sha256=pin, sheet_sha256=SHEET, frames=cut["frames"],
                stereo_samples=cut["samples_per_channel"], priming=1024, padding=(-cut["samples_per_channel"]) % 1024,
                padding_removed_manually=tail, source_cues=cues,
                scope="preview waveform alignment; discharge offscreen",
                effects=matches, coverage=coverage, stems=provenance, **mix)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("--picture", type=Path, required=True)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--trusted-pcm-sha256", required=True)
    args = parser.parse_args()
    try:
        result = review(args.movie.resolve(), args.picture.resolve(), args.pack.resolve(),
                        args.trusted_pcm_sha256)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result["ok"] else 1
    except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError, EOFError,
            wave.Error, subprocess.CalledProcessError, ZeroDivisionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
