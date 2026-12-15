"""Multi-angle faces through speech, blinks, gaze and beats (1.4B). See director/cartoon_face.md.

A view schedule turns an actor's face between profile, three-quarter and near-front drawings over time:

    {"milo": [{"at": 40, "view": "quarter"}, {"at": 42, "view": "front"},
              {"after": "reply", "offset_frames": 6, "view": "quarter"}]}

Every writer (dialogue lip-sync, blinks, gaze, beats, poses) keeps naming profile drawings: they own the expression.
The schedule owns the angle. `expand` combines the two into ordinary F0 actions, so Director, the Farm and ThorVG
read an unchanged contract:

* Each face part in library/acting/faces.json swaps drawings on the same frame, at every expression key and every
  view change, as stepped keys. A frame's drawing depends only on keys at or before it.
* The mouth keeps the drawings Rhubarb's A–F and X cues select. Its part moves to the view's place under the
  turned nose, and may change depth (Juniper's tucks behind her scarf), so speech plays on the turned muzzle
  without another bank. Director still owns the mouth cues and the sound plan.
* It refuses a missing combination, a drawing that already names a view, a turn that skips a view, any other
  writer of the mouth placement, and a turn while a prop rests on a face socket, within 6 frames of the
  handoff.

Run it last, on a project with beats expanded and any performance baked:

    python -m director.cartoon_face expand LIBRARY PROJECT.json VIEWS.json OUT.json [--report REPORT.json]
"""

import argparse
import copy
import json
from pathlib import Path
import sys

from . import cartoon
from .revision import digest

FACES = Path(__file__).resolve().parents[1] / "library/acting/faces.json"
FORMAT = 1
CONTACT = 6  # frames either side of a face-socket handoff that stay in profile, as for beats
TIMING = ("at", "after", "offset_frames")


def load_faces(path=FACES):
    faces = cartoon.parse(Path(path).read_bytes(), str(path))
    cartoon.keys(faces, {"acting_faces", "rigs"}, label="faces")
    if faces["acting_faces"] != FORMAT:
        raise ValueError(f"faces: expected acting_faces {FORMAT}")
    for ref, t in faces["rigs"].items():
        label = f"faces {ref}"
        cartoon.keys(t, {"views", "drawings", "mouth"}, label=label)
        views = t["views"]
        if not isinstance(views, list) or len(views) < 2 or views[0] != "profile" or len(set(views)) != len(views):
            raise ValueError(f"{label}: views start with profile and name each angle once, in turning order")
        for v in views:
            cartoon.name(v)
        if not isinstance(t["drawings"], dict) or not t["drawings"] or "mouth" in t["drawings"]:
            raise ValueError(f"{label}: drawings maps each face part except the mouth to a name pattern")
        for part, pattern in t["drawings"].items():
            try:
                ok = isinstance(pattern, str) and "{view}" in pattern and pattern.format(drawing="d", view="v")
            except (KeyError, IndexError, ValueError):
                ok = False
            if not ok:
                raise ValueError(f"{label} {part}: a pattern names {{view}}, and optionally {{drawing}}")
        if set(t["mouth"]) != set(views[1:]):
            raise ValueError(f"{label}: mouth gives a placement for every view after profile")
        for v, m in t["mouth"].items():
            cartoon.keys(m, {"at"}, {"z"}, label=f"{label} mouth.{v}")
            cartoon.point(m["at"], f"{label} mouth.{v}")
            if "z" in m:
                cartoon.finite(m["z"], f"{label} mouth.{v} z")
    return faces


def drawing_for(table, part, base, view):
    """The drawing `part` shows in `view` for the profile drawing `base`. None stays hidden."""
    if base is None or view == "profile":
        return base
    return table["drawings"][part].format(drawing=base, view=view)


def schedule(spec, cues, frames, views, label):
    """[(frame, view)] in increasing frames. The face is in profile before the first entry."""
    if not isinstance(spec, list) or not spec:
        raise ValueError(f"{label}: expected a nonempty list of view keys")
    rows = []
    for i, e in enumerate(spec):
        where = f"{label}[{i}]"
        cartoon.keys(e, {"view"}, set(TIMING), label=where)
        if ("at" in e) == ("after" in e) or ("offset_frames" in e) != ("after" in e):
            raise ValueError(f"{where}: give at, or after with offset_frames")
        if "after" in e:
            if e["after"] not in cues or type(e["offset_frames"]) is not int:
                raise ValueError(f"{where}: expected a known cue and integer offset_frames")
            f = cues[e["after"]] + e["offset_frames"]
        else:
            f = cues.get(e["at"], e["at"]) if isinstance(e["at"], str) else e["at"]
        if type(f) is not int or not 0 <= f < frames:
            raise ValueError(f"{where}: frame {f!r} lies outside [0, {frames})")
        if e["view"] not in views:
            raise ValueError(f"{where}: unknown view {e['view']!r}; this rig draws {views}")
        prev_f, prev_v = rows[-1] if rows else (-1, "profile")
        if f <= prev_f:
            raise ValueError(f"{where}: view keys must increase, frame {f} follows {prev_f}")
        if abs(views.index(e["view"]) - views.index(prev_v)) != 1:
            raise ValueError(f"{where}: {prev_v} to {e['view']} skips or repeats a view; turn through each angle")
        rows.append((f, e["view"]))
    return rows


def view_at(rows, f):
    return cartoon.stepped(rows, f, "profile")


def face_parts(rig, part):
    """Every part on the chain from `part` up to the root."""
    chain = []
    while part is not None:
        chain.append(part)
        part = rig["parts"][part]["parent"]
    return chain


def expand(root, project, views, faces=None):
    """Flatten view schedules into F0 actions. Returns (project, report). Raises ValueError on any conflict."""
    faces = load_faces() if faces is None else faces
    if not isinstance(views, dict):
        raise ValueError("views: expected an object keyed by actor")
    for i, a in enumerate(project["actions"]):
        if any(k not in {"actor", "pose", "joints", "drawings", "frames", *TIMING} for k in a):
            raise ValueError(f"actions[{i}]: expand beats and bake the performance before resolving views")
    w, h = project["canvas"]["width"], project["canvas"]["height"]
    prepared = cartoon.prepare(root, project, w, h)
    picture, items = prepared["picture"], cartoon.resolve(root, project)[0]
    frames = picture["clock"]["frames"]
    tracks = picture["tracks"]
    report = dict(acting_faces=FORMAT, faces=digest(faces), actors=[])
    out = copy.deepcopy(project)
    added = []
    for actor, spec in sorted(views.items()):
        label = f"views.{actor}"
        rig = items.get(actor)
        if rig is None or rig["kind"] != "rig":
            raise ValueError(f"{label}: unknown actor {actor!r}")
        table = faces["rigs"].get(rig["ref"])
        if table is None:
            raise ValueError(f"{label}: {rig['ref']} has no face table in faces.json; it draws profile only")
        order = table["views"]
        rows = schedule(spec, project["cues"], frames, order, label)
        parts = table["drawings"]
        for part in (*parts, "mouth"):
            if part not in rig["parts"]:
                raise ValueError(f"{label}: {rig['ref']} has no {part!r} part")

        # The mouth placement belongs to the view.
        for c in ("x", "y", "z"):
            if tracks.get(f"{actor}/mouth", {}).get(c):
                raise ValueError(f"{label}: mouth.{c} is keyed elsewhere; the view owns the mouth placement")

        # Props resting on a face socket keep the profile that covers them.
        for prop, owned in sorted(picture["ownership"].items()):
            for j, o in enumerate(owned):
                who, _, sock = o["owner"].partition(".")
                if who != actor or "head" not in face_parts(rig, rig["sockets"][sock]["part"]):
                    continue
                lo = o["at"] - CONTACT if j else 0
                hi = owned[j + 1]["at"] + CONTACT if j + 1 < len(owned) else frames - 1
                turned = [f for f in range(max(lo, 0), min(hi, frames - 1) + 1) if view_at(rows, f) != "profile"]
                if turned:
                    raise ValueError(f"{label}: {prop} rests on {o['owner']} over [{lo}, {hi}], "
                                     f"but the face is turned at frame {turned[0]}")

        # Expression keys must name profile drawings; the view is not theirs to set.
        turned_names = {f"{b}_{v}" for b in rig["drawings"] for v in order[1:]} | {
            drawing_for(table, p, b, v) for p in parts for b in rig["drawings"] for v in order[1:]}
        keyed = {}
        for part in (*parts, "mouth"):
            got = [[f, d and d.split("/", 1)[1]] for f, d in tracks.get(f"{actor}/{part}", {}).get("drawing", [])]
            for f, d in got:
                if d in turned_names:
                    raise ValueError(f"{label}: {part} shows {d!r} at frame {f}; key profile drawings and let "
                                     f"the view schedule turn the face")
            keyed[part] = got

        # Combine: at every expression key and view change, each face part shows its view's drawing.
        changes = sorted({f for f, _ in rows} | {f for part in parts for f, _ in keyed[part]})
        out_rows = {}
        for part in parts:
            default = rig["parts"][part]["drawing"]
            last = default
            for f in changes:
                view = view_at(rows, f)
                base = cartoon.stepped(keyed[part], f, default)
                d = drawing_for(table, part, base, view)
                if d is not None and d not in rig["drawings"]:
                    raise ValueError(f"{label}: no {view} drawing {d!r} for {part} showing {base!r} at frame {f}")
                if d != last:
                    out_rows.setdefault(f, {}).setdefault("drawings", {})[part] = d
                last = d
        rest_z = rig["parts"]["mouth"]["z"]
        prev = dict(x=0.0, y=0.0, z=rest_z)
        for f, view in rows:
            m = table["mouth"].get(view, dict(at=[0, 0]))
            place = dict(x=float(m["at"][0]), y=float(m["at"][1]), z=m.get("z", rest_z))
            changed = {c: v for c, v in place.items() if v != prev[c]}
            if changed:
                out_rows.setdefault(f, {}).setdefault("joints", {})["mouth"] = changed
            prev = place

        # Strip the profile drawing keys this replaces; inline a pose that sets them.
        for a in out["actions"]:
            if a["actor"] != actor:
                continue
            pose = rig["poses"].get(a.get("pose"), {})
            if set(pose.get("drawings", {})) & set(parts):
                for k in ("joints", "drawings"):
                    merged = {**pose.get(k, {}), **a.get(k, {})}  # per part, as cartoon.prepare merges
                    if merged:
                        a[k] = merged
                del a["pose"]
            for part in parts:
                a.get("drawings", {}).pop(part, None)
            if not a.get("drawings"):
                a.pop("drawings", None)
        added += [dict(actor=actor, at=f, **spec_) for f, spec_ in sorted(out_rows.items())]
        step = picture["clock"]["samples_per_frame"]
        speech = [dict(line=s["instance"], start=s["start_sample"] // step,
                       end=-(-(s["start_sample"] + s["samples"]) // step),
                       turns=[f for f, _ in rows if s["start_sample"] <= f * step < s["start_sample"] + s["samples"]])
                  for s in prepared["sound"] if s.get("speaker") == actor]
        report["actors"].append(dict(actor=actor, ref=rig["ref"], views=[list(r) for r in rows],
                                     parts=sorted(parts), keys=len(out_rows), lines=speech))
    out["actions"] = [a for a in out["actions"] if set(a) - {"actor", *TIMING, "frames"}] + added
    cartoon.prepare(root, out, w, h)  # the flattened project is an ordinary F0 project
    return out, report


def turn(at, path=("profile", "quarter", "front"), every=2):
    """View keys for a turn that steps through `path`, holding each breakdown `every` frames."""
    if type(at) is not int or type(every) is not int or every < 1 or len(path) < 2:
        raise ValueError("expected an integer start, a positive hold and at least two views")
    return [dict(at=at + i * every, view=v) for i, v in enumerate(path[1:])]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="director.cartoon_face")
    sub = ap.add_subparsers(dest="command", required=True)
    e = sub.add_parser("expand")
    for k in ("library", "project", "views", "out"):
        e.add_argument(k)
    e.add_argument("--report")
    a = ap.parse_args(argv)
    try:
        project = cartoon.parse(Path(a.project).read_bytes(), a.project)
        views = cartoon.parse(Path(a.views).read_bytes(), a.views)
        out, report = expand(Path(a.library), project, views)
        Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
        if a.report:
            Path(a.report).write_text(json.dumps(report, indent=1) + "\n")
    except (ValueError, KeyError, OSError) as err:
        print(f"invalid: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
