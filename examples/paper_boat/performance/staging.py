"""Staging geometry of a baked Paper Boat shot, from keys alone (no rendering).

Shape-exact point sampling of the evaluated draw list: how much of a face is hidden or shared with the other actor,
and how much of a prop is inside the camera view. Used by test_performance.py.
"""

import math

from director import cartoon, cartoon_camera

ACTORS = ("milo", "juniper")
FACE = ("head", "eyes", "mouth", "brow", "cheek")
HEAD = FACE + ("ear_l", "ear_r", "scarf")


def inside(pic, layer, x, y):
    if layer["drawing"] is None:
        return False
    a, b, c, d, e, f = layer["world"]
    det = a * d - b * c
    u, v = ((x - e) * d - (y - f) * c) / det, ((y - f) * a - (x - e) * b) / det
    for s in pic["drawings"][layer["drawing"]]["shapes"]:
        if "ellipse" in s:
            ex, ey, rx, ry = s["ellipse"]
            if ((u - ex) / rx) ** 2 + ((v - ey) / ry) ** 2 <= 1:
                return True
        else:
            pts, hit = s["poly"], False
            for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
                if (y1 > v) != (y2 > v) and u < x1 + (v - y1) * (x2 - x1) / (y2 - y1):
                    hit = not hit
            if hit:
                return True
    return False


class Shot:
    def __init__(self, pic, canvas):
        self.pic, self.canvas, self.subj = pic, canvas, cartoon_camera.Subjects(pic)

    def state(self, f):
        return self.subj.state(f)

    def points(self, f, layers, n=16):
        """Grid points over the layers' box that fall inside one of them, with the index of the topmost one."""
        st = self.state(f)
        order = {l["id"]: i for i, l in enumerate(st["layers"])}
        mine = [l for l in st["layers"] if l["id"] in layers]
        box = self.subj.box([l["id"] for l in mine], set(), False, f)
        out = []
        if box:
            for i in range(n):
                for j in range(n):
                    x, y = box[0] + (box[2] - box[0]) * (i + .5) / n, box[1] + (box[3] - box[1]) * (j + .5) / n
                    top = max((order[l["id"]] for l in mine if inside(self.pic, l, x, y)), default=None)
                    if top is not None:
                        out.append((x, y, top))
        return out

    def view(self, f):
        cam = self.state(f)["camera"]
        return cartoon_camera.view(cam["center"], cam["zoom"], self.canvas)

    def ids(self, f, iid, parts=None):
        return {l["id"] for l in self.state(f)["layers"]
                if l["id"].split("/")[0] == iid and (parts is None or l["id"].split("/")[1] in parts)}

    def face_hidden(self, f, actor):
        """Share of the actor's face covered by anything drawn over it that is not the actor's own body."""
        st = self.state(f)
        pts = self.points(f, self.ids(f, actor, FACE))
        if not pts:
            return 0.0
        hid = 0
        for x, y, top in pts:
            hid += any(l["id"].split("/")[0] != actor and inside(self.pic, l, x, y) for l in st["layers"][top + 1:])
        return hid / len(pts)

    def faces_meet(self, f, a, b):
        """Share of a's face where the two heads interpenetrate: at that point the layers of a's and b's heads
        interleave in draw order (one head's parts both over and under the other's). A head wholly in front of the
        other is plain occlusion, which face_hidden measures."""
        st = self.state(f)
        heads = self.ids(f, a, HEAD) | self.ids(f, b, HEAD)
        stack = [l for l in st["layers"] if l["id"] in heads]
        pts = self.points(f, self.ids(f, a, FACE))
        hits = 0
        for x, y, _ in pts:
            owners = [l["id"].split("/")[0] for l in stack if inside(self.pic, l, x, y)]
            runs = [o for i, o in enumerate(owners) if not i or owners[i - 1] != o]
            hits += len(runs) > 2
        return hits / len(pts) if pts else 0.0

    def in_view(self, f, iid, parts=None, view=None):
        """Share of the instance's uncovered points (drawn, not under a later layer) inside the view; None when
        nothing of it is uncovered. Between 0 and 1, the frame edge cuts what the audience would see of it."""
        x0, y0, x1, y1 = view or self.view(f)
        layers = self.state(f)["layers"]
        pts = [(x, y) for x, y, top in self.points(f, self.ids(f, iid, parts), n=12)
               if not any(inside(self.pic, l, x, y) for l in layers[top + 1:] if l["id"].split("/")[0] != iid)]
        return sum(x0 <= x <= x1 and y0 <= y <= y1 for x, y in pts) / len(pts) if pts else None

    def gap(self, f, iid, socket):
        """Distance from a socket (a holding paw) to the nearest drawn point of the instance; 0 means touching."""
        at = cartoon.socket_world(self.pic, socket, f)[4:]
        return min((math.dist(at, (x, y)) for x, y, _ in self.points(f, self.ids(f, iid), n=32)), default=math.inf)

    def covered(self, f, iid, parts, by=None):
        """Share of the parts' points drawn under some later layer (of instance `by` only, if given) that is not one
        of `parts` itself or the other actor's grab: how hidden a clasp or a hold is."""
        st = self.state(f)
        mine = self.ids(f, iid, parts)
        pts = self.points(f, mine)
        hit = sum(any(l["id"] not in mine and (by is None or l["id"].split("/")[0] == by) and inside(self.pic, l, x, y)
                      for l in st["layers"][top + 1:]) for x, y, top in pts)
        return hit / len(pts) if pts else 1.0
