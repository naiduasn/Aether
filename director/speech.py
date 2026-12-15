"""Recorded dialogue and editable mouth cues (Aether 1.3 · F3). See "Dialogue and lip-sync" in director/cartoon.md.

    python -m director.speech import LIBRARY dialogue/NAME@V CLIP.wav --speaker S --script TEXT --license L --author A --note N
                                     [--recognizer pocketSphinx|phonetic] [--rhubarb EXE]
    python -m director.speech cues LIBRARY PROJECT.json CLIP          effective cues: sample, frame offset, shape, source
    python -m director.speech override LIBRARY PROJECT.json CLIP SAMPLE SHAPE|-     record one correction in the project

Rhubarb times six basic mouth shapes and a rest pose. Its seconds become integer sample offsets once, at import.
Corrections live in the project, bound to the clip's bytes and the generated cues, and never rewrite either.
"""

import argparse
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from .revision import digest

SHAPES = ("A", "B", "C", "D", "E", "F", "X")  # Rhubarb's six basic shapes and its rest pose
CLOSED = "A"  # lips pressed together (M, B, P); never dropped when cues share a frame
RHUBARB = dict(generator="rhubarb", version="1.14.0")
RECOGNIZERS = ("pocketSphinx", "phonetic")  # English with the script as dialog text, or language-independent
ARGS = ["--exportFormat", "json", "--extendedShapes", "X", "--threads", "1", "--quiet"]


def shape(value, label):
    if value not in SHAPES:
        raise ValueError(f"{label}: unknown mouth shape {value!r}; expected one of {''.join(SHAPES)}")
    return value


def checked(cues, samples, label):
    """Integer sample offsets, strictly ascending, inside the clip, with known shapes."""
    if not isinstance(cues, list) or not cues:
        raise ValueError(f"{label}: expected a nonempty cue list")
    last = -1
    for i, cue in enumerate(cues):
        at, s = cue if isinstance(cue, list) and len(cue) == 2 else (None, None)
        if type(at) is not int or not last < at < samples:
            raise ValueError(f"{label}[{i}]: sample offset {at!r} must increase inside the clip's {samples} samples")
        shape(s, f"{label}[{i}]")
        last = at
    return cues


def from_rhubarb(data, rate, samples):
    """Rhubarb JSON (seconds) to [[sample_offset, shape]], converted exactly once with rational arithmetic."""
    try:
        doc = json.loads(data, parse_float=str)
        rows = doc["mouthCues"]
        cues = [[int(Fraction(c["start"]) * rate + Fraction(1, 2)), c["value"]] for c in rows]
    except (ValueError, KeyError, TypeError, ZeroDivisionError) as e:
        raise ValueError(f"unreadable Rhubarb output ({e})") from None
    # Rhubarb may report a final rest starting exactly at the clip end; it adds nothing visible.
    if len(cues) > 1 and cues[-1] == [samples, "X"]:
        cues.pop()
    return checked(cues, samples, "rhubarb cues")


def rhubarb(exe=None):
    """The pinned Rhubarb executable. Fails closed when it is missing or reports another version."""
    exe = exe or os.environ.get("AETHER_RHUBARB")
    if not exe:
        raise ValueError("Rhubarb is not configured; set AETHER_RHUBARB to a Rhubarb 1.14.0 executable")
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60)
    except OSError as e:
        raise ValueError(f"Rhubarb is unavailable ({e})") from None
    if out.returncode or not out.stdout.strip().endswith(f"version {RHUBARB['version']}"):
        raise ValueError(f"expected Rhubarb {RHUBARB['version']}, got {(out.stdout or out.stderr).strip()!r}")
    return exe


def generate(wav, script, rate, samples, recognizer="pocketSphinx", exe=None):
    """Run pinned Rhubarb on one clip with its script as dialog text. Returns sample-offset cues."""
    if recognizer not in RECOGNIZERS:
        raise ValueError(f"unknown Rhubarb recognizer {recognizer!r}; expected one of {RECOGNIZERS}")
    exe = rhubarb(exe)
    with tempfile.TemporaryDirectory(prefix="aether-speech-") as tmp:
        dialog = Path(tmp) / "dialog.txt"
        dialog.write_text(script + "\n", encoding="utf-8")
        out = subprocess.run([exe, *ARGS, "--recognizer", recognizer, "--dialogFile", str(dialog),
                              str(wav)], capture_output=True, timeout=600)
    if out.returncode:
        raise ValueError(f"Rhubarb failed: {out.stderr.decode(errors='replace').strip()[-400:]}")
    return from_rhubarb(out.stdout, rate, samples)


def effective(item, overrides, label):
    """Generated cues with the project's corrections applied. Returns [[sample, shape, source]]."""
    base = item["lipsync"]["cues"]
    if overrides is None:
        return [[at, s, "rhubarb"] for at, s in base]
    from .cartoon import keys
    keys(overrides, {"audio_sha256", "cues_sha256", "set"}, label=label)
    if overrides["audio_sha256"] != item["audio_sha256"]:
        raise ValueError(f"{label}: stale overrides made for clip {str(overrides['audio_sha256'])[:12]}, "
                         f"clip is now {item['audio_sha256'][:12]}; review and remove them")
    if overrides["cues_sha256"] != digest(base):
        raise ValueError(f"{label}: stale overrides made for other generated cues; review and remove them")
    cues = {at: [s, "rhubarb"] for at, s in base}
    edits = overrides["set"]
    if not isinstance(edits, list) or not edits:
        raise ValueError(f"{label}: expected a nonempty set list")
    seen = set()
    for i, edit in enumerate(edits):
        at, s = edit if isinstance(edit, list) and len(edit) == 2 else (None, None)
        if type(at) is not int or not 0 <= at < item["facts"]["samples"] or at in seen:
            raise ValueError(f"{label}.set[{i}]: expected one edit per sample offset inside the clip")
        seen.add(at)
        if s is None:
            if at not in cues:
                raise ValueError(f"{label}.set[{i}]: stale removal, no generated cue at sample {at}")
            del cues[at]
        else:
            cues[at] = [shape(s, f"{label}.set[{i}]"), "override"]
    if not cues:
        raise ValueError(f"{label}: overrides remove every cue")
    return [[at, *cues[at]] for at in sorted(cues)]


def frames(cues, step, samples=None):
    """Frame offsets from sample offsets. A cue shows from the frame holding its first sample.
    When several cues start in one frame the last wins, except that a closure is never dropped."""
    out, closures = {}, set()
    for at, s, *_ in cues:
        f = at // step
        out[f] = s
        if s == CLOSED:
            closures.add(f)
    # Reserve the collision frame for the closure, then resume the last shape if still active.
    for f in closures:
        if out[f] != CLOSED and (samples is None or (f + 1) * step < samples):
            out.setdefault(f + 1, out[f])
        out[f] = CLOSED
    rows, prev = [], None
    for f in sorted(out):
        if out[f] != prev:
            rows.append([f, out[f]])
            prev = out[f]
    return rows


def write_new(path, data):
    # Publish only a complete file, without replacing an existing immutable version.
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_bytes(data)
        os.link(staged, path)


def import_line(root, ref, wav, speaker, script, rights, recognizer="pocketSphinx", exe=None):
    """Copy a rights-cleared WAV into the Library as a new version and time its mouth cues with Rhubarb."""
    from .cartoon import clip, item_path, name
    kind, rel = item_path(ref)
    if kind != "dialogue":
        raise ValueError(f"{ref}: expected a dialogue reference")
    if not all(isinstance(v, str) and v.strip() for v in (*rights.values(), script)):
        raise ValueError("a recorded line needs a script and nonempty license, author and note")
    name(speaker)
    data = Path(wav).read_bytes()
    facts = clip(data, str(wav))
    # The recording may be edited while the recognizer runs. Analyze the bytes we will pin.
    with tempfile.TemporaryDirectory(prefix="aether-line-") as tmp:
        snapshot = Path(tmp) / "line.wav"
        snapshot.write_bytes(data)
        cues = generate(snapshot, script, facts["rate"], facts["samples"], recognizer, exe)
    folder = Path(root) / Path(rel).parent
    version = Path(rel).stem
    item = dict(kind="dialogue", rights=rights, speaker=speaker, script=script, audio=f"{version}.wav",
                audio_sha256=sha256(data).hexdigest(), lipsync=dict(RHUBARB, recognizer=recognizer, cues=cues))
    folder.mkdir(parents=True, exist_ok=True)
    # One cue per line keeps hand review and diffs readable.
    text = re.sub(r'\[\s+(\d+),\s+"([A-FX])"\s+\]', r'[\1, "\2"]', json.dumps(item, indent=1, ensure_ascii=False)) + "\n"
    write_new(folder / f"{version}.wav", data)
    try:
        write_new(folder / f"{version}.json", text.encode())
    except OSError:
        (folder / f"{version}.wav").unlink()
        raise
    return item


def resolved(root, project_path, clip_id):
    from .cartoon import parse, resolve
    project = parse(Path(project_path).read_bytes(), str(project_path))
    items, library = resolve(root, project)
    library.lock()
    item = items.get(clip_id)
    if item is None or item["kind"] != "dialogue" or "lipsync" not in item:
        raise ValueError(f"{clip_id!r} is not a dialogue clip with generated lipsync")
    return project, item


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m director.speech")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("import")
    p.add_argument("library", type=Path)
    p.add_argument("ref")
    p.add_argument("wav", type=Path)
    for k in ("speaker", "script", "license", "author", "note"):
        p.add_argument(f"--{k}", required=True)
    p.add_argument("--recognizer", choices=RECOGNIZERS, default="pocketSphinx")
    p.add_argument("--rhubarb")
    for cmd in ("cues", "override"):
        p = sub.add_parser(cmd)
        p.add_argument("library", type=Path)
        p.add_argument("project", type=Path)
        p.add_argument("clip")
        if cmd == "override":
            p.add_argument("sample", type=int)
            p.add_argument("shape", help="A-F, X, or - to remove the generated cue at SAMPLE")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "import":
            item = import_line(a.library, a.ref, a.wav, a.speaker, a.script,
                               dict(license=a.license, author=a.author, note=a.note), a.recognizer, a.rhubarb)
            print(json.dumps(item["lipsync"]["cues"]))
        elif a.cmd == "cues":
            project, item = resolved(a.library, a.project, a.clip)
            step = project["sample_rate"] // project["fps"]
            cues = effective(item, project.get("mouth_overrides", {}).get(a.clip), f"mouth_overrides.{a.clip}")
            for at, s, source in cues:
                print(at, at // step, s, source)
        else:
            project, item = resolved(a.library, a.project, a.clip)
            mine = project.setdefault("mouth_overrides", {}).get(a.clip)
            if mine is None:
                mine = project["mouth_overrides"][a.clip] = dict(
                    audio_sha256=item["audio_sha256"], cues_sha256=digest(item["lipsync"]["cues"]), set=[])
            edits = [e for e in mine["set"] if e[0] != a.sample] + [[a.sample, None if a.shape == "-" else a.shape]]
            mine["set"] = sorted(edits)
            effective(item, mine, f"mouth_overrides.{a.clip}")  # refuse before writing
            with tempfile.TemporaryDirectory(dir=a.project.parent) as tmp:
                staged = Path(tmp) / a.project.name
                staged.write_text(json.dumps(project, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
                os.replace(staged, a.project)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OSError, subprocess.TimeoutExpired) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
