"""The Last Drop climb from storm to orbit, scored two ways by the Resonance conductor on one locked picture.

Picture: the Atmosphere flight, Cinema frames 960-1439, film samples 1,920,000-2,880,000 at 48 kHz. Cues come
from the camera path in the Cinema export (`python3 -S run.py export DIR`) through Director's Clock:
  storm         1,920,000  first frame over the valley, below cloud base
  cloud         1,952,000  first knot at or above the cloud base, 1,350 m (examples/atmosphere/flight.metal)
  breakthrough  2,057,000  first knot at or above the cloud top, 3,550 m
  space         2,360,000  first knot at or above the 90 km atmosphere
  reveal        2,648,000  first knot whose frame corner ray misses the planet: the limb enters the picture
Silence 2,600,000-2,648,000 is authored: one second of nothing before the limb. The locked "drop" motif from
cue.py resolves on the reveal in both scores.

Ascent builds from spiccato celli into a horn melody at 66 bpm. Release thins out at cloud breakthrough
before the piano enters at 84 bpm. The control uses R0.3's Leaf with the same reveal. Composer already
has beat-based dynamics. Conductor adds cue-based instrument changes, a caesura and bounded silence.
"""

import argparse
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import numpy as np
import soundfile as sf

import cue
from check import motion as checked_motion
from resonance import (At, Arrangement, Caesura, Conductor, Harmony, Mixer, Mood, Phrasing, Tempo, Voice, bass, broken,
                       drops, hall, master, pad, pcm_sha256, stream, write)
from resonance.composer import ADD9, DOM7, MAJ7, MAJOR, MIN7, MINOR, SUS4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from director.timeline import Clock  # noqa: E402  the Last Drop clock, through Director's own rounding

sys.path.pop(0)

RATE = 48000
CLOCK = Clock(Fraction(60), Fraction(24), RATE)
PICTURE = (1920000, 2880000)  # Cinema frames 960-1439
CUES = {"storm": 1920000, "cloud": 1952000, "breakthrough": 2057000, "space": 2360000, "reveal": 2648000}
SILENCE = (2600000, 2648000)
FADE = 12000  # 0.25 s into the silence
HOLD = Fraction(3, 2)  # caesura: the motif reaches its leading tone 1.5 s early and waits for the limb
GROUND, CLOUD_BASE, CLOUD_TOP, AIR_TOP = 6371000.0, 1350.0, 3550.0, 90000.0
ROOM_SEED, MIX_GAIN = 11, 0.4
REVEAL = At(CUES["reveal"])
h = Fraction(1, 2)
D4 = 62
CONDUCTOR = Conductor(CUES, "reveal", [SILENCE], FADE)

ASCENT = Arrangement(
    "ascent", cue.MOTIF,
    Harmony(D4, [(-7, 9, MINOR), (-5, 5, MAJ7), (-3, 2, MIN7), (-1, 7, SUS4), (0, 0, MAJOR), (2, 7, MAJOR, -1),
                 (4, 9, MINOR), (5, 5, MAJ7), (6, 2, MIN7), (7, 7, DOM7), (8, 0, MAJOR)], end=12),
    Caesura(Fraction(66), REVEAL, cue_beat=8, hold=HOLD),
    voices={"melody": Voice("hn1", 0.55, -0.1, 0.06, 0.4, 0.5, 4200, (0.85, 1, 0.9)),
            "pulse": Voice("cs1", 0.3, 0.3, 0.003, 0.25, 0.4, 3800),
            "low": Voice("ce1", 0.24, -0.15, 0.35, 1.1, 0.5, 3600, (0.6, 1, 0.85)),
            "pad": Voice("vn1", 0.12, -0.4, 0.7, 0.8, 0.7, 6000, (0.4, 1, 0.8)),
            "drive": Voice("vs1", 0.18, 0.4, 0.003, 0.3, 0.45, 4800),
            "drops": Voice("pn", 0.2, 0.45, 0.003, 1.4, 0.8, 7000)},
    parts={"pulse": bass(h, 38), "low": bass(2, 38, ("root", "octave")), "pad": pad(62, 79, 3),
           "drive": broken(h, 50, 69, ("up", "updown")), "drops": drops(h, 74, 86, 0.3)},
    phrasing={"melody": Phrasing(1.0, ((0, 0.85), (1, 1.0), (4, 0.9), (6, 1.0), (8, 1.05))),
              "pulse": Phrasing(0.5, ((-7, 0.8), (8, 1.0)), 1.25, 0.006, 0.15),
              "low": Phrasing(1.0, ((-7, 0.9), (8, 1.0)), 1.0, 0.015, 0.08),
              "pad": Phrasing(1.0, ((-7, 0.7), (6, 1.0), (12, 0.9)), 1.0, 0.02, 0.1),
              "drive": Phrasing(0.6, ((-7, 0.8), (6, 1.0)), 1.2, 0.008, 0.12),
              "drops": Phrasing(1.0, ((8, 1.0),), 1.0, 0.015, 0.25)},
)
TROMBONES = Voice("tb", 0.2, -0.2, 0.25, 0.9, 0.5, 3200, (0.5, 1, 0.85))
ASCENT_MOODS = {  # crescendo: the storm pulse gives way to the horn, then the full chord on the limb
    "storm": Mood(0.3, {"pulse": 1.0, "low": 0.8}),
    "cloud": Mood(0.5, {"pulse": 1.0, "low": 1.0, "pad": 0.5}, {"low": TROMBONES}),
    "breakthrough": Mood(0.8, {"melody": 1.0, "pulse": 0.8, "low": 1.0, "pad": 1.0, "drive": 0.9}),
    "space": Mood(0.9, {"melody": 1.0, "low": 0.8, "pad": 1.0, "drive": 0.6}),
    "reveal": Mood(1.0, {"melody": 1.0, "low": 1.0, "pad": 1.0, "drops": 1.0}, {"low": TROMBONES}, subito=True),
}

RELEASE = Arrangement(
    "release", cue.MOTIF,
    Harmony(D4, [(-11, 9, MINOR), (-9, 10, MAJOR), (-7, 5, MAJ7), (-5, 2, MIN7), (-3, 7, SUS4), (0, 9, MIN7),
                 (2, 7, SUS4), (4, 2, MIN7), (6, 5, MAJ7), (7, 7, SUS4), (8, 0, ADD9)], end=12),
    Caesura(Fraction(84), REVEAL, cue_beat=8, hold=HOLD),
    voices={"melody": Voice("pn", 0.55, 0.12, 0.003, 1.0, 0.6, 5200),
            "storm": Voice("cs2", 0.32, -0.25, 0.003, 0.2, 0.4, 3400),
            "brass": Voice("tb", 0.2, 0.2, 0.15, 0.8, 0.5, 3000, (0.6, 1, 0.8)),
            "low": Voice("ce3", 0.24, 0.0, 0.3, 1.2, 0.45, 2800, (0.6, 1, 0.9)),
            "air": Voice("vn2", 0.09, -0.35, 0.9, 1.2, 0.8, 7000, (0.3, 1, 0.8)),
            "drops": Voice("pn", 0.18, 0.4, 0.003, 1.4, 0.8, 7000)},
    parts={"storm": bass(Fraction(1, 4), 38, ("root", "octave")), "brass": pad(46, 62, 3),
           "low": bass(4, 38, ("root",)), "air": pad(74, 88, 2), "drops": drops(h, 72, 88, 0.22)},
    phrasing={"melody": Phrasing(1.0, ((0, 0.8), (1, 0.95), (4, 0.85), (7, 0.75), (8, 0.9))),
              "storm": Phrasing(0.6, ((-11, 0.9), (-7, 1.0)), 1.3, 0.004, 0.2),
              "brass": Phrasing(1.0, ((-11, 0.8), (-7, 1.0)), 1.0, 0.02, 0.08),
              "low": Phrasing(1.0, ((-11, 1.0), (8, 0.8)), 1.0, 0.015, 0.08),
              "air": Phrasing(1.0, ((-7, 0.8), (8, 1.0)), 1.0, 0.02, 0.1),
              "drops": Phrasing(1.0, ((-7, 0.8), (8, 1.0)), 1.0, 0.015, 0.25)},
)
RELEASE_MOODS = {  # Thin the texture at cloud breakthrough and lift the piano at the limb.
    "storm": Mood(0.9, {"storm": 1.0, "brass": 0.8, "low": 1.0}),
    "cloud": Mood(1.0, {"storm": 1.0, "brass": 1.0, "low": 1.0}),
    "breakthrough": Mood(0.4, {"melody": 1.0, "air": 1.0, "low": 0.5, "drops": 0.6},
                         {"low": Voice("ce1", 0.24, 0.0, 0.3, 1.2, 0.45, 2800, (0.6, 1, 0.9))},
                         subito=True),
    "space": Mood(0.3, {"melody": 1.0, "air": 0.8, "drops": 1.0}),
    "reveal": Mood(0.35, {"melody": 1.0, "air": 1.0, "low": 0.6}, subito=True),
}
SCORES = {"ascent": (ASCENT, ASCENT_MOODS), "release": (RELEASE, RELEASE_MOODS)}
# Before: the composer alone. R0.3's Leaf, its beat 8 pinned to the reveal, no moods and no silence.
BEFORE = replace(cue.LEAF, name="before", tempo=Tempo(Fraction(72), REVEAL, cue_beat=8))


def cues(motion):
    """The five cue samples from motion.json, checked against the pinned values."""
    m = checked_motion(Path(motion).parent)
    iv = m["paths"]["camera"]["intervals"]
    p = np.array([iv[0][2]] + [r[3] for r in iv])
    alt = np.linalg.norm(p, axis=1) - GROUND
    lo, hi = 2 * 960, 2 * 1440  # knots at 1/48 s; the flight's first and last
    knot = {"storm": lo}
    for name, height in (("cloud", CLOUD_BASE), ("breakthrough", CLOUD_TOP), ("space", AIR_TOP)):
        knot[name] = lo + int(np.flatnonzero(alt[lo:hi + 1] >= height)[0])
    proj, knots = m["projection"], m["camera_knots"]
    w, hgt = proj["raster_px"]

    def misses(i):  # any corner ray of knot i's frame that does not hit the planet
        f = np.array(knots[i]["forward"])
        r = np.cross(f, proj["up"])
        r /= np.linalg.norm(r)
        u = np.cross(r, f)
        for sx in (-0.5, 0.5):
            for sy in (-hgt / w / 2, hgt / w / 2):
                d = f * proj["focal_widths"] + r * sx + u * sy
                d /= np.linalg.norm(d)
                b = p[i] @ d
                if b > 0 or b * b - (p[i] @ p[i] - GROUND ** 2) < 0:
                    return True
        return False

    knot["reveal"] = next(i for i in range(lo, hi + 1) if misses(i))
    out = {k: CLOCK.position(Fraction(i, 48))["cue_sample"] for k, i in knot.items()}
    if out != CUES:
        raise ValueError(f"unexpected climb cues {out}")
    return {k: {"knot": knot[k], "frame": CLOCK.position(Fraction(knot[k], 48))["frame"], "sample": out[k]}
            for k in out}


def render(arrangement, moods=None, seed=1, tap=None):
    """The climb's notes, played rows, dropped notes and pre-master mix and master over the picture.
    moods=None plays the arrangement as the composer alone would. tap(note_id, first_sample, pair) sees each dry
    contribution as summed."""
    notes = arrangement.compose(seed)
    segments = 1 if moods is None else len(CONDUCTOR.silences) + 1
    mixers, rows, dropped, b = [Mixer(PICTURE[1] / RATE, RATE) for _ in range(segments)], [], [], cue.bank()
    for n in notes:
        for m in mixers:
            m.tap = tap and (lambda bus, a, pair, send, i=n.id, m=m: bus is m.dry and tap(i, a, pair))
        if moods is None:
            rows += [(*r, "", arrangement.voices[n.role].key, 1.0) for r in arrangement.perform([n], seed, mixers[0], b)]
        else:
            r, d = CONDUCTOR.conduct(arrangement, moods, seed, mixers, b, [n])
            rows, dropped = rows + r, dropped + d
    parts = []
    for m in mixers:
        m.tap = None
        wet = hall(m.send, stream(ROOM_SEED, "room.hall", "impulse"), RATE, length=2.6,
                   bands=((118, 590, 2.4), (590, 4390, 2.0), (4390, 11500, 1.2)))
        parts.append((MIX_GAIN * (m.dry + 0.6 * wet))[PICTURE[0]:PICTURE[1]])
    mix = parts[0] if moods is None else CONDUCTOR.hush(parts, PICTURE[0])
    return {"notes": notes, "rows": rows, "dropped": dropped, "premaster": mix, "master": master(mix, RATE, target=0.12)}


# ---- measurement ----

def sha(x):
    return hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()


def db(x):
    r = float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0.0
    return round(20 * np.log10(r), 2) if r > 0 else None


def peak_db(x):
    p = float(np.abs(x).max()) if len(x) else 0.0
    return round(20 * np.log10(p), 2) if p > 0 else None


def local(sample):
    return sample - PICTURE[0]


def sections(r):
    """Per cue section: pre-master RMS, the roles and instruments that start notes there, and tacet roles."""
    names, out = list(CUES), {}
    bounds = [*CUES.values(), PICTURE[1]]
    for i, name in enumerate(names):
        a, b = bounds[i], bounds[i + 1]
        if name == "space":
            b = SILENCE[0] - FADE  # measure the music, not its fade
        played = sorted({(row[1], row[7]) for row in r["rows"] if row[6] == name or not row[6] and a <= row[2] < bounds[i + 1]})
        out[name] = {"samples": [a, bounds[i + 1]], "rms_dbfs": db(r["premaster"][local(a):local(b)]),
                     "playing": [f"{role}:{key}" for role, key in played],
                     "tacet": sorted({d[1] for d in r["dropped"] if d[2] == name and d[4] == "tacet"})}
    return out


def equal_windows(x):
    """Compare pre-master stereo RMS at like durations, excluding the fade and long reveal decay."""
    width = CUES["cloud"] - CUES["storm"]
    starts = {"storm": CUES["storm"], "space": CUES["space"],
              "before_fade": SILENCE[0] - FADE - width, "reveal": CUES["reveal"]}
    return {name: {"samples": [a, a + width], "rms_dbfs": db(x[local(a):local(a + width)])}
            for name, a in starts.items()}


def first_audible(x, start=0):
    return int(np.flatnonzero(np.any(np.abs(x[start:]) > 1e-6, axis=1))[0]) + start


def master_hash(x):
    with tempfile.TemporaryDirectory() as d:
        write(Path(d) / "m.wav", x, RATE)
        return pcm_sha256(Path(d) / "m.wav")[0]


def melody(r):
    return [row for row in r["rows"] if row[1] == "melody"]


def isolate(arrangement, moods, seed=1):
    taps = {}

    def tap(i, a, pair):
        taps.setdefault(i, []).append((a, sha(pair)))

    r = render(arrangement, moods, seed, tap)
    return r, taps


def changed(a, b):
    return sorted(i for i in set(a) | set(b) if a.get(i) != b.get(i))


def decode(path):
    return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar",
                                         str(RATE), "-"], capture_output=True, check=True).stdout,
                         "<f4").reshape(-1, 2).astype(np.float64)


def decode24(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s32le", "-"], capture_output=True,
                         check=True).stdout
    return np.frombuffer(raw, "<i4").reshape(-1, 2) >> 8


def lufs(path):
    log = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True, check=True).stderr
    summary = log[log.rindex("Summary:"):]
    value = lambda key: float(summary.split(key)[1].split()[0])
    return value("I:"), value("Peak:")


def clip(folder, name, x, picture):
    """A −18 LUFS AAC clip with 20 ms edge fades, muxed onto the shared picture without re-encoding it."""
    probe = folder / f"{name}-probe.wav"
    sf.write(probe, x.astype(np.float32), RATE, subtype="FLOAT")
    gain = 10 ** ((-18 - lufs(probe)[0]) / 20)
    probe.unlink()
    n = round(0.02 * RATE)
    edge = np.ones(len(x))
    edge[:n], edge[-n:] = np.linspace(0, 1, n), np.linspace(1, 0, n)
    y = x * gain * edge[:, None]
    wav, m4a, mp4 = folder / f"{name}.wav", folder / f"{name}.m4a", folder / f"{name}.mp4"
    write(wav, y, RATE)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "128k", str(m4a)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-y", "-i", str(picture), "-i", str(m4a), "-map", "0:v:0",
                    "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", str(mp4)], check=True)
    pcm = decode24(wav)
    aac = decode(m4a)
    a, b = local(SILENCE[0]), local(SILENCE[1])
    loud, peak = lufs(wav)
    return {"movie": mp4.name, "lufs": loud, "true_peak_dbtp": peak, "aac_lufs": lufs(m4a)[0],
            "aac_true_peak_dbtp": lufs(m4a)[1], "aac_seconds": round(len(aac) / RATE, 4),
            "silence_clip_samples": [a, b],
            "pcm24_silence_nonzero_frames": int(np.count_nonzero(np.any(pcm[a:b] != 0, axis=1))),
            # AAC does not keep digital silence: its transform blocks spread energy into the window's edges.
            "aac_silence_nonzero_frames": int(np.count_nonzero(np.any(aac[a:b] != 0, axis=1))),
            "aac_silence_peak_dbfs": peak_db(aac[a:b]),
            "aac_silence_interior_trimmed_1024_nonzero_frames": int(np.count_nonzero(np.any(aac[a + 1024:b - 1024] != 0, axis=1))),
            "video_sha256": hashlib.sha256(subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(mp4), "-map", "0:v", "-c", "copy", "-f", "framemd5", "-"],
                capture_output=True, check=True).stdout).hexdigest()}


def picture(folder):
    """The Atmosphere flight at half size, encoded once and shared by every clip."""
    out = folder / "picture.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-y", "-i", str(HERE.parent / "atmosphere" / "proof" / "flight.mp4"),
                    "-an", "-vf", "scale=480:-2", "-c:v", "libx264", "-preset", "slow", "-crf", "26", "-threads", "2",
                    "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def prove(motion, clips=None):
    report = {"cues": cues(motion), "silence": list(SILENCE), "fade_samples": FADE, "caesura_seconds": str(HOLD)}
    renders = {"before": render(BEFORE)}
    for name, (arr, moods) in SCORES.items():
        renders[name] = render(arr, moods)
    a, b = local(SILENCE[0]), local(SILENCE[1])
    reveal = CUES["reveal"]
    for name, r in renders.items():
        x = r["premaster"]
        mel = melody(r)
        final = [row for row in r["rows"] if row[2] == reveal]
        report[name] = {
            "notes_played": len(r["rows"]), "dropped_tacet": sum(d[4] == "tacet" for d in r["dropped"]),
            "dropped_in_silence": sum(d[4] == "silence" for d in r["dropped"]),
            "sections": sections(r),
            "equal_windows": equal_windows(x),
            "first_note_sample": min(row[2] for row in r["rows"]),
            "silence_peak_dbfs": peak_db(x[a:b]),
            "silence_nonzero_premaster": int(np.count_nonzero(x[a:b])),
            "silence_nonzero_master": int(np.count_nonzero(r["master"][a:b])),
            "first_audible_after_silence": first_audible(x, b) + PICTURE[0],  # above -120 dBFS
            "notes_on_reveal": [f"{row[0]}:{row[1]}:{row[7]}" for row in final],
            "melody_final_d_sample": mel[-1][2], "melody_instrument": mel[0][7],
            "melody_first_sample": mel[0][2],
            "premaster_peak_dbfs": peak_db(x),
            "premaster_sha256": sha(x),
            "master_pcm_sha256": master_hash(r["master"]),
        }
    # Locked motif: same rows in every render, the lock digest, and the final D on the reveal.
    rows = {k: [(str(n.beat), n.pitch, str(n.beats)) for n in r["notes"] if n.role == "melody"] for k, r in renders.items()}
    report["motif"] = {"digest": cue.MOTIF.digest, "identical_rows": len({json.dumps(v) for v in rows.values()}) == 1,
                       "notes": len(rows["ascent"])}
    # Repeat and seed: the same seed reproduces the PCM; seed 2 moves accompaniment only.
    for name, (arr, moods) in SCORES.items():
        again = render(arr, moods)
        two = render(arr, moods, seed=2)
        acc = lambda r: {row[0]: (row[4], row[2]) for row in r["rows"] if row[1] != "melody"}
        one_acc, two_acc = acc(renders[name]), acc(two)
        report[name].update({
            "repeat_identical": sha(again["premaster"]) == sha(renders[name]["premaster"]),
            "seed2_melody_identical": melody(two) == melody(renders[name]),
            "seed2_accompaniment_changed": sum(one_acc.get(k) != two_acc.get(k) for k in set(one_acc) | set(two_acc)),
            "seed2_silence_nonzero": int(np.count_nonzero(two["premaster"][a:b])),
        })
    # Isolation: re-orchestrate Release's space, then change only its level. Report what each edit reaches.
    base_r, base = isolate(*SCORES["release"])
    edits = {
        "orchestration": ("Release space: drops tacet, air moved to solo cello, balance 0.8 to 1.0",
                          Mood(0.3, {"melody": 1.0, "air": 1.0}, {"air": RELEASE.voices["low"]})),
        "level": ("Release space: level 0.3 to 0.5", replace(RELEASE_MOODS["space"], level=0.5)),
    }
    report["isolation"] = {}
    for key, (text, mood) in edits.items():
        edit_r, edited = isolate(RELEASE, dict(RELEASE_MOODS, space=mood))
        where = {row[0]: row[6] for row in base_r["rows"] + edit_r["rows"]}
        where.update({d[0]: d[2] for d in base_r["dropped"] + edit_r["dropped"]})
        diff = changed(base, edited)
        first = min(a for i in diff for a, _ in edited.get(i, base.get(i)))
        cut = local(first)
        report["isolation"][key] = {
            "edit": text, "contributions": len(set(base) | set(edited)), "changed": len(diff),
            "changed_by_section": {s: sum(where[i] == s for i in diff) for s in CUES if any(where[i] == s for i in diff)},
            "unchanged_by_section": {s: sum(where[i] == s for i in set(base) - set(diff)) for s in CUES},
            "first_changed_sample": first,
            "premaster_max_difference_before_first_change": float(np.abs(base_r["premaster"][:cut] - edit_r["premaster"][:cut]).max()),
            "silence_nonzero": int(np.count_nonzero(edit_r["premaster"][a:b])),
        }
    if clips:
        clips.mkdir(parents=True, exist_ok=True)
        shot = picture(clips)
        report["clips"] = {name: clip(clips, f"conductor-{name}", renders[name]["master"], shot) for name in renders}
        report["picture_bytes"] = shot.stat().st_size
        with open(clips / "conductor-notes.csv", "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["score", "id", "role", "start_sample", "samples", "midi", "velocity", "cue", "instrument", "level"])
            for name, r in renders.items():
                w.writerows([name, *row] for row in r["rows"])
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("motion", type=Path, help="motion.json from `python3 -S run.py export DIR`")
    ap.add_argument("--clips", type=Path, help="write matched A/B movies, clips and notes here")
    ap.add_argument("--score", choices=[*SCORES, "before"], help="render one master WAV instead of the proof")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    if args.score:
        cues(args.motion)
        arr, moods = SCORES.get(args.score, (BEFORE, None))
        out = args.out or Path(f"climb-{args.score}-{args.seed}.wav")
        write(out, render(arr, moods, args.seed)["master"], RATE)
        print(f"Wrote {out}", flush=True)
    else:
        print(json.dumps(prove(args.motion, args.clips), indent=1))


if __name__ == "__main__":
    main()
