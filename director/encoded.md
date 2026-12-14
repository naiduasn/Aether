# The Last Drop · encoded preview review

The original minute passed. Delaying the mix by 20 ms for just 300 ms at
thunder kept whole-film correlation at **0.997285**. Both channels placed
the matching passage at **1,992,960** instead of **1,992,000**. The movie
kept its picture, clock, revision and length. Pulse and the lossless ledger
do not measure local alignment in AAC.

## Reproduce

Use Python 3.12+ with FFmpeg and ffprobe on PATH (tested with 3.12.9 and
9.0.2). Obtain the independent Resonance R1.0 preview pack for Integration
#21. It must include `production-report.json`, `production-cues.csv`,
`lastdrop-master.wav` and `lastdrop.mp4`. These are external review inputs.
The repository alone supports the unit tests. No renders or stems required.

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

Exit 0 passes, 1 reports a mix discrepancy in JSON, 2 rejects inputs,
timestamps or decoder errors. The [control](late.py) replaces PCM frames
[1992000, 2006400) with the same length from 960 samples earlier, then
encodes AAC at 160 kb/s. This deliberately shifts the entire local mix.
The regression test requires exit 1 and checks both channels and all anchors.

## Recorded evidence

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

The altered passage scored 0.0126 / 0.1417 at zero lag and 0.9985 /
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

## What the checker missed

The five windows sample 1.25 seconds of the minute. Music dominates the
contact and thunder windows. In the reviewed mix, thunder accounted for
about 0.3% of left-channel energy and 0.04% of right-channel energy in its
window. Splash accounted for about 0.5% in its window.

In independent controls, deleting thunder or delaying only thunder by
20, 40 or 300 ms still passed. Removing the splash or delaying only the
splash by 20 ms also passed. In each case the other stems stayed on time.
A whole-mix splice starting 250 ms after the thunder cue escaped detection,
as did muting one second at 30 s. The aggregate score cannot guarantee
uninterrupted sound between windows. Verifying individual effects against
their source stems remains open.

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
