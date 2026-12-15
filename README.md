# Aether

**Imagine it. Direct it. Render it.**

Aether is a programmable film renderer for Apple silicon. Our goal is to give a single creator the tools to direct an entire film, from the first camera move to the final note of the score.

[![A folded paper plane crossing a mountain lake under a ringed planet](docs/windward.jpg)](examples/windward)

*Windward, frame 558. One camera follows a paper glider from moonlit water to a fleet above the clouds.*

## Mission

> To democratize cinematic filmmaking by giving every imagination the power of a production studio.

Making a film means revising it. Imagine watching *Windward* and deciding the sun should rise three seconds later. You want the orchestra to follow the light, while the glider flies exactly the same path. We want a filmmaker to be able to make that precise change, review it and reproduce it.

## Vision

> A world where the distance between imagining an extraordinary film and creating it is limited primarily by creativity.

We're building toward a workflow where filmmakers can direct through code, collaborate with AI agents and keep control of every creative decision. A world built for one shot should still be there for the next scene, episode or film.

Three principles guide that work.

- **Keep creative decisions editable.** Let creators revise a lens, a performance or a musical phrase while preserving the choices they love.
- **Make ambitious shots accessible.** Start on a personal computer, preview locally and spend rendering time where it matters on screen.
- **Prove the technology through finished films.** Judge each new capability by what it lets a filmmaker show and what it helps an audience feel.

## Aether today

The current engine renders procedural scenes offline. Write a Metal function that returns linear RGB for a point in the frame. Aether handles the GPU, shutter sampling, bloom, color processing and RGBA output.

You can render [Windward](examples/windward) and rebuild its [original score](examples/windward/music) locally. The [Resonance audio engine](resonance) also powers [Lantern](examples/lantern), a 12-second cue with its own arrangement. [Director](docs/roadmaps/director/) tracks timing separately.

## Roadmaps

The five tracks can develop in parallel and ship independently. Each roadmap separates current capabilities from planned work.

The [Aether 1.3 animation roadmap](docs/roadmaps/animation/) follows the first 15-second cartoon through reusable character motion, two-actor scenes and a five-minute short. Godot solves character motion and ThorVG draws the selected 2D takes on the Farm.

| Track | Owns | First milestone |
| --- | --- | --- |
| [Aether · Rendering](docs/roadmaps/aether/) | C++ and Metal rendering, motion paths and a Python recovery tool | [0.15 · Droplet benchmark](examples/droplet/) and [0.2 · Recoverable renders](examples/firstlight/) |
| [Resonance · Sound](docs/roadmaps/resonance/) | Python composition, signal processing and mastering | R0.7 · Studio: music, effects, ambience and reverb stems that sum to the mix, with loudness, peak, balance, mono and tail checks after encoding. [R1.0 · The Last Drop soundtrack preview](examples/lastdrop/production.md) |
| [Director · Timeline](docs/roadmaps/director/) | The project clock, named events and revisioned JSON exports | D0.1 · Map the sunrise cue and identify which actions follow it |
| [Render Farm · Workers](docs/roadmaps/farm/) | Remote jobs, Mac workers, recovery and verified delivery | [W0.1 · Connect a Mac](farm/README.md), [W0.2 · Return a verified movie](farm/README.md#render-on-another-mac), [W0.3 · Reuse and resume](farm/README.md#reuse-inputs-and-resume-transfers) and [W0.4 · Recover work](farm/README.md#queue-retries-and-recovery) |
| [GPU Performance](docs/roadmaps/gpu/) | Single-Mac Metal profiling, throughput and concurrency | [G0.1 · Measure the production path](docs/roadmaps/gpu/) and G0.2 · Compare 1, 2 and 4 render processes |

The first shared test for picture, sound and timing moves the *Windward* sunrise from 21.40 to 21.90 seconds. The light and orchestra should move together while the flight path and earlier tower passes stay fixed. Render Farm's first end-to-end test sends a Director project to another Mac and retrieves a checked, scored MP4.

Each track documents the evidence needed to pass. Rust remains optional for future workloads with a measured need.

## Render a scene

Use an Apple silicon Mac with the Xcode command line tools. Video export also needs FFmpeg with libx264. Run commands from the repository root.

```sh
git clone https://github.com/naiduasn/Aether.git
cd Aether
make preview
open output/Windward-preview.mp4
```

This renders all 36 seconds at 960 × 402. The first preview is silent. For the v1 soundtrack, install uv, run `make score` and repeat `make preview`. The [music guide](examples/windward/music/) includes the original mix and matched excerpts. See the [film guide](examples/windward) for 4K export and verification.

## Examples

| Scene | Start here | What it demonstrates |
| --- | --- | --- |
| [The Last Drop](examples/integration) | [Play the silent preview](examples/integration/proof/flight.mp4) | A continuous minute from a bead on a leaf to orbit, assembled on Director’s clock |
| [Orbit](examples/orbit) | [orbit.metal](examples/orbit/orbit.metal) | A planet made from one shader, with no CPU animation data |
| [Windward](examples/windward) | [flight.metal](examples/windward/flight.metal) | A continuous camera move, animated folded geometry, ocean reflections, volumetric clouds and an orchestral score |

## Build your own scene

Copy `examples/orbit` to `examples/your_scene`. Update the shader paths, aspect ratio and frame rate in `main.cpp`. Run `make build/your_scene`. Metal files load at runtime, so shader edits take effect on the next invocation. Add the folder name to `SCENES` in the Makefile to include it in the default build.

Each scene supplies a `SceneData` struct and a shading function.

```metal
struct SceneData { uint unused; };

float3 shade(float2 uv, float t, constant SceneData& data) {
    float glow = exp(-8. * length(uv - .1 * float2(cos(t), sin(t))));
    return glow * float3(.1, .6, 1.);
}
```

The origin is the center of the frame. Positive Y points up and one unit spans the frame width. Time is measured in seconds at the current shutter sample. For CPU animation, register a callback in [Scene](engine/aether.hpp) and match the Metal layout in up to 4096 bytes. [Windward's entry point](examples/windward/main.cpp) shows how to send 112 glider poses.

## Render individual frames

```sh
make
./build/orbit 1280 0 1 4 - | ffmpeg -v error -y -f rawvideo -pix_fmt rgba \
  -s 1280x720 -i pipe:0 -frames:v 1 orbit.png
```

The arguments are width, first frame, exclusive end frame, samples per frame, output path and optional shutter fraction. Use `-` for stdout. Height is rounded to the nearest even pixel. Each dimension must be 64–16384 pixels and fit GPU memory. Choose 1–128 samples and a shutter fraction between 0 and 1. The default is 0.48. Output is uncompressed, row-major RGBA8 with no header. Progress goes to stderr.

## Inside the renderer

1. [The Objective-C++ host](engine/aether.mm) compiles the [shared math](engine/base.metal), scene files and compute kernels as one Metal library.
2. [The sample kernel](engine/sample.metal) evaluates jittered pixels across the shutter interval and accumulates linear values into an RGBA16Float texture.
3. [The finishing pass](engine/finish.metal) downsamples six bloom levels, adds horizontal streaks, applies tone mapping and grain, and writes RGBA8.

Each scene implements its own geometry and lighting. The engine currently targets Metal and has no general mesh importer or path tracer.

Run `make test` with Python 3 and a Metal device to exercise both scenes, frame repeatability, output modes and invalid arguments.

## Credits

The Windward example uses [VSCO 2 Community Edition samples](examples/windward/music) under [CC0](examples/windward/music/LICENSE-VSCO.txt). The samples are downloaded separately. No license has been selected for Aether or the original example code.
