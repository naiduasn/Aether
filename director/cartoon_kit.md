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

Existing z, instance and part order, and socket ownership still decide paint order. The
anchors report includes only explicit depths. A project uses depth for camera motion when
its camera enables [multiplane parallax](cartoon_camera.md#multiplane-parallax-15b).

* **1.5B** Add a shot-level setting to the existing absolute-frame camera keys. The
  park fixture has matched flat and multiplane takes for the Farm.
* **1.5C** [Key the park hedge and table's paint order](#foreground-staging-15c) while preserving socket contacts.
* **1.5D** [Focus and atmosphere](#focus-and-atmosphere-15d) use the same layer values.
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

## Foreground staging (1.5C)

Give a project an optional `staging` list to change the paint order of specific scenery layers over a shot.

```json
"staging": [
  {"at": 0, "set": "room", "z": {"hedge_right": 4.35}},
  {"at": 18, "set": "room", "z": {"table": 4.35}}
]
```

`set` is the set instance in `refs`. The `z` map names its parts after layout renaming and gives each a finite number. `at` is an absolute source frame or a cue. The key takes effect on that frame and holds until the same part's next key. Before its first key, the part uses the pinned Library z. Key each layer of a multi-layer piece that should change order. Two keys for one part at the same frame are ambiguous and refused. An empty or omitted list uses the Library order throughout.

Use `depth` to choose how a layer responds to camera movement and `z` to choose which drawing paints over an overlap. The evaluator applies the sampled z to the existing painter's order and the depth correction to the layer's camera projection. A supported mug follows the table's paint order and shares its projection. The flower follows Juniper's paw. Choose z values between lower-body and face or hand layers to keep those drawings in front. Place changes where the silhouettes are clear so a stepped key takes effect without a visible pop. Check the whole move for cross-actor overlaps and cropping.

### Worker verification

After the phase is published on `main`, generate the data-only park fixture with the [SVG helper](#try-it) available. Run tests and media work on the designated worker. Farm submit runs the published `main` engine and offers preview or sequence jobs for cartoons. The unit tests require an approved shell on the worker.

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
export AETHER_BISCUIT_LIBRARY="$PWD/examples/biscuit/library"
cargo +1.95.0 build --locked --manifest-path director/svg_art/Cargo.toml --target-dir build/svg-art
uv run --frozen --project resonance python -B -m unittest \
    tests.test_cartoon tests.test_cartoon_contact tests.test_cartoon_camera \
    tests.test_cartoon_parallax tests.test_cartoon_kit -v
uv run --frozen --project resonance python -B -m examples.biscuit.kit_art --parallax --staging build/park-staging
```

Require zero unexpected skips. In particular, the SVG geometry tests need the built helper and the contact module needs the pinned Godot installation and contact Library.

The two 96-frame takes reuse the 1.5B park camera and match in acting, art pins and sound. Milo crosses the table from frames 18–78. From frame 18 through the end, the staged table and mug paint over his lower silhouette wherever they overlap. The table stays in front during the final hold while Milo's tail still overlaps the tabletop. Juniper's feet pass behind the right hedge in screen space as the camera moves. The hedge and table are below both actors' face and left-paw layers in the staged order. These are authored priorities for these two rigs.

Use the [1.5B matched park procedure](cartoon_camera.md#matched-park-demonstration) to pin the worker and renderer identity, then submit the following takes on each eligible backend (`synthetic`, `thorvg`, `godot`). Set `park_worker`, `park_backend` and `park_backend_identity` from the worker inventory.

```sh
park_dir=build/park-staging
for take in control staged; do
    farmctl submit sequence "$park_dir/crossing_${take}_sequence.json" --library "$park_dir/library" \
        --backend "$park_backend" --worker "$park_worker" --backend-identity "$park_backend_identity" --width 960
done
farmctl submit sequence "$park_dir/crossing_seek_sequence.json" --library "$park_dir/library" \
    --backend "$park_backend" --worker "$park_worker" --backend-identity "$park_backend_identity" --width 960 \
    --frames 56:57
```

Record the engine SHA, job IDs, renderer identities, timings and decoded frame counts. Verify that the full runs have matching PCM and frame 0 hashes and different frame 56 hashes. Inspect the decoded motion around frames 18, 56, 66 and 78–95 for the table, moving hedge, faces, mug and flower grip. Check that frame 56 from the seek equals frame 56 of the full staged take in `frames.json`, with `shots.park.reused_frames` equal to `0` in both timing receipts. Use a fresh title if a retry needs a cold cache. For a legacy regression check, rerender the 1.5B `park_flat` and `park_parallax` takes on the same worker and backend as the archived 1.5B runs. Require zero reused frames in both new timing receipts and compare their raw frames and PCM with the archives. Keep all proof media outside Git.

## Focus and atmosphere (1.5D)

Each effect is optional on a cartoon project. Use either or both with the same artwork, camera and staging keys.

```json
"focus": [{"at": 0, "depth": 0.5, "radius": 6}, {"at": 48, "depth": 1, "radius": 6}],
"atmosphere": {"color": "#d8eaf4", "strength": 0.45}
```

- **Focus.** `at` is an absolute source frame or cue. Keys increase strictly, step on their frame and hold. With no earlier key, or a radius of zero, the renderer takes a single centered sample. `depth` is 0 (far) to 1 (near). The offset radius on a plane is `radius × abs(layer_depth − focus_depth) × output_width / canvas_width` in output pixels, independent of camera zoom. Radius is in [0, 12]. An isolated edge at the selected depth stays sharp. Overlapping defocused drawings can still soften its visible contour.
- **Atmosphere.** The opaque `#rrggbb` color and strength in [0, 1] apply to the shot. Director blends each fill toward that color in display sRGB by `strength × (1 − layer_depth)` and keeps its alpha. The near plane receives zero haze, the far plane the full strength. The flat canvas clear color is separate from the drawn backdrop.
- **Contacts.** The optics share the parallax action plane (0.5) for actors, props, untagged scenery and all parts that support a prop at any point in the shot. This keeps a prop and either side of a handoff on the same plane in every sample. Other set parts use their authored depths. Each sample uses the same source frame, camera motion, poses, socket grips and painter's order.

Defocus averages nine opaque RGBA samples of the whole composition in display sRGB. Synthetic, ThorVG and Godot use the existing rasterizers. Godot records one temporary PNG per sample, so allow for extra time and scratch space. Strong defocus can show multiple outlines on high-contrast details, especially in the point-sampled synthetic renderer. Check the shot at delivery size. Scenery uses one depth per layer and should cover camera overscan when it is used as a full-frame backing. Partial overlap follows the authored painter's order. The atmospheric tint approximates distance cues using the cutout palette. These effects approximate a lens and aerial perspective on flat planes, with no volumetric scattering, depth buffer or depth reconstruction. The native ThorVG scene protocol and binary build key stay the same.

### Matched park verification

Use the designated worker after Phase C releases it. Run the exact PR head from an isolated checkout with the pinned Godot, ThorVG, FFmpeg and SVG helper. The Godot park comparison depends on Phase C's separate hedge polygon fix, which must be in the verified checkout. The fixture reuses the staged crossing from 1.5C, including its Library lock, camera, staging, animation and score. Run tests and generate data on that worker.

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
export AETHER_BISCUIT_LIBRARY="$PWD/examples/biscuit/library"
cargo +1.95.0 build --locked --manifest-path director/svg_art/Cargo.toml --target-dir build/svg-art
py() { uv run --frozen --project resonance python -B "$@"; }
py -m unittest tests.test_cartoon tests.test_cartoon_contact tests.test_cartoon_camera \
    tests.test_cartoon_parallax tests.test_cartoon_kit tests.test_cartoon_backend \
    tests.test_cartoon_thorvg tests.test_cartoon_godot -v
park_dir=build/park-optics
py -m examples.biscuit.kit_art --optics "$park_dir"
py -m director.cartoon_backend available
for backend in synthetic thorvg godot; do
    for take in crossing_staged optics_haze optics_far optics_near; do
        py -m director.sequence "$park_dir/library" "$park_dir/${take}_sequence.json" \
            "$park_dir/$backend/$take" --backend "$backend" --aspect 16:9 --width 960
    done
    py -m director.sequence "$park_dir/library" "$park_dir/optics_seek_sequence.json" \
        "$park_dir/$backend/optics_seek" --backend "$backend" --aspect 16:9 --width 960 --frames 56:57
done
```

- Require zero unexpected test skips. Record the engine SHA, backend identities, source and decoded frame counts, raw RGBA hashes and timings. Verify the ThorVG probe uses the same native binary hash as the baseline. Exports above omit the frame cache.
- Compare `crossing_staged` against the archived cold 1.5C control for each backend with the same Library pins, worker and runtime. Require matching RGBA and PCM where the pins match. If the hedge fix changes the Library pins, take a cold optics-disabled baseline at the hedge-fix revision before comparing.
- Compare the four full takes within a backend. Require 96 decoded frames each, matching Library pins and matching `range_pcm_sha256`. Compare `crossing_staged` against `optics_haze` for stronger color and contrast falloff in the distant park and tree than in the hedge. Compare `optics_far` and `optics_near` to `optics_haze` at identical source frames. Sample edge contrast at the sun or hill crest and at the right hedge berries where visible. Confirm sharper distant edges in `optics_far` and sharper foreground edges in `optics_near`. Inspect decoded motion through frames 18, 56, 66 and 78–95 for softened silhouettes, correct table and hedge overlap, and planted mug and flower contacts.
- Compare the sole raw hash in the `optics_seek` export's `frames.json` with frame 56 of `optics_near`. Repeat with the same backend, width and runtime for each adapter. Keep rendered proof outside Git.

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
