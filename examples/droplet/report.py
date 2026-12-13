"""Inspect benchmark outputs. Requires NumPy and FFmpeg for the focus clip."""
import csv
import subprocess
import sys
from pathlib import Path

import numpy as np

SHAPE = (804, 1920, 3)
HIGHLIGHT = np.s_[290:360, 650:740]
LEAF = np.s_[585:765, 1340:1740]


def read(path):
    frame = np.fromfile(path, dtype="<f4", count=np.prod(SHAPE)).reshape(SHAPE)
    if not np.isfinite(frame).all():
        raise ValueError(f"Nonfinite pixels in {path}")
    return frame


def grade(frame):
    x = 1.35 * np.maximum(frame, 0)
    y = (x*(2.51*x+.03))/(x*(2.43*x+.59)+.14)
    return (np.clip(y, 0, 1)**(1/2.2)*255+.5).astype("u1")


def rms(x):
    return np.sqrt(np.mean(np.square(x), dtype=np.float64))


def sweep(folder):
    ref = read(folder / "f24-1024-731.rgbf")
    with (folder / "errors.csv").open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["file", "rmse", "mae", "highlight_rmse", "leaf_rmse"])
        for file in sorted(folder.glob("*-15*.rgbf")):
            d = read(file) - ref
            writer.writerow([file.name, rms(d), np.mean(abs(d), dtype=np.float64),
                             rms(d[HIGHLIGHT]), rms(d[LEAF])])

    rows = []
    for frame in (read(folder / "f24-64-15.rgbf"), read(folder / "f24-64-15.metal.rgbf"), ref):
        # Native pixels. The first crop includes context around the measured glint.
        rows.append(np.concatenate([frame[230:410, 600:788], frame[140:320, 1024:1332],
                                    frame[LEAF]], axis=1))
    pixels = grade(np.concatenate(rows))
    height, width = pixels.shape[:2]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", f"{width}x{height}", "-i", "-", "-frames:v", "1", "-update", "1",
                    str(folder / "crops.png")], input=pixels.tobytes(), check=True)


def seeds(folder):
    """Estimate fixed-focus sampling variation without a noisy reference."""
    from bench import SEEDS

    with (folder / "variation.csv").open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["mode", "first_seed", "last_seed", "region", "mean_sd", "rms_sd", "p95_sd"])
        for mode, suffix in [("raw", ".rgbf"), ("metal", ".metal.rgbf")]:
            mean = np.zeros(SHAPE, dtype=np.float64)
            m2 = np.zeros_like(mean)
            for n, seed in enumerate(SEEDS, 1):
                frame = read(folder / f"f24-64-{seed}{suffix}")
                delta = frame - mean
                mean += delta / n
                m2 += delta * (frame - mean)
            sd = np.sqrt(m2 / (len(SEEDS) - 1))
            for region, values in [("full", sd), ("highlight", sd[HIGHLIGHT]), ("leaf", sd[LEAF])]:
                writer.writerow([mode, SEEDS[0], SEEDS[-1], region, values.mean(),
                                 rms(values), np.percentile(values, 95)])


def focus(folder):
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "1920x804", "-r", "24", "-i", "-", "-pix_fmt", "yuv420p",
               "-c:v", "libx264", "-crf", "14", str(folder / "focus.mp4")]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for suffix in (".rgbf", ".metal.rgbf"):
            changes, peaks = [], []
            previous = None
            for index in range(48):
                frame = read(folder / f"f{index:02}-64-15{suffix}")
                if previous is not None:
                    delta = frame-previous
                    changes.append([rms(delta), rms(delta[HIGHLIGHT]), rms(delta[LEAF])])
                peaks.append(frame[HIGHLIGHT].max())
                previous = frame
                if suffix == ".metal.rgbf":
                    encoder.stdin.write(grade(frame).tobytes())
            print(suffix, "adjacent RMSE mean/max (full, highlight, leaf)",
                  np.mean(changes, axis=0), np.max(changes, axis=0),
                  "highlight peak range", min(peaks), max(peaks))
    if encoder.returncode:
        raise RuntimeError("FFmpeg failed")


def temporal(folder):
    """Subtract a fresh high-sample frame at each focus distance before differencing."""
    previous = {}
    with (folder / "temporal.csv").open("w") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["frame", "mode", "rmse", "change", "highlight_change", "leaf_change"])
        for i in range(48):
            data = subprocess.check_output(["build/droplet", "1920", str(i), "1024", "8", "731"])
            ref = np.frombuffer(data, dtype="<f4").reshape(SHAPE)
            for mode, suffix in [("raw", ".rgbf"), ("metal", ".metal.rgbf")]:
                error = read(folder / f"f{i:02}-64-15{suffix}") - ref
                row = [i, mode, rms(error)]
                if i:
                    change = error-previous[mode]
                    row.extend([rms(change), rms(change[HIGHLIGHT]), rms(change[LEAF])])
                writer.writerow(row)
                previous[mode] = error


def throughput(folder, soak=False):
    with (folder / "times.csv").open() as f:
        rows = list(csv.DictReader(f))
    if not rows or len(rows) % 2:
        raise ValueError("Incomplete workload")
    for i, row in enumerate(rows):
        if (row["mode"] != ("raw", "metal")[i%2] or int(row["frame"]) != (i//2)%48
                or row["spp"] != "64"):
            raise ValueError(f"Unexpected row {i}")
    elapsed = np.array([float(r["elapsed"]) for r in rows[1::2]])
    if (soak and elapsed[-1] < 1800) or (not soak and len(elapsed) != 48):
        raise ValueError("Incomplete run")
    seconds = np.diff(elapsed, prepend=0)
    print(len(elapsed), "frames", elapsed[-1], "seconds, mean/p95/max seconds",
          seconds.mean(), np.percentile(seconds, 95), seconds.max())
    print("max RSS bytes (render, filter)", *[max(int(r["rss_bytes"]) for r in rows[i::2])
                                             for i in range(2)])
    if soak:
        load = np.array([float(r["load1"]) for r in rows[1::2]])
        writes = np.array([float(r["write"]) for r in rows[1::2]])
        with (folder / "minutes.csv").open("w") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(["minute", "frames", "seconds", "fps", "load1", "filter_write_s"])
            for minute in range(30):
                mask = elapsed > 60*minute
                if minute < 29:
                    mask &= elapsed <= 60*(minute+1)
                if mask.any():
                    writer.writerow([minute+1, mask.sum(), seconds[mask].sum(),
                                     1/seconds[mask].mean(), load[mask].mean(), writes[mask].mean()])
        for mask in [elapsed <= 300, elapsed > 1500]:
            print("frames, seconds, fps, mean load1, mean filter write seconds",
                  mask.sum(), seconds[mask].sum(), 1/seconds[mask].mean(),
                  load[mask].mean(), writes[mask].mean())


if __name__ == "__main__":
    mode, path = sys.argv[1:]
    folder = Path(path)
    if mode == "sweep":
        sweep(folder)
    elif mode == "seeds":
        seeds(folder)
    elif mode == "focus":
        throughput(folder)
        focus(folder)
    elif mode == "temporal":
        temporal(folder)
    elif mode == "soak":
        throughput(folder, soak=True)
    else:
        raise SystemExit("Expected sweep, seeds, focus, temporal or soak and its output directory")
