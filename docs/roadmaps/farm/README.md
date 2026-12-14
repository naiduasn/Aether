# Render Farm · Workers

[All roadmaps](../../../README.md#roadmaps)

**Target.** Submit a Director project from a MacBook, close the lid and retrieve a checked, scored movie when you reconnect. An always-on Mac Studio can coordinate jobs and render them. Other Apple silicon Macs can join when available.

Today the [shot](../../../director/preview.md), [sequence](../../../director/sequence.md) and [production range](../../../examples/integration/RECOVERY.md) commands run locally. Keep those commands usable offline. The [LAN coordinator and worker](../../../farm/README.md) support discovery, submission, verified single-worker renders and retrieval. They reuse inputs and builds, resume transfers, and queue, retry and recover work. W0.5 onward is planned.

## Technology choices

Start with one coordinator and one worker on the same always-on Mac. Keep them separate processes so a second worker can join without changing how jobs are submitted.

| Area | Decision | Why |
| --- | --- | --- |
| Client | Python CLI under `farm/` for submission, status, logs, cancellation and retrieval. | The editing Mac can disconnect once the coordinator acknowledges the complete submission. |
| Coordinator | Python 3.12, FastAPI, SQLite on local disk and a file store for inputs and results. | One service owns assignments and publication. Workers never open the database. |
| Worker | Start with a foreground macOS worker. Target launchd and a dedicated account for unattended operation. Start with one GPU job per Mac. | Keep Metal, the compiler, FFmpeg and scratch files local. Measure contention before increasing concurrency. |
| Network | Workers connect over authenticated HTTPS on the local network. A VPN can extend access later. Give each worker a revocable identity. | A laptop can leave and rejoin without accepting inbound connections. |
| Storage | Address immutable files by SHA-256. Give each attempt its own workspace and each active render cache a single writer. | Reuse unchanged assets and keep partial writes away from published results. |

### Job lifecycle

1. **Submit.** Freeze a versioned manifest with the operation, project and dependency hashes, Aether revision, Library lock, settings, requested outputs and any absolute frame range `[first, end)`. Include uncommitted inputs only when explicitly selected. Record their exact bytes alongside the base revision.
2. **Assign.** Match requirements to available workers. Give one worker a time-limited lease with a unique attempt ID. Heartbeats renew it. Keep queue priority, deadlines and retry counts separate from picture inputs.
3. **Run.** Verify inputs before execution. Dispatch a supported operation with validated arguments. Only trusted publishers may supply executable engine or Library code. Ordinary submissions cannot send shell commands, change pins or write outside the workspace.
4. **Publish.** Stage the requested artifacts and original receipts. Check their hashes, job identity and required media checks. Commit a single result only while the attempt still owns the lease. A cancelled or superseded attempt cannot publish.

## How the tracks connect

- [Director](../director/README.md) owns project locks, sequence edits, clocks, cues and range boundaries. Preserve source times through trims and dissolves.
- [Aether](../aether/README.md) owns Metal rendering, frame keys, EXR recovery and picture checks. Keep the existing local verification path intact.
- [Resonance](../resonance/README.md) owns scoring, stems and mastering. Pin the instrument files and master used for each delivery.
- Render Farm owns machine selection, input transfer, execution, retries and result retrieval. Keep worker identity, attempt history, transfer sizes and timings in a separate job record. Preserve each engine's receipts unchanged.

## Milestones

### W0.1 · Connect a Mac

Register a worker, report its availability and probe the GPU, macOS build, memory, free disk, power state and tool versions. Check readiness separately for preview and production. Let laptop owners restrict work to AC power.

**Proof** — Connect a second Mac, run a small native Metal probe and observe it go offline and reconnect. Show that missing tools, insufficient space or a battery restriction prevent assignment with an actionable reason. Revoke the worker and confirm it cannot claim work.

**Status — implemented, LAN enrollment verified.** [Package and connect a worker](../../../farm/README.md). On one 16 GiB Apple M2 running macOS build 26B131, the packaged worker compiled a Metal kernel and verified 16 GPU outputs. HTTPS registration succeeded through the Mac’s Bonjour name on its Wi-Fi address. A loopback rehearsal observed expiry after 31 seconds, reconnection and refusal after revocation. The resource check rejected a 40 GiB request on a volume with about 24 GiB free. Tests simulate battery restrictions. A separate 48 GiB Apple M4 Pro subsequently enrolled over LAN and passed both render profiles on AC power. Physical battery and revocation tests remain open. W0.2 uses these checks when assigning jobs.

### W0.2 · Return a verified movie

Refresh Aether and the Library from GitHub `main` before rendering. Verify the engine revision against the submitted job. Transfer one project and its required assets. Run `director.preview` through decode verification and return the MP4, `receipt.json` and `timing.json`. Then add `director.sequence` and a separate *Last Drop* production range operation. Keep each complete job on one Mac.

**Proof** — Submit from the editing Mac and disconnect after acknowledgement. Reconnect, fetch the movie and verify its digest against the receipt. Repeat directly on the same worker with `--expect`. Check a sequence range across a dissolve and rehearse [frames 431–433](../../../examples/integration/RECOVERY.md#rehearse-one-join) with five EXRs for three delivered frames. Reject a stale Library lock and withhold any movie that fails decode checks.

**Status — implemented, production smoke test passed on two Macs.** [Run a job](../../../farm/README.md#render-on-another-mac) or [repeat the acceptance test](../../../farm/README.md#reproduce-w02). The editing CLI, coordinator and packaged worker ran as separate processes on an Apple M2 with macOS build 26B131. The editor exited after submission and the original project moved away before the worker started. Both scored clips used 320 × 134 at 24 fps and 1 spp. The worker and coordinator independently decoded the movies. The editor checked their hashes again after transfer.

- *After the Rain* frames [24, 48) passed a direct Director replay with `--expect`. Both files had SHA-256 `8e40618b09e89683d158d5125392634fd0c10a2d7f37b9906db19f16f38e8187`. The fixture records the historical engine revision `5116264`. Director warned on both runs. The submission and worker agreed on `57e5b57`, using Library `1fa0fac`.
- The sequence exported [30, 54) across a 12-frame dissolve. Source ranges were [54, 72) and [168, 186). Both clips exceeded 0.9995 stereo correlation in each channel. The production join verified five EXRs and returned three silent 1920 × 804 frames. These short checks do not establish full-film quality.
- Worker times were 5.29 s for the shot, 8.38 s for the sequence and 9.18 s for the production operation. These exclude packaging, transfer and the coordinator's independent checks. Each scored submission transferred the full 200 MiB sample bank. A stale Library lock failed without a downloadable movie. FFprobe refused damaged bytes even with a matching receipt hash.

The M2 coordinator sent *The Last Drop* frames [431, 434) to the M4 Pro at 1 spp using Aether `7bf93f6`. The worker reported 9.81 seconds for the job. The mini fetched the 1920 × 804 10-bit H.264 excerpt and decoded three distinct frames. The movie SHA-256 matched the receipt at `9708ebc635156b2d06e78316ae79d6594738c8e426a4fca03420f0d69ffed78d`.

**Open** — Run the scored Director tests across two physical Macs with the editor asleep during the render. Keep W0.1's laptop power check open too.

### W0.3 · Reuse inputs and resume transfers

Synchronize missing files, cache builds by source and toolchain, stream logs and resume interrupted uploads and downloads. Return compact review artifacts by default. Make EXR and stem retrieval explicit.

**Proof** — Compare cold and warm submissions, then edit one shader. Report bytes transferred, cache hits, build time and time to a playable movie. Edit the source again while the job runs and verify it consumed the submitted snapshot. Interrupt a transfer and reject a corrupted file before publication.

**Status — implemented, single-Mac rehearsal passed.** [Reuse inputs and resume transfers](../../../farm/README.md#reuse-inputs-and-resume-transfers). The [rehearsal](../../../farm/README.md#reproduce-w02w04) ran the coordinator, editor CLI and two packaged workers as separate processes over loopback HTTPS on an Apple M2 running macOS build 26B131. Local bare copies of Aether `ba4fc2e` and Library `1fa0fac` stood in for GitHub `main`. The job was *After the Rain* frames [24, 48) at 320 × 134 and 1 spp with the 122-file input set (about 200 MiB).

| Run | Editor upload | Worker input cache | Build | Director cache | Time to playable movie |
| --- | --- | --- | --- | --- | --- |
| Cold, after an interrupted upload | 148.7 MB of 209 MB; 35 files reused | 0 of 122; 209 MB | `build/preview` miss, 0.97 s | score computed, 0 of 24 frames | 27.1 s |
| Warm, identical inputs | 0 bytes; 122 files reused | 122 of 122; 0 bytes | hit, 0.04 s | score cached, 24 of 24 frames | 8.0 s |
| One-shader edit on `main` | 0 bytes | 122 of 122 | hit, 0.04 s | score cached, 0 of 24 frames | 5.6 s |

Times run from submission to a verified fetch. They exclude the worker's polling interval and include each worker's Git refresh. Repeated runs varied by several seconds with disk caching. Upload, decode and fetch stayed under one second for warm jobs. The cold, warm and shader-edit movies were byte-identical. The edit was a comment in `engine/finish.metal`. It invalidated every cached frame but no binary.

- The cold submission was killed after about 60 MB. A half-length copy of a missing instrument with one flipped byte was planted as its partial upload. The resubmission continued from the held offset. The coordinator discarded the damaged file when its hash failed and the editor restarted that file once.
- The project file was edited while its job rendered. The receipt named the submitted project hash, not the edited one.
- A fetch of twelve production EXRs (223 MB) was killed after 42 MB, and one partial file was corrupted. The rerun downloaded 199 MB, restarted the damaged file and checked every EXR against `ready.jsonl`. Stems returned only when requested.
- A first-render `build/core` build took 0.64 s on that worker. The same worker reused it afterwards.

**Open** — Measure transfer savings and log latency between two physical Macs on Wi-Fi. Add pruning for coordinator blobs and worker caches.

### W0.4 · Recover queued and running work

Persist priorities, assignments, cancellation and bounded retries. Drain a laptop when it switches to battery. Resume a production range only with exclusive access to a matching cache and renderer identity. Restart a preview in a fresh output directory.

**Proof** — Restart the coordinator, interrupt a worker at a join and return a late result after reassignment. Demonstrate one accepted result, no publication after cancellation and selective recovery of damaged EXRs on the original worker. Confirm that a different renderer starts a fresh attempt with its own cache.

**Status — implemented, single-Mac rehearsal passed.** [Queue, retries and recovery](../../../farm/README.md#queue-retries-and-recovery). The same rehearsal used *The Last Drop* at 1 spp across the Motion–World join, frames [428, 436), with eight incoming EXRs and four witnesses per run. The handover used [428, 434).

- **Coordinator restart.** The coordinator was stopped after three EXRs and restarted 20 seconds later. The worker kept rendering and renewed its lease, and the job published from its first and only attempt.
- **Crash at the join.** The worker and its render processes were killed after five EXRs. One sealed EXR was overwritten in place. On restart the worker's claim abandoned the old attempt and started a new one in a fresh workspace. The new attempt resumed the same renderer-keyed cache. It reused four rows and rendered eight, including the damaged frame and the seven never rendered. A result posted afterwards with the crashed attempt ID received HTTP 409. The job's attempts read *abandoned, published*.
- **Cancellation.** A 240-frame preview was cancelled while rendering, and a queued production job was cancelled before assignment. The worker stopped the render's process group. Neither job has a result.
- **Fresh preview retry.** A preview worker was killed mid-render. The retry published from a new `aether-attempt-<id>` workspace beside the abandoned one.
- **Priority.** Of two queued previews, priority 5 started before priority −1, which was submitted earlier.
- **Different worker.** A production job's first worker was killed and revoked. Its attempt expired, and the second packaged worker took the job with a fresh cache in its own scratch volume. Both workers were on the same M2 with the same renderer identity. A changed identity on one Mac is covered by unit tests, which also cover battery drain without spending a retry.
- A stale Library lock failed with `--retries 0` and left nothing to fetch.

**Open** — Unplug a laptop worker during a render to confirm the drain physically. Repeat the join crash and handover on two physical Macs with different renderer identities. Stray `examples.integration.recovery` processes from a killed worker hold the range lock and must be stopped by hand before a retry can use the cache.

### W0.5 · Operate the farm

Add a dashboard for worker readiness, queue order, progress, logs, thumbnails and result downloads. Distinguish rendering, verification, transfer and publication. Show estimates only when timing data is available.

**Proof** — Run two independent jobs on two Macs. Drain one worker, cancel a queued job and diagnose a failed export from the dashboard. Reconcile the displayed states and accepted artifact hashes with the CLI after a restart.

### W0.6 · Share a production range

Start with workers that match the full renderer identity. Try chunks of 8–24 absolute frames and measure scheduling overhead. Keep each outgoing overlap check and its incoming frame together. Assemble verified frames in order on one finishing Mac, then grade, encode and mux once.

The [range verifier](../../../examples/integration/recovery.py) and [delivery audit](../../../examples/integration/audit_delivery.py) reconstruct the local renderer identity. Before mixing different GPUs or OS builds, add a verifier that checks each chunk against its recorded producer, the pinned inputs and the complete schedule. Preserve the original frame keys. Keep mixed machines on independent jobs until equivalence is demonstrated.

**Proof** — Compare a single-Mac control with a split render across both joins. Check exact coverage, ordered receipts, linear pixel and EXR hashes, and decoded motion across chunk boundaries. Reject gaps, duplicates, mismatched witnesses and substituted producer records. Publish timing and transfer costs, including any slowdown. Record incompatible machine pairs.

### W1.0 · Unattended production

Run the full 60-second *Last Drop* cut at 1920 × 804 and 24 fps with pinned quality settings and master audio. Budget about 27.4 GB for the current 1,440 incoming and 40 witness RGB float EXRs alone. Reserve additional space for staging, retries and encoding.

**Proof** — Measure submission through verified retrieval against the [ten-hour production target](../aether/README.md#production-target). Compare with the same settings on one Mac. Repeat with a forced interruption and account for every frame and sample. Run the [delivery audit](../../../examples/integration/DELIVERY.md#recheck-an-existing-movie), inspect the decoded joins and review sound sync. Report automated checks, creative review and elapsed time separately.
