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

**Delivery warning.** Compare each decode to its own pre-encode planes. River Y′ mean absolute error exceeded three codes at 584, 585, 589 and 590 for A and B, plus 592 for B. Peaks were 3.021 and 3.042 respectively. All other planes and takes stayed within tolerance. The comparison records these failures so they can be inspected. Production verification would reject both river cuts. Frame 592 falls on opposite sides of the limit at 2.989 in A and 3.018 in B. The four-versus-five failure count is too close to guide the grade choice. [Issue #37](https://github.com/naiduasn/Aether/issues/37) tracks the encoding fix for both grades. Contact A decoded byte-for-byte like the [released excerpt](proof/contact-hevc.mp4) here.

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
