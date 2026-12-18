# Aether Render Farm · W0.4

[Roadmap](../docs/roadmaps/farm/README.md) · [Local Director preview](../director/preview.md)

One Mac runs the coordinator. Send a small, single-use ZIP to each other Mac on the same LAN. The worker connects back over HTTPS, checks Metal and reports its tools and resources. There is no SSH, VPN, shared drive or incoming worker port. Use the [render launcher](#render-on-another-mac) to accept scored previews, sequence edits and *The Last Drop* production ranges. The original discovery launcher only reports eligibility. Unchanged inputs and builds are reused, transfers resume and queued or interrupted work [recovers](#queue-retries-and-recovery).

## Blender jobs

`submit blender PROJECT_DIR [--cwd SUB] --arg=-P --arg=scene.py` runs Blender on a worker and returns new or changed files under `blender/`. **This is the one operation that executes editor-supplied scripts.** Anyone holding the editor credential can run code on a worker that opts in, so only workers started with `AETHER_ALLOW_BLENDER=1` (or `--allow-blender`) take these jobs. They need Blender in `/Applications`.

## On the coordinator Mac

Use a trusted private network. From the Aether root with uv, OpenSSL, FFmpeg and FFprobe installed, initialize **once**. Skip initialization if this Mac already has coordinator state.

```sh
farmctl() { uv run --frozen --project farm python -m farm "$@"; }
farmctl init
farmctl editor "$HOME/.aether/farm/editor.json"
farmctl package studio-01 "$HOME/Downloads/Aether-studio-01.zip"
./farm/Start-Coordinator.command
```

Keep the coordinator window open. The launcher tries en0 then en1 and binds one private IPv4 address. Pass the interface explicitly if needed, e.g. `./farm/Start-Coordinator.command en1`. The equivalent CLI is `farmctl serve --bind "$(ipconfig getifaddr en1)"`. Stop with Control-C. Neither process installs a background service.

By default the package uses the mini's Bonjour name (`MacName.local`) and TCP 8443. Both Macs must be able to resolve that name and reach the port. Guest Wi-Fi isolation can block connections. If Bonjour is unavailable, choose a stable LAN address with `farmctl init --host 192.168.1.20` **before** making packages. Bind the same interface when serving. No router port forwarding is needed.

## On the worker Mac

1. Privately transfer the ZIP, for example by AirDrop. Extract it in a writable folder. Use a separate ZIP and name for each Mac.
2. For rendering, open **Setup-And-Start.command** once to install prerequisites and start the worker. Use **Start-Render-Worker.command** on subsequent starts. For discovery alone, open **Start-Worker.command** in the extracted folder. The worker uses Apple's Python 3.9+ and Clang from the Xcode command line tools. No checkout or pip installation is required for registration. The launcher is an unsigned script. Review the files before opening them.
3. Leave the window open. The first successful heartbeat consumes the invitation. A fresh device key stays with this extracted folder. Reopen the same launcher to reconnect. Keep the folder private and discard the original ZIP after enrollment.

An online Mac can still be missing render tools. Restart after installing or changing tools. To check existing render environments and the right scratch volume, run from the extracted folder with absolute paths.

```sh
./Start-Worker.command --scratch /Volumes/RenderSSD \
  --preview-python /path/to/Aether/resonance/.venv/bin/python \
  --production-python /path/to/linear/bin/python
```

The preview check looks for the [Resonance environment](../resonance/), Xcode Metal compiler, Clang, FFprobe and FFmpeg with H.264 and AAC. Production checks the [linear environment](../examples/integration/LINEAR.md#reproduce-on-apple-silicon), Make, Clang, FFprobe and FFmpeg with H.264, HEVC and ALAC. Defaults are `resonance/.venv/bin/python` and `build/linear/bin/python` relative to the extracted folder for discovery or to the selected Aether checkout for rendering. The ZIP contains neither environment. The probe checks imports and encoder listings. It does not verify a Library pin, instruments, codec bit depth or a project render.

The scratch volume defaults to the home directory. AC power is required by default. Unknown power blocks eligibility too. Pass `--allow-battery` to opt out. Use `--once` for a single registration or connectivity check. The worker caps Director's frame cache at 24 GiB by default; pass `--cache-limit BYTES` to change it, or `0` to keep every frame.

## Inspect and revoke on the coordinator

In a second terminal at the repo root, define the same farmctl function.

```sh
farmctl() { uv run --frozen --project farm python -m farm "$@"; }
farmctl workers
farmctl workers --json
farmctl check studio-01 preview --disk-gib 2 --memory-gib 8
farmctl check studio-01 production --disk-gib 40 --memory-gib 16
```

The list checks for a readable physical memory size and at least 1 GiB free as a basic screen. The check command applies your actual minimum free space and installed memory requirements. The examples are illustrative. Exit 0 means eligible, 1 means blocked. The worker samples power and disk every 10 seconds. After 30 seconds without a report the coordinator marks it offline. Tool versions and Metal results are sampled at startup.

To retire a machine or invalidate an unused ZIP, run `farmctl revoke studio-01`. This is permanent for that identity. Use a new name and ZIP to re-enroll. Invitations remain usable until claimed or revoked. Never share an extracted folder containing a device key. The worker credential allows reporting status and handling only jobs assigned to that worker. Administrative commands use local SQLite.

Keep `~/.aether/farm/` private. It holds the database, server settings, certificate and private key. Packages contain the public trust certificate, invitation, launchers and worker code. Keep the editor credential and coordinator private key off workers. The coordinator discards the signing key at initialization. To rotate the 365-day certificate or change the advertised hostname, provision a new state directory with `farmctl --state /absolute/path init`, use that same flag for every subsequent command including serve, and issue new packages. The double-click coordinator launcher uses the default state only.

## Verify W0.1

Run `uv run --frozen --project farm python -m unittest farm.test_farm` for registry and policy tests. For the two-Mac acceptance test, use a disposable worker name. Record both machines and the worker's JSON report. Stop the worker for 31 seconds, check that eligibility fails, then restart from the original folder. Check an oversized disk request and a missing interpreter. On a laptop, unplug it and confirm the AC restriction. Revoke the worker and confirm that its next heartbeat fails. Redact keys and invitations from evidence.

## Render on another Mac

See [worker self-update and the remote GPU smoke test](worker-updates.md) for the one-time installer and subsequent coordinator requests.

Use a W0.2 ZIP. A W0.1 ZIP can still register but cannot render. The two launchers share an identity. Run only one at a time. The worker never installs or executes source code supplied by an editor. It runs fixed operations from a trusted local checkout, including the Library's Python composer.

### One-time prerequisites

New worker packages include setup. For an existing W0.2 worker, export a credential-free update on the editor Mac and transfer the ZIP to the worker Mac.

```sh
uv run --frozen --project farm python -m farm worker-update "$HOME/Downloads/Aether-Worker-Update.zip"
```

Stop the worker with Control-C. Extract the update and run **Install-Worker-Update.command**. Choose the original folder containing `device.key` and `coordinator.pem`. The installer preserves registration, runs setup and starts rendering from that folder. An update exported on the coordinator can restore a missing `worker.json` when the certificate matches. A lost device key requires a new enrollment package.

For setup alone, export `uv run --frozen --project farm python -m farm prerequisites "$HOME/Downloads/Prepare-Aether-Worker.command"`. This standalone script contains no enrollment secrets.

1. Run **Prepare-Aether-Worker.command** on the worker Mac. It checks Apple developer tools, downloads the [Metal toolchain](https://developer.apple.com/documentation/xcode/downloading-and-installing-additional-xcode-components) if missing, tests shader compilation and checks FFmpeg codecs. Missing uv or FFmpeg is installed via an existing Homebrew. Full Xcode, license acceptance, GitHub access or macOS approvals can require a manual step. Rerun after completing that step.
2. The script fetches missing checkouts of [Aether](https://github.com/naiduasn/Aether) and [Aether Library](https://github.com/naiduasn/aether-library) from GitHub under `~/codebase`, installs Python 3.12.9 and the Resonance and linear environments under Aether, then checks a Director fixture and the production plan. Both repositories follow GitHub `main`. Setup fast-forwards clean checkouts and stops if an update would overwrite local work. Existing compatible environments are reused. To verify without installing, run the file with `--check`.
3. Once it prints **Prerequisites verified**, stop any old worker with Control-C. Open **Start-Render-Worker.command** from the original extracted ZIP or use the printed command for nondefault paths. **Start-Worker.command** alone runs discovery only. The worker needs a writable build directory. Pass `--scratch /Volumes/RenderSSD` to select another scratch volume.

Submission reads the latest Aether `main` from GitHub. Before rendering, the worker refreshes the configured repositories from GitHub, so both Macs need GitHub access. If Aether advances while a job waits, resubmit it to use the new revision. Director asset locks and Python dependency versions still apply. Rerun setup when dependencies change. For manual setup use `uv sync --frozen --project resonance` and the [linear environment](../examples/integration/LINEAR.md#reproduce-on-apple-silicon) at `build/linear`. For production only, use `./Start-Worker.command --engine /path/to/Aether`.

### Submit and fetch

The coordinator can also act as editor. For a separate editing Mac, privately transfer the editor profile and use `python -m farm --editor /path/to/editor.json` under the same uv project. The profile authorizes submission and reading **all jobs**. Keep one trusted editor profile per farm. Issuing a new profile at a fresh path invalidates the previous one. On an existing W0.1 coordinator, run the editor command once and restart the coordinator using the updated checkout.

From the editing Mac's Aether root, use the name from the worker ZIP or omit `--worker` to let any eligible worker take the job. This example assumes a local editor profile at the default path and the [Windward instruments](../examples/windward/music/README.md) already downloaded.

```sh
farmctl() { uv run --frozen --project farm python -m farm "$@"; }
ins="$PWD/examples/windward/music/instruments"
job=$(farmctl submit preview ../aether-library/fixtures/after-the-rain.json \
    --frames 24:48 --width 320 --samples 1 --instruments "$ins" --worker studio-01)
farmctl logs "$job" --follow
# After publication, use a fresh destination. The editor can disconnect after submission.
farmctl fetch "$job" "./take-$job"
open "./take-$job/movie.mp4"
```

For a [sequence](../director/sequence.md), keep referenced JSON projects beneath the edit directory. Omit `--instruments` for projects without sampled music. Frames are absolute and stop-exclusive. Omit the range for a full shot or edit.

```sh
farmctl submit sequence edit.json --frames 192:264 --instruments "$ins"
farmctl submit production --frames 431:434 --samples 1 --outputs exr
farmctl jobs                      # queue, attempts and results as JSON
farmctl status "$job"             # one job, including its frozen spec
```

The production operation wraps [range recovery](../examples/integration/RECOVERY.md), read-only verification and silent 10-bit excerpt export. It requires a range. The editor gets a review movie, render manifest, ordered log, timing, receipt and `attempt.json`. This path does not produce the final scored HEVC master.

### Cartoon jobs (Aether 1.3 · F4)

A [cartoon project](../director/cartoon.md) carries its own Library. Lock it first, then submit with the cartoon Library folder. Omit `--instruments`.

```sh
lib=examples/biscuit/library
farmctl submit sequence examples/biscuit/film.json --library $lib --worker studio-01
farmctl submit preview examples/biscuit/biscuit.json --library $lib --frames 192:264 --backend synthetic
```

- **Bundle.** Submission sends the project and exactly the Library files its lock pins, under `library/`. Each file must match its pin. Allowed files are `library.json` and `cast|sets|props|dialogue/NAME/…` ending in `.json`, `.wav` or `.svg`. JSON must be strict. WAVs must be complete 16-bit PCM under `dialogue/`. SVGs must be static and self-contained. The editor refuses links in the Library. The coordinator and the worker each refuse extra, missing, damaged or substituted files. They also refuse unknown project, Library or lock versions, a tampered lock digest and another file type, such as a script. SVGs cannot contain a DTD, entities, scripts, `foreignObject`, event handlers or `href`, `src`, `url()` or `@import` outside the file. The output aspect is the canvas aspect.
- **Backends.** `--backend` selects `synthetic` (default), `godot` or `thorvg`. There is no fallback. Workers run only installed adapters from this fixed list in `director/cartoon_backend.py`. At startup a worker advertises `cartoon_NAME` with the identity each adapter reports. A missing or broken adapter is not advertised. Only an advertising worker claims the job. A submission pinned to a worker that lacks the backend gets HTTP 409. `--backend-identity HEX` also requires that exact identity, as shown by `farmctl workers --json`.
- **Cartoon tools on a worker (opt-in).** Workers do not need them for Metal or synthetic jobs, and never need Rhubarb: lip-sync cues travel in the lock. To add Godot and ThorVG, sit at the worker's console, logged in and unlocked, with a display or dummy plug attached and awake. Stop the idle worker with Control-C, then run the newest setup helper from Terminal with `zsh` (a self-updated release is written without the exec bit):

  ```sh
  w=/path/to/registered-worker-folder   # the one with device.key
  p="$w/Prepare-Aether-Worker.command"; [[ -f $w/.active-worker ]] && p="$w/.worker-$(cat $w/.active-worker)/Prepare-Aether-Worker.command"
  zsh "$p" --cartoon
  ```

  It runs the normal full setup, then installs or verifies Godot 4.7.1 at `~/Applications/aether/Godot-4.7.1.app` (binary SHA-256 `ecc8da2d60100102cfca6e833d3860d7436b46ae062fa072ce89a6c95d664a3f` and `codesign --verify --deep --strict`) and builds ThorVG 1.1.4 into `~/Library/Caches/aether/thorvg/`. Finally it probes both and requires `director.cartoon_backend available` to list `synthetic`, `godot` and `thorvg`. Setup still fetches both main branches. It reuses valid Godot and ThorVG installs without downloading either tool. A missing or damaged Godot is downloaded into a staging folder beside it, verified, and only then swapped in, with the old copy renamed to `Godot-4.7.1.app.broken-<time>-<pid>`. A failed download or a bad archive leaves the existing app untouched. A damaged ThorVG folder is rebuilt and the old one is kept as `….broken-<time>-<pid>`. Restart the worker from Finder with **Start-Render-Worker.command** afterwards. Keep the display awake while it runs, for example with `caffeinate -dis` in a second Terminal window. To use local archives, set `AETHER_GODOT_ZIP` to the official `Godot_v4.7.1-stable_macos.universal.zip` and `AETHER_THORVG_TARBALL` to the pinned ThorVG tarball. Both are still verified against the pins. ThorVG also needs PyPI for its build tools.
- **Godot lookup.** `AETHER_GODOT` wins, then the managed app above, then `godot` on `PATH`. A managed app that fails the pin is refused rather than skipped, so a stale Homebrew `godot` is never picked up silently. Headless runs, a plain SSH shell, a locked screen or a sleeping display all fail with a refused draw. The worker runs one job at a time, so there is only one Godot render at once. See [cartoon_godot.md](../director/cartoon_godot.md).
- **Startup.** A render worker first fast-forwards its engine checkout (`Prepare … --refresh-engine`, at most five minutes; a failure is logged and the current checkout is used), then samples the backends once. If Godot is found it renders the probe once, and when that fails only `cartoon_godot` is withheld until the next restart. Heartbeats never re-probe. Restart the worker after installing or repairing a tool, or after a main change to an adapter, so the advertised identities are current.
- **Updates and repair.** `farmctl upgrade-worker` delivers code only: worker modules and this setup helper. It never installs or repairs Godot or ThorVG. Run `--cartoon` again after any main change to `director/cartoon_thorvg.cpp`, because that selects a new ThorVG build folder, and the backend stays unadvertised until it is built. Also rerun it whenever a tool goes missing, for example after a cache cleaner empties `~/Library/Caches`. To roll back a tool, rename or remove the app or the ThorVG folder and restart the worker. Check the advertised backends again. If the managed app is absent, Godot can still be found via an override or PATH.
- **Adapter failures.** An adapter that exits nonzero fails the attempt even after it has streamed some frames. The Director frame cache publishes a range only after its renderer succeeds, and nothing falls back to another backend.
- **Worker.** A cartoon attempt needs no Metal build and no installed Library. The worker checks the shipped bytes again and recomputes the backend identity after refreshing `main`. It records both in `attempt.json` and renders through `director.preview` or `director.sequence` with `--backend`, `--aspect` and the Director frame cache. Frame keys include the backend identity.
- **Verification.** The coordinator and fetch require the job's backend and identity, a matching `attempt.json` and the job's aspect, height and range. Receipt Library pins must equal the shipped files. Synthetic receipts keep the F0 format. Other backends add `cartoon_backend`.
- **Rehearsal.** `zsh farm/rehearse-cartoon.zsh resonance/.venv/bin/python` runs a loopback coordinator and one packaged worker with an empty cache. It submits The Biscuit from a clean clone and kills the worker mid-render. The retry must publish, and the fetched frames and PCM must equal a direct local export. It also records editor-side and coordinator-side refusals in `evidence.log`.

### Reuse inputs and resume transfers

- **Content reuse.** Every input and result travels as a file named by its SHA-256. Submission hashes the selected project files and instruments, asks the coordinator which are missing and uploads only those. The 200 MiB instrument bank crosses the network once per coordinator. Each worker keeps verified inputs under `<scratch>/aether-cache/blobs` and downloads only files it lacks. Submit and fetch print transfer statistics as JSON on stderr. Each attempt records input reuse, build reuse and phase times in `attempt.json`.
- **Immutable snapshots.** Bytes are hashed once on the editor and checked again by the coordinator. Editing or replacing a project after acknowledgement cannot change the job. A file that changes between hashing and upload fails the submission. Resubmit.
- **Resumable transfers.** An interrupted upload keeps its received bytes. The next submit or result upload continues from the coordinator's offset. Downloads continue with HTTP ranges into `.<destination>.<job>.partial` beside the destination. Rerun the same fetch command. The coordinator hashes each upload when complete and discards a mismatch. Fetch and the worker hash each download. A damaged partial file restarts once from zero. Nothing reaches publication or the destination until every hash and receipt check passes.
- **Build cache.** The worker reuses `build/core` when `engine/core.mm`, the Makefile, the compiler, the Metal toolchain and the macOS build are unchanged. Director keys `build/preview` by its sources and flags. The worker adds the toolchain to that key. Previews and sequences also use Director's score and source-frame cache under `<scratch>/aether-cache/director`. A shader edit invalidates affected frames without rebuilding unchanged binaries. Between jobs the worker drops the oldest frames until the cache fits `--cache-limit` (24 GiB by default). A dropped frame is a cache miss, so the next render recomputes it.
- **Logs.** The worker streams its render log every 10 seconds while the lease is renewed. `farmctl logs JOB` prints the latest attempt. Add `--follow` to wait until the job finishes, or `--attempt ID` for an earlier attempt. The coordinator keeps the stream; the local copy goes with the attempt workspace.
- **Explicit heavy artifacts.** A default fetch returns compact review files. Submit with `--outputs exr` for production EXRs or `--outputs stems` for preview and sequence stems. Fetch them with `--exr` or `--stems`. Sequence stems retain their shot directory under `stems/`. Each returned EXR must match its row in `ready.jsonl`. Otherwise EXRs stay in the worker's production cache.

### Queue, retries and recovery

- **Priority and assignment.** Jobs run in priority order (`--priority -100` to `100`, default 0), then in submission order. Change a queued job with `farmctl priority JOB N`. `--worker` pins a job to one Mac. Without it the first eligible worker claims the job. One Mac runs one job at a time. The queue, priorities, retries and attempts persist in SQLite and survive a coordinator restart. A restart also gives running attempts a fresh lease.
- **Attempts and fencing.** Each claim creates an attempt with its own ID, lease and workspace `<scratch>/aether-attempt-<id>`. Only the current attempt can read inputs, renew, stream its log or publish. Expiry, revocation, cancellation, a battery drain or a newer attempt fences the old ID. A late result receives HTTP 409. A job publishes at most once. The worker removes a workspace as soon as its outputs are published, or after it reports a failure. Benchmark workspaces stay until the cleanup claim, then are removed once idle for 48 hours.
- **Retries.** `--retries N` (0–5, default 1) bounds automatic retries. A lost lease, worker crash, revocation or transient process or network failure spends one retry. A changed `main` fails immediately. A Director subprocess failure, including a stale Library lock, spends a retry. When a worker restarts and claims again, its previous attempt is marked abandoned and retried. A W0.2 worker cannot claim jobs. Its status says to install the update.
- **Cancellation.** `farmctl cancel JOB` cancels a queued or running job. The worker sees the fenced lease within about 10 seconds and terminates the render's process group. Nothing from that job can be published or fetched.
- **Battery drain.** A worker that requires AC power and reports battery or unknown power is drained. The coordinator withdraws its running attempt and requeues the job without spending a retry. The worker stops rendering. Another eligible Mac, or the same Mac back on AC power, picks it up.
- **Production recovery.** A production attempt renders into `<scratch>/aether-cache/production/<job>-<renderer>`. The renderer key hashes the output of `build/core --identity` and the binary itself. A retry on the same Mac with the same renderer reuses that cache. The range driver's lock keeps one writer. Core reuses sealed EXRs, rebuilds damaged or missing ones and verifies the joins before the excerpt. Any other renderer or Mac starts a fresh cache. `attempt.json` reports `resumed` or `fresh` and the reused and rendered rows.
- **Fresh previews.** Previews and sequences always restart in a new attempt workspace. Only Director's verified score and frame cache carries over.

### Acceptance and limits

- Each file is limited to 1 GiB and logs to 64 MiB per attempt. The coordinator acknowledges after every input is stored, hashed and checked and the job is committed in SQLite.
- The worker checks its engine revision, renders and verifies locally and renews a 120-second lease while busy. The coordinator checks the receipt against the job, independently probes and decodes the movie, then publishes. Fetch checks every downloaded hash and the receipts before renaming the staging folder into place. Original Director receipts retain the worker's movie filename. The transported movie is always named `movie.mp4`.
- An engine mismatch, failed decode, revoked identity or fenced attempt cannot publish. Use `farmctl status JOB` for attempt history and errors, and `farmctl logs JOB` for details.
- **Benchmark cleanup.** Once a new short or long comparison publishes, the idle worker on AC removes its verified trial EXRs. Existing workspaces, failed attempts, film and production renders are excluded. See [cleanup receipts and retention](worker-updates.md#benchmark-cleanup).
- The coordinator keeps blobs under `~/.aether/farm/blobs`, partial uploads under `blobs/partial` and logs under `logs`. Workers keep input blobs, Director's cache and production caches under the scratch volume; they reclaim attempt workspaces and trim the frame cache automatically at startup and between jobs. Allow room for inputs, raw sequence frames, outputs and any requested EXRs.
- Keep the coordinator and worker awake. A worker killed without its render processes can leave a range driver running. A retry waits up to five minutes for the previous range driver to release its lock. If a previous driver remains stuck, inspect it before retrying. No third-party relay is involved. The service runs only while its launcher remains open.

### Upgrade a W0.2 farm

The coordinator upgrades its state in place at startup and never deletes W0.2 archives.

1. Stop the coordinator with Control-C. Let running jobs finish first if possible. Back up the state folder with `ditto ~/.aether/farm ~/.aether/farm-w02-backup`.
2. Update the coordinator checkout to `main` and start it again. Published W0.2 results become fetchable files. Queued W0.2 jobs keep their place. A job that was running has no fencing ID, so it is requeued. Its old worker can no longer publish.
3. After merging, use [idle self-update](worker-updates.md) for workers that advertise `worker_revision`. For older workers export `farmctl worker-update` and [install it](#one-time-prerequisites). A W0.2 worker stays online but blocked with the reason *install the W0.4 worker update*.
4. Update every editing Mac. Earlier editor CLIs cannot submit or fetch from a W0.4 coordinator.

To roll back, stop the coordinator, restore the backup folder and run the W0.2 checkout. Jobs submitted after the upgrade are not visible to W0.2.

### Reproduce W0.2–W0.4

Run `uv run --frozen --project farm python -m unittest farm.test_farm farm.test_jobs`. The job tests cover resumable and corrupted transfers, content reuse, the worker's blob cache, log streaming, priority, retries, late-result fencing, cancellation, battery drain, coordinator and worker restarts, process-group cancellation, renderer-keyed production caches and the W0.2 state upgrade. They need no GPU.

The [Metal rehearsal](rehearse.zsh) runs the real coordinator and two packaged workers on one Mac over loopback HTTPS. It uses a new state folder under ignored `build/` and local bare copies of this checkout's `HEAD` and the Library as GitHub `main`, so it can commit a shader edit without touching GitHub, `~/.aether/farm` or registered workers. Run it sequentially from Aether with a combined test environment.

```sh
uv venv --python 3.12.9 build/farm-test
uv pip install --python build/farm-test/bin/python ./resonance numpy==2.5.5 OpenEXR==3.5.5 pillow==13.0.0
zsh farm/rehearse.zsh ../aether-library build/farm-test/bin/python
```

The script records `evidence.log`, `transfers.jsonl` and each fetched `attempt.json`.

- **W0.2.** A direct `--expect` replay of the fetched preview, both sides of a dissolve and a stale lock that yields no fetchable result.
- **W0.3.** A cold submission killed after about 60 MB with one partial blob corrupted on the coordinator, then resumed. A warm resubmission and a one-shader commit to the local `main`. The project file is edited while its job renders. An EXR fetch is killed, one partial file corrupted, then resumed.
- **W0.4.** A coordinator restart during a production render. A worker crash at the Motion–World join, one damaged EXR and a late result from the crashed attempt. Cancellation of a running preview and a queued production job. A preview crash followed by a fresh workspace, priority order and a revoked worker whose production job moves to a second worker with its own cache.

For two-Mac acceptance, repeat with the physical hosts and close the editing Mac between submission and fetch. Unplug a laptop worker during a render to confirm the drain.
