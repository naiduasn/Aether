"""Compare two backends' bench evidence against predeclared gates. Fails closed.

Reads <root>/<reference>/ and <root>/<candidate>/ stage files from bench.py,
re-verifies every sealed record and EXR, checks determinism within each
backend, then picture, temporal and speed gates across them. Writes
<root>/compare-<candidate>/ with report.json, CSVs, side-by-side stills and clips.
"""

import argparse
import csv
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from director.sync import read
from director.timeline import resolve
from director.verify import equal
from engine import core, linear

from ..excerpt import schedule
from ..production import CAMERA, camera, pose
from ..run import PIN, SOURCE, ranges
from ..temporal import CROPS
from .bench import PROFILES

# Predeclared before any CUDA measurement. Do not tune after seeing results.
GATES = {
    "linear_ratio": 0.01,  # mean |c - r| / max(mean |r|, 0.01), per frame and crop
    "luma_mae": 1.0,  # graded 8-bit-equivalent Rec.709 luma
    "luma_p99": 4.0,
    "temporal_mae": 2.0,  # decoded luma, |delta_c - delta_r| per transition
    "speedup": 5.0,  # summed warm fresh verified wall, reference / candidate
}
CROP = (640, 320)
# Scenario context only (TEMPORAL.md, proof/temporal). Never extrapolated here.
CONTEXT = {
    "m2_grid_rows": 124,
    "m2_grid_gpu_s": 2212.39,
    "m2_grid_wall_s": 2295.32,
    "m2_full_cut_estimate_h": 7.85,
    "full_cut_float_storage_gb": 27.44,
}
PER_PART = ("frame", "part", "shader", "pose", "seed", "spp", "executable", "build")


def lines(path):
    if not path.exists():
        raise ValueError(f"missing evidence {path}")
    rows = [json.loads(x) for x in path.read_text().splitlines()]
    if not rows:
        raise ValueError(f"empty evidence {path}")
    return rows


def audit(cache, rows, frames, w, h, spp, seed, shared):
    """Schedule, seals, keys, metadata, Core EXR structure, finiteness, digests."""
    cut = resolve(read(SOURCE), source=SOURCE.name)
    equal("revision", PIN, cut["revision"])
    schedule(ranges(cut), rows, frames)
    data = camera()
    images = {}
    for row in rows:
        f, part = row["frame"], row["provenance"]["part"]
        folder = cache / row["key"]
        record = json.loads((folder / "frame.json").read_bytes())
        equal("seal", record.pop("seal"), core.digest(core.encode(record)))
        key = record["key"]
        equal("key", row["key"], core.digest(core.encode(key)))
        equal("camera", CAMERA, row["provenance"]["camera"])
        equal("revision", PIN, row["provenance"]["revision"])
        equal("picture", cut["input_sha256"]["aether"], key["picture"])
        equal("pose", core.digest(pose(data, f)), key["pose"])
        equal("settings", (f, part, spp, seed, w, h, "0"),
              tuple(key[k] for k in ("frame", "part", "spp", "seed", "width", "height", "shutter")))
        equal("shader", shared.setdefault(("shader", part), key["shader"]), key["shader"])
        common = {k: v for k, v in key.items() if k not in PER_PART}
        equal("shared inputs", shared.setdefault("common", common), common)
        pixels, checksum = linear.read(folder / "linear.exr", w, h)
        equal("file", record["sha256"], checksum)
        equal("file row", row["sha256"], checksum)
        equal("pixels", row["pixels"], core.digest(pixels))
        rgb = np.frombuffer(pixels, np.float32).reshape(h, 3, w)[:, ::-1].transpose(0, 2, 1)
        ident = (f, row["witness"])
        if ident in images:
            raise ValueError(f"duplicate row {ident}")
        images[ident] = (row, key, rgb)
    return images


def hashes(rows):
    out = {}
    for r in rows:
        ident = (r["frame"], r["witness"])
        if ident in out:
            raise ValueError(f"duplicate row {ident}")
        out[ident] = (r["key"], r["pixels"], r["sha256"])
    return out


def grade(a, exposure):
    """inspect_linear.view for any raster: the existing tracked-exposure grade."""
    h, w = a.shape[:2]
    y, x = np.ogrid[:h, :w]
    r2 = ((x + 0.5 - w / 2) ** 2 + (y + 0.5 - h / 2) ** 2) / w**2
    c = a * np.array([0.91, 1, 1.14], np.float32) * exposure
    c *= (0.87 - 0.65 * r2).astype(np.float32)[:, :, None]
    c = c * (2.51 * c + 0.03) / (c * (2.43 * c + 0.59) + 0.14)
    return np.rint(65535 * np.clip(c, 0, 1) ** (1 / 2.2)).astype("<u2")


def luma8(g):
    return (g.astype(np.float64) / 257) @ np.array([0.2126, 0.7152, 0.0722])


def windows(w, h):
    s = w / 1920
    out = {"full": (slice(None), slice(None))}
    for name, (x, y) in CROPS.items():
        x, y, cw, ch = (round(v * s) for v in (x, y, *CROP))
        out[name] = (slice(y, y + ch), slice(x, x + cw))
    return out


def picture(ref, cand, exposure):
    h, w = ref.shape[:2]
    lr, lc = luma8(grade(ref, exposure)), luma8(grade(cand, exposure))
    m = {}
    for name, win in windows(w, h).items():
        r, c = ref[win], cand[win]
        d = np.abs(lc[win] - lr[win])
        m[name] = {
            "linear_ratio": float(np.abs(c - r).mean() / max(np.abs(r).mean(), 0.01)),
            "luma_mae": float(d.mean()),
            "luma_p99": float(np.percentile(d, 99)),
        }
    base = max(np.abs(ref).mean(), 0.01)
    m["orientation"] = {
        "as_is": m["full"]["linear_ratio"],
        "flip_v": float(np.abs(cand[::-1] - ref).mean() / base),
        "flip_h": float(np.abs(cand[:, ::-1] - ref).mean() / base),
    }
    o = m["orientation"]
    ok = o["as_is"] < min(o["flip_v"], o["flip_h"]) and np.isfinite(cand).all()
    for name in windows(w, h):
        ok &= all(m[name][k] <= GATES[k] for k in ("linear_ratio", "luma_mae", "luma_p99"))
    m["pass"] = bool(ok)
    return m


def encode(graded, output):
    """excerpt._encode for any raster: graded RGB48 -> 10-bit H.264 at 24 fps."""
    h, w = graded[0].shape[:2]
    cmd = ["ffmpeg", "-n", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s",
           f"{w}x{h}", "-r", "24", "-i", "-", "-an", "-c:v", "libx264", "-threads", "4",
           "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p10le", str(output)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        with proc.stdin as stream:
            for g in graded:
                stream.write(g.tobytes())
        equal("encoder", 0, proc.wait())


def decode_luma(path, w, h, count):
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo",
                                   "-pix_fmt", "gray16le", "-"])
    equal(f"decoded frames {path.name}", count * w * h * 2, len(raw))
    return np.frombuffer(raw, "<u2").reshape(count, h, w).astype(np.float64) / 257


def timings(root, backend, stage):
    """Measured times for one stage. Unavailable values stay None."""
    summary = json.loads((root / backend / f"{stage}.json").read_text())
    rows = lines(root / backend / f"{stage}.jsonl")
    fresh = [r for r in rows if not r["reused"]]
    t = {
        "process_wall_s": summary.get("wall"),
        "peak_rss_bytes": summary.get("peak_rss_bytes"),
        "rows": len(rows),
        "fresh": len(fresh),
        "row_wall_s": sum(r["seconds"] for r in rows),
        "exr_bytes": summary["exr_bytes"],
    }
    if backend == "metal":
        log = (root / backend / f"{stage}.err").read_text().splitlines()
        gpu = [float(x.split()[1]) for x in log if x.startswith("GPU ")]
        equal(f"{stage} GPU lines", len(fresh), len(gpu))
        t.update(kernel_s=sum(gpu), compile_s=None, mips_upload_s=None, readback_s=None,
                 exr_verify_s=None, device_bytes=None,
                 note="Metal compiles, uploads and mips inside each host process")
    else:
        hosts = [r["host"] for r in fresh]
        t.update(
            kernel_s=sum(x["kernel"] for x in hosts),
            compile_s=sum(r.get("compile_seconds", 0.0) for r in rows),
            mips_upload_s=sum(x["mips"] + x["upload"] for x in hosts),
            readback_s=sum(x["readback"] + x["write"] for x in hosts),
            exr_verify_s=sum(r["verify_seconds"] for r in rows),
            device_bytes=max((x["device_bytes"] for x in hosts), default=None),
        )
        if backend == "cpu":
            t["device_bytes"] = None
    if t["fresh"] and t["process_wall_s"]:
        t["verified_frames_per_hour"] = 3600 * t["fresh"] / t["process_wall_s"]
    return t


def backend_evidence(root, backend, profile):
    """All stages for one backend, cross-checked for exact determinism."""
    p = PROFILES[profile]
    w, h = 960 * p["scale"], 402 * p["scale"]
    stills, spp = p["stills"]
    clips, clip_spp = p["clips"]
    base = root / backend
    shared = {}
    stage_rows = {s: lines(base / f"{s}.jsonl") for s in ("cold", "warm", "repeat", "batch", "verify")}
    stage_rows["recover"] = lines(base / "recover-resume.jsonl")
    interrupted = lines(base / "recover.jsonl")
    images = audit(base / "warm", stage_rows["warm"], stills, w, h, spp, p["seed"], shared)
    want = hashes(stage_rows["warm"])
    checks = {}
    for s, rows in stage_rows.items():
        if s != "warm":
            cache = base / {"verify": "warm"}.get(s, s)
            audit(cache, rows, stills, w, h, spp, p["seed"], dict(shared))
        equal(f"{s} hashes", want, hashes(rows))
        reused = [r["reused"] for r in rows]
        if s in ("cold", "warm", "repeat", "batch"):
            equal(f"{s} fresh", False, any(reused))
        if s == "verify":
            equal("verify reused", True, all(reused))
        checks[s] = "exact"
    if not interrupted or any(r["reused"] for r in interrupted):
        raise ValueError("recover: expected fresh rows before the interruption")
    equal("recover reused committed rows", True,
          sum(r["reused"] for r in stage_rows["recover"]) >= len(interrupted))
    equal("batch provenance", [2] * len(stage_rows["batch"]),
          [r["provenance"]["batch"] for r in stage_rows["batch"]])
    clip_rows = lines(base / "clips.jsonl")
    flat = [f for clip in clips for f in clip]
    clip_images = audit(base / "clips", clip_rows, flat, w, h, clip_spp, p["seed"], {})
    return {"images": images, "clips": clip_images, "checks": checks, "shared": shared,
            "timing": {s: timings(root, backend, s) for s in ("cold", "warm", "verify", "batch")},
            "size": (w, h)}


def compare(root, reference, candidate, profile, price=None, returned=None):
    if reference == candidate:
        raise ValueError("reference and candidate must be different backends")
    out = root / f"compare-{candidate}"
    out.mkdir()
    ref = backend_evidence(root, reference, profile)
    cand = backend_evidence(root, candidate, profile)
    w, h = ref["size"]
    for part in ("motion", "world", "atmosphere"):
        equal(f"generated Metal {part}", ref["shared"].get(("shader", part)),
              cand["shared"].get(("shader", part)))
    for k in ("picture", "fps", "width", "height", "channels", "sampler",
              "shutter", "volume", "adapter", "format", "driver"):
        equal(f"metadata {k}", ref["shared"]["common"][k], cand["shared"]["common"][k])
    knots = camera()["camera_knots"]
    report = {"profile": profile, "reference": reference, "candidate": candidate,
              "gates": GATES, "context": CONTEXT, "stills": {}, "clips": {}}
    equal("still rows", sorted(ref["images"]), sorted(cand["images"]))
    rows = []
    for ident in sorted(ref["images"]):
        f, witness = ident
        _, rkey, a = ref["images"][ident]
        _, ckey, b = cand["images"][ident]
        equal("pose", rkey["pose"], ckey["pose"])
        exposure = knots[2 * f + 1]["exposure"]
        m = picture(a, b, exposure)
        report["stills"][f"{f}{'w' if witness else ''}"] = m
        rows.append([f, int(witness), rkey["part"], m["full"]["linear_ratio"],
                     m["full"]["luma_mae"], m["full"]["luma_p99"],
                     max(m[c]["linear_ratio"] for c in CROPS), m["pass"]])
        sheet(a, b, exposure, out / f"still-{f}{'w' if witness else ''}.jpg")
    with (out / "stills.csv").open("x", newline="") as file:
        csv.writer(file, lineterminator="\n").writerows(
            [["frame", "witness", "part", "linear_ratio", "luma_mae", "luma_p99",
              "worst_crop_linear_ratio", "pass"], *rows])

    clips, _ = PROFILES[profile]["clips"]
    temporal_rows = []
    for clip in clips:
        movies = {}
        for name, ev in ((reference, ref), (candidate, cand)):
            graded = [grade(ev["clips"][(f, False)][2], knots[2 * f + 1]["exposure"]) for f in clip]
            movies[name] = out / f"clip-{clip[0]}-{name}.mp4"
            encode(graded, movies[name])
        lr = decode_luma(movies[reference], w, h, len(clip))
        lc = decode_luma(movies[candidate], w, h, len(clip))
        deltas = [float(np.abs(np.diff(lc, axis=0)[t] - np.diff(lr, axis=0)[t]).mean())
                  for t in range(len(clip) - 1)]
        frames = {f: picture(ref["clips"][(f, False)][2], cand["clips"][(f, False)][2],
                             knots[2 * f + 1]["exposure"]) for f in clip}
        ok = max(deltas) <= GATES["temporal_mae"] and all(m["pass"] for m in frames.values())
        report["clips"][str(clip[0])] = {"frames": clip, "delta_mae": deltas, "pass": ok,
                                         "per_frame": frames}
        temporal_rows += [[clip[0], clip[t], clip[t + 1], d] for t, d in enumerate(deltas)]
        subprocess.run(["ffmpeg", "-n", "-v", "error", "-i", str(movies[reference]), "-i",
                        str(movies[candidate]), "-filter_complex", "hstack=inputs=2",
                        "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p10le",
                        str(out / f"clip-{clip[0]}-side-by-side.mp4")], check=True)
    with (out / "clips.csv").open("x", newline="") as file:
        csv.writer(file, lineterminator="\n").writerows(
            [["clip", "from", "to", "delta_luma_mae"], *temporal_rows])

    rt, ct = ref["timing"], cand["timing"]
    speed = rt["warm"]["process_wall_s"] / ct["warm"]["process_wall_s"]
    report["timing"] = {reference: rt, candidate: ct}
    report["speedup_warm"] = speed
    report["speedup_cold"] = rt["cold"]["process_wall_s"] / ct["cold"]["process_wall_s"]
    report["determinism"] = {reference: ref["checks"], candidate: cand["checks"]}
    report["cost"] = (
        {"price_per_hour": price,
         "warm_cost": price * ct["warm"]["process_wall_s"] / 3600,
         "cold_cost": price * ct["cold"]["process_wall_s"] / 3600,
         "per_verified_frame": price * ct["warm"]["process_wall_s"] / 3600 / ct["warm"]["fresh"]}
        if price else "unavailable: owner supplies the measured hourly price")
    exr = ct["warm"]["exr_bytes"]
    report["return"] = {
        "bench_exr_bytes": exr,
        "measured_seconds": returned,
        "measured_mb_per_s": exr / 1e6 / returned if returned else None,
        "note": "Measured bench bytes only. The 27.44 GB full-cut figure is context, "
                "not extrapolated.",
    }
    picture_ok = all(m["pass"] for m in report["stills"].values())
    temporal_ok = all(c["pass"] for c in report["clips"].values())
    report["verdict"] = {
        "picture": picture_ok,
        "temporal": temporal_ok,
        "recovery": True,  # every determinism check above raised on mismatch
        "speed": speed >= GATES["speedup"] if profile == "matched" else "not a CUDA gate",
        "visual_review": "required: inspect still-*.jpg and clip-*-side-by-side.mp4",
    }
    speed_ok = report["verdict"]["speed"] is True or profile != "matched"
    report["pass"] = bool(picture_ok and temporal_ok and speed_ok)
    with (out / "report.json").open("x") as file:
        json.dump(report, file, indent=1, allow_nan=False)
    return report


def sheet(a, b, exposure, path):
    """Reference | candidate | 8x graded difference, half size."""
    ga, gb = ((grade(x, exposure) >> 8).astype(np.uint8) for x in (a, b))
    diff = np.clip(np.abs(ga.astype(int) - gb.astype(int)) * 8, 0, 255).astype(np.uint8)
    strip = np.concatenate([ga, gb, diff], axis=1)
    image = Image.fromarray(strip).resize((strip.shape[1] // 2, strip.shape[0] // 2))
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".jpg", delete=False) as tmp:
        image.save(tmp, quality=92)
    Path(tmp.name).rename(path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--reference", default="metal")
    p.add_argument("--candidate", default="cuda")
    p.add_argument("--profile", default="matched", choices=PROFILES)
    p.add_argument("--price-per-hour", type=float)
    p.add_argument("--return-seconds", type=float, help="measured download of bench EXRs")
    a = p.parse_args()
    report = compare(a.root, a.reference, a.candidate, a.profile, a.price_per_hour,
                     a.return_seconds)
    print(json.dumps({k: report[k] for k in ("verdict", "speedup_warm", "speedup_cold", "pass")},
                     indent=1))
    if not report["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
