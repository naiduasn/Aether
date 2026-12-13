# Resonance · Sound roadmap

[All roadmaps](../../README.md#roadmaps)

**Current baseline — film-specific audio.** [Windward's score](../../examples/windward/music/score.py) already sequences orchestral samples, synthesizes effects and mixes a stereo master. Its arrangement and cue times live in one Python program. Resonance is a proposed standalone audio engine. All milestones below are planned.

**First priority — R0.1 Foundation.** Preserve the sound of *Windward* while separating its musical decisions from the reusable audio code. The score should render without Metal or a video render.

## Milestones

### R0.1 · Foundation

Extract sample loading, note playback, seeded synthesis, mixing, reverb and WAV export. Keep the arrangement, orchestration and instrument choices in the example. Record sample provenance and dependency versions with the build.

**Proof** — Rebuild the [original score](../../examples/windward/music/README.md) before and after extraction in the same environment. Compare decoded PCM samples and duration. Preserve the 36-second, 48 kHz, 24-bit stereo master and explain any intentional differences.

### R0.2 · Cue playback

Accept named cues from a small local fixture or an exported timeline. Convert cue times to sample positions once. Keep deliberate musical offsets separate from event timestamps.

**Proof** — Move the *Windward* reveal cue by half a second. Verify that its linked sounds move exactly 24,000 samples at 48 kHz and that unrelated sounds stay fixed.

### R0.3 · Composer

Represent motifs, harmony, tempo, phrasing and instrument assignments independently. Give composers a way to lock a phrase and vary the accompaniment with a seed.

**Proof** — Produce two arrangements of one motif. Repeat each render with the same seed and compare its note sequence. Audition both for a recognizable melody and a resolution on the target cue.

### R0.4 · Foley and ambience

Build procedural rain, droplet impacts, stream noise, wind and thunder for *The Last Drop*. Let event intensity, surface and duration control each sound. Render separate effects and ambience tracks.

**Proof** — Audition a quiet leaf, a falling drop and a stream impact without music. Confirm that each impact follows its cue and that sustained ambience has no audible loop boundary.

### R0.5 · Spatial audio

Use listener and source motion for stereo placement, distance attenuation, Doppler shift and propagation delay. Add underwater filtering and environment-specific reflections.

**Proof** — Reproduce *Windward's* right, left and right passes at 8, 11 and 14 seconds. Test a lightning cue with a specified source distance and verify the expected thunder delay in the waveform.

### R0.6 · Conductor

Map authored emotional changes to arrangement, orchestration and dynamics. Preserve locked motifs, cue times and deliberate silence as the score evolves.

**Proof** — Score the climb from storm to orbit two ways. Review both against the same picture and verify that the final reveal and silence remain aligned.

### R0.7 · Studio

Export music, effects, ambience and reverb stems alongside the mix. Record loudness, true peak, channel balance and tail length.

**Proof** — Recombine the stems before master processing and compare them with the original mix at that stage. Check the encoded soundtrack for clipping, abrupt tails and mono compatibility.

### R1.0 · Production

Deliver a reproducible *The Last Drop* soundtrack, stems, cue sheet, asset credits and stereo master.

**Proof** — Rebuild from a clean checkout using documented sample sources. Check duration and cue alignment against the approved timeline, then listen to the full encoded film on headphones and speakers.

## Scope

Resonance owns musical choices, synthesis, acoustic delays and mastering. It can consume timing and motion data independently of the renderer. Surround output, learned composition models and a dedicated real-time backend can wait until the offline workflow is proven.
