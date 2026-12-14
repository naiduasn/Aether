# Aether Render Farm · W0.2

[Roadmap](../docs/roadmaps/farm/README.md) · [Local Director preview](../director/preview.md)

One Mac runs the coordinator. Send a small, single-use ZIP to each other Mac on the same LAN. The worker connects back over HTTPS, checks Metal and reports its tools and resources. There is no SSH, VPN, shared drive or incoming worker port. Use the [render launcher](#render-on-another-mac) to accept scored previews, sequence edits and *The Last Drop* production ranges. The original discovery launcher only reports eligibility.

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

The scratch volume defaults to the home directory. AC power is required by default. Unknown power blocks eligibility too. Pass `--allow-battery` to opt out. Use `--once` for a single registration or connectivity check.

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

From the editing Mac's Aether root, use the name from the worker ZIP. This example assumes a local editor profile at the default path and the [Windward instruments](../examples/windward/music/README.md) already downloaded.

```sh
farmctl() { uv run --frozen --project farm python -m farm "$@"; }
ins="$PWD/examples/windward/music/instruments"
job=$(farmctl submit preview ../aether-library/fixtures/after-the-rain.json \
    --frames 24:48 --width 320 --samples 1 --instruments "$ins" --worker studio-01)
echo "$job"
farmctl jobs
# After publication, use a fresh destination. The editor can disconnect after submission.
farmctl fetch "$job" "./take-$job"
open "./take-$job/movie.mp4"
```

For a [sequence](../director/sequence.md), keep referenced JSON projects beneath the edit directory. Omit `--instruments` for projects without sampled music. If supplied, the entire manifest bank travels with the job, about 200 MiB. Frames are absolute and stop-exclusive. Omit the range for a full shot or edit.

```sh
farmctl submit sequence edit.json --frames 192:264 --instruments "$ins" --worker studio-01
farmctl submit production --frames 431:434 --samples 1 --worker studio-01
```

The production operation wraps [range recovery](../examples/integration/RECOVERY.md), read-only verification and silent 10-bit excerpt export. It requires a range. The worker retains the EXRs under `<scratch>/aether-<job-id>/output`. The editor gets a review movie, render manifest, ordered log, timing and receipt. This path does not produce the final scored HEVC master.

### Acceptance and limits

- Each submission is an uncompressed ZIP of data files and a hash manifest. Each transfer is limited to 1 GiB. The coordinator acknowledges after checking the archive, storing it and committing the job in SQLite. Reusing a filename on the editor does not change an accepted job.
- Only the named, eligible worker may claim the job. The worker checks its engine revision, renders and verifies locally, and renews a 120-second lease while busy. The coordinator checks the receipt against the job, independently probes and decodes the movie, then publishes the result once. Fetch checks the transfer digest and receipts before renaming a fresh folder into place. Original Director receipts retain the worker's movie filename. The transported movie is always named `movie.mp4`.
- An engine mismatch, failed decode, revoked identity or expired attempt cannot publish. Inspect `farmctl jobs` for errors and the worker's `render.log` for details. A blocked job stays queued. A failed attempt requires a new submission. W0.2 has no automatic reassignment, resume, pruning or cancellation. Allow room for the entire input archive, its extracted files, raw sequence frames and output. The basic disk screen is not a per-job capacity estimate.
- Keep the coordinator and worker awake. No third-party relay is involved. The service runs only while its launcher remains open.

### Reproduce W0.2

Run `uv run --frozen --project farm python -m unittest farm.test_farm farm.test_jobs`. The [Metal rehearsal](rehearse.zsh) uses temporary loopback HTTPS state, a real packaged worker, the installed Library fixtures and the instrument bank. It leaves private evidence under ignored `build/`. Run sequentially from Aether with a combined test environment.

```sh
uv venv --python 3.12.9 build/farm-test
uv pip install --python build/farm-test/bin/python ./resonance numpy==2.5.5 OpenEXR==3.5.5 pillow==13.0.0
zsh farm/rehearse.zsh ../aether-library build/farm-test/bin/python
```

The script moves the editor project away after submission, compares the fetched receipt with a direct `--expect` run, checks both sides of a dissolve, counts five EXRs at the Motion–World join and confirms that a stale lock yields no fetchable result. For two-Mac acceptance, repeat with the two physical hosts and close the editing Mac between submission and fetch.
