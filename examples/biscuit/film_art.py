"""Write the original art for "Tea-cake" (1.3F-G) into a cartoon Library, from code, deterministically.

    python3 examples/biscuit/film_art.py LIBRARY

Writes sets/bakery@1, sets/terrace@1, props/teacake_plate@1, props/teacake@1, props/teacake_bite@1,
cast/milo@5 and cast/juniper@4. It refuses to change an existing file whose bytes differ. Edit the shapes here, bump
the version and run again. Every drawing uses only the F0 contract's filled polygons and ellipses (#rrggbb or
#rrggbbaa, straight alpha), so the worker renders it unchanged. All art is original to Aether and CC0-1.0.
"""

import copy
import json
import math
from pathlib import Path
import sys

RIGHTS = {"license": "CC0-1.0", "author": "Aether contributors"}


def rect(x0, y0, x1, y1, fill):
    return {"poly": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "fill": fill}


def ell(cx, cy, rx, ry, fill):
    return {"ellipse": [cx, cy, rx, ry], "fill": fill}


def poly(points, fill):
    return {"poly": [[round(x, 2), round(y, 2)] for x, y in points], "fill": fill}


def arc(cx, cy, r0, r1, a0, a1, fill, n=10):
    """A ring sector from a0 to a1 degrees (0 = right, clockwise on screen), radii r0 < r1."""
    outer = [(cx + r1 * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r1 * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    inner = [(cx + r0 * math.cos(math.radians(a1 - (a1 - a0) * i / n)), cy + r0 * math.sin(math.radians(a1 - (a1 - a0) * i / n))) for i in range(n + 1)]
    return poly(outer + inner, fill)


# ---------------------------------------------------------------- bakery: warm interior, counter in front of Juniper

def loaf(cx, cy, w, h):
    out = [ell(cx, cy + 1, w, h, "#a8652e"), ell(cx, cy, w - 1, h - 1, "#c98a3e"), ell(cx - w * 0.2, cy - h * 0.35, w * 0.55, h * 0.35, "#e3b06a")]
    for k in (-0.45, 0, 0.45):
        x = cx + k * w
        out.append(poly([(x - 3, cy - h * 0.55), (x + 1, cy - h * 0.62), (x + 3, cy + h * 0.1), (x - 1, cy + h * 0.15)], "#a5682a"))
    return out


def bakery_wall():
    d = [rect(0, 0, 960, 470, "#f6e3c4")]
    d += [rect(x, 0, x + 12, 296, "#efd6b2") for x in range(0, 960, 28)]  # wallpaper stripes
    d += [rect(0, 0, 960, 14, "#8f5a35"), rect(0, 14, 960, 18, "#6e4426")]  # cornice
    d += [rect(0, 296, 960, 470, "#c98b5a"), rect(0, 292, 960, 302, "#8f5a35")]  # wainscot and rail
    d += [rect(x + 8, 318, x + 64, 448, "#bb7d4e") for x in range(0, 960, 72)]
    d += [rect(x + 12, 322, x + 60, 444, "#c98b5a") for x in range(0, 960, 72)]
    d.append(rect(0, 458, 960, 470, "#6e4426"))  # skirting
    # street door, left edge: frame, glass, kick plate
    d += [rect(14, 150, 112, 470, "#6e4426"), rect(22, 160, 104, 462, "#8f5a35"), rect(30, 170, 96, 330, "#cfe8ef"),
          poly([(36, 176), (58, 176), (40, 300), (36, 300)], "#e8f6f8"), rect(30, 350, 96, 452, "#7a4a2c"), ell(92, 340, 4, 4, "#e0b54a")]
    # shelving unit with loaves and baskets
    d += [rect(140, 84, 432, 296, "#7a4a2c"), rect(148, 92, 424, 290, "#5a361d")]
    for y in (148, 214, 280):
        d += [rect(144, y, 428, y + 8, "#8f5a35"), rect(144, y + 8, 428, y + 10, "#4a2c18")]
    for i, x in enumerate(range(172, 420, 48)):
        d += loaf(x, 134 - (i % 2) * 3, 20, 11 - (i % 2) * 2)
    for x in (180, 252, 324, 396):
        d += [poly([(x - 26, 176), (x + 26, 176), (x + 21, 212), (x - 21, 212)], "#c79a5b"),
              poly([(x - 26, 184), (x + 26, 184), (x + 25, 188), (x - 25, 188)], "#a97b42"),
              poly([(x - 24, 198), (x + 24, 198), (x + 23, 202), (x - 23, 202)], "#a97b42")]
        d += [ell(x - 9, 172, 11, 8, "#d39a50"), ell(x + 8, 170, 10, 9, "#c98a3e"), ell(x - 2, 166, 5, 3, "#eac08a")]
    for i, x in enumerate(range(166, 420, 36)):  # baguettes leaning, rolls
        d += [poly([(x - 4, 278), (x + 6, 278), (x + 18, 226), (x + 10, 224)], "#c98a3e"),
              poly([(x + 2, 270), (x + 5, 268), (x + 8, 258), (x + 5, 259)], "#e3b06a")] if i % 2 == 0 else \
             [ell(x + 4, 270, 13, 9, "#c27f38"), ell(x + 1, 266, 6, 3, "#e3b06a")]
    # window onto the terrace: sky, hedge, roses, a white table
    d += [rect(462, 62, 648, 236, "#ffffff"), rect(470, 70, 640, 228, "#cfe9f5"), rect(470, 160, 640, 228, "#d8efe0")]
    d += [ell(492, 172, 30, 24, "#6fa35a"), ell(540, 166, 34, 28, "#79ad66"), ell(600, 170, 36, 26, "#6fa35a"),
          ell(636, 176, 20, 22, "#5e9550"), rect(470, 186, 640, 228, "#86b871")]
    d += [ell(x, y, 4, 3.5, c) for x, y, c in ((488, 168, "#e8708a"), (522, 160, "#f4a6b8"), (560, 172, "#e8708a"),
                                                (604, 158, "#f4a6b8"), (626, 176, "#e8708a"), (548, 150, "#e8708a"))]
    d += [ell(572, 206, 22, 3, "#f8f4ec"), rect(570, 206, 574, 224, "#3b4a46")]
    d += [rect(552, 70, 558, 228, "#ffffff"), rect(470, 144, 640, 150, "#ffffff"), rect(456, 236, 654, 246, "#e9dcc6"),
          rect(456, 246, 654, 250, "#b9a98e")]
    d += [poly([(472, 72), (500, 72), (474, 140)], "#ffffff40"), poly([(560, 72), (580, 72), (562, 110)], "#ffffff40")]
    # chalkboard with a drawn muffin and two tea-cakes
    d += [rect(676, 76, 800, 178, "#8f5a35"), rect(682, 82, 794, 172, "#2e3a33")]
    d += [poly([(702, 132), (726, 132), (722, 150), (706, 150)], "#f3efe2c0"), ell(714, 128, 14, 9, "#f3efe2c0"),
          ell(714, 126, 11, 6, "#2e3a33")] + [ell(x, y, 2, 2, "#f3efe2c0") for x, y in ((710, 124), (718, 127), (714, 121))]
    d += [ell(760, 140, 14, 8, "#f3efe2a0"), ell(760, 138, 10, 4, "#2e3a33"), ell(756, 137, 1.5, 1.5, "#f3efe2a0"),
          ell(764, 139, 1.5, 1.5, "#f3efe2a0"), ell(760, 160, 14, 8, "#f3efe2a0"), ell(760, 158, 10, 4, "#2e3a33")]
    d += [rect(696, 98, 780, 101, "#f3efe280"), rect(708, 106, 770, 108, "#f3efe260")]
    # back door to the terrace, right
    d += [rect(826, 150, 930, 470, "#6e4426"), rect(834, 160, 922, 462, "#7a4a2c"), rect(846, 172, 910, 268, "#d8efe0"),
          ell(878, 238, 26, 20, "#79ad66"), ell(866, 244, 3, 3, "#e8708a"), ell(892, 236, 3, 3, "#f4a6b8"),
          rect(876, 172, 880, 268, "#7a4a2c"), rect(846, 218, 910, 222, "#7a4a2c"),
          rect(846, 290, 910, 450, "#6a3f24"), rect(852, 298, 904, 442, "#7a4a2c"), ell(916, 340, 4, 4, "#e0b54a")]
    # pendant lamps with a warm glow
    for x in (300, 724):
        d += [ell(x, 112, 70, 50, "#fff3c41c"), ell(x, 104, 40, 30, "#fff3c428"), rect(x - 1, 18, x + 1, 82, "#3b2a1e"),
              poly([(x - 16, 82), (x + 16, 82), (x + 26, 100), (x - 26, 100)], "#2f6d63"), ell(x, 101, 10, 5, "#fff2b0")]
    d += [rect(0, 470, 960, 540, "#d9b48a")]
    for row, y in enumerate(range(470, 540, 14)):  # floor tiles, offset rows
        d += [rect(x, y, x + 28, y + 14, "#c9a175") for x in range((row % 2) * 28, 960, 56)]
    d.append(rect(0, 470, 960, 473, "#b78e64"))
    return d


def counter():
    # local units: pivot at the counter's top-left front corner, (575, 392) on stage; top at y 0, floor at 78
    d = [rect(-4, 6, 331, 78, "#a8643a")]
    d += [rect(x, 14, x + 66, 64, "#94552f") for x in (8, 88, 168, 248)]
    d += [rect(x + 4, 18, x + 62, 60, "#b06e42") for x in (8, 88, 168, 248)]
    d += [ell(x + 33, 39, 9, 9, "#e9c67a") for x in (8, 88, 168, 248)]
    d += [ell(x + 33, 39, 6, 6, "#b06e42") for x in (8, 88, 168, 248)]
    d += [rect(-4, 70, 331, 78, "#6e4426"), rect(-10, -4, 337, 6, "#e9dcc6"), rect(-10, 4, 337, 8, "#cdbfa8"),
          poly([(-10, -4), (60, -4), (40, 0), (-10, 0)], "#f6efe2")]
    # glass case on the right of the counter, with two jam tarts inside
    d += [rect(196, -46, 326, -4, "#e8f4f2a0"), rect(196, -48, 326, -46, "#cdbfa8"), rect(196, -46, 198, -4, "#cdbfa8"),
          rect(324, -46, 326, -4, "#cdbfa8"), ell(232, -10, 16, 5, "#ffffff"), ell(232, -13, 13, 5, "#d88f4a"),
          ell(232, -14, 7, 3, "#b8283a"), ell(288, -10, 16, 5, "#ffffff"), ell(288, -13, 13, 5, "#d88f4a"),
          ell(288, -14, 7, 3, "#e0a030"), poly([(204, -44), (222, -44), (206, -20)], "#ffffff50")]
    return d


def cake_stand():
    return [ell(0, -1, 12, 3, "#d8d0c4"), poly([(-3, -2), (3, -2), (2, -16), (-2, -16)], "#e4ddd2"),
            ell(0, -17, 22, 4, "#cfc6b8"), ell(0, -18, 21, 3, "#ffffff"), ell(-8, -19, 6, 1, "#ffffffc0")]


def bakery():
    return {"kind": "set",
            "rights": dict(RIGHTS, note="Original bakery interior for 1.3F-G, drawn from code in examples/biscuit/film_art.py: wallpaper and wainscot, "
                           "loaf shelves, a window onto the terrace, a chalkboard, pendant lamps, a street door left and the back door to the terrace "
                           "right. The counter is a separate part at z 4.3 so it hides the lower body of whoever stands behind it."),
            "drawings": {"wall": bakery_wall(), "counter": counter(), "stand": cake_stand()},
            "parts": {"room": {"parent": None, "at": [0, 0], "z": -10, "drawing": "wall"},
                      "counter": {"parent": "room", "at": [575, 392], "z": 4.3, "drawing": "counter"},
                      "stand": {"parent": "counter", "at": [26, -4], "z": 4.35, "drawing": "stand"}},
            "sockets": {"stand": {"part": "stand", "at": [0, -27]}, "plate_spot": {"part": "counter", "at": [76, -13]}}}


# ---------------------------------------------------------------- terrace: garden behind the bakery

def terrace_garden():
    d = [rect(0, 0, 960, 120, "#bfe3f2"), rect(0, 120, 960, 200, "#cfe9f5"), rect(0, 200, 960, 300, "#dff0f2")]
    for cx, cy, s in ((150, 70, 1.0), (430, 46, 0.8), (640, 92, 0.9)):  # clouds
        d += [ell(cx + dx * s, cy + dy * s, rx * s, ry * s, "#ffffffd0") for dx, dy, rx, ry in ((0, 0, 40, 16), (-30, 6, 26, 12), (32, 6, 28, 12), (6, -10, 24, 14))]
    d += [ell(x, y, rx, ry, c) for x, y, rx, ry, c in (  # distant trees
        (60, 250, 90, 70, "#8fbf7a"), (210, 238, 80, 82, "#7fb36c"), (360, 256, 96, 64, "#8fbf7a"),
        (520, 246, 84, 74, "#7fb36c"), (660, 260, 80, 60, "#8fbf7a"))]
    d += [ell(x, y, rx, ry, "#9cc98620") for x, y, rx, ry in ((180, 214, 40, 30), (500, 222, 36, 26))]
    d.append(rect(0, 290, 780, 360, "#8cbf74"))  # lawn beyond the fence
    # bakery back wall, right: warm brick, striped awning, door ajar, lamp
    d += [rect(770, 40, 960, 470, "#e9cfa8")]
    for row, y in enumerate(range(52, 466, 16)):
        d += [rect(x, y, x + 26, y + 3, "#d9b78e") for x in range(770 + (row % 2) * 14, 960, 30)]
    d += [rect(770, 40, 778, 470, "#d1b089")]
    d += [poly([(780 + 24 * i, 150), (804 + 24 * i, 150), (800 + 24 * i, 186), (776 + 24 * i, 186)], c)
          for i, c in enumerate(["#2f8f83", "#f8f1e2"] * 4)]
    d += [rect(774, 144, 966, 152, "#26756b")] + [ell(788 + 24 * i, 186, 12, 5, c) for i, c in enumerate(["#2f8f83", "#f8f1e2"] * 4)]
    d += [rect(824, 226, 924, 470, "#6e4426"), rect(832, 234, 916, 470, "#3a2416"), rect(832, 234, 850, 470, "#7a4a2c"),
          rect(836, 250, 846, 330, "#d8efe0"), ell(904, 318, 18, 12, "#fff3c440")]
    d += [rect(936, 206, 940, 226, "#3b2a1e"), poly([(928, 226), (948, 226), (944, 246), (932, 246)], "#2f6d63"),
          ell(938, 246, 9, 4, "#fff2b0"), ell(938, 250, 30, 24, "#fff3c420")]
    # climbing rose on the wall
    d += [ell(x, y, 12, 9, "#4f8a46") for x, y in ((786, 214), (798, 196), (790, 250), (804, 282), (794, 318))]
    d += [ell(x, y, 4, 3.5, c) for x, y, c in ((790, 210, "#e8708a"), (800, 192, "#f4a6b8"), (786, 252, "#e8708a"), (806, 280, "#f4a6b8"))]
    # white picket fence
    d += [rect(0, 352, 772, 358, "#e3dccb"), rect(0, 392, 772, 398, "#e3dccb")]
    for x in range(6, 770, 26):
        d += [poly([(x, 420), (x, 336), (x + 8, 326), (x + 16, 336), (x + 16, 420)], "#fbf6ec"), rect(x + 12, 336, x + 16, 420, "#e3dccb")]
    # rose bushes along the fence, with roses
    for x, s in ((40, 1.0), (150, 1.2), (300, 0.9), (420, 1.1), (560, 1.0), (700, 1.15)):
        d += [ell(x, 420, 46 * s, 30 * s, "#4f8a46"), ell(x - 18 * s, 404, 26 * s, 22 * s, "#5e9a52"), ell(x + 20 * s, 408, 24 * s, 20 * s, "#6aa55a")]
        for dx, dy, c in ((-24, -6, "#e8708a"), (-4, -22, "#f4a6b8"), (16, -10, "#e8708a"), (30, 2, "#f4a6b8"), (-10, 8, "#d95c78")):
            d += [ell(x + dx * s, 408 + dy * s, 6 * s, 5 * s, c), ell(x + dx * s, 408 + dy * s, 2.2 * s, 2 * s, "#a83a55")]
    d.append(rect(0, 438, 960, 470, "#7fb069"))  # grass edge
    d += [poly([(x, 470), (x + 3, 452), (x + 6, 470)], "#6aa055") for x in range(0, 960, 9)]
    # watering can by the door and a terracotta pot with lavender
    d += [ell(758, 452, 20, 16, "#4f8fa8"), rect(742, 448, 774, 470, "#4f8fa8"), poly([(776, 452), (800, 432), (804, 436), (778, 462)], "#3f7f98"),
          arc(758, 436, 12, 16, 180, 360, "#3f7f98", 8)]
    d += [poly([(700, 438), (740, 438), (734, 470), (706, 470)], "#c2643c"), rect(696, 432, 744, 440, "#a8522e")]
    d += [poly([(x, 432), (x + 3, 400 + (x % 7)), (x + 6, 432)], "#7a6fb0") for x in range(704, 736, 6)]
    # flagstone terrace
    d.append(rect(0, 470, 960, 540, "#9f988a"))
    stones = [(0, 474, 70, 492), (74, 472, 160, 494), (164, 474, 232, 490), (236, 472, 330, 494), (334, 474, 420, 492),
              (424, 472, 512, 494), (516, 474, 600, 490), (604, 472, 690, 494), (694, 474, 790, 492), (794, 472, 880, 494),
              (884, 474, 960, 490), (0, 496, 96, 520), (100, 498, 190, 522), (194, 494, 290, 518), (294, 498, 380, 522),
              (384, 496, 470, 520), (474, 498, 570, 524), (574, 494, 650, 518), (654, 498, 750, 522), (754, 496, 850, 520),
              (854, 498, 960, 522), (0, 524, 120, 540), (124, 526, 240, 540), (244, 522, 350, 540), (354, 526, 470, 540),
              (474, 528, 600, 540), (604, 522, 720, 540), (724, 526, 840, 540), (844, 524, 960, 540)]
    for i, (x0, y0, x1, y1) in enumerate(stones):
        c = ("#c9c2b2", "#bdb6a6", "#d2cbbb")[i % 3]
        d.append(poly([(x0 + 3, y0), (x1 - 2, y0 + 1), (x1, y1 - 2), (x0 + 1, y1)], c))
        d.append(poly([(x0 + 6, y0 + 2), (x0 + (x1 - x0) * 0.6, y0 + 2), (x0 + 6, y0 + 5)], "#ddd7c9"))
    d.append(rect(0, 470, 960, 473, "#8d8678"))
    return d


def garden_table():
    # local: pivot at the tabletop centre, (604, 364) on stage; the floor is 106 below
    return [ell(0, 106, 40, 5, "#00000022"), poly([(-4, 6), (4, 6), (6, 96), (-6, 96)], "#3b4a46"),
            poly([(-30, 104), (-6, 92), (6, 92), (30, 104), (24, 106), (0, 98), (-24, 106)], "#3b4a46"),
            arc(0, 30, 14, 18, 200, 340, "#3b4a46", 8), ell(0, 4, 76, 7, "#c9c2b6"), ell(0, 0, 76, 7, "#f4efe6"),
            ell(-24, -2, 30, 2.5, "#ffffffb0")]


def garden_chair():
    # local: pivot at the seat front, (300, 408): wrought iron, seen side on
    return [rect(-24, 0, 24, 5, "#3b4a46"), poly([(18, 0), (24, 0), (28, -58), (22, -58)], "#3b4a46"),
            arc(25, -48, 8, 12, 90, 270, "#3b4a46", 6), poly([(-22, 5), (-17, 5), (-20, 62), (-25, 62)], "#3b4a46"),
            poly([(17, 5), (22, 5), (25, 62), (20, 62)], "#3b4a46"), ell(0, 66, 30, 4, "#00000020")]


def terrace():
    return {"kind": "set",
            "rights": dict(RIGHTS, note="Original garden terrace behind the bakery for 1.3F-G, drawn from code in examples/biscuit/film_art.py: sky, "
                           "trees and lawn, a picket fence with rose bushes, the bakery's back wall with an awning and the open back door right, a "
                           "watering can and lavender, flagstones, a white bistro table and a wrought-iron chair."),
            "drawings": {"garden": terrace_garden(), "table": garden_table(), "chair": garden_chair()},
            "parts": {"room": {"parent": None, "at": [0, 0], "z": -10, "drawing": "garden"},
                      "chair": {"parent": "room", "at": [286, 408], "z": -6, "drawing": "chair"},
                      "table": {"parent": "room", "at": [604, 364], "z": -5, "drawing": "table"}},
            "sockets": {"plate_spot": {"part": "table", "at": [2, -7]}}}


# ---------------------------------------------------------------- props: tea-cake plate, the loose tea-cake, its bite

def bun(cx, cy, s=1.0, notch=False):
    """A glazed tea-cake with currants. A notched bun has a bite-shaped gap on its left, for its bite piece."""
    if notch:
        body = [(cx - 9 * s, cy + 3 * s), (cx - 6.2 * s, cy + 1.2 * s), (cx - 5.4 * s, cy - 1.6 * s), (cx - 6.6 * s, cy - 4.4 * s),
                (cx - 4 * s, cy - 6.3 * s), (cx + 1 * s, cy - 7.2 * s), (cx + 6 * s, cy - 6.2 * s), (cx + 9 * s, cy - 3 * s),
                (cx + 10 * s, cy + 1 * s), (cx + 9 * s, cy + 4 * s), (cx - 7 * s, cy + 4.5 * s)]
        out = [poly(body, "#b9783a")]
    else:
        out = [ell(cx, cy, 10 * s, 6.5 * s, "#b9783a")]
    out += [ell(cx + 1 * s, cy - 1.6 * s, 7.6 * s, 4 * s, "#d39a52"), ell(cx - 1.5 * s, cy - 3.4 * s, 4 * s, 1.6 * s, "#f0cf8e")]
    out += [ell(cx + dx * s, cy + dy * s, 1.1 * s, 0.9 * s, "#3b2216") for dx, dy in ((4, -1), (-1, 1), (6, 2), (2, -4))]
    return out


def teacake_plate():
    d = [ell(0, 2, 24, 4.5, "#9fb6c8"), ell(0, 0, 24, 4.5, "#ffffff"), ell(0, -0.5, 17, 2.8, "#e9eef2"), ell(0, 0, 24, 4.5, "#2f6db018")]
    d += [arc(0, 0, 21, 23.5, 10, 170, "#2f6db0", 10)]
    d += bun(-9, -6, 0.9) + bun(2, -10, 0.85)
    return {"kind": "prop", "rights": dict(RIGHTS, note="A blue-rimmed plate with two glazed tea-cakes, drawn from code in examples/biscuit/film_art.py."),
            "drawings": {"plate": d}, "parts": {"plate": {"parent": None, "at": [0, 0], "z": 0, "drawing": "plate"}}, "sockets": {}}


def teacake():
    return {"kind": "prop", "rights": dict(RIGHTS, note="The loose glazed tea-cake Milo takes, notched on its left for teacake_bite@1. Drawn from code in examples/biscuit/film_art.py."),
            "drawings": {"bun": bun(10, -7, 1.0, notch=True)}, "parts": {"bun": {"parent": None, "at": [0, 0], "z": 1, "drawing": "bun"}}, "sockets": {}}


def teacake_bite():
    cx, cy = 10, -7
    piece = [(cx - 9.4, cy + 3.2), (cx - 10.4, cy - 0.5), (cx - 9.6, cy - 3.6), (cx - 6.9, cy - 4.8),
             (cx - 6.2, cy - 4.0), (cx - 5.0, cy - 1.6), (cx - 5.8, cy + 1.4), (cx - 8.6, cy + 3.6)]
    return {"kind": "prop", "rights": dict(RIGHTS, note="The bite-sized piece that fills teacake@1's notch until Milo bites it. Drawn from code in examples/biscuit/film_art.py."),
            "drawings": {"bite": [poly(piece, "#b9783a"), ell(cx - 7.6, cy - 1.0, 1.8, 1.6, "#d39a52")]},
            "parts": {"bite": {"parent": None, "at": [0, 0], "z": 2, "drawing": "bite"}}, "sockets": {}}


# ---------------------------------------------------------------- cast: a brow for each actor, otherwise unchanged

def with_brow(rig, at, brow, fill, note):
    r = copy.deepcopy(rig)
    r["drawings"]["brow"] = [poly(brow, fill)]
    r["parts"]["brow"] = {"parent": "head", "at": at, "z": 6.1, "drawing": "brow"}
    r["rights"] = dict(r["rights"], note=r["rights"]["note"] + " " + note)
    return r


def cast(library):
    milo = json.loads((library / "cast/milo/4.json").read_text())
    juniper = json.loads((library / "cast/juniper/3.json").read_text())
    # a soft arched brow over the eye; raise it with y, tilt it with angle
    arch = [(-6.5, 1.2), (-3.5, -1.4), (1, -2.2), (5.5, -1.2), (6.5, 0.6), (2, -0.4), (-3, 0.2), (-6, 2.4)]
    mirrored = [(-x, y) for x, y in arch]
    return (with_brow(milo, [14, -44], arch, "#4a2c18",
                      "Version 5 keeps version 4 and adds a brow part over the eye (z 6.1) for listening, worry and surprise."),
            with_brow(juniper, [-14, -44], mirrored, "#6a2414",
                      "Version 4 keeps version 3 and adds a brow part over the eye (z 6.1) for listening, worry and surprise."))


def main(argv):
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    library = Path(argv[0])
    milo, juniper = cast(library)
    items = {"sets/bakery/1.json": bakery(), "sets/terrace/1.json": terrace(), "props/teacake_plate/1.json": teacake_plate(),
             "props/teacake/1.json": teacake(), "props/teacake_bite/1.json": teacake_bite(),
             "cast/milo/5.json": milo, "cast/juniper/4.json": juniper}
    for rel, item in items.items():
        path = library / rel
        text = json.dumps(item, indent=1) + "\n"
        if path.exists() and path.read_text() != text:
            print(f"refusing to change {path}; bump its version", file=sys.stderr)
            return 2
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
