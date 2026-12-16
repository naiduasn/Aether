# Reusable sets and props from SVG (Aether 1.4C)

`director.cartoon_kit` turns layered SVG drawings into versioned Library sets and props, and assembles reusable pieces into room layouts. It wraps the [1.4A importer](cartoon_art.md) and keeps every one of its refusals. Output is plain F0 JSON: Director, the lock, the Farm and every backend read it unchanged. The tool runs offline on the authoring Mac only. Workers never see SVG or the helper.

## Try it

```sh
cargo +1.95.0 build --locked --manifest-path director/svg_art/Cargo.toml --target-dir build/svg-art
python3 -B -m examples.biscuit.kit_art build/kit          # fresh folder each time
python3 -B -m unittest tests.test_cartoon_kit -v
```

[kit_art.py](../examples/biscuit/kit_art.py) imports eleven original CC0 drawings: two backdrops, a tree, bench, lamp, table, a two-clump foreground hedge, a porch railing and three props (mug, teapot, flower). It assembles `sets/park_scene@1` and `sets/porch_scene@1` from the **same** bench, lamp and table, then writes four locked 4-second shots with Milo and Juniper, each with one static camera:

| Shot | Shows |
| --- | --- |
| `park` | Park layout, mug on the table, Juniper lifts a flower held at her paw socket |
| `park_swap` | Identical except `cup` is `props/teapot@1`: a one-line prop swap |
| `park_close` | Same layout, static close-up on the table at zoom 4 |
| `porch` | Second room built from the reused pieces, teapot, foreground railing |

`film.json` cuts the four together. `anchors.json` lists the bounds, sockets, paint order and any authored depth for camera framing.

## Spatial sets (1.5A, optional)

Build the helper above, then generate the same example with a spatial opening shot.

```sh
python3 -B -m examples.biscuit.kit_art --spatial build/spatial
python3 -B -m director.cartoon_kit anchors build/spatial/library sets/park_scene@2
```

Edit `PARK_DEPTH` in the example and regenerate into a fresh directory for experiments.
Only `park.json` selects the new set and mug versions. The backdrop is far (0), the tree
is at 0.2, the lamp and bench share 0.3, the table and cup share the action plane (0.5),
and the two hedge layers sit at 0.9 and 1. The other shots retain the original versions.

Add a sparse `"depth": {"hedge": 0.9, "right": 1}` to an import manifest or to a placement
in a layout. Both use local SVG layer names before layout renaming. A placement replaces
only the specified values for that copy. Props use the same import map, e.g.
`"depth": {"mug": 0.5}`. Values are finite unitless numbers in [0, 1], increasing toward
the viewer. Missing values remain absent and indicate ordinary flat motion. No depth
is inherited through the pivot tree. The Library stores each authored number on its
part, pins the entire file as usual and passes it to the corresponding prepared picture
layer. Bump the version and refresh the project lock when publishing an edit.

Depth never sorts drawings. Existing z, instance and part order, and socket ownership
still decide paint order. The anchors report includes only explicit depths. This phase
changes no pixels, camera keys, actor motion or worker inputs derived from evaluated frames.

* **1.5B** Use the existing absolute-frame camera keys from `cartoon_camera.direct`
  and world transforms. Keep 0.5 at ordinary camera motion, preserve flat defaults and
  keep held props aligned with their owner across transfers. Check coverage at frame edges.
* **1.5C** Test occlusion against the hedge and table using existing paint and ownership rules.
* **1.5D** Use the same layer values for optional focus and atmosphere.
* **1.5E** Evaluate reconstruction separately. Any proposed estimates should become
  editable manifest values. This kit has no model dependency.
* **1.5F** Match the Quite calmly opening on the Farm with identical timing and motion,
  compare decoded frames and report costs. The park is a data fixture only.

## Recipe: add a prop or a piece of scenery

1. **Draw it** in any editor and save plain SVG with explicit unitless `width` and `height`. Use one top-level `<g id="...">` per movable layer. A prop has exactly one. Follow the [allowed subset](cartoon_art.md#import-another-drawing): path, rect, circle, ellipse, line; solid hex fills; open strokes; no text, images, `<use>`, gradients, filters, CSS, masks, clipping or group opacity. Outline closed strokes and split compound shapes before export.
2. **Pin the anchors.** Inside each layer add a hidden `<circle id="pivot_LAYER" ... display="none"/>`. The first layer's pivot is the item's origin:
   * **prop**: the grip, e.g. the base centre of a mug. A prop placed on a socket puts this point exactly on the socket. Use the same rule for props meant to swap, so either sits correctly on the same table.
   * **scenery piece**: the floor contact, e.g. the bench's ground centre. A layout places this point on the stage.
   * **backdrop**: pivot at `0 0`, drawn at stage size 960 × 540.

   Add `socket_NAME` circles where props or actors attach, such as `socket_top` on a table.
3. **Write a manifest** beside it:

   ```json
   {"ref": "props/vase@1",
    "rights": {"license": "CC0-1.0", "author": "Your Name", "note": "Original vase, drawn in Inkscape"},
    "z": {}}
   ```

   `ref` is `sets/NAME@V` or `props/NAME@V`. `z` optionally sets a layer's paint order. Layers default to source order 0, 1, 2…. For third-party art put the source URL, the exact terms, required attribution and your edits in `note`. Verify the archive's own licence first. Prefer CC0, then permissive licences whose notices you keep.
4. **Import** into an existing Library:

   ```sh
   python3 -B -m director.cartoon_kit import vase.svg vase.json path/to/library
   ```

   It prints the stored item's bounds and sockets. Provenance gets the SVG SHA-256, the helper's source digest and the ref. **Versions are immutable**: rerunning with identical output is a no-op. Different output for an existing version is refused, so bump `@V`. This also applies when only the helper changed.
5. **Lay out a room** from stored pieces:

   ```json
   {"ref": "sets/garden@1", "pieces": [
     {"id": "back",  "ref": "sets/park@1",  "at": [0, 0],     "z": -20},
     {"id": "bench", "ref": "sets/bench@1", "at": [300, 462], "z": -7},
     {"id": "table", "ref": "sets/table@1", "at": [486, 470], "z": -4},
     {"id": "hedge", "ref": "sets/hedge@1", "at": [0, 540],   "z": 20}]}
   ```

   ```sh
   python3 -B -m director.cartoon_kit layout garden.json path/to/library
   ```

   Each piece's root lands at `at`, and every layer's z shifts by `z`. Parts are named `ID` for the piece root and `ID_LAYER` for its other layers. Sockets become `ID_SOCKET`, so the table top above is `room.table_top` when the project calls the set `room`. Drawings, paint order and pivots are copied unchanged. Reusing a piece in another layout gives byte-identical drawings. Name collisions, props as pieces, more than 64 pieces, 512 parts or 262,144 vertices are refused. The set's rights combine the piece licences and authors. They list every piece ref with its SHA-256 and that piece's own note, so attribution travels with the room.
6. **Use it** in a project: add `"room": "sets/garden@1"` and `"cup": "props/vase@1"` to `refs`, put `"cup": "room.table_top"` in `props`, then lock with `preview … --lock`. To swap a prop, change only its ref and relock. Pins change, other drawings stay the same.

## Paint order and occlusion

Milo and Juniper occupy z 0–9. A prop paints right after the part holding it. Backdrops go at about −20, furniture behind the actors at −9 to −1 and foreground pieces at 20 or above. In `park` the hedge (z 20 and 20.5) paints after every actor part and the flower and overlaps Juniper's back foot and the lamp base. In `porch` the railing at z 20 visibly crosses her legs. The table at −4 stays behind both actors.

## Anchors for framing

`python3 -B -m director.cartoon_kit anchors LIBRARY REF` prints the same schema that `kit_art` writes to `anchors.json`:

```json
{"kit_anchors": 1, "items": {"sets/park_scene@1": {"bounds": {"table": [438, 408, 534, 470]},
  "sockets": {"table_top": [486, 408]}, "z": {"table": -4}}}}
```

Values describe the rest pose. Set values are in stage units, with y pointing down. Prop values are relative to the grip, so add the owner socket's world point. This is plain data. A camera tool may read it, but nothing in Director depends on it.

## Close-ups

The helper flattens curves to within 0.05 stage units. At 1920 × 1080 on a 960-wide canvas, a zoom of `z` maps 0.05 units to `0.1 × z` pixels. `cartoon_kit.max_zoom(1920, 960)` therefore allows zoom 5 for a half-pixel limit. `park_close` uses 4, or 0.4 px. For a tighter shot, draw the piece larger and scale the layout, or keep the camera within the limit. A text renderer cannot check this.

## Limits

* Layers within a piece are flat children of its root, as in 1.4A. There is no deeper rig nesting. Animate scenery only through props attached to actors.
* Layouts translate pieces only. They do not rotate, scale or mirror them. Draw a mirrored variant as its own version.
* Holes, compound fills, self-intersections, closed strokes, group opacity and blend modes are refused rather than approximated.
* The demo art is original and data-tested. Its visual quality was reviewed only from Farm renders, as described in the PR.
