# The Last Drop · encoded preview review

Delay just the splash by **20 ms** and keep the piano on time. The five
mix windows still pass, as do all 2,400 channel blocks. The isolated
splash matches at **526,960** instead of **526,000**. The original preview
passes. This is a technical preview check. D1.0 remains open.

## Reproduce

Use Python 3.12+ with FFmpeg and ffprobe on PATH (tested with 3.12.9 and
9.0.2). Obtain the independent Resonance R1.0 preview pack for Integration
#21. It must include `production-report.json`, `production-cues.csv`,
`lastdrop-master.wav` and `lastdrop.mp4`, plus the
four float32 WAVs in `stems/` (music, reverb, ambience, effects). The
unit tests run without a pack. Omit LASTDROP_REVIEW_PACK to skip film tests.

To rebuild the pack from source, use the [Resonance R1.0 producer](https://github.com/naiduasn/Aether/pull/24)
with the verified instrument library installed. Set R10 to that checkout and
PACK to a new absolute output path. The original preview pack predates
the addition of audio hashes. Both versions give the same reference samples.

```sh
(cd "$R10/examples/lastdrop" && uv run --frozen --project ../../resonance python production.py --out "$PACK")
```

From the repository root, set `PACK` to that read-only directory and
`OUT` to a fresh writable directory. Keep inputs immutable. Take the PCM
pin from the independent producer, never from the movie under test.

```sh
mkdir "$OUT"
review_minute() {
  python3.12 -S director/encoded.py "$1" \
    --picture examples/integration/proof/flight.mp4 --pack "$PACK" \
    --trusted-pcm-sha256 3ccce360f387c6d8354f83b00436ddeea571105bbd86e1c971f650cc05077007
}
review_minute "$PACK/lastdrop.mp4" > "$OUT/pass.json"
python3.12 -S director/late.py "$PACK" "$OUT/late.mp4"
review_minute "$OUT/late.mp4" > "$OUT/late.json" || test "$?" = 1
LASTDROP_REVIEW_PACK="$PACK" python3.12 -S -m unittest discover -s tests -p 'test_director*.py'
```

Exit 0 passes, 1 reports a waveform discrepancy in JSON, 2 rejects inputs,
timestamps or decoder errors. The [control](late.py) replaces PCM frames
[1992000, 2006400) with the same length from 960 samples earlier, then
encodes AAC at 160 kb/s. This deliberately shifts the entire local mix.
The regression test requires exit 1 and checks both channels and all anchors.

## Original mux and mix evidence (#22)

- [Integration](../examples/integration/README.md) at `1f6f7b2`, Director revision
  `6bcaaee8faaef87dbf7d4a2e5ef33c1eca60aaa7ca0e1f1ae3c8e78cfbbbd356`.
- R1.0 report SHA-256 `9e336e60ce408b629ee195a01e34ddc9b022f4f1a00f53ab63e49d8bceb5dcf1`.
  Preview SHA-256 `8f6f241ab67d6ea8866794a54dc44c0e48b40e57187ffc0d9cbd3b8b7e30716f`.
- All 1,440 pictures at 24 fps and 2,880,000 stereo frames at 48 kHz
  accounted for. Original whole-film cosine similarity was 0.999582.
  Both channels matched at zero lag in each window.

| Mix anchor | Expected sample | Observed L / R | Lower channel similarity |
|---|---:|---:|---:|
| Contact, piano and splash | 526000 | 526000 / 526000 | 0.99931 |
| Storm | 1920000 | 1920000 / 1920000 | 0.99965 |
| Thunder | 1992000 | 1992000 / 1992000 | 0.99871 |
| Fade into silence | 2600000 | 2600000 / 2600000 | 0.99978 |
| Reveal | 2648000 | 2648000 / 2648000 | 0.999998 |

The 300 ms whole-mix splice scored 0.0126 / 0.1417 at zero lag and 0.9985 /
0.9995 at +960. Only the mix window at the thunder cue failed. One clean run took 3.75 s with
171 MiB peak Python RSS. Keeping decoded float stereo and probe records
in memory makes random access simple. This is a fixed one-minute check.

## What the result means

- The resolved timeline, production pack and MP4 comment must agree with
  the pinned revision. The original picture and CSV have separate file
  pins. The CSV must match the report rows, and the reviewed schedules
  must agree with Director. The caller's PCM hash must match the receipt
  and actual interleaved PCM24 bytes. Trust the producer independently.
- Compare the original H.264 configuration, sample and display aspect ratios,
  ordered packet hashes, timestamps and flags. A stream copy with a square
  display tag would squeeze the widescreen image despite identical packets.
  Check each decoded frame's exact PTS and duration.
  This narrow stream-copy policy rejects re-encodes and time-base changes.
- Require zero starts and exact durations. Verify negative AAC-LC priming
  with 1,024 skipped samples, continuous packet and decoded coverage and
  a 512-sample final duration. Here the decoder already discarded 512
  samples. Only a full last block without explicit discard data permits
  manually dropping those 512. Reject other lengths.
- Compare 250 ms starting at each anchor, ending there for the fade.
  Search ±50 ms per channel at every integer lag using every 32nd sample,
  then refine ±4 samples at full density. Require RMS ≥0.001 in both
  windows, cosine ≥0.97 and margin ≥0.01 over the strongest coarse rival
  at least 1 ms away. Confidence is heuristic. The smallest clean margin
  was 0.0143 on the sustained reveal. Ambiguous or quiet matches fail
  with null observed time. Allow ±2 samples, ±10% RMS and require global
  cosine ≥0.98. A weak isolated effect, a change outside the windows or
  a nearly periodic passage can escape detection or produce uncertainty.
- Silence [2600000,2648000) must be exact zero in PCM. AAC peak was
  0.00000633 at the edges and zero inside. Allow 0.0001 in the first
  and last 1,024 samples and 0.000001 inside. Report the first violation.
  No lag can be inferred from zeros.

## What #22 missed

The five windows sample 1.25 seconds of the minute. Music dominates the
contact and thunder windows. In the reviewed mix, thunder accounted for
about 0.3% of left-channel energy and 0.04% of right-channel energy in its
window. Splash accounted for about 0.5% in its window.

In independent controls, deleting thunder or delaying only thunder by
20, 40 or 300 ms still passed. Removing the splash or delaying only the
splash by 20 ms also passed. In each case the other stems stayed on time.
A whole-mix splice starting 250 ms after the thunder cue escaped detection,
as did muting one second at 30 s. The aggregate score cannot guarantee
uninterrupted sound between windows. The new measurements below supplement all five windows.

The observations locate matching **mix passages**. The cue sheet identifies
contact at frame 263 and the separate centre crossing at 528000 (frame 264).
Discharge is offscreen. Its 72,000-sample editorial delay schedules thunder
at 1992000, with first nonzero effect sample 1992001 per the source sheet.
The check cannot identify a flash, an isolated instrument or a physical
arrival. Artistic review, production EXR receipts and fresh versus resumed
delivery remain open for D1.0.

Picture by Aether Integration, score and synthesized effects by Resonance.
Instrument samples from [VSCO 2 CE](https://github.com/sgossner/VSCO-2-CE)
(CC0, see the pack credits). Director uses FFmpeg and ffprobe for decoding
and inspection. No media is redistributed here.

## Same movies, two checks

[Generate controls](controls.py) from the trusted master. Subtract just
the selected effect over its entire cue and optionally add it back later,
including the tail. Round the delta to PCM24 steps. Other contributions
stay fixed before encoding. The mute cases zero both channels in the
specified range. Stream-copy picture and encode AAC-LC at 160 kb/s once
per case. Use the same resulting files with both scripts.

Run after the setup above in a checkout with #22 in its history. Allow
about 216 MiB for nine movies. Use a fresh output directory for each run.

```sh
set -eu
mkdir "$OUT/old" "$OUT/cases"
git archive b3ad238 director | tar -x -C "$OUT/old"
python3.12 -S director/controls.py "$PACK" "$OUT/cases"
for movie in "$PACK/lastdrop.mp4" "$OUT/cases/"*.mp4; do
  name=${movie##*/}
  python3.12 -S "$OUT/old/director/encoded.py" "$movie" \
    --picture examples/integration/proof/flight.mp4 --pack "$PACK" \
    --trusted-pcm-sha256 3ccce360f387c6d8354f83b00436ddeea571105bbd86e1c971f650cc05077007 \
    > "$OUT/old/$name.json"
  review_minute "$movie" > "$OUT/$name.json" || test "$?" = 1
  python3.12 -S - "$OUT/old/$name.json" "$OUT/$name.json" <<'PY'
import json, sys
a, b = (json.load(open(path)) for path in sys.argv[1:])
for key in ("movie_sha256", "global_correlation", "mix_windows", "silence"):
    assert a[key] == b[key], key
print(sys.argv[2], a["ok"], b["ok"], b["coverage"]["failed_channel_blocks"],
      {k: v["observed"] for k, v in b["effects"].items()})
PY
done
```

#22 passed every row. Movie hashes and all original measurements agreed
pairwise. Expected splash is 526000 and expected thunder is 1992000.
Both aligned on the original and on all mute controls. The unaffected
effect aligned on every single-effect edit.

| Edit | New verdict | Edited cue observed (samples) | Failed channel blocks | Global cosine |
|---|---|---:|---:|---:|
| Original | Pass | — | 0 | 0.999582 |
| Remove splash | Fail | No match | 0 | 0.999483 |
| Splash +20 ms | Fail | 526960 | 0 | 0.999469 |
| Remove thunder | Fail | No match | 78 | 0.994659 |
| Thunder +20 ms | Fail | 1992960 | 115 | 0.989850 |
| Thunder +40 ms | Fail | 1993920 | 118 | 0.990073 |
| Thunder +300 ms | Fail | 2006400 | 119 | 0.989670 |
| Mute 30–31 s | Fail | — | 40 | 0.998518 |
| Mute first 250 ms | Fail | — | 10 | 0.999647 |
| Mute 1 ms at 30 s | **False accept** | — | 0 | 0.999581 |

Before extending the thunder template, one clean run per version on the same machine used 4.55 s / 177 MiB
for #22 and 5.88 s / 264 MiB here (wall time / Python peak RSS from
macOS `/usr/bin/time -l`). Timing varies with other work.

## How to read these measurements

- The original pack requires the exact report SHA-256 above. For an R1.0
  rebuild, libsndfile stamps the PEAK chunk of each WAV with the creation
  time. Director pins the sorted compact JSON report with only
  `stems.file_sha256` omitted to
  `df75277d17d92f1eb07223f7438368f6d0bb58abf18035da8b67ce94de7873fd`.
  This binds all four `stems.audio_sha256` values. Director independently
  hashes each float32 payload expanded to little-endian float64, matching
  Resonance's WAV readback. The pre-export float64 mix has separate hashes.
  Changing one sample and refreshing the file receipt still fails. Both
  pack versions require each WAV file to match its report's file digest
  and record the actual input report SHA-256 in the result.
- At −0.9 dB the summed tracks must reproduce every master
  sample within 1.5 PCM24 steps (one step for PCM quantization plus half
  for float32 stem rounding, with a step of 2⁻²³). Maximum observed was
  1.199731 steps rounded up. No fitted gain or alignment.
- The effects track has non-overlapping splash [526000,540400) and
  thunder [1992000,2328000). For each, subtract the trusted master
  minus that gained cue from decoded AAC. This cancels music, reverb,
  ambience and other effects while retaining codec error. Match the full 300 ms splash and the first second of thunder
  against that residual over ±350 ms. Pool stereo,
  sampling every 31st interleaved value at every integer frame lag, then
  refine ±4 frames at full density. The timing belongs to the scheduled
  waveform, including thunder's initial zero.
- Require template RMS ≥0.001, cosine ≥0.45, margin ≥0.15 over coarse
  competitors at least 48 frames away and projection onto the template
  ≥0.5 times reference level. Original splash and thunder scored 0.888
  and 0.979 with margins 0.439 and 0.489. A confident result must be
  within two samples and 0.75–1.25 times reference level to pass.
  Low confidence fails with null lag and observation. It cannot distinguish
  deletion, masking, an ambiguous peak or a shift outside the search.
- Independently compare each channel in consecutive 50 ms blocks across
  the minute. Require cosine ≥0.90 and RMS within 30% of reference.
  The opening left block was only 0.00000420 RMS and still checked.
  Below 0.000001 reference RMS, only test for leakage above 0.00001 RMS.
  The stricter orbital silence check still applies. A failed block can
  indicate changed content as well as lost audio. Its start identifies the
  block boundary. Exact dropout onset remains unknown.
- These thresholds are empirical for this preview. Lossy AAC can alter
  unrelated passages after an edit. Other encoders can produce false
  rejects. Short or low-energy edits, changes in one channel of a pooled
  cue, or changes after its opening can evade detection. Correlation
  cannot establish perceptual quality, the identity of a performer or
  presence of every instrument. No production or artistic sign-off follows.
- Only splash and thunder have isolated references. Removing the leaf
  slide or both release and fall passed the original preview checks.
  At 30 s, a 5 ms mute passed and a 10 ms mute failed. These limits
  depend on the material and position. A change after the thunder
  template can fail a channel block without changing the observed cue.
- The first 300 ms of thunder are faint under music. In review, extending
  that template to one second raised its cosine from 0.611 to 0.979 at
  160 kb/s and from 0.404 to 0.921 at 128 kb/s. Independent early edits
  placed splash at 525040 and thunder at 1991040 for a 20 ms advance.
  The control helper accepts signed shifts and refuses moves outside
  the master.
