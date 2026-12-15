# Drawing banks for acting

Use this optional authoring tool to turn named SVG layers into ordinary Library drawings. The helper only reads geometry. Director and the Farm still receive F0 JSON. The original flat `cartoon_thorvg svg` command and its allowlist are unchanged.

## Try the two listener rigs

From the repository root, build once with Rust 1.95 and Cargo, then generate a **new** Library directory. Use a fresh directory each time. Only the helper needs Rust.

```sh
cargo +1.95.0 build --locked --manifest-path director/svg_art/Cargo.toml --target-dir build/svg-art
python3 -B -m examples.biscuit.listener_art build/listener-library
python3 -B -m unittest discover -s tests -p test_cartoon_art.py -v
```

[listener_art.py](../examples/biscuit/listener_art.py) derives `cast/milo_listener@1` and `cast/juniper_listener@1` from the existing CC0 profile rigs. Each gets an independently movable brow converted from a curved SVG stroke, new muzzle, nose and eye layouts, and synchronized ear, eye, brow and mouth drawings for three facing angles. This borrows the direction tags idea from [Dot Aseprite Importer](https://github.com/DRS90/dot-aseprite-importer). It uses original geometry and requires no Aseprite installation, plugin or sprite sheet.

For a silent four-frame turn, add the following to an F0 project's action list. Set the actor's ref to the listener variant and generate a new Library lock. `bundle` returns one complete switch, so a closed eyelid cannot linger on the old face. Use `bundle("profile")` to restore the base drawings.

```python
from examples.biscuit.listener_art import bundle, double_take

for at, view, eye in [(10, "quarter", "eyes_half"), (12, "front", "eyes_closed"),
                      (14, "front", "eyes_wide")]:
    actions.append(dict(actor="milo", at=at, drawings=bundle(view, eye)))
actions.append(dict(actor="milo", at=36, drawings=bundle("profile")))
# Reusable silent reaction with different lead and hold for each actor.
actions.extend(double_take("milo", at=42, hold=8))
actions.extend(double_take("juniper", at=46, hold=12))
```

Use the extra views during **silent listening**. The profile rig owns contacts and dialogue. A view changes drawings only. The original cheek socket and world transforms stay fixed. Do not switch while eating or holding a prop against the face. The banks include A–F and X mouth variants, but existing dialogue and solver-generated blinks still select profile art. Schedule a full synchronized bundle for each expression in a non-profile view and avoid concurrent gaze, blink, mouth or other drawing writers. These are data-tested designs awaiting visual review. To turn a face while it speaks, blinks or gazes, use a [view schedule](cartoon_face.md) instead of bundles.

## Import another drawing

```sh
python3 -B -m director.cartoon_art artwork.svg rights.json --kind prop
```

The CLI prints one JSON figure. Use its `drawings` entries as a bank in a new rig version, or save the full figure as a versioned set or prop. Rights must be a JSON object with nonempty strings for `license`, `author` and `note`. Put the source link, edits and any required attribution in the note. The importer appends the original SVG SHA-256. Retain source and license records with the authoring project. A source file's own terms apply separately from the tools.

```xml
<svg xmlns="http://www.w3.org/2000/svg" width="32" height="20" viewBox="0 0 32 20">
  <g id="brow" transform="translate(16 10)">
    <circle id="pivot_brow" cx="0" cy="0" r="1" display="none"/>
    <circle id="socket_tip" cx="6" cy="0" r="1" display="none"/>
    <path id="arch" d="M-6 1.5 Q-1 -3.5 6 0" fill="none"
          stroke="#4a2c18" stroke-width="2.1" stroke-linecap="round"/>
  </g>
</svg>
```

* Each top-level group is a drawing and part. The first is the root at [0,0]. Further layers attach to that root in source paint order with increasing z. Use one group for a prop. Regrouping can change the root. Nested groups supply transforms and paint inheritance only.
* Give each shape and top-level group a unique lowercase identifier matching `[a-z][a-z0-9_]*`. Each layer needs one hidden circle named `pivot_LAYER`. Optional hidden circles named `socket_NAME` become sockets on their layer. Preflight records the IDs before optimization, then makes the markers measurable and excludes them from drawings. The viewport and nested transforms apply equally to markers and geometry. A missing or discarded shape fails the import.
* Use explicit unitless width and height. Supported leaves are path, rect, circle, ellipse and line. Use solid hex fills, open strokes, optional paint opacity, cap and join. Outline closed strokes in the editor and split compound artwork into simple contours first. No text, external references, CSS, scripts, images, masks, gradients, filters, group opacity or per-layer clipping. Author within the viewport. No implicit clipping at its edges.
* Paths expand strokes in local units, then flatten in viewport units at 0.05 tolerance. For large closeups author at higher resolution. Check high-zoom edges before release. Limits include 1 MiB input, 32 nesting levels, 4,096 elements, 1,024 vertices per contour and fewer than 65,536 total flattened vertices. The tool refuses self-intersections, compound paths and degenerate polygons. A shape that relies on winding rules or intersecting stroke joins needs cleanup.
* Run the locked build after changing the Rust helper. The Python CLI calls only the repository's `build/svg-art/debug/aether-svg-art` binary. Geometry tests skip if it is absent. No helper ships in a shot. Keep the generated figure pinned for reproducible downstream seeks.

To store imports as versioned Library sets and props, build rooms from reusable pieces and export framing anchors, see [cartoon_kit.md](cartoon_kit.md).

The authoring dependency versions are locked in [Cargo.lock](svg_art/Cargo.lock). [usvg](https://github.com/linebender/resvg/tree/main/crates/usvg) and [Kurbo](https://github.com/linebender/kurbo) offer MIT or Apache-2.0, and [tiny-skia-path](https://github.com/linebender/tiny-skia) uses BSD-3-Clause. Retain required license and copyright notices for all dependencies if redistributing the helper.
