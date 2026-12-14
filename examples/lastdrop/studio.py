"""The Last Drop opening as four stems: music, effects, ambience and reverb, beside the mix they add up to.

The initial export renders R0.3's Leaf and R0.4's Foley once. R0.4 already supplied isolated effects and
ambience, with one stereo music track. Here dry music and the hall return are independently editable too.
Both versions use the same four pre-master stem files and clay picture. B raises only effects by 6 dB.

Cues come from the Cinema export through Director's Clock (`python3 -S run.py export DIR`): leaf release at
384,000, first underside contact at 518,000 and the drop.impact marker at 528,000, the music's landing. They are
the clay animatic's, provisional until Director exports The Last Drop. They are not the Motion phase's contact.
"""

import argparse
import hashlib
import json
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np

import cue
import foley
from climb import CLOCK
from resonance import write
from resonance import studio

RATE, SECONDS = foley.RATE, foley.SECONDS
HERE = Path(__file__).resolve().parent
PICTURE = HERE / "proof" / "leaf.mp4"
EDIT = ("effects", 6.0)  # stem, dB: the single controlled change
KNOT = 1000  # samples per exported knot, 48 knots per second


def cues(motion):
    """foley.cues, with each position also taken through Director's Clock for The Last Drop."""
    if Path(motion).name != "motion.json":
        raise ValueError("the clay picture requires Cinema motion.json")
    c = foley.cues(motion)
    times = {"release": Fraction(c["release"] // KNOT, 48), "contact": Fraction(c["contact"] // KNOT, 48),
             "centre": Fraction(11)}  # drop.impact marker, [11, 1] seconds
    director = {k: CLOCK.position(t) for k, t in times.items()}
    if any(director[k]["cue_sample"] != c[k] for k in times):
        raise ValueError(f"Director's Clock disagrees with the export: {director}")
    c["director"] = {k: {"seconds": str(times[k]), "frame": d["frame"], "sample": d["cue_sample"]}
                     for k, d in director.items()}
    return c


def render(c, seed=1):
    """The four stems and the bus, plus R0.4's baked track for comparison. The music gain is R0.4's: the Leaf clip
    level that R0.4 mixed the Foley against, fitted to the pre-master by least squares."""
    leaf = cue.render(cue.LEAF, seed)
    fx = foley.build(c, seed)
    baked_music, clip_db = foley.leaf_music(leaf)
    pre = leaf["premaster"]
    g = float(np.sum(baked_music * pre) / np.sum(pre * pre))
    stems = {"music": g * leaf["music"], "effects": fx["effects"], "ambience": fx["ambience"], "reverb": g * leaf["reverb"]}
    return {"stems": stems, "bus": g * pre + fx["mix"], "baked": baked_music + fx["mix"], "music_gain": g,
            "leaf_clip_gain_db": clip_db}


def sha(x):
    return hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()


def frames_md5(path):
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-c", "copy", "-f", "framemd5", "-"],
                         capture_output=True, check=True).stdout
    return hashlib.sha256(out).hexdigest()


def quarter_peak(x, at):
    """First frame within 50 ms before to 100 ms after `at` that reaches a quarter of the window's peak, from `at`."""
    w = np.abs(x[at - 2400:at + 4800]).max(axis=1)
    return int(np.flatnonzero(w >= 0.25 * w.max())[0]) - 2400


def encode(folder, name, x, picture=False):
    """24-bit WAV, 128 kb/s AAC and optionally the clay picture with that AAC; then measure the decode."""
    wav, m4a = folder / f"{name}.wav", folder / f"{name}.m4a"
    if np.max(np.abs(x)) >= 1:
        raise ValueError(f"{name} reaches full scale before PCM export")
    write(wav, x, RATE)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "128k", str(m4a)], check=True)
    aac = studio.decode(m4a)
    out = {"clip": m4a.name, "wav": studio.check_file(wav),
           "aac": {**studio.loudness(m4a), **studio.check(aac)},
           "aac_lag_samples": studio.lag(x, aac[:len(x)]), "aac_frames": len(aac)}
    if picture:
        mp4 = folder / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-y", "-i", str(PICTURE), "-i", str(m4a), "-map", "0:v:0",
                        "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", str(mp4)], check=True)
        out.update(movie=mp4.name, picture_framemd5_sha256=frames_md5(mp4),
                   movie_aac_frames=len(studio.decode(mp4)))
    return out, aac


def prove(motion, folder=None, clips=False):
    c = cues(motion)
    r = render(c)
    stems, bus = r["stems"], r["bus"]
    hit = c["contact"]
    report = {"cues": c["director"], "edit": {"stem": EDIT[0], "db": EDIT[1]},
              "music_gain": r["music_gain"], "music_gain_db": round(20 * np.log10(r["music_gain"]), 4),
              "leaf_clip_gain_db": r["leaf_clip_gain_db"],
              "stem_sha256_float64": {k: sha(v) for k, v in stems.items()}}
    d = r["bus"] - r["baked"]
    report["bus_vs_r04_baked_track"] = {"max_abs_difference": float(np.abs(d).max()),
                                        "worst_frame": int(np.abs(d).max(axis=1).argmax()),
                                        "difference_rms_db_re_bus": round(20 * np.log10(np.sqrt(np.mean(d * d)) /
                                                                                       np.sqrt(np.mean(bus * bus))), 2)}
    with tempfile.TemporaryDirectory() as scratch:
        out = Path(folder or scratch)
        report["export"] = studio.export(out, stems, bus, RATE, "stem")
        files = {k: Path(v) for k, v in report["export"].pop("files").items()}
        report["export"]["files"] = sorted(p.name for p in files.values()) + ["stem-bus-float64.wav"]
        report["stems"] = {k: studio.check(v) for k, v in stems.items()}
        report["stems"]["bus"] = studio.check(bus)
        # The editor's A/B: both rebuilt from the four float32 files, without calling the renderer.
        gain = 10 ** (EDIT[1] / 20)
        a, b = studio.remix(files), studio.remix(files, {EDIT[0]: gain})
        effects = studio.remix({EDIT[0]: files[EDIT[0]]})
        moved = np.flatnonzero(np.any(a != b, axis=1))
        sounding = np.flatnonzero(np.any(effects != 0, axis=1))
        music = studio.remix({"music": files["music"]})
        report["ab"] = {
            "b_minus_a_vs_scaled_stem_max_abs": float(np.abs(b - a - (gain - 1) * effects).max()),
            "a_vs_bus_max_abs": float(np.abs(a - bus).max()),
            "changed_frames": [int(moved[0]), int(moved[-1])], "effects_sounding_frames": [int(sounding[0]), int(sounding[-1])],
            "contact_2_to_16_khz_first_50_ms_dbfs": [foley.band_db(x, hit, hit + 2400, 2000, 16000) for x in (a, b)],
            "contact_effects_peak_dbfs": [studio.db(np.abs(x[hit:hit + 14400]).max()) for x in (effects, gain * effects)],
            "music_200_to_5000_hz_landing_800_ms_dbfs": foley.band_db(music, c["centre"], c["centre"] + 38400, 200, 5000),
            "reverb_recovery_max_abs": float(np.abs(a - studio.remix(files, {"reverb": 0}) -
                                                    studio.remix({"reverb": files["reverb"]})).max()),
        }
        report["tails"] = {"reverb_outlasts_music_seconds": round(
            (report["stems"]["reverb"]["tail"]["last_frame_above_floor"] -
             report["stems"]["music"]["tail"]["last_frame_above_floor"]) / RATE, 4)}
        if clips:
            out.mkdir(parents=True, exist_ok=True)
            enc, mixes = {}, []
            for name, x, pic in (("studio-a", a, True), ("studio-b", b, True)):
                enc[name], decoded = encode(out, name, x, pic)
                mixes.append(decoded)
            after = int(sounding[-1]) + 1
            report["ab"]["aac_difference_peak_after_effects_dbfs"] = studio.db(
                np.max(np.abs(mixes[1][after:] - mixes[0][after:])))
            lo, hi = round(9.5 * RATE), round(12 * RATE)
            edge = np.minimum(1, np.minimum(np.arange(hi - lo), np.arange(hi - lo)[::-1]) / (0.02 * RATE))[:, None]
            enc["studio-ab"], _ = encode(out, "studio-ab", np.concatenate([a[lo:hi] * edge, np.zeros((RATE // 2, 2)),
                                                                           b[lo:hi] * edge]))
            for name in studio.STEMS:
                enc[f"studio-{name}"], decoded = encode(out, f"studio-{name}", stems[name])
                if name == "effects":
                    enc["studio-effects"]["contact_quarter_peak_from_cue"] = {
                        "float64_stem": quarter_peak(stems[name], hit), "aac": quarter_peak(decoded, hit)}
            enc["picture"] = {"source": PICTURE.name, "framemd5_sha256": frames_md5(PICTURE)}
            report["clips"] = enc
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("motion", type=Path, help="motion.json from `python3 -S run.py export DIR`")
    ap.add_argument("--out", type=Path, help="keep the float32 stems here")
    ap.add_argument("--clips", action="store_true", help="also write and measure the A/B movies and stem clips in --out")
    args = ap.parse_args()
    if args.clips and not args.out:
        ap.error("--clips needs --out")
    report = prove(args.motion, args.out, args.clips)
    print(json.dumps(report, indent=1, allow_nan=False))
    if not report["export"]["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
