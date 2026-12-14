# The Last Drop · Where should the shadows sit?

**Screen B first, then compare the same frames in A.** Follow the waterline between the boulders on the shaded left bank. B makes it easier to trace, while A keeps more separation between the storm ridge and the haze. Keep A as the delivery default pending a human decision.

The zero-black, 2.4-power display model used here shows the strongest shadow difference of the three responses tested. The 10-bit signal in A still contains detail. On frame 589 the rocks start to separate at 2.2 and are easier to read at 1.96. B lifts the bank in all three simulations. In motion, check whether it also reveals distracting noise on the bank.

![River 589. The shaded rocks separate on the right.](proof/grade/river.png)

Left is the released **grade** A. Right is the preview trim B. Each pair comes from two decoded Main 10 pictures of the same EXR. Above is the full frame. Gold ticks mark the horizontal extent of the native 800 × 200 strip below. Open at original size for detail. These are silent review encodes. **Both river encodes exceed the delivery error limit** on several frames, including 589.

### Contact · 263

Watch the first ring under the bead. B makes the surrounding green water legible but also exposes angular boundaries between the dark patches. Check whether they distract as the ring expands.

![Contact 263 and the first ring at native resolution](proof/grade/contact.png)

### Storm · 990

Follow the pale ridge into shadow. B lifts the valleys more than the crests. By 1010 the mist already fills most of the frame. Judge the transition in motion before accepting less contrast here.

![Storm 990 and the slopes on the right](proof/grade/storm.png)

### Orbit · 1424

Compare the blue between cloud bands and the falloff into night. The whole disc fits here, so the background dominates the median. The web still nearly hides a blue lift in B. At pixel (1400, 402), in the space to the right of the planet, decoded Y′/Cb/Cr is 65/513/512 in A and 82/522/508 in B. At (1200, 402) on the night side, both read 64/512/512. On a display that resolves those shadows, the dark limb can look darker than space itself. Coordinates start at zero in the upper left of the full 1920 × 804 frame.

![Orbit 1424 with the same crop across the cloud spiral](proof/grade/orbit.png)

## What changed

1. Both start with the same linear RGB, tracked exposure, balance, vignette and clipped film curve from [delivery](delivery.py). Call each resulting channel c. A passes c straight to the delivery encoder. B applies a creative trim before it, taking the inverse BT.709 camera transfer of c raised to 1/2.2. This targets the preview's signal values without copying its sampling, resolution or 8-bit quantization. At the tiny gap in the rounded transfer near 0.081, the inverse steps up to 0.018 to stay monotone.
2. Both then use the same BT.709 opto-electronic transfer, matrix and primaries, centered 4:2:0, limited 10-bit Y′ 64–940 and Cb/Cr 64–960, HEVC Main 10 hvc1 at 1920 × 804, 24 fps, x265 fast CRF 10. FFprobe checks stream and frame tags, geometry and timing. No relabeling or per-image normalization.
3. For these plates, reconstruct RGB′ from decoded codes with the inverse limited-range matrix and one centered chroma sample per 2 × 2 block. Clamp channels to [0,1], then model an ideal dark-room SDR display with zero black, D65 white at 100 cd/m² and light proportional to RGB′ raised to 2.4. Encode that relative light as tagged 8-bit sRGB for the page. A neutral c of 0.18 gives Y′ 422 versus 466, about 11.7 versus 15.4 cd/m² under this assumption. Luma codes alone do not measure light.

Switch between the full-size A and B clips at matching local frames on the same calibrated SDR path, then repeat on the intended consumer displays with brightness and ambient light held fixed. Check the bank, storm relief and space black in that order. Player color management, chroma filtering, black floor and room light may change what survives. The plates simulate one response. They cannot confirm playback or artistic approval.

## Decoded measurements

The [per-frame measurements](proof/grade/review.json) include both grades, the source keys and the decoded hashes. Mean Y′ covers each entire take. Percentiles show shadows, median and highlights **only at the pictured frame**. All values are 10-bit codes, A → B.

| Take, inclusive | Mean | P1 | P50 | P99 |
| --- | ---: | ---: | ---: | ---: |
| Contact 257–268 | 198.81 → 259.75 | 94 → 155 | 177 → 241 | 409 → 453 |
| River 583–594 | 218.47 → 274.22 | 70 → 110 | 163 → 229 | 626 → 652 |
| Storm 988–1010 | 536.06 → 569.71 | 401 → 446 | 430 → 473 | 651 → 674 |
| Orbit 1424 | 122.63 → 142.03 | 64 → 64 | 65 → 82 | 753 → 768 |

No film-curve channel reached 1. No decoded Y′ reached 940, no chroma escaped nominal range and no reconstructed RGB′ exceeded 1. Below-black excursions are different from clipping at the top. The following counts are pixels over each take. The last column counts pixels with any negative reconstructed channel before display clamping, including chroma effects even at legal luma.

| Take | Y′ min–max A / B | Y′ below 64 A / B | RGB′ below zero A / B |
| --- | --- | ---: | ---: |
| Contact | 80–844 / 136–848 | 0 / 0 | 28,153 / 0 |
| River | 40–840 / 85–861 | 1,908 / 0 | 420,191 / 3,923 |
| Storm | 353–728 / 403–744 | 0 / 0 | 0 / 0 |
| Orbit | 56–793 / 62–805 | 333 / 828 | 6,689 / 2,711 |

**Delivery warning.** Compare each decode to its own pre-encode planes. River Y′ mean absolute error exceeded three codes at 584, 585, 589 and 590 for A and B, plus 592 for B. Peaks were 3.021 and 3.042 respectively. All other planes and takes stayed within tolerance. The comparison records these failures so they can be inspected. Production verification would reject both river cuts. Frame 592 falls on opposite sides of the limit at 2.989 in A and 3.018 in B. The four-versus-five failure count is too close to guide the grade choice. The [CRF 8 retry](#retry-at-crf-8) passed for both grades on this excerpt ([#37](https://github.com/naiduasn/Aether/issues/37)). Contact A decoded byte-for-byte like the [released excerpt](proof/contact-hevc.mp4) here.

## Repeat without rendering

Use the original [temporal measurement](TEMPORAL.md) directory, including its cache and original logs. These are historical sources from before #34 changed source hashes. They have no current recovery manifest. The [review script](grade_review.py) compares the ordered log identities with [runs.csv](proof/temporal/runs.csv), then checks the selected creation metadata, key, seal, owner, camera pose, revision, EXR and planar pixels through delivery and OpenEXR. All are 32 spp with zero shutter, seed 15 from cut32-15 and seed 71 from grid71 for orbit. Keep inputs frozen. No receipts are created or upgraded. The [production audit](DELIVERY.md#recheck-an-existing-movie) remains separate.

On macOS with Menlo, uv and FFmpeg/FFprobe (tested with 9.0.2), run from the repository root. Allow 300 MB scratch plus the environment.

```sh
build=/Volumes/CodebaseSSD/Projects/codebase/Aether/build
src="$build/temporal.6xkOdJEz"
work=$(mktemp -d "$build/grade.XXXXXXXX")
export TMPDIR="$work" UV_CACHE_DIR="$work/uv" PYTHONDONTWRITEBYTECODE=1
uv venv --python 3.12.9 "$work/env"
py="$work/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 OpenEXR==3.5.5 pillow==13.0.0
"$py" -m unittest examples.integration.test_grade_review examples.integration.test_delivery
"$py" -m examples.integration.grade_review "$src" "$work/review"
for movie in examples/integration/proof/contact-hevc.mp4 "$work/review/contact-A.mp4"; do
  ffmpeg -v error -xerror -i "$movie" -an -pix_fmt yuv420p10le -f rawvideo - | shasum -a 256
done
```

Expect two identical decoded hashes on the same build. The study exits successfully when the comparison completes, including when a frame exceeds the delivery limit. Check `exceeds_delivery_mae` in the report. The production exporter still refuses an over-limit frame. Encoder versions can change bytes and errors. Use a fresh destination. Read only a completed run with review.json. It lists the source key and exposure, raw and decoded plane hashes, per-plane errors in Y′, Cb, Cr order, Y′ min/P1/P50/P99/max and excursion counts per frame. Each shot has a PNG and two silent MP4s, for example river-A.mp4 and river-B.mp4. Orbit is one frame. This sample cannot settle full-film continuity, sampling or delivery readiness.

## Retry at CRF 8

Keep the historical inputs and environment above. Use fresh output directories. The first command retains the CRF 10 default. The second changes only x265 quality. Compare the ordered frame IDs, keys, exposures and both `raw` hashes before comparing errors. Each run writes `encode.json` alongside the unchanged `review.json` format. It records the requested CRF passed to x265, silent MP4 bytes and elapsed seconds per encode, including FFmpeg startup and excluding source preparation, decoding and plates.

```sh
"$py" -m examples.integration.grade_review "$src" "$work/q10"
"$py" -m examples.integration.grade_review "$src" "$work/q8" --crf 8
```

At CRF 10 the complete report matched [#36](proof/grade/review.json). River Y′ failed at 584, 585, 589 and 590 in both grades and 592 in B alone. At CRF 8 all 288 checks passed across the same 48 EXRs, two grades and three planes. The input keys, exposures and all 96 graded plane hashes matched. The dubbed river at CRF 8 decoded to the same pictures as silent A.

Worst frame mean absolute error in 10-bit codes, with absolute frame in parentheses. Size and encode time cover the silent clips on Apple M2 with FFmpeg 9.0.2.

| Take | CRF | Y′ | Cb | Cr | Bytes | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Contact A | 10 | 0.736 (266) | 0.635 (266) | 0.625 (266) | 252,018 | 0.82 |
| Contact A | 8 | 0.644 (266) | 0.551 (266) | 0.554 (266) | 305,252 | 0.82 |
| Contact B | 10 | 0.728 (266) | 0.639 (266) | 0.485 (266) | 241,470 | 0.88 |
| Contact B | 8 | 0.634 (266) | 0.550 (266) | 0.425 (266) | 292,444 | 0.85 |
| River A | 10 | 3.021 (585) | 1.986 (590) | 1.910 (590) | 2,502,144 | 1.57 |
| River A | 8 | 2.551 (585) | 1.715 (590) | 1.638 (590) | 2,994,186 | 1.40 |
| River B | 10 | 3.042 (590) | 1.915 (590) | 1.776 (590) | 2,402,233 | 1.33 |
| River B | 8 | 2.566 (590) | 1.667 (590) | 1.536 (590) | 2,902,304 | 1.26 |
| Storm A | 10 | 0.808 (990) | 0.671 (990) | 0.589 (989) | 438,417 | 2.00 |
| Storm A | 8 | 0.707 (989) | 0.607 (990) | 0.505 (990) | 548,968 | 1.50 |
| Storm B | 10 | 0.782 (990) | 0.645 (990) | 0.563 (990) | 410,885 | 1.60 |
| Storm B | 8 | 0.681 (989) | 0.587 (990) | 0.479 (990) | 515,079 | 1.46 |
| Orbit A | 10 | 0.287 (1424) | 0.303 (1424) | 0.301 (1424) | 73,401 | 0.19 |
| Orbit A | 8 | 0.238 (1424) | 0.252 (1424) | 0.248 (1424) | 82,862 | 0.18 |
| Orbit B | 10 | 0.298 (1424) | 0.317 (1424) | 0.311 (1424) | 71,313 | 0.16 |
| Orbit B | 8 | 0.248 (1424) | 0.262 (1424) | 0.258 (1424) | 80,706 | 0.16 |

The eight clips grew from 6,391,881 to 7,721,801 bytes (+20.8%). River alone grew 19.7% in A and 20.8% in B. The complete studies took 72.89 s at CRF 10 and 57.78 s at CRF 8, including 8.55 and 7.62 s of encoding. A repeat reproduced both per-frame reports and clip sizes in 34.77 and 42.96 s respectively, with 7.34 and 7.37 s spent encoding. Concurrent work and cache warmth can affect timings. These measurements do not establish a speed advantage.

### Historical export with sound

To exercise the production exporter separately, set `master` to the [pinned WAV](DELIVERY.md#rebuild). The first command should fail verification on this build. Inspect stderr and check that the fresh directory remains empty before retrying.

```sh
mkdir "$work/failed"
"$py" -m examples.integration.delivery "$src/cache" "$src/cut32-15.jsonl" \
  "$master" 583 595 "$work/failed/river.mp4"
ls -A "$work/failed"
"$py" -m examples.integration.delivery "$src/cache" "$src/cut32-15.jsonl" \
  "$master" 583 595 "$work/river8.mp4" --crf 8
```

The following timings are single observations. A repeat with warm files took 1.21 s for source checks alone. With grade A the default run stopped after 16.99 s at 3.02113 codes and left no movie or temporary files. CRF 8 published 3,096,597 bytes with exact stereo PCM for [1166000,1190000). The exporter spent 13.51 s reading and checking sources, 2.09 s grading, 2.18 s encoding, 0.20 s muxing and 1.01 s verifying. The original log supports this export but lacks a current recovery manifest. Only the [fresh join](DELIVERY.md#when-delivery-exceeds-three-codes) exercised the standalone audit.

An independent review repeated the same grade A export on the noisier 4 spp river. CRF 10 failed at 3.470 codes. CRF 8 peaked at 2.895, leaving only 0.105 codes of margin. Recheck the [river](https://github.com/naiduasn/Aether/issues/29) at the chosen sample count and audit the [full cut](https://github.com/naiduasn/Aether/issues/31) before approving delivery. CRF 8 is the highest quality currently supported.
