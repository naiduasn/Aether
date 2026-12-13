"""Opt-in benchmarks. Invoke from the repository root on macOS."""
import argparse
import csv
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

FILTER = Path(__file__).with_name("filter.py")
SPP = (16, 32, 64, 256, 1024)
SEEDS = range(15, 23)
COLUMNS = ("elapsed", "frame", "spp", "mode", "seconds", "rss_bytes", "load1",
           "read_alloc", "device_upload", "setup", "execute", "download", "write")


def measure(command, output=None):
    start = time.monotonic()
    result = subprocess.run(["/usr/bin/time", "-l", *map(str, command)],
                            stdout=output or subprocess.PIPE, stderr=subprocess.PIPE)
    elapsed = time.monotonic() - start
    if result.returncode:
        raise RuntimeError(result.stderr.decode())
    rss = int(re.search(rb"(\d+)\s+maximum resident set size", result.stderr)[1])
    return elapsed, rss, (result.stdout or b"").decode().split()


def render(folder, frame, spp, log, seed=15, guides=False):
    path = folder / f"f{frame:02}-{spp}-{seed}{'-guides' if guides else ''}.rgbf"
    with path.open("wb") as f:
        stats = measure(["build/droplet", 1920, frame, spp, 8, seed, int(guides)], f)
    log(frame, spp, "guides" if guides else "raw", stats)
    return path


def denoise(path, frame, spp, log, backend="metal", guides=False):
    dest = path.with_suffix(f".{backend}.rgbf")
    stats = measure([sys.executable, FILTER, backend, path, dest, int(guides)])
    log(frame, spp, backend + ("-guides" if guides else ""), stats)
    return dest


def sweep(folder, log):
    render(folder, 24, 1024, log, seed=731)
    for spp in SPP:
        path = render(folder, 24, spp, log)
        denoise(path, 24, spp, log)
        if spp == 64:
            denoise(path, 24, spp, log, "cpu")
            aux = render(folder, 24, spp, log, guides=True)
            denoise(aux, 24, spp, log, guides=True)


def focus(folder, log, soak, start):
    i = 0
    while time.monotonic() - start < 1800 if soak else i < 48:
        frame = i % 48
        path = render(folder, frame, 64, log)
        filtered = denoise(path, frame, 64, log)
        if soak:
            path.unlink()
            filtered.unlink()
        i += 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["sweep", "focus", "soak", "seeds"])
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=False)
    with (args.folder / "times.csv").open("w", buffering=1) as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        start = time.monotonic()

        def log(frame, spp, mode, stats):
            seconds, rss, stages = stats
            writer.writerow([time.monotonic()-start, frame, spp, mode, seconds, rss,
                             os.getloadavg()[0], *stages])

        if args.mode == "sweep":
            sweep(args.folder, log)
        elif args.mode == "seeds":
            for seed in SEEDS:
                path = render(args.folder, 24, 64, log, seed=seed)
                denoise(path, 24, 64, log)
        elif args.mode == "soak":
            with tempfile.TemporaryDirectory(dir=args.folder) as tmp:
                focus(Path(tmp), log, True, start)
        else:
            focus(args.folder, log, False, start)


if __name__ == "__main__":
    main()
