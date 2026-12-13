"""R0.2 proof: play two real Director D0.4 exports of Windward, sunrise at 21.40 and at 21.90, and compare.

Run from this directory after fetch.py. OUT must not exist. It receives both exports and three masters.
Prints a JSON report; --clips DIR also writes loudness-matched reveal excerpts of both cuts.

    uv run --frozen --project ../../../resonance python sunrise.py OUT [--clips DIR] > sunrise.json
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edits  # noqa: E402
import score  # noqa: E402
from resonance import pcm_sha256, write  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
BASELINE = "16aa4788036180ca4540b51cef99c2932a7696ad1f9232fefc1cdd0910a9a579"  # director/results.json
SUNRISE = "bbfc9861dc4fd5035f069e6181e6aa76720d333928bddf401bd88ed7857e4f3d"  # its four warnings were reviewed
SHIFT = 24000  # 0.5 s at 48 kHz
FIXED = {"tower passes": ("pass.tower.",), "gate": ("pass.gate.", "gate."), "fleet": ("pass.fleet.",),
         "paper": ("paper.flutter",), "next bar and note": ("bar.G.", "dawn.2.")}


def export(folder, *edit):
    """A complete D0.4 handoff from Director's own command, with the D0.4 listener delay."""
    subprocess.run([sys.executable, "-S", "-m", "director.motion", "director/windward.json", "director/paths.json",
                    "director/contract.json", "--delay-seconds", "0.12503125", "--export", str(folder), *edit],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def linked_ids(cut):
    """Performances Director times from sunrise. Sub-events match by prefix."""
    return sorted(score.PERFORMANCE.get(n, n) for n, c in cut["cues"].items()
                  if c.get("event") == "sunrise" and score.DIRECTOR[n] in ("point", "span") and n != "sound.grid")


def under(eid, ids):
    return any(eid == i or eid.startswith(i + ".") for i in ids)


def premaster(a, b, onset):
    """Pre-master differences before the first moved sound or automation ramp, and where they exceed one 24-bit step."""
    diff = np.abs(a["mix"] - b["mix"]).max(axis=1)
    wet = np.abs(a["wet"] - b["wet"]).max(axis=1)
    above = np.flatnonzero(diff > edits.LSB)
    m = np.abs(a["master"] - b["master"])
    return {"onset_sample": int(onset), "mix_max_abs_difference_before_onset": float(diff[:onset].max()),
            "wet_max_abs_difference_before_onset": float(wet[:onset].max()),
            "first_mix_difference_above_1_lsb_sample": int(above[0]) if len(above) else None,
            "master_max_abs_difference_lsb": round(float(m.max()) / edits.LSB, 1),
            "master_first_second_max_abs_difference_lsb": round(float(m[: score.R].max()) / edits.LSB, 1)}


def prove(out, clips=None, instruments="instruments"):
    """Export both cuts into out, a new directory, render them and the default score, and report."""
    out.mkdir(parents=True)
    export(out / "before")
    export(out / "after", "--set", "sunrise", "21.90")
    before = score.timeline(out / "before", expected=BASELINE)
    try:
        score.timeline(out / "after")
        raise SystemExit("an export with warnings was accepted without review")
    except ValueError as error:
        refused = str(error)
    after = score.timeline(out / "after", reviewed=SUNRISE)

    runs = {"default": edits.run("v1", instruments=instruments),
            "before": edits.run("v1", instruments=instruments, timeline=before),
            "after": edits.run("v1", instruments=instruments, timeline=after)}
    hashes = {}
    for name, r in runs.items():
        write(out / f"{name}.wav", r["master"], score.R)
        hashes[name] = pcm_sha256(out / f"{name}.wav")[0]
    a, b = runs["before"], runs["after"]
    ids = linked_ids(after)
    linked = sorted(e for e in a["parts"].keys() | b["parts"].keys() if under(e, ids))
    fixed = sorted(e for e in a["parts"].keys() | b["parts"].keys() if not under(e, ids))
    moved = [e for e in linked if [(s + SHIFT, *rest) for s, *rest in a["parts"].get(e, [])] == b["parts"].get(e)]
    same = [e for e in fixed if a["parts"].get(e) == b["parts"].get(e)]
    knots = {}
    for curve in a["knots"]:
        delta = [y - x for x, y in zip(a["knots"][curve], b["knots"][curve])]
        knots[curve] = {"moved_24000": delta.count(SHIFT), "fixed": delta.count(0), "other": len(delta) - delta.count(SHIFT) - delta.count(0)}
    # A moved knot changes the ramp from the knot before it.
    onset = min([min(p[0] for p in a["parts"][e]) for e in linked]
                + [int(a["knots"][c][i - 1]) for c in a["knots"] for i, (x, y) in
                   enumerate(zip(a["knots"][c], b["knots"][c])) if x != y])
    sound = lambda cut, name: cut["cues"][name]["points"][0]["cue_sample"]
    grid = {}
    for label, cut in (("before", before), ("after", after)):
        sun = sound(cut, "orchestra.bar")
        grid[label] = {"sunrise_sample": sun, "grid_tick0_lead": cut["cues"]["sound.grid"]["ticks"][0]["cue_sample"] - sun,
                       "crash_lead": sound(cut, "sound.crash") - sun, "gong_lead": sound(cut, "sound.gong") - sun,
                       "reveal_ticks_sounding": sorted(int(e.rsplit(".", 1)[1]) for e in runs[label]["parts"]
                                                       if e.startswith(score.REVEAL + ".tick."))}
    d, t = runs["default"]["parts"], a["parts"]
    report = {
        "revisions": {"before": before["revision"], "after": after["revision"]},
        "warnings": [w["message"] for w in after["warnings"]],
        "unreviewed_export_refused": refused,
        "master_pcm_sha256": hashes,
        "director": grid,
        "linked": {"performances": ids, "events": len(linked), "moved_exactly_24000_samples": len(moved),
                   "contributions": sum(len(b["parts"].get(e, [])) for e in linked),
                   "not_moved": [e for e in linked if e not in moved]},
        "fixed": {"events": len(fixed), "identical": len(same), "changed": [e for e in fixed if e not in same],
                  "identical_of_group": {g: [sum(e.startswith(ps) for e in same), sum(e.startswith(ps) for e in fixed)]
                                         for g, ps in FIXED.items()},
                  "room_ir_identical": a["ir"].tobytes() == b["ir"].tobytes()},
        "knots": knots,
        "premaster": premaster(a, b, onset),
        "timeline_baseline_vs_default": {
            "events_identical": sum(d.get(e) == t.get(e) for e in d.keys() | t.keys()), "events": len(d.keys() | t.keys()),
            "differ": sorted(e for e in d.keys() | t.keys() if d.get(e) != t.get(e)),
            "watched": {e: edits.signal_change(runs["default"]["watched"][e], a["watched"][e]) for e in edits.WATCH},
            "mix_max_abs_difference": float(np.abs(runs["default"]["mix"] - a["mix"]).max())},
    }
    if clips:
        report["clips"] = edits.excerpts(a["master"], b["master"], clips, cuts={"sunrise": (19.5, 25.5)},
                                         labels=("2140", "2190"))
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path, help="a new directory for both exports and the three masters")
    ap.add_argument("--clips", type=Path, help="write loudness-matched reveal excerpts of both cuts here")
    args = ap.parse_args()
    print(json.dumps(prove(args.out, args.clips), indent=1))


if __name__ == "__main__":
    main()
