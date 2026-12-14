# The Last Drop · matched M2 and CUDA benchmark

[Kit design and phase 1](README.md) · [Stage runner](bench.py) · [Comparison and gates](compare.py)

This kit runs the same Core workload on the M2 and on one CUDA card, starting with an **RTX 4000 Ada**. It then decides whether CUDA is at least five times faster without changing the picture or weakening recovery. On the M2 we measured only the Metal half. **The CUDA half has not run. No NVIDIA build, picture, parity, recovery or speed claim is made here.**

## Predeclared plan

Everything below was fixed before any CUDA measurement. Do not tune the thresholds after seeing results.

- **Stills.** Absolute IDs 263, 432, 589, 997, 998, 1004, 1010, 1015, 1016 and 1439 at 1920 × 804, seed 15, 32 spp, batch 1. These include both witnesses, Motion→World at 432 and World→Atmosphere at 1016, for 12 rows.
- **Clips.** Three consecutive 4 spp clips: 261–265, 587–591 and 997–1001. They use 24 fps, the tracked exposure and the existing grade (`inspect_linear.view`), encoded with the existing excerpt settings (libx264, CRF 17, yuv420p10le).

| Gate | Threshold | Where |
|---|---:|---|
| Linear RGB MAE / max(mean \|reference\|, 0.01) | ≤ 1% | every still (both witness rows included) and every clip frame. Applies to the full frame and the native 640 × 320 contact, river and storm crops from [TEMPORAL.md](../TEMPORAL.md). |
| Graded 8-bit-equivalent Rec.709 luma MAE | ≤ 1 level | same frames and crops |
| Graded luma p99 absolute difference | ≤ 4 levels | same frames and crops |
| Worst 16 × 8 tile (the CUDA thread group): mean graded luma \|difference\| | ≤ 8 levels | every still and clip frame, full frame. Edge tiles (402 = 50·8 + 2 rows, 804 = 100·8 + 4) are measured over their own pixels (32 or 64), so they are noisier but use the same gate. The report gives the worst tile, its pixel count and the smallest tile. |
| Orientation | as-is error below both flips | every still and clip frame |
| Decoded temporal luma: mean \|Δcandidate − Δreference\| per consecutive pair | ≤ 1 level (was 2) | each clip transition |
| Same-device determinism | exact key, pixel SHA-256 and file SHA-256 | warm against cold, repeat, batch 2, verify and interrupted+resumed recovery, plus both witness joins |
| Speed | ≥ 5× | M2 warm process wall ÷ CUDA warm process wall, fresh renders verified on publication. Applies only with all picture, temporal and recovery gates passing. Cold is reported separately. |
| Visual review | human | `still-*.jpg` and `clip-*-side-by-side.mp4` |

**Added after the independent review, before any NVIDIA data.** The tile gate was added and the temporal gate tightened from 2 to 1 level. Both were calibrated only on existing local evidence, with nothing re-rendered:

| Evidence (Metal vs CPU) | Worst tile | Temporal |
|---|---:|---:|
| Smoke stills 998, 1016, 1016w (960 × 402, 1 spp) | 0.74, 0.40, 0.40 | |
| Smoke clip frames 997, 998, 999 | 0.86, 0.74, 0.92 | 0.47, 0.51 |
| Phase 1, frame 998 (2 spp) | 0.70 | |

Nothing that passed before now fails. **Detection, as tested.** A dropped 16 × 8 group on a bright frame passes every older gate (luma MAE 0.06), but its tile error is 188 levels, so the tile gate catches it. A 96 × 96 black block and a black 16 × 2 partial edge tile fail too. A ±0.9% gain flicker on the display-referred picture fails the 1-level temporal gate. Applied in linear light, the same flicker fails on mid tones (a swing of up to 1.29 levels per transition, near linear 0.2). **Known limit:** on bright frames the tone curve compresses a linear ±0.9% flicker to about 0.86 levels per transition, below the gate. The old 2-level gate missed it too. It also stays under the per-frame 1% linear and 1-level luma gates. The gate was not loosened or retuned to hide this.

**Uncontrolled reference noise.** Both backends render the same Philox samples, but Apple's transcendental and filtering precision is unpublished. Stills differ by sampling noise around the same expectation, so the gates bound this matched-seed difference. They do not measure convergence to ground truth.

compare.py fails closed. It first runs cheap checks without reading any EXR, on the candidate first:

- every stage summary names this backend, profile and stage, with process timing
- kit keys and build specs carry `namespace: aether-cuda-feasibility/1` and the directory's backend
- the renderer identity starts with that backend, so CPU output renamed `cuda/` fails
- one renderer, and one executable and build per part, across every stage
- per-row host timing for fresh kit rows and one Metal GPU line per fresh row
- the candidate's `preflight.json`, equal to the reference's when the reference has one (the existing matched Metal evidence predates preflight; the report says so)

The matched profile compares only `metal` (reference) to `cuda`. The report records both renderers, executables, build specs and preflights. Output is written to a temporary directory and renamed to `compare-<candidate>` only on success. A failed compare leaves nothing behind and can be retried. An existing report is never replaced. Then it stops on a missing stage, an empty or duplicated row, a broken schedule, witness order or overlap, or a seal or key mismatch. It also stops on a pose, settings or shared-input mismatch, a different generated Metal shader per part, or a metadata difference between backends. A Core EXR structure, digest or finiteness failure stops it too. Each stage's evidence is created exclusively, so a retry needs a new root.

## Stages

Each stage is one fresh process: `python -m examples.integration.cuda.bench ROOT STAGE --backend B`. Every stage writes `ROOT/B/STAGE.jsonl`, `.err` and `.json`, with process wall and the peak RSS of the largest process in the waited tree.

- **Preflight.** `preflight` runs first and takes seconds, with no GPU or compiler. It writes `ROOT/B/preflight.json` and prints one digest over the revision, camera, picture, volume, every pose in the profile, the Metal and lowered source of every part, and the kit files. Run it on the M2, then on the NVIDIA host with `--expect <digest>` before anything expensive. `cold` refuses to start without it.
- **Timeout.** `--timeout` (default 3600 s) bounds each stage process, compilation included. A watchdog SIGKILLs only the stage's own new session, before the child is reaped, so a reused PID is never signalled. The same value reaches the kit backend's `--timeout` for every compile, self-test, identity query and render. production.py has no timeout of its own, so on Metal only the watchdog applies. On any error the stage's own session is killed and reaped.

| Stage | Cache | What it measures |
|---|---|---|
| `cold` | new `cold/`, new `builds/` | CUDA/CPU: compile, self-test, first context and fresh renders. Metal: empty frame cache only; each host compiles at run time |
| `warm` | new `warm/` | Fresh renders with prebuilt hosts. **The speed gate uses this stage.** |
| `repeat` | new `repeat/` | Same-device repeat; hashes must match warm exactly |
| `batch` | new `batch/` | Two samples per dispatch; hashes must match |
| `verify` | `warm/` again | Verified reuse only: Core rereads every record and EXR |
| `recover` | new `recover/` | Kills the stage's own process group after the first committed row, then resumes in a new process. Hashes must match, and committed rows must be reused. |
| `clips` | new `clips/` | 15 consecutive 4 spp frames for the temporal and visual gates |

**Per-stage timings.** compare.py reports the following for each stage. A value is `null` when it is not measured.

- process wall and summed row wall
- render time: CUDA event time per dispatch, CPU wall per dispatch, or Metal `CORE_TIMING` GPU time
- host `init`: process start to a ready device. On CUDA this is context creation plus forcing the module load with `cudaFuncGetAttributes`. With CUDA 12.x's default `CUDA_MODULE_LOADING=LAZY`, that cost would otherwise land in the first kernel's event time. `init` is outside the host's `host` total but inside process and row wall.
- compile time (CUDA/CPU cold only)
- mips + upload, readback + stdout write, and EXR write + decode + verify
- peak RSS and peak device bytes in use (CUDA `cudaMemGetInfo`, which includes other processes on the card)
- verified frames per hour and EXR bytes

On Metal, compile, upload, mips and readback happen inside each host process and are not separated. compare.py reports them as unavailable. **Cost** requires the measured hourly price (`--price-per-hour`). Otherwise it is reported as unavailable. **Return** reports this benchmark's EXR bytes and, only if timed (`--return-seconds`), the measured MB/s for those bytes. The full cut needs about 27.44 GB of float storage with witnesses. That is context only: nothing here extrapolates to a full run.

**Scenario context only.** The M2 grid in [TEMPORAL.md](../TEMPORAL.md) covers 124 rows: 2,212.39 GPU s and 2,295.32 s process wall at 1920 × 804 and 32 spp. That supports the 7.85 h full-cut estimate, which no one has run.

## Run it

**M2 (Metal reference).** From the repository root, with Core built and the [linear environment](../LINEAR.md#reproduce-on-apple-silicon):

```sh
make build/core
root=$(mktemp -d "$PWD/build/match.XXXXXXXX")
digest=$("$py" -m examples.integration.cuda.bench "$root" preflight --backend metal)
for s in cold warm repeat batch verify recover clips; do
  caffeinate -i "$py" -m examples.integration.cuda.bench "$root" "$s" --backend metal || break
done
```

**RTX 4000 Ada (CUDA).** Use the clean Linux setup from the [README](README.md#build), with the same commit. Set `digest` to the exact value printed by the M2 preflight on that commit. Use a fresh benchmark root on the Linux machine. Run without other GPU work. Then copy `"$root/cuda"` next to the M2 `"$root/metal"`. The kit itself never uploads or downloads anything.

```sh
: "${digest:?Set digest to the M2 preflight hash}"
root=$(mktemp -d "$work/match.XXXXXXXX")
nvidia-smi --query-gpu=name,driver_version,compute_cap,temperature.gpu,clocks.sm --format=csv
"$py" -m examples.integration.cuda.bench "$root" preflight --backend cuda --expect "$digest" || exit 1
for s in cold warm repeat batch verify recover clips; do
  AETHER_CUDA_ARCH=sm_89 "$py" -m examples.integration.cuda.bench "$root" "$s" --backend cuda || break
done
du -sb "$root/cuda"
```

**Compare** on any machine with FFmpeg 10-bit libx264 and both directories:

```sh
"$py" -m examples.integration.cuda.compare "$root" --reference metal --candidate cuda \
  --price-per-hour "$measured_price" --return-seconds "$measured_download_seconds"
```

It writes `"$root/compare-cuda/"`:

- `report.json` with every metric, timing, gate and verdict
- `stills.csv` and `clips.csv`
- `still-<id>[w].jpg`: reference | candidate | graded difference × 8, at half size
- each clip encoded per backend (`clip-<first>-<backend>.mp4`)
- `clip-<first>-side-by-side.mp4`, with the reference on the left

The command exits non-zero unless every automatic gate passes. Visual review is a separate sign-off.

## Inspect the decoded matched clips

The automatic temporal gate decodes the delivered Y plane (`gray16le`, ÷257). For each pixel and each consecutive pair, it compares how much each backend changes between frames. Repeatable camera motion cancels, leaving backend-specific flicker. Review by eye as well:

```sh
cd "$root/compare-cuda"
ffprobe -v error -count_frames -show_entries stream=width,height,pix_fmt,nb_read_frames,r_frame_rate clip-997-side-by-side.mp4
ffplay -loop 0 clip-997-side-by-side.mp4             # step with "s" while paused
ffmpeg -v error -i clip-997-side-by-side.mp4 -vf "select=eq(n\,1)" -frames:v 1 step-998.png
open still-998.jpg still-1016.jpg still-1016w.jpg
```

Look for:

- tiles, 16 × 8 block edges or scanline seams, which would indicate dispatch or readback errors
- mirrored or offset content, which would indicate an orientation fault
- shimmer in cloud or water that appears on one side only
- glints in the river crop (587–591) that differ between sides
- a jump at the World→Atmosphere join: 1016 and its witness must be identical within a backend
- contour bands in fog or sky that move from frame to frame

The local smoke run showed static ±1-level contour bands in fog at 8× amplification. A pattern like that is acceptable only while it stays within the gates and does not move.

## Local smoke run

To exercise the whole pipeline on one Mac, use `--profile smoke`. It renders 998 and the 1016 join as stills at 960 × 402 and 1 spp, plus the clip 997–999. It ran Metal against the CPU backend with the same stages and gates.

| Smoke, M2 (8 CPU threads for the CPU backend) | Metal | CPU (lowered) |
|---|---:|---:|
| Cold process wall | 2.80 s | 16.74 s (1.21 s compile for 2 parts) |
| Warm process wall | 1.85 s | 14.46 s |
| Render | 0.78 s GPU | 13.68 s |
| Verified reuse (3 rows) | 0.39 s | 0.31 s |
| Peak RSS | 187 MB | 187 MB |

**Results.**

- **Pictures.** All three still rows passed. Linear ratios were 0.33% at 998 and 0.10% at both 1016 rows. Graded luma MAE was at most 0.24, and p99 was at most 0.38.
- **Temporal.** Clip 997–999 decoded deltas differed by 0.47 and 0.51 levels.
- **Recovery and joins.** The cold, repeat, batch, verify and interrupted+resumed runs all matched the warm hashes exactly. The 1016 witness matched its incoming frame bit for bit on both backends.
- **Speed.** Not applicable to this profile. The CPU is a correctness backend, about 0.13× of Metal.

## Matched M2 reference (Metal half only)

Apple M2, 16 GB, macOS 26 (Darwin 27.2), `Apple M2 MSL=196610 math=0`, `build/core` from this commit's Makefile. The run was measured on 2026-12-14 with browser and editor load uncontrolled and no other GPU job running. Every stage passed compare.py's fail-closed audit (`backend_evidence`). Cold, repeat, batch 2, verify and interrupted+resumed recovery all match warm in key, pixel SHA-256 and file SHA-256. The 432 and 1016 witnesses equal their incoming frames. Recovery reused the one committed row and rendered the other 11. Total evidence is 1.3 GB.

| Stage (12 rows, 32 spp) | Process wall s | Summed GPU s | Peak RSS MB |
|---|---:|---:|---:|
| cold (empty frame cache) | 301.20 | 292.39 | 227 |
| **warm (the speed baseline)** | **306.86** | **298.35** | 227 |
| repeat | 306.73 | — | 227 |
| batch 2 | 316.85 | 308.35 | 227 |
| verify (reuse only) | 7.39 | 0 | 387 |
| recover (interrupt + resume) | 16.06 + 294.96 | — | 227 |
| clips (15 rows, 4 spp) | 55.46 | 45.60 | 488 |

**Warm per row, wall / GPU s.** 263 at 15.87/15.16 · 432w at 17.17/16.49 · 432 at 15.27/14.57 · 589 at 21.42/20.70 · 997 at 25.41/24.73 · 998 at 39.03/38.36 · 1004 at 39.25/38.57 · 1010 at 39.05/38.35 · 1015 at 38.28/37.62 · 1016w at 26.70/26.05 · 1016 at 25.33/24.64 · 1439 at 3.81/3.12.

The jump between 997 and 998 seen in TEMPORAL.md reappears. Each stills cache holds 222,448,836 EXR bytes (18,537,403 per row), and the clips hold 278,061,045. On the 306.86 s warm baseline, **the 5× gate requires a CUDA warm wall of 61.37 s or less** for the same 12 rows, with every picture, temporal and recovery gate passing. Cold M2 is 301.20 s.

## Limitations

- **CUDA is unmeasured.** The CUDA half has not been run, so none of these is known: the nvcc build, sm_89 self-test, CUDA pictures, determinism, timing breakdown or the 5× gate. The local clang CUDA check only parses and type-checks device code for sm_89. It does not generate code.
- **Scope.** The benchmark covers 10 stills and 15 clip frames. It does not establish full-cut quality, overnight stability, thermal behaviour, or I/O over the 27.44 GB a full cut would return.
- **Speed gate.** It compares process walls on two different machines. Host CPU, disk and Python startup are included, as they are in production. GPU clocks, temperature and other tenants on the card are not controlled. Record `nvidia-smi` before and after.
- **Peak RSS** is that of the largest process in the waited tree, not the sum. CUDA device bytes include other processes.
- **Visual review** remains human. The automatic gates cannot catch every structured artifact.
