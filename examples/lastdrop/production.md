# The Last Drop · Production soundtrack

[Play the film with sound](proof/production.mp4) · [Before](proof/production-before.mp4) and [after](proof/production-after.mp4), matched · [Cue sheet](proof/production-cues.csv) · [Notes](proof/production-notes.csv) · [Report](proof/production-report.json)

Earlier phases scored the leaf opening for 16 seconds and the storm-to-orbit climb for 20 seconds, on clay or Atmosphere-only picture. Nothing covered the river and valley from 16 to 40 seconds. [production.py](production.py) now scores the whole of Aether 0.8's continuous minute in one pass. The score, Foley and ambience are written for its images and placed on the cues in Integration's first-mix pack. The dubbed film keeps Aether's H.264 stream exactly as published, with identical `framemd5` and no re-encode, and adds a 160 kb/s AAC track.

![Spectrum of the 24-bit master, 0–60 s, 20 Hz–16 kHz](proof/production-spectrum.jpg)

## What the score schedules

The locked drop motif from [cue.py](cue.py) appears four times. Each statement is pinned to a Director cue, and each instrument passes the line on to the next.

| Picture | Samples | Music | Sound |
|---|---:|---|---|
| Bead on the leaf, release, fall | 0–526,000 | **Leaf**, R0.3 seed 1: piano with violas and cello at 72 bpm | Slide hiss and fall air driven by Motion's checked trajectory speeds; leaf rustle on release at 384,000; brook and breeze |
| First contact | 526,000 | Leaf's final D | The splash, at R0.4's original effects gain, on the same sample. The centroid crossing at 528,000 stays separate, with nothing scheduled there |
| Rings, refracted gravel, the leaf drifting past | 526,000–864,000 | Leaf's last chord, then River's spiccato and piano drops enter at 14.2 s | Close water as the camera skims the surface; the whitewater rises with the camera |
| Motion hands over to World | 864,000 | **River**: violins take the motif on the join's first sample, 96 bpm | The river reaches full level on the join |
| Rocks, trees, forest from above, snow ridges | 864,000–1,920,000 | River resolves at 23 s. **Valley** carries the motif in cellos at 60 bpm from 32 s. F♯ major turns the final D into B minor on the storm | The river recedes and darkens with height; wind grows over the canopy and ridges |
| Storm, cloud base, thunder | 1,920,000–2,057,000 | **Ascent**, R0.6 seed 1: B-minor pulse, trombones in the cloud | Thunder from the off-screen discharge arrives at 1,992,000 |
| World hands over to Atmosphere | 2,032,000 | Continuous | High wind at its strongest inside the cloud; no change at the join |
| Breakthrough, space | 2,057,000–2,600,000 | The horn carries the motif | The wind thins with the air and is gone before space |
| Hush | [2,600,000, 2,648,000) | Exact zero | Exact zero in every stem |
| Limb reveal | 2,648,000 | Horn and trombones on the final D | — |
| The planet recedes | to 2,880,000 | Ascent's chord | All stems ease to zero over the last 3 s |

**Reading River’s M2 row.** The accompaniment starts at sample 682,713. The first violin melody note lands at the World join, 864,000 (18 s). The music rows use `scheduled_sample` for the final D, which comes at 1,104,000 (23 s) for River. Use `sync.river_first_melody_note` and `sync.world_join` in the report to check the join. The sheet’s frame and seconds columns describe each row’s first sample.

The four ambience beds take their levels from the camera's height above the ground in the pack's `camera.json.gz`: 6 cm on the leaf, 0.56 m at the World join, 990 m at the storm and 3.5 km at breakthrough. They are unlooped, fade in over 1.5 s from the first frame and follow smoothstep curves of log height. Nothing is keyed to a second count.

## Bound to the pack

`pack()` reads Aether 0.8's [first-mix pack](../integration/proof/sound.json), merged in #21, using Integration’s [handoff reader](../integration/handoff.py) in the local checkout. For an external checkout, `--pack DIR` validates the supplied timeline and files directly. Both paths require the following checks.

- `sound.json` hashes to the pinned `2fbccb52…`. Director recomputes revision `6bcaaee8…` from [lastdrop.json](../../director/lastdrop.json), and every sibling hash in `sound.json` matches.
- Every pack cue equals Director's resolved samples. Piano, splash, contact and first ripple share one sample, and the centroid is a different one.
- Thunder equals discharge plus `delay_samples`, the discharge is the source, and `visible_flash` is false.
- climb.py's storm, cloud, breakthrough, space, hush and reveal equal the pack's. The Motion, World and Atmosphere spans meet at the joins.
- Motion's own reader checks the trajectory and markers. The camera export has the expected format, revision and frame, and covers every 1,000 samples. FFprobe finds 1,440 frames at 24 fps.

The tests edit a copy of the pack and confirm each refusal. A re-pinned `sound.json` with the splash moved to 528,000, or with the thunder delay halved, is still refused. The pre-merge #21 pack at `eb8b58c` is refused because its `sound.json` differs. **Recheck**: if Integration publishes a new handoff, `--check` fails until the proof is re-run against it and `PIN` is updated.

The thunder is scheduled at the discharge and the 72,000-sample delay is added once, through `At`. It is mixed at 1,992,000 and first nonzero at 1,992,001 because the crack rises from zero. Applying the delay twice would put it at 2,064,000. No sound marks the discharge itself, and no visible flash is claimed.

## What still needs a listen

The score schedules the thunder at 41.5 s. Its precursor is about 26 dB below the music. The stronger rumble rises roughly 400 ms later and peaks about 2.65 s after the scheduled start. Over the cue it measures 11 dB below the rest of the mix overall and 4 dB above it in the 20–120 Hz band. Judge its timing on speakers that can reproduce that range.

The release rustle and falling air measure about 36 and 32 dB below the rest of the mix respectively. The splash measures 23 dB below it overall but 15 dB above it over 8 kHz. Check whether those sounds read against the piano, and whether the storm and reveal lean too far right. These are measurement-based questions. Nobody has auditioned this complete mix.

## Measured after encoding

All figures come from [production-report.json](proof/production-report.json).

- **Master.** 24-bit, 48 kHz stereo, 2,880,000 frames, PCM SHA-256 `3ccce360…`. `check_file(pcm_bits=24)` confirms full-width linear PCM: 24 valid bits in 24-bit storage. One linear gain of −0.9 dB takes the bus to −18.0 LUFS, with LRA 11.8 LU and a true peak of −2.8 dBTP. No sample reaches full scale. Mono fold −0.8 dB, correlation 0.67. The final 100 ms peaks at −90.3 dBFS and the last frame is zero.
- **Stems.** Music, effects, ambience and reverb are post-gain, pre-master float32 WAVs beside a float64 bus. Read back and summed in float64, they differ from the bus by at most 3.47 × 10⁻⁸ against the 1 × 10⁻⁶ target. In memory the difference is 0. Repeat renders are identical.
- **Hush.** The window is zero in every stem and in the decoded 24-bit master. The reveal's D is nonzero on 2,648,000 in the bus and 2,648,001 after 24-bit quantization. The AAC decode does not keep digital silence: 1,088 frames at its edges peak at −104.0 dBFS, and the interior, trimmed by 1,024 samples at each edge, decodes to zero.
- **Sync, priming and drift.** The AAC decodes, from `.m4a` and from the film, give 2,880,000 frames, so the priming is trimmed. One-second windows at 0.5, 25 and 58 s each match the master at offset 0, with normalized strengths 0.999050, 0.998862 and 0.999948. Those windows show no drift. A rejected match leaves drift undetermined. The [Director checks](../../director/encoded.md) document local changes that can still pass. An unrelated window is refused, with no offset. Both streams of the film last 60.000 s, and its picture `framemd5` equals the source movie's.
- **AAC.** −18.1 LUFS, −2.9 dBTP, mono fold −0.8 dB, 1.2 MB.
- **Joins.** At 864,000 the largest sample step within 10 ms is −34.95 dBFS, against −28.68 dBFS within 500 ms. RMS rises from −30.2 to −27.3 dBFS as the violins enter. At 2,032,000 the steps are −35.59 and −30.06 dBFS, and RMS is −22.6 then −22.3. Neither join had an unusually large sample step by this measure. Listening review remains open.
- **Prior proofs.** Ascent rendered alone matches climb.py's R0.6 pre-master, SHA `0820a432…`, within 2.2 × 10⁻¹⁶ before the closing ramp. The opening effects stem equals R0.4's Motion take bit for bit. Every earlier reference hash is unchanged.

## What was impossible before

[Before](proof/production-before.mp4) and [after](proof/production-after.mp4) play the same picture excerpt, 9–21 s, with identical `framemd5`. Both use the same music, effects and master gains. *Before* uses R0.7 Studio A, timed to the earlier clay animation. Its offsets below are relative to the newer Motion picture. The earlier score left a gap from 16 s until Ascent at 40 s.

| | Splash vs picture contact (frame 263) | Final D vs contact | 9–16 s RMS | 16–21 s |
|---|---:|---:|---:|---|
| Before | 8,000 samples early (4 frames) | 2,000 late | −22.0 dBFS | Digital silence through the World join |
| After | 0 | 0 | −21.9 dBFS | −25.1 dBFS: river, violins, joins carried |

## Fast remix

`--remix DIR` rebuilds a proof folder's master, AAC and dubbed film from its four stem WAVs, with no synthesis and no instruments. Earlier Apple M2 runs took 3–9 s before the extra sample and peak checks. Specify each stem once in dB.

```sh
uv run --frozen --project ../../resonance python production.py --remix DIR --gain effects=+3
```

The remix checks the following before replacing the output WAV. Each successful run reuses the same output names, so save any takes you want to keep.

- The folder's report names this pack, revision and commit.
- Each stem file and the reference master match their recorded file hashes. Decoded stem audio and master PCM must independently match the [committed report](proof/production-report.json). Moving a signal from effects to music can preserve the sum but would alter a later effects edit.
- The stems at unity, quantized by the same 24-bit writer, reproduce the reference master within one code.
- Every gain is a finite number for a known stem.
- Samples stay below full scale and the edited 24-bit WAV measures at most −1.5 dBTP. A +3 dB music edit measured −0.2 dBTP in review. The new check rejects that edit. The gain stays fixed, so loudness can move away from −18 LUFS. The ceiling applies to PCM. Check the encoded AAC separately.

The master is one linear gain, so frames where no edited stem sounds stay identical. For `effects=+3`, only frames 394–2,327,936, the span of the effects stem, change. The unity remix differs from the master by at most one code, in 69,584 samples, because the stems are float32 and the master was quantized from float64. A master edited by two codes in a single sample is refused, even when its hashes are recomputed.

## Rebuild

From a clean checkout with Python 3.12.9 through uv, FFmpeg and Apple clang. clang is used only for the CPU Cinema export in the before/after comparison. No GPU or Metal is needed. Fetch and verify the instruments with `make score`, or link an existing verified copy to `examples/windward/music/instruments`.

```sh
cd examples/lastdrop
uv run --frozen --project ../../resonance python production.py --check
uv run --frozen --project ../../resonance python production.py --out OUT
cd ../.. && RESONANCE_REQUIRE_INSTRUMENTS=1 uv run --frozen --project resonance python -m unittest discover resonance/tests
```

The render takes 8 s. The whole proof, with stems, master, encodes, film, comparison and report, takes about 35 s on an Apple M2. OUT holds the four float32 stems and the float64 bus in `stems/`, plus `lastdrop-master.wav`, `lastdrop.m4a`, `lastdrop.mp4`, the comparison movies, the cue sheet, the notes and the report, about 180 MB in all. The WAVs are not committed. A successful `--out` run records measurements. Use the [Director preview check](../../director/encoded.md) for a separate pass or fail result on picture, timing, effects and silence.

Compare rebuilds using decoded audio hashes. The report's `pcm_sha256` and `stems.audio_sha256` hash samples and reproduce exactly. libsndfile stamps each float WAV's PEAK chunk with the time it was written, so `stems.file_sha256` identifies one build's files and changes from run to run. The 24-bit master has no PEAK chunk, so its file hash reproduces too.

## Credits

- **Instruments**: [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) at revision `440300901dfe`, CC0-1.0. The report lists the 46 samples played, with their paths and SHA-256s: horn, tenor trombone, upright piano, violin and viola ensembles, cello sustains and spiccato.
- **Sound design**: the Foley, ambience, thunder and hall response are synthesized by Resonance. No recordings are used.
- **Music**: the drop motif and the Leaf and Ascent arrangements come from R0.3 and R0.6. River and Valley are new. No third-party music is used.
- **Picture**: Aether 0.8's integration film, from #21, copied without re-encoding.

## Limits

- **Not approved.** No human or model listening review has been completed for this full soundtrack. Every statement here comes from measurement and from picture frames, so balance, horn level, thunder level and taste are unreviewed. It is not a mastered film mix or an approved timeline, and it does not close Director D1.0 or this phase. The pack itself is marked provisional.
- **Master.** It is one linear gain with no limiter or compression. The water section measures −24.7 dBFS RMS. The quietest sustained passage before the orbital hush occurs around 26–31 s.
- **Ambience.** Level follows height only. The beds have fixed panning, no spatial placement and no per-bed reverb. The reverb stem holds the music's hall alone.
- **Foley.** The opening keeps R0.4's fixed pans. River and valley have no point-source Foley. Thunder is an editorial delay, not a modeled distance.
- **Seed.** Leaf and Ascent use seed 1. River and Valley were written for this picture and use seed 1 only.
- **AAC.** It keeps neither the hush's digital silence nor the last frame's exact zero, so the edges noted above apply.
