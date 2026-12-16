# Godot cutout adapter (Aether 1.3 · F1)

`director.cartoon_godot` renders an F0 [prepared cartoon picture](cartoon.md) with a pinned Godot. It follows the [animation plan](../docs/roadmaps/animation/). Its CLI matches `director.cartoon render`:

```sh
python -B -m director.cartoon_godot render PICTURE.json WIDTH HEIGHT FIRST END > frames.rgba
python -B -m director.cartoon_godot probe
```

Stdout carries only tightly packed opaque sRGB RGBA8 frames for the absolute, end-exclusive range `[FIRST, END)`. Diagnostics go to stderr. A refusal exits 2 with `invalid: …`. Every check that runs before decoding writes no frames. Opacity is checked while frames stream, so a later non-opaque frame exits 2 after the earlier frames. Callers must check the exit status, as `director.preview` does. There is no fallback to the synthetic renderer. `identity()` returns a SHA-256 hex string that binds the backend, the Godot version and binary hash, this adapter, its Godot project, the F0 evaluator, the PNG decoder, settings, Python and the host (macOS version and chip). It raises when the pinned runtime or FFmpeg is missing. The shared backend selection, picture cache and receipts belong to F4. Until F4 lands, `director.preview` and `director.sequence` keep the synthetic default.

## How a render runs

1. **Python converts the picture to data.** `scene()` writes one JSON file that holds no code. It carries rigs, drawings with ellipses as 128-sided polygons, and one pose clip. It also carries Director's discrete state for every requested frame: the shown drawing per layer, draw order, prop owner and grip, and the camera transform. Pose clip keys come from `breakpoints()`. These are linear keys at each key's start, its first frame and where it reaches its value or the next key takes over. When a blend extends beyond the shot, the last key samples the original blend at the final source frame. This preserves its speed even when the requested trim ends earlier.
2. **Godot builds the cutout.** The trusted project in [godot_cutout](godot_cutout/) is copied into a fresh temporary directory. Each rig, set and prop becomes a `Skeleton2D` with one `Bone2D` per part and a `Polygon2D` group per drawing. Sockets are child `Node2D`s of their part. A prop's skeleton hangs from a grip node under its current owner socket. The clip is one `AnimationPlayer` animation with a linear value track per blended channel (`rotation`, `position:x`, `position:y`).
3. **Every frame is absolute.** The player runs in manual callback mode and is `seek`ed to `frame / fps` on each frame, with no playback between frames. Seeking skips intervening events, so Director supplies drawings, visibility, draw order (absolute `z_index` ranks), prop ownership and the camera (`canvas_transform`) on every frame. A fresh process can start anywhere, including mid-action.
4. **Movie Maker records each sample.** Godot runs with `--write-movie frame.png --fixed-fps <fps>`. An `override.cfg` sets the stage viewport to exactly W×H. The window is only 64 × 36, placed by process ID. Viewport stretch keeps the stage at full size, so output can exceed the display and concurrent windows rarely overlap. `RenderingServer.frame_post_draw` confirms each sample before Godot applies the next. Python checks the source-frame order and expects one W×H 8-bit RGBA PNG per sample. FFmpeg decodes the PNGs losslessly to RGBA8, and Python checks opacity before combining the samples into one RGBA frame per source frame. Frames with active [defocus](cartoon_kit.md#focus-and-atmosphere-15d) use nine samples. Other frames use one.

The project uses the Compatibility renderer, no MSAA, no polygon antialiasing and no pixel snapping. 2D blending happens in display sRGB without linearization, which matches F0's color rule. `HOME` points into the temporary directory, so Godot's user data and shader cache never reach the account's Library or the repository.

## Install and probe on a worker

The pin is Godot **4.7.1.stable.official.a13da4feb**. The binary inside `Godot.app/Contents/MacOS/Godot` must have SHA-256 `ecc8da2d60100102cfca6e833d3860d7436b46ae062fa072ce89a6c95d664a3f`. This is the official macOS universal build, as shipped in `Godot_v4.7.1-stable_macos.universal.zip` on the [Godot release page](https://github.com/godotengine/godot/releases/tag/4.7.1-stable). Godot is MIT-licensed. The app bundle carries its own license and third-party notices. Aether does not redistribute it.

On a Farm worker, `zsh Prepare-Aether-Worker.command --cartoon` does all of this and checks the app signature too. See [Farm cartoon jobs](../farm/README.md#cartoon-jobs-aether-13--f4). By hand:

```sh
# Once per worker account, on its internal disk. No editor run and no project import are needed.
mkdir -p ~/Applications/aether && cd ~/Applications/aether
curl -LO https://github.com/godotengine/godot/releases/download/4.7.1-stable/Godot_v4.7.1-stable_macos.universal.zip
ditto -xk --noqtn Godot_v4.7.1-stable_macos.universal.zip . && mv Godot.app Godot-4.7.1.app
# Found automatically at this path. AETHER_GODOT overrides it; godot on PATH is used only when it is absent.

# From the repository root, in the Resonance environment
export PYTHONPATH="$PWD:$PWD/resonance/src"
uv run --frozen --project resonance python -B -m director.cartoon_godot probe
```

`probe` checks the binary hash and `--version`. It then renders a two-frame smoke picture: an opaque box that steps half the stage under a 50% white veil. Interior pixels must equal Director's reference rasterizer exactly. It prints the path, version, identity, smoke hash, decoder and host. Any mismatch exits 2.

**The worker must run Godot in a logged-in, unlocked GUI session with the display awake.** This Movie Maker adapter requires a visible window. `--headless` uses a dummy renderer that draws nothing. macOS stops drawing a hidden or occluded window, and Movie Maker keeps recording the stale image. The adapter uses a tiny always-on-top, borderless, non-focusing window and refuses any skipped draw. A plain SSH shell outside the console session, a locked screen or a sleeping display therefore fails with `skipped the draw … occluded` rather than returning wrong frames. Prefer one Godot render at a time on a worker. Overlapping windows can still occlude each other, which fails closed. Use `caffeinate -d` for long jobs. F4 decides how the Farm starts the process inside the console session.

## Commands for The Biscuit

These run from the repository root after `probe` passes. `frames()` prints one SHA-256 per raw frame.

```sh
set -eo pipefail
export PYTHONPATH="$PWD:$PWD/resonance/src"
py()     { uv run --frozen --project resonance python -B "$@"; }
godot_r(){ py -m director.cartoon_godot render "$@"; }
frames() { py -c 'import hashlib,sys; w,h,f=map(int,sys.argv[1:]); n=w*h*4
for i,b in enumerate(iter(lambda: sys.stdin.buffer.read(n), b""), f):
    assert len(b)==n
    print(i, hashlib.sha256(b).hexdigest())' "$@"; }
OUT=output/biscuit-godot; P=$OUT/check/picture.json

py -m director.preview examples/biscuit/library examples/biscuit/biscuit.json $OUT/check --check --aspect 16:9

# Full film, twice: identical hashes
godot_r $P 960 540 0 360 | frames 960 540 0 > $OUT/full.txt
test "$(wc -l < $OUT/full.txt)" -eq 360
godot_r $P 960 540 0 360 | frames 960 540 0 > $OUT/full-again.txt
cmp $OUT/full.txt $OUT/full-again.txt

# Fresh process for the close range [192, 264): every hash equals the full export's
godot_r $P 960 540 192 264 | frames 960 540 192 > $OUT/range.txt
sed -n '193,264p' $OUT/full.txt | cmp - $OUT/range.txt

# Shuffled single-frame seeks, each in its own process
: > $OUT/seeks.txt
for f in 220 168 359 0 167 236 96 330 192 263 95 341; do godot_r $P 960 540 $f $((f+1)) | frames 960 540 $f >> $OUT/seeks.txt; done
test "$(grep -cFxf $OUT/seeks.txt $OUT/full.txt)" -eq 12

# 1080p close-up, then an H.264 file to watch
godot_r $P 1920 1080 192 264 > $OUT/close-1080.rgba
ffmpeg -v error -y -f rawvideo -pix_fmt rgba -s 1920x1080 -r 24 -i $OUT/close-1080.rgba \
  -c:v libx264 -pix_fmt yuv420p -crf 12 $OUT/close-1080.mp4 && rm $OUT/close-1080.rgba
```

To watch the whole film, pipe the 960 × 540 render into the same FFmpeg command with `-s 960x540`. The tests run with `uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_godot -v`. Runtime tests skip when the pinned Godot is unavailable. Set `AETHER_REQUIRE_GODOT=1` to make that a failure on a worker.

## Local evidence

These results come from one local Mac: an Apple M2 with 16 GB, macOS 27.2.1, the built-in 1920 × 1080 display, an unlocked console session and Godot 4.7.1 as pinned. They are not remote worker evidence.

| Check | Result |
| --- | --- |
| Full 0:360 at 960 × 540 | 7.2 s wall time, including Godot startup, PNG writing and decoding. Two runs gave identical per-frame hashes. |
| Fresh-process 192:264 | 72 of 72 hashes equal the full export |
| 12 shuffled single-frame seeks | 12 of 12 equal the full export |
| Against the synthetic renderer | At most 43 of 518,400 pixels differ per frame at 960 × 540, all on shape edges (polygon ellipses, GPU fill rule). The 1080p close-up differs on 110–143 of 2,073,600 pixels per frame. Every frame is opaque. |
| 1080p close-up 192:264 | 72 frames in 6.0 s |
| 3840 × 2160 frames 220:222, larger than the display | 2 frames, opaque. 482 of 8,294,400 pixels differ from the reference, all on edges. |
| Smoke probe | Interior colors, including the 50% veil over both the background and the box, equal the reference exactly |

The first long run exposed the occlusion problem. After about 70 frames, macOS stopped drawing the background window and Movie Maker silently repeated the last image. The adapter now refuses such runs. The window stays on top and is small. A 64 × 36 window gives frames byte-identical to a full-size window.

## Unsupported input and limits

- Polygons must be simple. Exact consecutive repeats, including an explicit closing vertex, are collapsed when building the Godot scene. This removes zero-length edges such as the one introduced by SVG coordinate quantization in the park hedge. The prepared picture and Library pins retain the original vertices. Collapsed outlines, zero-area triangles and outlines whose nonadjacent edges touch or cross are refused before Godot starts. Godot's own triangulation check remains as a second guard.
- A picture may have at most 4,096 layers, because draw order uses Godot's `z_index` ranks. Unknown drawings or parents are refused before Godot starts. Any `ERROR:` line from Godot fails the render, as does a nonzero exit, a skipped draw or a wrong frame count. Any refusal exits 2 with `invalid:`. SIGTERM stops Godot and removes the temporary directory.
- Ellipses are 128-sided polygons, and edge pixels differ from the point-sampled reference. Compare poses, owners, order and interior colors across backends. Compare hashes only within one backend and identity.
- Godot stores 2D transforms in 32-bit floats. Poses agree with Director's double-precision evaluator to well below a pixel at 1080p.
- The stage viewport is sized independently of the window. The adapter checks every PNG's size.
- macOS only. The pin is the macOS universal binary. Another platform needs its own pin and evidence.
- A remote worker run, a cold-cache timing on a worker and a run from the worker account's console session are still pending. Use the [Farm cartoon job](../farm/README.md#cartoon-jobs-aether-13--f4) with `--backend godot` and the session requirements above.
