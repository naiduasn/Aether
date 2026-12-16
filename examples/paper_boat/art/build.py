"""Aether 1.5B · The Paper Boat art library: cast, porch and pond sets, the boats and their states. JSON only.

    python3 -B examples/paper_boat/art/build.py NEW_FOLDER

Writes into NEW_FOLDER (refused if it exists):

  library/              a fresh cartoon Library (plain F0 JSON):
                        * cast/milo_listener@1, cast/juniper_listener@1: the story contract's rigs, byte-identical to
                          examples/biscuit/listener_art.py (which reads milo@4 and juniper@3 and never writes them).
                        * cast/milo_pb@1, cast/juniper_pb@1: the same rigs plus `chest` (two-paw hug) and `paw_r`
                          sockets. Same parts, drawings and poses, so swapping the ref changes nothing else.
                        * original CC0 SVG pieces imported through director.cartoon_kit, the 1.4C table and lamp
                          re-imported byte-identically, and three layouts: sets/paper_porch@1 (morning),
                          sets/paper_porch_evening@1 and sets/paper_pond@1, with the contract's set sockets
                          room.table_top, room.water and room.bank.
                        * props/paper_boat@1, galleon@1, galleon_soggy@1, small_boat@1, small_boat_tipped@1 (the
                          story's props) and two extra states, paper_boat_damp@1 and galleon_bent@1.
  anchors.json          bounds, sockets and depth of every built item (cartoon_kit.anchors), cast included.
  sheet_cast.json       locked 1-second F0 projects: both actors in profile, quarter and front views beside a
  sheet_props.json      50-unit height ruler, and every boat state on the same board. Sources for a sheet render.
  stage_*.json          locked 1-second staging projects per set: actors on their default marks, the boat at its
                        default socket. Boards (C) and performance (E) start from these.

Then checks manifest.json against what it built (refs, sockets, marks, grips). Needs the SVG helper built as in
director/cartoon_art.md. Untested in the PR that adds it.
"""
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path[:0] = [str(ROOT)]
from director import cartoon, cartoon_kit  # noqa: E402
from examples.biscuit import kit_art, listener_art  # noqa: E402
from examples.biscuit.kit_art import pin, svg  # noqa: E402

MANIFEST = json.loads((HERE / "manifest.json").read_text())
RIGHTS = dict(license="CC0-1.0", author="Aether contributors")
NOTE = ". Original art for The Paper Boat, examples/paper_boat/art/build.py"
LIBRARY = dict(cartoon_library=1, title="The Paper Boat art library",
               rights=dict(RIGHTS, note="Original CC0 cast, sets and props for the Aether 1.5 film The Paper Boat. "
                                        "Cast rigs derive from the repository's CC0 Milo and Juniper."))
P = MANIFEST["palette"]


def lines(prefix, ys, x0, x1, color, width=2):
    return "".join(f'<path id="{prefix}_{i}" d="M{x0} {y} L{x1} {y}" fill="none" stroke="{color}" '
                   f'stroke-width="{width}"/>' for i, y in enumerate(ys))


def star(name, cx, cy, r, fill, opacity=1.0):
    """Five-point star as one simple polygon (outer and inner points alternate, so it never self-intersects)."""
    pts = []
    for k in range(10):
        a = math.radians(-90 + 36 * k)
        rr = r if k % 2 == 0 else r * 0.42
        pts.append(f"{cx + rr * math.cos(a):.3f} {cy + rr * math.sin(a):.3f}")
    return f'<path id="{name}" d="M{" L".join(pts)} Z" fill="{fill}" fill-opacity="{opacity}"/>'


def sockets(**named):
    return "".join(pin(f"socket_{k}", *xy) for k, xy in named.items())


# ---------------------------------------------------------------- boats
# Grip rule (agreed with E): every boat's pivot is the base centre of its hull, so a variant swapped onto the same
# socket sits identically, and a boat on a table or bank rests on its socket. Afloat, the grip goes 4 units below
# the water line (see the pond's water socket). Sockets on props are framing anchors only (a prop cannot own a
# prop). Small boats share a 64 x 40 viewport with the grip at (32, 32); the galleons share 200 x 240, grip (100, 240).


def small(name, body, grip=(32, 32), size=(64, 40)):
    return svg(*size, f'<g id="{name}">{pin(f"pivot_{name}", *grip)}{body}</g>')


PAPER_BOAT = small("paper_boat", f"""{sockets(mast=(32, 2), deck=(32, 20), bow=(60, 20), stern=(4, 20))}
 <path id="sail" d="M16 20 L32 2 L48 20 Z" fill="{P['paper']}"/>
 <path id="sail_shade" d="M32 2 L48 20 L32 20 Z" fill="{P['paper_shade']}"/>
 <path id="sail_crease" d="M32 5 L32 19" fill="none" stroke="{P['paper_crease']}" stroke-width="1" stroke-linecap="round"/>
 <path id="hull" d="M4 20 L60 20 L50 32 L14 32 Z" fill="{P['paper']}"/>
 <path id="hull_shade" d="M32 20 L60 20 L50 32 L32 32 Z" fill="#e6dec9"/>
 <path id="hull_crease" d="M14 26 L50 26" fill="none" stroke="{P['paper_crease']}" stroke-width="1" stroke-linecap="round"/>
 {star("star", 25, 13, 4.2, P['star'])}""")

# Optional continuity state after the pond: the same boat, a damp tide mark and a slight sag.
PAPER_BOAT_DAMP = small("paper_boat_damp", f"""{sockets(mast=(34, 5), deck=(32, 20), bow=(60, 19), stern=(4, 21))}
 <path id="sail" d="M16 21 L29 5 Q36 4 40 9 L47 20 Z" fill="{P['paper']}"/>
 <path id="sail_shade" d="M29 5 Q36 4 40 9 L47 20 L30 20 Z" fill="{P['paper_shade']}"/>
 <path id="hull" d="M4 21 L60 19 L51 32 L14 32 Z" fill="{P['damp']}"/>
 <path id="hull_shade" d="M32 20 L60 19 L51 32 L32 32 Z" fill="{P['damp_shade']}"/>
 <path id="tide_mark" d="M12 29 L52 29" fill="none" stroke="{P['stain']}" stroke-width="1.5" stroke-linecap="round"/>
 <path id="drip" d="M50 26 C51 28 51 29 50 30 C49 29 49 28 50 26 Z" fill="{P['drip']}"/>
 {star("star", 25, 14, 4.0, P['star'], 0.85)}""")

# Milo's boat, folded from the dried galleon newspaper: lopsided, a wobbly copy of her star, her name scribbled
# (no text in the subset, so the name is a narrow wavy ribbon that reads as handwriting).
SMALL_BOAT_BODY = f"""
 <path id="sail" d="M18 21 L36 3 L46 22 Z" fill="{P['news']}"/>
 <path id="sail_shade" d="M36 3 L46 22 L35 21.5 Z" fill="{P['news_shade']}"/>
 <path id="sail_print" d="M27 15 L38 15" fill="none" stroke="{P['print']}" stroke-width="1"/>
 <path id="hull" d="M6 19 L58 22 L49 32 L13 32 Z" fill="{P['news']}"/>
 <path id="hull_shade" d="M32 20.5 L58 22 L49 32 L32 32 Z" fill="{P['news_shade']}"/>
 <path id="name" d="M14 26.3 Q17 22.3 19 26.3 Q21 30.3 23 26.3 L26 26.3 Q28 23.3 30 26.3 Q33 29.3 36 25.3 Q38 22.3 40 26.3 L44 26.3 L44 27.7 L40 27.7 Q38 23.7 36 26.7 Q33 30.7 30 27.7 Q28 24.7 26 27.7 L23 27.7 Q21 31.7 19 27.7 Q17 23.7 14 27.7 Z" fill="{P['ink']}"/>
 {star("star", 33, 14, 3.6, P['star'])}"""
SMALL_BOAT = small("small_boat", sockets(mast=(36, 3), deck=(32, 21), bow=(58, 22), stern=(6, 19)) + SMALL_BOAT_BODY)

# Tipped onto its side for the button gag. Drawn directly, not rotated: the hull stands on its stern end and the
# sail points right. Grip is the centre of the resting footprint, so the swap from small_boat pivots in place.
SMALL_BOAT_TIPPED = small("small_boat_tipped", f"""{sockets(mast=(54, 40), deck=(22, 34), bow=(22, 8), stern=(14, 60))}
 <path id="sail" d="M23 26 L56 40 L23 52 Z" fill="{P['news']}"/>
 <path id="sail_shade" d="M23 40 L56 40 L23 52 Z" fill="{P['news_shade']}"/>
 <path id="hull" d="M10 8 L23 4 L23 60 L10 52 Z" fill="{P['news']}"/>
 <path id="hull_shade" d="M10 32 L23 32 L23 60 L10 52 Z" fill="{P['news_shade']}"/>
 <path id="name" d="M14.3 14 Q11.3 17 14.3 19 Q17.3 21 14.3 23 L14.3 26 Q11.3 28 14.3 30 Q17.3 33 13.3 36 Q10.3 38 14.3 40 L14.3 44 L15.7 44 L15.7 40 Q11.7 38 14.7 36 Q18.7 33 15.7 30 Q12.7 28 15.7 26 L15.7 23 Q18.7 21 15.7 19 Q12.7 17 15.7 14 Z" fill="{P['ink']}"/>
 {star("star", 34, 40, 3.6, P['star'])}""", grip=(17, 60), size=(64, 64))

GALLEON_HULL = f"""
 <path id="hull" d="M10 150 L190 150 L160 240 L40 240 Z" fill="{P['news']}"/>
 <path id="hull_shade" d="M100 150 L190 150 L160 240 L100 240 Z" fill="{P['news_shade']}"/>
 <rect id="headline" x="44" y="160" width="64" height="7" fill="{P['headline']}"/>
 {lines("hull_print", (176, 188, 200, 212, 224), 46, 154, P['print'], 1.5)}"""


def galleon_sail(dented):
    shape = "M40 150 L100 60 L118 96 L108 104 L160 150 Z" if dented else "M40 150 L100 60 L160 150 Z"
    return f"""
 <path id="sail" d="{shape}" fill="{P['news']}"/>
 <path id="sail_shade" d="M100 60 L{'118 96 L108 104 L' if dented else ''}160 150 L100 150 Z" fill="{P['news_shade']}"/>
 {lines("sail_print", (118, 132), 70, 96, P['print'], 1.5)}"""


# Milo's huge newspaper boat, taller than he is (240 units against his ~190), crooked mast and a red pennant.
GALLEON = small("galleon", sockets(mast_tip=(96, 6), deck=(100, 150), hug=(100, 190), bow=(190, 150), stern=(10, 150))
                + GALLEON_HULL + galleon_sail(False) + f"""
 <path id="mast" d="M98 62 L102 30 L94 6 L98 5 L106 30 L102 62 Z" fill="{P['wood']}"/>
 <path id="pennant" d="M96 6 L122 13 L97 21 Z" fill="{P['pennant']}"/>""", grip=(100, 240), size=(200, 240))

# After the lamp snag: mast bent over, sail dented. Optional state for the porch exit and the pond arrival.
GALLEON_BENT = small("galleon_bent", sockets(mast_tip=(150, 44), deck=(100, 150), hug=(100, 190), bow=(190, 150),
                                             stern=(10, 150))
                     + GALLEON_HULL + galleon_sail(True) + f"""
 <path id="mast" d="M98 62 L102 38.5 L128 30 L151 42 L149 46 L128 34 L106 41.5 L102 62 Z" fill="{P['wood']}"/>
 <path id="pennant" d="M150 44 L156 66 L141 60 Z" fill="{P['pennant']}"/>""", grip=(100, 240), size=(200, 240))

GALLEON_SOGGY = small("galleon_soggy", sockets(mast_tip=(132, 156), deck=(100, 186), hug=(100, 214), bow=(172, 228),
                                               stern=(28, 228)) + f"""
 <path id="lump" d="M30 240 C20 200 60 180 100 186 C150 180 182 206 170 240 Z" fill="{P['soggy']}"/>
 <path id="fold" d="M60 196 C80 206 120 204 150 198 C140 214 90 220 60 196 Z" fill="{P['soggy_shade']}"/>
 <ellipse id="smudge_a" cx="74" cy="222" rx="22" ry="4" fill="{P['soggy_stain']}"/>
 <ellipse id="smudge_b" cx="132" cy="226" rx="16" ry="3" fill="{P['soggy_stain']}"/>
 <path id="mast" d="M118 192 L132 156" fill="none" stroke="{P['wood']}" stroke-width="4" stroke-linecap="round"/>
 <ellipse id="pennant" cx="134" cy="158" rx="6" ry="4" fill="{P['pennant']}"/>
 <path id="drip_a" d="M28 212 C30 218 30 222 28 224 C26 222 26 218 28 212 Z" fill="{P['drip']}"/>
 <path id="drip_b" d="M174 216 C176 222 176 226 174 228 C172 226 172 222 174 216 Z" fill="{P['drip']}"/>
 <path id="drip_c" d="M100 228 C102 234 102 237 100 239 C98 237 98 234 100 228 Z" fill="{P['drip']}"/>""",
                      grip=(100, 240), size=(200, 240))

# ---------------------------------------------------------------- porch pieces
# The door is left (Milo bursts in), the garden opening and steps are right (they exit right and enter the pond
# from the left), the lamp stands by the steps so the galleon's mast can snag it on the way out.


def porch_back(evening):
    sky, hill, wall, clap, glass, shadow = (("#f2b48a", "#8fae7a", "#d9b585", "#c49e70", "#ffd98a", "#b6915f")
                                            if evening else
                                            ("#cfe6ef", "#a9cf8c", "#e7c9a0", "#d2b080", "#bfe1ee", "#c9a676"))
    name = "porch_evening" if evening else "porch"
    glow = (f'<circle id="lamp_glow" cx="720" cy="225" r="44" fill="#ffe9a8" fill-opacity="0.35"/>'
            f'<rect id="window_glow" x="460" y="120" width="204" height="164" fill="#ffd98a" fill-opacity="0.3"/>'
            if evening else "")
    return svg(960, 540, f"""<g id="{name}">{pin(f"pivot_{name}", 0, 0)}
 <rect id="wall" x="0" y="54" width="960" height="386" fill="{wall}"/>
 {lines("clap", range(88, 440, 34), 0, 760, clap)}
 <rect id="opening_sky" x="760" y="54" width="200" height="386" fill="{sky}"/>
 <path id="opening_hill" d="M760 300 C820 280 900 290 960 300 L960 440 L760 440 Z" fill="{hill}"/>
 <path id="opening_pond" d="M800 380 C850 372 920 372 960 378 L960 400 C910 404 850 402 800 396 Z" fill="{P['water']}"/>
 <rect id="eave" x="0" y="0" width="960" height="40" fill="{P['wood_dark']}"/>
 <rect id="eave_shadow" x="0" y="40" width="960" height="14" fill="{shadow}"/>
 {glow}
 <rect id="window_frame" x="470" y="130" width="184" height="144" fill="{P['wood_dark']}"/>
 <rect id="window_glass" x="482" y="142" width="160" height="120" fill="{glass}"/>
 <path id="glint" d="M496 252 L540 152 L558 152 L514 252 Z" fill="#e6f5fa" fill-opacity="{0.5 if evening else 1}"/>
 <rect id="mullion_v" x="558" y="142" width="8" height="120" fill="{P['wood_dark']}"/>
 <rect id="mullion_h" x="482" y="198" width="160" height="8" fill="{P['wood_dark']}"/>
 <rect id="sill" x="462" y="272" width="200" height="10" fill="#8f5a35"/>
 <rect id="door" x="230" y="150" width="120" height="290" fill="{P['door']}"/>
 <rect id="door_panel_a" x="246" y="170" width="88" height="104" fill="{P['door_panel']}"/>
 <rect id="door_panel_b" x="246" y="294" width="88" height="126" fill="{P['door_panel']}"/>
 <circle id="knob" cx="334" cy="306" r="6" fill="#e0b54a"/>
 <rect id="floor" x="0" y="440" width="960" height="100" fill="#b07a48"/>
 <rect id="floor_lip" x="0" y="440" width="960" height="6" fill="#c89462"/>
 {lines("board", (464, 490, 518), 0, 960, "#8a5a32")}
</g>""")


STEPS = svg(200, 110, f"""<g id="steps">{pin("pivot_steps", 100, 110)}{pin("socket_top", 100, 0)}
 <rect id="tread_top" x="20" y="0" width="160" height="14" fill="#c08552"/>
 <rect id="riser_top" x="20" y="14" width="160" height="22" fill="#8f5a35"/>
 <rect id="tread_mid" x="10" y="36" width="180" height="14" fill="#c08552"/>
 <rect id="riser_mid" x="10" y="50" width="180" height="22" fill="#8f5a35"/>
 <rect id="tread_low" x="0" y="72" width="200" height="14" fill="#c08552"/>
 <rect id="riser_low" x="0" y="86" width="200" height="24" fill="#8f5a35"/>
</g>""")

STOOL = svg(50, 44, f"""<g id="stool">{pin("pivot_stool", 25, 44)}{pin("socket_seat", 25, 2)}
 <rect id="leg_l" x="6" y="8" width="6" height="36" fill="#8f5a35"/>
 <rect id="leg_r" x="38" y="8" width="6" height="36" fill="#8f5a35"/>
 <rect id="rung" x="10" y="28" width="30" height="4" fill="#8f5a35"/>
 <rect id="seat" x="0" y="0" width="50" height="9" rx="3" fill="{P['wood_light']}"/>
</g>""")

PLANTER = svg(70, 110, f"""<g id="planter">{pin("pivot_planter", 35, 110)}
 <ellipse id="leaf_a" cx="22" cy="40" rx="14" ry="22" fill="#5e9550"/>
 <ellipse id="leaf_b" cx="48" cy="38" rx="14" ry="24" fill="#6fa35a"/>
 <ellipse id="leaf_c" cx="35" cy="30" rx="12" ry="26" fill="#79ad66"/>
 <circle id="bloom_a" cx="22" cy="18" r="7" fill="#f2a0c0"/>
 <circle id="bloom_b" cx="48" cy="14" r="7" fill="#ffd45a"/>
 <circle id="bloom_c" cx="34" cy="6" r="6" fill="#f2a0c0"/>
 <path id="pot" d="M8 60 L62 60 L54 110 L16 110 Z" fill="#c4673f"/>
 <rect id="rim" x="4" y="54" width="62" height="10" rx="2" fill="#d77c52"/>
</g>""")

POST = svg(60, 540, f"""<g id="post">{pin("pivot_post", 30, 540)}
 <rect id="shaft" x="14" y="0" width="32" height="540" fill="#f0e6d2"/>
 <rect id="shadow" x="38" y="0" width="8" height="540" fill="#d9cdb5"/>
 <rect id="base" x="8" y="500" width="44" height="40" fill="#e2d6be"/>
 <rect id="cap" x="8" y="0" width="44" height="12" fill="#e2d6be"/>
</g>""")

# ---------------------------------------------------------------- pond pieces
# Three layers. `pond` (z -20): sky, far trees, open water. `surface` (z -18.5): far ripples and the `water` and
# `reeds` sockets, so a prop owned there paints under everything nearer. `water_front` (z -2): the front lip, the
# near bank and a reed clump, all opaque in the water colour where they cover water. Anything painted below z -2
# disappears under the lip once it is lower than y 436. Actors (z 0-9) paint over the lip and the bank.
LIP_Y = 436
BANK_TOP = "C260 466 700 466 960 452"  # near bank top edge from (0, 452); about y 463 between x 400 and 580

POND_BACK = svg(960, 540, f"""<g id="pond">{pin("pivot_pond", 0, 0)}
 <rect id="sky" x="0" y="0" width="960" height="300" fill="#d7ecf3"/>
 <circle id="cloud_a" cx="640" cy="80" r="26" fill="#ffffff" fill-opacity="0.9"/>
 <circle id="cloud_b" cx="676" cy="70" r="34" fill="#ffffff" fill-opacity="0.9"/>
 <circle id="cloud_c" cx="714" cy="84" r="22" fill="#ffffff" fill-opacity="0.9"/>
 {"".join(f'<circle id="far_tree_{i}" cx="{40 + 80 * i}" cy="{250 - 10 * (i % 3)}" r="46" '
          f'fill="{("#5e9550", "#6fa35a", "#79ad66")[i % 3]}"/>' for i in range(12))}
 <path id="far_bank" d="M0 280 C200 262 420 290 600 276 C760 264 880 272 960 280 L960 320 L0 320 Z" fill="#8fbf72"/>
 <rect id="water" x="0" y="300" width="960" height="180" fill="{P['water']}"/>
 <ellipse id="deep" cx="480" cy="362" rx="360" ry="40" fill="{P['water_deep']}"/>
</g>
<g id="surface">{pin("pivot_surface", 0, 0)}{sockets(water=(450, LIP_Y + 4), reeds=(800, LIP_Y + 4))}
 <path id="far_reed_a" d="M150 316 L156 276 L160 316 Z" fill="#5e9550"/>
 <path id="far_reed_b" d="M162 318 L172 282 L172 318 Z" fill="#4f8a44"/>
 <path id="far_reed_c" d="M210 316 L216 286 L222 316 Z" fill="#5e9550"/>
 <ellipse id="glint_a" cx="300" cy="330" rx="70" ry="4" fill="#a9d3e2"/>
 <ellipse id="glint_b" cx="620" cy="346" rx="50" ry="3" fill="#a9d3e2"/>
 <ellipse id="glint_c" cx="520" cy="412" rx="22" ry="2" fill="#a9d3e2"/>
</g>
<g id="water_front">{pin("pivot_water_front", 0, 0)}{sockets(bank=(452, 470))}
 <path id="lip" d="M0 {LIP_Y} L960 {LIP_Y} L960 452 C700 466 260 466 0 452 Z" fill="{P['water']}"/>
 <path id="near_bank" d="M0 452 {BANK_TOP} L960 540 L0 540 Z" fill="{P['bank']}"/>
 <path id="bank_edge" d="M0 452 {BANK_TOP}" fill="none" stroke="{P['bank_edge']}" stroke-width="4"/>
 {"".join(f'<path id="reed_{i}" d="M{x} 446 L{x + 5} {top} L{x + 10} 446 Z" fill="{c}"/>'
          for i, (x, top, c) in enumerate([(778, 392, "#4f8a44"), (792, 376, "#5e9550"), (808, 386, "#4f8a44"),
                                            (824, 370, "#5e9550"), (838, 396, "#4f8a44")]))}
 <ellipse id="reed_cattail" cx="827" cy="378" rx="3.5" ry="9" fill="{P['wood_dark']}"/>
</g>""")

LILY = svg(960, 540, f"""<g id="lily">{pin("pivot_lily", 0, 0)}
 <ellipse id="pad_a" cx="790" cy="342" rx="28" ry="8" fill="#4f8a44"/>
 <path id="notch_a" d="M790 342 L820 338 L820 346 Z" fill="{P['water']}"/>
 <ellipse id="pad_b" cx="856" cy="364" rx="22" ry="7" fill="#5e9550"/>
 <path id="notch_b" d="M856 364 L880 361 L880 367 Z" fill="{P['water']}"/>
 <ellipse id="pad_c" cx="150" cy="356" rx="18" ry="5.5" fill="#5e9550"/>
 <circle id="bud_a" cx="852" cy="358" r="4" fill="#f2a0c0"/>
 <circle id="bud_b" cx="860" cy="357" r="4" fill="#f2a0c0"/>
 <circle id="bud_heart" cx="856" cy="356" r="2.5" fill="#ffd45a"/>
</g>""")

# The flat launching stone Milo stands on. Top socket at foot height.
STONE = svg(120, 24, f"""<g id="stone">{pin("pivot_stone", 60, 24)}{pin("socket_top", 60, 6)}
 <path id="slab" d="M4 24 C0 14 10 6 30 5 L90 5 C110 6 120 14 116 24 Z" fill="#9aa3a6"/>
 <path id="slab_light" d="M18 10 C30 7 90 7 102 10 C90 9 30 9 18 10 Z" fill="#b8c0c2"/>
 <ellipse id="moss" cx="96" cy="19" rx="14" ry="4" fill="{P['bank_edge']}"/>
</g>""")

REEDS = svg(960, 160, f"""<g id="reeds">{pin("pivot_reeds", 0, 160)}
 {"".join(f'<path id="blade_{i}" d="M{x} 160 L{x + 8} {top} L{x + 14} 160 Z" fill="{c}"/>'
          for i, (x, top, c) in enumerate([(0, 20, "#4f8a44"), (18, 4, "#5e9550"), (40, 30, "#4f8a44"),
                                            (64, 12, "#5e9550"), (90, 44, "#4f8a44"), (118, 60, "#5e9550")]))}
 <path id="cattail_stem" d="M30 160 L36 10" fill="none" stroke="#4f8a44" stroke-width="3"/>
 <ellipse id="cattail" cx="36" cy="24" rx="6" ry="16" fill="{P['wood_dark']}"/>
</g>
<g id="right">{pin("pivot_right", 900, 160)}
 {"".join(f'<path id="rblade_{i}" d="M{x} 160 L{x + 8} {top} L{x + 14} 160 Z" fill="{c}"/>'
          for i, (x, top, c) in enumerate([(840, 54, "#5e9550"), (866, 24, "#4f8a44"), (890, 6, "#5e9550"),
                                            (916, 30, "#4f8a44"), (940, 16, "#5e9550")]))}
</g>""")

# ---------------------------------------------------------------- model sheet board
SLOTS = [(130, 470), (360, 470), (590, 470), (700, 215), (790, 215), (880, 215), (760, 470), (880, 470)]
BOARD = svg(960, 540, f"""<g id="board">{pin("pivot_board", 0, 0)}
 {sockets(**{f"slot_{i + 1}": xy for i, xy in enumerate(SLOTS)})}
 <rect id="paper_bg" x="0" y="0" width="960" height="470" fill="#f4f1ea"/>
 <rect id="floor" x="0" y="470" width="960" height="70" fill="#e8e2d4"/>
 <path id="ruler" d="M14 470 L14 220" fill="none" stroke="#9aa3a6" stroke-width="2"/>
 {lines("tick", range(470, 210, -50), 8, 20, "#9aa3a6")}
 <rect id="shelf" x="650" y="215" width="290" height="8" fill="#cfcac0"/>
</g>""")

KIT = "Original art, examples/biscuit/kit_art.py"  # reused 1.4C pieces keep their exact note, so identical bytes
# ref: (svg, z overrides, note, note suffix)
PIECES = {
    "sets/paper_porch_back@1": (porch_back(False), None, "Porch backdrop, morning: door left, window, garden "
                                                         "opening right", NOTE),
    "sets/paper_porch_evening_back@1": (porch_back(True), None, "Porch backdrop, evening: dusk sky, lit window, "
                                                                "lamp glow", NOTE),
    "sets/paper_steps@1": (STEPS, None, "Porch steps down to the garden", NOTE),
    "sets/paper_stool@1": (STOOL, None, "Juniper's stool with a seat socket", NOTE),
    "sets/paper_planter@1": (PLANTER, None, "Flower planter", NOTE),
    "sets/paper_post@1": (POST, None, "Foreground porch post", NOTE),
    "sets/table@1": (kit_art.TABLE, None, "Cafe table with a top socket for props", ". " + KIT),
    "sets/lamp@1": (kit_art.LAMP, None, "Lamp post with a hook socket", ". " + KIT),
    "sets/paper_pond_back@1": (POND_BACK, {"surface": 1.5, "water_front": 18},
                               "Pond: open water, `surface` sockets water and reeds, front lip and near bank", NOTE),
    "sets/paper_lily@1": (LILY, None, "Lily pads, clear of the launch line", NOTE),
    "sets/paper_stone@1": (STONE, None, "Flat launching stone, top socket at foot height", NOTE),
    "sets/paper_reeds@1": (REEDS, {"right": 0.5}, "Foreground reeds in two clumps", NOTE),
    "sets/paper_board@1": (BOARD, None, "Neutral model-sheet board, 50-unit ruler, eight prop slots", NOTE),
    "props/paper_boat@1": (PAPER_BOAT, None, "Juniper's treasured white paper boat, teal star on the sail", NOTE),
    "props/paper_boat_damp@1": (PAPER_BOAT_DAMP, None, "paper_boat after the pond: tide mark, slight sag", NOTE),
    "props/galleon@1": (GALLEON, None, "Milo's huge newspaper galleon, crooked mast, red pennant", NOTE),
    "props/galleon_bent@1": (GALLEON_BENT, None, "galleon after the lamp snag: mast bent, sail dented", NOTE),
    "props/galleon_soggy@1": (GALLEON_SOGGY, None, "galleon after sinking: a dripping folded lump", NOTE),
    "props/small_boat@1": (SMALL_BOAT, None, "Milo's lopsided newspaper boat, Juniper's name scribbled", NOTE),
    "props/small_boat_tipped@1": (SMALL_BOAT_TIPPED, None, "small_boat lying on its side", NOTE),
}

# Actors are z 0-9: backdrops -20, furniture -9..-1, foreground 20+. Socket names: ID_SOCKET, then RENAME.
PORCH = [("table", "sets/table@1", [476, 470], -4),      # table_top (476, 408), as in 1.4C porch_scene@1
         ("stool", "sets/paper_stool@1", [566, 470], -5),
         ("planter", "sets/paper_planter@1", [150, 446], -7),
         ("lamp", "sets/lamp@1", [720, 446], -8),
         ("steps", "sets/paper_steps@1", [860, 540], -6),
         ("post", "sets/paper_post@1", [36, 540], 20)]
LAYOUTS = {
    "sets/paper_porch@1": [("porch", "sets/paper_porch_back@1", [0, 0], -20), *PORCH],
    "sets/paper_porch_evening@1": [("porch", "sets/paper_porch_evening_back@1", [0, 0], -20), *PORCH],
    "sets/paper_pond@1": [("pond", "sets/paper_pond_back@1", [0, 0], -20),
                          ("lily", "sets/paper_lily@1", [0, 0], -19),
                          ("stone", "sets/paper_stone@1", [400, 488], -1.5),  # above the bank (-2), below actors
                          ("reeds", "sets/paper_reeds@1", [0, 540], 20)],
    "sets/paper_board_scene@1": [("board", "sets/paper_board@1", [0, 0], -20)],
}
RENAME = {"pond_water": "water", "pond_bank": "bank", "pond_reeds": "reeds"}  # the story contract's bare names

# ---------------------------------------------------------------- cast
# Extra sockets in the owning part's local units. Facing: Milo +1 (right), Juniper -1 (left), as listener_art.
EXTRA_SOCKETS = {"milo": {"chest": ("body", [20, -40]), "paw_r": ("fore_r", [0, 22])},
                 "juniper": {"chest": ("body", [-18, -38]), "paw_r": ("fore_r", [0, 26])}}


def adapted(actor):
    """Listener rig plus a two-paw hug socket and an off-hand socket. Nothing else changes."""
    item = listener_art.listener(actor)
    for key, (part, at) in EXTRA_SOCKETS[actor].items():
        item["sockets"][key] = dict(part=part, at=at)
    item["rights"]["note"] += (f" Paper Boat variant cast/{actor}_pb@1: adds sockets chest (two-paw hug) and "
                               "paw_r. Built by examples/paper_boat/art/build.py.")
    return cartoon.figure(item, actor)


def build_library(root):
    root.mkdir(parents=True, exist_ok=False)
    (root / "library.json").write_text(json.dumps(LIBRARY, indent=1) + "\n")
    for actor, spec in MANIFEST["cast"].items():
        cartoon_kit.write(root, spec["contract_ref"], listener_art.listener(actor))
        cartoon_kit.write(root, spec["ref"], adapted(actor))
    for ref, (source, z, note, suffix) in PIECES.items():
        cartoon_kit.write(root, ref, cartoon_kit.piece(source.encode(), ref, dict(RIGHTS, note=note + suffix), z))
    for ref, pieces in LAYOUTS.items():
        spec = dict(ref=ref, pieces=[dict(id=i, ref=r, at=at, z=z) for i, r, at, z in pieces])
        ref, item = cartoon_kit.layout(root, spec)
        for old, new in RENAME.items():
            if old in item["sockets"]:
                item["sockets"][new] = item["sockets"].pop(old)
        cartoon_kit.write(root, ref, cartoon.figure(item, ref))


# ---------------------------------------------------------------- source projects (sheets and staging)


def project(root, title, refs, props, actions):
    p = dict(cartoon=1, title=title, description="Aether 1.5B The Paper Boat art source, not a film shot",
             fps=24, sample_rate=48000, duration_s=1, time_unit="source_frame",
             canvas=dict(width=960, height=540, background="#f4f1ea"),
             refs=refs, props=props, cues={}, camera=[dict(at=0, center=[480, 270], zoom=1.0)], actions=actions,
             attachments=[], dialogue=[], sounds=[])
    p["library"] = cartoon.resolve(root, p, pinned=False)[1].lock()
    return p


def stand(actor, x, y):
    return dict(actor=actor, at=0, pose="stand", joints={"root": {"x": x, "y": y}})


def sheet_cast(root):
    """Both actors in all three views on one floor line, for silhouette, height and turnaround review."""
    refs, actions = {"room": "sets/paper_board_scene@1"}, []
    for actor, x0, spacing in (("milo", 122, 151), ("juniper", 515, 159)):
        for i, view in enumerate(listener_art.VIEWS):
            inst = f"{actor}_{view}"
            refs[inst] = MANIFEST["cast"][actor]["ref"]
            actions.append(stand(inst, x0 + spacing * i, 470))
            actions.append(dict(actor=inst, at=1, drawings=listener_art.bundle(view)))  # after stand's drawing keys
    return project(root, "The Paper Boat · model sheet · cast", refs, {}, actions)


def sheet_props(root):
    """Every boat state on the board, Milo for scale beside the galleons."""
    props = MANIFEST["props"]
    refs = {"room": "sets/paper_board_scene@1", "milo": MANIFEST["cast"]["milo"]["ref"]}
    refs.update({k: v["ref"] for k, v in props.items()})
    owners = {k: f"room.board_{v['sheet_slot']}" for k, v in props.items()}
    return project(root, "The Paper Boat · model sheet · props", refs, owners, [stand("milo", 880, 470)])


def staging(root, name):
    s = MANIFEST["sets"][name]
    refs = {"room": s["ref"], **{a: MANIFEST["cast"][a]["ref"] for a in MANIFEST["cast"]},
            "boat": MANIFEST["props"][s["boat"]]["ref"]}
    actions = [stand(a, *s["marks"][mark]) for a, mark in s["default_marks"].items()]
    return project(root, f"The Paper Boat · staging · {name}", refs, {"boat": s["boat_socket"]}, actions)


# ---------------------------------------------------------------- manifest check (the one runnable check)


def check(report):
    """manifest.json must match what was built. Raises AssertionError on the first mismatch."""
    items, (w, h) = report["items"], MANIFEST["stage"]["canvas"]
    for actor, spec in MANIFEST["cast"].items():
        for ref in (spec["ref"], spec["contract_ref"]):
            assert ref in items, ref
        missing = set(spec["sockets"]) - set(items[spec["ref"]]["sockets"])
        assert not missing, f"cast {actor}: sockets {missing} not built"
    for name, s in MANIFEST["sets"].items():
        built = items[s["ref"]]["sockets"]
        for key, xy in s["sockets"].items():
            assert key in built, f"set {name}: socket {key} not built"
            assert all(abs(a - b) <= 0.5 for a, b in zip(built[key], xy)), f"set {name}: {key} is at {built[key]}"
        assert s["boat"] in MANIFEST["props"] and s["boat_socket"].split(".", 1)[1] in built, name
        assert set(s["default_marks"].values()) <= set(s["marks"]), f"set {name}: default mark missing"
        for mark, (x, y) in s["marks"].items():
            assert 0 <= x <= w and 0 <= y <= h, f"set {name}: mark {mark} off stage"
    for key, spec in MANIFEST["props"].items():
        item = items[spec["ref"]]
        assert set(spec["sockets"]) <= set(item["sockets"]), key
        (x0, y0, x1, y1), = item["bounds"].values()
        # Grip rule: the hull base sits on the grip. Stroke caps may poke out by their half width.
        assert abs(y1) <= 1 and x0 < 0 < x1, f"{key}: bounds {item['bounds']} do not rest on the grip"
        assert abs(x1 - x0 - spec["width_units"]) <= 2, f"{key}: width {x1 - x0}, manifest {spec['width_units']}"
        assert abs(-y0 - spec["height_units"]) <= 2, f"{key}: height {-y0}, manifest {spec['height_units']}"
    assert cartoon_kit.max_zoom(MANIFEST["stage"]["output"][0], w) >= MANIFEST["stage"]["max_zoom"]


def write(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    root = folder / "library"
    build_library(root)
    report = {"kit_anchors": 1, "items": {}}
    refs = [r for v in MANIFEST["cast"].values() for r in (v["contract_ref"], v["ref"])] + [*PIECES, *LAYOUTS]
    for ref in refs:
        report["items"][ref] = cartoon_kit.anchors(cartoon.parse((root / cartoon.item_path(ref)[1]).read_bytes(), ref))
    (folder / "anchors.json").write_text(json.dumps(report, indent=1) + "\n")
    check(report)
    (folder / "sheet_cast.json").write_text(json.dumps(sheet_cast(root), indent=1) + "\n")
    (folder / "sheet_props.json").write_text(json.dumps(sheet_props(root), indent=1) + "\n")
    for name in MANIFEST["sets"]:
        (folder / f"stage_{name}.json").write_text(json.dumps(staging(root, name), indent=1) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 -B examples/paper_boat/art/build.py NEW_FOLDER")
    write(sys.argv[1])
