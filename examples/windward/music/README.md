# Windward

Original orchestral cue and sound design, written for the 36-second continuous flight. The piano motif is answered by cello, horn and violin. The tower passes move right, left and right at 8, 11 and 14 seconds. A brief hush inside the gate precedes the change from B minor to D major at 21.40 seconds, or wherever a [Director export](#play-a-director-export) places sunrise. The final chord begins at 33 seconds.

The master is `score.wav`, 48 kHz stereo 24-bit PCM. Running `make score` replaces that file with the v1 mix. To keep an existing master, pass a different filename to `score.py --out` from this directory.

## Rebuild

Run `make score` from the repository root, or these commands from the music directory. The download step skips instruments whose SHA-256 already matches.

```sh
uv run --frozen --project ../../../resonance python fetch.py
uv run --frozen --project ../../../resonance python score.py
```

The score uses the [Resonance](../../../resonance) package and its locked environment. Every event in `CUES` has a stable ID. By default each event and purpose draws from its own Resonance stream, and the hall draws from `room.hall`. The original single shared generator remains available:

```sh
uv run --frozen --project ../../../resonance python score.py --streams legacy --out score-legacy.wav
```

| Version | Decoded PCM SHA-256 over 1,728,000 stereo frames |
| --- | --- |
| Default, stream contract v1 | `489170b9d2a7691fb51f599f8a9b44490d5c452bec2be00740fd9b2c3f76e7e8` |
| `--streams legacy`, the original | `fce7100c46bd3b5d4f8bcea3ad3012eefefdf514696e01cbe8dac87c7362ae77` |

Both are recorded in the [audio reference](../../../docs/roadmaps/resonance/README.md#windward-audio-reference). The original measures −13.8 LUFS and v1 measures −13.9 LUFS, both at −1.3 dBTP. At equal gain the new hall adds 1.68 dB of reverb. Fixed gains of 0.75 for legacy and 0.618 for v1 match the original reverb level to within 0.01 dB RMS over the full cue. Individual frequencies and moments can still differ.

## Compare the mixes

Listen for the piano beneath the tower passes and the space around the orchestra as the gate opens. Each pair uses the same six seconds, with 20 ms fades and loudness matched to −18 LUFS before AAC encoding.

| Scene | Original | Independent streams |
| --- | --- | --- |
| Opening · 0–6 s | [Legacy](proof/windward-opening-original.m4a) | [v1](proof/windward-opening-new.m4a) |
| Tower passes · 6.5–12.5 s | [Legacy](proof/windward-pass-original.m4a) | [v1](proof/windward-pass-new.m4a) |
| Reveal · 19–25 s | [Legacy](proof/windward-reveal-original.m4a) | [v1](proof/windward-reveal-new.m4a) |
| Ending · 30–36 s | [Legacy](proof/windward-ending-original.m4a) | [v1](proof/windward-ending-new.m4a) |

[edits.py](edits.py) inserts, removes, reorders and retimes one cue under each generator. It reports which unrelated events and whether the room impulse response changed, and `--ab DIR` writes all eight comparison clips as WAV and AAC. It renders ten times and takes about a minute.

```sh
uv run --frozen --project ../../../resonance python edits.py --ab ab > report.json
```

## Stable performance IDs

A Director cue selects timing. Its name can differ from the performance ID that seeds a sound. R0.2 should map the following names without changing the v1 seeds.

| Director cue | Performance ID | Meaning |
| --- | --- | --- |
| `melody.next` | `dawn.2` | Next melody note at 22.5 s |
| `orchestra.next` | `bar.G` | Next bar at 24 s |
| `sound.grid` | `orchestra.bar.tick.<i>` | Zero-based tick within the reveal bar |

A chord voice includes the pitch in its ID. Changing that pitch creates a new performance. A timing change leaves the ID intact. `PERFORMANCE` in score.py holds these two mappings, and every other Director cue times the performance of the same ID.

## Play a Director export

`score.py --timeline DIR` plays a [Director D0.4](../../../director/README.md#export-and-sync-one-edit) export in place of the authored reveal times. Director's own reader verifies the manifest, file hashes, revision and resolved inputs. The export must use 36 s at 48 kHz and supply exactly the resonance cues listed in `DIRECTOR`; anything else is refused before rendering. Windward also requires a 14-tick reveal grid, matching bar and melody lengths, and a shared endpoint for the mix attack and decay. The score checks these before opening the instrument bank, even when Director’s authoring rules omit those checks. A mute can close at the project boundary.

Each linked sound, grid tick and bus automation knot starts at Director's integer sample. Only the score's musical offsets, such as a bow lead or timing jitter, are added, and each is rounded once, ties to even, by `resonance.At`. Director's signed offsets are already in its samples and are never applied again. Events Director does not know, such as the opening, keep their authored seconds on the same 48 kHz grid. Without `--timeline`, the score renders the authored times and both reference hashes are unchanged.

An export with warnings is refused unless `--review` names its exact revision. `--expected-revision` refuses any other cut. Warnings print on every run, and the score does not shorten notes or drop ticks to hide them.

```sh
cd ../../..
uv run --python 3.12.9 python -S -m director.motion director/windward.json director/paths.json director/contract.json \
  --delay-seconds 0.12503125 --set sunrise 21.90 --export output/sunrise
cd examples/windward/music
uv run --frozen --project ../../../resonance python score.py --timeline ../../../output/sunrise \
  --review bbfc9861dc4fd5035f069e6181e6aa76720d333928bddf401bd88ed7857e4f3d --out sunrise.wav
```

Orchestration follows bar IDs and roles, not times. `orchestra.bar` is the reveal: its grid leads by 25 ms and violas start at step 6 wherever it lands. In R0.1a, moving that row to 21.90 dropped the lead, so tick 0 sounded 1,200 samples late, and added six viola notes on ticks 0–5. Every derived performance ID belongs to one row or fixed sound. A row that would reuse another source's ID, such as `chimes` or `bar.A.bass`, is refused, while the layers of one hit, the two sides of the air and a new ID such as `bar.A.layer` are kept.

### Sunrise at 21.90

[sunrise.py](sunrise.py) exports the baseline and the 21.90 cut with Director's command, pins their revisions, renders both and the default score, and compares every isolated contribution before reverb and mastering. It takes about 20 seconds. [proof/sunrise.json](proof/sunrise.json) is its output without `--clips`.

```sh
uv run --frozen --project ../../../resonance python sunrise.py ../../../output/r02 --clips ../../../output/r02-clips
```

| Check | 21.40 export | 21.90 export |
| --- | --- | --- |
| Sunrise, orchestra entry sample | 1,027,200 | 1,051,200 |
| Grid tick 0 and crash, relative to sunrise | −1,200 and −480 | −1,200 and −480 |
| Reveal ticks that sound | 0, 3, 6–13 | 0, 3, 6–13 |
| Warnings | none | two overlaps and two late ticks, reviewed and kept |

- All 40 linked events, 48 contributions from 11 Director cues, move exactly 24,000 samples with identical content. The seven bound knots move exactly 24,000 samples. The other 21 knots stay fixed.
- All 501 other events are identical, including the six tower-pass and nine gate parts, `paper.flutter`, the fixed `bar.G` and `dawn.2` and the fleet. The room impulse response is identical.
- Before sample 986,400, where the first automation ramp changes, the pre-master mixes differ by at most 2.3 × 10⁻¹² (FFT roundoff). The reverb return differs by at most 2.0 × 10⁻¹³ there. Whole-file master gain then differs by up to 18,184 24-bit steps in the first second. Compare before mastering.
- The baseline export reproduces all 541 isolated events of the default score. Its pre-master mix differs by at most 3.9 × 10⁻¹² because automation is interpolated over samples instead of seconds.

Master RMS in 0.25 s windows shows the hush held 0.5 s longer and the reveal 0.5 s later.

| From (s) | 20.75 | 21.00 | 21.25 | 21.50 | 21.75 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 21.40 export (dBFS) | −31.7 | −31.9 | −12.5 | −12.7 | −13.6 |
| 21.90 export (dBFS) | −31.2 | −38.5 | −43.6 | −32.9 | −12.5 |

Listen to [21.40](proof/windward-sunrise-2140.m4a) and [21.90](proof/windward-sunrise-2190.m4a), 19.5–25.5 s of each master, with 20 ms fades and loudness matched to −18 LUFS. In the 21.90 clip the third gate pass stays fixed. The hush lasts longer, and the drum, crash and melody arrive half a second later. The melody's first note now overlaps `dawn.2` at 22.5 and the bar overlaps `bar.G` at 24. This is what Director's warnings describe.

| Render | Decoded PCM SHA-256 |
| --- | --- |
| `--timeline` baseline export, revision `16aa4788…` | `41039cf37384d0dbffe938557000b56cec68132f42988dbeeb9f233bf62918fc` |
| `--timeline` sunrise 21.90, revision `bbfc9861…` | `84794878e651d6c2d9cfe5b65d78df60a8a95f0f57894362d45bbb73d3276aa4` |

## Instruments

The acoustic instrument samples are from [Versilian Studios Chamber Orchestra 2 Community Edition](https://github.com/sgossner/VSCO-2-CE/tree/440300901dfe9275fd84e0b7763af1f8443ae62e) under CC0 1.0. The complete license is in LICENSE-VSCO.txt. [samples.json](samples.json) records the source revision, license, path, size and SHA-256 of each sample, and the key and MIDI pitch it is mapped to. All musical sequencing, sound effects and mix settings are in score.py.
