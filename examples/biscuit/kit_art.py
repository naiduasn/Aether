"""Aether 1.4C: reusable SVG scenery and props, two compositions with Milo and Juniper. JSON only, no media.

    python3 -B -m examples.biscuit.kit_art NEW_FOLDER

Imports original CC0 SVG pieces through director.cartoon_kit into NEW_FOLDER/library, assembles the `park` and
`porch` layouts from the same bench, lamp and table, and writes four locked static-camera shots plus a sequence:
park (mug), park with the mug swapped for a teapot, a table close-up and the porch. Also writes anchors.json, the
bounds and sockets a camera can frame against. Needs the helper built as in director/cartoon_art.md.
"""
import json
from pathlib import Path
import argparse

from director import cartoon, cartoon_camera, cartoon_kit

HERE = Path(__file__).resolve().parent
RIGHTS = dict(license="CC0-1.0", author="Aether contributors")
CAST = {"milo": "cast/milo@5", "juniper": "cast/juniper@4"}


def svg(width, height, body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">{body}</svg>'


def pin(name, x, y):
    return f'<circle id="{name}" cx="{x}" cy="{y}" r="1" display="none"/>'


PARK = svg(960, 540, f"""<g id="park">{pin("pivot_park", 0, 0)}
 <rect id="sky" x="0" y="0" width="960" height="440" fill="#cde8f2"/>
 <circle id="sun" cx="812" cy="92" r="38" fill="#ffe28a"/>
 <circle id="cloud_a" cx="190" cy="96" r="30" fill="#ffffff" fill-opacity="0.9"/>
 <circle id="cloud_b" cx="230" cy="84" r="38" fill="#ffffff" fill-opacity="0.9"/>
 <circle id="cloud_c" cx="272" cy="100" r="26" fill="#ffffff" fill-opacity="0.9"/>
 <path id="hills_far" d="M0 330 C160 262 300 300 420 318 C560 282 720 252 960 306 L960 440 L0 440 Z" fill="#a9cf8c"/>
 <path id="hills_near" d="M0 384 C200 344 380 372 520 384 C700 352 820 362 960 374 L960 440 L0 440 Z" fill="#8fbf72"/>
 <rect id="lawn" x="0" y="430" width="960" height="110" fill="#86b866"/>
 <path id="footpath" d="M0 452 L960 452 L960 498 L0 498 Z" fill="#e5cf9b"/>
 <path id="path_edge" d="M0 499 L960 499" fill="none" stroke="#c9ae74" stroke-width="3"/>
</g>""")

PORCH = svg(960, 540, f"""<g id="porch">{pin("pivot_porch", 0, 0)}
 <rect id="wall" x="0" y="0" width="960" height="456" fill="#e9d2a6"/>
 {"".join(f'<path id="seam_{i}" d="M0 {y} L960 {y}" fill="none" stroke="#d6b986" stroke-width="2"/>' for i, y in enumerate(range(38, 456, 38)))}
 <rect id="window_frame" x="560" y="96" width="220" height="170" fill="#7a4a2c"/>
 <rect id="window_glass" x="572" y="108" width="196" height="146" fill="#bfe1ee"/>
 <path id="glint" d="M590 240 L640 116 L662 116 L612 240 Z" fill="#e6f5fa"/>
 <rect id="mullion_v" x="666" y="108" width="8" height="146" fill="#7a4a2c"/>
 <rect id="mullion_h" x="572" y="178" width="196" height="8" fill="#7a4a2c"/>
 <rect id="door" x="230" y="150" width="130" height="306" fill="#8f5a35"/>
 <rect id="door_panel_a" x="248" y="170" width="94" height="110" fill="#a46a40"/>
 <rect id="door_panel_b" x="248" y="300" width="94" height="136" fill="#a46a40"/>
 <circle id="knob" cx="344" cy="312" r="7" fill="#e0b54a"/>
 <rect id="floor" x="0" y="456" width="960" height="84" fill="#b07a48"/>
 {"".join(f'<path id="board_{i}" d="M0 {y} L960 {y}" fill="none" stroke="#8a5a32" stroke-width="2"/>' for i, y in enumerate((476, 500, 526)))}
</g>""")

TREE = svg(220, 300, f"""<g id="tree">{pin("pivot_tree", 110, 300)}{pin("socket_branch", 150, 120)}
 <path id="trunk" d="M96 300 C102 240 98 180 104 120 L118 120 C122 180 118 240 126 300 Z" fill="#7a4a2c"/>
 <path id="bough" d="M112 170 C130 150 140 140 150 122" fill="none" stroke="#7a4a2c" stroke-width="8" stroke-linecap="round"/>
 <circle id="leaf_a" cx="70" cy="110" r="54" fill="#5e9550"/>
 <circle id="leaf_b" cx="150" cy="96" r="60" fill="#6fa35a"/>
 <circle id="leaf_c" cx="108" cy="58" r="56" fill="#79ad66"/>
 <circle id="leaf_d" cx="118" cy="128" r="40" fill="#6fa35a"/>
</g>""")

BENCH = svg(200, 110, f"""<g id="bench">{pin("pivot_bench", 100, 110)}{pin("socket_seat", 100, 60)}
 <rect id="post_l" x="26" y="0" width="9" height="64" fill="#5b3a24"/>
 <rect id="post_r" x="165" y="0" width="9" height="64" fill="#5b3a24"/>
 <rect id="leg_l" x="20" y="62" width="11" height="48" fill="#5b3a24"/>
 <rect id="leg_r" x="169" y="62" width="11" height="48" fill="#5b3a24"/>
 <path id="crest" d="M12 22 Q100 -2 188 22" fill="#c58448" stroke="#6e4426" stroke-width="3" stroke-linecap="round"/>
 <rect id="slat" x="12" y="30" width="176" height="12" rx="3" fill="#c58448"/>
 <rect id="seat" x="6" y="56" width="188" height="12" rx="3" fill="#b8733e"/>
</g>""")

LAMP = svg(60, 260, f"""<g id="lamp">{pin("pivot_lamp", 30, 260)}{pin("socket_hook", 30, 40)}
 <path id="foot" d="M14 260 L46 260 L40 244 L20 244 Z" fill="#2f3b40"/>
 <rect id="post" x="26" y="50" width="8" height="196" fill="#3b4a50"/>
 <path id="hood" d="M10 26 L50 26 L40 12 L20 12 Z" fill="#2f3b40"/>
 <rect id="glass" x="17" y="26" width="26" height="26" fill="#fff3b0" fill-opacity="0.85"/>
 <path id="cap" d="M26 12 L34 12 L30 4 Z" fill="#2f3b40"/>
</g>""")

TABLE = svg(96, 64, f"""<g id="table">{pin("pivot_table", 48, 64)}{pin("socket_top", 48, 2)}
 <rect id="top" x="0" y="2" width="96" height="8" rx="4" fill="#f4f1ea"/>
 <rect id="apron" x="10" y="10" width="76" height="4" fill="#cfcac0"/>
 <rect id="stem" x="44" y="14" width="8" height="44" fill="#9aa3a6"/>
 <path id="base" d="M24 64 L72 64 L60 56 L36 56 Z" fill="#7d878a"/>
</g>""")

# Foreground. Two layers: the right clump is a separate part of the same piece.
HEDGE = svg(960, 120, f"""<g id="hedge">{pin("pivot_hedge", 0, 120)}
 <circle id="bush_a" cx="20" cy="96" r="52" fill="#4f8a44"/>
 <circle id="bush_b" cx="96" cy="104" r="44" fill="#5e9550"/>
 <circle id="bush_c" cx="168" cy="112" r="34" fill="#4f8a44"/>
</g>
<g id="right">{pin("pivot_right", 760, 120)}
 <circle id="bush_d" cx="628" cy="112" r="40" fill="#4f8a44"/>
 <circle id="bush_e" cx="690" cy="96" r="50" fill="#5e9550"/>
 <circle id="bush_f" cx="770" cy="104" r="46" fill="#4f8a44"/>
 <circle id="bush_g" cx="860" cy="90" r="60" fill="#5e9550"/>
 <circle id="bush_h" cx="944" cy="98" r="52" fill="#4f8a44"/>
 <circle id="berry_a" cx="676" cy="80" r="4" fill="#d9475e"/>
 <circle id="berry_b" cx="846" cy="66" r="4" fill="#d9475e"/>
</g>""")

RAILING = svg(960, 120, f"""<g id="railing">{pin("pivot_railing", 0, 120)}
 <rect id="rail_top" x="520" y="34" width="440" height="12" fill="#f4f1ea"/>
 <rect id="rail_low" x="520" y="104" width="440" height="10" fill="#f4f1ea"/>
 <rect id="newel" x="512" y="22" width="22" height="98" fill="#e2ddd2"/>
 {"".join(f'<rect id="baluster_{i}" x="{548 + 36 * i}" y="46" width="10" height="58" fill="#e8e4da"/>' for i in range(12))}
</g>""")

MUG = svg(40, 36, f"""<g id="mug">{pin("pivot_mug", 16, 36)}
 <path id="handle" d="M26 10 C38 10 38 26 26 26" fill="none" stroke="#2f6f8f" stroke-width="4" stroke-linecap="round"/>
 <path id="body" d="M4 6 L28 6 L26 34 C26 35 25 36 24 36 L8 36 C7 36 6 35 6 34 Z" fill="#3d8fb5"/>
 <rect id="band" x="5" y="16" width="22" height="5" fill="#f4f1ea"/>
 <path id="steam" d="M12 2 C9 -4 15 -8 12 -14" fill="none" stroke="#ffffff" stroke-opacity="0.8" stroke-width="2" stroke-linecap="round"/>
</g>""")

TEAPOT = svg(70, 48, f"""<g id="teapot">{pin("pivot_teapot", 32, 48)}
 <path id="spout" d="M48 30 C58 28 60 18 66 12 L68 16 C64 22 62 36 50 40 Z" fill="#d9774a"/>
 <path id="pot_handle" d="M12 18 C0 18 0 38 12 38" fill="none" stroke="#b35a33" stroke-width="5" stroke-linecap="round"/>
 <path id="pot" d="M10 30 C10 14 54 14 54 30 C54 44 46 48 32 48 C18 48 10 44 10 30 Z" fill="#e8895a"/>
 <path id="rim" d="M16 24 C26 20 38 20 48 24" fill="none" stroke="#b35a33" stroke-width="2" stroke-linecap="round"/>
 <path id="lid" d="M20 18 C24 10 40 10 44 18 Z" fill="#d9774a"/>
 <circle id="knob" cx="32" cy="10" r="4" fill="#b35a33"/>
</g>""")

# Authored leaning toward Milo; the group transform is baked into geometry about the pivot.
FLOWER = svg(30, 70, f"""<g id="flower" transform="rotate(-40 15 66)">{pin("pivot_flower", 15, 66)}
 <path id="stem" d="M15 66 C13 50 17 36 15 20" fill="none" stroke="#3f7a3a" stroke-width="3" stroke-linecap="round"/>
 <path id="leaf" d="M15 48 C22 40 28 42 28 42 C24 50 20 50 15 48 Z" fill="#5e9550"/>
 <circle id="petal_n" cx="15" cy="9" r="6" fill="#f2a0c0"/>
 <circle id="petal_e" cx="22" cy="16" r="6" fill="#f2a0c0"/>
 <circle id="petal_s" cx="15" cy="23" r="6" fill="#f2a0c0"/>
 <circle id="petal_w" cx="8" cy="16" r="6" fill="#f2a0c0"/>
 <circle id="heart" cx="15" cy="16" r="4.5" fill="#ffd45a"/>
</g>""")

# ref: (svg, z overrides, note)
PIECES = {
    "sets/park@1": (PARK, None, "Park backdrop: sky, hills, lawn and footpath"),
    "sets/porch@1": (PORCH, None, "Porch backdrop: plank wall, window, door and floorboards"),
    "sets/tree@1": (TREE, None, "Round-canopy tree with a branch socket"),
    "sets/bench@1": (BENCH, None, "Bench; the crest is one open path painted fill then stroke"),
    "sets/lamp@1": (LAMP, None, "Lamp post with a hook socket"),
    "sets/table@1": (TABLE, None, "Cafe table with a top socket for props"),
    "sets/hedge@1": (HEDGE, {"right": 0.5}, "Foreground hedge in two clumps"),
    "sets/railing@1": (RAILING, None, "Foreground porch railing"),
    "props/mug@1": (MUG, None, "Blue mug, pivot at the base centre"),
    "props/teapot@1": (TEAPOT, None, "Teapot, pivot at the base centre, same anchor rule as the mug"),
    "props/flower@1": (FLOWER, None, "Daisy held at the stem end"),
}

# Same bench, lamp and table in both rooms. Actors are z 0-9, so z -4 is behind them and z 20 in front.
LAYOUTS = {
    "sets/park_scene@1": [("park", "sets/park@1", [0, 0], -20), ("tree", "sets/tree@1", [150, 470], -9),
                          ("lamp", "sets/lamp@1", [820, 470], -8), ("bench", "sets/bench@1", [300, 462], -7),
                          ("table", "sets/table@1", [486, 470], -4), ("hedge", "sets/hedge@1", [0, 512], 20)],
    "sets/porch_scene@1": [("porch", "sets/porch@1", [0, 0], -20), ("lamp", "sets/lamp@1", [120, 466], -8),
                           ("bench", "sets/bench@1", [760, 466], -7), ("table", "sets/table@1", [476, 470], -4),
                           ("railing", "sets/railing@1", [0, 540], 20)],
}

# name: (layout, prop on the table, actor x positions, static camera)
SHOTS = {
    "park": ("sets/park_scene@1", "props/mug@1", (380, 600), dict(center=[480, 270], zoom=1.0)),
    "park_swap": ("sets/park_scene@1", "props/teapot@1", (380, 600), dict(center=[480, 270], zoom=1.0)),
    "park_close": ("sets/park_scene@1", "props/mug@1", (380, 600), dict(center=[486, 392], zoom=4.0)),
    "porch": ("sets/porch_scene@1", "props/teapot@1", (330, 640), dict(center=[480, 270], zoom=1.0)),
}


# Per-placement overrides keyed by the original SVG layer ids.
PARK_DEPTH = dict(park={"park": 0}, tree={"tree": 0.2}, lamp={"lamp": 0.3},
                  bench={"bench": 0.3}, table={"table": 0.5}, hedge={"hedge": 0.9, "right": 1})


def build_library(root, spatial=False):
    root.mkdir(parents=True, exist_ok=False)
    lib = HERE / "library"
    (root / "library.json").write_bytes((lib / "library.json").read_bytes())
    for ref in CAST.values():
        rel = cartoon.item_path(ref)[1]
        (root / rel).parent.mkdir(parents=True)
        (root / rel).write_bytes((lib / rel).read_bytes())
    for ref, (source, z, note) in PIECES.items():
        item_rights = dict(RIGHTS, note=note + ". Original art, examples/biscuit/kit_art.py")
        item = cartoon_kit.piece(source.encode(), ref, item_rights, z)
        cartoon_kit.write(root, ref, item)
        if spatial and ref == "props/mug@1":
            mug = cartoon_kit.piece(source.encode(), "props/mug@2", item_rights, z, depth={"mug": 0.5})
            cartoon_kit.write(root, "props/mug@2", mug)
    for ref, pieces in LAYOUTS.items():
        spec = dict(ref=ref, pieces=[dict(id=i, ref=r, at=at, z=z) for i, r, at, z in pieces])
        cartoon_kit.write(root, *cartoon_kit.layout(root, spec))
        if spatial and ref == "sets/park_scene@1":
            spec["ref"] = "sets/park_scene@2"
            for placement in spec["pieces"]:
                placement["depth"] = PARK_DEPTH[placement["id"]]
            cartoon_kit.write(root, *cartoon_kit.layout(root, spec))


def actions(xs):
    out = []
    for actor, x in zip(CAST, xs):
        out.append(dict(actor=actor, at=0, pose="stand", joints={"root": {"x": x, "y": 470}}))
    # Milo notices the table, Juniper lifts her flower, both settle. Plain F0 keys only.
    out += [dict(actor="milo", at=12, pose="ears_up", frames=6), dict(actor="milo", at=30, pose="look_down", frames=8),
            dict(actor="milo", at=60, pose="smile", frames=8),
            dict(actor="juniper", at=20, pose="lift", frames=10, joints={"arm_l": {"angle": 50}}),
            dict(actor="juniper", at=48, pose="smile", frames=8),
            dict(actor="juniper", at=72, frames=12, joints={"arm_l": {"angle": 0}})]
    return out


def project(root, name, spatial=False):
    room, prop, xs, camera = SHOTS[name]
    if spatial and name == "park":
        room, prop = "sets/park_scene@2", "props/mug@2"
    p = dict(cartoon=1, title=f"Kit · {name}", description="Aether 1.4C reusable scenery and props",
             fps=24, sample_rate=48000, duration_s=4, time_unit="source_frame",
             canvas=dict(width=960, height=540, background="#cde8f2"),
             refs=dict(room=room, **CAST, cup=prop, flower="props/flower@1"),
             props=dict(cup="room.table_top", flower="juniper.paw_l"), cues={},
             camera=[dict(at=0, **camera)], actions=actions(xs), attachments=[], dialogue=[],
             sounds=[dict(id="theme", generator="tune", at=0, frames=96, seed=14, gain_db=-16,
                          args=dict(seconds=4, instrument="mallet",
                                    notes=[[0, 72, 0.4, 0.5], [0.5, 76, 0.4, 0.5], [1, 79, 0.6, 0.5],
                                           [2, 77, 0.4, 0.4], [2.5, 74, 0.4, 0.4], [3, 72, 0.8, 0.5]]))])
    p["library"] = cartoon.resolve(root, p, pinned=False)[1].lock()
    return p


def write_park_take(folder, name, take):
    project_path = f"park_{name}.json"
    (folder / project_path).write_text(json.dumps(take, indent=1) + "\n")
    sequence = dict(sequence=1, clips=[dict(id="park", project=project_path, first=0, end=96)])
    (folder / f"{name}_sequence.json").write_text(json.dumps(sequence, indent=1) + "\n")


def write_staging(folder, directed):
    """Matched park takes with Milo crossing the table and Juniper holding her flower."""
    poses = actions((380, 675))
    poses.append(dict(actor="milo", at=18, frames=61, joints={"root": {"x": 550}}))
    control = dict(directed, title="Kit · Park crossing", actions=poses)
    staged = dict(control, staging=[
        {"at": 0, "set": "room", "z": {"hedge_right": 4.35}},
        {"at": 18, "set": "room", "z": {"table": 4.35}},
    ])
    for name, take in (("control", control), ("staged", staged), ("seek", dict(staged, title="Kit · Park seek"))):
        write_park_take(folder, f"crossing_{name}", take)
    return staged


def write_optics(folder, control):
    haze = dict(control, atmosphere=dict(color="#d8eaf4", strength=0.45))
    far = dict(haze, focus=[dict(at=0, depth=0, radius=6)])
    near = dict(haze, focus=[dict(at=0, depth=1, radius=6)])
    seek = dict(near, title="Kit · Park optics seek")
    for name, take in (("haze", haze), ("far", far), ("near", near), ("seek", seek)):
        write_park_take(folder, f"optics_{name}", take)


def write(folder, spatial=False, parallax=False, staging=False, optics=False):
    folder = Path(folder)
    root = folder / "library"
    staging = staging or optics
    spatial = spatial or parallax or staging
    build_library(root, spatial)
    clips = []
    for i, name in enumerate(SHOTS):
        (folder / f"{name}.json").write_text(json.dumps(project(root, name, spatial), indent=1) + "\n")
        clip = dict(id=name, project=f"{name}.json", first=0, end=96)
        if i:
            clip.update(transition=dict(kind="cut", frames=0, audio="incoming"),
                        continuity=dict(camera="reset", subjects={}))
        clips.append(clip)
    (folder / "film.json").write_text(json.dumps(dict(sequence=1, clips=clips), indent=1) + "\n")
    if parallax or staging:
        park = project(root, "park", spatial=True)
        plan_path = HERE / "camera_park_parallax.json"
        plan = cartoon.parse(plan_path.read_bytes(), str(plan_path))
        directed, _ = cartoon_camera.direct(root, park, plan)
        if parallax:
            # The control uses the exact same rounded camera samples and locked assets.
            flat = dict(directed, camera=[{k: v for k, v in key.items() if k != "parallax"}
                                          for key in directed["camera"]])
            for name, take in (("park_parallax", directed), ("park_flat", flat)):
                (folder / f"{name}.json").write_text(json.dumps(take, indent=1) + "\n")
        if staging:
            control = write_staging(folder, directed)
            if optics:
                write_optics(folder, control)
    report = {"kit_anchors": 1, "items": {}}
    extra = ["sets/park_scene@2", "props/mug@2"] if spatial else []
    for ref in [*PIECES, *LAYOUTS, *extra]:
        item = cartoon.parse((root / cartoon.item_path(ref)[1]).read_bytes(), ref)
        report["items"][ref] = cartoon_kit.anchors(item)
    (folder / "anchors.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--spatial", action="store_true", help="use depth-tagged scenery and mug in park.json")
    parser.add_argument("--parallax", action="store_true", help="also write matched flat and multiplane park cameras")
    parser.add_argument("--staging", action="store_true", help="also write matched park foreground crossing takes")
    parser.add_argument("--optics", action="store_true", help="also write matched park haze and near/far focus takes")
    args = parser.parse_args()
    write(args.folder, args.spatial, args.parallax, args.staging, args.optics)
