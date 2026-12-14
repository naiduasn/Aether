# Editing the 0.8 preview

A quieter splash and storm can now be auditioned against the whole minute without rendering a single frame. The sound pass is optional. The original [silent proof](proof/flight.mp4) stays in place.

## Restart and change one part

Use the [rebuild environment](README.md#rebuild). If the silent film is already built with this version, skip the first command. Allow 5 GB for the experiments.

```sh
film=build/drop08/film
"$py" -m examples.integration "$film" --handoff
"$py" -m unittest examples.integration.test_cache examples.integration.test_integration
"$py" -m examples.integration.test_cache build/drop08/edits "$film.takes"
```

If a render fails, repeat the first command. Each successful part commits its receipt last. An interrupted World leaves Motion available. A missing, truncated or changed take is a miss. Only completed parts survive, with no within-part resume. For an existing v2 film, add `--reuse` to replace the same revision after successful assembly. This clears derived review files. Re-run the checker. For a new revision, use a new output directory with `--cache "$film.takes" --timeline edit.json --expected-revision FULL_SHA256`. The checker accepts that revision as its second argument. The sound handoff remains pinned to #21.

The Metal exercise uses a warm #21 cache with no prior dimmed take. It makes two complete silent films without modifying source files.

* **sound** moves the Resonance cloud cue to 40.7 s. Revision `1704ce6a…` retains the resolved Aether digest. All three parts hit, with zero renderer dispatches. Their original `rendered_revision` stays `6bcaaee8…`. Validation and silent re-encode took 3.09 + 10.06 s. The MP4 revision changed and the video packet payload digest stayed `99857e65…`. This is a cache test. The old score cannot be used for the new timeline.
* **orbit** changes only the generated Atmosphere Metal, ramping to an 8% reduction in output RGB from 50 to 55 s, after the overlap. Motion and World hit. Atmosphere rendered 424 frames in 30.59 s and its raw SHA changed from `21b01174…` to `6a8f65eb…`. Both joins passed. Preparation and render plus assembly took 33.77 + 10.60 s. Changing pixels inside a handle can require a matching edit to its neighbour.

Each invocation builds the host and tracked camera exporter in fresh scratch. Keys include the resolved picture job, spans, tails, stride, mode, raster, fps, host executable, Clang project dependencies including Cinema, exported pose data, default Metal device and registry ID, OS build, compiler version, generated Metal and noise bytes. The opening also includes Motion's trajectory. Motion embeds World code, so changing the shared river can affect both parts. A changed picture job conservatively invalidates all parts. The full Director revision identifies the requested cut separately.

Use a trusted local checkout and private cache, one writer, stable inputs and device during the run. Same-volume hard links share raw and trace bytes. Treat them as read-only. SHA-256 detects accidental damage, not a malicious rewrite of both bytes and receipts. The program checks lengths, hashes, every traced shutter pose and both raw overlaps. It never adopts legacy takes. A new output directory publishes by rename. In-place replacement writes picture.json last. After interruption during replacement use a fresh output with the same cache. An abrupt stop can leave scratch directories behind. Killing the parent alone can leave the Metal process running. An incomplete take is never reused. Keep cache and output on the same volume for hard links.

## Turn down effects by 3 dB

Use a writable copy of the trusted Resonance R1.0 proof with production-report.json, lastdrop-master.wav, lastdrop.mp4 and the four float WAVs in stems/. Set `r10` to a checkout providing the external remix CLI with its environment installed. These files and that CLI are separate prerequisites for the sound experiment only. Integration imports no Resonance code. No instruments or new score synthesis enter the timer.

```sh
/usr/bin/time -p "$py" -m examples.integration.remix --cache "$film.takes" \
  "$scratch" "$r10/resonance/.venv/bin/python" "$r10/examples/lastdrop/production.py"
open "$scratch/audition/lastdrop-remix.mp4"
```

Use a fresh scratch copy or move the audition directory before repeating. The default report SHA-256 is `9e336e60ce408b629ee195a01e34ddc9b022f4f1a00f53ab63e49d8bceb5dcf1`. For a regenerated pack supply an independently verified `--report-sha256`. This accommodates WAV timestamps. Both modes pin the same reference movie and the expected edited PCM. Both modes require the #21 handoff, Director revision, master and stem hashes. The external CLI checks the unity rebuild against 24-bit PCM, edits the effects stem at fixed master gain and writes WAV, AAC and MP4. The audition publishes after checking the gain, PCM, decoded audio, stream clocks and unchanged compressed video including timestamps and codec configuration. See review.json alongside the movie.

A negative control replaced the edited audio with silence. This passed the original before/after difference check. The current checker compares the movie’s decoded stereo samples with the edited M4A and compares both channels against the edited PCM24 master. In each 250 ms block the allowed RMS error is 25% of the reference RMS, with a reference floor of 0.001. The observed maximum was 18.9%. This preview-specific guard catches gross dropouts. Small local changes can still pass. The edited PCM must match the hash below for every accepted report. The picture comparison includes sample and display aspect ratios.

`--cache` additionally rebuilds the current input keys and demands three valid hits, matching the published raw and trace hashes and overlaps. A miss stops before remixing. Replace it and its path with `--published` to audition the frozen #21 movie alone on a machine without Metal. That mode makes no claim about a working tree's render. Neither mode re-encodes picture.

A second control used a rebuilt pack and a wrapper that applied **+3 dB** but reported **−3 dB**. Its PCM started `a13142e0`. Verification refused publication. The correct edit took 5.90 s with the published picture and returned the original movie hash. The receipt now records the SHA-256 of the external `production.py`, checked again after the command finishes. This run used [Resonance R1.0](https://github.com/naiduasn/Aether/blob/42d12535684413f375f80e8264399a7e5eb154b9/examples/lastdrop/production.py) with script digest `e99b324a2f4506605f01f1582a1fc805c4c092a8caa2bdfc06f4d17732478306`. The digest identifies the entry script only. Use the producer’s locked environment.

## Timing and decoded review

M2, same toolchain as [#21](README.md#rebuild), external SSD. The initial measurements used development scripts and a new cache before the branch was finalized. Assembly overlapped other work. Treat these as observations from separate stages. The documented CLI was independently exercised for a restart with Atmosphere absent, taking 43.5 s through assembly and reproducing the original movie. Motion, World and Atmosphere took 135.40, 224.00 and 35.71 s including validation. Total generation 400.06 s plus separately timed silent assembly 113.71 s, **513.76 s** combined before rounding. Excludes the pause between stages, review and score creation. System caches could be warm. The silent MP4 and handoff reproduced #21 byte for byte.

**The 20 s target depends on how much of the 2.1 GB of raw picture data is already in memory.** The initial measurements below predate the extra decoded-audio comparison. Times in seconds. Each cell lists the same three trials in run order. The outer wall timer starts before launching Python and stops after publication and validation. It includes imports, the external process, comparison with the reference movie and all checks. Preflight is the internal time after imports, before calling Resonance. The CLI's own through-mux timer excludes startup, preflight and post-mux validation. Setup and staging the local inputs are outside all edit timers.

| Mode | Preflight | CLI through mux | Total wall |
|---|---|---|---|
| Current takes plus #21 packets | 4.41 / 56.22 / 59.10 | 3.49 / 8.75 / 10.86 | **9.94 / 67.99 / 73.83** |
| Frozen #21 packets alone | 12.23 / 0.13 / 0.13 | 13.37 / 7.91 / 4.03 | **39.08 / 10.35 / 6.92** |

On the two slower take audits, the final MP4 write was approximately 65.59 and 70.53 s after launch by file modification time. The first frozen run overlapped cold assembly. OS caching and disk contention were uncontrolled. The final trials also check packet cadence explicitly and pin the picture receipt. All runs produced the same movie SHA-256 `ad036185bb8c3112af951bd5902b18130ab262b370c75e24ebe7125187991846`. For a fixed-picture session use the published mode. Budget a separate full audit for working-tree changes. Independent measurements put the take audit alone at 82 s cold and 4.2 s warm. The independent published-picture edits took 12.00, 9.96 and 10.49 s.

With the additional audio and display checks, one further run on the published picture took **9.60 s**. Checking all three takes and remixing took **67.85 s**, including 62.06 s of preflight. Both delivered the identical MP4 above. These timings cover separate runs with uncontrolled storage traffic. They do not guarantee a 20-second turnaround.

The original master PCM starts `3ccce360…`. Rebuilding from float32 stems differed by at most one 24-bit step in 69,584 channel samples. The edited PCM is `0c2682525f2301f49ccbf608c7b62796d18fc935866d650e850a36159e77f51e`. All 1,440 video packets matched the silent movie. The edited film decoded to 2,880,000 stereo samples per channel at 48 kHz over 60 s. Frame observations use decoded images and one-frame audio windows of 2,000 samples per channel. They do not isolate individual instruments.

* **263.** First contact is a small disturbance under the bead. Rings read clearly at 264. The cue sheet places splash and the piano D at sample 526,000. The decoded before/after difference has RMS 0.01553 at 263.
* **996.** Thunder is scheduled once at 1,992,000, 72,000 samples after the off-screen discharge. The first nonzero effect sample is 1,992,001. Decoded difference RMS 0.00514. Cloud brightness rises from mean Y 117.85 to 134.68 at 988–994, 140.00 to 152.69 at 999–1004 and 156.57 to 166.39 at 1007–1010. The ridge fades into a pale veil. Those surges can read as flashes around the rumble. No authored lightning is visible.
* **1300–1323 and 1324.** The moving globe darkens through the hush. Edited PCM is exactly zero on [2600000,2648000). AAC has 1,088 nonzero stereo frames near the edges, peak 0.00000633, with exact zero after trimming 2,048 samples at each end. The score resumes at the limb cue. The corner crossing is hard to distinguish between 1323 and 1324. Decoded RMS at 1324 is 0.02901, with difference RMS 0.0000225.

These are preview checks. Listening and artistic approval, production Core/EXR conversion, long renders and production cost validation remain open.

**Credits.** Fable identified unsafe reuse. Director supplies the clock and effective job digest. Cinema, Motion, World and Atmosphere supply the image and camera. Resonance R1.0 supplies the score, Foley, ambience, reverb, cue sheet, master and external remix CLI. FFmpeg and ffprobe handle playback formats and verification. No additional film or soundtrack is committed.
