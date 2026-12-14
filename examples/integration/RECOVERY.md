# The Last Drop · resume a production range

The [selected-frame adapter](LINEAR.md) can recover individual EXRs. Its stdout can end halfway through a join, and appending a second attempt can duplicate frames. The [range driver](recovery.py) rebuilds the entire ordered log from validated frames on every run. No previous stdout is needed.

## Plan without rendering

Use the [linear environment](LINEAR.md#reproduce-on-apple-silicon) from the repository root. The plan reads Director and checks the revision, clock, Motion markers and coverage. It needs no output directory or Metal build.

```sh
"$py" -m examples.integration.recovery --plan
```

Each part lists its first incoming ID, exclusive cut and exclusive handle end. The current plan at 24 fps has 1,440 incoming images and 40 additional outgoing witnesses.

| Part | Incoming | Outgoing |
| --- | --- | --- |
| Motion | [0, 432) | [432, 456) |
| World | [432, 1016) | [1016, 1032) |
| Atmosphere | [1016, 1440) | none |

## Rehearse one join

Use a fresh local directory. The range is absolute and stop-exclusive. The driver requires an explicit sample count and either a range or an intentional `--full` selection. One spatial sample is just a recovery test.

```sh
make build/core
job=$(mktemp -d "$PWD/build/join.XXXXXXXX")
"$py" -m examples.integration.recovery "$job" --range 431 434 --spp 1
# After an interruption repeat the same command, then check without repairing.
"$py" -m examples.integration.recovery "$job" --range 431 434 --spp 1 --verify &&
  "$py" -m examples.integration.excerpt "$job" "$job/ready.jsonl" 431 434 "$job/join.mp4" --spp 1
```

- Keep one writer on trusted local storage. The advisory lock excludes concurrent driver runs in the same directory. Keep the checkout and host fixed. Do not run the selected-frame adapter or downstream readers against a working directory during a render.
- `render.json` pins the range, Director and camera identities, exact shaders and shared Core inputs, including raster, sampler, host, seed (default 15) and spp. Batch (default 1) is recorded separately. The directory holds both the job and its cache. A rehearsal range cannot grow into a full render in place. Use a different directory to change the range or settings. The driver leaves existing Core and adapter key definitions unchanged.
- The driver withdraws an earlier ready log when starting a matching render. Stdout reports completed frame groups, including witnesses. Ignore it for delivery. A nonzero renderer exit or transient I/O error retries the absolute frame once by default (`--retries 0` through `3`). A committed outgoing witness can be reused when the incoming render fails. Exhausted IDs go to stderr and later IDs still run. Invalid inputs, overlap disagreement and storage errors such as a full disk abort immediately.
- On failure, fix the cause and repeat the range. Core rereads sealed records and EXRs, rebuilding damaged or missing entries. Partial samples restart from zero. Ignored temporary files can survive a crash. A correctly sealed record with a different origin is refused on every attempt. Use a fresh directory for that case.
- Only consume `ready.jsonl` after a successful exit. The entire requested range must pass before any frames are handed off. Publication uses a same-directory atomic rename after a second cache read, exact schedule and provenance checks, current key reconstruction and equality of both pixel and EXR hashes at every join. Each outgoing row precedes its incoming partner. Grade only incoming rows. The separate `--verify` command checks an existing log against the requested range and current inputs without writing or repairing it. A failed check leaves the evidence in place.

## Bound a stalled renderer

For a short rehearsal, allow 60 seconds per native call and one retry. Run from the repository root with the Python environment above and a built Core.

```sh
job=$(mktemp -d "$PWD/build/bounded-join.XXXXXXXX")
"$py" -m examples.integration.recovery "$job" --range 431 434 --spp 1 \
  --renderer-timeout-seconds 60 --retries 1 &&
  "$py" -m examples.integration.recovery "$job" --range 431 434 --spp 1 --verify
```

The default **300 seconds per child** leaves headroom over the [32 spp storm measurements](TEMPORAL.md). Choose a positive finite number of seconds up to 3,600. Fractions are allowed. This covers the initial identity probe, every production stream identity probe, each uncached frame or witness and the final identity check. Both probes in `--verify` use the same policy. The Python subprocess timeout kills and waits for that direct child only. It does not reset the GPU, terminate descendants or bound process creation, kernel cleanup, filesystem stalls, other utilities or the entire job.

A timeout consumes one of the **shared** `--retries` allowances for this invocation. Recovered frames do not replenish it. A frame must also have an attempt left under its usual per-frame limit. With defaults, the second timeout anywhere stops the range with exit 2, even if the first retry succeeded. Two fully stalled waits cost about ten minutes plus setup and cleanup. Ordinary process exits and transient I/O still use the per-frame policy above. On the final attempt a timeout stops the range, while an ordinary process failure records the frame and continues. Neither publishes an incomplete range.

If World 432 hangs twice, expect a frame and part diagnostic, no ready log and no attempt at 433. Check the host, raise the limit if the render was merely slow and repeat the render in the same directory. Motion 432 can be reused. A render withdraws an old log when settings match, including when the setup identity probe times out or crashes and all static inputs match. A failed read-only verification keeps the log but cannot authorize delivery.

If a supervisor sends SIGTERM to the CLI while it waits for the renderer, the driver exits with status 143 after Python kills and reaps that direct child. A SIGKILL to the driver cannot run this cleanup. Confirm the old renderer has stopped before restarting.

Timeout and retry choices never enter the manifest or pixel keys. The existing source hashes cover both `engine/core.py` and `examples/integration/production.py`. The change in #34 invalidates existing Core cache keys, including standalone Core renders. Earlier range jobs need a fresh directory or their original checkout. Keep the old records intact. Standalone Core and selected-frame commands retain their previous wait behavior.

### Stalled join rehearsal

We ran the [431, 434) join on Apple M2 at 1 spp with a sleeping executable substituted only for World 432. At `842ca8c` the call was still blocked after 2.51 s and required an external supervisor to kill that child. The control exited 2 after 8.18 s. With a five-second limit and one retry, the updated driver stopped on its own after 14.55 s. Only 431 reached stdout. Both Motion entries survived, with no World 432 commit or ready log.

Repair took 7.15 s and verification took 1.20 s. Two entries reused and three rendered. All five ordered triples of key, pixel SHA-256 and EXR SHA-256 matched the 9.32 s clean run. Their compact JSON array of arrays hashed to `e257c3a75433c354458acfeedc9a2bd843a7e0f046573c45e23de50890db37e7`. The old job failed the new settings check as expected, although its pixels and EXRs matched.

In a separate test an external supervisor sent SIGTERM to the driver while World 432 was stalled. The driver exited 143, the child was gone, both Motion entries survived and no ready log existed. The repaired movie matched the clean encode byte for byte.

The #32 exporter produced byte-identical baseline, clean and repaired movies with SHA-256 `1d4b9723cf15ddfe78176553c90547ff958d39c1717815fc70dbca88a9911a5e`. Each contained three HEVC Main 10 frames at 24 fps and 6,000 stereo ALAC samples per channel. Worst luma error was 2.99565 codes against the limit of 3. This tests a stalled process and a short Metal join. A GPU driver lockup, sustained throughput and full-film delivery remain untested.

## Deliver the recovered join

Set `master` to the [verified soundtrack WAV](DELIVERY.md#rebuild) and use the same job as above. The outgoing rows check the join. Only the three incoming frames appear in the movie.

```sh
"$py" -m examples.integration.recovery "$job" --range 431 434 --spp 1 --verify &&
  "$py" -m examples.integration.delivery "$job" "$job/ready.jsonl" "$master" 431 434 "$job/join-hevc.mp4"
```

The independent review produced identical HEVC Main 10 movies with 6,000 stereo ALAC samples from clean and resumed runs. The one-sample rehearsal reached 2.996 luma codes of mean absolute error on its worst frame, close to the delivery limit of 3. If another range exceeds the limit, [retry the same EXRs at CRF 8](DELIVERY.md#when-delivery-exceeds-three-codes) and audit the result.

## Reproduce the failure checks

```sh
"$py" -m unittest examples.integration.test_recovery
```

The interruption test runs Metal in a child that sends itself SIGKILL after committing the Motion witness and before starting World 432. The test checks that no ready log exists and compares the resumed EXRs with an independent clean run. Other tests substitute a deterministic GPU response to exercise retry limits, storage failures, changed inputs, incorrect origin, locking, missing rows and failed publication with Core's real EXR writer and reader.

### Original #33 evidence at `842ca8c`

The key hashes below predate #34. Use the [stalled join rehearsal](#stalled-join-rehearsal) for the updated keys.

On Apple M2 (macOS 26B131, 1920 × 804, seed 15, batch 1, 1 spp), the original adapter produced five fresh EXRs for [431, 434) in 7.64 s. The driver reused all five. The [excerpt exporter](excerpt.py) read the ready log unchanged and FFprobe counted three 24 fps frames in the silent 10-bit H.264 clip.

We also stopped the driver in the middle of the join. A test hook paused immediately before World 432 and the parent sent SIGKILL to that child. Only 431 had reached stdout, but both Motion 431 and Motion 432 were committed. There was no ready log. The same range resumed in 5.901 s with two hits and three fresh renders. An empty-cache run took 7.307 s. All five keys, EXR hashes and pixel hashes agreed.

In a separate fresh directory we injected a process error at the World request for 432 on both attempts. The other requests used real Metal. The driver finished 433, reported 432 and exited 2 with no ready log. Removing the fault and repeating the range took 5.20 s. Four rows reused, including the Motion witness for 432. Only World 432 rendered. All five ordered triples of key, pixel SHA-256 and EXR SHA-256 matched the original adapter. The SHA-256 of their compact JSON array of arrays was `04c733867bf4742aff66ae429d6bd29b014ab99100f2c9cb5045cb2b15066e12`.

These short runs overlapped other checks. They exercise restart and handoff only. The full cut is a plan. No production sample count, sustained timing, sound sync or final delivery is established here.
