"""Build opt-in listener rigs, keeping all source Library versions untouched.

The profile remains the contact/speech rig. The other two views are for silent reactions.
This generator writes only JSON. See director/cartoon_art.md.
"""
import json
from pathlib import Path
import sys

from director import cartoon, cartoon_art

LIBRARY = Path(__file__).resolve().parent / "library"
CAST = {"milo": (4, 1, "#4a2c18"), "juniper": (3, -1, "#6a2414")}
VIEWS = ("profile", "quarter", "front")


def brow(ink, facing):
    """A round-ended expressive arch with a pivot at the center of the eyebrow."""
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="20" height="12">
    <g id="brow" transform="translate(10 6) scale({facing} 1)">
      <circle id="pivot_brow" cx="0" cy="0" r="1" display="none"/>
      <path id="arch" d="M-6 1.5 Q-1 -3.5 6 0" fill="none"
            stroke="{ink}" stroke-width="2.1" stroke-linecap="round"/>
    </g></svg>"""
    rights = dict(author="Aether contributors", license="CC0-1.0", note="Original listener brow")
    return cartoon_art.import_art(svg.encode(), rights, "prop")


def placed(shapes, x, y, sx=1):
    def point(a, b):
        return [round(x + a * sx, 6), round(y + b, 6)]
    for shape in shapes:
        if "ellipse" in shape:
            a, b, rx, ry = shape["ellipse"]
            yield dict(ellipse=point(a, b) + [abs(sx) * rx, ry], fill=shape["fill"])
        else:
            yield dict(poly=[point(*p) for p in shape["poly"]], fill=shape["fill"])


def face(actor, front):
    """Redraw muzzle, nose and markings for each angle in head-local coordinates."""
    def oval(x, y, w, h, fill):
        return dict(ellipse=[x, y, w, h], fill=fill)

    if actor == "milo":
        x = 0 if front else 12
        return [oval(0, -28, 32, 28, "#8a5a35"),
                oval(x - 6, -16, 13, 11, "#e0bd94"), oval(x + 6, -16, 13, 11, "#e0bd94"),
                oval(0 if front else 18, -22, 6, 5, "#2b1a12")]
    x = 0 if front else -11
    nose = 0 if front else -17
    return [oval(0, -26, 32, 28, "#bd5129"), oval(x / 2, -18, 26, 19, "#f0943a"),
            oval(x - 6, -14, 13, 11, "#ffdda2"), oval(x + 6, -14, 13, 11, "#ffdda2"),
            dict(poly=[[8, -48], [10, -59], [1, -54], [-2, -61], [-10, -52], [-7, -47]], fill="#bd5129"),
            oval(nose, -20, 5, 4, "#381d26"), oval(nose - 1, -21, 1.4, 1, "#ffcb98"),
            oval(x + 17, -22, 1.3, 1.2, "#ffdda2"), oval(x + 14, -24, 1.3, 1.2, "#ffdda2")]


def listener(actor):
    version, facing, ink = CAST[actor]
    rig = cartoon.parse((LIBRARY / f"cast/{actor}/{version}.json").read_bytes(), actor)
    arch = brow(ink, facing)
    rig["rights"]["note"] += " Listener variant. " + arch["rights"]["note"]
    parts, drawings = rig["parts"], rig["drawings"]
    parts["brow"] = dict(parent="head", at=[14 * facing, -44], z=6.1, drawing="brow")
    drawings["brow"] = arch["drawings"]["brow"]
    source = dict(drawings)
    for view in VIEWS[1:]:
        front = view == "front"
        drawings[f"head_{view}"] = face(actor, front)
        # Existing joint anchors stay fixed. Each drawing is registered to its own parent pivot.
        near, far = (-11, 11) if front else (-3, 19)
        for key, shapes in source.items():
            if key.startswith("eyes_") or key == "brow":
                left = list(placed(shapes, facing * (near - 14), 0))
                right = list(placed(shapes, facing * (far - 14), 0, (-1 if key == "brow" else 1)
                                    * (1 if front else 0.77)))
                drawings[f"{key}_{view}"] = left + right
            elif key.startswith("mouth_"):
                drawings[f"{key}_{view}"] = list(placed(shapes, facing * ((0 if front else 13) - 26), -2))
        for ear, x in (("ear_l", -19), ("ear_r", 19)):
            dx = facing * (x if front else x + 3) - parts[ear]["at"][0]
            drawings[f"{ear}_{view}"] = list(placed(source["ear"], dx, 2 if ear == "ear_r" else 0,
                                                    0.8 if not front and ear == "ear_r" else 1))
    return cartoon.figure(rig, actor)


def bundle(view, eyes="eyes_front", mouth="mouth_rest"):
    """One atomic drawing step. Profile restores both shared ear drawings."""
    if view not in VIEWS:
        raise ValueError(f"unknown listener view {view!r}")
    base = dict(head="head", eyes=eyes, mouth=mouth, brow="brow", ear_l="ear", ear_r="ear")
    if view == "profile":
        return base
    return {k: f"{k if k.startswith('ear_') else v}_{view}" for k, v in base.items()}


def double_take(actor, at, hold=12):
    """Silent reaction with a delayed look back. Owns the six drawing channels through the return."""
    cartoon.name(actor)
    if type(at) is not int or at < 0 or type(hold) is not int or hold < 2:
        raise ValueError("expected a nonnegative start and at least two hold frames")
    beats = [
        (0, "profile", "eyes_back", "mouth_rest"),
        (3, "quarter", "eyes_half", "mouth_rest"),
        (4, "quarter", "eyes_closed", "mouth_rest"),
        (5, "front", "eyes_half", "mouth_rest"),
        (6, "front", "eyes_wide", "mouth_closed"),
        (6 + hold, "front", "eyes_front", "mouth_closed"),
        (9 + hold, "quarter", "eyes_front", "mouth_rest"),
        (12 + hold, "profile", "eyes_front", "mouth_rest"),
    ]
    return [dict(actor=actor, at=at + offset, drawings=bundle(view, eyes, mouth))
            for offset, view, eyes, mouth in beats]


def write_library(root):
    items = {"library.json": (LIBRARY / "library.json").read_bytes()}
    for actor in CAST:
        items[f"cast/{actor}_listener/1.json"] = (json.dumps(listener(actor), indent=1) + "\n").encode()
    root.mkdir(parents=True, exist_ok=False)
    for name, data in items.items():
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m examples.biscuit.listener_art NEW_LIBRARY")
    write_library(Path(sys.argv[1]))
