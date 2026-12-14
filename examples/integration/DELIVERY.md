# First contact in Main 10

[Play the half-second excerpt](proof/contact-hevc.mp4) in a player supporting HEVC and ALAC. The [silent 10-bit H.264 probe](LINEAR.md) skipped between distant poses. The [dubbed preview](../lastdrop/production.md) kept the 8-bit picture. Here the falling bead, contact and widening rings come from twelve consecutive 1920 × 804 linear frames with the original stereo mix.

## Why the midtones look darker

The [preview](../atmosphere/preview.metal) and [linear probe](inspect_linear.py) raise each channel to the power 1/2.2 after the film curve. This delivery uses the BT.709 transfer at that step. For the same neutral value of 0.18 after the film curve, those choices produce limited-range 10-bit luma codes of 466 and 422 respectively.

Across all twelve EXRs, changing only that step lowered mean luma from 259.74 to 198.81 codes before compression. Both measurements use the same tracked exposure, BT.709 matrix and 64–940 luma range. The delivery will read darker in the midtones when displayed with the same playback transform. [Compare the decoded grades](GRADE.md) across contact, river, storm and orbit before choosing on target displays. The river also exposes a delivery tolerance failure in both versions.

## Rebuild

Use Apple silicon, Xcode command line tools, uv and FFmpeg with 10-bit libx265, ALAC and FFprobe. From the checkout root, follow the [instrument prerequisites](../lastdrop/production.md#rebuild) for the soundtrack. Skip the score build and set `master` to an existing pinned WAV if available.

```sh
make build/core
work=$(mktemp -d "$PWD/build/delivery.XXXXXXXX")
uv venv --python 3.12.9 "$work/env"
py="$work/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 OpenEXR==3.5.5 pillow==13.0.0
make score
(cd examples/lastdrop && uv run --frozen --project ../../resonance python production.py --out "$work/sound")
master="$work/sound/lastdrop-master.wav"
"$py" -m examples.integration.recovery "$work/cache" --range 257 269 --spp 32 --seed 15 &&
  "$py" -m examples.integration.delivery "$work/cache" "$work/cache/ready.jsonl" "$master" 257 269 "$work/contact.mp4"
"$py" -m unittest examples.integration.test_delivery examples.integration.test_production.Production.test_preview
ffprobe -v error -show_streams -show_frames "$work/contact.mp4"
```

The last three arguments to [delivery](delivery.py) are first frame, exclusive stop and a new output path. Use a single trusted local cache and its production log. The renderer handles recovery. Delivery only reads the selected incoming frames, checks their order, owner, pose, picture revision and consistent settings, uses Core's sealed cache check and cross-reads the EXR against the receipt with OpenEXR. If interrupted, rerun the [recovery command](RECOVERY.md) with the same settings and use the verified `ready.jsonl` after success. Temporary files including 4.63 MB per frame of raw YUV sit beside the destination. Publication uses a hard link after verification and refuses existing names.

The proof uses 32 samples per pixel and seed 15. The exporter accepts other consistent settings. Keep the render log with the movie to identify the take.

## When delivery exceeds three codes

Keep x265 fast CRF 10 for the original proof. If a cut fails the picture check, retry the same inputs with `--crf 8` and a fresh output name. These are the only two choices. Both use grade A. Lower CRF usually spends more bytes to reduce error. There is no automatic retry. The exporter checks every plane of every frame against its own source, verifies timing, tags and exact PCM, and only then publishes. Save successful stdout with the movie. Its `crf` field records the value passed to x265. The [standalone audit](#recheck-an-existing-movie) judges the decoded movie independently of that field.

Using the [recovered join](RECOVERY.md#rehearse-one-join), pinned master and environment above:

```sh
for q in 10 8; do
  movie="$work/join-$q.mp4"
  "$py" -m examples.integration.delivery "$job" "$job/ready.jsonl" "$master" \
    431 434 "$movie" --crf "$q" > "$work/export-$q.json" &&
  "$py" -m examples.integration.audit_delivery "$job" "$job/ready.jsonl" "$master" \
    431 434 "$movie" --spp 1 --seed 15 --batch 1 > "$work/audit-$q.json" || exit 1
done
```

These single-run timings depend on cache state and concurrent work. On Apple M2 with FFmpeg 9.0.2 the fresh 1 spp job took 10.09 s to render and publish five rows. Both audits agreed on the manifest, two witnesses, three incoming graded hashes and all 6,000 stereo samples in [862000,868000). CRF 10 reproduced the #35 movie and audit content hashes below. At CRF 8 the movie SHA-256 was `46b023dd565fb01b5f5c1c073fbbf29657b3be69326e9d2ceb8ee0cd8d87370a` and content SHA-256 was `01ab40c4cbb919b3c1baaad2ad5d88f1e927fde64ac28f7cd9edd0659e298301`.

| CRF | MP4 bytes | Encode s | Standalone audit s | Worst Y′ / Cb / Cr MAE |
| --- | ---: | ---: | ---: | --- |
| 10 | 685,841 | 0.66 | 1.48 | 2.996 / 1.595 / 1.331 |
| 8 | 821,882 | 0.87 | 1.42 | 2.545 / 1.397 / 1.155 |

This short join checks publication and provenance. See the [matched historical comparison](GRADE.md#retry-at-crf-8) for the actual river failure and the cost across both grades. Neither run establishes a full-cut setting.

## What survived the encode

- Director frames [257,269) at 24 fps map to [514000,538000) per channel by rounding each absolute rational boundary at 48 kHz. Contact, piano and splash at 263 / 526000 become local frame 6 / sample 12000 (0.250 s). The next frame has the centroid crossing. The [score](../lastdrop/production.md) supplies the cue attribution. The mixed waveform alone cannot isolate instruments.
- The full signed 24-bit little-endian stereo PCM must hash to `3ccce360f387c6d8354f83b00436ddeea571105bbd86e1c971f650cc05077007`. The decoded ALAC interval matched all 144,000 bytes (SHA-256 `27c94e415488ede1f1144d07c38d681adc595b23e10142b4b885403c061bcd00`). Both tracks start at PTS zero. Five 4096-sample packets and a final 3520 samples leave no priming offset or trailing padding. FFprobe checks every decoded timestamp and duration, including all 12 picture frames.
- The float grade uses the linear probe's balance, tracked exposure, vignette and film curve. Apply the BT.709 transfer to clipped RGB, then the BT.709 matrix. Average chroma over centered 2 × 2 blocks before rounding once to limited 10-bit Y 64–940 and Cb/Cr 64–960. Label both the raw input and encoded output. With only output tags, a second conversion shifted mean luma by about 12 codes here. The [tests](test_delivery.py) include saturated red through the encoder to expose that error.
- The MP4 decoded as hvc1 HEVC Main 10, yuv420p10le, TV range, centered chroma and BT.709 primaries, transfer and matrix. At x265 fast CRF 10, decoded luma spanned 80–844. Worst frame mean absolute errors against the graded planes were 0.736 Y, 0.635 Cb and 0.625 Cr codes (limit 3 per plane per frame). The largest individual error was 52 codes. The picture is lossy.
- An inverse-graded neutral ramp through the same grade, encode and mux recovered 877 luma codes from 64 to 940 with mean absolute error 0.002. Discarding the two low bits before encoding still produced a Main 10 stream but yielded 389 decoded levels and 1.312 codes of error, failing the 0.5 limit. The PCM check also rejected a one-sample shift.

The ramp test checks bit depth separately. Its truncated control fits within the ordinary three-code picture tolerance, so an export passing that tolerance alone cannot establish ten-bit precision. Playback also depends on the player honoring the MP4 edit list for reordered video (1,024 video ticks, or two frames) and the centered chroma tag.

One Apple M2 run with FFmpeg 9.0.2 spent 19.42 s auditing and reading cached EXRs, 4.04 s grading and writing YUV, 1.28 s encoding, 0.062 s muxing and 0.704 s verifying. These exclude rendering, soundtrack generation and initial master validation. The [movie](proof/contact-hevc.mp4) SHA-256 is `0b6812eb9907c877c81ac751baecb1765b3305dbfe003d837cb17b581b23c511`. Timing and compressed bytes can vary. This checks one excerpt only. Player compatibility, listening, artistic review, sustained cost and whole-film delivery remain open.

## Recheck an existing movie

The encode-time check needs temporary source YUV. After publication those planes are gone. The exporter also skips outgoing rows. In a [recovery rehearsal](RECOVERY.md#rehearse-one-join), removing the Motion 432 witness from a copy of the log still produced the identical movie. Recovery alone checks the cache and schedule without opening the movie. The [standalone audit](audit_delivery.py) requires both the published range and the delivered tracks.

Use the environment above, the original Core build and the pinned WAV. Point `job` at the finished recovery directory. Pass the exact absolute range and expected settings used for that job. For example, after [delivering the recovered join](RECOVERY.md#deliver-the-recovered-join), run from the checkout root:

```sh
"$py" -m examples.integration.audit_delivery "$job" "$job/ready.jsonl" "$master" \
  431 434 "$job/join-hevc.mp4" --spp 1 --seed 15 --batch 1
```

For an existing full job use `0 1440`, its movie and its actual settings. A shorter job must have its own matching manifest. Bounds are stop-exclusive. Director pins 60 seconds at 24 fps and 2,880,000 samples per channel at 48 kHz. Absolute rounded sample boundaries select the master interval. Movie timestamps start locally at zero. The checker accepts square pixels or an omitted pixel aspect ratio at stream and frame level. The exporter writes no display matrix. The checker rejects one on the video track or any frame, even when FFprobe rounds the rotation angle to zero. Remuxing for 4:3 display or adding a half-degree rotation can preserve the decoded planes while changing the displayed picture. Both controls fail the geometry check.

The command takes a shared lock, reconstructs the manifest including the current renderer identity, and checks the published log, keys, sealed records, EXRs and provenance-named Core receipts. Both owners must agree at every overlap. Only incoming frames pass through OpenEXR, tracked exposure and the same grade as the exporter. FFprobe checks stream format, color and chroma tags, decoded PTS and durations. FFmpeg supplies exact signed stereo PCM and one decoded YUV picture at a time. It never repairs a miss, writes intermediate planes or encodes a replacement.

On success save stdout as JSON. On failure discard redirected output and read stderr. Compare `content_sha256` across runs. It hashes Core's canonical JSON encoding of `content`, including the manifest, ordered frame and witness identities, EXR and pixel hashes, incoming graded and decoded plane hashes, Y/Cb/Cr mean absolute errors and audio coverage. Plane hashes cover contiguous little-endian 16-bit words in Y, Cb, Cr order. Elapsed time, paths and reuse flags stay outside this identity. Compare `movie_sha256` separately for exact file equality. Retain the reports independently of the job.

Trust the checkout, tools and local inputs. Freeze them during verification. The lock coordinates recovery writers only. Running the selected-frame adapter in a finished job can overwrite a receipt’s reuse flag. If this happens, repeat the matching recovery run to republish a consistent log and receipts before auditing. A different host or rebuilt renderer can invalidate verification. Hashes detect disagreement, but anyone able to replace the entire cache and recompute its receipts can forge a history. A pass establishes agreement within three codes of mean absolute error per plane per frame. Similar swapped frames or small local edits could pass. Compare against a trusted earlier report to detect byte changes. The check cannot establish artistic approval, instrument timing in isolation or playback behavior.

### Repeat the clean and interrupted comparison

The opt-in test uses two fresh temporary jobs, interrupts immediately before World 432, repeats the range, delivers both and checks the existing movies. It also exercises a missing witness row and receipt, wrong spp, reversed pictures and a one-sample shift. Set TMPDIR to scratch with room for both jobs.

```sh
LASTDROP_MASTER="$master" "$py" -m unittest examples.integration.test_audit_delivery
```

On Apple M2 with FFmpeg 9.0.2, a separate SIGKILL rehearsal at that same boundary left two committed Motion frames and no ready log. Repair reused both and rendered three more entries. The clean and repaired JSON reports matched byte for byte. Movie SHA-256 was `1d4b9723cf15ddfe78176553c90547ff958d39c1717815fc70dbca88a9911a5e`, content SHA-256 `55d09e1a94d3a0a7d9fb182b053c5a88338877e401a3de46f914c3649fdf6016`. All 6,000 stereo sample frames in [862000,868000) matched. Worst luma error was 2.99565 at 432. Reversing the pictures failed at 431 with 96.89 codes of luma error. Truncating the movie to 100,000 bytes failed decoded length.

Two standalone audits took 2.96 and 1.41 seconds. During concurrent tests they took 11.83 and 15.12 seconds. Peak Python RSS stayed under 267 MiB (`/usr/bin/time -l`, excluding child RSS). Picture buffers stay bounded. Metadata grows with frame count and the full minute of PCM fits in memory. This one-sample rehearsal establishes neither whole-film cost nor production quality.
