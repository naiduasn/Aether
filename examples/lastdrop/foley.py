"""The Last Drop opening without music: a quiet leaf, the falling bead and its stream impact, on the Cinema clock.

For Motion, pass trajectory.json to render from the checked centroid path and its first-touch marker.
For the original clay proof, cues come from the bead's path in the Cinema export (`python3 -S run.py export DIR`), checked against its sidecar:
  leaf.release  sample 384,000  last knot before the bead starts to fall (knot 384, 8 s)
  bead.contact  sample 518,000  first knot with the bead's underside at or below the water (knot 518)
  centre        sample 528,000  drop.impact marker, the centre reaching the water: the music's landing, no Foley
All three are provisional until Director exports The Last Drop. The slide and fall layers follow the exported
speed of the bead. Effects and ambience render to separate stems. --prove DIR writes the report and clips.
"""

import argparse
import copy
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfiltfilt
import cue
from check import motion as checked_motion
from resonance import At, Mixer, env, flow, impact, noise, rain, rustle, stream, thunder, time, wind, write

RATE, SECONDS = 48000, 16
RELEASE, CONTACT, CENTRE = 384000, 518000, 528000
BEAD = 1.35e-3  # radius, metres, from Cinema
GROUND = 6371000.0
HERE = Path(__file__).resolve().parent
AUDITION_DB = 8  # standalone clips only; the music comparison keeps film level

# event: stem, pan, gain and synthesis settings. Stable IDs key each random stream.
PARAMS = {
    "leaf.slide": {"stem": "effects", "gain": 0.004},
    "leaf.release": {"stem": "effects", "gain": 0.16, "intensity": 0.35, "seconds": 0.8},
    "bead.fall": {"stem": "effects", "gain": 0.006},
    "bead.contact": {"stem": "effects", "gain": 0.32, "intensity": 0.6},
    "stream.flow": {"stem": "ambience", "gain": 0.07, "intensity": 0.35},
    "air.breeze": {"stem": "ambience", "gain": 0.05, "intensity": 0.2},
}


def cues(motion):
    """Release, contact and centre samples and per-sample slide and fall speeds (m/s) from Cinema or Motion."""
    if Path(motion).name == "trajectory.json":
        # Opt-in Motion take. Keep the original Cinema proof independent.
        sys.path.insert(0, str(HERE.parents[1]))
        try:
            from examples.motion.trajectory import foley_cues
        finally:
            sys.path.pop(0)
        return foley_cues(Path(motion).parent, SECONDS)
    if Path(motion).name != "motion.json":
        raise ValueError("expected Cinema motion.json or Motion trajectory.json")
    m = checked_motion(Path(motion).parent)
    iv = m["paths"]["drop"]["intervals"]
    knots = np.array([iv[0][2]] + [i[3] for i in iv])
    step = RATE * iv[0][1][0] // iv[0][1][1]  # samples per knot, exact
    y = knots[:, 1] - GROUND
    falling = np.flatnonzero(y < y[0])
    release = int(falling[0] - 1) * step
    contact = int(np.flatnonzero(y - BEAD <= 0)[0]) * step
    num, den = m["markers"]["drop.impact"]
    centre = RATE * num // den
    if (release, contact, centre) != (RELEASE, CONTACT, CENTRE):
        raise ValueError("unexpected cue times for this opening")
    speed = np.abs(np.diff(knots, axis=0)) * RATE / step
    mid = (np.arange(len(speed)) + 0.5) * step
    at = np.arange(SECONDS * RATE)
    if not speed[:release // step, 0].any():
        raise ValueError("expected a moving bead before release")
    return {"release": release, "contact": contact, "centre": centre,
            "slide_speed": np.interp(at, mid, speed[:, 0]), "fall_speed": np.interp(at, mid, speed[:, 1])}


def build(c, seed=1, params=PARAMS, tap=None):
    """Stems and isolated contributions. tap(event, first_sample, pair) sees each as summed."""
    mixer = Mixer(SECONDS, RATE)
    stems = {"effects": mixer.bus(), "ambience": mixer.bus()}
    n, rel, hit = mixer.n, c["release"], c["contact"]

    def add(event, at, x, pan=0.0):
        p = params[event]
        mixer.tap = tap and (lambda bus, a, pair, send: tap(event, a, pair))
        mixer.add(At(at), x, p["gain"], pan, send=0, bus=stems[p["stem"]])

    rng = lambda event: stream(seed, event, "foley")
    # The bead creeps along the leaf: a faint contact hiss that follows its exported slide speed.
    s = c["slide_speed"][:rel]
    add("leaf.slide", 0, noise(rng("leaf.slide"), s, 1800, 5200, RATE) * (s / s.max()) * env(time(rel / RATE, RATE), 0.5, 0.05))
    # The leaf springs back as the bead leaves it.
    p = params["leaf.release"]
    add("leaf.release", rel, rustle(rng("leaf.release"), p["seconds"], p["intensity"], RATE), -0.1)
    # Air past the falling bead, following its exported vertical speed squared, gone by first contact.
    f = c["fall_speed"][rel:hit]
    add("bead.fall", rel, noise(rng("bead.fall"), f, 700, 4200, RATE) * (f / f.max()) ** 2
        * env(time(len(f) / RATE, RATE), 0.05, 0.004))
    # Contact: the splash and bubble start on the first underside contact, not on the centre crossing.
    add("bead.contact", hit, impact(rng("bead.contact"), "water", params["bead.contact"]["intensity"], 1.0, RATE))
    fade = env(time(SECONDS, RATE), 1.5, 0.02)[:, None]  # same 1.5 s fade-in as the music
    for event, make in (("stream.flow", flow), ("air.breeze", wind)):
        add(event, 0, make(rng(event), SECONDS, params[event]["intensity"], RATE) * fade)
    mixer.tap = None
    stems["mix"] = stems["effects"] + stems["ambience"]
    return stems


def palette(seed=1):
    """The full palette, one sound at a time, 34 s: leaf then water impacts at three intensities, light rain on
    leaves, heavy rain on water, gusting wind, distant then near thunder."""
    mixer = Mixer(34, RATE)
    k = 0
    for surface in ("leaf", "water"):
        for g in (0.2, 0.5, 0.9):
            mixer.add(0.4 + 0.6 * k, impact(stream(seed, f"palette.{surface}.{g}", "foley"), surface, g), 0.3, send=0)
            k += 1
    for at, d, gain, event, make in ((4.5, 5, 0.6, "palette.rain.leaf", lambda r, d: rain(r, d, 0.3, "leaf")),
                                     (10, 5, 0.45, "palette.rain.water", lambda r, d: rain(r, d, 0.9, "water")),
                                     (15.5, 8, 0.45, "palette.wind", lambda r, d: wind(r, d, 0.7)),
                                     (24, 4.5, 0.6, "palette.thunder.far", lambda r, d: thunder(r, d, 0.3)),
                                     (28.5, 5.5, 0.6, "palette.thunder.near", lambda r, d: thunder(r, d, 1.0))):
        mixer.add(at, make(stream(seed, event, "foley"), d) * env(time(d, RATE), 0.05, 0.3)[:, None], gain, send=0)
    return mixer.dry


# ---- proof ----------------------------------------------------------------------------------------------------

def db(x):
    return round(20 * float(np.log10(max(float(x), 1e-12))), 2)


def onset(x, cue):
    """Attack of an isolated signal relative to its cue. Instantaneous: first nonzero sample and first sample
    at -20 and -6 dB of the peak magnitude. Centred 5 ms RMS, as R0.3 measured the piano: first sample at -20 dB
    of its maximum; a centred window rises up to 120 samples before the sound does."""
    a = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    peak = a.max()
    w = round(0.005 * RATE)
    rms = np.sqrt(np.convolve(a * a, np.ones(w) / w, mode="same"))
    first = lambda v, level: int(np.flatnonzero(v >= level)[0]) - cue
    return {"first_nonzero": first(a, 1e-300), "minus_20_db": first(a, 0.1 * peak), "minus_6_db": first(a, 0.5 * peak),
            "peak": int(a.argmax()) - cue, "rms_5ms_minus_20_db": first(rms, 0.1 * rms.max())}


def continuity(x, start=round(1.6 * RATE)):
    """Sustained-sound checks after the fade-in. Largest change in 50 ms RMS between adjacent blocks, and the
    largest normalized autocorrelation of the mono signal at lags from 0.1 s to half the span: a looped
    recording repeats and scores near 1 at the loop period."""
    m = x[start:].mean(axis=1)
    b = round(0.05 * RATE)
    blocks = np.sqrt((m[: len(m) // b * b].reshape(-1, b) ** 2).mean(axis=1))
    spec = np.fft.rfft(m - m.mean(), 2 * len(m))
    ac = np.fft.irfft(spec * np.conj(spec))[: len(m)]
    ac /= ac[0]
    lags = slice(round(0.1 * RATE), len(m) // 2)
    lag = int(np.argmax(ac[lags])) + lags.start
    return {"block_rms_step_max_db": round(float(np.abs(np.diff(20 * np.log10(blocks))).max()), 2),
            "autocorrelation_max": round(float(ac[lag]), 4), "autocorrelation_max_lag_s": round(lag / RATE, 3)}


def balance(x):
    """L - R RMS in dB, inter-channel correlation and the RMS change when folded to mono (L + R) / 2."""
    l, r = x[:, 0], x[:, 1]
    rl, rr = np.sqrt(np.mean(l * l)), np.sqrt(np.mean(r * r))
    mono = np.sqrt(np.mean(((l + r) / 2) ** 2))
    return {"left_minus_right_db": round(20 * np.log10(rl / rr), 2),
            "correlation": round(float(np.mean(l * r) / (rl * rr)), 3),
            "mono_fold_db": round(20 * np.log10(mono / np.sqrt((rl * rl + rr * rr) / 2)), 2)}


def band_db(x, a, b, lo, hi):
    """Filter the full mono fold before measuring RMS over [a, b).

    Cropping first creates discontinuities that leak bass into the splash band.
    Forward-backward filtering is for band levels only. Measure cue timing on raw samples.
    """
    mono = x.mean(axis=1) if x.ndim == 2 else x
    sos = butter(6, (lo, hi), btype="bandpass", fs=RATE, output="sos")
    band = sosfiltfilt(sos, mono)
    return db(np.sqrt(np.mean(band[a:b] ** 2)))


def render_parts(c, seed=1, params=PARAMS):
    parts = {}
    stems = build(c, seed, params, tap=lambda e, a, pair: parts.__setitem__(e, (a, pair.copy())))
    return stems, parts


def sha(x):
    return hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()


def edit_report(c, base, parts):
    """Raise the stream impact's intensity from 0.6 to 1.0 and nothing else."""
    params = copy.deepcopy(PARAMS)
    params["bead.contact"]["intensity"] = 1.0
    stems, edited = render_parts(c, 1, params)
    d = np.abs(stems["mix"] - base["mix"]).max(axis=1)
    changed = np.flatnonzero(d > 0)
    a, b = c["contact"], c["contact"] + round(0.3 * RATE)
    same = [e for e in parts if e != "bead.contact" and parts[e][0] == edited[e][0]
            and np.array_equal(parts[e][1], edited[e][1])]
    return {
        "edit": "bead.contact intensity 0.6 -> 1.0",
        "first_changed_sample": int(changed[0]), "last_changed_sample": int(changed[-1]),
        "unchanged_events": sorted(same), "ambience_stem_identical": bool(np.array_equal(stems["ambience"], base["ambience"])),
        "mix_identical_outside_change": bool(np.array_equal(stems["mix"][:a], base["mix"][:a]) and
                                             np.array_equal(stems["mix"][b:], base["mix"][b:])),
        "contact_peak_dbfs": [db(np.abs(base["effects"][a:b]).max()), db(np.abs(stems["effects"][a:b]).max())],
        "mix_rms_first_300_ms_dbfs": [db(np.sqrt(np.mean(base["mix"][a:b] ** 2))), db(np.sqrt(np.mean(stems["mix"][a:b] ** 2)))],
        "mix_6_to_16_khz_first_50_ms_dbfs": [band_db(base["mix"], a, a + 2400, 6000, 16000),
                                             band_db(stems["mix"], a, a + 2400, 6000, 16000)],
    }, stems


def lufs(path):
    log = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True, check=True).stderr
    summary = log[log.rindex("Summary:"):]
    value = lambda key: float(summary.split(key)[1].split()[0])
    return value("I:"), value("Peak:")


def decode(path):
    return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar",
                                         str(RATE), "-"], capture_output=True, check=True).stdout,
                         "<f4").reshape(-1, 2).astype(np.float64)


def leaf_music(leaf=None):
    """R0.3's Leaf seed 1 master at its clip gain, with 20 ms edge fades, exactly as proof/lastdrop-leaf-seed1.m4a.
    leaf: an existing cue.render(cue.LEAF, 1) to reuse instead of rendering again."""
    report = json.loads((HERE / "proof" / "report.json").read_text())
    gain = next(r["gain_db"] for r in report["clips"] if r["clip"] == "lastdrop-leaf-seed1.m4a")
    # Composer reads its packed 24-bit master before applying the clip fade and gain.
    with io.BytesIO() as wav:
        sf.write(wav, (leaf or cue.render(cue.LEAF, 1))["master"], RATE, format="WAV", subtype="PCM_24")
        wav.seek(0)
        x, _ = sf.read(wav)
    fade = np.minimum(1, np.minimum(np.arange(len(x)), np.arange(len(x))[::-1]) / (0.02 * RATE))[:, None]
    return x * fade * 10 ** (gain / 20), gain


def encode(folder, name, x):
    wav = folder / f"{name}.wav"
    write(wav, x, RATE)
    m4a = folder / f"{name}.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "128k", str(m4a)], check=True)
    loud, peak = lufs(wav)
    return {"clip": m4a.name, "seconds": round(len(x) / RATE, 3), "lufs": loud, "true_peak_dbtp": peak,
            "aac_true_peak_dbtp": lufs(m4a)[1], "samples_at_full_scale": int((np.abs(x) >= 1).sum())}


def prove(motion, clips=None, music=True):
    c = cues(motion)
    report = {"band_measurement": "mono fold, full-track Butterworth order 6 bandpass forward and backward, then window RMS",
              "cues": {k: c[k] for k in ("release", "contact", "centre")},
              "cues_match_constants": (c["release"], c["contact"], c["centre"]) == (RELEASE, CONTACT, CENTRE)}
    base, parts = render_parts(c)
    again, _ = render_parts(c)
    seed2, parts2 = render_parts(c, 2)
    report["repeat"] = {k: sha(base[k]) == sha(again[k]) for k in ("effects", "ambience", "mix")}
    report["stem_sha256"] = {k: sha(base[k]) for k in ("effects", "ambience")}
    cue_of = {"leaf.slide": 0, "leaf.release": c["release"], "bead.fall": c["release"], "bead.contact": c["contact"]}
    iso = lambda p: np.pad(p[1], ((p[0], SECONDS * RATE - p[0] - len(p[1])), (0, 0)))
    report["attacks"] = {e: onset(iso(parts[e]), cue) for e, cue in cue_of.items()}
    report["attacks"]["bead.contact"]["first_nonzero_from_centre"] = parts["bead.contact"][0] - c["centre"]
    report["attacks_seed_2"] = {e: onset(iso(parts2[e]), cue) for e, cue in cue_of.items()}
    report["seed_2_changes_every_event"] = all(not np.array_equal(parts[e][1], parts2[e][1]) for e in parts)
    fall = iso(parts["bead.fall"])
    report["bead_fall_last_nonzero"] = int(np.flatnonzero(np.abs(fall).max(axis=1) > 0)[-1]) - c["contact"]
    report["continuity"] = {e: continuity(iso(parts[e])) for e in ("stream.flow", "air.breeze")}
    report["continuity"]["ambience"] = continuity(base["ambience"])
    looped = base["ambience"].copy()
    span = round(1.6 * RATE), round(1.6 * RATE) + 4 * RATE
    for k in range(span[1], len(looped), 4 * RATE):  # control: the same ambience with a 4 s loop
        looped[k:k + 4 * RATE] = base["ambience"][span[0]:span[0] + min(4 * RATE, len(looped) - k)]
    report["continuity"]["control_4_s_loop"] = continuity(looped)
    report["edit"], edited = edit_report(c, base, parts)
    report["levels"] = {k: {"peak_dbfs": db(np.abs(v).max()), "samples_at_full_scale": int((np.abs(v) >= 1).sum()),
                            "rms_dbfs": db(np.sqrt(np.mean(v ** 2)))} for k, v in base.items()}
    report["balance"] = {k: balance(v) for k, v in base.items()}
    if music:
        leaf, gain = leaf_music()
        both = leaf + base["mix"]
        a, b = c["centre"], c["centre"] + round(0.8 * RATE)
        h = c["contact"]
        report["leaf_seed_1"] = {
            "music_clip_gain_db": gain,
            "balance": {"music": balance(leaf), "foley": balance(base["mix"]), "both": balance(both)},
            "piano_landing_0_to_800_ms_200_to_5000_hz_dbfs": {"music": band_db(leaf, a, b, 200, 5000),
                                                              "foley": band_db(base["mix"], a, b, 200, 5000)},
            "first_contact_0_to_50_ms_2_to_16_khz_dbfs": {"music": band_db(leaf, h, h + 2400, 2000, 16000),
                                                          "foley": band_db(base["mix"], h, h + 2400, 2000, 16000),
                                                          "both": band_db(both, h, h + 2400, 2000, 16000)},
            "peak_dbfs": db(np.abs(both).max()), "samples_at_full_scale": int((np.abs(both) >= 1).sum()),
        }
    if clips:
        clips = Path(clips)
        clips.mkdir(parents=True, exist_ok=True)
        fade = np.minimum(1, np.minimum(np.arange(SECONDS * RATE), np.arange(SECONDS * RATE)[::-1]) / (0.02 * RATE))[:, None]
        up = 10 ** (AUDITION_DB / 20)
        rows = [encode(clips, "foley-opening", base["mix"] * fade * up),
                encode(clips, "foley-opening-effects", base["effects"] * fade * up),
                encode(clips, "foley-opening-ambience", base["ambience"] * fade * up)]
        a, b = round(9.5 * RATE), round(12 * RATE)
        gap = np.zeros((RATE // 2, 2))
        excerpt = lambda x: x[a:b] * np.minimum(1, np.minimum(np.arange(b - a), np.arange(b - a)[::-1]) / (0.02 * RATE))[:, None]
        rows.append(encode(clips, "foley-impact-edit", up * np.concatenate([excerpt(base["mix"]), gap, excerpt(edited["mix"])])))
        p = palette()
        report["palette"] = {"peak_dbfs": db(np.abs(p).max()), "balance": balance(p)}
        rows.append(encode(clips, "foley-palette", p))
        if music:
            rows.append(encode(clips, "foley-leaf-seed1", both))
        for name in ("foley-opening", "foley-leaf-seed1")[: 1 + music]:  # R0.3's 384-frame clay picture, copied
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(HERE / "proof" / "leaf.mp4"), "-i", str(clips / f"{name}.m4a"),
                            "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart",
                            str(clips / f"{name}.mp4")], check=True)
        for name in ("effects", "ambience"):  # float32 stems, then recombine in float64
            sf.write(clips / f"stem-{name}.wav", base[name].astype(np.float32), RATE, subtype="FLOAT")
        back = sum(sf.read(clips / f"stem-{name}.wav", dtype="float64")[0] for name in ("effects", "ambience"))
        report["stems_float32_recombined_max_abs_error"] = float(np.abs(back - base["mix"]).max())
        decoded = decode(clips / "foley-opening-effects.m4a")
        hit = c["contact"]
        def level(x):
            window = np.abs(x[hit - 2400:hit + 4800]).max(axis=1)
            return int(np.flatnonzero(window >= 0.25 * window.max())[0]) - 2400
        report["decoded"] = {"aac_frames": len(decoded),
                             "contact_quarter_peak_offset_isolated": level(base["effects"]),
                             "contact_quarter_peak_offset_aac": level(decoded),
                             "contact_quarter_peak_offset_24_bit_wav": level(sf.read(clips / "foley-opening-effects.wav")[0])}
        report["clips"] = rows
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("motion", type=Path, help="Cinema motion.json or Motion trajectory.json")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, help="write the mix and float32 stems with this prefix")
    ap.add_argument("--prove", type=Path, help="write the report's clips here and print the report")
    args = ap.parse_args()
    try:
        render(args)
    except (ValueError, KeyError, IndexError, TypeError, OSError) as error:
        ap.error(str(error))


def render(args):
    if args.prove:
        if args.motion.name != "motion.json":
            raise ValueError("--prove compares the original Cinema take only")
        print(json.dumps(prove(args.motion, args.prove), indent=1))
        return
    stems = build(cues(args.motion), args.seed)
    out = args.out or Path(f"foley-{args.seed}")
    write(f"{out}.wav", stems["mix"], RATE)
    for name in ("effects", "ambience"):
        sf.write(f"{out}-{name}.wav", stems[name].astype(np.float32), RATE, subtype="FLOAT")
    print(f"Wrote {out}.wav and its effects and ambience stems", flush=True)


if __name__ == "__main__":
    main()
