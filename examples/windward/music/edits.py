"""R0.1a proof: apply one edit to Windward's cues and compare unaffected events and the room, legacy against v1.

Run from this directory after fetch.py. Prints a compact JSON report; --ab DIR also writes loudness-matched
original (legacy) and new (v1) excerpts of the opening, passes, reveal and ending.

    uv run --frozen --project ../../../resonance python edits.py [--ab DIR] > report.json
"""

import argparse
import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score  # noqa: E402

R = score.R
LSB = 2.0**-23  # one 24-bit PCM step


def _rows(cues, eid):
    for key, rows in cues.items():
        for i, row in enumerate(rows):
            if row[0] == eid:
                return rows, i
    raise KeyError(eid)


def insert(cues):
    """A new light hit at 12.75 s, written after tap.5."""
    rows, i = _rows(cues, "tap.5")
    rows.insert(i + 1, ("tap.new", 12.75, 0.5))


def remove(cues):
    """Delete the light hit at 13.5 s."""
    rows, i = _rows(cues, "tap.7")
    del rows[i]


def reorder(cues):
    """Move the first drum row to the end of its table. Nothing sounds different by intent."""
    rows, i = _rows(cues, "drum.1")
    rows.append(rows.pop(i))


def retime(cues):
    """Start bar E 0.3 s later. Two more of its grid steps now fall inside the hush and are skipped."""
    rows, i = _rows(cues, "bar.E")
    rows[i] = (rows[i][0], 18.3, *rows[i][2:])


# edit: (function, IDs whose own sound the edit is meant to change; sub-events match by prefix)
EDITS = {"insert": (insert, ["tap.new"]), "remove": (remove, ["tap.7"]), "reorder": (reorder, []), "retime": (retime, ["bar.E"])}


# Unrelated events quoted in the report: a tower pass, a gate pass, the sunrise drum, a reveal string and paper.
WATCH = ("pass.tower.3", "pass.gate.2", "sound.drum", "orchestra.bar.strings.62", "paper.flutter")


def affected(eid, ids):
    return any(eid == i or eid.startswith(i + ".") for i in ids)


def run(streams, edit=None, instruments="instruments", timeline=None):
    """Render once. Returns the result of score.render plus a SHA-256 per event over its isolated
    pre-master contributions: bus, first sample, the exact stereo pair summed and its send level.
    parts lists each event's contributions as (first sample, bus, send, SHA-256 of the pair)."""
    cues = copy.deepcopy(score.CUES)
    if edit:
        EDITS[edit][0](cues)
    events, starts, parts = {}, {}, {}
    watched = {e: np.zeros((round(36 * R), 2)) for e in WATCH}

    def tap(eid, bus, a, pair, send):
        h = events.setdefault(eid, hashlib.sha256())
        h.update(f"{bus}:{a}:{len(pair)}:{send!r}:".encode() + pair.tobytes())
        starts[eid] = min(a, starts.get(eid, a))
        # Keep offsets separate from content to check the performance after a retime.
        parts.setdefault(eid, []).append((a, bus, send, hashlib.sha256(pair.tobytes()).digest()))
        if eid in watched:
            watched[eid][a : a + len(pair)] += pair

    out = score.render(cues, streams, tap, instruments, timeline)
    out["parts"] = parts
    out["bar_e"] = {k: v for k, v in parts.items() if k.startswith("bar.E.")}
    out["events"] = {k: v.hexdigest() for k, v in events.items()}
    out["starts"], out["watched"] = starts, watched
    return out


def signal_change(x, y):
    """How an isolated signal changed, without dividing by a silent or missing reference."""
    if np.array_equal(x, y):
        return "identical" if x.any() else "silent in both"
    if not x.any() or not y.any():
        return "only in the edit" if y.any() else "missing from the edit"
    d = np.sqrt(np.mean((x - y) ** 2) / np.mean(x**2))
    return f"changed, difference {20 * np.log10(d):+.1f} dB re its own level"


def compare(base, edited, ids):
    all_ids = sorted(set(base["events"]) | set(edited["events"]))
    unaffected = [e for e in all_ids if not affected(e, ids)]
    changed = [e for e in unaffected if base["events"].get(e) != edited["events"].get(e)]
    only = sorted(set(base["events"]) ^ set(edited["events"]))
    starts = [r["starts"][e] for r in (base, edited) for e in r["starts"] if affected(e, ids)]
    onset = min(starts) if starts else None
    diff = np.abs(base["mix"] - edited["mix"])
    above = np.flatnonzero(diff.max(axis=1) > LSB)
    master_diff = np.abs(base["master"] - edited["master"])
    watched = {}
    for e in WATCH:
        watched[e] = signal_change(base["watched"][e], edited["watched"][e])
    return {
        "unaffected_events": len(unaffected),
        "unaffected_identical": len(unaffected) - len(changed),
        "unaffected_changed": len(changed),
        "changed_examples": changed[:6],
        "events_only_in_one_render": only,
        "room_ir_identical": base["ir"].tobytes() == edited["ir"].tobytes(),
        "room_ir_max_abs_difference": float(np.abs(base["ir"] - edited["ir"]).max()),
        "watched_isolated_signals": watched,
        "edit_onset_seconds": None if onset is None else round(onset / R, 4),
        "premaster_max_abs_difference_before_onset": None if onset is None else float(diff[:onset].max()) if onset else 0.0,
        "premaster_first_difference_above_1_lsb_seconds": round(above[0] / R, 4) if len(above) else None,
        "premaster_max_abs_difference": float(diff.max()),
        "master_max_abs_difference_lsb": round(float(master_diff.max()) / LSB, 1),
        "master_first_second_max_abs_difference_lsb": round(float(master_diff[:R].max()) / LSB, 1),
    }


def lufs(path):
    log = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True, check=True).stderr
    summary = log[log.rindex("Summary:"):]
    value = lambda key: float(summary.split(key)[1].split()[0])
    return value("I:"), value("Peak:")


CUTS = {"opening": (0, 6), "pass": (6.5, 12.5), "reveal": (19, 25), "ending": (30, 36)}


def excerpts(original, new, folder, target=-18.0, cuts=CUTS, labels=("original", "new")):
    """Loudness-matched 24-bit WAV and AAC excerpts of the original and new masters."""
    from resonance import write

    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, (a, b) in cuts.items():
        fade = np.minimum(1, np.minimum(np.arange(round((b - a) * R)), np.arange(round((b - a) * R))[::-1]) / (0.02 * R))
        for label, master in zip(labels, (original, new)):
            x = master[round(a * R) : round(b * R)] * fade[:, None]
            raw = folder / f"{name}-{label}-raw.wav"
            write(raw, x, R)
            gain = 10 ** ((target - lufs(raw)[0]) / 20)
            raw.unlink()
            wav = folder / f"windward-{name}-{label}.wav"
            write(wav, x * gain, R)
            m4a = wav.with_suffix(".m4a")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "192k", str(m4a)], check=True)
            loud, peak = lufs(wav)
            rows.append({"excerpt": name, "seconds": [a, b], "version": label, "gain_db": round(20 * np.log10(gain), 2),
                         "lufs": loud, "true_peak_dbtp": peak, "wav": wav.name, "m4a": m4a.name})
    return rows


def main():
    ap = argparse.ArgumentParser(description="Compare one-cue edits under legacy and v1 streams.")
    ap.add_argument("--ab", type=Path, help="write loudness-matched original/new excerpts here")
    args = ap.parse_args()
    report = {"edits": {}}
    for streams in ("legacy", "v1"):
        base = run(streams)
        report[f"{streams}_events"] = len(base["events"])
        for edit, (fn, ids) in EDITS.items():
            report["edits"].setdefault(edit, {"description": fn.__doc__, "edited_ids": ids})[streams] = compare(base, run(streams, edit), ids)
        if streams == "legacy":
            original = base
    report["room"] = {"v1_vs_legacy_ir_max_abs_difference": float(np.abs(original["ir"] - base["ir"]).max())}
    for bus in ("music", "fx", "wet"):
        a, b = (float(np.sqrt(np.mean(x[bus] ** 2))) for x in (original, base))
        report["room"][f"{bus}_rms_db_change"] = round(20 * np.log10(b / a), 2)
    after = base["wet"] * score.WET_GAIN["v1"]
    before = original["wet"] * score.WET_GAIN["legacy"]
    report["room"]["return_rms_db_change"] = round(20 * np.log10(score.rms(after) / score.rms(before)), 4)
    if args.ab:
        report["ab"] = excerpts(original["master"], base["master"], args.ab)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
