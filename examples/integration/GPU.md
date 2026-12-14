# The Last Drop GPU measurements

Run from the repository root on the Mac being measured. Use a separate checkout and local scratch storage. Keep the checkout fixed during a run. This is a local experiment outside the farm protocol. No coordinator, worker configuration, credentials or production defaults change.

## Local setup on M2 or M4 Pro

With Xcode command line tools and uv installed, prebuild once. Use AC power and an otherwise idle machine for comparisons. The short trial writes about 640 MiB. Allow at least 24 GiB free for the longer nine-run comparison, plus normal system headroom.

```sh
make build/core
work=$(mktemp -d "$PWD/build/gpu.XXXXXXXX")
uv venv --python 3.12.9 "$work/env"
py="$work/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 OpenEXR==3.5.5 pillow==13.0.0
build/core --identity
"$py" -m examples.integration.benchmark "$work/smoke"
```

For the M4 Pro run these same commands locally on that Mac with this revision. Check the reported device before interpreting the results. For all 40 witnesses and three rotations run the following after the smoke test.

```sh
"$py" -m examples.integration.benchmark "$work/long" --long --repeats 3
```

The [benchmark](benchmark.py) runs two windows in sequence. Smoke uses [430, 434) and [1014, 1018). Long uses [420, 468) and [1004, 1052). Each count divides each window into that many contiguous chunks. Each chunk starts a separate Python process and uses the existing one-native-call-per-miss renderer. Each gets its own locked recovery directory. A join's outgoing witness and incoming frame always belong to the same chunk. Production settings are 1920 × 804, 2 spp, seed 15, batch 1. Three repetitions rotate the order 1/2/4, 2/4/1, 4/1/2.

- Use a new output path. A failed child stops its siblings. Inspect the chunk's `stderr.log` and `stdout.jsonl`. To recover a chunk for diagnosis, run the profiler below against its `cache` using the same absolute bounds and a new report path. Start a fresh comparison for timing.
- Only a successful comparison publishes `comparison.json`. Read `summary` for median makespan, minimum, maximum, incoming fps and serial speedup. Each trial includes pre/post storage and raw memory pressure snapshots, not peak usage. The clock starts before launching the first window and stops after all children have verified, published and exited. It includes startup and witnesses. It excludes the parent's final comparison, movie export, audio and transfer. Throughput divides incoming IDs by elapsed seconds. Extra processes incur extra setup and verification.
- `trials[].chunks[].rows` follows the absolute schedule regardless of completion order. Recovery checks the actual sealed EXRs and provenance. The parent checks settings, freshness, coverage, witness order and join agreement, then compares frame, part, witness status, cache key, decoded pixel SHA-256 and EXR SHA-256 against the first serial trial. Keep the raw report and record the checkout revision.

## Profile or resume one contiguous range

```sh
"$py" -m examples.integration.gpu "$work/cache" "$work/cold.json" --range 431 433
"$py" -m examples.integration.gpu "$work/cache" "$work/warm.json" --range 431 433
"$py" -m examples.integration.recovery "$work/plain" --range 431 433 --spp 2 > "$work/plain.jsonl"
"$py" -m examples.integration.recovery "$work/cache" --range 431 433 --spp 2 --verify
"$py" -m unittest tests.gpu examples.integration.test_recovery examples.integration.test_production
```

The [profiler](gpu.py) uses [recovery](RECOVERY.md) with zero automatic retries and the same default settings as the benchmark. Optional overrides are `--spp`, `--seed` and `--batch`. Repeat after a failure to reuse verified entries. Choose a new report outside the cache. The standalone process temporarily wraps calls in memory to leave the hashed driver, binary and adapter unchanged. Use it only in its own single-threaded process. Timings stay out of keys and sealed records. Normal recovery output and locks are unchanged.

All durations are seconds. These measurements nest, so adding columns double counts work.

| Field | Boundary |
| --- | --- |
| `elapsed_s` | Plan through verified ready-log publication, before profile export |
| `stages` | Both manifest builds combined, production render including shared setup, and recovery verification. Other elapsed time includes probes, planning and publication. |
| `seconds` | Production wall time per part and absolute ID, including shader preparation on first use and recovery I/O |
| `native_s` | Child launch through completion with pipe transfers, library and pipeline creation, mip generation and compute |
| `gpu_s` | Core's `CORE_TIMING` sum of completed compute command buffers' Metal end minus start timestamps, excluding mip generation |
| `cache_s`, `exr_s`, `records_s` | Cache lookup including validation, EXR write including sync and round-trip read, and JSON record publications |

Missing, duplicate, nonpositive, nonfinite or impossible GPU samples become null for that invocation. Hits have null native, GPU and EXR publication timings. Scene summaries include fresh rows including witnesses and give sample counts, median and nearest-rank p95. A warm run's fps describes cache validation. Core does not expose individual pass timestamps, cross-process overlap, GPU utilization or isolated compiler and pipe costs. Native wall minus GPU time includes waiting. For GPU idle gaps and CPU scheduling capture a separate Instruments Metal System Trace on the target Mac. Encoding is outside these ranges.

## M2 smoke evidence

[First comparison](proof/gpu/m2-smoke.json), [repeat](proof/gpu/m2-confirm.json) and [plain, cold and warm rows](proof/gpu/m2-recovery.json) were recorded on the 16 GiB Apple M2 mini with production sources at `ba4fc2edac8247fb3cfceb60b8feefd0b5c5b2e5`. The reports pin the host build, OS, shaders and input hashes. The new tools ran from the working tree. Each count rendered eight incoming IDs plus four witnesses across Motion, World and Atmosphere. All 72 rows had valid Metal timings. Their ordered identities matched the first serial control and the corresponding published recovery logs. The repeat used the final in-lock report capture and per-chunk schedule checks. At 431–432 the three plain rows matched the profiled rows and all three were reused warm.

| Run | Processes | Verified seconds | Incoming fps | Speedup | Sum of compute durations (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| First | 1 | 21.139 | 0.378 | 1.000× | 16.733 |
| First | 2 | 20.666 | 0.387 | 1.023× | 29.184 |
| First | 4 | 20.214 | 0.396 | 1.046× | 52.412 |
| Repeat | 1 | 20.976 | 0.381 | 1.000× | 16.744 |
| Repeat | 2 | 20.331 | 0.393 | 1.032× | 29.259 |
| Repeat | 4 | 19.269 | 0.415 | 1.089× | 56.178 |

Concurrent durations can overlap and exceed elapsed time. Both short runs used the same order, so cache warming or machine load could bias the result. Keep serial as the default pending rotated trials and full-job verification. The historical M4 Pro job included movie export and verification. It is a separate reference in the [roadmap](../../docs/roadmaps/gpu/README.md).
