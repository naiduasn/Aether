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
| Default, stream contract v1 | `a5721820637a67771afec15a8fc3375919f1af7a4b7394e7b68de528c83b5b42` |
| `--streams legacy`, the original | `fce7100c46bd3b5d4f8bcea3ad3012eefefdf514696e01cbe8dac87c7362ae77` |

Both are recorded in the [audio reference](../../../docs/roadmaps/resonance/README.md#windward-audio-reference). Both measure −13.8 LUFS with a −1.3 dB true peak. The v1 room is a different noise realization, and its wet bus is 1.7 dB louder.

## Compare the mixes

Listen for the piano beneath the tower passes and the space around the orchestra as the gate opens. Each pair uses the same six seconds, with 20 ms fades and loudness matched to −18 LUFS before AAC encoding.

| Scene | Original | Independent streams |
| --- | --- | --- |
| Tower passes · 6.5–12.5 s | [Legacy](proof/windward-pass-original.m4a) | [v1](proof/windward-pass-new.m4a) |
| Reveal · 19–25 s | [Legacy](proof/windward-reveal-original.m4a) | [v1](proof/windward-reveal-new.m4a) |

[edits.py](edits.py) inserts, removes, reorders and retimes one cue under each generator. It reports which unrelated events and whether the room impulse response changed, and `--ab DIR` writes loudness-matched original and new excerpts of the passes and the reveal. It renders ten times and takes about a minute.

```sh
uv run --frozen --project ../../../resonance python edits.py --ab ab > report.json
```

The acoustic instrument samples are from [Versilian Studios Chamber Orchestra 2 Community Edition](https://github.com/sgossner/VSCO-2-CE/tree/440300901dfe9275fd84e0b7763af1f8443ae62e) under CC0 1.0. The complete license is in LICENSE-VSCO.txt. [samples.json](samples.json) records the source revision, license, path, size and SHA-256 of each sample, and the key and MIDI pitch it is mapped to. All musical sequencing, sound effects and mix settings are in score.py.
