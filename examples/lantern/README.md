# Lantern

A 12-second original cue written to test [Resonance](../../resonance) outside *Windward*. A piano lights a falling E minor figure. Cellos and violins warm it through C major, then a horn and a soft gong lift it to G major.

Listen to [lantern.m4a](lantern.m4a), a 128 kb/s AAC preview. [lantern.png](lantern.png) is its spectrogram.

## Rebuild

Run from the repository root. The first run downloads Windward's instruments.

```sh
make lantern
uv run --frozen --project resonance resonance hash examples/lantern/lantern.wav
```

The master is `examples/lantern/lantern.wav`, 576,000 stereo frames at 48 kHz in 24-bit PCM. On Apple silicon with the locked environment, its decoded PCM SHA-256 is `9e79cc6bd12bc9b82c47a6ca0ea62cab2964d3e456d2f2c8c45079ce27c1b07f`. Integrated loudness is −15.9 LUFS with a −4.5 dB true peak.

All sequencing, synthesis and mixing choices are in [cue.py](cue.py). Sample loading, pitch mapping, playback, synthesis, the hall, mastering and export come from the package. The cue reads its pitch mapping from Windward's [sample manifest](../windward/music/samples.json). It uses seed 4207, a shorter hall and a quieter master.
