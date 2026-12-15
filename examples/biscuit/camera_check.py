"""Direct the camera of a baked "Tea-cake" (1.4D) and check the worker evidence. Camera-only: picture, sound and
timing come unchanged from the 1.3F-G bake.

    python -B examples/biscuit/camera_check.py build LIBRARY BAKE OUT
    python -B examples/biscuit/camera_check.py report SCRATCH --engine-head SHA [--prior PRIOR_REMOTE_BASE]

`build` reads BAKE/{film,bakery,terrace}.json (film_check.py build) and writes four film folders under OUT:
  control   the bake as it is: the original stepped camera
  directed  camera_bakery.json and camera_terrace.json applied by director.cartoon_camera
  revised   the directed take with one local camera edit: Juniper's eyebrow snap starts 6 frames later and eases 4
            frames longer. Nothing outside the payoff shot may change
  fresh     the directed take with only its undrawn title changed, so its picture keys are cold
plus OUT/predicted.json: the film camera at every frame of each variant and the frames each comparison may change.

`report` checks the fetched worker-03 evidence in SCRATCH/remote/{control,directed,revised,seek,fresh} against
SCRATCH/predicted.json and writes SCRATCH/report.json. --prior names the 1.3F-G remote/base folder to prove source
continuity (same frames and PCM as the delivered film) and, from its stems, the PCM of the seek range.
"""

import argparse
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT)]
from director import cartoon, cartoon_camera  # noqa: E402
from examples.biscuit.film_check import LOCATION_CUT, RATE, SHOTS, STEP, decode_video  # noqa: E402

HALVES = ("bakery", "terrace")
SEEK = (1290, 1330)  # across the payoff cut at 1296 and into the eyebrow snap
VARIANTS = ("control", "directed", "revised", "fresh")


def read(path):
    return json.loads(Path(path).read_text())


def plans():
    return {h: read(HERE / f"camera_{h}.json") for h in HALVES}


def revision(plan):
    """The local camera-only revision: the eyebrow snap later and softer. One key of one shot."""
    plan = copy.deepcopy(plan)
    key = next(s for s in plan["shots"] if s["name"] == "payoff")["keys"][1]
    key.update(offset=key["offset"] + 6, ease=key["ease"] + 4)
    return plan


def film_camera(folder):
    """The camera the film shows at each source frame: the bakery before the location cut, the terrace after."""
    out = []
    for half in HALVES:
        p = read(folder / f"{half}.json")
        cues = p["cues"]
        rows = sorted([cues.get(c["at"], c["at"]), [c["center"], c["zoom"]]] for c in p["camera"])
        span = range(0, LOCATION_CUT) if half == "bakery" else range(LOCATION_CUT, SHOTS[-1][3])
        out += [cartoon.stepped(rows, f, None) for f in span]
    return out


def build(library, bake, out):
    bake, out = Path(bake), Path(out)
    out.mkdir(parents=True, exist_ok=False)
    directed = plans()
    reports = {}
    for name in VARIANTS:
        d = out / name
        d.mkdir()
        shutil.copy(bake / "film.json", d / "film.json")
        for half in HALVES:
            project = read(bake / f"{half}.json")
            if name != "control":
                plan = revision(directed[half]) if name == "revised" and half == "terrace" else directed[half]
                project, reports[(name, half)] = cartoon_camera.direct(library, project, plan)
                (d / f"{half}-camera.json").write_text(json.dumps(reports[(name, half)], indent=1) + "\n")
            if name == "fresh":
                project["title"] += " (fresh camera keys)"
            (d / f"{half}.json").write_text(json.dumps(project, indent=1) + "\n")
    cams = {name: film_camera(out / name) for name in VARIANTS}
    differ = lambda a, b: [f for f, (x, y) in enumerate(zip(cams[a], cams[b])) if x != y]  # noqa: E731
    payoff = next(s for s in SHOTS if s[0] == "payoff")
    predicted = dict(
        cameras=cams, cuts=[s[2] for s in SHOTS[1:]], seek=list(SEEK),
        directed_vs_control=differ("directed", "control"), revised_vs_directed=differ("revised", "directed"),
        revised_shot=[payoff[2], payoff[3]],
        moving={name: [f for f in range(1, len(c)) if c[f] != c[f - 1] and f not in [s[2] for s in SHOTS]]
                for name, c in cams.items()},
        reports={f"{k[0]}/{k[1]}": dict(cuts=r["cuts"], camera_keys=r["camera_keys"], moving_frames=r["moving_frames"])
                 for k, r in reports.items()})
    changed = predicted["revised_vs_directed"]
    if not changed or not all(payoff[2] <= f < payoff[3] for f in changed):
        raise ValueError(f"the revision changed frames outside the payoff shot: {changed[:5]}...")
    (out / "predicted.json").write_text(json.dumps(predicted) + "\n")
    print(f"directed differs from control on {len(predicted['directed_vs_control'])} frames; "
          f"revision changes {len(changed)} frames, {changed[0]}-{changed[-1]}")


def report(scratch, head, prior=None):
    import numpy as np

    scratch = Path(scratch)
    remote, check_dir = scratch / "remote", scratch / "check"
    predicted = read(scratch / "predicted.json")
    runs = {}
    for line in (remote / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r["state"] == "published":
            runs[r["key"]] = r
    tools = read(remote / "tools.json")
    keys = ["control", "directed", "revised", "seek", "fresh"]
    if not set(keys) <= set(runs):
        raise SystemExit(f"report needs fetched {keys}; have {sorted(runs)}")
    checks, facts = [], {}

    def check(name, ok, detail=None):
        checks.append(dict(check=name, ok=bool(ok), detail=detail))
        print("PASS" if ok else "FAIL", name, "" if detail is None else json.dumps(detail)[:300])

    rec = {k: read(remote / k / "receipt.json") for k in keys}
    frames = {k: read(remote / k / "frames.json") for k in keys}
    for k in keys:
        r, a, run, state, d = rec[k], read(remote / k / "attempt.json"), runs[k], read(check_dir / f"{k}.state.json"), remote / k
        first, end = map(int, run["range"].split(":"))
        width = run["width"]
        check(f"{k}: published on worker-03 with pinned ThorVG, engine {head[:7]}, range {first}:{end}, width {width}",
              state["id"] == a["job"] == run["job"] and state["state"] == "published" and state["worker"] == "worker-03"
              and a["cartoon"] == dict(backend="thorvg", identity=tools["cartoon_thorvg"]) and r["cartoon"] == tools["cartoon_thorvg"]
              and r["engine"]["head"] == head == state["spec"]["engine"] and not r["decoded"]["failures"]
              and r["decoded"]["video"][1:4] == [width, width * 9 // 16, end - first] == [width, width * 9 // 16, len(frames[k])]
              and r["plan"]["frames"] == [first, end] and r["samples"] == (end - first) * STEP
              and hashlib.sha256((d / "frames.json").read_bytes()).hexdigest() == r["frames_sha256"]
              and hashlib.sha256((d / "movie.mp4").read_bytes()).hexdigest() == r["mp4_sha256"],
              dict(job=run["job"], video=r["decoded"]["video"], audio=r["decoded"]["audio"]))
    full = ["control", "directed", "revised", "fresh"]
    check("every full export has 1,440 frames and 2,880,000 samples per channel",
          all(len(frames[k]) == 1440 and rec[k]["samples"] == 2880000 for k in full))
    pcm = {rec[k]["range_pcm_sha256"] for k in full}
    check("audio identity: camera-only takes keep the control's PCM exactly", len(pcm) == 1, dict(pcm=sorted(pcm)))

    def same(a, b):
        return [f for f, (x, y) in enumerate(zip(frames[a], frames[b])) if x == y]

    diff_dc = sorted(set(range(1440)) - set(same("directed", "control")))
    check("directed vs control: raw frames differ exactly where the camera differs",
          diff_dc == predicted["directed_vs_control"], dict(differ=len(diff_dc), predicted=len(predicted["directed_vs_control"])))
    diff_rd = sorted(set(range(1440)) - set(same("revised", "directed")))
    lo, hi = predicted["revised_shot"]
    check("edit isolation: the revision changes only the predicted frames, all inside the payoff shot",
          diff_rd == predicted["revised_vs_directed"] and all(lo <= f < hi for f in diff_rd),
          dict(changed=[diff_rd[0], diff_rd[-1]] if diff_rd else [], count=len(diff_rd)))
    a, e = map(int, runs["seek"]["range"].split(":"))
    check(f"absolute seek [{a},{e}) across the payoff cut matches the directed frames", frames["seek"] == frames["directed"][a:e])
    reused = sum(s["reused_frames"] for s in read(remote / "fresh" / "timing.json")["shots"].values())
    check("repeat with cold picture keys reproduces the directed raw frames, MP4 and PCM",
          reused == 0 and frames["fresh"] == frames["directed"] and rec["fresh"]["mp4_sha256"] == rec["directed"]["mp4_sha256"],
          dict(reused_frames=reused))
    if prior:
        prior = Path(prior)
        base_frames, base = read(prior / "frames.json"), read(prior / "receipt.json")
        check("source continuity: the control reproduces the delivered 1.3F-G film frames and PCM",
              frames["control"] == base_frames and rec["control"]["range_pcm_sha256"] == base["range_pcm_sha256"])
        import soundfile as sf
        from resonance.master import master
        bus = sf.read(sorted((prior / "stems").glob("shot-*/stem-bus-float64.wav"))[0])[0]
        raw = io.BytesIO()
        sf.write(raw, master(bus, RATE), RATE, format="RAW", subtype="PCM_24", endian="LITTLE")
        data = raw.getvalue()
        check("seek PCM equals the slice of the full-film bus",
              hashlib.sha256(data).hexdigest() == base["range_pcm_sha256"]
              and hashlib.sha256(data[a * STEP * 6:e * STEP * 6]).hexdigest() == rec["seek"]["range_pcm_sha256"])

    # Decoded pictures: cuts stay visible, camera moves are steady, holds do not drift.
    cuts = predicted["cuts"]
    for k in ("control", "directed"):
        video = decode_video(remote / k / "movie.mp4")
        step = np.abs(np.diff(video, axis=0)).mean(axis=(1, 2, 3))  # step[i]: frame i -> i + 1
        inshot = np.delete(step, [c - 1 for c in cuts])
        moving = [f - 1 for f in predicted["moving"][k]]
        held = np.delete(step, sorted(set([c - 1 for c in cuts] + moving)))
        facts[k] = dict(cut_min=round(float(min(step[c - 1] for c in cuts)), 2), inshot_p99=round(float(np.percentile(inshot, 99)), 2),
                        inshot_max=round(float(inshot.max()), 2), hold_p99=round(float(np.percentile(held, 99)), 2),
                        move_max=round(float(step[moving].max()), 2) if moving else None,
                        move_median=round(float(np.median(step[moving])), 2) if moving else None)
        check(f"{k}: every cut is a larger picture change than 99% of in-shot steps",
              min(step[c - 1] for c in cuts) > np.percentile(inshot, 99), facts[k])
        if k == "directed":
            check("directed: no in-shot step, move or hold, as large as the smallest cut", inshot.max() < facts[k]["cut_min"], facts[k])
    failures = sum(not c["ok"] for c in checks)
    (scratch / "report.json").write_text(json.dumps(dict(checks=checks, facts=facts, failures=failures), indent=1) + "\n")
    print(f"{len(checks) - failures} passed, {failures} failed")
    return 1 if failures else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["build", "report"])
    ap.add_argument("args", nargs="+")
    ap.add_argument("--engine-head")
    ap.add_argument("--prior")
    a = ap.parse_args(argv)
    try:
        if a.command == "build":
            build(*a.args)
        else:
            return report(*a.args, head=a.engine_head, prior=a.prior)
    except (ValueError, KeyError, OSError) as e:
        sys.exit(f"camera_check: {e}")


if __name__ == "__main__":
    sys.exit(main())
