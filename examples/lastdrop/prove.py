"""R0.3 proof for the water crossing. Renders both arrangements with seeds 1 and 2, repeats each, and compares note
sequences and isolated contributions before reverb and mastering. Prints a JSON report.
--clips DIR also writes the masters, loudness-matched WAV and AAC clips, and notes.csv."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from resonance import write

import cue

SEEDS = (1, 2)
R, C = cue.RATE, cue.CONTACT.sample
LSB = 2.0**-23


def sha(b):
    return hashlib.sha256(b).hexdigest()


def note_rows(notes):
    return [[n.id, n.role, str(n.beat), n.pitch, str(n.beats), n.velocity] for n in notes]


def run(arrangement, seed):
    parts = {}
    r = cue.render(arrangement, seed, tap=lambda i, a, pair: parts.__setitem__(i, (a, pair.copy())))
    r["parts"] = parts
    r["sequence_sha256"] = sha(json.dumps([note_rows(r["notes"]), r["rows"]]).encode())
    r["premaster_sha256"] = sha(r["premaster"].tobytes())
    return r


def isolate(r, ids):
    out = np.zeros((cue.SECONDS * R, 2))
    for i in ids:
        a, pair = r["parts"][i]
        out[a : a + len(pair)] += pair
    return out


def db(x):
    return round(20 * float(np.log10(max(x, 1e-12))), 2)


def chroma(mono, a, b):
    """Share of 65–2100 Hz energy in the D major triad, C# and G, and the loudest pitch class,
    from one Hann-windowed FFT over [a, b)."""
    x = mono[a:b] * np.hanning(b - a)
    p = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(b - a, 1 / R)
    keep = (f > 65) & (f < 2100)
    pc = np.round(12 * np.log2(f[keep] / 440) + 69).astype(int) % 12
    total = p[keep].sum()
    share = lambda s: round(float(p[keep][np.isin(pc, s)].sum() / total), 3)
    top = np.bincount(pc, weights=p[keep], minlength=12).argmax()
    return {"d_major_triad": share([2, 6, 9]), "c_sharp": share([1]), "g": share([7]),
            "loudest_pitch_class": "C C# D D# E F F# G G# A A# B".split()[top]}


def lufs(path):
    log = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True, check=True).stderr
    summary = log[log.rindex("Summary:"):]
    value = lambda key: float(summary.split(key)[1].split()[0])
    return value("I:"), value("Peak:")


def attack(r, ids):
    """Offsets from the cue, using centred 5 ms RMS of the louder channel at each sample."""
    iso = np.abs(isolate(r, ids)).max(axis=1)
    win = round(0.005 * R)
    env = np.sqrt(np.convolve(iso**2, np.ones(win) / win, mode="same"))
    return {
        "first_nonzero": int(np.flatnonzero(iso > 0)[0]) - C,
        "minus_20_db": int(np.flatnonzero(env > 0.1 * env.max())[0]) - C,
        "minus_6_db": int(np.flatnonzero(env > 10**(-6 / 20) * env.max())[0]) - C,
        "peak_rms": int(env.argmax()) - C,
    }


def measure(arrangement, r):
    x, m = r["premaster"], r["master"]
    cadence = [n.id for n in r["notes"] if n.beat == arrangement.tempo.cue_beat]
    starts = sorted({a for i, role, a, *_ in r["rows"] if i in cadence})
    final = [n.id for n in r["notes"] if n.role == arrangement.melody and n.id in cadence]
    melody = isolate(r, [n.id for n in r["notes"] if n.role == arrangement.melody])
    accomp = isolate(r, [n.id for n in r["notes"] if n.role != arrangement.melody])
    span = slice(arrangement.tempo.at(0).index(R), C + R)
    rms = lambda y: float(np.sqrt(np.mean(y[span] ** 2)))
    mono = x.mean(axis=1)
    above = np.flatnonzero(np.abs(x).max(axis=1) > 1e-5)
    with tempfile.TemporaryDirectory() as d:
        write(Path(d) / "m.wav", m, R)
        loud, peak = lufs(Path(d) / "m.wav")
    return {
        "resolution": {
            "notes": cadence,
            "scheduled_start_samples": starts,
            "group_attack_samples_after_cue": attack(r, cadence),
            "melody_attack_samples_after_cue": attack(r, final),
            "accompaniment_chroma_after": chroma(accomp.mean(axis=1), C + round(0.05 * R), C + round(0.8 * R)),
            "chroma_before": chroma(mono, C - round(0.75 * R), C),
            "chroma_after": chroma(mono, C + round(0.05 * R), C + round(0.8 * R)),
        },
        "melody_over_accompaniment_db": round(20 * np.log10(rms(melody) / rms(accomp)), 2),
        "levels": {
            "frames": len(m),
            "premaster_peak_dbfs": db(np.abs(x).max()),
            "premaster_samples_at_or_above_full_scale": int((np.abs(x) >= 1).sum()),
            "master_peak_dbfs": db(np.abs(m).max()),
            "master_samples_at_or_above_full_scale": int((np.abs(m) >= 1 - LSB).sum()),
            "master_lufs": loud,
            "master_true_peak_dbtp": peak,
            "first_sample_above_minus_100_dbfs": int(above[0]),
            "last_sample_above_minus_100_dbfs": int(above[-1]),
            "last_100_ms_peak_dbfs": db(np.abs(m[-R // 10 :]).max()),
        },
    }


def master_hash(m):
    with tempfile.TemporaryDirectory() as d:
        write(Path(d) / "m.wav", m, R)
        from resonance import pcm_sha256
        return pcm_sha256(Path(d) / "m.wav")[0]


def compare(a, b, melody):
    same = lambda i: (np.array_equal(a["parts"][i][1], b["parts"][i][1]) and a["parts"][i][0] == b["parts"][i][0])
    ma = {n.id: n for n in a["notes"]}
    mb = {n.id: n for n in b["notes"]}
    ra = {row[0]: row for row in a["rows"]}
    rb = {row[0]: row for row in b["rows"]}
    mel = [i for i, n in ma.items() if n.role == melody]
    acc_a = [i for i, n in ma.items() if n.role != melody]
    acc_b = [i for i, n in mb.items() if n.role != melody]
    shared = set(acc_a) & set(acc_b)
    if any((ma[i].role, ma[i].beat) != (mb[i].role, mb[i].beat) for i in shared):
        raise ValueError("shared accompaniment ID changed role or beat")
    return {
        "melody_notes_identical": [ma[i] for i in mel] == [mb.get(i) for i in mel],
        "melody_performance_identical": [ra[i] for i in mel] == [rb.get(i) for i in mel],
        "melody_contributions_identical": all(same(i) for i in mel),
        "accompaniment_shared": len(shared),
        "accompaniment_notes": [len(acc_a), len(acc_b)],
        "accompaniment_pitches_changed": sum(ma[i].pitch != mb[i].pitch for i in shared),
        "accompaniment_performances_changed": sum(ra[i] != rb[i] for i in shared),
        "accompaniment_ids_in_one_only": len(set(acc_a) ^ set(acc_b)),
        "premaster_max_abs_difference": float(np.abs(a["premaster"] - b["premaster"]).max()),
    }


def prove(clips=None):
    report = {"contact_sample": C, "rate": R, "motif": {"digest": cue.MOTIF.digest,
              "rows": [[str(b), p, str(d)] for b, p, d in cue.MOTIF.rows]}, "arrangements": {}}
    csv, melodies = ["arrangement,seed,id,role,beat,pitch,start_sample,velocity"], {}
    for name, arr in cue.ARRANGEMENTS.items():
        runs, out = {}, {"bpm": str(arr.tempo.bpm), "samples_per_beat": str(arr.tempo.seconds(1) * R),
                         "motif_start_sample": arr.tempo.at(0).index(R), "seeds": {}}
        for seed in SEEDS:
            r, again = run(arr, seed), run(arr, seed)
            runs[seed] = r
            row = {"notes": len(r["notes"]), "note_sequence_sha256": r["sequence_sha256"],
                   "premaster_float64_sha256": r["premaster_sha256"], "master_pcm_sha256": master_hash(r["master"]),
                   "repeat": {"note_sequence_identical": again["sequence_sha256"] == r["sequence_sha256"],
                              "premaster_identical": again["premaster_sha256"] == r["premaster_sha256"]}}
            row.update(measure(arr, r))
            out["seeds"][seed] = row
            beat = {n.id: n.beat for n in r["notes"]}
            csv += [f"{name},{seed},{i},{role},{beat[i]},{p},{a},{v}" for i, role, a, _, p, v in r["rows"]]
            if clips:
                write(Path(clips) / f"{name}-seed{seed}.wav", r["master"], R)
        out["seed_1_vs_2"] = compare(runs[1], runs[2], arr.melody)
        melodies[name] = runs[1]
        report["arrangements"][name] = out
    a, b = melodies["leaf"], melodies["stream"]
    pick = lambda r: [(str(n.beat), n.pitch, str(n.beats)) for n in r["notes"] if n.role == "melody"]
    report["leaf_vs_stream"] = {
        "melody_beats_pitches_lengths_identical": pick(a) == pick(b),
        "melody_start_samples": {k: [row[2] for row in r["rows"] if row[1] == "melody"] for k, r in melodies.items()},
    }
    if clips:
        report["clips"] = write_clips(Path(clips))
        (Path(clips) / "notes.csv").write_text("\n".join(csv) + "\n")
    return report


def write_clips(folder, target=-18.0):
    """Each 16 s master with 20 ms edge fades, matched to -18 LUFS, as 24-bit WAV and 128 kb/s AAC."""
    import soundfile as sf

    rows = []
    for name in cue.ARRANGEMENTS:
        for seed in SEEDS:
            x, _ = sf.read(folder / f"{name}-seed{seed}.wav")
            fade = np.minimum(1, np.minimum(np.arange(len(x)), np.arange(len(x))[::-1]) / (0.02 * R))[:, None]
            gain = 10 ** ((target - lufs(folder / f"{name}-seed{seed}.wav")[0]) / 20)
            wav = folder / f"lastdrop-{name}-seed{seed}.wav"
            write(wav, x * fade * gain, R)
            m4a = wav.with_suffix(".m4a")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "128k", str(m4a)],
                           check=True)
            dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                  str(m4a)], capture_output=True, text=True, check=True).stdout.strip()
            loud, peak = lufs(wav)
            rows.append({"clip": m4a.name, "gain_db": round(20 * np.log10(gain), 2), "lufs": loud,
                         "true_peak_dbtp": peak, "aac_true_peak_dbtp": lufs(m4a)[1], "aac_seconds": float(dur)})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--clips", type=Path, help="write masters, loudness-matched clips and notes.csv here")
    args = ap.parse_args()
    if args.clips:
        args.clips.mkdir(parents=True, exist_ok=True)
    print(json.dumps(prove(args.clips), indent=1))


if __name__ == "__main__":
    main()
