# Aether · Rendering

[All roadmaps](../../../README.md#roadmaps)

**Preview — 0.1 Foundation.** The [Metal host](../../../engine/aether.mm) renders [Orbit](../../../examples/orbit) and [Windward](../../../examples/windward). Each example supplies its own camera, geometry and shading. The renderer accumulates samples in half precision and writes graded RGBA8 frames. The separate 0.15 experiment leaves this preview unchanged.

**0.2 Core.** [First Light](../../../examples/firstlight/) demonstrates recoverable float32 Metal rendering, selective reuse and EXR readback. The [0.15 experiment](../../../examples/droplet/) supports building a recoverable production path. The 64-spp filtered result is our comparison baseline for a simplified droplet. The [0.3 sampling decision](../../../examples/radiance/#sampling-decision) covers a separate close-up with transmitted sunlight.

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

Start with a **60-second cut at 24 fps and 1920 × 804**. A ten-hour window on a 16 GB M2 allows 25 seconds per frame on average across 1,440 frames, including denoising and export. This is a planning budget. The isolated droplet is within budget. The [mixed 32 spp run](../../../examples/integration/TEMPORAL.md) samples the full timeline. The unattended cut remains unmeasured.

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

After Core, promote the selected experiment into reusable thin-lens, sky, rough-surface and dielectric shading functions. Export normals and albedo. Allow each segment to choose its bounce limit.

The 0.15 lighting uses a shadow approximation. Compare high-sample glint error against multiple independent reference seeds to estimate the noise floor. Test explicit direct sun sampling against the current split sky and disk, checking for double counting and rare bright paths. Treat focused caustics as a variance and runtime risk. Measure the cost and appearance of a sun-through-water caustic and check the glint and leaf on the moving shot. Compare higher sampling rates with the 64-spp baseline, evaluate guide quality, and repeat sustained timing with a GPU-bound workload.

**Proof** — Repeat the 0.15 focus clip through the production path. Match the accepted quality and cost. Check a lossless diffuse surface under uniform unit illumination for energy conservation within 1%.

**Decision for the fixed close-up.** The original 0.15 cost comparison failed. Matching quality across different lighting models was not established. Keep the 64-spp filtered 0.15 reference for its simpler shadow. For the [revised 0.3 baseline](../../../examples/radiance/#sampling-decision), use 1,024 samples per pixel with RGB filtering, retain raw EXRs and use 256 RGB for iteration. This is a shot-specific choice. It buys the [pool of light under the bead](../../../examples/radiance/proof/transmission.jpg) at 8.36 s/frame versus 2.42, within the 20 s allowance on this M2.

- [Motion measurements](../../../examples/radiance/proof/motion.csv) show graded glint residual change falling from 2.66 to 2.12 levels versus 256 RGB. The lossless Lambert test returned zero maximum error. The grade clips the glint core.
- The [4,096-spp stress test](../../../examples/radiance/proof/soak.csv) ran 141 frames in 1,802.12 seconds of Core time. The first and last 24 frames averaged 12.95 and 12.64 seconds. Filtering was excluded. Overnight throughput is still unverified.
- [Independent light maps](../../../examples/radiance/#if-the-contact-changes) varied by 0.447 graded levels at the contact. A new contact geometry took 1.37 seconds to rebake. Validate animated map updates and shutter sampling in 0.7 before using a moving drop.
- The new Core keys invalidate every 0.2 frame cache. Old files remain on disk.

### 0.4 · Cinema

[The Last Drop](../../../examples/lastdrop/) runs alongside Radiance. A double-precision CPU camera moves from an 8.8 mm focus distance to 36,500 km. Metal receives local coordinates. Camera, listener and droplet motion, pinhole projection and an illustrative impact marker can be exported without Metal.

**Proof** — [Watch the 60-second clay animatic](../../../examples/lastdrop/proof/journey.mp4) at 960 × 402 and 24 fps. The [precision control](../../../examples/lastdrop/proof/comparison.png) shows the opening with absolute and rebased float positions. All 1,440 shutter centres matched the exported transforms after float conversion, including 60 changes of origin. A fixed pole also suffices for this move. A separate [CPU test](../../../examples/lastdrop/remote.cpp) checks coordinate packing for a 1.35 mm separation 64 km from the pole. The terrain shader still uses pole-relative positions. See the example for decoded transition checks, costs and limits.

### 0.5 · Atmosphere

[Through the weather](../../../examples/atmosphere/) uses one sun and single-scattering sky for the Radiance close-up control and Cinema’s flight. A precomputed 3D volume replaces painted cloud bands. [Compare the same camera poses](../../../examples/atmosphere/proof/compare.jpg) and [inspect the metric bead control](../../../examples/atmosphere/proof/control.jpg).

**Proof** — [Watch frames 960–1439](../../../examples/atmosphere/proof/flight.mp4). The 20-second segment keeps all 480 poses and timestamps. Paired renders at 37 origin changes differed by at most two 8-bit levels. [Sea-level horizon errors](../../../examples/atmosphere/proof/sky.csv) were 0.185%, 0.467% and 0.566% at 5°, 20° and 60° solar elevation. Separate review probes reached 3.3% on low orbital limb chords.

**Carry forward** — World now covers upward rays below the cloud base and keeps one valley lighting model across frames 959–960. Review the hard ground shadows, distant tint and flat storm core. Integration needs a faster preview and a motion check for the cloud sparkle around 53 s. This silent segment took 26.76 s through mux on M2 after setup, already over the 20 s target for the whole preview with sound. See [assembly limits](../../../examples/atmosphere/#what-remains-before-assembly).

### 0.6 · World

[From gravel to cloud](../../../examples/world/) takes Cinema frames 432–1031 through a [height field](../../../engine/heightfield.metal) under the 0.5 sky. [Compare clay and World](../../../examples/world/proof/compare.mp4) and [isolate refraction and absorption](../../../examples/world/proof/water.jpg).

**Proof** — [Watch 25 seconds at 24 fps](../../../examples/world/proof/flight.mp4). All 600 centre poses matched. World carries the river through 959–960 and blends into Atmosphere through thin cloud. Frames 1016–1031 matched Atmosphere before encoding. Eight Metal probes include the corrected upward cloud interval. [The revised forest](../../../examples/world/proof/forest.jpg) separates rooted trunks and clustered crowns from the height field. Over frames 672–719, isolated bright pixels on the right fell from 6.40 to 0.46 per frame. Nine 48-frame inspections still showed ripple sparkle and some repetitive tree shapes.

**Carry forward** — Use World through 1015 and Atmosphere from 1016. Check the ridge softening in cloud and sharp snow shadows again in assembly. Budget roughly twice the original World cost for 0.8. On M2, the full render through mux rose from 101.02 to 214.56 s without contention and from 134.57 to 292.92 s with overlapping verification. Independent 13-pose trials also measured 2.00×. The 20 s whole-preview goal remains open.

Before final assembly, add a depth comparison for reflected rays around frames 552–600. The 120-step cap missed 3,448 of 28,623 bank hits in review. A 600-step probe missed 24 but added about 12% to the water-heavy window. Check the cost and streaks separately from right-bank sparkle. Include the worst camera coverage around frame 576 in the regression checks.

### 0.7 · Motion

[The Last Drop opening](../../../examples/motion/proof/flight.mp4) follows a volume-preserving profile from a moving wet face through pinch-off and accelerating fall. [Compare clay and Motion](../../../examples/motion/proof/compare.mp4) with the same camera. [Review the release against water in air](../../../examples/motion/proof/release.mp4) and [step through the neck](../../../examples/motion/proof/release.png). Both comparisons adapt the water-in-air panel of Matthieu Roché’s [Pinch-off in two-fluid systems](https://commons.wikimedia.org/wiki/File:Pinch-off_in_two-fluid_systems.webm), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The movie crops, scales, mutes and converts the footage to 24 fps. The strip uses consecutive source frames.

**Proof** — [Contact and the first ripple](../../../examples/motion/proof/markers.json) share (2, 0, 0) mm at frame 263, sample 526000. [Motion’s sampled trajectory](../../../examples/motion/#rebuild-the-splash-from-the-rendered-path) drives the slide, fall and splash in Resonance. Contact moves four frames later than clay. The centre crossing stays at 264, just 41.7 ms later. Compare Leaf’s final D at 263 and 264 against the new splash in stereo before locking the score. [Optics and wave controls](../../../examples/motion/#optical-and-contact-checks) isolate the bent vein and the first ring. Use Motion through 431 and World from 432. The next 24 raw frames match World exactly.

**Carry forward** — The nozzle footage shows overturning and satellite formation beyond this profile. Review the release at speed, the wet footprint and the transition to gravel. The blade uses a moving light approximation. Animated caustic maps and shutter sampling remain unverified. See [cost and handoff](../../../examples/motion/#cost-and-handoff) before assembly.

### 0.8 · Integration

Assemble the continuous journey using Director's frame ranges. Report the frame IDs, timeline revision and consumed cues for sound review. Keep standalone silent rendering available.

**Proof** — Time the full preview against the 20-second target. Check the water impact, storm and orbital silence. Estimate production cost from the measured time and frame count of each segment.

**Status — 0.8 preview measured. Production path and artistic review remain open.**

[Play The Last Drop](../../../examples/integration/proof/flight.mp4) · [Clay above Integration](../../../examples/integration/proof/compare.mp4) · [Rebuild and inspect the evidence](../../../examples/integration/)

**Picture proof.** Director’s [provisional timeline](../../../director/lastdrop.json) selects Motion [0,432), World [432,1016) and Atmosphere [1016,1440). Both raw overlaps match. The silent preview decodes to 1,440 consecutive 24 fps frames. The [sound handoff](../../../examples/integration/proof/sound.json) places first touch, piano and splash at 526000, one frame before centroid crossing. The [decoded review](../../../examples/integration/REVIEW.md) covers splash at 263, delayed thunder at 996, the PCM hush and AAC edge leakage, and the subtle limb crossing at 1324.

**Iteration.** The [take cache and sound experiment](../../../examples/integration/REVIEW.md) reused every part for a new sound revision and rendered only Atmosphere for an orbital shader edit. A warm effects edit reached a verified 60 s MP4 in 9.94 s including checks. A repeat took 67.99 s with 56.22 s in preflight. The take audit reads 2.1 GB and took 82 s cold versus 4.2 s warm. The published picture avoids that read. The 20 s target remains open, with a shader edit at 44.37 s. During development the two stages took 400.06 s for generation and 113.71 s for assembly under contention. A separate assembly took about 10 s. [Production estimates](../../../examples/integration/#joins-and-cost) remain planning models.

**Carry forward in 0.8**
- Review the three cloud brightness surges at 988–994, 999–1004 and 1007–1010 around thunder. Listening and artistic approval remain open.
- Reduce I/O variance on verified reuse and measure more picture edits against 20 s.
- [Core now renders selected frames of all three segments](../../../examples/integration/LINEAR.md) into recoverable float32 EXRs. [Three consecutive excerpts and a sustained M2 run](../../../examples/integration/TEMPORAL.md) compare spatial noise and motion at 4 and 32 spp. All 40 linear overlap pairs match at 4 spp. Review remaining glints, cloud surges, orbital shimmer, shutter and procedural filtering before choosing a sample count. Full-cut temporal quality and the overnight budget remain open.

### 1.0 · Production

Deliver the film, a 10-bit viewing copy, reproducible settings and a checker that accepts the project's actual duration and frame rate.

**Proof** — Complete the target cut unattended within ten hours. Demonstrate recovery from a separate forced interruption and verify frame cadence, audio sync and the final encoded image.

[Range recovery](../../../examples/integration/RECOVERY.md) plans 1,440 incoming frames and 40 overlap checks. A forced interruption at the Motion–World join recovered to the same five EXRs and three-frame HEVC movie as a clean run. [Renderer waits](../../../examples/integration/RECOVERY.md#bound-a-stalled-renderer) now default to 300 seconds per child. A second timeout anywhere in the range stops the default run for repair. The short join does not establish sustained GPU recovery or the unattended ten-hour target.

[First contact in HEVC Main 10](../../../examples/integration/DELIVERY.md) checks twelve consecutive graded EXRs against the decoded picture and exact stereo interval. The [standalone audit](../../../examples/integration/DELIVERY.md#recheck-an-existing-movie) connects a delivered join to both owners’ receipts and the pinned master after restart. A [matched SDR grade study](../../../examples/integration/GRADE.md) shows where the preview trim opens shadows and where both river encodes exceed delivery tolerance at the default CRF 10. [Retrying at CRF 8](../../../examples/integration/GRADE.md#retry-at-crf-8) passed both grades on the same 12 river frames without rendering again. Target-display review and the full delivery proof remain open. Deferred work continues in [#28](https://github.com/naiduasn/Aether/issues/28), [#29](https://github.com/naiduasn/Aether/issues/29), [#30](https://github.com/naiduasn/Aether/issues/30) and [#31](https://github.com/naiduasn/Aether/issues/31).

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
