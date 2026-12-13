# Resonance

Offline audio for Aether films. A score is a Python program that imports this package. The package supplies sample loading and pitch mapping, interpolated playback, additive and noise synthesis, stereo buses with a reverb send, a synthetic hall, mastering and 24-bit WAV export. Creative settings stay with each example.

| Module | Provides |
| --- | --- |
| [dsp.py](src/resonance/dsp.py) | Time axes, envelopes, Butterworth filters, band noise, fixed-phase partials and drifting additive tones |
| [sampler.py](src/resonance/sampler.py) | `Bank`: cached, normalized WAV samples and the nearest sample for a pitch |
| [mixer.py](src/resonance/mixer.py) | `Mixer`: stereo buses, constant-power panning, a reverb send, sample playback and gain curves |
| [reverb.py](src/resonance/reverb.py) | `hall`: separate stereo noise impulse responses with band-dependent decay and early reflections |
| [master.py](src/resonance/master.py) | `master`, `write` and `pcm_sha256` |

The master applies linked compression above an absolute input RMS of 0.58 before normalizing the mix. A quieter cue like *Lantern* stays below this threshold, so its slow gain is constant. The final soft clipper and sample-peak limiter still run. Check encoded true peaks separately with FFmpeg.

Randomness comes only from the NumPy generator a score passes in. Each function documents the draws it makes. *Windward* still shares one generator across notes, effects and the hall. Independent streams are planned for R0.1a.

## Environment

Python 3.12.9 and the dependencies are pinned in [pyproject.toml](pyproject.toml) and locked in [uv.lock](uv.lock). Check lockfile consistency with `uv lock --project resonance --check`. Run with `--frozen` so the lockfile is used without resolution.

```sh
uv run --frozen --project resonance python -m unittest discover resonance/tests
uv run --frozen --project resonance resonance hash examples/windward/music/score.wav
```

The hash command prints the SHA-256 of the interleaved signed 24-bit little-endian PCM, then frames, sample rate and channels. It matches `ffmpeg -i FILE -f s24le - | shasum -a 256`. The *Windward* and *Lantern* tests are skipped until `make score` has fetched the instruments.

Examples: [Windward](../examples/windward/music) and [Lantern](../examples/lantern).
