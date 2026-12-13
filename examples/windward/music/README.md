# Windward

Original orchestral cue and sound design, written for the 36-second continuous flight. The piano motif is answered by cello, horn and violin. The tower passes move right, left and right at 8, 11 and 14 seconds. A brief hush inside the gate precedes the change from B minor to D major at 21.40 seconds. The final chord begins at 33 seconds.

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

A chord voice includes the pitch in its ID. Changing that pitch creates a new performance. A timing change leaves the ID intact. The R0.1a score still branches on authored times for some orchestration decisions. Director playback belongs to R0.2.

## Instruments

The acoustic instrument samples are from [Versilian Studios Chamber Orchestra 2 Community Edition](https://github.com/sgossner/VSCO-2-CE/tree/440300901dfe9275fd84e0b7763af1f8443ae62e) under CC0 1.0. The complete license is in LICENSE-VSCO.txt. [samples.json](samples.json) records the source revision, license, path, size and SHA-256 of each sample, and the key and MIDI pitch it is mapped to. All musical sequencing, sound effects and mix settings are in score.py.
