# Windward

Original orchestral cue and sound design, written for the 36-second continuous flight. The piano motif is answered by cello, horn and violin. The tower passes move right, left and right at 8, 11 and 14 seconds. A brief hush inside the gate precedes the change from B minor to D major at 21.40 seconds. The final chord begins at 33 seconds.

The master is score.wav, 48 kHz stereo 24-bit PCM. Its measured integrated loudness is −13.8 LUFS with a −1.3 dB true peak.

## Rebuild

Run `make score` from the repository root, or these commands from the music directory. The download step skips instruments whose SHA-256 already matches.

```sh
uv run --frozen --project ../../../resonance python fetch.py
uv run --frozen --project ../../../resonance python score.py
```

The score uses the [Resonance](../../../resonance) package and its locked environment. Its decoded PCM SHA-256 is `fce7100c46bd3b5d4f8bcea3ad3012eefefdf514696e01cbe8dac87c7362ae77` over 1,728,000 stereo frames, as recorded in the [audio reference](../../../docs/roadmaps/resonance/README.md#windward-audio-reference).

The acoustic instrument samples are from [Versilian Studios Chamber Orchestra 2 Community Edition](https://github.com/sgossner/VSCO-2-CE/tree/440300901dfe9275fd84e0b7763af1f8443ae62e) under CC0 1.0. The complete license is in LICENSE-VSCO.txt. [samples.json](samples.json) records the source revision, license, path, size and SHA-256 of each sample, and the key and MIDI pitch it is mapped to. All musical sequencing, sound effects and mix settings are in score.py.
