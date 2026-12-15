"""Check the 1.3C-E claims for "One muffin left" against fetched Farm evidence only.

    python -B examples/biscuit/scene_check.py variants LIBRARY BAKED.json OUT
    python -B examples/biscuit/scene_check.py predict LIBRARY BASE.json REPLACE.json STALE.json OUT/predicted.json
    python -B examples/biscuit/scene_check.py report OUT --library LIBRARY --engine-head SHA

`variants` writes OUT/base/, OUT/replace/ and OUT/stale/, each a scene.json beside film.json. replace swaps the
payoff line for its alternate take (dialogue/milo_calmly@2) and drops that line's mouth correction; stale keeps the
correction, which still names the first take. `predict` needs no worker. It reads two baked projects (the scene, and the same scene with the payoff line replaced by
its alternate take) and Director's own evaluation of every frame. It writes the frames the replacement may change,
each line's start, cut, and closure frames, and the refusal of a project that still carries the old take's mouth
correction (STALE.json).

`report` reads OUT/remote/KEY/ as written by `farm fetch` (`--stems` for base and replace) for these keys:
base (full, stems), fresh (full, own undrawn title, so cold picture keys), seek (a range across the mid-line cut),
replace (full, stems) and, when present, hd (full at 1920). It also reads OUT/remote/runs.jsonl (one line per job:
key, job, range "A:B", submit_to_fetch_s) and tools.json (worker-03's report from `farm workers --json`), then
writes OUT/report.json. It decodes the MP4s and stems; it renders nothing.
"""

import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import wave

RATE, FPS = 48000, 24
STEP = RATE // FPS


def read(path):
    return json.loads(Path(path).read_text())


# ---------- variants and predict (Director data only) ----------

def variants(library, baked, out):
    from director import cartoon
    base = read(baked)
    film = Path(__file__).with_name("scene-film.json").read_text()
    replace = dict(base, refs=dict(base["refs"], milo_calmly="dialogue/milo_calmly@2"),
                   mouth_overrides={k: v for k, v in base["mouth_overrides"].items() if k != "milo_calmly"})
    stale = dict(replace, mouth_overrides=base["mouth_overrides"])
    for key, project in (("base", base), ("replace", replace), ("stale", stale)):
        if key != "base":
            project["library"] = cartoon.resolve(Path(library), dict(project), pinned=False)[1].lock()
        d = Path(out) / key
        d.mkdir(parents=True, exist_ok=True)
        (d / "scene.json").write_text(json.dumps(project, indent=1) + "\n")
        (d / "film.json").write_text(film)
    print(f"variants in {out}")


def predict(library, base_path, replace_path, stale_path, out):
    from director import cartoon
    lib = Path(library)
    pics, lines = {}, {}
    for key, path in (("base", base_path), ("replace", replace_path)):
        project = read(path)
        prepared = cartoon.prepare(lib, project, project["canvas"]["width"], project["canvas"]["height"])
        pics[key] = prepared["picture"]
        lines[key] = {e["instance"]: dict(start=e["start_sample"], samples=e["samples"], speaker=e["speaker"],
                                          clip=e["clip"], sha256=e["sha256"])
                      for e in prepared["sound"] if e["call"] == "director.clip"}
    frames = pics["base"]["clock"]["frames"]
    state = {k: [json.dumps(cartoon.evaluate(p, f), sort_keys=True) for f in range(frames)] for k, p in pics.items()}
    changed = [f for f in range(frames) if state["base"][f] != state["replace"][f]]
    closures = {}
    for f, speaker, shape, clip in pics["base"]["mouth"]:
        if shape == "A":
            closures.setdefault(clip, []).append(f)
    held = {k: [f for f in range(1, frames) if state[k][f] == state[k][f - 1]] for k in state}
    try:
        project = read(stale_path)
        cartoon.prepare(lib, project, project["canvas"]["width"], project["canvas"]["height"])
        stale = None
    except ValueError as e:
        stale = str(e)
    drawn = []
    for clip, fs in closures.items():
        speaker = next(m[1] for m in pics["base"]["mouth"] if m[3] == clip)
        for f in fs:
            layer = next(l for l in cartoon.evaluate(pics["base"], f)["layers"] if l["id"] == f"{speaker}/mouth")
            drawn.append([f, "A" if layer["drawing"] == f"{speaker}/mouth_a" else layer["drawing"], clip])
    film = read(Path(base_path).with_name("film.json"))
    cuts = [c["first"] for c in film["clips"][1:]]
    Path(out).write_text(json.dumps(dict(
        frames=frames, cuts=cuts, changed=changed, lines=lines, closures=closures, held=held,
        mouth=pics["base"]["mouth"], mouth_drawn=drawn, cues=read(base_path)["cues"], stale_refusal=stale), indent=1) + "\n")
    print(f"predicted: {len(changed)} changed frames, stale refusal: {stale!r}")


# ---------- report (fetched evidence only) ----------

REQUIRED = ("base", "fresh", "seek", "replace")


def matches_export(key, run, spec, receipt):
    """Check each job against the benchmark, even if its log and receipt agree on a wrong request."""
    width, height = (1920, 1080) if key == "hd" else (960, 540)
    first, end = (480, 530) if key == "seek" else (0, 720)
    settings = receipt["plan"]["settings"]
    return (run["width"] == spec["width"] == settings["width"] == width
            and settings["height"] == height
            and receipt["decoded"]["video"][1:4] == [width, height, end - first]
            and run["range"] == f"{first}:{end}"
            and spec["frames"] == receipt["plan"]["frames"] == [first, end]
            and receipt["samples"] == (end - first) * STEP)


def report(out, library, head):
    import numpy as np
    import soundfile as sf
    from resonance.master import master

    out = Path(out)
    remote = out / "remote"
    pred = read(out / "predicted.json")
    tools = read(remote / "tools.json")["report"]["tools"]
    tools = dict(thorvg=tools["cartoon_thorvg"], worker_revision=tools["worker_revision"])
    runs = {}
    for line in (remote / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        runs[r["key"]] = r  # the last run of each key is the one checked
    keys = [k for k in (*REQUIRED, "hd") if (remote / k / "receipt.json").is_file()]
    checks, facts = [], {}
    missing = [k for k in REQUIRED if k not in keys]
    if missing:
        raise SystemExit(f"report needs fetched evidence for {missing}")

    def check(name, ok, detail=None):
        checks.append(dict(check=name, ok=bool(ok), detail=detail))
        print("PASS" if ok else "FAIL", name, "" if detail is None else json.dumps(detail)[:300])

    rec = {k: read(remote / k / "receipt.json") for k in keys}
    frames = {k: read(remote / k / "frames.json") for k in keys}
    attempt = {k: read(remote / k / "attempt.json") for k in keys}
    n = pred["frames"]
    for k in keys:
        r, a, run, state = rec[k], attempt[k], runs[k], read(out / f"{k}.state.json")
        first, end = map(int, run["range"].split(":"))
        d = remote / k
        check(f"{k}: published on worker-03 with pinned ThorVG and the submitted engine head, range and width",
              state["id"] == a["job"] == run["job"] and state["state"] == run["state"] == "published"
              and state["worker"] == a["worker"] == "worker-03" and len(state["attempts"]) == 1
              and a["cartoon"] == dict(backend="thorvg", identity=tools["thorvg"])
              and r["cartoon_backend"] == "thorvg" and r["cartoon"] == tools["thorvg"] and r["engine"]["head"] == head
              and not r["decoded"]["failures"] and r["decoded"]["video"][3] == end - first == len(frames[k])
              and r["plan"]["frames"] == [first, end] and r["plan"]["samples_range"] == [first * STEP, end * STEP]
              and state["attempts"][0]["id"] == a["attempt"] and state["spec"]["engine"] == head
              and matches_export(k, run, state["spec"], r)
              and hashlib.sha256((d / "frames.json").read_bytes()).hexdigest() == r["frames_sha256"]
              and hashlib.sha256((d / "movie.mp4").read_bytes()).hexdigest() == r["mp4_sha256"],
              dict(job=run["job"], engine=r["engine"]["head"], worker_revision=tools["worker_revision"],
                   range=[first, end], width=run["width"], video=r["decoded"]["video"], audio=r["decoded"]["audio"]))
    check("base: 720 frames, 1,440,000 samples per channel", len(frames["base"]) == n == 720 and rec["base"]["samples"] == 1440000
          and rec["base"]["decoded"]["video"][3] == 720)
    reused = sum(s["reused_frames"] for s in read(remote / "fresh" / "timing.json")["shots"].values())
    check("fresh independent export, with cold picture keys, matches base raw frames and PCM",
          reused == 0 and frames["fresh"] == frames["base"]
          and rec["fresh"]["range_pcm_sha256"] == rec["base"]["range_pcm_sha256"], dict(reused_frames=reused))

    def bus(k):
        paths = sorted((remote / k / "stems").glob("shot-*/stem-bus-float64.wav"))
        b, rate = sf.read(paths[0])
        same = all(np.array_equal(sf.read(p)[0], b) for p in paths[1:])
        return b, rate, same, len(paths)

    def pcm24(b):
        raw = io.BytesIO()
        sf.write(raw, master(b, RATE), RATE, format="RAW", subtype="PCM_24", endian="LITTLE")
        return raw.getvalue()

    stems = {}
    for k in ("base", "replace"):
        if k not in keys:
            continue
        b, rate, same, shots = bus(k)
        stems[k] = b
        check(f"{k}: every shot carries the same full-length bus (one source clock)",
              shots == len(pred["cuts"]) + 1 and same and rate == RATE and b.shape == (1440000, 2),
              dict(shots=shots))
        check(f"{k}: the returned bus reproduces the full-film PCM receipt",
              hashlib.sha256(pcm24(b)).hexdigest() == rec[k]["range_pcm_sha256"])
    base_pcm = pcm24(stems["base"])
    a, e = map(int, runs["seek"]["range"].split(":"))
    check(f"seek [{a},{e}) across the mid-line cut matches base raw frames",
          a < 502 < e and frames["seek"] == frames["base"][a:e], dict(range=[a, e]))
    check("seek range PCM equals the base slice",
          hashlib.sha256(base_pcm[a * STEP * 6:e * STEP * 6]).hexdigest() == rec["seek"]["range_pcm_sha256"])

    # The mid-line cut: one continuous spoken clip, heard once, owned by one bus.
    cut = next(c for c in pred["cuts"] if any(l["start"] < c * STEP < l["start"] + l["samples"] for l in pred["lines"]["base"].values()))
    line_id, line = next((i, l) for i, l in pred["lines"]["base"].items() if l["start"] < cut * STEP < l["start"] + l["samples"])
    others = [c for c in pred["cuts"] if c != cut and any(l["start"] < c * STEP < l["start"] + l["samples"]
                                                         for l in pred["lines"]["base"].values())]
    check("exactly one hard cut falls inside a spoken line", not others, dict(cut=cut, line=line_id))
    dia = {k: sf.read(next((remote / k / "stems").glob("shot-0000/stem-dialogue.wav")))[0] for k in stems}
    with wave.open(str(Path(library) / "dialogue" / line["clip"].split("@")[0].split("/")[-1] /
                       f"{line['clip'].split('@')[1]}.wav")) as w:
        clip = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float) / 32768
    s0 = line["start"]
    seg = dia["base"][s0:s0 + len(clip)]
    gains = [float(np.dot(seg[:, c], clip) / np.dot(clip, clip)) for c in (0, 1)]
    resid = max(float(np.abs(seg[:, c] - gains[c] * clip).max()) for c in (0, 1))
    before = float(np.abs(dia["base"][s0 - STEP:s0]).max())
    after = float(np.abs(dia["base"][s0 + len(clip):s0 + len(clip) + STEP]).max())
    check("the cut line sits once, sample-exact, in the dialogue stem across the cut",
          resid < 1e-6 and min(gains) > 0.1 and before == 0 and after == 0,
          dict(line=line_id, first_sample=s0, cut_sample=cut * STEP, samples=len(clip), gains=gains, residual=resid))
    # The decoded movie (AAC, every stem mixed): the clip correlates once, at its own start, one second either side.
    dec = decode_audio(remote / "base" / "movie.mp4")
    lo = s0 - RATE
    mono = dec[lo:s0 + len(clip) + RATE].mean(axis=1)
    size = len(mono) + len(clip)
    corr = np.fft.irfft(np.fft.rfft(mono, size) * np.conj(np.fft.rfft(clip, size)), size)[:len(mono) - len(clip) + 1]
    peak = int(np.argmax(corr))
    others = np.abs(np.delete(corr, np.arange(max(0, peak - STEP), peak + STEP)))
    ratio = float(corr[peak] / max(1e-12, others.max()))
    check("decoded movie audio: the cut line is heard once, at its scheduled sample",
          abs(lo + peak - s0) <= 2 and ratio > 2, dict(peak=lo + peak, scheduled=s0, peak_to_next=round(ratio, 2)))

    # Lines and mouth closures on their frames.
    for k in stems:
        onsets = {o["instance"]: o for s in rec[k]["sources"].values() for o in s["onsets"]}
        lines = pred["lines"]["base"] if k == "base" else pred_lines_replace(pred)
        ok = all(onsets[i]["onset_sample"] == onsets[i]["scheduled_sample"] == l["start"] for i, l in lines.items())
        check(f"{k}: every line starts on its scheduled sample", ok, {i: l["start"] for i, l in lines.items()})
    # Picture follows the cue: every Rhubarb A in the line draws the closed mouth (mouth_a) on its frame.
    mouths = {f: s for f, s, _ in pred["mouth_drawn"]}
    check("every predicted closure frame draws mouth_a for its speaker",
          all(mouths.get(f) == "A" for fs in pred["closures"].values() for f in fs), pred["closures"])
    if pred["held"]["base"]:
        check("base: every predicted hold repeats the preceding picture",
              all(frames["base"][f] == frames["base"][f - 1] for f in pred["held"]["base"]),
              dict(held=len(pred["held"]["base"])))

    # Replacement: only the predicted frames and the replaced line change.
    if "replace" in keys:
        diff = [f for f in range(n) if frames["base"][f] != frames["replace"][f]]
        check("replace changes exactly the predicted frames; unrelated performances keep their hashes",
              diff == pred["changed"], dict(changed=span(diff), predicted=span(pred["changed"])))
        new = pred_lines_replace(pred)[line_id]
        lo, hi = line["start"], max(line["start"] + line["samples"], new["start"] + new["samples"])
        d = np.nonzero(np.abs(dia["base"] - dia["replace"]).max(axis=1))[0]
        check("replace: the dialogue stem differs only inside the replaced line", len(d) and lo <= d.min() and d.max() < hi,
              dict(first=int(d.min()) if len(d) else None, last=int(d.max()) if len(d) else None, span=[lo, hi]))
        for stem in ("effects", "ambience", "music"):
            a = sorted((remote / "base" / "stems").glob(f"shot-0000/stem-{stem}.wav"))
            b = sorted((remote / "replace" / "stems").glob(f"shot-0000/stem-{stem}.wav"))
            check(f"replace: {stem} stem present and identical",
                  len(a) == len(b) == 1 and np.array_equal(sf.read(a[0])[0], sf.read(b[0])[0]))
        check("the old take's mouth correction is refused as stale before any render",
              "stale overrides" in (pred["stale_refusal"] or ""), pred["stale_refusal"])

    # Both channels, decoded.
    dec = decode_audio(remote / "base" / "movie.mp4")
    rms = lambda a: float(np.sqrt((a ** 2).mean()))
    left, right = rms(dec[:, 0]), rms(dec[:, 1])
    check("decoded movie: both channels carry sound", left > 1e-3 and right > 1e-3, dict(left=left, right=right))
    glad = next(l for l in pred["lines"]["base"].values() if l["clip"].startswith("dialogue/juniper_so_glad"))
    a, b = glad["start"], glad["start"] + glad["samples"]
    check("Juniper's last line is panned right (pan 0.2): right louder than left during her last line",
          rms(dec[a:b, 1]) > rms(dec[a:b, 0]) * 1.1, dict(left=rms(dec[a:b, 0]), right=rms(dec[a:b, 1])))

    facts["timings"] = {k: dict(submit_to_fetch_s=runs[k]["submit_to_fetch_s"], worker_render_s=attempt[k]["seconds"]["render"],
                                inputs_s=attempt[k]["seconds"]["inputs"]) for k in keys if k in runs}
    facts["identities"] = dict(worker="worker-03", worker_revision=tools["worker_revision"], thorvg=tools["thorvg"],
                               engine=head)
    failures = sum(not c["ok"] for c in checks)
    (out / "report.json").write_text(json.dumps(dict(checks=checks, facts=facts, failures=failures), indent=1) + "\n")
    print(f"{len(checks) - failures} passed, {failures} failed")
    return 1 if failures else 0


def pred_lines_replace(pred):
    return pred["lines"]["replace"]


def span(fs):
    """Half-open runs of frame numbers."""
    out = []
    for f in fs:
        if out and out[-1][1] == f:
            out[-1][1] = f + 1
        else:
            out.append([f, f + 1])
    return out


def decode_audio(movie):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(movie), "-map", "0:a:0", "-f", "f32le",
                          "-ac", "2", "-ar", str(RATE), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).astype(float)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    v = sub.add_parser("variants")
    for a in ("library", "baked", "out"):
        v.add_argument(a)
    p = sub.add_parser("predict")
    for a in ("library", "base", "replace", "stale", "out"):
        p.add_argument(a)
    r = sub.add_parser("report")
    r.add_argument("out")
    r.add_argument("--library", required=True)
    r.add_argument("--engine-head", required=True, help="the engine commit the worker was expected to run")
    a = ap.parse_args(argv)
    if a.command == "variants":
        variants(a.library, a.baked, a.out)
        return 0
    if a.command == "predict":
        predict(a.library, a.base, a.replace, a.stale, a.out)
        return 0
    return report(a.out, a.library, a.engine_head)


if __name__ == "__main__":
    sys.exit(main())
