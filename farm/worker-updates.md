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

## Remote benchmark

```sh
job=$(farmctl submit benchmark --worker worker-03)
farmctl jobs
# After publication
farmctl fetch "$job" "./benchmark-$job"
```

Use an otherwise idle worker on AC power with production tools and at least 2 GiB free. The coordinator checks the advertised capability at submission and claim. A worker also has to request benchmark assignments explicitly. Legacy workers can still take their existing operations.

The only remote preset runs 1, 2 and 4 processes once each over [430, 434) and [1014, 1018) at 1920 × 804, 2 spp, batch 1 and seed 15. No custom ranges, project assets, long trials or repeated trials are accepted. The worker refreshes the engine from main, prebuilds Core once and retains the individual EXRs and logs in its job scratch directory. Budget about 640 MiB per job there.

The returned files are `farm.json`, `timing.json` and `comparison.json`. Worker total includes refresh and build. Use the comparison's per-trial elapsed times for speedup. The coordinator and editor verify the fixed settings, schedule, timings, summaries and reported join and serial hashes. The worker alone rereads the EXRs. GPU utilization and overlap remain unavailable. Render operations that produce movies retain their normal decoder checks.
