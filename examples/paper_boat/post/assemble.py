"""Assemble "The Paper Boat" (1.5F) for a worker: post sound merged into E's 32 locked projects, F0 title and credit cards,
a strict sequence, captions and a data-only preflight. Nothing is rendered, scored or mixed here.

    export PYTHONPATH="$PWD:$PWD/resonance/src"
    uv run --frozen --project resonance python -B examples/paper_boat/post/assemble.py STAGE \\
        --voices D_RESULT --performance E_PROJECTS [--story examples/paper_boat/story/story.json]

D_RESULT holds library/, voices/manifest.json and voices/dialogue.json (1.5D). E_PROJECTS holds shots.json,
sequence.json and one locked project per shot (1.5E). Both are read only; their digests are checked before and after.
STAGE must not exist. It receives:

  STAGE/library/                D's Library, byte for byte, plus cast/pb_title_card@1 and cast/pb_credits_card@1
  STAGE/projects/<shot>.json    32 projects: E's, with post's sounds. 30 acting shots keep E's lock, dialogue,
                                refs, overrides and picture. title and credits gain their cards and a new lock.
  STAGE/projects/film.json      the sequence, director.sequence keys only
  STAGE/post/                   sound.json, titles.json, cue_sheet.json and film.json from build.py
  STAGE/delivery/paper_boat.srt and paper_boat.vtt
  STAGE/preflight.json          every data check below, with digests

Worker check, no render:
  uv run --frozen --project resonance python -B -m director.sequence STAGE/library STAGE/projects/film.json OUT --check \\
      --width 1920 --aspect 16:9
"""

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT), str(HERE)]
from director import cartoon, sequence  # noqa: E402
from director.revision import digest  # noqa: E402
import build  # noqa: E402

WIDTH, HEIGHT = 1920, 1080
CARDS = ("title", "credits")
RIGHTS = {"license": "CC0-1.0", "author": "Aether contributors",
          "note": "Original vector title and credit card for The Paper Boat, generated as shapes by examples/paper_boat/post/assemble.py. "
                  "The lettering is an original stroke alphabet drawn from straight segments and round joins."}

# ---------- lettering ----------
# An original stroke alphabet. Units: cap height 6, x-height from y 2.5 to the baseline at 6, descenders to 8.5.
# A glyph is (advance, polylines, dots). Only the letters A's titles and credits use; a missing letter is refused.
BOWL = [(3, 3.3), (2.2, 2.5), (0.8, 2.5), (0, 3.3), (0, 5.2), (0.8, 6), (2.2, 6), (3, 5.2)]
FONT = {
    " ": (2, [], []),
    "·": (1, [], [(0.5, 4.2)]),
    "A": (4, [[(0, 6), (2, 0), (4, 6)], [(0.7, 4), (3.3, 4)]], []),
    "B": (4, [[(0, 6), (0, 0), (3, 0), (3.8, 0.7), (3.8, 2.3), (3, 3), (0, 3)], [(3, 3), (4, 3.8), (4, 5.2), (3, 6), (0, 6)]], []),
    "J": (4, [[(1, 0), (4, 0)], [(3, 0), (3, 4.8), (2.2, 6), (0.8, 6), (0, 5)]], []),
    "M": (5, [[(0, 6), (0, 0), (2.5, 3.5), (5, 0), (5, 6)]], []),
    "P": (4, [[(0, 6), (0, 0), (3, 0), (4, 0.8), (4, 2.2), (3, 3), (0, 3)]], []),
    "T": (4, [[(0, 0), (4, 0)], [(2, 0), (2, 6)]], []),
    "a": (3, [[(0.5, 2.5), (2.5, 2.5), (3, 3), (3, 6)], [(3, 4), (1, 4), (0, 4.6), (0, 5.4), (1, 6), (3, 6)]], []),
    "d": (3, [[(3, 0), (3, 6)], BOWL], []),
    "e": (3, [[(0, 4.2), (3, 4.2), (3, 3.3), (2.2, 2.5), (0.8, 2.5), (0, 3.3), (0, 5.2), (0.8, 6), (2.8, 6)]], []),
    "g": (3, [[(3, 2.5), (3, 7.7), (2.2, 8.5), (0.6, 8.5)], BOWL], []),
    "h": (3, [[(0, 0), (0, 6)], [(0, 3.3), (0.8, 2.5), (2.2, 2.5), (3, 3.3), (3, 6)]], []),
    "i": (1, [[(0.5, 2.5), (0.5, 6)]], [(0.5, 1.2)]),
    "l": (1.2, [[(0.5, 0), (0.5, 5.4), (1.1, 6)]], []),
    "n": (3, [[(0, 2.5), (0, 6)], [(0, 3.3), (0.8, 2.5), (2.2, 2.5), (3, 3.3), (3, 6)]], []),
    "o": (3, [[(0.8, 2.5), (2.2, 2.5), (3, 3.3), (3, 5.2), (2.2, 6), (0.8, 6), (0, 5.2), (0, 3.3), (0.8, 2.5)]], []),
    "p": (3, [[(0, 2.5), (0, 8.5)], [(0, 3.3), (0.8, 2.5), (2.2, 2.5), (3, 3.3), (3, 5.2), (2.2, 6), (0.8, 6), (0, 5.2)]], []),
    "q": (3, [[(3, 2.5), (3, 8.5)], BOWL], []),
    "r": (2.5, [[(0, 2.5), (0, 6)], [(0, 3.5), (1, 2.5), (2.5, 2.5)]], []),
    "s": (3, [[(3, 2.9), (2.5, 2.5), (0.7, 2.5), (0, 3.1), (0, 3.7), (0.6, 4.2), (2.4, 4.3), (3, 4.8), (3, 5.5), (2.4, 6), (0.5, 6), (0, 5.6)]], []),
    "t": (2.4, [[(1, 0.8), (1, 5.4), (1.6, 6), (2.4, 6)], [(0, 2.5), (2.4, 2.5)]], []),
    "u": (3, [[(0, 2.5), (0, 5.2), (0.8, 6), (2.2, 6), (3, 5.2)], [(3, 2.5), (3, 6)]], []),
}
TRACK = 1.2  # space between glyphs, in units


def advance(text):
    missing = sorted(set(text) - set(FONT))
    if missing:
        raise ValueError(f"no glyph for {missing} in {text!r}")
    return sum(FONT[c][0] for c in text) + TRACK * (len(text) - 1)


def r4(v):
    return round(v, 4)


def strokes(text, u, left, top, width):
    """Shapes for one line of text: a quad per segment and a round cap per joint, in the caller's units."""
    out, x = [], left
    w = width * u / 2
    for c in text:
        adv, lines, dots = FONT[c]
        for line in lines:
            pts = [(x + gx * u, top + gy * u) for gx, gy in line]
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                n = math.hypot(bx - ax, by - ay)
                nx, ny = -(by - ay) / n * w, (bx - ax) / n * w
                out.append([[r4(ax + nx), r4(ay + ny)], [r4(bx + nx), r4(by + ny)], [r4(bx - nx), r4(by - ny)], [r4(ax - nx), r4(ay - ny)]])
            out += [("dot", px, py, w) for px, py in pts]
        out += [("dot", x + gx * u, top + gy * u, w * 1.25) for gx, gy in dots]
        x += (adv + TRACK) * u
    return out


def lettering(text, camera, cap_px, top_px, style, ink, shadow, band=None, pad=1.6):
    """One drawing: `text` centred on screen with its cap line top_px below the frame top, at cap_px screen pixels.
    Screen pixels are canvas pixels at zoom 1. The drawing is in world units for this camera, so it reads the same
    whatever the zoom."""
    (cx, cy), z = camera["center"], camera["zoom"]
    u = cap_px / 6 / z
    left = cx - advance(text) * u / 2
    top = cy + (top_px - 270) / z
    off = style["shadow_units"] * u

    def paint(raw, dx, fill):
        return [{"ellipse": [r4(s[1] + dx), r4(s[2] + dx), r4(s[3]), r4(s[3])], "fill": fill} if isinstance(s, tuple)
                else {"poly": [[r4(p[0] + dx), r4(p[1] + dx)] for p in s], "fill": fill} for s in raw]

    raw = strokes(text, u, left, top, style["stroke_units"])
    back = []
    if band:  # a translucent plate behind the line, pad units clear of the cap line, descenders and both ends
        x0, x1, y0, y1, c = left - pad * u, left + (advance(text) + pad) * u, top - pad * u, top + (8.5 + pad) * u, pad * u * 0.6
        back = [{"poly": [[r4(x0 + c), r4(y0)], [r4(x1 - c), r4(y0)], [r4(x1), r4(y0 + c)], [r4(x1), r4(y1 - c)],
                          [r4(x1 - c), r4(y1)], [r4(x0 + c), r4(y1)], [r4(x0), r4(y1 - c)], [r4(x0), r4(y0 + c)]], "fill": band}]
    return back + paint(raw, off, shadow) + paint(raw, 0, ink)


# ---------- cards ----------

def wave(y, amp, period, phase, x0=-60, x1=1020, step=12):
    return [[x, r4(y + amp * math.sin(x / period + phase))] for x in range(x0, x1 + 1, step)]


def title_card(titles, style):
    """cast/pb_title_card@1: painted water, a float carrying the paper boat, and A's title text."""
    s = style["title"]
    wy = s["water_y"]
    back = wave(wy, 2.5, 37, 0) + [[1020, 620], [-60, 620]]
    front = wave(wy + 8, 2.0, 29, 1.0) + [[1020, 620], [-60, 620]]
    glints = [{"ellipse": [x, wy + 22 + 9 * (i % 3), 14 - 3 * (i % 2), 1.4], "fill": "#a9d3e2"} for i, x in enumerate(range(260, 740, 70))]
    drawings = {"water_back": [{"poly": back, "fill": "#8cc0d3"}],
                "water_front": [{"poly": front, "fill": "#5d97b0"}] + glints}
    parts = {"card": {"parent": None, "at": [0, 0], "z": -30, "drawing": None},
             "water_back": {"parent": "card", "at": [0, 0], "z": -20, "drawing": "water_back"},
             "float": {"parent": "card", "at": s["boat_at"], "z": -10, "drawing": None},
             "water_front": {"parent": "card", "at": [0, 0], "z": -5, "drawing": "water_front"}}
    for t in titles:
        drawings[t["id"]] = lettering(t["text"], s["camera"], s["cap_px"], s["top_px"], style, style["ink"], style["paper"])
        parts[f"text_{t['id']}"] = {"parent": "card", "at": [0, 0], "z": 10, "drawing": None}
    return {"kind": "rig", "rights": RIGHTS, "drawings": drawings, "parts": parts,
            "sockets": {"seat": {"part": "float", "at": [0, 0]}}, "poses": {}}


def credits_card(credits, camera, style):
    """cast/pb_credits_card@1: A's credit lines over the evening table, and the black that ends the film."""
    s = style["credits"]
    drawings = {"black": [{"poly": [[-2000, -2000], [3000, -2000], [3000, 3000], [-2000, 3000]], "fill": "#000000"}]}
    parts = {"card": {"parent": None, "at": [0, 0], "z": 400, "drawing": None},
             "black": {"parent": "card", "at": [0, 0], "z": 1000, "drawing": None}}
    for t in credits:
        drawings[t["id"]] = lettering(t["text"], camera, s["cap_px"], s["top_px"], style, style["paper"], style["ink"],
                                      s["band"], s["band_pad_units"])
        parts[f"text_{t['id']}"] = {"parent": "card", "at": [0, 0], "z": 401, "drawing": None}
    return {"kind": "rig", "rights": RIGHTS, "drawings": drawings, "parts": parts, "sockets": {}, "poses": {}}


def shows(actor, cards, frames, black=None):
    """Drawing steps: each card's text from its start to its end; black from `black` to the film's end."""
    acts = {}
    for t in cards:
        acts.setdefault(t["start"], {})[f"text_{t['id']}"] = t["id"]
        if t["end"] < frames:
            acts.setdefault(t["end"], {})[f"text_{t['id']}"] = None
    if black is not None:
        acts.setdefault(black, {})["black"] = "black"
    return [{"actor": actor, "at": f, "drawings": d} for f, d in sorted(acts.items())]


def bob(actor, start, end, step=6):
    """The paper boat rides a slow swell: 2.5 units of heave and 3 degrees of roll every two seconds, keyed every 6 frames."""
    return [{"actor": actor, "at": f, "frames": step,
             "joints": {"float": {"y": r4(2.5 * math.sin(2 * math.pi * (f - start) / 48)),
                                  "angle": r4(3 * math.sin(2 * math.pi * (f - start) / 48 + math.pi / 2))}}}
            for f in range(start, end, step)]


# ---------- assembly ----------

def tree_digest(root):
    root = Path(root)
    return digest({p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in sorted(root.rglob("*")) if p.is_file()})


def read(path):
    return json.loads(Path(path).read_text())


def dump(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def prepared(library, project, pinned=True):
    return cartoon.prepare(library, project, WIDTH, HEIGHT, pinned)


def assemble(stage, story_path, d_result, e_projects):
    stage, d_result, e_projects = Path(stage), Path(d_result), Path(e_projects)
    if stage.exists():
        raise ValueError(f"{stage} exists; use a fresh folder")
    before = {"voices": tree_digest(d_result), "performance": tree_digest(e_projects)}
    story = read(story_path)
    manifest, dlg = read(d_result / "voices/manifest.json"), read(d_result / "voices/dialogue.json")
    shots, e_sequence = read(e_projects / "shots.json"), read(e_projects / "sequence.json")
    checks = {}

    # Inputs agree with the story and each other
    story_lines = [{k: l[k] for k in ("id", "speaker", "start", "end", "text")} for l in story["lines"]]
    d_lines = [{k: l[k] for k in ("id", "speaker", "start", "end", "text")} for l in manifest["lines"]]
    checks["voices_match_story_lines"] = d_lines == story_lines
    checks["performance_matches_story_shots"] = [(s["id"], s["first"], s["end"]) for s in shots["shots"]] == \
        [(s["id"], s["start"], s["end"]) for s in story["shots"]]
    e = {s["id"]: read(e_projects / s["project"]) for s in shots["shots"]}
    checks["e_dialogue_is_d_dialogue"] = all(p["dialogue"] == dlg["dialogue"] for p in e.values())
    checks["e_dialogue_refs_are_d_refs"] = all({k: v for k, v in p["refs"].items() if v.startswith("dialogue/")} == dlg["refs"] for p in e.values())
    pins_ok = all((d_result / "library" / rel).is_file() and hashlib.sha256((d_result / "library" / rel).read_bytes()).hexdigest() == h
                  for p in e.values() for rel, h in p["library"]["files"].items())
    checks["e_locks_pin_d_library"] = pins_ok
    if not all(checks.values()):
        raise ValueError(f"inputs disagree: {[k for k, v in checks.items() if not v]}")

    # Post plan
    post = build.plan_post(story, manifest, shots)
    build.write(stage / "post", post)
    (stage / "delivery").mkdir(parents=True)
    for ext in ("srt", "vtt"):
        shutil.copy(stage / f"post/paper_boat.{ext}", stage / f"delivery/paper_boat.{ext}")

    # Library: D's, unchanged, plus the two cards
    library = stage / "library"
    shutil.copytree(d_result / "library", library)
    style = read(HERE / "titles.json")["style"]
    frames = story["frames"]
    black = post["titles"]["black"]
    tip = e["tip_over"]
    camera = style["credits"]["camera"]
    items = {"cast/pb_title_card/1.json": title_card(story["titles"], style),
             "cast/pb_credits_card/1.json": credits_card(story["credits"], camera, style)}
    for rel, item in items.items():
        cartoon.figure(item, rel)
        dump(library / rel, item)

    # Projects
    out = stage / "projects"
    staged, report = {}, {}
    title_shot = next(s for s in story["shots"] if s["id"] == "title")
    for sid, src in e.items():
        p = copy.deepcopy(src)
        p["sounds"] = post["sounds"]
        if sid == "title":
            p["refs"].update(card="cast/pb_title_card@1", boat="props/paper_boat@1")
            p["props"] = {"boat": "card.seat"}
            p["camera"] = [{"at": 0, **{k: style["title"]["camera"][k] for k in ("center", "zoom")}}]
            p["actions"] = bob("card", title_shot["start"], title_shot["end"]) + shows("card", story["titles"], frames)
        elif sid == "credits":
            # The evening table from tip_over with both boats set a unit apart on it, no actors. Each boat rides its
            # own undrawn carrier, so neither depends on tip_over's handoff timing.
            boats = style["credits"]["boats"]
            p["refs"].update(room=tip["refs"]["room"], card="cast/pb_credits_card@1",
                             **{b: tip["refs"][b] for b in boats}, **{f"{b}_carrier": "cast/carrier@1" for b in boats})
            p["props"] = {b: f"{b}_carrier.hold" for b in boats}
            p["attachments"] = []
            p["camera"] = [{"at": 0, "center": camera["center"], "zoom": camera["zoom"]}]
            p["actions"] = [{"actor": f"{b}_carrier", "at": 0, "joints": {"root": {"x": x, "y": y, "z": -4.5}}} for b, (x, y) in boats.items()] \
                + shows("card", story["credits"], frames, black)
        if sid in CARDS:
            p.pop("library")
            p["library"] = prepared(library, p, pinned=False)["lock"]
        dump(out / f"{sid}.json", p)
        staged[sid] = p

        mine = prepared(library, p)
        rec = {"lock_digest": p["library"]["digest"], "plan_digest": digest(mine["sound"]),
               "picture_digest": digest(mine["picture"]), "sounds": len(p["sounds"])}
        if sid not in CARDS:
            theirs = prepared(d_result / "library", src)
            rec.update(lock_kept=p["library"] == src["library"], picture_kept=digest(theirs["picture"]) == rec["picture_digest"],
                       schedule_kept=digest(theirs["schedule"]) == digest(mine["schedule"]),
                       only_sounds_changed={k: v for k, v in p.items() if k != "sounds"} == {k: v for k, v in src.items() if k != "sounds"})
        else:
            pic = mine["picture"]
            rec.update(cards=[t["id"] for t in story[sid if sid == "credits" else "titles"]],
                       drawings=sorted(k for k in pic["drawings"] if k.startswith("card/")),
                       text=[t["text"] for t in story[sid if sid == "credits" else "titles"]])
        report[sid] = rec

    dump(out / "film.json", post["film"])
    checks["film_matches_e_sequence"] = post["film"] == e_sequence
    checks["acting_locks_kept"] = all(r.get("lock_kept", True) for r in report.values())
    checks["acting_pictures_kept"] = all(r.get("picture_kept", True) for r in report.values())
    checks["acting_schedules_kept"] = all(r.get("schedule_kept", True) for r in report.values())
    checks["acting_only_sounds_changed"] = all(r.get("only_sounds_changed", True) for r in report.values())
    checks["one_sound_plan"] = len({r["plan_digest"] for r in report.values()}) == 1

    # The sequence, as a worker's --check would open it
    settings = dict(width=WIDTH, height=HEIGHT, aspect=(16, 9), samples=2, shutter=None)
    _, seq = sequence.prepare(library, out / "film.json", settings)
    checks["sequence_prepares"] = seq["edit"]["frames"] == frames

    # Captions as delivery reads them
    checks.update(caption_checks(post, story, frames))
    after = {"voices": tree_digest(d_result), "performance": tree_digest(e_projects)}
    checks["inputs_untouched"] = after == before

    result = {"film_id": "paper_boat", "status": "data-only preflight; nothing rendered, scored or mixed",
              "inputs": {"story": str(story_path), "voices": str(d_result), "performance": str(e_projects), "digests": before},
              "checks": checks, "projects": report,
              "silent_placeholder_lines": post["cue_sheet"]["silent_placeholder_lines"],
              "library_digest": tree_digest(library), "sequence_sha256": seq["sequence_sha256"]}
    dump(stage / "preflight.json", result)
    bad = [k for k, v in checks.items() if not v]
    print(f"{stage}: {len(staged)} projects, {len(post['sounds'])} sounds, {len(post['captions'])} captions; "
          + ("all checks pass" if not bad else f"FAILED {bad}"))
    return result


def caption_checks(post, story, frames):
    """Delivery's rules (1.5G): same rows in SRT and VTT, ordered, no overlap, inside the film, and every story line
    inside a caption that starts at most 0.5 s early and runs at least 1 s or to the line's end."""
    rows = post["captions"]
    srt_rows = [b.split("\n")[1:] for b in post["srt"].strip().split("\n\n")]
    vtt_rows = [b.split("\n") for b in post["vtt"].strip().split("\n\n")[2:]]
    same = [[r[0].replace(",", "."), *r[1:]] for r in srt_rows] == vtt_rows
    ordered = all(a[1] <= b[0] for a, b in zip(rows, rows[1:])) and all(0 <= a < b <= frames for a, b, _ in rows)
    covered = all(any(l["text"] in t and l["start"] - 12 <= a <= l["start"] and (b - a >= 24 or b >= l["end"]) for a, b, t in rows)
                  for l in story["lines"])
    return {"captions_srt_equals_vtt": same, "captions_ordered_inside_film": ordered, "captions_cover_every_line": covered}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage")
    ap.add_argument("--story", default=HERE.parent / "story/story.json")
    ap.add_argument("--voices", required=True, help="D's result folder: library/, voices/manifest.json, voices/dialogue.json")
    ap.add_argument("--performance", required=True, help="E's projects folder: shots.json, sequence.json, <shot>.json")
    a = ap.parse_args()
    result = assemble(a.stage, a.story, a.voices, a.performance)
    return 0 if all(result["checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
