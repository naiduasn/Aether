# Aether

A small offline renderer for procedural films on Apple silicon. Write a Metal function that returns linear RGB for a point in the frame. Aether handles the GPU, shutter sampling, bloom, color processing and RGBA output.

[![A folded paper plane crossing a mountain lake under a ringed planet](docs/windward.jpg)](examples/windward)

*Windward, frame 558. One camera follows a paper glider from moonlit water to a fleet above the clouds.*

## Roadmaps

Each track has its own milestones and acceptance tests. Phase numbers describe the plan within a track and do not imply a joint release.

- [Aether · Rendering](docs/roadmaps/aether.md) — Reproducible frames, light transport, camera motion and the visual production of *The Last Drop*.
- [Resonance · Sound](docs/roadmaps/resonance.md) — Composition, procedural effects, spatial audio and mastering, starting with the *Windward* score.
- [Director · Timeline](docs/roadmaps/director.md) — A shared clock and named cues that keep picture and sound in sync.

## Render a scene

Use an Apple silicon Mac with the Xcode command line tools. Video export also needs FFmpeg with libx264. Run commands from the repository root.

```sh
git clone https://github.com/naiduasn/Aether.git
cd Aether
make preview
open output/Windward-preview.mp4
```

This renders all 36 seconds at 960 × 402. The first preview is silent. For the original soundtrack, install uv, run `make score` and repeat `make preview`. See the [film guide](examples/windward) for 4K export and verification.

## Examples

| Scene | Start here | What it demonstrates |
| --- | --- | --- |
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
