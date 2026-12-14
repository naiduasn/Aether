# Resonance

Offline audio for Aether films. A score is a Python program that imports this package. The package supplies sample loading and pitch mapping, interpolated playback, additive and noise synthesis, stereo buses with a reverb send, a synthetic hall, independent random streams, mastering and 24-bit WAV export. Creative settings, event IDs and orchestration stay with each example.

| Module | Provides |
| --- | --- |
| [dsp.py](src/resonance/dsp.py) | Time axes, envelopes, Butterworth filters, band noise, fixed-phase partials and drifting additive tones |
| [sampler.py](src/resonance/sampler.py) | `Bank`: cached, normalized WAV samples and the nearest sample for a pitch |
| [mixer.py](src/resonance/mixer.py) | `Mixer`: stereo buses, constant-power panning, a reverb send, sample playback, gain curves and an optional tap that sees each contribution as summed. `At`: an exact timeline sample plus a signed offset, rounded once, ties to even |
| [reverb.py](src/resonance/reverb.py) | `hall_ir`: separate stereo noise impulse responses with band-dependent decay and early reflections. `reverberate` applies them, and `hall` does both |
| [streams.py](src/resonance/streams.py) | `stream`, `stream_digest`: stream contract v1 |
| [composer.py](src/resonance/composer.py) | `Motif` with a SHA-256 `lock`, `Harmony`, `Tempo` mapping exact beats to an `At` cue, `Phrasing`, `Voice` instrument assignments, accompaniment patterns (`pad`, `broken`, `bass`, `drops`) and `Arrangement`, which composes notes by seed and performs them into a `Mixer` |
| [conductor.py](src/resonance/conductor.py) | `Conductor` applies cue-based role and instrument changes, dynamics and silence. `Caesura` holds a pause before a locked beat. |
| [foley.py](src/resonance/foley.py) | `impact` on a leaf or water, `bubble`, `rustle`, `rain`, `flow`, `wind` and `thunder`, each controlled by intensity and, where it applies, surface and seconds. Sustained sounds are synthesized whole, never looped |
| [master.py](src/resonance/master.py) | `master`, `write` and `pcm_sha256` |
| [studio.py](src/resonance/studio.py) | `export` writes post-gain, pre-master stems as float32 WAVs and the bus as float64, then checks that the stems sum to the bus. Above the tolerance, it writes float64 comparison stems to a unique directory named in that run’s report. `remix` rebuilds a mix from stem files with finite scalar gains and requires matching sample rates and frame counts. `check` reports peak, clipping, channel balance, correlation, mono fold and tail. `loudness` and `decode` use FFmpeg. `lag` estimates offset by mono cross-correlation and returns `None` for silence, inverted polarity or a strongest match beyond the search limit. `match` adds the normalized correlation strength and refuses matches below a minimum. `wav_format` reads a WAV header's storage and valid bits. `STEMS` names music, effects, ambience and reverb |
| [spatial.py](src/resonance/spatial.py) | `place`: one mono source heard along a source and a listener `Path`, with retarded-time propagation delay and Doppler, 1/r distance, level panning on the listener's right axis and first-order image reflections. `Environment` and `Plane` describe the medium. `OPEN`, `SEA` and `underwater()` are provided. `delay_samples` rounds a fixed delay once, ties to even. Paths at half the speed of sound or faster are refused |

The master applies linked compression above an absolute input RMS of 0.58 before normalizing the mix. A quieter cue like *Lantern* stays below this threshold, so its slow gain is constant. The final soft clipper and sample-peak limiter still run. Check encoded true peaks separately with FFmpeg.

Randomness comes only from the NumPy generator a score passes in. Each function documents the draws it makes.

## Random streams

`stream(seed, event, purpose)` returns a NumPy generator seeded from SHA-256 over `b"resonance.stream"`, the contract version as a 64-bit big-endian integer, then each field preceded by its 64-bit big-endian byte length: the seed as ASCII decimal, then event and purpose as UTF-8. The seed must be a non-negative `int`. Event and purpose must be non-empty, NFC-normalized strings. Length prefixes keep `("ab", "c")` and `("a", "bc")` distinct. The digest seeds `SeedSequence` and `PCG64`, which the numpy pin fixes. A test pins one digest and its first draw.

Nothing else enters a stream: no clock, event time, list position, timeline revision, Python `hash()`, path or shared draw count. A score gives each event a stable ID and each kind of draw a purpose, and gives the room its own stream. A new version of this encoding or of the generator needs a new contract version and new reference hashes.

The composer draws accompaniment from `stream(seed, f"{role}.{chord}", "pattern")` and each note's humanization from `stream(seed, note_id, "phrasing")`. Melody phrasing always uses seed 0, even with timing or velocity variation. Changing the arrangement seed leaves the melody bit-identical. Reharmonizing a chord in place changes only its accompaniment. Inserting or removing chords renumbers later spans and can change their performances. Sparse piano drops use the step index within the chord, so a rest leaves later note IDs intact. A note on the tempo's cue beat stays on the cue sample. Beats must be `int`, `Fraction` or a string, never a float.

*Windward* uses one stream per event and purpose and keeps its original shared generator behind `--streams legacy`. *Lantern* keeps one generator.

## Limits

- The master normalizes to the RMS of the complete file, so a local edit changes the gain of every master frame. Compare edits before mastering.
- A per-sample gain or pan must have exactly the clip's length. `Mixer.play` shortens a note to the remaining sample, so its gain curve must already be cut to that length.
- Reordering events that overlap in time can change the floating-point summation order of a bus by roundoff.
- `place` is a modeled approximation. It uses point sources, no air absorption and level-only panning without interaural delay or front/back cues. Reflections are first-order from infinite planes, the medium is still and knots are read linearly. Fractional delays are read by linear interpolation, which rolls off highs: 1.2 dB at 8 kHz and 3 dB at 12 kHz at a half-sample position. Gain is reference / max(r, reference), flat inside the reference. The half-speed-of-sound limit applies to the fastest interval anywhere on a path. It reads exported knots and never evaluates a camera or rotates coordinates.

## Environment

Python 3.12.9 and the dependencies are pinned in [pyproject.toml](pyproject.toml) and locked in [uv.lock](uv.lock). Check lockfile consistency with `uv lock --project resonance --check`. Run with `--frozen` so the lockfile is used without resolution.

```sh
uv run --frozen --project resonance python -m unittest discover resonance/tests
uv run --frozen --project resonance resonance hash examples/windward/music/score.wav
uv run --frozen --project resonance resonance check examples/windward/music/score.wav
```

`check` prints JSON with integrated loudness, loudness range, true peak, clipping, balance, mono fold and tail for any file FFmpeg can decode. FFmpeg measures loudness and true peak on the first audio stream. `check_file` uses FFprobe to read the native channel count, sample rate and integer precision. It measures the decoded channels directly. Only stereo streams get balance, correlation and mono-fold figures. A 0.5-amplitude tone measures −6.02 dBFS in mono, stereo and six channels. The separate `decode` helper defaults to 48 kHz stereo for listening copies.

`samples_at_full_scale` counts channel samples at either endpoint for signed and unsigned linear PCM (`pcm_s*`, `pcm_u*`), FLAC and ALAC when FFprobe reports the correct precision. For example, +8,388,607 is full scale in 24-bit PCM. Other formats use ±1. That can miss the positive endpoint in WavPack, TTA, TrueHD, DVD PCM and Blu-ray PCM. Files with fewer valid bits than their container, such as 20-bit samples in 24-bit WAV, can undercount or fail to decode. `check_file` reads the valid bits from the WAV header and then reports `endpoints` as unsupported instead of counting. Its `format` entry names the codec, storage and valid bits for every file. `check_file(path, pcm_bits=24)` refuses anything but full-width 24-bit linear PCM WAV, including float, other widths, short valid bits and compressed audio. Use full-width 24-bit PCM for film checks. Reaching an endpoint alone does not establish distortion.

`lag` reports an offset without a confidence score. Unrelated clips can produce an offset by chance. `match` reports the correlation at that offset, normalized by both signals' energy: 1 for an exact copy and near 0 for unrelated audio. Below `minimum`, 0.5 by default, it refuses the offset. Verify cue positions independently all the same.

Values that cannot be measured, including a silent true peak, appear as JSON `null`. Tail measurements include the last frame and peaks in the final 1 ms and 100 ms. Inspect all three before judging a fade.

The hash command prints the SHA-256 of the interleaved signed 24-bit little-endian PCM, then frames, sample rate and channels. It matches `ffmpeg -i FILE -f s24le - | shasum -a 256`. The *Windward* and *Lantern* tests are skipped until `make score` has fetched the instruments. Set `RESONANCE_REQUIRE_INSTRUMENTS=1` to make missing instruments an error, so that no proof check is skipped. With instruments, the suite takes about two minutes on Apple silicon.

Examples include the [two orbital scores](../examples/lastdrop/conductor.md), [Windward](../examples/windward/music), [Lantern](../examples/lantern), the [Last Drop water crossing](../examples/lastdrop/music.md), which uses the composer, its [opening Foley](../examples/lastdrop/foley.md) and that opening's [stems](../examples/lastdrop/foley.md#stems-for-the-editor), the [full-film soundtrack](../examples/lastdrop/production.md), and Windward's [spatial tower passes](../examples/windward/music/README.md#hear-the-towers-pass).
