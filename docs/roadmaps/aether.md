# Aether · Rendering roadmap

[All roadmaps](../../README.md#roadmaps)

**Current baseline — 0.1 Foundation.** The [Metal host](../../engine/aether.mm) renders [Orbit](../../examples/orbit) and [Windward](../../examples/windward). Each example supplies its own camera, geometry and shading. The renderer accumulates samples in half precision and writes graded RGBA8 frames. The milestones below are planned.

**First priority — 0.2 Core.** Make a long render repeatable and recoverable. Then work on the macro lens and lighting in parallel with the full camera move.

## Production target

*The Last Drop* follows a droplet from a leaf to a stream, rises through a valley and clouds, and ends with a planet echoing the opening composition. Keep the camera journey continuous across scales.

Start with a **60-second cut at 24 fps and 1920 × 804**. A ten-hour window on a 16 GB M2 allows 25 seconds per frame on average across 1,440 frames, including denoising and export. This is a planning budget. The cost of path tracing on this scene is still unknown.

## Milestones

### 0.2 · Core

- Give shaders deterministic pixel, frame, sample and seed inputs. Accumulate in float32 across bounded GPU passes and support textures and larger scene buffers.
- Write linear HDR frames before applying a scene-specific look. Save completed frames with settings so interrupted jobs can safely resume.
- **Proof** — Run 1,024 samples per pixel on a test frame. Interrupt and restart a sequence on the same machine. Compare the linear frames byte for byte with an uninterrupted run. Keep both existing examples passing [smoke tests](../../tests/smoke.py).

### 0.3 · Radiance

After Core, implement a thin lens, sun and sky sampling, rough surfaces and dielectric reflection and refraction. Export normals and albedo for an external denoiser. Allow each segment to choose its bounce limit.

**First experiment** — Put a water droplet on a tilted leaf under an analytic sky. Start with four bounces and a water refractive index of 1.33. Render at 16, 32, 64, 256 and 1,024 samples per pixel. Compare raw and denoised results with the 1,024-sample reference, recording error, render time, denoising time and peak memory.

**Proof** — Aim for a clean 1920 × 804 result at 32–64 samples in 20 seconds per frame including denoising. Inspect a 48-frame focus change for shimmer, unstable highlights and lost leaf detail. If it misses budget, test limiting multi-bounce lighting to the macro sequence before increasing production scope.

### 0.4 · Cinema

Start alongside Radiance after Core. Evaluate the camera path in double precision on the CPU and position geometry relative to a local origin. Keep camera position, direction, focus and exposure continuous when changing coordinate systems.

**Proof** — Render the full move at 960 pixels wide with simple materials. Inspect every scale transition for jumps, jitter and changing silhouettes. Check the opening and closing compositions together.

### 0.5 · Atmosphere

Once Radiance and Cinema agree on lighting and scale, use the same sky for illumination and the visible horizon. Add aerial perspective, cloud volumes with precomputed noise, and the orbital view.

**Proof** — Compare the horizon with a reference sky at three sun angles. Review a timed cloud-to-orbit sequence for flicker and discontinuities.

### 0.6 · World

Build terrain from height fields and render the stream with refraction and absorption under the established sky.

**Proof** — Follow the camera from the stream into the valley. Check 48 consecutive frames for terrain shimmer, drifting reflections and visible changes in detail.

### 0.7 · Motion

Use the droplet optics and water surface to animate the contact line, detachment, fall and impact ripples.

**Proof** — Compare the detachment with reference footage at normal speed and frame by frame. Check that the impact position and time match the first ripple.

### 0.8 · Integration

Assemble the continuous journey. Export frame ranges and event times for sound review. Keep standalone silent rendering available.

**Proof** — Screen the entire preview with sound. Check the water impact, the storm and the transition to silence against their agreed cues. Time representative frames from each segment and estimate the full production cost.

### 1.0 · Production

Deliver the film, a 10-bit viewing copy, reproducible settings and a checker that accepts the project's actual duration and frame rate.

**Proof** — Complete the target cut unattended within ten hours. Demonstrate recovery from a separate forced interruption and verify frame cadence, audio sync and the final encoded image.

## Deferred

Treat the waterfall as a separate feasibility study. Keep the underwater passage brief for the first cut. Revisit native 4K path tracing after the measured budget supports it. General physics, mesh import, a scene graph and a custom denoiser need a demonstrated production use before entering the schedule.
