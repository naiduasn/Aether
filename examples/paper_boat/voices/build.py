"""Voice production for "The Paper Boat" (1.5D): recording script, take ledger, casting gates and exact placement.

    python -B examples/paper_boat/voices/build.py script [--story STORY] OUT
    python -B examples/paper_boat/voices/build.py take LINE WAV --voices ROOT --performer P --permission REF
                                                  --source S --recorded DATE --license L [--script TEXT] [--note N]
    python -B examples/paper_boat/voices/build.py select LINE TAKE
    python -B examples/paper_boat/voices/build.py reject LINE TAKE --reason R
    python -B examples/paper_boat/voices/build.py build [--story STORY] VOICES LIBRARY OUT [--silent] [--rhubarb EXE]
                                                  [--recognizer pocketSphinx|phonetic] [--require approved]
    python -B examples/paper_boat/voices/build.py cue [--story STORY] LIBRARY LINE SAMPLE SHAPE|-

Inputs in Git, next to this file: roles.json (briefs and the casting state of each role), takes.json (every take,
with its WAV's SHA-256, provenance and permission reference) and overrides.json (hand corrections to Rhubarb cues).
The story is ../story/story.json (1.5A): fps, frames, sample_rate and lines [{id, speaker, start, end, text}] in
absolute zero-based frames, half-open. WAVs never enter Git: a take's `path` is relative to the VOICES folder.

`script` writes OUT/script.txt (the recording script: each line with its shot, the line before it, the role brief
and its time budget) and OUT/manifest.json (one row per line: span in frames and samples, casting state, the
selected take or MISSING).

`take` records a WAV already in VOICES as the next take of LINE: 48 kHz 16-bit mono only, with a performer, a
permission reference, a source and a date. It never copies, edits or creates audio. `select` makes a take the one
used (a replacement: the previous selection becomes superseded, its history kept); `reject` retires one.

`build` imports each selected, usable take into LIBRARY as dialogue/LINE@TAKE with director.speech (pinned Rhubarb
1.14.0, cues stored as sample offsets) and writes OUT/dialogue.json, a fragment for the film project: `refs`,
`dialogue` [{speaker, clip, at, end, pan}] and `mouth_overrides`. Every line starts exactly on sample
start * samples_per_frame; a take longer than its span is refused, never trimmed. A take is usable only when its
role is `temp` or `approved` and it was recorded by that role's performer, its WAV is present and its
bytes match the ledger. Every other line is MISSING in OUT/manifest.json. With --silent a missing line gets a
digital-silence placeholder of exactly its span (dialogue/LINE_silent@N, F0 mouth []), so timing, captions and
the mix can be built before anyone records. Placeholders are marked as such in their rights and in the manifest.
--require approved exits 1 unless every line is an approved recording (the delivery gate).

`cue` records one Rhubarb correction for LINE's selected take in overrides.json, bound to the take's audio and
generated cues as director.speech requires. A replaced take makes its corrections stale: build drops them from
the fragment and lists them under stale_overrides for review instead of failing the film.

Use merge(project, fragment) for a whole film. For each unlocked 1.5C stage, use
merge_stage(project, fragment, shot_plan, stage) with shot_plan.json from the same board build.
This replaces C's optional dialogue defaults with the selected takes or explicit silent placeholders.
Lock the resulting project before export. Imported items are immutable. After a casting state,
scope or script change, stage a fresh Library and relock the affected projects. Permission references must match the current casting record.
"""

import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sys
import wave

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT)]
from director import speech  # noqa: E402
from director.revision import digest  # noqa: E402

STORY = HERE.parent / "story" / "story.json"
ROLES, TAKES, OVERRIDES = HERE / "roles.json", HERE / "takes.json", HERE / "overrides.json"
ID = re.compile(r"[a-z][a-z0-9_]*")
RATE, FPS = 48000, 24
STATES = ("unassigned", "temp", "approved")
TAKE_STATES = ("candidate", "selected", "superseded", "rejected")
PERMISSION = ("ref", "scope", "granted_by", "date")
PLACEHOLDER = dict(license="CC0-1.0", author="Aether contributors",
                   note="PLACEHOLDER: digital silence of the line's exact span, for timing only. No performance. "
                        "Replace with an authorized recording (examples/paper_boat/voices/build.py).")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, value):
    Path(path).write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}: expected nonempty text")
    return value


def file_sha(path):
    h = sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------- inputs ----------

def story(path):
    """The 1.5A story, checked only as far as voices depend on it."""
    s = read(path)
    if s.get("fps") != FPS or s.get("sample_rate") != RATE:
        raise ValueError(f"{path}: voices expect {FPS} fps and {RATE} Hz, got {s.get('fps')} and {s.get('sample_rate')}")
    frames = s["frames"]
    seen = set()
    for i, line in enumerate(s["lines"]):
        label = f"{path} lines[{i}]"
        if not ID.fullmatch(str(line.get("id"))) or line["id"] in seen:
            raise ValueError(f"{label}: expected a unique lowercase snake_case id")
        seen.add(line["id"])
        if not (type(line["start"]) is int and type(line["end"]) is int and 0 <= line["start"] < line["end"] <= frames):
            raise ValueError(f"{label}: span [{line['start']}, {line['end']}) must lie in [0, {frames})")
        text(line["text"], label)
    return s


def roles():
    r = read(ROLES)["roles"]
    for name, role in r.items():
        c = role["casting"]
        if c["state"] not in STATES:
            raise ValueError(f"roles.json {name}: unknown casting state {c['state']!r}")
        if c["state"] != "unassigned":
            text(c["performer"], f"roles.json {name} performer")
            if not isinstance(c.get("permission"), dict):
                raise ValueError(f"roles.json {name}: expected a permission record")
            for k in PERMISSION:
                text((c["permission"] or {}).get(k), f"roles.json {name} permission.{k}")
    return r


def takes():
    t = read(TAKES)["takes"]
    for i, take in enumerate(t):
        if take["state"] not in TAKE_STATES:
            raise ValueError(f"takes.json [{i}]: unknown state {take['state']!r}")
    for line in {t["line"] for t in t}:
        if sum(1 for x in t if x["line"] == line and x["state"] == "selected") > 1:
            raise ValueError(f"takes.json: more than one selected take for {line}")
    return t


def shot_of(s, frame):
    return next((sh["id"] for sh in s.get("shots", []) if sh["start"] <= frame < sh["end"]), None)


# ---------- the take ledger ----------

def add_take(line, wav, voices, performer, permission, source, recorded, license, script=None, note=""):
    voices, wav = Path(voices).resolve(), Path(wav).resolve()
    rel = wav.relative_to(voices).as_posix()  # ValueError when the WAV is outside VOICES
    with wave.open(str(wav)) as w:
        facts = dict(rate=w.getframerate(), width=w.getsampwidth(), channels=w.getnchannels(), samples=w.getnframes())
    if (facts["rate"], facts["width"], facts["channels"]) != (RATE, 2, 1) or not facts["samples"]:
        raise ValueError(f"{wav}: expected nonempty {RATE} Hz 16-bit mono PCM, got {facts}")
    if not ID.fullmatch(line):
        raise ValueError(f"{line!r}: expected a story line id")
    for k, v in dict(performer=performer, permission=permission, source=source, recorded=recorded, license=license).items():
        text(v, k)
    ledger = read(TAKES)
    h = file_sha(wav)
    if any(t["sha256"] == h for t in ledger["takes"]):
        raise ValueError(f"{wav}: these bytes are already a take")
    n = 1 + max((t["take"] for t in ledger["takes"] if t["line"] == line), default=0)
    take = dict(line=line, take=n, state="candidate", path=rel, sha256=h, samples=facts["samples"], performer=performer,
                permission_ref=permission, source=source, recorded=recorded, license=license, note=note)
    if script:
        take["script"] = script  # what was actually said, when it differs from the story
    ledger["takes"].append(take)
    write(TAKES, ledger)
    print(f"{line} take {n}: {facts['samples']} samples ({facts['samples'] / RATE:.3f} s), sha256 {h[:12]}")
    return take


def set_state(line, n, state, reason=None):
    ledger = read(TAKES)
    hit = [t for t in ledger["takes"] if t["line"] == line and t["take"] == n]
    if not hit:
        raise ValueError(f"no take {n} of {line}")
    if state == "selected":
        if hit[0]["state"] == "rejected":
            raise ValueError(f"cannot select rejected take {n} of {line}")
        for t in ledger["takes"]:
            if t["line"] == line and t["state"] == "selected":
                t["state"] = "superseded"
    hit[0]["state"] = state
    if reason:
        hit[0]["reason"] = reason
    write(TAKES, ledger)


# ---------- status and script ----------

def status(s, voices=None):
    """One row per story line: span, casting, the usable selected take or why there is none."""
    r, t = roles(), takes()
    step = s["sample_rate"] // s["fps"]
    rows = []
    for line in s["lines"]:
        role = r.get(line["speaker"])
        if role is None:
            raise ValueError(f"line {line['id']}: no role {line['speaker']!r} in roles.json")
        c = role["casting"]
        span = (line["end"] - line["start"]) * step
        row = dict(id=line["id"], speaker=line["speaker"], text=line["text"], shot=shot_of(s, line["start"]),
                   start=line["start"], end=line["end"], start_sample=line["start"] * step, span_samples=span,
                   casting=c["state"], take=None, status="MISSING", reason=None)
        sel = next((x for x in t if x["line"] == line["id"] and x["state"] == "selected"), None)
        why = None
        if sel is None:
            why = "no selected take"
        elif c["state"] == "unassigned":
            why = "role is unassigned"
        elif sel["performer"] != c["performer"]:
            why = f"take {sel['take']} is by {sel['performer']}, not the {c['state']} performer {c['performer']}"
        elif sel["permission_ref"] != c["permission"]["ref"]:
            why = f"take {sel['take']} permission does not match the current casting permission"
        elif sel["samples"] > span:
            why = f"take {sel['take']} overruns its span by {sel['samples'] - span} samples; trim the recording or widen the span in 1.5A"
        elif voices is not None:
            wav = Path(voices) / sel["path"]
            if not wav.is_file():
                why = f"take {sel['take']} WAV is not in {voices}"
            elif file_sha(wav) != sel["sha256"]:
                why = f"take {sel['take']} WAV bytes no longer match the ledger"
        if why:
            row["reason"] = why
        else:
            row.update(take=sel["take"], sha256=sel["sha256"], samples=sel["samples"], performer=sel["performer"],
                       status="approved" if c["state"] == "approved" else "temp")
        rows.append(row)
    return rows


def script(story_path, out):
    s, r = story(story_path), roles()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = status(s)
    lines = ["THE PAPER BOAT · recording script (generated from story/story.json; do not edit by hand)",
             "Record 48 kHz 16-bit mono, close and dry; trim each take to at most 0.1 s of room tone either side.",
             "Each line must fit its budget; longer takes are refused, never trimmed by the build.", ""]
    for speaker in sorted({x["speaker"] for x in rows}):
        role = r[speaker]
        lines += [f"== {speaker.upper()} · {role['character']}", f"Casting: {role['casting']['state']}",
                  f"Brief: {role['brief']}", f"Range: {role['range']}", f"Notes: {role['notes']}", ""]
        for i, x in enumerate(rows):
            if x["speaker"] != speaker:
                continue
            before = rows[i - 1] if i else None
            action = next((sh.get("action", "") for sh in s.get("shots", []) if sh["id"] == x["shot"]), "")
            lines += [f"[{x['id']}]  shot {x['shot'] or '-'}  frames {x['start']}-{x['end']}  "
                      f"budget {x['span_samples'] / RATE:.2f} s  status {x['status']}",
                      f"  {speaker.upper()}: {x['text']}"]
            if before:
                lines.append(f"  (after {before['speaker'].upper()}: {before['text']})")
            if action:
                lines.append(f"  Action: {action}")
            lines.append("")
    (out / "script.txt").write_text("\n".join(lines), encoding="utf-8")
    write(out / "manifest.json", dict(film_id=s.get("film_id"), sample_rate=RATE, fps=FPS, lines=rows))
    missing = sum(x["status"] == "MISSING" for x in rows)
    print(f"script for {len(rows)} lines in {out}; {missing} MISSING")


# ---------- library and placement ----------

def placeholder(library, line, speaker, samples):
    """A digital-silence F0 item of exactly `samples`: the existing version with those bytes, or the next one."""
    folder = Path(library) / "dialogue" / f"{line['id']}_silent"
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(2 * samples))
    data = buf.getvalue()
    h = sha256(data).hexdigest()
    v = 1
    while (folder / f"{v}.json").exists():
        if read(folder / f"{v}.json")["audio_sha256"] == h:
            return f"dialogue/{folder.name}@{v}"
        v += 1
    folder.mkdir(parents=True, exist_ok=True)
    item = dict(kind="dialogue", rights=PLACEHOLDER, speaker=speaker, script=line["text"], audio=f"{v}.wav",
                audio_sha256=h, mouth=[])
    speech.write_new(folder / f"{v}.wav", data)
    speech.write_new(folder / f"{v}.json", (json.dumps(item, indent=1, ensure_ascii=False) + "\n").encode())
    return f"dialogue/{folder.name}@{v}"


def rights(take, role):
    c = role["casting"]
    return dict(license=take["license"], author=take["performer"],
                note=f"{c['state'].upper()} casting. Recorded {take['recorded']} ({take['source']}). Permission "
                     f"{take['permission_ref']}" + (f", scope {c['permission']['scope']}" if c["permission"] else "")
                     + f". Take {take['take']} of {take['line']}, sha256 {take['sha256']}." + (f" {take['note']}" if take.get("note") else ""))


def imported(library, ref, take):
    """The Library item for a take: imported once, then checked against the ledger on every build."""
    path = Path(library) / "dialogue" / take["line"] / f"{take['take']}.json"
    if path.exists():
        item = read(path)
        if item["audio_sha256"] != take["sha256"]:
            raise ValueError(f"{ref} in the Library holds other audio than take {take['take']} of {take['line']}")
        wav = path.with_suffix(".wav")
        if item["audio"] != wav.name or not wav.is_file() or file_sha(wav) != take["sha256"]:
            raise ValueError(f"{ref}: missing or changed staged WAV")
        with wave.open(str(wav)) as w:
            if (w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes()) != (RATE, 2, 1, take["samples"]):
                raise ValueError(f"{ref}: staged WAV format or duration differs from the ledger")
        return item
    return None


def build(story_path, voices, library, out, silent=False, exe=None, recognizer="pocketSphinx", require=None):
    s, r, t = story(story_path), roles(), takes()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = status(s, voices)
    overrides = read(OVERRIDES)
    frag = dict(refs={}, dialogue=[], mouth_overrides={})
    stale = dict(overrides)
    for row in rows:
        line = next(x for x in s["lines"] if x["id"] == row["id"])
        role = r[row["speaker"]]
        if row["take"] is not None:
            take = next(x for x in t if x["line"] == row["id"] and x["take"] == row["take"])
            ref = f"dialogue/{row['id']}@{row['take']}"
            item = imported(library, ref, take)
            if item is None:
                speech.import_line(library, ref, Path(voices) / take["path"], row["speaker"],
                                   take.get("script", line["text"]), rights(take, role), recognizer, exe)
                item = imported(library, ref, take)
            if item is None or item["speaker"] != row["speaker"]:
                raise ValueError(f"{ref}: missing item or wrong speaker")
            if item.get("script") != take.get("script", line["text"]):
                raise ValueError(f"{ref}: stale script, stage a fresh Library")
            if item.get("rights") != rights(take, role):
                raise ValueError(f"{ref}: stale rights, stage a fresh Library")
            row["ref"] = ref
            o = overrides.get(row["id"])
            if (o is not None and o["audio_sha256"] == item["audio_sha256"]
                    and o["cues_sha256"] == digest(item["lipsync"]["cues"])):
                frag["mouth_overrides"][row["id"]] = stale.pop(row["id"])
        elif silent:
            row["ref"] = placeholder(library, line, row["speaker"], row["span_samples"])
            row["status"] = "MISSING (silent placeholder)"
        else:
            continue
        frag["refs"][row["id"]] = row["ref"]
        frag["dialogue"].append(dict(speaker=row["speaker"], clip=row["id"], at=line["start"], end=line["end"],
                                     pan=role.get("pan", 0)))
    write(out / "dialogue.json", frag)
    write(out / "manifest.json", dict(film_id=s.get("film_id"), sample_rate=RATE, fps=FPS, lines=rows,
                                      stale_overrides=stale))
    counts = {k: sum(x["status"].startswith(k) for x in rows) for k in ("approved", "temp", "MISSING")}
    print(f"{len(rows)} lines: {counts}; {len(stale)} stale overrides; fragment {out / 'dialogue.json'}")
    for x in rows:
        if x["reason"]:
            print(f"  {x['id']}: {x['status']} ({x['reason']})")
    if require == "approved" and counts["approved"] != len(rows):
        print("not deliverable: every line needs an approved recording", file=sys.stderr)
        return 1
    return 0


def cue(story_path, library, line_id, sample, shape):
    """Record one correction on LINE's selected take, validated exactly as prepare will validate it."""
    s = story(story_path)
    row = next((x for x in status(s) if x["id"] == line_id), None)
    if row is None or row["take"] is None:
        raise ValueError(f"{line_id}: no usable selected take ({row and row['reason']})")
    path = Path(library) / "dialogue" / line_id / f"{row['take']}.json"
    item = read(path)
    with wave.open(str(path.with_suffix(".wav"))) as w:
        item["facts"] = dict(samples=w.getnframes())
    overrides = read(OVERRIDES)
    mine = overrides.get(line_id)
    fresh = dict(audio_sha256=item["audio_sha256"], cues_sha256=digest(item["lipsync"]["cues"]), set=[])
    if mine is None or {k: mine[k] for k in ("audio_sha256", "cues_sha256")} != {k: fresh[k] for k in ("audio_sha256", "cues_sha256")}:
        mine = fresh  # a replaced take starts a fresh correction set; the stale one is not carried over
    mine["set"] = sorted([e for e in mine["set"] if e[0] != sample] + [[sample, None if shape == "-" else shape]],
                         key=lambda e: e[0])
    cues = speech.effective(item, mine, f"overrides.{line_id}")  # refuse before writing
    overrides[line_id] = mine
    write(OVERRIDES, overrides)
    step = RATE // FPS
    for at, sh, src in cues:
        print(at, at // step, sh, src)


def merge(project, fragment):
    """A film project with this fragment's dialogue: refs unioned (a clash is refused), dialogue and overrides replaced."""
    p = dict(project)
    clash = {k for k in fragment["refs"] if p.get("refs", {}).get(k, fragment["refs"][k]) != fragment["refs"][k]}
    if clash:
        raise ValueError(f"refs already bound differently: {sorted(clash)}")
    p["refs"] = dict(p.get("refs", {}), **fragment["refs"])
    p["dialogue"] = fragment["dialogue"]
    p["mouth_overrides"] = fragment["mouth_overrides"]
    return p


def merge_stage(project, fragment, shot_plan, stage):
    """Use only this stage's lines. Replace only the board generator's default dialogue refs."""
    shots = [shot for shot in shot_plan["shots"] if shot["stage"] == stage]
    if not shots:
        raise ValueError(f"unknown stage {stage!r}")
    lines = {line["id"]: line for shot in shots for line in shot["lines"]}
    refs = dict(project["refs"])
    for key in lines:
        if refs.get(key) == f"dialogue/{key}@1":
            del refs[key]
    rows = [row for row in fragment["dialogue"] if row["clip"] in lines]
    for row in rows:
        line = lines[row["clip"]]
        if (row["speaker"], row["at"], row["end"]) != (line["speaker"], line["start"], line["end"]):
            raise ValueError(f"{row['clip']}: dialogue does not match the shot plan")
    selected = {row["clip"]: fragment["refs"][row["clip"]] for row in rows}
    overrides = {k: v for k, v in fragment["mouth_overrides"].items() if k in selected}
    return merge(dict(project, refs=refs), dict(refs=selected, dialogue=rows, mouth_overrides=overrides))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("script")
    p.add_argument("--story", default=STORY)
    p.add_argument("out")
    p = sub.add_parser("take")
    p.add_argument("line")
    p.add_argument("wav")
    for k in ("voices", "performer", "permission", "source", "recorded", "license"):
        p.add_argument(f"--{k}", required=True)
    p.add_argument("--script")
    p.add_argument("--note", default="")
    for cmd in ("select", "reject"):
        p = sub.add_parser(cmd)
        p.add_argument("line")
        p.add_argument("take", type=int)
        if cmd == "reject":
            p.add_argument("--reason", required=True)
    p = sub.add_parser("build")
    p.add_argument("--story", default=STORY)
    p.add_argument("voices")
    p.add_argument("library")
    p.add_argument("out")
    p.add_argument("--silent", action="store_true")
    p.add_argument("--rhubarb")
    p.add_argument("--recognizer", choices=speech.RECOGNIZERS, default="pocketSphinx")
    p.add_argument("--require", choices=["approved"])
    p = sub.add_parser("cue")
    p.add_argument("--story", default=STORY)
    p.add_argument("library")
    p.add_argument("line")
    p.add_argument("sample", type=int)
    p.add_argument("shape", help="A-F, X, or - to remove the generated cue at SAMPLE")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "script":
            script(a.story, a.out)
        elif a.cmd == "take":
            add_take(a.line, a.wav, a.voices, a.performer, a.permission, a.source, a.recorded, a.license, a.script, a.note)
        elif a.cmd == "select":
            set_state(a.line, a.take, "selected")
        elif a.cmd == "reject":
            set_state(a.line, a.take, "rejected", a.reason)
        elif a.cmd == "build":
            return build(a.story, a.voices, a.library, a.out, a.silent, a.rhubarb, a.recognizer, a.require)
        else:
            cue(a.story, a.library, a.line, a.sample, a.shape)
    except (ValueError, KeyError, TypeError, OSError, wave.Error) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
