# The Last Drop · recoverable scene frames

Previously, warming the preview cache left us with display-encoded RGBA8. Changing the exposure before the film curve meant rendering the scene again. Now we can recover just frame 589, leave the other 1,439 alone and try another exposure from the same float pixels.

![Two exposures of the same three linear frames](proof/exposure.png)

Frames 0, 589 and 1439. Top uses the tracked exposure. Bottom adds one stop before the curve. Both rows come from the same three 1920 × 804 EXRs. The [original silent preview](proof/flight.mp4) and its handoff remain separate.

## Reproduce on Apple silicon

From the repo root with Xcode command line tools and FFmpeg with 10-bit libx264. Use a fresh scratch directory. Only the inspection step needs OpenEXR and Pillow.

```sh
make build/core
mkdir -p build
work=$(mktemp -d "$PWD/build/linear.XXXXXXXX")
uv venv --python 3.12.9 "$work/env"
py="$work/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 OpenEXR==3.5.5 pillow==13.0.0
frames=(0 189 263 264 431 432 455 589 790 945 996 1015 1016 1031 1040 1324 1439)
CORE_TIMING=1 /usr/bin/time -l "$py" -m examples.integration.production "$work/cache" "${frames[@]}" > "$work/run.jsonl" 2> "$work/gpu.log"
/usr/bin/time -l "$py" -m examples.integration.production "$work/cache" "${frames[@]}" --batch 2 > "$work/warm.jsonl"
"$py" -m examples.integration.inspect_linear "$work/cache" "$work/run.jsonl" "$work/view" "$work/gpu.log"
ffprobe -v error -count_frames -show_entries stream=width,height,pix_fmt,nb_read_frames,r_frame_rate "$work/view/probe.mp4"
"$py" -m examples.integration.production "$work/cache" 589
"$py" -m examples.integration.production "$work/cache" 263 589 1015 1040 1439 --spp 16
"$py" -m unittest examples.integration.test_production tests.core tests.radiance examples.integration.test_cache examples.integration.test_integration examples.motion.test_motion
"$py" -m unittest discover -s tests -p 'test_director*.py'
make test
```

The [adapter](production.py) accepts absolute IDs, scale 1 or 2, 1–64 spatial samples per pixel and 1–2 samples per command buffer (defaults 2, 4 and 1). The [inspector](inspect_linear.py) expects the exact four-sample probe above. Its movie puts 17 widely separated poses back to back at 24 fps solely to time export. Do not use it for timing the story.

The last argument pairs GPU timings with fresh frames in render order. Use the JSONL and GPU log from the same invocation. The inspector writes `$work/view/linear.csv` and prints per-part means and wall-time ranges excluding the four outgoing frames. Repeated measurements will have different times. Omit the GPU log to inspect cached results without generating a timing table.

## What is linear here?

[Flight](../atmosphere/flight.metal) ends after cloud, surface and air composition. The preview appends its [original finish](../atmosphere/preview.metal) and grades each sample. The adapter returns `col` directly. Core accumulates Philox jittered rays in order in float32, divides once and writes uncompressed Rec.709/D65 FLOAT RGB scanlines. No preview pixels enter the renderer. White balance, exposure, vignette, film curve, clipping and display gamma happen only in the separate viewing pass, after averaging. It can therefore differ from the preview even at the same raster.

These are relative scene values. Motion uses authored bead sections, a canopy proxy and added sheen. World mixes a distance veil and simplified reflections. Atmosphere tints distant ground, projects approximate cloud shadows and uses an artistic cloud lighting model. The 600-step reflection cap, terrain and cloud footprints based on the original 1008-pixel focal length remain fixed. Doubling the raster increases ray density without doubling underlying procedural detail. The pinned camera supplies the tracked forward vector and floating origin at the shutter centre. There is no temporal sampling, lens blur, guided denoising or calibrated light transport claim.

## Recovery and checks

For a consecutive production range, [plan the cut and resume a verified render log](RECOVERY.md). The selected-frame commands above still emit individual receipts.

- The resolved Director revision must match the 0.8 pin. The adapter reads the SHA-pinned tracked camera and regenerates the Motion shapes, World code and mipmapped 128³ weather volume. Generated preview shader hashes still match all three published receipts.
- One writer per cache. Each stdout row names `cache/<key>/linear.exr`, its file and decoded pixel hashes, owner, ranges, revision and batch. A witness is the outgoing renderer evaluated at an incoming frame ID. Only the incoming image belongs in the cut. Both endpoints of each handle (432, 455, 1016 and 1031) matched byte for byte at production size. The [subsequent temporal experiment](TEMPORAL.md) checks all 36 interior pairs too.
- [Core](../../engine/core.py) keys the consumed picture track, actual shader, volume and packed pose, frame, raster, sampler, seed, spp, host, driver, adapter, format, OS build and renderer. Batch and later viewing choices stay out. Core changes invalidate earlier Core caches. Preview take keys remain intact. An EXR is fsynced, decoded, checked against GPU bytes and atomically replaced before its sealed frame record. Reuse rechecks the record, exact key, EXR structure, finiteness and both digests. This guards against accidental damage. It assumes trusted local storage. A crash can leave ignored temporary files. Recovery restarts an unfinished frame from sample zero.
- [Tests](test_production.py) stop their own subprocess before the second rename, reuse only the first frame and compare all seven EXRs to a fresh run at another batch size (960 × 402, 3 spp). A changed payload byte and a resealed stale seed force selective repairs. A separate 8× gain at the shader return scales every output component exactly on all three scenes.
- The OpenEXR reference binding reconstructed the exact planar pixel digest for all 21 files. Frame 0 peaked at 1.915 with 509 channel values above one. Frame 945 had 78,288 above one. At least 96.2% of components per image change on a round trip through half precision. The [ledger](proof/linear.csv) includes both hashes and counts.
- Sol independently checked 960 × 402 at 2 spp on frames 263, 432, 589, 1016 and 1439. After a forward grade, luma correlations with the corresponding decoded preview were 0.9988, 0.9948, 0.9822, 0.9955 and 0.9977. The worst mean absolute difference was 3.83 levels out of 255 on the river. All seven files reused, and a one-byte mutation at 589 regenerated the original hashes. This supports spatial agreement on five poses. It leaves sampling differences, compression and temporal continuity open.

## Cost on Apple M2

macOS build 26B131, Apple clang 21, Metal 3.2 safe math, seed 15, 1920 × 804, one sample per dispatch. Other verification overlapped some measurements. The sample deliberately includes expensive joins and cloud, with little open space. These means are sensitive to pose selection, system load and warm compiler caches.

| 4 spp, delivered IDs only | Poses | Mean GPU s | Mean wall s | Wall range s | Film frames |
|---|---:|---:|---:|---:|---:|
| Motion | 5 | 2.56 | 3.23 | 2.56–5.44 | 432 |
| World | 7 | 2.66 | 3.31 | 1.44–5.50 | 584 |
| Atmosphere | 5 | 2.23 | 2.88 | 1.04–3.81 | 424 |

**Measured.** Including four extra witnesses, 21 fresh outputs took 67.02 s process wall with 52.88 s summed GPU pass time. Wall includes host launch per frame, volume upload and mips, compile, render, EXR write, readback and receipts. Per-row wall excludes shared startup. A second run with two samples per batch verified and reused all 21 in 1.96 s. A prior run with overlapping checks took 76.51 s and produced identical pixels. Each EXR is 18,537,403 bytes. Budget 26.69 GB for 1,440 plus 0.74 GB for 40 witnesses, before retries, variants and viewing media.

The first 16 spp probe overlapped other work and took 67.19 s including startup. All five frames passed reference readback. It used the same host, kernel and scene before the Python request packing was consolidated. The independent review repeated the probe on a quiet M2 and bracketed it with two 4 spp runs.

| Frame | First run (s) | Quiet rerun (s) | Projected from quiet 4 spp (s) |
|---|---:|---:|---:|
| 263 | 8.29 | 8.28 | 8.29 |
| 589 | 12.26 | 10.92 | 10.96 |
| 1015 | 29.54 | 20.09 | 20.08 |
| 1040 | 11.86 | 11.84 | 11.88 |
| 1439 | 4.97 | 2.22 | 2.25 |

The quiet rerun supports linear GPU scaling to 16 spp on these five poses. Cloud frame 1015 fell below 25 s in that run. The planning target applies to the film average. Three of the five Atmosphere poses in the 4 spp ledger fall within frames 1016–1040, so this sample gives little evidence about the time spent in open space.

A warm EXR reread, NumPy viewing transform, RGB48 pipe and FFmpeg 9.0.2 libx264 fast CRF 17 encode through flush took **1.82 s for 17 frames**. ffprobe decoded 17 frames of 1920 × 804 yuv420p10le at 24 fps. The separate audit and contact sheet are excluded. Ten-bit output alone does not establish a mastered colour transform. The nonconsecutive poses also have different compression behaviour from a continuous move.

**Estimate only.** Weighting the three 4 spp means by delivered frame count gives 4,550 s wall including 3,606 s GPU. Holding the residual fixed, scaling GPU by spp/4 and adding 154 s for viewing gives 1.31 h at 4 spp, 4.31 h at 16, 8.32 h at 32 and 16.33 h at 64. These estimates exclude extra handles, filtering, motion blur, retry and thermal allowances. The five higher-sample measurements do not validate linear scaling across the film. No sample count is approved. See the [consecutive shots and sustained workload](TEMPORAL.md) for the follow-up. The ten-hour target remains unproven. The 20 s preview goal and artistic review also remain open.

**Credits.** Aether Core, Cinema, Motion, World and Atmosphere supply the renderer, camera and scene. Director supplies the existing schedule. Sol ran the independent small-raster verification. OpenEXR, NumPy, Pillow and FFmpeg/libx264 supplied readback and viewing tools. All images are procedural.
