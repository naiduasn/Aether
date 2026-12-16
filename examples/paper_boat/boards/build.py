"""The Paper Boat (1.5C): timed storyboard, shot plan and animatic sources, built from story.json and board.json.

    python -B examples/paper_boat/boards/build.py check [--story STORY.json]
    python -B examples/paper_boat/boards/build.py build OUT [--story STORY.json] [--dialogue] [--props]

`story.json` (1.5A, examples/paper_boat/story/story.json by default) owns every cut, line and cue. `board.json` (here)
owns staging: per shot, the size and angle, the blocking marks of the cast and props, and the planned camera. In-shot
times are a fraction `t` of the shot or an A cue plus `offset`, so A can retime shots without re-boarding. Positions
are stage units on the 960x540 canvas (output at scale 2, 1920x1080).

`check` resolves every board against the story and prints problems; it exits 1 if there are any. `build` writes OUT
(a new folder, nothing goes into Git):

  shot_plan.json        For E. {"shots": [{"id", "start", "end", "camera": [cartoon_camera keys, shot-local `at`],
                        "camera_drawn", "blocking", "props", "lines", ...}]}. `camera` frames by subjects where the board
                        names them and falls back to the drawn center/zoom; `camera_drawn` is the drawn value only.
  camera_<stage>.json   cartoon_camera plans with absolute frames, one per stage project (porch, porch_evening, pond). Other stages'
                        shots are `keep: true`. `_drawn` variants need no framing, so they also work on the animatic.
  animatic_<stage>.json Cartoon projects on the full absolute clock: the room, both listener rigs, A's cues, a stepped
                        camera that cuts on every shot (the first drawn key) and root blocking that slides between marks.
                        --props slides the art along the board marks using cast/carrier@1. Copy
                        examples/biscuit/library/cast/carrier into the staged art library's cast folder first.
                        These are blocking marks, without grip solves or physics. --dialogue adds A's lines as
                        `dialogue/<line_id>@1` clips for when D's voice Library exists.
  animatic_film.json    The sequence: one clip per story shot, from the right stage project, cut to cut.
  dialogue_temp.srt     A's lines as temporary captions. slugs.srt: shot id, size and action, for burn-in.
  boards.html           The printable board sheet: one panel per shot with the set sketch, the opening and closing
                        frame, the marks and paths, the timing, the lines and the silent read.

A board's `stage` picks the animatic project when it differs from the story set: the card shots stand in for F's title
and credits on the pond and evening porch, and the evening shots use `porch_evening` (sets/paper_porch_evening@1, the
same layout as the porch). Positions follow 1.5B's manifest marks (examples/paper_boat/art/manifest.json): feet on
y 470, a floating boat's grip on y 440 (it drifts along the water line), room.table_top [476, 408].

Preparing the blocking pass (see cartoon_camera.md and cartoon_perform.md for the tools):

  export PYTHONPATH="$PWD:$PWD/resonance/src"
  py() { uv run --frozen --project resonance python -B "$@"; }
  py examples/paper_boat/boards/build.py build OUT --props
  py -m director.preview LIBRARY OUT/animatic_porch.json OUT/check_porch --lock --aspect 16:9    # lock each stage
  py -m director.cartoon_camera direct LIBRARY OUT/animatic_pond.json OUT/camera_pond_drawn.json OUT/animatic_pond.cam.json
"""

import argparse
import hashlib
import html
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STORY = HERE.parent / "story" / "story.json"
CAST = ("milo", "juniper")
OFFSTAGE = -200
SETS = ("card", "porch", "pond")
CAMERA_FIELDS = {"center", "zoom", "frame", "curve"}


def read(path):
    return json.loads(Path(path).read_text())


def tc(f, fps):
    return f"{f // fps // 60:02d}:{f // fps % 60:02d}:{f % fps:02d}"


class Board:
    """Resolve board.json against story.json. `problems` collects everything wrong; nothing raises on bad data."""

    def __init__(self, story, board):
        self.story, self.board, self.problems = story, board, []
        self.cues = story.get("cues", {})
        self.canvas = board["canvas"]
        self.shots = []
        self.timeline()
        for s in story.get("shots", []):
            b = board["shots"].get(s["id"])
            if b is None:
                self.problem(s["id"], "no board for this story shot")
                continue
            self.shots.append(self.resolve(s, b))
        for sid in sorted(set(board["shots"]) - {s["id"] for s in story.get("shots", [])}):
            self.problem(sid, "board has no story shot (renamed or cut in story.json?)")
        self.check_lines()

    def problem(self, where, what):
        self.problems.append(f"{where}: {what}")

    def timeline(self):
        st = self.story
        for k, v in (("film_id", "paper_boat"), ("fps", 24), ("frames", 7200), ("sample_rate", 48000)):
            if st.get(k) != v:
                self.problem("story", f"{k} is {st.get(k)!r}, expected {v!r}")
        at = 0
        for s in st.get("shots", []):
            if s.get("start") != at or not s.get("end", 0) > s.get("start", 0):
                self.problem(s.get("id"), f"shot [{s.get('start')}, {s.get('end')}) does not continue from {at}")
            at = s.get("end", at)
        if at != st.get("frames"):
            self.problem("story", f"shots end at {at}, not at frames {st.get('frames')}")
        for name, f in self.cues.items():
            if not (type(f) is int and 0 <= f < st.get("frames", 0)):
                self.problem("cues", f"{name} = {f!r} is outside the film")

    def frame(self, spec, s, label):
        """Absolute frame of a mark or key: `t` (fraction of the shot) or `cue` + `offset`. Kept inside [start, end-2],
        so a slide that lands on it finishes before the next shot's opening key."""
        start, end = s["start"], s["end"]
        if "cue" in spec:
            if spec["cue"] not in self.cues:
                self.problem(label, f"unknown cue {spec['cue']!r}")
                return start
            f = self.cues[spec["cue"]] + spec.get("offset", 0)
            if not start <= f < end:
                self.problem(label, f"cue {spec['cue']}{spec.get('offset', 0):+d} = {f} is outside the shot [{start}, {end})")
        else:
            t = spec.get("t", 0)
            if not 0 <= t < 1:
                self.problem(label, f"t = {t} is outside [0, 1)")
            f = start + round(t * (end - start))
        return max(start, min(f, end - 2))

    def marks(self, s, tracks, label):
        out = {}
        for who, marks in tracks.items():
            rows = [dict(m, frame=self.frame(m, s, f"{label}.{who}[{i}]")) for i, m in enumerate(marks)]
            for a, b in zip(rows, rows[1:]):
                if b["frame"] < a["frame"]:
                    self.problem(f"{label}.{who}", f"marks go back in time ({a['frame']} then {b['frame']})")
            out[who] = [{k: v for k, v in r.items() if k not in ("t", "cue", "offset")} for r in rows]
        return out

    def view(self, key, label):
        (x, y), z = key["center"], key["zoom"]
        hw, hh = self.canvas["width"] / 2 / z, self.canvas["height"] / 2 / z
        if x - hw < -0.01 or y - hh < -0.01 or x + hw > self.canvas["width"] + 0.01 or y + hh > self.canvas["height"] + 0.01:
            self.problem(label, f"drawn frame center {key['center']} zoom {z} shows past the canvas")
        return [round(x - hw, 1), round(y - hh, 1), round(x + hw, 1), round(y + hh, 1)]

    def camera(self, s, keys, label):
        """Keys with absolute `start`/`land`, checked as cartoon_camera checks them: a move lands before the next starts
        and before the cut, leaving at least one held frame."""
        out = []
        if not keys:
            self.problem(label, "no camera keys")
        for i, k in enumerate(keys):
            kl = f"{label}[{i}]"
            if set(k) - CAMERA_FIELDS - {"t", "cue", "offset", "ease"}:
                self.problem(kl, f"unknown fields {sorted(set(k) - CAMERA_FIELDS - {'t', 'cue', 'offset', 'ease'})}")
            if "center" not in k or "zoom" not in k:
                self.problem(kl, "every board key draws its frame: give center and zoom")
                continue
            if i == 0:
                if {"t", "cue", "ease"} & set(k):
                    self.problem(kl, "the first key opens the shot: no t, cue or ease")
                start = land = s["start"]
            else:
                start = self.frame(k, s, kl)
                ease = k.get("ease")
                if type(ease) is not int or ease < 1:
                    self.problem(kl, "a later key needs an integer ease >= 1 (frames)")
                    ease = 1
                land = start + ease
                if out and start <= out[-1]["land"]:
                    self.problem(kl, f"starts at {start}, before the previous move lands at {out[-1]['land']}")
            out.append(dict(k, start=start, land=land, shown=self.view(k, kl)))
        for a, b in zip(out, out[1:] + [None]):
            if a["land"] >= (b["start"] if b else s["end"]):
                self.problem(label, f"a move lands at {a['land']}, leaving no held frame before {b['start'] if b else s['end']}")
        return out

    def resolve(self, s, b):
        label = s["id"]
        stage = b.get("stage", s.get("set"))
        if s.get("set") not in SETS:
            self.problem(label, f"set {s.get('set')!r} is not one of {SETS}")
        if stage not in self.board["sets"]:
            self.problem(label, f"stage {stage!r} has no set sketch; a card shot needs a board `stage`")
        for who in b.get("cast", {}):
            if who not in CAST:
                self.problem(label, f"unknown cast {who!r}")
        for p in b.get("props", {}):
            if p not in self.story.get("props", {}):
                self.problem(label, f"prop {p!r} is not in story.json props")
        return dict(s, stage=stage, size=b["size"], angle=b["angle"], staging=b["staging"], silent_read=b["silent_read"],
                    cast=self.marks(s, b.get("cast", {}), f"{label}.cast"),
                    props=self.marks(s, b.get("props", {}), f"{label}.props"),
                    camera=self.camera(s, b["camera"], f"{label}.camera"), lines=[])

    def check_lines(self):
        by = sorted(self.shots, key=lambda s: s["start"])
        for line in self.story.get("lines", []):
            home = [s for s in by if s["start"] <= line["start"] and line["end"] <= s["end"]]
            if len(home) != 1:
                self.problem(line["id"], f"line [{line['start']}, {line['end']}) is not inside one shot")
                continue
            s = home[0]
            s["lines"].append(dict(line, on_screen=line["speaker"] in s["cast"]))


# ---------------------------------------------------------------- outputs

def plan_key(k, start, framed):
    """One cartoon_camera key, shot-local `at`. Framed keys use the board's subjects, drawn keys its center and zoom."""
    out = {} if k["start"] == start else {"at": k["start"] - start, "ease": k["land"] - k["start"]}
    if "curve" in k:
        out["curve"] = k["curve"]
    if framed and "frame" in k:
        out["frame"] = k["frame"]
    else:
        out.update(center=k["center"], zoom=k["zoom"])
    return out


def shot_plan(b, digest):
    st = b.story
    shots = []
    for s in b.shots:
        shots.append({
            "id": s["id"], "start": s["start"], "end": s["end"], "set": s["set"], "stage": s["stage"],
            "size": s["size"], "angle": s["angle"], "transition_in": "cut", "action": s["action"],
            "staging": s["staging"], "silent_read": s["silent_read"],
            "camera": [plan_key(k, s["start"], True) for k in s["camera"]],
            "camera_drawn": [plan_key(k, s["start"], False) for k in s["camera"]],
            "blocking": s["cast"], "props": s["props"],
            "lines": [{"id": ln["id"], "speaker": ln["speaker"], "start": ln["start"], "end": ln["end"],
                       "on_screen": ln["on_screen"]} for ln in s["lines"]]})
    return {"boards": 1, "film_id": st["film_id"], "fps": st["fps"], "frames": st["frames"], "story_sha256": digest,
            "canvas": b.canvas, "time": "shot fields are absolute frames; camera `at` is shot-local",
            "shots": shots}


def camera_plan(b, stage, framed):
    shots = []
    for s in b.shots:
        if s["stage"] != stage:
            shots.append({"name": s["id"], "at": s["start"], "keep": True})
            continue
        keys = []
        for k in s["camera"]:
            pk = plan_key(k, s["start"], framed)
            if "at" in pk:
                pk["at"] += s["start"]
            keys.append(pk)
        shots.append({"name": s["id"], "at": s["start"], "keys": keys})
    return {"cartoon_camera": 1, "description": f"The Paper Boat 1.5C boards, {stage} project, "
                                                f"{'framed by subjects' if framed else 'drawn'}",
            "bounds": [0, 0, b.canvas["width"], b.canvas["height"]], "shots": shots}


def block_props(project, shots, story):
    """One undrawn rig per boat. Reset at cuts so a previous shot cannot leak into the next."""
    for prop in sorted({name for shot in shots for name in shot["props"]}):
        carrier = "block_" + prop
        project["refs"][carrier] = "cast/carrier@1"
        project["refs"][prop] = story["props"][prop]["ref"]
        project["props"][prop] = carrier + ".hold"
        keys = {0: {"x": OFFSTAGE, "y": 0}}
        for shot in shots:
            marks = shot["props"].get(prop, [])
            keys[shot["start"]] = {"x": OFFSTAGE, "y": 0}
            previous = None
            for mark in marks:
                at, x, y = mark["frame"], mark["x"], mark["y"]
                if prop == "galleon" and shot["id"] == "sink_one" and y == 500:
                    y = 680  # Lower the entire mast below the waterline.
                if prop == "galleon_soggy" and y == 500:
                    y = 530
                if previous is not None and at > previous:
                    keys[previous + 1] = {"x": x, "y": y, "frames": at - previous}
                else:
                    keys[at] = {"x": x, "y": y}
                previous = at
            if prop == "small_boat" and shot["id"] == "tip_over":
                keys[story["cues"]["tip_over"]] = {"x": OFFSTAGE, "y": 0}
        pond = project["refs"]["room"].startswith("sets/paper_pond")
        for at, position in sorted(keys.items()):
            frames = position.pop("frames", 1)
            # Keep large sails behind faces. A held paper boat crosses in front of the paws.
            position["z"] = -3 if prop == "galleon" or (pond and position["y"] >= 436) else 8.5
            project["actions"].append(dict(actor=carrier, at=at, frames=frames, joints={"root": position}))


def animatic(b, stage, dialogue, props=False):
    st, sset = b.story, b.board["sets"][stage]
    floor = sset["floor_y"]
    sets = st.get("sets", {})  # story.json owns room refs (evening_ref for the evening porch); board.json `rooms` backs them up
    room = (sets.get("porch", {}).get("evening_ref") if stage == "porch_evening" else sets.get(stage, {}).get("ref")) \
        or b.board.get("rooms", {}).get(stage)
    refs = {"room": room} if room else {}
    refs.update({c: st.get("cast", {}).get(c, {}).get("ref", f"cast/{c}_listener@1") for c in CAST})
    if stage == "pond":
        refs["juniper"] = "cast/juniper_pb@1"  # Free right paw for the rescue.
    own = [s for s in b.shots if s["stage"] == stage]
    camera, actions, lines = [], [], []
    for s in own:
        k = s["camera"][0]
        camera.append({"at": s["start"], "center": k["center"], "zoom": k["zoom"]})
    if camera and camera[0]["at"] != 0:
        camera.insert(0, dict(camera[0], at=0))
    init = {c: {"actor": c, "at": 0, "pose": "stand", "joints": {"root": {"x": OFFSTAGE, "y": floor}}} for c in CAST}
    actions += init.values()
    for s in own:
        for c in CAST:
            marks = s["cast"].get(c) or [{"frame": s["start"], "x": OFFSTAGE, "y": floor}]
            first = marks[0]
            if s["start"]:
                actions.append({"actor": c, "at": s["start"], "joints": {"root": {"x": first["x"], "y": first["y"]}}})
            else:  # one key per channel per frame: the opening shot places the frame-0 pose
                init[c]["joints"]["root"] = {"x": first["x"], "y": first["y"]}
            pf, px, py = s["start"], first["x"], first["y"]
            for m in marks[1:]:
                if m["frame"] > pf and (m["x"], m["y"]) != (px, py):
                    # ponytail: linear root slides stand in for walks; E's bake replaces them
                    actions.append({"actor": c, "at": pf + 1, "frames": m["frame"] - pf,
                                    "joints": {"root": {"x": m["x"], "y": m["y"]}}})
                pf, px, py = max(pf, m["frame"]), m["x"], m["y"]
        lines += s["lines"]
    p = {"cartoon": 1, "title": f"{st.get('title', 'The Paper Boat')} · animatic · {stage}", "fps": st["fps"],
         "sample_rate": st["sample_rate"], "duration_s": st["frames"] // st["fps"], "time_unit": "source_frame",
         "description": f"1.5C animatic source for the {stage} shots, on the film's absolute clock. Blocking only; "
                        "the sequence uses this project for: " + ", ".join(s["id"] for s in own),
         "canvas": {"width": b.canvas["width"], "height": b.canvas["height"], "background": sset["background"]},
         "refs": refs, "props": {}, "cues": dict(st.get("cues", {})), "camera": camera, "attachments": [],
         "actions": actions, "sounds": [], "dialogue": []}
    if props:
        block_props(p, own, st)
    if dialogue:
        for ln in lines:
            p["refs"][ln["id"]] = f"dialogue/{ln['id']}@1"
        p["dialogue"] = [{"speaker": ln["speaker"], "clip": ln["id"], "at": ln["start"], "end": ln["end"]} for ln in lines]
    return p


def film(b):
    clips = []
    for i, s in enumerate(b.shots):
        c = {"id": s["id"], "project": f"animatic_{s['stage']}.json", "first": s["start"], "end": s["end"]}
        if i:
            c.update(transition={"kind": "cut", "frames": 0, "audio": "incoming"},
                     continuity={"camera": "reset", "subjects": {}})
        clips.append(c)
    return {"sequence": 1, "clips": clips}


def srt(rows, fps):
    def t(f):
        ms = f * 1000 // fps
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    return "".join(f"{i}\n{t(a)} --> {t(e)}\n{text}\n\n" for i, (a, e, text) in enumerate(rows, 1))


COLORS = {"milo": "#8a5a3c", "juniper": "#c4512b"}


def panel(b, s):
    W, H = b.canvas["width"], b.canvas["height"]
    sset = b.board["sets"][s["stage"]]
    g = [f'<rect width="{W}" height="{H}" fill="{sset["background"]}"/>']
    g += [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{c}"/>' for _, x, y, w, h, c in sset["sketch"]]
    for p, marks in s["props"].items():
        col = b.board["props"].get(p, "#ffffff")
        for m in marks[-1:] + marks[:1]:
            x, y = m["x"], m["y"]
            g.append(f'<path d="M{x - 14} {y} L{x + 14} {y} L{x + 8} {y + 8} L{x - 8} {y + 8} Z M{x} {y} L{x} {y - 18} '
                     f'L{x + 10} {y - 4} Z" fill="{col}" stroke="#333" stroke-width="1.5"/>')
    for c, marks in s["cast"].items():
        pts = " ".join(f"{m['x']},{m['y'] - 60}" for m in marks)
        g.append(f'<polyline points="{pts}" fill="none" stroke="{COLORS[c]}" stroke-width="4" stroke-dasharray="10 6"/>')
        last = marks[-1]
        x, y = max(-10, min(W + 10, last["x"])), last["y"] - 60
        ring = ' stroke="#1f9e98" stroke-width="6"' if c == "juniper" else ""
        g.append(f'<ellipse cx="{x}" cy="{y}" rx="26" ry="60" fill="{COLORS[c]}"{ring}/>'
                 f'<text x="{x}" y="{y + 10}" font-size="30" text-anchor="middle" fill="#fff">{c[0].upper()}</text>')
    for i, k in enumerate(s["camera"][:1] + s["camera"][1:][-1:]):
        x0, y0, x1, y1 = k["shown"]
        dash = ' stroke-dasharray="14 8"' if i else ""
        g.append(f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="none" stroke="#111" '
                 f'stroke-width="5"{dash}/>')
    fps = b.story["fps"]
    lines = "".join(f'<li><b>{ln["speaker"]}</b>{"" if ln["on_screen"] else " (off)"} {tc(ln["start"], fps)}: '
                    f'“{html.escape(ln["text"])}” <i>temp</i></li>' for ln in s["lines"])
    e = html.escape
    return (f'<section><svg viewBox="-20 -20 {W + 40} {H + 40}">{"".join(g)}</svg>'
            f'<h2>{e(s["id"])} <small>{s["size"]} · {s["angle"]} · {s["stage"]}</small></h2>'
            f'<p class="t">[{s["start"]}, {s["end"]}) · {tc(s["start"], fps)} · {(s["end"] - s["start"]) / fps:.1f} s</p>'
            f'<p>{e(s["action"])}</p><p class="st">{e(s["staging"])}</p>'
            f'<p class="sr">Silent read: {e(s["silent_read"])}</p><ul>{lines}</ul></section>')


def sheet(b):
    st = b.story
    return ("<!DOCTYPE html><html lang=\"en\"><meta charset=\"utf-8\">"
            f"<title>{html.escape(st.get('title', 'The Paper Boat'))} · storyboard</title><style>"
            "body{font:14px/1.4 system-ui,sans-serif;margin:24px;color:#222}"
            "main{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:20px}"
            "section{border:1px solid #ccc;padding:10px;break-inside:avoid}svg{width:100%;display:block;background:#eee}"
            "h2{font-size:16px;margin:8px 0 2px}small{color:#666;font-weight:400}.t{color:#555;margin:0}"
            ".st{color:#444}.sr{font-style:italic}ul{padding-left:18px;margin:4px 0}</style>"
            f"<h1>{html.escape(st.get('title', 'The Paper Boat'))} · storyboard (1.5C draft)</h1>"
            "<p>Solid frame: the shot opens. Dashed frame: where the last camera move lands. Dashed paths: blocking. "
            "Dialogue is temporary.</p><main>" + "".join(panel(b, s) for s in b.shots) + "</main></html>\n")


def build(story_path, out, dialogue, props=False):
    raw = Path(story_path).read_bytes()
    b = Board(json.loads(raw), read(HERE / "board.json"))
    if b.problems:
        sys.exit("\n".join(b.problems))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)

    def write(name, data):
        (out / name).write_text(data if isinstance(data, str) else json.dumps(data, indent=1) + "\n")

    write("shot_plan.json", shot_plan(b, hashlib.sha256(raw).hexdigest()))
    for stage in sorted({s["stage"] for s in b.shots}):
        write(f"camera_{stage}.json", camera_plan(b, stage, True))
        write(f"camera_{stage}_drawn.json", camera_plan(b, stage, False))
        write(f"animatic_{stage}.json", animatic(b, stage, dialogue, props))
    write("animatic_film.json", film(b))
    fps = b.story["fps"]
    write("dialogue_temp.srt", srt([(ln["start"], ln["end"], f"{ln['speaker'].upper()}: {ln['text']}")
                                    for s in b.shots for ln in s["lines"]], fps))
    write("slugs.srt", srt([(s["start"], s["end"], f"{s['id']} · {s['size']} · {s['action']}") for s in b.shots], fps))
    write("boards.html", sheet(b))
    print(f"{len(b.shots)} shots, {sum(len(s['lines']) for s in b.shots)} lines -> {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--story", default=STORY)
    bp = sub.add_parser("build")
    bp.add_argument("out")
    bp.add_argument("--story", default=STORY)
    bp.add_argument("--dialogue", action="store_true", help="place A's lines as dialogue/<line_id>@1 clips")
    bp.add_argument("--props", action="store_true", help="slide boat art along the blocking marks")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        b = Board(read(a.story), read(HERE / "board.json"))
        print("\n".join(b.problems) or f"ok: {len(b.shots)} shots boarded")
        return 1 if b.problems else 0
    build(a.story, a.out, a.dialogue, a.props)
    return 0


if __name__ == "__main__":
    sys.exit(main())
