"""Offline SVG scenery and prop kit: versioned Library pieces, set layouts and anchors. See cartoon_kit.md.

Builds on cartoon_art (#59). Writes only plain F0 Library JSON. Never used by a worker.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from . import cartoon, cartoon_art

HELPER_SOURCES = [Path(__file__).resolve().parent / "svg_art" / p for p in ("Cargo.lock", "src/main.rs")]
LIMITS = dict(pieces=64, parts=512, vertices=262144)
TOLERANCE = 0.05  # aether-svg-art flattening tolerance, in viewport (= stage) units


def helper_digest():
    """Identity of the geometry helper's source and locked dependencies, recorded in provenance."""
    h = sha256()
    for p in HELPER_SOURCES:
        h.update(p.read_bytes())
    return h.hexdigest()


def dumps(item):
    """Canonical bytes. Key order is meaningful (part order breaks draw ties), so it is kept, not sorted."""
    return (json.dumps(item, indent=1, allow_nan=False, ensure_ascii=True) + "\n").encode()


def _apply_depth(item, depth, label):
    # Local names before layout renaming. figure() validates values on the resulting parts.
    for layer, value in cartoon.keys(depth, (), item["parts"], label=f"{label} depth").items():
        item["parts"][layer]["depth"] = value


def piece(data, ref, rights, z=None, *, depth=None):
    """Import one layered SVG as a set piece or a single-layer prop, with optional per-layer depth."""
    kind, _ = cartoon.item_path(ref)
    if kind not in ("sets", "props"):
        raise ValueError(f"{ref}: the kit writes sets and props only")
    item = cartoon_art.import_art(data, rights, "set" if kind == "sets" else "prop")
    z = cartoon.keys(z or {}, (), set(item["parts"]), label=f"{ref} z")
    for layer, value in z.items():
        item["parts"][layer]["z"] = cartoon.finite(value, f"{ref} z {layer}")
    if depth is not None:
        _apply_depth(item, depth, ref)
    item["rights"]["note"] += f" | aether-svg-art {helper_digest()[:16]} | {ref}"
    return cartoon.figure(item, ref)


def write(root, ref, item):
    """Store an immutable version. Identical bytes are a no-op; different bytes need a new version."""
    root = Path(root)
    if not (root / "library.json").is_file():
        raise ValueError(f"{root}: not a cartoon Library (no library.json)")
    _, rel = cartoon.item_path(ref)
    data, dest = dumps(item), root / rel
    if dest.exists():
        if dest.read_bytes() != data:
            raise ValueError(f"{ref} already exists with different bytes; versions are immutable, bump the version")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Publish only a complete file and never replace a concurrent writer's version.
    with NamedTemporaryFile(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp") as tmp:
        tmp.write(data)
        tmp.flush()
        try:
            os.link(tmp.name, dest)
        except FileExistsError:
            if dest.read_bytes() != data:
                raise ValueError(f"{ref} already exists with different bytes; versions are immutable, bump the version")
    return dest


def layout(root, spec):
    """Assemble stored set pieces into one set item. Returns (ref, item).

    spec: {"ref": "sets/NAME@V", "pieces": [{"id", "ref", "at": [x, y], "z": dz}, ...]}
    Each piece keeps its drawings, pivots, sockets and paint order. Its root moves to `at` on the stage
    and every layer's paint order shifts by `z`. Parts become ID (piece root) or ID_LAYER, sockets ID_SOCKET.
    """
    cartoon.keys(spec, {"ref", "pieces"}, label="layout")
    ref = spec["ref"]
    if cartoon.item_path(ref)[0] != "sets":
        raise ValueError("a layout produces a set")
    pieces = spec["pieces"]
    if not isinstance(pieces, list) or not 0 < len(pieces) <= LIMITS["pieces"]:
        raise ValueError(f"layout: expected 1-{LIMITS['pieces']} pieces")
    parts = {"stage": dict(parent=None, at=[0, 0], z=0, drawing=None)}
    drawings, sockets, sources, rights = {}, {}, [], []
    vertices = 0

    def claim(table, key, value, what):
        cartoon.name(key)
        if key in table:
            raise ValueError(f"layout: {what} {key!r} collides; rename a piece or layer")
        table[key] = value

    for i, p in enumerate(pieces):
        label = f"layout piece {i}"
        cartoon.keys(p, {"id", "ref", "at"}, {"z", "depth"}, label=label)
        pid, (x, y), dz = cartoon.name(p["id"]), cartoon.point(p["at"], label), cartoon.finite(p.get("z", 0), label)
        kind, rel = cartoon.item_path(p["ref"])
        if kind != "sets":
            raise ValueError(f"{label}: pieces are sets; attach props in the project instead")
        data = (Path(root) / rel).read_bytes()
        item = cartoon.figure(cartoon.parse(data, rel), rel)
        if item["kind"] != "set" or "stage" in item["parts"]:
            raise ValueError(f"{rel}: expected a set piece")
        sources.append(f"{p['ref']} sha256 {sha256(data).hexdigest()} ({item['rights']['note']})")
        rights.append(item["rights"])
        if "depth" in p:
            _apply_depth(item, p["depth"], label)
        rename = {}
        for layer, part in item["parts"].items():
            rename[layer] = pid if part["parent"] is None else f"{pid}_{layer}"
        for layer, part in item["parts"].items():
            at = [x + part["at"][0], y + part["at"][1]] if part["parent"] is None else part["at"]
            parent = "stage" if part["parent"] is None else rename[part["parent"]]
            drawing = part["drawing"] and rename[layer]
            placed = dict(parent=parent, at=at, z=part["z"] + dz, drawing=drawing)
            if "depth" in part:
                placed["depth"] = part["depth"]
            claim(parts, rename[layer], placed, "part")
            if drawing:
                shapes = item["drawings"][part["drawing"]]
                vertices += sum(len(s.get("poly", ())) or 1 for s in shapes)
                claim(drawings, drawing, shapes, "drawing")
        for key, s in item["sockets"].items():
            claim(sockets, f"{pid}_{key}", dict(part=rename[s["part"]], at=s["at"]), "socket")
    parts["stage"]["z"] = min(p["z"] for p in parts.values()) - 1  # undrawn root, below every piece
    if len(parts) > LIMITS["parts"] or vertices > LIMITS["vertices"]:
        raise ValueError(f"layout: over {LIMITS['parts']} parts or {LIMITS['vertices']} vertices")
    unique = lambda field: list(dict.fromkeys(r[field] for r in rights))  # noqa: E731
    note = f"Layout {ref} of " + "; ".join(sources) + f" | piece licenses retained: {', '.join(unique('license'))}"
    item = dict(kind="set", parts=parts, drawings=drawings, sockets=sockets,
                rights=dict(license=" AND ".join(unique("license")), author="; ".join(unique("author")), note=note))
    return ref, cartoon.figure(item, ref)


def anchors(item):
    """Rest-pose bounds per drawn part and socket points, in the item's root space. Plain data for framing.

    For a set (root at the stage origin) these are stage units. For a prop they are relative to its grip.
    F0 rest poses have no rotation, so a part's rest origin is the sum of its pivot chain.
    """
    parts = item["parts"]

    def origin(k):
        p = parts[k]
        if p["parent"] is None:
            return p["at"]
        o = origin(p["parent"])
        return [o[0] + p["at"][0], o[1] + p["at"][1]]

    bounds = {}
    for k, p in parts.items():
        if p["drawing"] is None:
            continue
        ox, oy = origin(k)
        xs, ys = [], []
        for s in item["drawings"][p["drawing"]]:
            if "ellipse" in s:
                cx, cy, rx, ry = s["ellipse"]
                xs += [cx - rx, cx + rx]
                ys += [cy - ry, cy + ry]
            else:
                xs += [q[0] for q in s["poly"]]
                ys += [q[1] for q in s["poly"]]
        bounds[k] = [round(ox + min(xs), 3), round(oy + min(ys), 3), round(ox + max(xs), 3), round(oy + max(ys), 3)]
    sock = {k: [round(c + a, 3) for c, a in zip(origin(s["part"]), s["at"])] for k, s in item["sockets"].items()}
    report = dict(bounds=bounds, sockets=sock, z={k: p["z"] for k, p in parts.items()})
    depth = {k: p["depth"] for k, p in parts.items() if "depth" in p}
    if depth:
        report["depth"] = depth
    return report


def max_zoom(output_width, canvas_width, max_error_px=0.5):
    """Largest static camera zoom whose flattening error stays under max_error_px at this output size."""
    return max_error_px / (TOLERANCE * output_width / canvas_width)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("import", help="SVG + manifest {ref, rights, z?, depth?} -> new Library version")
    a.add_argument("svg", type=Path)
    a.add_argument("manifest", type=Path)
    a.add_argument("library", type=Path)
    b = sub.add_parser("layout", help="layout {ref, pieces} -> new set version")
    b.add_argument("layout", type=Path)
    b.add_argument("library", type=Path)
    c = sub.add_parser("anchors", help="print bounds and sockets of a stored set or prop")
    c.add_argument("library", type=Path)
    c.add_argument("ref")
    args = parser.parse_args()
    try:
        if args.command == "import":
            with args.svg.open("rb") as f:
                data = f.read((1 << 20) + 1)
            m = cartoon.keys(cartoon.parse(args.manifest.read_bytes(), "manifest"), {"ref", "rights"}, {"z", "depth"},
                             label="manifest")
            if "depth" in m and m["depth"] is None:
                raise ValueError("manifest depth: expected an object")
            ref, item = m["ref"], piece(data, **m)
            write(args.library, ref, item)
        elif args.command == "layout":
            ref, item = layout(args.library, cartoon.parse(args.layout.read_bytes(), "layout"))
            write(args.library, ref, item)
        else:
            ref = args.ref
            item = cartoon.figure(cartoon.parse((args.library / cartoon.item_path(ref)[1]).read_bytes(), ref), ref)
        json.dump(dict(ref=ref, **anchors(item)), sys.stdout, indent=1)
        print()
    except (OSError, ValueError, KeyError, TypeError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
