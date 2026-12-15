"""Offline layered SVG to F0 Library figure. See cartoon_art.md. Never used by a worker."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from . import cartoon

HELPER = Path(__file__).resolve().parents[1] / "build/svg-art/debug/aether-svg-art"
NS = "{http://www.w3.org/2000/svg}"
ATTRS = {
    "svg": {"width", "height", "viewBox", "version"},
    "g": set(),
    "path": {"d"},
    "rect": {"x", "y", "width", "height", "rx", "ry"},
    "circle": {"cx", "cy", "r", "display"},
    "ellipse": {"cx", "cy", "rx", "ry"},
    "line": {"x1", "y1", "x2", "y2"},
}
PAINT = {"fill", "stroke", "fill-opacity", "stroke-opacity", "stroke-linejoin", "stroke-linecap", "stroke-width"}
NUM = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def number(s):
    if not NUM.fullmatch(s) or not abs(float(s)) <= 1e6:
        raise ValueError(f"invalid or oversized number {s!r}")
    return float(s)


def preflight(data):
    """Recover layer membership before usvg folds groups. Only explicit anchor circles can be hidden."""
    if len(data) > 1 << 20 or b"\0" in data:
        raise ValueError("expected UTF-8 SVG up to 1 MiB")
    text = data.decode("utf-8-sig")
    if re.search(r"<!DOCTYPE|<!ENTITY|<\?", re.sub(r"^<\?xml\s[^?]*\?>", "", text), re.I):
        raise ValueError("DTD, entities and processing instructions are refused")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ValueError(str(e)) from None
    if root.tag != NS + "svg" or not len(root):
        raise ValueError("expected SVG with named groups")
    seen, layers = set(), {}

    def visit(el, depth, layer):
        tag = el.tag.removeprefix(NS)
        if depth > 32 or len(seen) > 4096 or not el.tag.startswith(NS) or tag not in ATTRS:
            raise ValueError(f"unsupported element or complexity: {tag}")
        if depth == 1 and tag != "g" or depth and tag == "svg" or len(el) and tag not in ("svg", "g"):
            raise ValueError("expected top-level groups containing shapes")
        if (el.text or "").strip() or (el.tail or "").strip():
            raise ValueError("unexpected text")
        key = el.get("id")
        if depth == 1:
            layer = cartoon.name(key)
            layers[layer] = []
        if key is not None:
            if cartoon.name(key) in seen:
                raise ValueError(f"duplicate id {key}")
            seen.add(key)
        for attr, value in el.attrib.items():
            if attr == "id":
                continue
            if attr not in ATTRS[tag] and attr not in PAINT and not (depth and attr == "transform"):
                raise ValueError(f"{key}: unsupported attribute {attr}")
            if attr in ("fill", "stroke"):
                if not re.fullmatch(r"none|#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?", value):
                    raise ValueError(f"{key}: expected solid hex paint or none")
            elif attr == "stroke-linecap":
                if value not in ("round", "butt", "square"):
                    raise ValueError("unsupported line cap")
            elif attr == "stroke-linejoin":
                if value not in ("round", "bevel", "miter"):
                    raise ValueError("unsupported line join")
            elif attr == "viewBox":
                box = [number(n) for n in re.split(r"[,\s]+", value.strip())]
                if len(box) != 4 or min(box[2:]) <= 0:
                    raise ValueError("invalid viewBox")
            elif attr not in ("transform", "d", "display", "version"):
                n = number(value)
                if attr.endswith("opacity") and not 0 <= n <= 1:
                    raise ValueError("opacity out of range")
                if attr in ("width", "height", "r", "rx", "ry", "stroke-width") and n <= 0:
                    raise ValueError(f"{key}: expected positive {attr}")
        if tag == "svg" and not {"width", "height"} <= el.attrib.keys():
            raise ValueError("explicit width and height required")
        anchor = key and key.startswith(("pivot_", "socket_"))
        if anchor:
            if tag != "circle" or el.get("display") != "none" or not {"cx", "cy", "r"} <= el.attrib.keys():
                raise ValueError(f"{key}: expected hidden anchor circle")
            if key.startswith("pivot_") and key != "pivot_" + layer:
                raise ValueError(f"{key}: wrong layer")
            if key.startswith("socket_"):
                cartoon.name(key[7:])
            del el.attrib["display"]
            el.attrib.update(fill="#000", stroke="none")
        elif "display" in el.attrib:
            raise ValueError("only anchors can be hidden")
        if tag not in ("svg", "g"):
            layers[layer].append(cartoon.name(key))
        for child in el:
            visit(child, depth + 1, layer)

    visit(root, 0, None)
    # Count unnamed intermediate groups too.
    if sum(1 for _ in root.iter()) > 4096:
        raise ValueError("too many elements")
    for layer, ids in layers.items():
        if "pivot_" + layer not in ids:
            raise ValueError(f"{layer}: missing pivot")
    return ET.tostring(root, encoding="utf-8"), layers


def import_art(data, rights, kind="set"):
    normalized, layers = preflight(data)
    if kind not in ("set", "prop") or kind == "prop" and len(layers) != 1:
        raise ValueError("expected a set or a single-layer prop")
    cartoon.keys(rights, {"author", "license", "note"}, label="rights")
    if not all(isinstance(s, str) and s.strip() for s in rights.values()):
        raise ValueError("provide source, author and license")
    if not HELPER.is_file():
        raise ValueError("build the SVG helper first (see director/cartoon_art.md)")
    try:
        result = subprocess.run([HELPER], input=normalized, capture_output=True, timeout=15)
    except subprocess.TimeoutExpired:
        raise ValueError("SVG helper timed out") from None
    if result.returncode:
        raise ValueError("SVG conversion failed: " + result.stderr.decode(errors="replace")[:500])
    geometry = cartoon.parse(result.stdout, "SVG geometry")
    expected = {k for ids in layers.values() for k in ids}
    if geometry.keys() != expected:
        raise ValueError(f"lost or unexpected IDs: {sorted(expected ^ geometry.keys())}")
    parts, drawings, sockets = {}, {}, {}
    root = next(iter(layers))
    origin = cartoon.point(geometry["pivot_" + root], "origin")

    def local(p, pivot):
        return [round(c - a, 6) for c, a in zip(cartoon.point(p, "point"), pivot)]

    for z, (layer, ids) in enumerate(layers.items()):
        pivot = cartoon.point(geometry["pivot_" + layer], layer)
        parts[layer] = dict(parent=root if z else None, at=local(pivot, origin), z=z, drawing=layer)
        shapes = drawings[layer] = []
        for key in ids:
            if key.startswith("socket_"):
                sockets[key[7:]] = dict(part=layer, at=local(geometry[key], pivot))
            elif not key.startswith("pivot_"):
                for shape in geometry[key]:
                    shapes.append(dict(poly=[local(p, pivot) for p in shape["poly"]], fill=shape["fill"]))
    provenance = rights["note"] + " | SVG SHA-256 " + sha256(data).hexdigest()
    return cartoon.figure(dict(kind=kind, parts=parts, drawings=drawings, sockets=sockets,
                               rights=dict(rights, note=provenance)), "SVG")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("rights", type=Path)
    parser.add_argument("--kind", choices=("prop", "set"), default="set")
    args = parser.parse_args()
    try:
        with args.source.open("rb") as f:
            data = f.read((1 << 20) + 1)
        figure = import_art(data, cartoon.parse(args.rights.read_bytes(), "rights"), args.kind)
    except (OSError, ValueError) as e:
        parser.error(str(e))
    print(json.dumps(figure, indent=1, allow_nan=False))


if __name__ == "__main__":
    main()
