"""Fixed R1.0 references and measurements for The Last Drop."""

from array import array
from hashlib import sha256
import json
from math import sqrt, sumprod
import sys


REPORT = "9e336e60ce408b629ee195a01e34ddc9b022f4f1a00f53ab63e49d8bceb5dcf1"
# R1.0 rebuilds include decoded audio hashes. Only the container digests
# change when libsndfile timestamps its PEAK chunks.
REBUILD = "df75277d17d92f1eb07223f7438368f6d0bb58abf18035da8b67ce94de7873fd"
LSB = 2 ** -23


def check_report(report, digest):
    if digest == REPORT:
        return
    if not isinstance(report, dict) or not isinstance(report.get("stems"), dict):
        raise ValueError("production report SHA256 mismatch")
    stems = {k: v for k, v in report["stems"].items() if k != "file_sha256"}
    canonical = json.dumps(dict(report, stems=stems), sort_keys=True, separators=(",", ":"))
    if sha256(canonical.encode()).hexdigest() != REBUILD:
        raise ValueError("production report SHA256 mismatch")


def audio_digest(values):
    """Match Resonance's float32 WAV decoded as little-endian float64."""
    digest = sha256()
    for i in range(0, len(values), 65536):
        block = array("d", values[i:i+65536])
        if sys.byteorder != "little":
            block.byteswap()
        digest.update(block)
    return digest.hexdigest()


def stem(pack, receipt, name):
    filename = receipt["files"][name]
    raw = (pack / "stems" / filename).read_bytes()
    if sha256(raw).hexdigest() != receipt["file_sha256"][filename]:
        raise ValueError(f"{name} stem SHA256 mismatch")
    # These exact pinned WAVs have an 88-byte header including fact and PEAK.
    if (raw[20:28] != b"\x03\0\x02\0\x80\xbb\0\0" or raw[80:84] != b"data"
            or len(raw) != 88 + 8 * 2880000):
        raise ValueError(f"unexpected R1.0 float stereo WAV: {name}")
    values = array("f", raw[88:])
    if sys.byteorder != "little":
        values.byteswap()
    if "audio_sha256" in receipt and audio_digest(values) != receipt["audio_sha256"][filename]:
        raise ValueError(f"{name} stem audio SHA256 mismatch")
    return values


def unity(master, music, ambience, reverb, effects, gain):
    error = max(abs(m - gain * (a + b + c + d))
                for m, a, b, c, d in zip(master, music, ambience, reverb, effects, strict=True))
    if not error <= 1.5 * LSB:
        raise ValueError(f"stem sum differs from master by {error / LSB} PCM24 steps")
    return error / LSB


def references(pack, report, master, cues):
    gain = 10 ** (report["master_gain"]["gain_db"] / 20)
    tracks = {name: stem(pack, report["stems"], name)
              for name in ("music", "ambience", "reverb", "effects")}
    error = unity(master, gain=gain, **tracks)
    refs = {}
    for row in report["cue_sheet"]:
        name = row["binding"]
        if name in ("splash", "thunder"):
            start = cues[name]
            refs[name] = array("f", (v * gain for v in
                                     tracks["effects"][2*start:2*row["end_sample"]]))
    return refs, dict(gain=gain, max_error_pcm24_steps=error)


def cosine(x, y):
    energy = sumprod(x, x) * sumprod(y, y)
    return sumprod(x, y) / sqrt(energy) if energy else 0.0


def locate(template, search, radius):
    """Stereo interleaved. Odd stride samples both channels at each candidate lag."""
    sparse = template[::31]
    coarse = {i: cosine(sparse, search[2*i:2*i+len(template):31])
              for i in range(2*radius + 1)}
    peak = max(coarse, key=coarse.get)
    best, index = max((cosine(template, search[2*i:2*i+len(template)]), i)
                      for i in range(max(0, peak-4), min(2*radius, peak+4)+1))
    rival = max(v for i, v in coarse.items() if abs(i-index) >= 48)
    energy = sumprod(template, template)
    level = sumprod(template, search[2*index:2*index+len(template)]) / energy if energy else 0
    confident = (energy >= len(template) * 1e-6 and best >= .45
                 and best-rival >= .15 and level >= .5)
    lag = index-radius if confident else None
    return dict(confident=confident, lag=lag, correlation=best, margin=best-rival,
                projected_gain=level, ok=confident and abs(lag) <= 2 and .75 <= level <= 1.25)


def measure(master, decoded, start, reference, radius=16800):
    # Remove everything except this cue, including adjacent effects. The pinned
    # master retains the producer's rounding. Never derive a template from AAC.
    left = 2 * (start-radius)
    # Take up to one second of stereo. Splash lasts 300 ms, thunder 7 s.
    template = list(reference[:2 * 48000])
    right = left + 4*radius + len(template)
    residual = [a-b for a, b in zip(decoded[left:right], master[left:right], strict=True)]
    for i, value in enumerate(reference[:len(residual)-2*radius]):
        residual[2*radius+i] += value
    result = locate(template, residual, radius)
    lag = result["lag"]
    return dict(result, expected=start, observed=None if lag is None else start+lag)


def coverage(master, decoded, frames=2400):
    """Check each channel, including quiet fades and any partial last block."""
    failures = []
    quiet = 0
    for i in range(0, len(master), 2*frames):
        for ch in (0, 1):
            x = master[i+ch:i+2*frames:2]
            y = decoded[i+ch:i+2*frames:2]
            rms = sqrt(sumprod(x, x) / len(x))
            actual = sqrt(sumprod(y, y) / len(y))
            similarity = cosine(x, y)
            if rms < 1e-6:
                quiet += 1
                ok = actual <= 1e-5
            else:
                ok = .7*rms <= actual <= 1.3*rms and similarity >= .90
            if not ok:
                failures.append(dict(start=i//2, channel=ch, reference_rms=rms,
                                     decoded_rms=actual, correlation=similarity))
    return dict(ok=not failures, block_frames=frames, quiet_channel_blocks=quiet,
                failed_channel_blocks=len(failures), first_failure=next(iter(failures), None))
