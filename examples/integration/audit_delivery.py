"""Check an existing Last Drop movie against a published recovery range."""

import argparse
import fcntl
import json
import math
import subprocess
import wave
from contextlib import closing
from fractions import Fraction
from pathlib import Path

from director.timeline import unique_object
from director.verify import checksum, equal
from engine.core import digest, encode

from . import delivery as d
from . import recovery as r


def receipts(cache, log, spec):
    if (cache / "render.json").read_bytes() != encode(spec):
        raise ValueError("render settings, range or production inputs differ")
    ready = (cache / "ready.jsonl").read_bytes()
    if log.read_bytes() != ready:
        raise ValueError("log differs from published ready.jsonl")
    rows = [
        json.loads(line, object_pairs_hook=unique_object) for line in ready.splitlines()
    ]
    r.verify(cache, spec, rows)
    for row in rows:
        label = f"frame {row['frame']} {row['provenance']['part']}"
        receipt = {
            k: row[k]
            for k in ("key", "frame", "provenance", "sha256", "pixels", "reused")
        }
        seconds = row["seconds"]
        if (
            type(seconds) not in (int, float)
            or not math.isfinite(seconds)
            or seconds < 0
            or type(row["reused"]) is not bool
        ):
            raise ValueError(f"{label}: invalid render metadata")
        name = digest(encode(row["provenance"])) + ".json"
        path = cache / row["key"] / name
        if not path.is_file() or path.read_bytes() != encode(receipt):
            raise ValueError(f"{label}: missing or mismatched Core receipt")
    return rows


def compare(cache, rows, movie):
    knots = d.camera()["camera_knots"]
    evidence = []
    with closing(d.pixels(movie)) as decoded:
        for row in rows:
            f = row["frame"]
            item = {k: row[k] for k in ("frame", "witness", "key", "sha256", "pixels")}
            item["part"] = row["provenance"]["part"]
            evidence.append(item)
            if row["witness"]:
                continue
            try:
                rgb = d.decode(cache / row["key"] / "linear.exr", row)
                source = d.yuv(d.grade(rgb, knots[2 * f + 1]["exposure"]))
                actual = next(decoded, None)
                if actual is None:
                    raise ValueError("missing decoded picture")
                errors = d.plane_errors(source, actual)
                if max(errors) > 3:
                    raise ValueError(f"Y/Cb/Cr MAE {errors} exceeds 3 codes")
                item.update(graded=digest(source), decoded=digest(actual), mae=errors)
            except (ValueError, RuntimeError, OSError) as exc:
                raise ValueError(f"frame {f}: {exc}") from exc
        if next(decoded, None) is not None:
            raise ValueError("extra decoded picture")
    return evidence


def audit(cache, log, master, first, stop, movie, spp, seed=15, batch=1):
    job = r.plan((first, stop))
    cut = d.resolve(d.read(d.SOURCE), source=d.SOURCE.name)
    equal("revision", job["revision"], cut["revision"])
    rate = cut["sample_rate_hz"]
    pcm, interval = d.soundtrack(master, cut, first, stop)
    with (cache / ".lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        spec = r.manifest(job, spp, seed, batch)
        spec["shared"]["renderer"] = r.Timeouts(r.DEFAULT_TIMEOUT, 0).identity("audit")
        rows = receipts(cache, log, spec)
        before = checksum(movie)
        d.probe(
            movie,
            stop - first,
            Fraction(*cut["fps"]),
            interval[1] - interval[0],
            first=first,
            rate_hz=rate,
        )
        decoded = subprocess.check_output(
            d.FF + ["-i", movie, "-vn", "-f", "s24le", "-"]
        )
        if decoded != pcm:
            offset = next(
                (i for i, (a, b) in enumerate(zip(pcm, decoded)) if a != b),
                min(len(pcm), len(decoded)),
            )
            raise ValueError(
                f"decoded PCM {interval} differs at absolute sample {interval[0] + offset // 6}"
            )
        pictures = compare(cache, rows, movie)
        equal("movie changed during audit", before, checksum(movie))
    content = {
        "version": 1,
        "render": spec,
        "duration_seconds": cut["duration_seconds"],
        "pictures": pictures,
        "audio": {
            "master": d.MASTER,
            "sample_rate_hz": rate,
            "samples": interval,
            "pcm": digest(decoded),
        },
    }
    return {
        "content": content,
        "content_sha256": digest(encode(content)),
        "movie_sha256": before,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "log", "master", "first", "stop", "movie"):
        parser.add_argument(name, type=int if name in ("first", "stop") else Path)
    parser.add_argument("--spp", "--samples", type=int, required=True)
    parser.add_argument("--seed", type=int, default=15)
    parser.add_argument("--batch", type=int, default=1)
    args = parser.parse_args()
    try:
        print(encode(audit(**vars(args))).decode())
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        OSError,
        ArithmeticError,
        EOFError,
        wave.Error,
        subprocess.SubprocessError,
    ) as exc:
        parser.error(f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
