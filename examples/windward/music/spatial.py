"""Windward's tower passes placed along motion paths: right at 8 s, left at 11 s, right at 14 s.

  uv run --frozen --project ../../../resonance python spatial.py --prove proof

Renders the score three ways and writes proof/spatial.json and the listening clips.
  authored  the score as it was: each pass is a hand-drawn level, pan and pitch curve around its cue
  fixture   Director D0.3's validated export of director/paths.json, read back through Director's own reader
  aether    Windward's camera and towers evaluated on the CPU by examples/windward/paths.py. Director D0.3
            refuses this export (see the report), so this render is for review, not a validated handoff
Only the three tower passes change. Their source is the authored tower sound without its drawn Doppler,
pan or distance curve. The listener is the path's listener. Also checked: Director's lightning marker at a
known distance, a refused orbital path from The Last Drop and R0.4's water contact heard from under water.
"""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

import score
from resonance import AIR, OPEN, SEA, At, Path as Track, delay_samples, impact, place, stream, thunder, underwater

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
R = score.R
TOWERS = ("pass.tower.1", "pass.tower.2", "pass.tower.3")
CUE = {"pass.tower.1": 8, "pass.tower.2": 11, "pass.tower.3": 14}
SIDE = {"pass.tower.1": "right", "pass.tower.2": "left", "pass.tower.3": "right"}
REFERENCE_M = 11  # 1/r is unity at 11 m, the fixture camera's offset, where the authored field peaks at 1
WIDTH = 0.8  # a tower abeam sits 9.5 dB toward its side, not in one ear only
EXCERPT = (6.5, 15.5)
CLIP_LUFS = -18

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "examples" / "lastdrop"))
try:
    from director.sync import load
    import foley as lastdrop_foley  # R0.4's loudness, decoding and balance measurements
finally:
    del sys.path[:2]
sys.path.insert(0, str(ROOT / "examples" / "windward"))
try:
    import paths as aether_paths
finally:
    sys.path.pop(0)


# ---- paths ------------------------------------------------------------------------------------------------------

def fixture(folder):
    """Director's own command exports the fixture with motion; Director's reader verifies it."""
    out = folder / "fixture"
    subprocess.run([sys.executable, "-S", "-m", "director.motion", "director/windward.json", "director/paths.json",
                    "director/contract.json", "--delay-seconds", "0.12503125", "--export", out],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    report, jobs = load(out, False, None)
    motion = jobs["motion"]
    tracks = {name: Track.intervals(p["intervals"]) for name, p in motion["paths"].items()}
    return dict(tracks=tracks, right=(1, 0, 0), environment=OPEN, passes=motion["passes"],
                revision=report["revision"], lightning=report["motion"]["lightning"],
                arrival_sample=report["motion"]["arrival_sample"], delay_seconds=report["motion"]["delay_seconds"])


def aether(folder):
    out = folder / "aether"
    out.mkdir()
    motion, verdict = aether_paths.export(out)
    knots = motion["camera_knots"]
    times = [k["seconds"] for k in knots]
    eye = Track(times, [k["xyz"] for k in knots])
    tracks = {"camera": eye, "listener": eye} | {n: Track.still(t["xyz"]) for n, t in motion["towers"].items()}
    return dict(tracks=tracks, right=Track(times, [k["right"] for k in knots]), environment=SEA,
                towers=motion["towers"], director=verdict, shaders=motion["shaders"])


def spatializer(paths):
    def placed(eid, start, x):
        if eid not in TOWERS:
            return None
        return place(x, start, paths["tracks"][eid], paths["tracks"]["listener"], R,
                     environment=paths["environment"], right=paths["right"],
                     reference=REFERENCE_M, width=WIDTH)
    return placed


# ---- measurement ------------------------------------------------------------------------------------------------

def db(x):
    return round(float(20 * np.log10(max(x, 1e-300))), 2)


def render(paths=None):
    """The score, its isolated tower-pass stem and every other contribution, keyed by (event, first sample)."""
    stem, others = np.zeros((36 * R, 2)), {}

    def tap(eid, bus, a, pair, send):
        if eid in TOWERS:
            stem[a:a + len(pair)] += pair
        else:
            others.setdefault((eid, bus, a), []).append(pair.copy())

    out = score.render(tap=tap, instruments=HERE / "instruments", spatial=paths and spatializer(paths))
    return out, stem, others


def geometry(paths, name, t):
    """Listener-to-tower distance (m), side and velocity at listener time t (s), from the knots."""
    k = np.array([t * R - 1, t * R, t * R + 1])
    ear = paths["tracks"]["listener"].at(k, 0, R)
    source = paths["tracks"][name].at(k, 0, R)[1]
    right = paths["right"].at(k, 0, R)[1] if isinstance(paths["right"], Track) else np.array(paths["right"], float)
    offset = source - ear[1]
    distance = np.linalg.norm(offset)
    return distance, offset / distance, (ear[2] - ear[0]) * R / 2, float(offset @ right / np.linalg.norm(right))


def frequency(y, a, b):
    """Mean frequency from upward zero crossings with linear interpolation, samples a to b."""
    s = y[a:b]
    z = np.flatnonzero((s[:-1] < 0) & (s[1:] >= 0))
    f = z + -s[z] / (s[z + 1] - s[z])
    return (len(f) - 1) / ((f[-1] - f[0]) / R)


def doppler(paths, name):
    """A 1 kHz reference tone from the tower through the same path in open air, measured 1 s either side of the
    listener's closest approach against f0 (1 + v·u / c) for a moving listener and a still source."""
    f0, start = 1000.0, CUE[name] - 3
    t = np.arange(6 * R) / R
    first, y = place(np.sin(2 * np.pi * f0 * t), start, paths["tracks"][name], paths["tracks"]["listener"], R,
                     environment=OPEN, right=paths["right"], reference=REFERENCE_M, width=WIDTH)
    mono = y.sum(axis=1)
    times = np.arange(round((CUE[name] - 2) * R), round((CUE[name] + 2) * R), 48) / R
    closest = float(times[np.argmin([geometry(paths, name, s)[0] for s in times])])
    rows = []
    for at in (closest - 1, closest + 1):
        distance, u, v, _ = geometry(paths, name, at)
        a = round(at * R) - first
        rows.append({"listener_seconds": round(at, 4), "expected_hz": round(f0 * (1 + v @ u / AIR), 3),
                     "measured_hz": round(frequency(mono, a - 1200, a + 1200), 3)})
    # The pitch crosses f0 where the listener's velocity is square to the tower: the closest approach.
    a = round(closest * R) - first
    centres = np.arange(a - R // 2, a + R // 2, 240)
    f = np.array([frequency(mono, c - 1200, c + 1200) for c in centres])
    i = int(np.flatnonzero((f[:-1] >= f0) & (f[1:] < f0))[0])
    null = first + centres[i] + (f[i] - f0) / (f[i] - f[i + 1]) * 240
    # Constant-power panning keeps L² + R² independent of side, so this level follows distance alone.
    power = np.convolve((y ** 2).sum(axis=1), np.ones(480) / 480, "same")
    near = geometry(paths, name, closest)
    distance_before = geometry(paths, name, closest - 1)[0]
    return {"reference_hz": f0, "closest_listener_seconds": closest, "closest_distance_m": round(near[0], 3),
            "delay_at_closest_ms": round(near[0] / AIR * 1000, 2), "before_and_after": rows,
            "pitch_null_sample": round(float(null)), "closest_sample": round(closest * R),
            "level_rise_last_second_db": {"measured": db(np.sqrt(power[a] / power[a - R])),
                                          "expected_1_over_r": db(max(distance_before, REFERENCE_M)
                                                                  / max(near[0], REFERENCE_M))}}


def pass_measures(paths, stem, name):
    """Right minus left over the 100 ms centred on the cue, against the pan the model sets at the cue."""
    cue = CUE[name] * R
    left, right = (np.sqrt(np.mean(stem[cue - 2400:cue + 2400, i] ** 2)) for i in (0, 1))
    if paths is None:  # score.passby: side × (0.88 - 0.63 |radial|), radial 0 at the cue
        pan = (0.88 if SIDE[name] == "right" else -0.88)
        row = {}
    else:
        distance, _, _, lateral = geometry(paths, name, CUE[name])
        pan = WIDTH * lateral / distance
        row = {"distance_at_cue_m": round(distance, 3), "lateral_at_cue_m": round(lateral, 3)}
    balance = db(right / left)
    return row | {"right_minus_left_db_at_cue": balance, "expected_db": db(np.sqrt((1 + pan) / (1 - pan))),
                  "side": "right" if balance > 0 else "left"}


def authored_doppler():
    """score.passby draws pitch as 1 / (1 + 0.43 radial): its range one pass-width either side of the cue."""
    radial = 1 / np.sqrt(2)
    return {"formula": "1 / (1 + 0.43 * radial)", "ratio_one_width_before": round(1 / (1 - 0.43 * radial), 4),
            "ratio_one_width_after": round(1 / (1 + 0.43 * radial), 4), "measured": False}


def lightning(paths):
    """Director's flash at 5.00003125 s and a source whose distance makes the 0.12503125 s delay: both half-sample
    ties. The flash cue and the delay are each rounded to even, then added; the thunder is scheduled at the flash."""
    delay = Fraction(*paths["delay_seconds"])
    distance = delay * AIR  # 42.88571875 m, exactly
    flash = paths["lightning"]["cue_sample"]
    click = np.zeros(48)
    click[0] = 1.0
    first, y = place(click, At(flash), Track.still((str(distance), 0, 0)), Track.still((0, 0, 0)), R)
    heard = first + int(np.flatnonzero(np.abs(y).sum(axis=1))[0])
    rumble = thunder(stream(score.SEED, "spatial.lightning", "thunder"), 4.0, 0.8)[:, 0]
    dry_first = int(np.flatnonzero(rumble)[0])
    first, y = place(rumble, At(flash), Track.still((str(distance), 0, 0)), Track.still((0, 0, 0)), R)
    thunder_first = first + int(np.flatnonzero(np.abs(y).sum(axis=1))[0])
    return {"distance_m": str(distance), "speed_m_per_s": AIR, "flash_sample": flash,
            "delay_samples": delay_samples(distance, R, AIR), "delay_exact_samples": str(delay * R),
            "director_arrival_sample": paths["arrival_sample"], "click_first_nonzero_sample": heard,
            "thunder_dry_first_nonzero_offset": dry_first, "thunder_first_nonzero_sample": thunder_first,
            "sum_rounded_would_be": round((Fraction(*paths["lightning"]["seconds"]) + delay) * R),
            "double_delay_would_be": flash + 2 * delay_samples(distance, R, AIR),
            "thunder_gain_db_at_distance": db(1 / float(distance))}


def orbit(folder):
    """The Last Drop's Cinema camera climbs to orbit. Its exported path must be refused, not Doppler-shifted."""
    out = folder / "lastdrop"
    subprocess.run([sys.executable, "-S", "run.py", "export", out], cwd=ROOT / "examples" / "lastdrop", check=True,
                   stdout=subprocess.DEVNULL)
    camera = Track.intervals(json.loads((out / "motion.json").read_text())["paths"]["camera"]["intervals"])
    try:
        place(np.ones(48), 0, Track.still((0, 0, 0)), camera, R)
        return {"refused": False}
    except ValueError as error:
        return {"refused": True, "camera_top_speed_m_per_s": round(camera.speed()), "message": str(error)}


def submerged():
    """R0.4's water contact, the same call and stream, heard dry (R0.4, centred), from 0.6 m away in the air and from
    0.4 m under the surface. Placements are modeled for this comparison, not taken from a Cinema path."""
    contact = 0.32 * impact(stream(1, "bead.contact", "foley"), "water", 0.6, 1.0, R)
    bead = Track.still((0, "-0.1", 0))  # the entrained bubble rings just under the surface
    above = place(contact, 0, Track.still((0, 0, 0)), Track.still(("0.5", "0.3", 0)), R)[1]
    below = place(contact, 0, bead, Track.still(("0.5", "-0.4", 0)), R, environment=underwater(0, "-0.6"))[1]
    dry = np.repeat(contact[:, None], 2, axis=1)  # as R0.4 mixed it: pan 0, unit gain per channel

    def high(x):
        """Spectral centroid, Hz."""
        spectrum = np.abs(np.fft.rfft(x.sum(axis=1), 2 * R)) ** 2
        return round(float((np.fft.rfftfreq(2 * R, 1 / R) * spectrum).sum() / spectrum.sum()))

    first = lambda x: int(np.flatnonzero(np.abs(x).sum(axis=1) > 1e-12)[0])
    report = {
        "air": {"listener_m": [0.5, 0.3, 0], "first_arrival_sample": first(above),
                "expected_delay_samples": delay_samples(np.sqrt(0.34), R, AIR),
                "centroid_hz": high(above)},
        "under_water": {"listener_m": [0.5, -0.4, 0], "source_m": [0, -0.1, 0],
                        "first_arrival_sample": first(below), "centroid_hz": high(below),
                        "expected_delay_samples": delay_samples(np.sqrt(0.34), R, 1481)},
        "dry_centroid_hz": high(dry),
    }
    return report, dry, above, below


# ---- clips ------------------------------------------------------------------------------------------------------

def fade(x):
    ramp = np.minimum(1, np.minimum(np.arange(len(x)), np.arange(len(x))[::-1]) / (0.02 * R))
    return x * ramp[:, None]


def matched(folder, name, x, target=CLIP_LUFS):
    """Loudness-match to target LUFS, then encode. Returns the clip's report row with its applied gain."""
    probe = folder / f"{name}.probe.wav"
    score.write(probe, x, R)
    gain = target - lastdrop_foley.lufs(probe)[0]
    probe.unlink()
    row = lastdrop_foley.encode(folder, name, x * 10 ** (gain / 20))
    (folder / f"{name}.wav").unlink()
    return row | {"gain_db": round(gain, 2), "balance": lastdrop_foley.balance(x)}


def prove(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        paths = {"fixture": fixture(tmp), "aether": aether(tmp)}
        report = {"lightning": lightning(paths["fixture"]), "orbit": orbit(tmp)}
    renders = {"authored": render()} | {k: render(v) for k, v in paths.items()}
    repeat = render(paths["fixture"])
    base_others = renders["authored"][2]
    report["director"] = {"fixture_revision": paths["fixture"]["revision"], "fixture_passes": paths["fixture"]["passes"],
                          "aether": paths["aether"]["director"]}
    report["aether_export"] = {"shaders": paths["aether"]["shaders"],
                               "towers": {n: dict(t, cue_seconds=CUE[n],
                                                  abeam_minus_cue_samples=round((t["camera_abeam_seconds"] - CUE[n]) * R))
                                          for n, t in paths["aether"]["towers"].items()},
                               "listener": "camera", "environment": SEA.name}
    report["authored_doppler"] = authored_doppler()
    report["passes"] = {}
    for variant, (out, stem, others) in renders.items():
        p = paths.get(variant)
        row = {"other_contributions_identical_to_authored": others.keys() == base_others.keys() and all(
                   all(np.array_equal(a, b) for a, b in zip(others[k], base_others[k])) for k in others),
               "other_contributions": len(others), "all_finite": bool(np.isfinite(out["mix"]).all()),
               "last_nonzero_tower_sample": int(np.flatnonzero(np.abs(stem).sum(axis=1))[-1]),
               "passes": {n: pass_measures(p, stem, n) for n in TOWERS}}
        if p is not None:
            row["doppler"] = {n: doppler(p, n) for n in TOWERS}
            row["environment"] = p["environment"].name
        report["passes"][variant] = row
    report["repeat_fixture_identical"] = bool(np.array_equal(repeat[1], renders["fixture"][1])
                                              and np.array_equal(repeat[0]["mix"], renders["fixture"][0]["mix"]))
    under, dry, above, below = submerged()
    report["under_water"] = under

    a, b = (round(s * R) for s in EXCERPT)
    clips = []
    for variant, (out, stem, _) in renders.items():
        clips.append(matched(folder, f"windward-spatial-{variant}", fade(out["mix"][a:b])))
    gap = np.zeros((R // 2, 2))
    stems = [fade(renders[v][1][a:b]) for v in renders]
    passes = np.concatenate([stems[0], gap, stems[1], gap, stems[2]])
    clips.append(matched(folder, "windward-spatial-passes", passes))  # one gain for all three segments
    clips[-1]["segments"] = {v: lastdrop_foley.balance(s) | {"rms_dbfs": db(np.sqrt(np.mean(s ** 2)))}
                             for v, s in zip(renders, stems)}
    pad = lambda x: np.concatenate([x, np.zeros((R - len(x), 2))]) if len(x) < R else x[:R]
    segments = [pad(dry), pad(above), pad(below)]
    each = [10 ** ((-30 - rms_db(s)) / 20) for s in segments]  # equal RMS, so timbre and timing compare
    water = np.concatenate([fade(s * g) for s, g in zip(segments, each)])
    clips.append(lastdrop_foley.encode(folder, "lastdrop-underwater", water)
                 | {"segment_gain_db": [db(g) for g in each], "balance": lastdrop_foley.balance(water)})
    (folder / "lastdrop-underwater.wav").unlink()
    report["clips"] = clips
    report["mono"] = {c["clip"]: c["balance"]["mono_fold_db"] for c in clips}
    (folder / "spatial.json").write_text(json.dumps(report, indent=1) + "\n")
    return report


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-300)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--prove", type=Path, required=True, help="folder for spatial.json and the clips")
    print(json.dumps(prove(ap.parse_args().prove.resolve()), indent=1))
