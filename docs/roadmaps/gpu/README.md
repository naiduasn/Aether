# GPU Performance

[All roadmaps](../../../README.md#roadmaps) · [Production recovery](../../../examples/integration/RECOVERY.md) · [Render Farm](../farm/README.md)

**Goal** — Reduce elapsed time for a verified render on one Apple silicon Mac while preserving the picture, sample order and recovery guarantees. Start with the M4 Pro. Use the M2 for development and record results by device. The farm track owns distribution across machines.

## Reference run

The M4 Pro rendered *The Last Drop* at engine `7bf93f65b23d281c7ee9d06e097fae7abcc1ba5d` with 48 GiB memory, 1920 × 804, 24 fps, 2 samples per pixel, batch 1 and seed 15. The 60-second movie contains 1,440 frames. Another 40 renders checked the two joins. All 1,480 rows were fresh.

The worker recorded **791.36 seconds** through silent movie export and verification. The serial frame rows account for 527.36 seconds, including CPU work. The remaining 264.00 seconds span other job stages. Neither number measures GPU utilization. Transfer and soundtrack assembly on the mini fall outside this timer.

The receipt identifies the ordered frame log by SHA-256 `7b85fb29ff976688a8dffc0ea420001ba85e55cb74bf90d7738ce6e1985290d0`. Preserve this historical reference. Rerun a matched serial control for every comparison on new code.

## G0.1 — Instrument the production path · In progress

- Collect opt-in Metal timing from [Core](../../../engine/core.mm) alongside frame wall time, absolute frame, part, witness flag and cache status. Separate setup, render, write, verification and encoding costs wherever directly observable. Mark missing measurements explicitly.
- Report elapsed time and throughput for the job, plus median and p95 by scene. Exclude cache hits from fresh timing distributions. Keep measurements outside deterministic cache keys and receipts.
- Inspect GPU idle gaps and CPU scheduling with an Instruments Metal System Trace on the M4 Pro. Overlapping command durations can double count time. Avoid converting their sum into a utilization percentage.
- **Acceptance** — Show matching decoded pixel hashes with profiling on and off, verify recovery on a warm cache and test missing or invalid timing data. Retain the raw report with hardware, build and settings.

## G0.2 — Compare 1, 2 and 4 render processes · In progress

Use contiguous ranges around both joins at frames 432 and 1016. Include motion, world and atmosphere. For longer trials use [420, 468) and [1004, 1052) to cover both overlap windows. Keep absolute frame IDs, camera, seed, scale, samples and batch identical across runs.

1. Prebuild once. Use fresh output folders for each trial and an isolated recovery directory per chunk. Bound concurrent children, join failures cleanly and preserve logs.
2. Start with a short smoke test. For a recommendation, rotate the order across at least three matched trials on AC power. Record memory pressure and available storage. Count each incoming frame once in throughput. Include witnesses in elapsed cost.
3. Compare ordered frame and witness identities and linear pixel hashes with the serial control. Reject missing, extra, reordered or mismatched output. Exercise a failed chunk and its recovery before adoption.
4. Report median elapsed wall time from first launch through verified completion, spread, frames per second and speedup over serial. Keep export timing separate for range-only experiments. Choose the lowest concurrency with a repeatable advantage. Retain serial operation if the result is inconclusive.

**Acceptance** — Publish comparable reports per Mac and verify the winning configuration on the full 1,440-frame job before changing production defaults. The current [worker](../../../farm/README.md) accepts fixed operations. Run the benchmark locally on the target Mac or use a separately reviewed benchmark operation.

## Follow-on milestones

| Milestone | Experiment | Decision |
| --- | --- | --- |
| [G0.3](../../../examples/integration/g03-residency.md) | Keep a Metal process alive and reuse pipelines, textures and buffers across frames. | Measure setup savings and verify invalidation on shader and scene changes. |
| [G0.4](../../../examples/integration/g04-flights.md) | Compare one, two and three frames in flight per renderer. | Bound memory and preserve output order under out-of-order completion. |
| G0.5 | Overlap EXR writes and verification with rendering. Evaluate hardware encoding separately. | Test backpressure and recovery. Require decoded quality evidence for codec changes. |
| G0.6 | Select concurrency by hardware, scene and measured throughput. | Fall back to serial on unknown configurations or memory pressure. |

A first target is a verified worker job under ten minutes at reference settings. Seven minutes is a stretch goal. Compare equivalent end-to-end runs before claiming either result.
