# First Light · Aether 0.2

[![Frame 514 with sunrise at 21.40 seconds on the left and 21.10 on the right](proof/edit.png)](proof/dawn.mp4)

[Watch the 72-frame sunrise](proof/dawn.mp4) · [Recovery tests](../../tests/core.py) · [Core roadmap](../../docs/roadmaps/aether/README.md)

Move sunrise 300 ms earlier and the disk clears the saddle sooner. The camera, trees and wave clock stay put. The image above compares frame 514 of two viewing copies. The [example shader](lake.metal) samples a repeating R8 mountain profile and reads pine positions from a float buffer. It uses the Windward cue sheet as a clock for a new landscape. The reflected disk breaks into bright streaks as the water moves.

Preview still goes straight to graded RGBA8. Droplet could save raw floats for one experiment. Core can now retain unclipped float32 frames, recognize which exposures depend on a cue edit and recover an interrupted range without rerendering completed work.

## Render from the repository root

Use Apple silicon, a macOS SDK and device supporting Metal 3.2, Apple Clang, Make and Python 3.12. The commands use uv for Python. Substitute python3.12 for `uv run --python 3.12 python` if installed. Only the viewing copy requires FFmpeg with EXR and libx264.

```sh
make build/core
work=$(mktemp -d)
py() { uv run --python 3.12 python -S "$@"; }
py director/timeline.py director/windward.json --export "$work/base"
py director/timeline.py director/windward.json --set sunrise 21.10 --export "$work/early"
picture() {
  handoff=$1
  shift
  py -m engine.core examples/firstlight/scene.json "$work/$handoff/aether.json" \
    director/windward.json "$work/cache" "$@"
}
picture base 478 550 > "$work/base.jsonl"
py examples/firstlight/view.py "$work/cache" "$work/base.jsonl" "$work/dawn.mp4"
picture base 478 550 --mix .2 > "$work/mix.jsonl"
picture base 468 480 > "$work/before.jsonl"
picture early 468 480 > "$work/after.jsonl"
picture early 514 515
picture base 521 522 --width 1920 --height 804 --spp 1024
py -m tests.core -v
make test
```

Interrupt the picture command and repeat it with the same cache and a fresh log. Each complete invocation prints one JSON line per frame including hits. The viewer checks the requested frame count, order, shared settings, provenance and EXR checksums before calling FFmpeg. Overwrite the log with `>` when resuming. Appending with `>>` repeats previously completed frames and fails validation. Frame ranges are half-open. Defaults are 640 × 288, 64 spp, batch 8, seed 15, camera offset zero, shutter 1/2 centered in the frame. The viewing copy clips highlights and applies a display power of 1/2.2. The EXR stays scene-linear with Rec. 709 primaries and D65 white.

## What gets reused

- [Core](../../engine/core.py) reads a trusted v1 Aether export and the full source timeline. It refuses warnings, including the 21.90 edit, and checks the clock and the selected event-linked smoothstep against its offsets. The scene selects one ramp, here `light.daylight`. Only this input drives lighting. The source hash records the supplied revision. Director v1 cannot authenticate the association between source and export. Keep them together.
- Exact fractions classify the shutter as before, after or intersecting the ramp. The first two states are constants. Intersecting frames key on the event, exact resolved endpoints and offsets. The host computes exposure start from the absolute index in double precision. Metal adds dimension 2 times the exposure length in float32. The ramp uses a separately rebased phase. Time precision is limited by float32 in the shader.
- [Philox4x32-10](../../engine/core.metal) takes pixel, absolute frame, global sample and dimension block in four separate words, with the seed as key. Dimensions 0 and 1 jitter the pixel and the example uses 3 for water. Each pixel has one writer, a persistent float32 sum and one final division. Each command contains 1–8 samples per pixel. Pass size changes scheduling only.
- The directory name hashes the frame inputs including raw scene, shader, texture and buffer bytes, camera, dimensions, fps, shutter, seed, spp, sampler, kernel, host executable, driver and format implementation, GPU name and registry ID, OS build, Clang flags and Metal options. Even whitespace changes to hashed files invalidate entries. Rebuild with `make -B build/core` after changing compiler flags.
- Each directory holds `linear.exr`, `frame.json` and receipts by provenance digest. The creator record and receipts retain timeline and handoff SHA-256, edit, requested range, batch, grade and mix. Mix and grade are downstream metadata. Core performs no audio work. Each file is flushed, synced and renamed within its directory. Before EXR rename, the decoded float bytes must match the GPU output. Resume checks the key, canonical format, dimensions, offsets, finite components and both file and decoded SHA-256. A missing or invalid record causes a fresh render. A kill can leave an ignored temporary file. Recovery is per frame on one local machine, with one driver per cache. No mid-frame checkpoints or power-loss guarantee.

## Measurements

Apple M2, macOS build 26B131, Apple Clang 21.0.0, safe Metal math. Single wall-clock runs with warm tools include invocation, shader setup, transfers, validation and publication. These timings describe this stylized scene.

| Work | Result |
| --- | --- |
| 1920 × 804 frame 521 at 1,024 spp | 128 passes in 1.832 s. Batch 7 took 1.852 s and produced the same 18,537,403 bytes. Verified mix-only hit in 0.169 s. |
| Frames 478–549 at defaults | 5.652 s through EXR publication. Mix-only reuse 72/72 in 0.781 s. Verified viewing encode 0.630 s, byte-identical to the committed clip. FFprobe reported 72 frames at 24 fps in 3 s. |
| Viewer recovery check | A 33-row interrupted log and a 144-row appended log previously encoded as 1.375 s and 6 s. Both now fail before encoding. A complete 72-row log produces the 3 s clip. |
| Forced stop during frame 521, 1920 × 804, 1,024 spp | Restart at batch 7 reused 520 and completed 521–522 in 3.564 s. All three decoded frames and EXR checksums matched a separate uninterrupted batch 8 run (5.156 s). Replacing one finite component rebuilt only 521. |
| Forced SIGKILL just before second EXR rename, 128 × 56, 1,024 spp | Frames 520–522 took 0.329 s uninterrupted. Resume reused 520 and regenerated 521–522. All decoded bytes matched. Batch 1, 7 and 8 matched on 521. Changing one finite float rebuilt only 521. |
| Sunrise 21.40 → 21.10, frames 468–479 plus 560 | 468, 469 and 560 reused. Exactly 470–479 changed decoded pixels. Mix, grade and an actual sound.gong source offset edit each reused all 12 tested frames. |
| Absolute shutter, frame 514 alone and in range | 24, 24000/1001 and 30000/1001 matched solo bytes and stayed within 2 µs of the sampled time. FFprobe confirmed 3 frames at 24000/1001 in 0.125125 s. |

Decoded SHA-256 for full-size frame 521 is `f1b707eef1b64763b22b3b92550c25f6e4185d613d31af086355b0fbd72c155d`. [Test output](proof/tests.txt) includes the smaller control digests. Both preview smoke scenes and all five [Windward references](../../docs/roadmaps/aether/README.md#windward-reference-frames) matched before and after.

## EXR choice

Use the [small standard-library writer](../../engine/linear.py) for this fixed uncompressed scanline layout. It has no external build or runtime dependency. The reader deliberately accepts only our canonical layout. Use OpenEXR C++ for general files or if compression or read throughput becomes important. No library source is bundled. The optional C++ comparison uses installed OpenEXR 3.4.2 (BSD-3-Clause) and Imath headers.

```sh
exr=$(brew --prefix openexr)
imath=$(brew --prefix imath)
time clang++ -std=c++17 -O3 -I"$exr/include/OpenEXR" -I"$imath/include/Imath" \
  tests/exr.cpp -L"$exr/lib" -lOpenEXR -o build/exr-test
py -m tests.exr
```

The [fixture](../../tests/exr.py) exercises nine FLOAT channels at 1920 × 804 including HDR RGB, signed normals and albedo. Both files were 55,585,858 bytes. Python wrote in 36 ms and read with structural, finite and checksum checks in 204 ms. The [C++ probe](../../tests/exr.cpp) built in 396 ms, read the Python file in 21 ms, wrote in 62 ms and read its own in 12 ms. These buffered I/O timings exclude fsync and process launch. C++ reads omit the Python checksum and finite scan. Both decoded payloads matched the original SHA-256 `28bbdfca8b1874633ee8e9bb2685e668862d8b34cd303606edbdbe034ebdf30c`. Production emits RGB only. The extra channels exercise storage for future work.
