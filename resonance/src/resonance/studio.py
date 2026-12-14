"""Studio: stems beside the mix, and the checks an editor needs before trusting either.

A stem is a post-gain, pre-master stereo bus: everything one department contributes to the mix, at the level it is
mixed. export() writes each stem as a float32 WAV, reads the files back and sums them in float64 against the
original float64 bus. If the largest difference exceeds `tolerance` (default 1e-6 of full scale), it also writes
float64 comparison stems, so that a float32 rounding problem can be told apart from stems that do not add up to
the bus. remix() rebuilds a mix from stem files with per-stem gains, with no access to the renderer.

check() measures levels, clipping, channel balance, mono compatibility and the tail. loudness() and decode() run
FFmpeg on a file, so encoded copies can be checked the same way. lag() finds the timing offset between a source
and its decode.
"""

import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from .dsp import RATE

STEMS = ("music", "effects", "ambience", "reverb")


def db(v):
    v = float(v)
    return round(20 * np.log10(v), 2) if v > 0 else None


def _stereo(x, name="signal"):
    x = np.asarray(x, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != 2:
        raise ValueError(f"{name} must have shape (n, 2), not {x.shape}")
    if not len(x):
        raise ValueError(f"{name} must contain at least one frame")
    if not np.all(np.isfinite(x)):
        raise ValueError(f"{name} has non-finite samples")
    return x


def remix(files, gains=None):
    """The float64 sum of stem WAV files, each read as float64 and scaled by gains.get(name, 1)."""
    if not files:
        raise ValueError("no stems to remix")
    gains = gains or {}
    if unknown := set(gains) - set(files):
        raise ValueError(f"gains name unknown stems {sorted(unknown)}")
    out = None
    for name, path in files.items():
        samples, rate = sf.read(path, dtype="float64", always_2d=True)
        x = _stereo(samples, name)
        if out is None:
            expected_rate = rate
            out = np.zeros_like(x)
        if rate != expected_rate or x.shape != out.shape:
            raise ValueError(f"{name} must match the other stems' sample rate and frame count")
        gain = gains.get(name, 1)
        if np.asarray(gain).dtype.kind not in "iuf" or np.ndim(gain) or not np.isfinite(gain):
            raise ValueError(f"{name} gain must be a finite scalar")
        out += x * gain
    return _stereo(out, "remix")


def export(folder, stems, bus, rate=RATE, prefix="stem", tolerance=1e-6):
    """Write each stem to folder as a float32 WAV and the bus as a float64 WAV, read the stems back and compare
    their float64 sum with bus.
    Returns the files and the largest absolute differences, in full-scale units, of the float32 files, of the
    in-memory float64 stems and of each stem's float32 rounding. Over tolerance, also writes float64 stems."""
    folder = Path(folder)
    if not np.isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be finite and nonnegative")
    if not isinstance(rate, int) or rate <= 0:
        raise ValueError("rate must be a positive integer")
    for name in (prefix, *stems):
        if not isinstance(name, str) or not name or Path(name).name != name or name in (".", ".."):
            raise ValueError("use plain file names for prefix and stem names")
    # Reserve comparison and reference paths, even if this run passes.
    names = [n.casefold() for n in stems]
    paths = [*names, *(n + "-float64" for n in names), "bus-float64"]
    if len(set(paths)) != len(paths):
        raise ValueError("stem file names collide with another stem or the reference bus")
    bus = _stereo(bus, "bus")
    stems = {name: _stereo(x, name) for name, x in stems.items()}
    if not stems or any(x.shape != bus.shape for x in stems.values()):
        raise ValueError(f"every stem must match the bus shape {bus.shape}")

    folder.mkdir(parents=True, exist_ok=True)

    def write(subtype, suffix=""):
        files = {}
        for name, x in stems.items():
            files[name] = folder / f"{prefix}-{name}{suffix}.wav"
            sf.write(files[name], x.astype(np.float32) if subtype == "FLOAT" else x, rate, subtype=subtype)
        return files

    def worst(files):
        err = np.abs(remix(files) - bus)
        frame, channel = np.unravel_index(int(err.argmax()), err.shape)
        return float(err.max()), int(frame), int(channel)

    files = write("FLOAT")
    sf.write(folder / f"{prefix}-bus-float64.wav", bus, rate, subtype="DOUBLE")  # the reference, for any checker
    error, frame, channel = worst(files)
    in_memory = sum(stems.values())  # Python's sum adds in insertion order, in float64
    report = {"files": {k: str(v) for k, v in files.items()}, "rate": rate, "frames": len(bus),
              "tolerance": tolerance, "float32_max_abs_error": error, "float32_worst": [frame, channel],
              "float64_max_abs_error": float(np.abs(in_memory - bus).max()),
              "float32_rounding_max_abs": {k: float(np.abs(x.astype(np.float32) - x).max()) for k, x in stems.items()},
              "passed": error <= tolerance}
    if not report["passed"]:  # investigate: does the float64 sum of the files also miss, and where?
        doubles = write("DOUBLE", "-float64")
        report["float64_files"] = {k: str(v) for k, v in doubles.items()}
        report["float64_files_max_abs_error"], *report["float64_files_worst"] = worst(doubles)
    return report


def check(x, rate=RATE, floor_db=-60):
    """Peak, RMS, samples at or above full scale, left minus right RMS, inter-channel correlation, the RMS change
    when folded to mono as (L + R) / 2 and the tail: the last frame within floor_db of the peak, the time from
    there to the end, and the peak of the final 100 ms. Undefined ratios, such as a silent channel, are None."""
    if not np.isfinite(rate) or rate <= 0:
        raise ValueError("rate must be positive")
    x = _stereo(x)
    a = np.abs(x)
    peak = float(a.max()) if len(x) else 0.0
    l, r = x[:, 0], x[:, 1]
    rl, rr = np.sqrt(np.mean(l * l)), np.sqrt(np.mean(r * r))
    both = np.sqrt((rl * rl + rr * rr) / 2)
    mono = np.sqrt(np.mean(((l + r) / 2) ** 2))
    level = a.max(axis=1)
    above = np.flatnonzero(level >= peak * 10 ** (floor_db / 20)) if peak > 0 else []
    last = int(above[-1]) if len(above) else None
    return {
        "frames": len(x), "peak_dbfs": db(peak), "rms_dbfs": db(both),
        "samples_at_full_scale": int((a >= 1).sum()),
        "left_minus_right_db": db(rl / rr) if rl > 0 and rr > 0 else None,
        "correlation": round(float(np.mean(l * r) / (rl * rr)), 4) if rl > 0 and rr > 0 else None,
        "mono_fold_db": db(mono / both) if both > 0 and mono > 0 else None,
        "tail": {"floor_db": floor_db, "last_frame_above_floor": last,
                 "seconds_after": None if last is None else round((len(x) - 1 - last) / rate, 4),
                 "final_100_ms_peak_dbfs": db(a[-round(0.1 * rate):].max()) if len(x) else None},
    }


def loudness(path):
    """Integrated loudness (LUFS), loudness range (LU) and true peak (dBTP) from FFmpeg's ebur128 filter."""
    log = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True, check=True).stderr
    summary = log[log.rindex("Summary:"):]
    def value(key):
        v = float(summary.split(key)[1].split()[0])
        return v if np.isfinite(v) else None
    return {"lufs": value("I:"), "lra_lu": value("LRA:"), "true_peak_dbtp": value("Peak:")}


def decode(path, rate=RATE):
    """Any FFmpeg-readable file as float64 stereo at rate, through an f32le decode."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "f32le", "-ac", "2", "-ar", str(rate), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, "<f4").reshape(-1, 2).astype(np.float64)


def lag(source, copy, limit=4096):
    """Samples by which copy trails source (negative: leads), from the peak of the mono cross-correlation within
    ±limit. Return None when either mono fold is silent, as there is no timing evidence."""
    if type(limit) is not int or limit < 0:
        raise ValueError("limit must be a nonnegative integer")
    a, b = (np.asarray(v, dtype=np.float64) for v in (source, copy))
    a, b = (v.mean(axis=1) if v.ndim == 2 else v for v in (a, b))
    if any(v.ndim != 1 or not len(v) or not np.all(np.isfinite(v)) for v in (a, b)):
        raise ValueError("lag needs two nonempty finite signals")
    if not a.any() or not b.any():
        return None
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    c = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)
    lags = np.arange(-min(limit, len(a) - 1), min(limit, len(b) - 1) + 1)
    return int(lags[np.argmax(c[lags])])
