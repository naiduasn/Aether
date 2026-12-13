# Windward

Original orchestral cue and sound design, written for the 36-second continuous flight. The piano motif is answered by cello, horn and violin. The tower passes move right, left and right at 8, 11 and 14 seconds. A brief hush inside the gate precedes the change from B minor to D major at 21.40 seconds. The final chord begins at 33 seconds.

The master is score.wav, 48 kHz stereo 24-bit PCM. Its measured integrated loudness is −13.8 LUFS with a −1.3 dB true peak.

## Rebuild

Run these commands from the music directory. The download step skips instruments already in the local cache.

```sh
uv run --python 3.12.9 fetch.py
uv run --python 3.12.9 --with numpy==2.5.5 --with scipy==1.18.1 --with soundfile==0.14.0 score.py
```

The acoustic instrument samples are from [Versilian Studios Chamber Orchestra 2 Community Edition](https://github.com/sgossner/VSCO-2-CE/tree/440300901dfe9275fd84e0b7763af1f8443ae62e) under CC0 1.0. The complete license is in LICENSE-VSCO.txt. The selected filenames are in sources.txt. All musical sequencing, synthesis, spatial processing and sound effects are in score.py.
