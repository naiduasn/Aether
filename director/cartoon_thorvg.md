# ThorVG cartoon adapter (Aether 1.3 · F2)

F2 of the [animation plan](../docs/roadmaps/animation/) renders the F0 [prepared picture](cartoon.md#prepared-picture) with [ThorVG](https://github.com/thorvg/thorvg) on the CPU. `director.cartoon_thorvg` poses every frame with Director's own evaluator (`director.cartoon.evaluate`). It streams the posed draw list to [cartoon_thorvg.cpp](cartoon_thorvg.cpp), a small C++ program statically linked against a pinned ThorVG build. ThorVG fills the shapes, and the program writes opaque RGBA8. Poses, prop owners, camera and draw order come from Director on every frame. The adapter keeps no animation state, so a fresh process can start at any frame. There is no fallback rasterizer. Without a verified runtime, every command except `svg` and `install` exits 3 and writes nothing to stdout.

The CLI matches `director.cartoon render`: tightly packed opaque sRGB RGBA8 on stdout, diagnostics on stderr, absolute end-exclusive ranges. `identity()` returns a SHA-256 hex digest. It binds the backend name, ThorVG version, tarball SHA-256, build tools and options, compiler, CPU architecture, adapter binary hash, this module, the C++ source and `director/cartoon.py`. It raises `Unavailable` if the runtime is missing, stale or tampered with.

## Install and probe on a worker

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
thorvg() { uv run --frozen --project resonance python -B -m director.cartoon_thorvg "$@"; }
thorvg install                    # or: thorvg install /path/to/thorvg-1.1.4.tar.gz (offline)
thorvg probe                      # identity and build record; exit 3 if unavailable
```

`install` needs Apple clang (Xcode command-line tools) and Python's `venv`. It downloads `v1.1.4.tar.gz` from GitHub unless given a local copy, and refuses any SHA-256 other than `efd81621…7b0d`. It installs pinned `meson==1.6.1` and `ninja==1.11.1.4` into a temporary venv, builds static ThorVG and links the adapter. The result goes in `~/Library/Caches/aether/thorvg/1.1.4-<build key>/` (override the parent with `AETHER_THORVG_HOME`). That folder holds `cartoon-thorvg`, `build.json` and ThorVG's MIT `THORVG-LICENSE`. Nothing goes in Git. The build key hashes the pins, options, C++ source and architecture. Changing any of them selects a new folder, so a stale binary is never used. `runtime()` also re-checks every pin in `build.json`, the binary's SHA-256 and the probed ThorVG version before each use. The install folder is trusted like the adapter code: anyone who can rewrite both the binary and its record can still swap it. ThorVG is built with the CPU engine only. It has no file loaders, savers, worker threads, OpenMP or partial redraw, and NEON SIMD stays on. A local cold install took 12 s on an Apple M2.

## Commands

```sh
LIB=examples/biscuit/library OUT=output/biscuit-thorvg
preview() { uv run --frozen --project resonance python -B -m director.preview "$@"; }
preview $LIB examples/biscuit/biscuit.json $OUT/check --check --aspect 16:9
PIC=$OUT/check/picture.json

thorvg render $PIC 960 540 0 360 > $OUT/full.rgba                 # matched full: 746,496,000 bytes
thorvg hashes $PIC 960 540 0:360 > $OUT/full.txt                  # one "frame sha256" line per frame
thorvg hashes $PIC 960 540 192:264 > $OUT/range.txt               # a fresh process starting mid-action
sed -n 193,264p $OUT/full.txt | cmp - $OUT/range.txt
thorvg hashes $PIC 960 540 $(python3 -c 'import random; r=list(range(360)); random.Random(7).shuffle(r); print(*r)') \
  | sort -n | cmp - $OUT/full.txt                                 # shuffled seeks in one process
for f in 167 168 220 236; do thorvg render $PIC 960 540 $f $((f+1)) | shasum -a 256; grep "^$f " $OUT/full.txt; done
thorvg render $PIC 1920 1080 192 264 > $OUT/close-1080.rgba       # 1080p close-up, 597,196,800 bytes
ffmpeg -f rawvideo -pix_fmt rgba -s 1920x1080 -r 24 -i $OUT/close-1080.rgba -frames:v 1 -ss 1.167 $OUT/close-220.png
uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_thorvg -v
```

A full export at 960 × 540 is 360 × 2,073,600 = 746,496,000 bytes. The `[192, 264)` range is 72 frames, or 149,299,200 bytes. `hashes` accepts frame numbers and `A:B` ranges in any order and renders them in one adapter process. `render` with a one-frame range is the fresh-process seek. For a scored preview or sequence, pass `--backend thorvg` to `director.preview` or `director.sequence`.

### Failure semantics

The bridge evaluates every pose and builds the whole scene before the adapter starts. A bad picture is refused with exit 2 and empty stdout. Examples are an unknown colour, owner or drawing, a short grip, a non-finite or string value, or a zero canvas. The adapter itself refuses hex or other non-decimal numbers. It also refuses a stream without the trailing `end FRAMES` count and any layer that reaches beyond 10⁶ output pixels, which would otherwise stall ThorVG's scanline rasterizer. Layers wholly outside the frame are skipped. Such a refusal can come after earlier frames have been written. As with `director.cartoon render`, a caller must discard stdout whenever the exit status is nonzero. `hashes` and `rgba_frames` already check the frame count and byte length.

[Focus](cartoon_kit.md#focus-and-atmosphere-15d) uses the same binary and protocol. The stream allows at most 1,048,576 native samples, with nine samples per focused source frame and one otherwise. A fully focused range can contain up to 116,508 source frames. The bridge refuses overlong ranges before creating the stream.

## Colour, alpha and stacking

- Fills are F0 `#rrggbb[aa]` display sRGB code values with straight alpha. They pass to `tvg::Shape::fill(r, g, b, a)` unchanged. ThorVG blends in 8-bit sRGB without linearization, as the synthetic renderer does.
- The canvas is `ABGR8888S` (straight alpha, memory order R, G, B, A on little-endian hosts). Each frame starts with an opaque background rectangle. ThorVG's `x·a >> 8` blend can leave alpha at 253 or 254 after a translucent layer. The adapter sets alpha to 255 and refuses any frame with alpha below 240, because that means a hole. Colour channels can differ by one code value from the synthetic `(src·a + dst·(255−a) + 127) // 255`.
- ThorVG anti-aliases every edge, and the synthetic renderer point-samples. On The Biscuit at 960 × 540, frames 0, 167, 168, 220, 236, 240 and 300 differ from the synthetic renderer by more than 32 in any channel on 0.11 to 0.26 % of pixels. All of these are edge pixels. Frame hashes are stable within one runtime and architecture, but they differ from the synthetic renderer's.
- Each layer is a `tvg::Scene` holding its drawing's shapes, transformed by `view ∘ world`. Ellipses use `appendCircle` (a four-Bézier approximation). Polygons use the even-odd rule, as F0 does. Layers are added in Director's draw order, so props, the pickup at 168 and the hide at 236 stack exactly as `director.cartoon.evaluate` lists them.
- **Masks.** The adapter's scene format supports an alpha mask per layer (`tvg::MaskMethod::Alpha`), and a test exercises it. F0 pictures carry no mask field, so Director sends none. Using masks needs a picture schema addition (see below).

## Constrained SVG

`thorvg svg ART.svg` converts flat artwork into the shapes list of one Library drawing, in the drawing's local units (origin at the part's pivot, y down). It writes JSON to stdout. The Library stays JSON, so every backend reads the same shapes. Nothing in the SVG is executed or fetched.

| Accepted | Notes |
| --- | --- |
| `<svg>` root in the SVG namespace | `viewBox`, `width`, `height`, `version` and `id` are ignored. Coordinates are used as written. |
| `<g>` | Grouping only, with no attributes but `id` |
| `<ellipse cx cy rx ry>`, `<circle cx cy r>` | Radii must be positive |
| `<rect x y width height>`, `<polygon points>` | Become polygons |
| `<path d>` | One subpath with `M L H V Z`, absolute or relative |
| `fill` | Required: `#rgb` or `#rrggbb`. `fill-opacity` in [0, 1] becomes the alpha byte. |

Document order is paint order. The converter refuses everything else and names the offending element or attribute, including:

- any `href` or `url(…)`, `<use>`, `<image>`, `<script>`, `<style>`, `<foreignObject>`, `<text>`, a DOCTYPE or entity
- strokes, gradients, patterns, `clip-path`, `mask`, filters, `transform`, `class`, `style` and event attributes
- named colours, `none`, units such as `px`, curves (`C S Q T A`), several subpaths, a path not starting with `M` or with a command missing its coordinates, NaN, non-ASCII digits, values beyond 10⁶, non-positive rect sizes, processing instructions (such as `xml-stylesheet`), nesting deeper than 32, non-UTF-8 input, and files over 1 MiB

The output still passes F0's shape check.

## Limits and the extra work ThorVG needs

ThorVG is a rasterizer, not an animation system. F0 already supplies the rig: part tree, pivots, keyed joints, stepped drawings, sockets, ownership and draw order. Anything beyond that would be new Aether code:

- **Deformation.** Parts are rigid. ThorVG has no bones, meshes or skinning. Bending a tail or squashing a cheek needs drawing swaps (supported today) or new Director code. That code would evaluate per-vertex weights or a skeleton deformer into a polygon list for each frame. It is roughly the size of F0's evaluator, plus authoring tools to paint weights.
- **Curves and strokes.** F0 shapes are ellipses and straight-edged polygons. ThorVG can draw cubic paths, strokes, gradients and masks, but the picture schema cannot express them. Adding a `path` shape with `M L C Z`, strokes with width, cap and join, and a mask reference touches the F0 schema, the shape check, the synthetic renderer and this adapter. Every backend must then agree on the semantics.
- **Authoring.** No editor exists. Artists draw flat SVGs within the subset above and convert each drawing. Rigging (parts, pivots, sockets, poses) is hand-written JSON. Godot's cutout tools (F1) cover this part. For ThorVG, Aether would need its own pivot and socket placement tool.
- **Not measured yet.** Remote worker timings, peak memory, outline shimmer in motion and lip-closure quality at 1080p. A local 1080p frame at 220 looked clean, but nobody has done a creative review.

## Evidence so far (local only)

Measured on a local Apple M2 with 16 GB, macOS 27.2.1 and Apple clang 21.0.0. This is not a Farm worker. ThorVG 1.1.4 was built by `install` from the pinned tarball.

| Check | Result |
| --- | --- |
| 360 frames, 960 × 540, to `/dev/null` | 0.29–0.30 s before scenes were prebuilt, 0.38–0.53 s at the final head (synthetic renderer: 16.6 s) |
| `[192, 264)` at 1920 × 1080 | 0.26 s; all 360 frames at 1080p: 0.81 s |
| Full vs shuffled seeks vs `[192, 264)` vs fresh single-frame processes at 167, 168, 220 and 236 | Identical SHA-256 per frame |
| Every output pixel | Alpha 255 |
| Independent check of `10c32e4` by a Claude Sonnet 5.5 helper | Every documented byte count, hash, camera-cut, owner and hide claim held. Over all 360 frames, 0.102–0.256 % of pixels differed from the synthetic renderer by more than 32. It found fail-open paths, now fixed and covered by tests (see "Failure semantics"). |
| F3 compatibility (`98ad9dc`, `speech.json`, frames 264:360, 480 × 270) | The lowercase `milo/mouth_a`… drawings come straight from the evaluator. Worst edge fraction 0.48 %; shuffled seeks matched. |

Remote evidence is pending. Running it needs Xcode CLT, network access or a staged tarball, and `uv` with the Resonance environment on the worker. It needs about 40 MB of internal SSD for the build. A full 960 × 540 raw export needs 0.75 GB, so hash or encode the stream instead of storing it.
