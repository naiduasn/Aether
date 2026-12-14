# The Last Drop · can the Core render move to CUDA?

This is a bounded feasibility kit. It does not change the Metal path. It renders the scene that [production.py](../production.py) generates on a different backend and checks the result against Metal. The [benchmark guide](BENCHMARK.md) covers the matched benchmark. **NVIDIA build, runtime, parity and speed are all unverified until someone measures them on an NVIDIA card.** The first target is an **RTX 4000 Ada (sm_89)**.

![Frame 998 at 960 × 402, 2 spp, seed 15: Metal on M2 (top), the lowered scene on CPU (middle), graded difference × 8 (bottom)](proof/before-after-998.jpg)

*Before and after: frame 998, the storm-side World pose (960 × 402, 2 spp, seed 15). Top is Core on the M2's Metal GPU. Middle is the same generated scene, lowered by this kit and run on the M2 CPU. Bottom is the graded difference × 8. The faint contour bands are ±1 8-bit level in fog. They stay within the gates below.*

## What the kit does

1. **Generate.** [backend.source](backend.py) builds exactly the Metal bytes that production.render passes to Core: `flight(scene(part)) + RETURN + core.metal`. A test checks this byte for byte. Nothing in the scene is copied.
2. **Lower.** [lower.py](lower.py) converts that Metal source into C++ for [msl.h](msl.h). The conversion is narrow and checked:
   - Preprocessor branches are resolved in source order. Only `#define`, `#if`, `#ifdef`, `#ifndef`, `#elif`, `#else`, `#endif`, `#error` and `#include <metal_stdlib>` are accepted. A live `#error` stops the build. Comments on directive lines are dropped. `#ifdef`/`#ifndef` take one bare name, and `#else`/`#endif` take no trailing text. `#define` accepts only a bare flag, a decimal integer or an alias of a name the scene or msl.h defines. `#define X 1e-3`, `#define X erf(1.)` and expressions are rejected.
   - An unsuffixed float literal gets an `f` suffix, because Metal has no double type. Constructs that rely on `half` or `double`, simdgroup functions or atomics, unknown attributes, function-like macros or unbalanced braces are rejected.
   - Every free function call must be a Metal builtin that msl.h implements, or a function, struct or macro defined in the scene. A missing builtin such as `erf` is an error. It never silently binds to a double C function.
   - Swizzles become `.sw<…>()` values or `.ref<…>()` lvalues. A struct field spelled like a swizzle (`Bead.a`) remains a field.
   - A scalar or scalar-aggregate `constant` at file scope becomes `__device__ const` (CUDA) or `static const` (CPU). A vector or matrix constant (`sun`, `beta`, `solar`, `mist`, `strike`) becomes an inline accessor `msl_constant_NAME()` that returns the same FP32 expression. No `__device__` global then needs a non-trivial constructor, which nvcc rejects or initializes dynamically. The lowering rejects a vector constant whose name is redeclared, used as a field or already taken by an accessor, and a declaration of several vector constants. CPU frame 998 is byte-identical before and after. Address-space qualifiers are removed. `kernel` and every scene function become `MSL_SCENE` functions (device-only under CUDA, because they read `__device__` globals).
   - Core's own `render` kernel, `block` (Philox4x32-10) and `random01` are lowered unchanged. That keeps Core's counters, jitter arithmetic, sample order, accumulation in the output buffer between dispatches and the single final divide.
3. **Compile.** [host.cu](host.cu) is one host source with two separate builds. `nvcc -x cu` produces the CUDA backend. `clang++ -x c++` produces the CPU smoke backend, which uses one thread per scanline stripe. The CUDA executable exits if there is no device. The two backends never fall back to each other, and the driver checks that the identity line names the requested backend. Builds are cached per part in a sealed record covering the backend, compiler argv, toolchain version, Metal digest, lowered source, lower.py, msl.h, host.cu and machine. Every new build runs `--selftest` (below) before it is accepted.
4. **Render and publish.** [backend.render](backend.py) follows production.render's schedule. It accepts absolute IDs, sends outgoing witnesses before incoming frames and requires exact equality across each handle. The 64-byte pose is `production.pose`. The 128³ R8 volume is production's `noise()`. The stdin request carries the raster, frame, seed, spp, batch (1 or 2 samples per dispatch) and 24/1 fps. stdout carries the identity line, then planar B, G, R float32 scanlines. Frames go through Core's unchanged `publish_frame`, `publish_json` and `cached`, which perform fsync, decode, round-trip comparison, atomic rename and sealed reuse checks.

### Sealed keys and namespace

Each frame key includes `namespace: aether-cuda-feasibility/1`, `backend`, the renderer identity line, the executable digest and the full build spec. On CUDA, the identity line records the device name, UUID and compute capability, plus `nvidia=`, the installed kernel driver build (for example 570.124.06) from `/proc/driver/nvidia/version`. It also records `driver_api=`, the CUDA API level that driver supports (`cudaDriverGetVersion`, for example 12080, which does not identify the build), the runtime version and the nvcc version. The host exits if it cannot read the driver build. Each run asks a cached build's executable for `--identity` again before any frame lookup. A changed device, driver or runtime re-runs the self-test, reseals the build with `reidentified` and re-keys every frame. A host that cannot answer fails the run. The build spec covers the full compiler argv (including flags and `-arch`), the toolchain version, Metal, lowered source, lower.py, msl.h and host. The key also includes the generated Metal shader digest, which is the same `shader` value Metal keys use, plus the adapter (production.py), kit, Core driver, EXR format, volume, pose, part and frame. It also records the picture track, fps, raster, channels, seed, spp, sampler, shutter and OS. Batch stays in provenance, as in Core. Use a separate cache directory per backend. Metal and kit keys cannot collide. A record whose sealed key differs in any field is re-rendered.

### FP32 and the sampler

- **Arithmetic.** Both backends use FP32 without fast math or FMA contraction. CUDA uses `--fmad=false -prec-div=true -prec-sqrt=true -ftz=false`. The CPU uses `-ffp-contract=off -fno-fast-math`. Each scalar builtin calls the `f` C function. Transcendentals are not bit-exact with Apple's, so the comparisons use tolerances.
- **`mix`.** It evaluates as `fma(t, y, fma(-t, x, x))`, which is exact at both endpoints. With the textbook `x + (y − x)·t`, the World witness and Atmosphere incoming frame at 1016 differed on the CPU. With the explicit FMA expression, the CPU and Metal each produce identical pixels on the two sides of the join. The same check on CUDA is still pending.
- **Texture.** The `texture3d` sample is implemented in software for R8Unorm, normalized coordinates, repeat addressing, linear filtering and linear mip blending. This is the only sampler the scene declares. Any other sampler traps.
  - Coordinates wrap in normalized space before scaling.
  - Spatial and level fractions are rounded explicitly to 1/256, matching the D3D11 8-bit subtexel minimum. Apple does not publish its precision. On frame 998, 1/256 weights gave a 0.327% linear error ratio against Metal. Unrounded weights gave 0.338%.
  - The level is clamped to [0, 7], and NaN selects level 0.
  - The host builds mips by averaging each 2×2×2 block and rounding half up. Metal's `generateMipmaps` rounding is also unpublished.
  - CUDA hardware textures are not used. They use their own reduced-precision weights.

### Self-test (runs on the target device)

`host --selftest` prints Philox output from the lowered `block()`, Random123 known-answer vectors, `random01` values, a mip-chain checksum and 14 sampler probes. The probes cover seams across u = 0/1, large repeat coordinates, base texels, fractional levels, clamping above and below the range and NaN. Python compares the output with independent references in [reference.py](reference.py): exact for Philox, random01 and mips, and within 2e-6 for the probes. On the M2 CPU build, all of them pass.

## Phase 1 · frame 998 locally

Apple M2, 16 GB, macOS 26 (Darwin 27.2), Apple clang 21.0.0, Metal 3.2 safe math. Seed 15, 960 × 402 (scale 1), 2 spp, batch 1.

| | Metal (M2 GPU, Core) | Lowered scene (M2 CPU, 8 threads) |
|---|---:|---:|
| Process wall | 1.51 s | 11.34 s cold, including a 0.62 s compile and self-test |
| Render | 0.665 s GPU | 10.11 s CPU wall (2 dispatches) |
| EXR sha256 | `ac8db38e…96fd` | `a0196f70…3ce2` |

| Gate (predeclared) | Full | Contact crop | River crop | Storm crop | Limit |
|---|---:|---:|---:|---:|---:|
| Linear RGB MAE / max(mean \|ref\|, 0.01) | 0.327% | 0.324% | 0.305% | 0.298% | 1% |
| Graded luma MAE (8-bit levels) | 0.236 | 0.235 | 0.221 | 0.213 | 1 |
| Graded luma p99 abs | 0.38 | 0.31 | 0.39 | 0.53 | 4 |

**Orientation.** Flipping the candidate raises the error to 10.94% (vertical) or 10.40% (horizontal). No nonfinite components were found: Core's reader rejects them. The CPU result came from a real host built from the generated, lowered production scene. It is not a CUDA measurement. The [smoke benchmark](BENCHMARK.md#local-smoke-run) also ran the full kit locally, Metal against CPU, on 998 and both sides of the 1016 join.

## Build

**macOS or Linux CPU smoke.** You need clang++ (or set `$CXX`) with C++17, plus Python 3.12 with NumPy 2.5.5, OpenEXR 3.5.5 and Pillow 13.0.0, as in [LINEAR.md](../LINEAR.md). Comparisons also need FFmpeg with 10-bit libx264. Metal references additionally need `make build/core`.

**Clean Linux CUDA.** Use Ubuntu 22.04 or 24.04 x86-64 with an NVIDIA driver supporting CUDA 12.x. Install the CUDA toolkit 12.x (`nvcc`, CUDA 11.8 or newer for sm_89) and `g++` ≥ 11 as the host compiler. On Ubuntu 24.04, whose default is g++ 13, use CUDA 12.8. You also need `git`, `python3.12` with `uv`, and `ffmpeg` with libx264 only if you run `compare` there. Metal, Xcode and Objective-C are not needed. The build uses only host.cu, msl.h and the generated `scene.h`. `AETHER_CUDA_ARCH` defaults to `sm_89` for the RTX 4000 Ada. Set it to another architecture such as `sm_86` or `sm_90` for a different card. The value is part of the build spec and frame keys.

```sh
git clone https://github.com/naiduasn/Aether.git && cd Aether
mkdir -p build
work=$(mktemp -d "$PWD/build/cuda.XXXXXXXX")
export UV_CACHE_DIR="$work/uv"
uv venv --python 3.12.9 "$work/env"
py="$work/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 OpenEXR==3.5.5 pillow==13.0.0
nvidia-smi --query-gpu=name,driver_version,compute_cap --format=csv
nvcc --version
# Phase 1 on CUDA: frame 998, scale 1, 2 spp, seed 15. Compiles, self-tests, renders, publishes.
AETHER_CUDA_ARCH=sm_89 "$py" -m examples.integration.cuda.backend "$work/frames" 998 \
  --backend cuda --builds "$work/builds" --scale 1 --spp 2 --seed 15 > "$work/998.jsonl"
```

Locally, on the CPU (the same command with `--backend cpu`), add a Metal reference and compare:

```sh
make build/core
"$py" -m examples.integration.cuda.backend "$work/cpu" 998 --backend cpu --builds "$work/builds" --scale 1 --spp 2 > "$work/cpu.jsonl"
"$py" -m examples.integration.production "$work/metal" 998 --scale 1 --spp 2 > "$work/metal.jsonl"
"$py" -m unittest examples.integration.cuda.test_cuda
```

The tests cover:

- lowering rules and rejections, dead branches and byte-exact real generation of all three parts
- Philox known-answer vectors, sampler seams, levels and bounded rounding, mips rounding and the grade against `inspect_linear.view`
- directive guards, trailing text, unsafe macro bodies, aliases, and vector constants lowered to accessors with no vector `__device__` globals in any part
- CPU-backend build reuse, rebuilds after executable damage, and a mocked device swap. The swap re-selftests and re-keys the build, refuses to publish under the wrong identity, and fails closed when the identity is unavailable.
- World/Atmosphere join equality, batch invariance, verified reuse, a flipped EXR byte regenerating only its frame, a resealed stale key, a different seed, an interrupted renderer that publishes nothing, nonfinite output and a CPU identity answering a CUDA key
- the orientation and threshold gates, missing or duplicate evidence, and the 16 × 8 tile gate on dropped 16 × 8, 96 × 96 and partial edge blocks
- ±0.9% gain flicker through the real encode and decode
- evidence identity checks: CPU evidence renamed cuda, a renderer or executable change between stages, and summary profile, stage or timing mismatches
- atomic compare output, the Metal → CUDA restriction for the matched profile, the stage timeout killing its own session (grandchildren included), the timeout reaching the renderer, and preflight pinning

An optional test also runs a clang CUDA device-side semantic check for sm_89 on all three lowered scenes plus host.cu. It uses a small stub in place of the SDK, so it is not nvcc and generates no code. All 24 tests pass on the M2 in about 10 s at 48 × 20.

## Limitations

- **NVIDIA is unmeasured.** No nvcc build has been attempted here. Apple clang accepted the CUDA device code for sm_89 (`-fsyntax-only`). It has no NVPTX backend, so PTX, register use and occupancy are unknown. Vector constants are now accessors, so the remaining `__device__ const` globals are scalars and the roughly 40 KB Motion bead table, a float-only aggregate. Those, device lambdas inside constexpr helpers and register pressure in the large Motion kernel are the most likely build or occupancy risks. The CUDA branch of host.cu, including the `/proc/driver/nvidia/version` parse, has not been compiled or run.
- **Exactness.** Parity is approximate by design. Apple's transcendental ULPs, FMA use, `normalize`, filtering precision and mip rounding are unpublished, so the kit cannot match them bit for bit. Exactness is required only within one backend and device: repeat, batch, recovery and joins.
- **Speed.** The CPU backend is for correctness smoke only and runs about 16× slower than the M2 GPU on 998. Software trilinear filtering costs 16 byte loads per lookup, and the cloud march performs hundreds of lookups per sample. It is untuned for CUDA, with no hardware textures and no occupancy work.
- **Scope.** Only the zero-shutter, 3-channel volume path that production uses is supported. The radiance path, 2D textures and other samplers are rejected or trap.
- **Not included.** There is no denoising, motion blur, delivery or full cut. Cache verification assumes trusted local storage, as in Core.
