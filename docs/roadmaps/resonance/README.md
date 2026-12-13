# Resonance · Sound

[All roadmaps](../../../README.md#roadmaps)

**Current baseline — R0.1 package.** [Resonance](../../../resonance) is an offline Python package with a locked environment. [Windward's score](../../../examples/windward/music/score.py) uses it for loading, playback, synthesis, mixing, reverb and export, and still reproduces the original PCM. The standalone [Lantern](../../../examples/lantern) cue reuses it. Arrangement and cue times still live in each example. Milestones after R0.1 are planned.

**First priority — R0.1 Foundation.** Lock the environment and reproduce the original mix before extracting the engine. Introduce independent random streams in a separate, reviewed change before retiming cues. Keep audio rendering independent of Metal.

## Technology choices

Build an offline Python package with a command-line entry point. Keep a film's score, sounds and creative settings with its example. The reusable package owns scheduling, synthesis, processing and export.

| Area | Decision | Why |
| --- | --- | --- |
| Runtime | Keep Python 3.12 and uv. Move the [Windward pins](../../../examples/windward/music/README.md) into a project with a committed lockfile and frozen installs. | Lock transitive dependencies and avoid per-run package overlays. |
| Composition | Represent notes, motifs and instrument choices in Python. Use stable event IDs for scheduling and random streams. | A timing edit can preserve the performance and room response. |
| Signal processing | Keep NumPy float64 buffers, the original sample interpolation and SciPy filters and convolution. | Preserve the original arithmetic during extraction. Profile before adding native code. |
| Instruments | Load WAV files through SoundFile. Record source revisions, hashes, licenses and pitch mappings. | A clean checkout can reproduce the same instrument bank. |
| Delivery | Use 48 kHz stereo, float32 WAV stems, 24-bit PCM masters and FFmpeg for loudness checks and AAC previews. | Keep headroom until mastering. A visual edit can reuse the soundtrack. |

**Rust decision.** Stay with Python for offline audio. Measure startup, WAV reads, DSP and export separately. If a 60-second score takes over two minutes after optimizing I/O and vectorizing, isolate the dominant loop. A feedback delay or time-varying filter could justify a Rust worker exchanging files. Require a fivefold end-to-end improvement and at most one 24-bit PCM step of error on matched deterministic inputs before adoption. Real-time audition would merit a separate design.

## How the tracks connect

[Director](../director/README.md) owns duration, sample rate and integer cue positions. Resonance owns musical offsets, propagation and mastering. Use local fixtures until Director's exports and [Aether's CPU motion paths](../aether/README.md) are available.

Use exact signed offsets, with ties rounded to the even sample. Apply acoustic delay once and report it separately. Distinguish scheduled time from measured audible onset because attacks can be gradual.

```text
scheduled_sample = cue_sample + round_even(offset_seconds × sample_rate_hz)
arrival_sample   = scheduled_sample + delay_samples
```

In the [sunrise test](../director/README.md#windward-cue-map), the cue moves from sample 1,027,200 to 1,051,200. The crash starts 480 samples early in both versions. The rhythmic grid begins 1,200 samples early, before instrument-specific phrasing.

## Milestones

### R0.1 · Foundation

Record the original PCM checksum, then lock the environment and hash the instruments. Extract sample loading, playback, synthesis, mixing, reverb and WAV export. Preserve the original draw order and seed during this step. Leave orchestration in the example.

**Proof** — Rebuild the [original score](../../../examples/windward/music/README.md) before and after extraction in the same environment. Require the same [decoded PCM checksum](#windward-audio-reference) and 1,728,000 stereo sample frames. Resolve differences before changing randomness.

### R0.1a · Independent random streams

The [current generator](../../../examples/windward/music/score.py#L13) also drives the hall response. Skipping a note can alter unrelated noise. Derive each stream from a versioned SHA-256 digest of project seed, stable event ID and purpose. Give the room its own stream. Exclude event time, list position and timeline revision.

**Proof** — Insert, reorder and retime a cue. Compare unaffected dry events and the room impulse response byte for byte. Audition the new mix against the original, document intentional differences and preserve both reference hashes. Use the reviewed new mix for R0.2.

### R0.2 · Cue playback

Consume exported integer positions or a matching fixture. Replace tests against literal start times with event IDs. Apply the offset rule above to each linked sound and automation point.

**Proof** — Move the reveal by half a second. All linked events move exactly 24,000 samples. The earlier tower passes, gate sounds and room response stay fixed. Check isolated events before reverb and master processing. Test negative offsets and half-sample ties.

### R0.3 · Composer

Represent motifs, harmony, tempo, phrasing and instrument assignments independently. Give composers a way to lock a phrase and vary the accompaniment with a seed.

**Proof** — Produce two arrangements of one motif. Repeat each render with the same seed and compare its note sequence. Audition both for a recognizable melody and a resolution on the target cue.

### R0.4 · Foley and ambience

Build procedural rain, droplet impacts, stream noise, wind and thunder for *The Last Drop*. Let event intensity, surface and duration control each sound. Render separate effects and ambience tracks.

**Proof** — Audition a quiet leaf, a falling drop and a stream impact without music. Confirm that each impact follows its cue and that sustained ambience has no audible loop boundary.

### R0.5 · Spatial audio

Use listener and source motion for stereo placement, distance attenuation, Doppler shift and propagation delay. Add underwater filtering and environment-specific reflections.

**Proof** — Reproduce *Windward's* right, left and right passes at 8, 11 and 14 seconds from a fixture, then repeat with Aether 0.4 paths validated by Director D0.3. Test a lightning cue at a specified distance and measure thunder delay in the waveform.

### R0.6 · Conductor

Map authored emotional changes to arrangement, orchestration and dynamics. Preserve locked motifs, cue times and deliberate silence as the score evolves.

**Proof** — Score the climb from storm to orbit two ways. Review both against the same picture and verify that the final reveal and silence remain aligned.

### R0.7 · Studio

Export music, effects, ambience and reverb stems alongside the mix. Record loudness, true peak, channel balance and tail length.

**Proof** — Sum four post-gain, pre-master float32 stems in float64. Target a maximum absolute difference of 0.000001 of full scale against the original float64 bus. Investigate larger errors using float64 comparison stems. Check clipping, tails and mono compatibility after encoding.

### R1.0 · Production

Deliver a reproducible *The Last Drop* soundtrack, stems, cue sheet, asset credits and stereo master.

**Proof** — Rebuild from a clean checkout using documented sample sources. Check duration and cue alignment against the approved timeline, then listen to the full encoded film on headphones and speakers.

## Scope

Keep surround output, learned composition models and a real-time backend outside the first offline release.

## Windward audio reference

At `1c6114c`, the 36-second stereo master at 48 kHz has SHA-256 `fce7100c46bd3b5d4f8bcea3ad3012eefefdf514696e01cbe8dac87c7362ae77` over interleaved signed 24-bit little-endian PCM. The WAV header is excluded. Run from the repository root after building the score.

```sh
ffmpeg -v error -i examples/windward/music/score.wav -f s24le - | shasum -a 256
uv run --frozen --project resonance resonance hash examples/windward/music/score.wav
```
