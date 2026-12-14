# First contact in Main 10

[Play the half-second excerpt](proof/contact-hevc.mp4) in a player supporting HEVC and ALAC. The [silent 10-bit H.264 probe](LINEAR.md) skipped between distant poses. The [dubbed preview](../lastdrop/production.md) kept the 8-bit picture. Here the falling bead, contact and widening rings come from twelve consecutive 1920 × 804 linear frames with the original stereo mix.

## Why the midtones look darker

The [preview](../atmosphere/preview.metal) and [linear probe](inspect_linear.py) raise each channel to the power 1/2.2 after the film curve. This delivery uses the BT.709 transfer at that step. For the same neutral value of 0.18 after the film curve, those choices produce limited-range 10-bit luma codes of 466 and 422 respectively.

Across all twelve EXRs, changing only that step lowered mean luma from 259.74 to 198.81 codes before compression. Both measurements use the same tracked exposure, BT.709 matrix and 64–940 luma range. The delivery will read darker in the midtones when displayed with the same playback transform. Choose the final look on the target displays before full-film delivery. We can re-encode from these EXRs without rendering the scene again.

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

## What survived the encode

- Director frames [257,269) at 24 fps map to [514000,538000) per channel by rounding each absolute rational boundary at 48 kHz. Contact, piano and splash at 263 / 526000 become local frame 6 / sample 12000 (0.250 s). The next frame has the centroid crossing. The [score](../lastdrop/production.md) supplies the cue attribution. The mixed waveform alone cannot isolate instruments.
- The full signed 24-bit little-endian stereo PCM must hash to `3ccce360f387c6d8354f83b00436ddeea571105bbd86e1c971f650cc05077007`. The decoded ALAC interval matched all 144,000 bytes (SHA-256 `27c94e415488ede1f1144d07c38d681adc595b23e10142b4b885403c061bcd00`). Both tracks start at PTS zero. Five 4096-sample packets and a final 3520 samples leave no priming offset or trailing padding. FFprobe checks every decoded timestamp and duration, including all 12 picture frames.
- The float grade uses the linear probe's balance, tracked exposure, vignette and film curve. Apply the BT.709 transfer to clipped RGB, then the BT.709 matrix. Average chroma over centered 2 × 2 blocks before rounding once to limited 10-bit Y 64–940 and Cb/Cr 64–960. Label both the raw input and encoded output. With only output tags, a second conversion shifted mean luma by about 12 codes here. The [tests](test_delivery.py) include saturated red through the encoder to expose that error.
- The MP4 decoded as hvc1 HEVC Main 10, yuv420p10le, TV range, centered chroma and BT.709 primaries, transfer and matrix. At x265 fast CRF 10, decoded luma spanned 80–844. Worst frame mean absolute errors against the graded planes were 0.736 Y, 0.635 Cb and 0.625 Cr codes (limit 3 per plane per frame). The largest individual error was 52 codes. The picture is lossy.
- An inverse-graded neutral ramp through the same grade, encode and mux recovered 877 luma codes from 64 to 940 with mean absolute error 0.002. Discarding the two low bits before encoding still produced a Main 10 stream but yielded 389 decoded levels and 1.312 codes of error, failing the 0.5 limit. The PCM check also rejected a one-sample shift.

The ramp test checks bit depth separately. Its truncated control fits within the ordinary three-code picture tolerance, so an export passing that tolerance alone cannot establish ten-bit precision. Playback also depends on the player honoring the MP4 edit list for reordered video (1,024 video ticks, or two frames) and the centered chroma tag.

One Apple M2 run with FFmpeg 9.0.2 spent 19.42 s auditing and reading cached EXRs, 4.04 s grading and writing YUV, 1.28 s encoding, 0.062 s muxing and 0.704 s verifying. These exclude rendering, soundtrack generation and initial master validation. The [movie](proof/contact-hevc.mp4) SHA-256 is `0b6812eb9907c877c81ac751baecb1765b3305dbfe003d837cb17b581b23c511`. Timing and compressed bytes can vary. This checks one excerpt only. Player compatibility, listening, artistic review, sustained cost and whole-film delivery remain open.
