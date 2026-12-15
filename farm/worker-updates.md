# Worker self-update and remote GPU smoke test

The coordinator administrator can request a worker code update. Editors can submit the fixed [GPU comparison](../examples/integration/GPU.md). Both operations use the existing outbound connection and worker identity. Neither accepts an executable, script, Git URL, branch or arbitrary arguments.

## First installation

1. Run the coordinator from the updated checkout with its existing state directory. If it is running older code, drain outstanding jobs before restarting the same service on the same interface. Do not initialize a second farm or reissue credentials.
2. Export a ZIP from this checkout with the command below. Transfer the ZIP to the worker Mac. Older workers only refresh rendering sources and cannot install this first update remotely.
3. Stop the idle worker, extract the ZIP and open **Install-Worker-Update.command**. Select the original registered folder. The installer preserves the device key and trust certificate, runs the normal setup and starts the render worker. Run only one launcher per registration.
4. Check the worker report. The render worker advertises `gpu_benchmark` equal to `1` and `worker_revision` equal to `bundled` on first installation. Discovery mode and one-shot workers do not self-update.

Run from the repository root on the coordinator Mac.

```sh
farmctl() { uv run --frozen --project farm python -m farm "$@"; }
farmctl worker-update "$HOME/Downloads/Aether-Worker-Self-Update.zip"
farmctl workers --json
```

## Later updates

Once the desired worker changes are on GitHub main, run the following locally on the coordinator. No editor or worker receives administrative access.

```sh
farmctl upgrade-worker worker-03
farmctl workers --json
```

The command pins the current Aether main commit. A pending request appears under `upgrade`. The online worker finishes any current job, fetches the fixed main ref independently and checks its SHA against the request. The worker stages only the listed portable modules and setup helper from committed Git blobs. It checks the candidate with the same system Python before replacing its process. The registration, command-line options, scratch directory and render checkout files stay in place. The next successful heartbeat reports the SHA under `report.tools.worker_revision` and clears the request. Check the reported SHA before submitting work.

The worker writes the local `.active-worker` marker atomically after a successful heartbeat. Subsequent launches use that release. A failed fetch, changed main or failed preflight leaves the current process running. Check `report.tools.upgrade_error` and reissue the command after resolving the problem. To restore the bundled launcher after a bad release, stop the worker and reinstall the known-good ZIP. The installer resets the marker. Retained release directories contain code only. Changes to the bootstrap launcher, module inventory or prerequisites may need another installer.

## Cartoon tools after an update

A code update never installs binaries, changes launchers or sets environment variables. After `upgrade-worker` reports the new SHA, the render worker fast-forwards its engine checkout at each start before it advertises cartoon backends, so identities follow main. Installing or repairing Godot and ThorVG is a separate, one-time console step: stop the idle worker, run `zsh "$w/.worker-$(cat "$w/.active-worker")/Prepare-Aether-Worker.command" --cartoon` from Terminal in the logged-in GUI session (use `$w/Prepare-Aether-Worker.command` when there is no marker), then restart from Finder. Repeat it after main changes `director/cartoon_thorvg.cpp`, or when `farmctl workers --json` stops listing a `cartoon_*` backend. Older releases reject `--cartoon` with a usage message. See [Cartoon jobs](README.md#cartoon-jobs-aether-13--f4) for the display checklist and rollback.

## Remote benchmark

```sh
job=$(farmctl submit benchmark --worker worker-03)
farmctl jobs
# After publication
farmctl fetch "$job" "./benchmark-$job"
```

Use an otherwise idle worker on AC power with production tools and at least 2 GiB free. The coordinator checks the advertised capability at submission and claim. A worker also has to request benchmark assignments explicitly. W0.2 workers must upgrade before taking jobs on a W0.4 coordinator.

The short preset runs 1, 2 and 4 processes once each over [430, 434) and [1014, 1018) at 1920 × 804, 2 spp, batch 1 and seed 15. No custom ranges, project assets or arbitrary arguments are accepted. The worker refreshes the engine from main, prebuilds Core once and writes individual EXRs and logs to its attempt workspace. Budget about 640 MiB during the run.

New attempts return `attempt.json`, `farm.json`, `timing.json` and `comparison.json`. Worker total includes refresh and build. Use the comparison's per-trial elapsed times for speedup. The coordinator and editor verify the fixed settings, schedule, timings, summaries and reported join and serial hashes. The worker alone rereads the EXRs. GPU utilization and overlap remain unavailable. Render operations that produce movies retain their normal decoder checks.

## Long comparison and full film

Use a worker reporting `gpu_benchmark_long` and `gpu_benchmark_film` after the idle update. Keep main fixed until both jobs finish. The coordinator supplies the published comparison by hash. Allow at least 80 GiB free for both jobs together. Each job is checked independently at submission and claim (50 GiB for the comparison, 32 GiB for the film). The worker retains the film EXRs and all logs.

```sh
job=$(farmctl submit benchmark-long --worker worker-03)
farmctl jobs
farmctl workers --json
# After publication
farmctl fetch "$job" "./long-$job"
film=$(farmctl submit benchmark-film "$job" --worker worker-03)
# After the film publishes
farmctl fetch "$film" "./film-$film"
```

The long preset measures both complete joins in [420,468) and [1004,1052), with 96 incoming frames and 40 witnesses per trial. Each of three rounds rotates the starting position by two. Modes p1, p2 and p4 use one-shot rendering in one, two and four processes. Modes f1, f2 and f3 use one resident process with one, two and three lanes. All 18 trials must match the first serial control. The film job requires the published comparison from the same worker and revision. It uses four processes by default, verifies the 1,480 rows in chunk order, checks the sampled rows against serial and exports 1,440 graded silent frames. This does not change production defaults. Worker heartbeat progress is under `report.tools.benchmark_progress`.


### Process scaling

Run `job=$(farmctl submit benchmark-scale --worker worker-03)` with an updated coordinator and a worker advertising `gpu_benchmark_scale` on AC with 36 GiB free. Fetch the published report with `farmctl fetch "$job" "./scale-$job"`. This comparison uses the same long windows and settings. Each round starts with serial, then rotates 4, 6 and 8 processes across the three positions. All 12 trials must match serial including every witness. Use the published scaling job ID with `farmctl submit benchmark-film "$job" --worker worker-03` to render with four processes. Add `--processes 8` to opt into eight on an updated worker. The scaling report can come from an earlier commit. The worker checks that the renderer and render inputs match before starting, and the coordinator checks that the sampled frames and witnesses match before publication.

### Benchmark cleanup

New `benchmark`, `benchmark-long` and `benchmark-scale` publications queue cleanup in the same transaction. After eligible renders, the original continuous worker on AC claims the task. A disconnected worker can resume on its next idle poll. The worker checks the attempt identity and published comparison hash, locks each range and removes only matching `linear.exr` files from that attempt. It keeps the comparison used for film selection, frame metadata, logs and movies. The claim never scans other workspaces; workspace reclamation and the frame-cache cap happen in the worker's own housekeeping. Production caches are kept for resume. Upgrading either side does not schedule past jobs.

Use `farmctl status JOB` to inspect `cleanup`. A null value means no cleanup was scheduled. A pending task needs an updated worker running continuously. A complete or partial receipt counts removed files, logical bytes removed, files already missing and skipped entries. Missing files can reflect a replay after a lost reply. Locked ranges, modified files and unsafe links are left for manual inspection. A missing or corrupt coordinator report blocks deletion. Cleanup does not change publication status or reduce the space needed during a comparison.
