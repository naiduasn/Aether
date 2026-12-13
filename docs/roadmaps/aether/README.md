# Aether · Rendering

[All roadmaps](../../../README.md#roadmaps)

**Preview — 0.1 Foundation.** The [Metal host](../../../engine/aether.mm) renders [Orbit](../../../examples/orbit) and [Windward](../../../examples/windward). Each example supplies its own camera, geometry and shading. The renderer accumulates samples in half precision and writes graded RGBA8 frames. The separate 0.15 experiment leaves this preview unchanged.

**0.2 Core.** [First Light](../../../examples/firstlight/) demonstrates recoverable float32 Metal rendering, selective reuse and EXR readback. The [0.15 experiment](../../../examples/droplet/) supports building a recoverable production path. The 64-spp filtered result is our comparison baseline for a simplified droplet. The 0.3 example uses raw 1,024 spp for the focus pull. Final film sampling remains open.

## Technology choices

Keep the existing Apple silicon renderer as the first production target. The new production path should coexist with the fast, standalone preview used by both examples.

| Area | Decision | Why |
| --- | --- | --- |
| Host and build | Keep C++17, Objective-C++ for Metal and Foundation, Apple Clang and Make. | Camera and scene math stay in C++. The macOS bridge owns GPU resources. A shader edit can still be tested without rebuilding the executable. |
| Rendering | Keep Metal compute kernels. Add analytic intersections, direct sun and sky sampling, and a bounded path tracer for close-up reflections and refraction. | The droplet needs internal light paths. Distant terrain and clouds can use cheaper methods under the same sky. |
| Sampling | Start with a counter-based integer hash of seed, frame, pixel, global sample index and dimension. Accumulate unclipped linear radiance in float32 across short command buffers. | Batching must preserve sample order. Compare a scrambled low-discrepancy sequence at equal wall time before changing the default. |
| Camera | Evaluate positions in double precision on the CPU. Pass camera-relative coordinates to Metal in float32. | The same journey spans millimeters and planetary distances. Local coordinates preserve small movements. |
| Frames | Store lossless, scene-linear OpenEXR frames with Rec. 709 primaries. Evaluate a lightweight writer against the OpenEXR C++ library using float RGB, normal and albedo round trips. | Keep preview builds dependency-light. Check licensing, auxiliary channels, readback and build cost before selecting the production writer. |
| Recovery | Give Aether a Python 3.12 driver for manifests, hashes, retries and frame ranges. Keep the native executable focused on rendering the requested range. | Local recovery works without installing Director or rendering audio. |
| Delivery | Keep FFmpeg and FFprobe. Use RGBA8 and H.264 for previews. Grade from EXR into a 16-bit intermediate, then encode HEVC Main 10 SDR. | The production route bypasses the current 8-bit [finish pass](../../../engine/finish.metal). Verify the decoded gradients and color tags. |

**Denoising experiment.** Run Open Image Denoise as a separate process over files during 0.15. Measure transfers, auxiliary images and processing on the M2. Keep the unfiltered result and record any unavailable backend. Adoption depends on cost and temporal quality.

**Rust decision.** Keep the Metal host and shaders. A future CPU-only terrain or simulation bake that repeatedly takes over a minute after profiling could justify a standalone Rust experiment. Compare end-to-end time and output against the best existing implementation, including file transfers. Keep Cargo optional.

## How the tracks connect

[Director](../director/README.md) owns the clock, duration, frame ranges and exact event times. The [preview host](../../../engine/aether.hpp) accepts integer fps. [Core](../../../engine/core.mm) and the First Light viewing copy use the numerator and denominator from the picture handoff.

Aether owns camera, glider, listener and source paths. In 0.4, export them from CPU math without initializing Metal. Director validates their timestamps, units and revision. [Resonance](../resonance/README.md) consumes the paths for spatial effects. Earlier tests can use small recorded fixtures.

For the [sunrise test](../director/README.md#windward-cue-map), evaluate the sun and daylight ramps relative to the cue. Keep flight, camera and gate effects on their own clocks. Compare the camera and glider transforms at identical shutter times before and after the edit. Pixel values should change with the light.

## Production target

*The Last Drop* follows a droplet from a leaf to a stream, rises through a valley and clouds, and ends with a planet echoing the opening composition. Keep the camera journey continuous across scales.

Start with a **60-second cut at 24 fps and 1920 × 804**. A ten-hour window on a 16 GB M2 allows 25 seconds per frame on average across 1,440 frames, including denoising and export. This is a planning budget. The isolated droplet is within budget. The rest of the film remains unmeasured.

**Iteration target.** Aim for a playable 960 × 402 preview with sound in under 20 seconds after an edit. Time from invocation through muxing with a warm build and local samples. Include regeneration of changed audio. Report cold-start time separately. This target applies to the simplified preview of the whole cut.

## Milestones

### 0.15 · Feasibility

[Droplet experiment, focus clip and M2 measurements](../../../examples/droplet/)

1. Keep *Windward* on its existing sampling and grading path. Check the [reference frames](#windward-reference-frames) before changing shared code.
2. Build an isolated droplet on a tilted leaf with an analytic sky, sun, thin lens, water index 1.33 and four bounces. Add only the sampling and float output needed for the experiment. Split the 1,024-sample reference into bounded passes with global sample indices.
3. Render at 16, 32, 64, 256 and 1,024 samples per pixel. Compare raw and denoised linear RGB error against the reference. Record elapsed time, peak memory, settings and artifacts. Inspect 48 consecutive frames of a focus change at the candidate settings.
4. Run the selected workload for 30 minutes. Compare early and late throughput before estimating an overnight render.

**Proof** — Target clean 1920 × 804 frames at 32–64 samples in 20 seconds per frame including denoising. Review highlights, leaf texture and flicker. If the test misses, reduce bounce scope, resolution or shot length and retest. Record the chosen configuration and tradeoffs before 0.2.

### 0.2 · Core

[Run the recovery proof and inspect the sunrise edit](../../../examples/firstlight/).

- Generalize the validated sampler, bounded accumulation, texture and buffer bindings. Carry rational fps through the host and compute each shutter time from its absolute frame index.
- Write each linear frame to a temporary file, validate it, rename it atomically and record its checksum. Recheck the file before skipping it on resume.
- Key each frame on scene and shader hashes, assets, camera, frame and shutter settings, seed, sampler, resolved visual cues and offsets, GPU, OS build and compile options. Record the full timeline revision for provenance. Keep audio-only changes and later grades out of the linear frame key.

**Proof** — Complete 1,024 samples per pixel. Interrupt and resume on the same machine and compare decoded linear pixel bytes with an uninterrupted run. Corrupt one frame and verify it regenerates. Retime the sunrise and invalidate affected frames. Change only a mix level and reuse all picture frames. Keep both [smoke tests](../../../tests/smoke.py) passing.

### 0.3 · Radiance

[Radiance focus pull, matched 0.15 comparison and M2 measurements](../../../examples/radiance/)

Use the resumable Core path for thin-lens shots with per-segment water limits, a sampled sky and solar disk, rough leaf and dielectric transport. Export signed first-hit normals and albedo alongside linear RGB. The example uses a static transmitted-light map. Revisit the solve before moving the contact line.

**Proof** — At 1920 × 804, 48 raw 1,024-spp frames took 230.73 s through verified EXR output on a shared M2. Glint RMSE against three independent seeds fell from .2063 at 64 spp with RGB filtering to .0710 raw at 1,024. Explicit disk sampling reduced rare bright paths on the leaf. Guides helped the leaf but increased whole-frame linear error. After grading, filtering at 1,024 spp reduced both glint and whole-frame error in the test still. The diffuse furnace returned unit radiance within 1%. The new shot fits the 20 s/frame budget. It costs more and has higher absolute linear error than 0.15 under different lighting. Keep that baseline reproducible, test filtered 1,024 in motion and repeat sustained timing before budgeting an overnight render.

### 0.4 · Cinema

[The Last Drop](../../../examples/lastdrop/) runs alongside Radiance. A double-precision CPU camera moves from an 8.8 mm focus distance to 36,500 km. Metal receives local coordinates. Camera, listener and droplet motion, pinhole projection and an illustrative impact marker can be exported without Metal.

**Proof** — [Watch the 60-second clay animatic](../../../examples/lastdrop/proof/journey.mp4) at 960 × 402 and 24 fps. The [precision control](../../../examples/lastdrop/proof/comparison.png) shows the opening with absolute and rebased float positions. All 1,440 shutter centres matched the exported transforms after float conversion, including 60 changes of origin. A fixed pole also suffices for this move. A separate [CPU test](../../../examples/lastdrop/remote.cpp) checks coordinate packing for a 1.35 mm separation 64 km from the pole. The terrain shader still uses pole-relative positions. See the example for decoded transition checks, costs and limits.

### 0.5 · Atmosphere

Once Radiance and Cinema agree on lighting and scale, use the same sky for illumination and the visible horizon. Add aerial perspective, cloud volumes with precomputed noise, and the orbital view.

**Proof** — Compare the horizon with a reference sky at three sun angles. Review a timed cloud-to-orbit sequence for flicker and discontinuities.

### 0.6 · World

Build terrain from height fields and render the stream with refraction and absorption under the established sky.

**Proof** — Follow the camera from the stream into the valley. Check 48 consecutive frames for terrain shimmer, drifting reflections and visible changes in detail.

### 0.7 · Motion

Start with a parameterized, volume-preserving droplet profile on the leaf. Animate the contact line, detachment, fall and impact ripples. Test the silhouette and refracted image before considering a fluid solver.

**Proof** — Compare the detachment with reference footage at normal speed and frame by frame. Check that the impact position and time match the first ripple.

### 0.8 · Integration

Assemble the continuous journey using Director's frame ranges. Report the frame IDs, timeline revision and consumed cues for sound review. Keep standalone silent rendering available.

**Proof** — Time the full preview against the 20-second target. Check the water impact, storm and orbital silence. Estimate production cost from the measured time and frame count of each segment.

### 1.0 · Production

Deliver the film, a 10-bit viewing copy, reproducible settings and a checker that accepts the project's actual duration and frame rate.

**Proof** — Complete the target cut unattended within ten hours. Demonstrate recovery from a separate forced interruption and verify frame cadence, audio sync and the final encoded image.

## Deferred

Treat the waterfall as a separate feasibility study. Keep the underwater passage brief for the first cut. Revisit native 4K path tracing after the measured budget supports it. General physics, mesh import, a scene graph and a custom denoiser need a demonstrated production use before entering the schedule.

## Windward reference frames

These SHA-256 digests cover raw RGBA8 bytes at commit `1c6114c` on Apple M2, macOS build `26B131`, Apple Clang 21.0.0 with the repository Makefile flags. Each frame was rendered twice at 320 × 134, two samples, shutter 0.52. Use matching environments for byte checks. Investigate differences on other systems with image comparisons before updating a reference.

```sh
make build/windward
for i in 0 445 513 558 705; do
  ./build/windward 320 "$i" "$((i + 1))" 2 - .52 | shasum -a 256
done
```

| Frame | SHA-256 |
| ---: | --- |
| 0 | `f1851e244fe2cc2b68251e6e3c2e7e2db21341c581cf79860faa513d63365e3a` |
| 445 | `44a3c0514af91a2b62cb95bde228653aea4081d9b6943263f176e34e3c2aff69` |
| 513 | `4ebcfb21704abc890d21334dfb083025531c3ea35c9f309357f61a3224d0f841` |
| 558 | `dfabf5fa6bcc4013f630069f216eb5a1e55b6a4955332667b8816614423fa8f0` |
| 705 | `581fbed635e9d96cf5c432785584a1d1fdbf1a20acbdcfc4115fb8c47b9ace8e` |
