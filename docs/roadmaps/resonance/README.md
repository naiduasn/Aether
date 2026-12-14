# Resonance · Sound

[All roadmaps](../../../README.md#roadmaps)

**R0.3 Composer**

[Resonance](../../../resonance) is an offline Python package with a locked environment. [Windward's score](../../../examples/windward/music/score.py) uses it for loading, playback, synthesis, mixing, reverb and export. Each Windward event has a stable ID and draws from its own stream. `--streams legacy` still reproduces the original PCM. `score.py --timeline` plays a verified Director D0.4 export, so moving sunrise to 21.90 moves every linked sound by exactly 24,000 samples. The [composer](../../../resonance/src/resonance/composer.py) keeps a locked motif separate from harmony, tempo, phrasing and instruments. The [Last Drop water crossing](../../../examples/lastdrop/music.md) uses it to resolve two arrangements of one melody on sample 528,000. Whole-file normalization still affects the master. The [Lantern](../../../examples/lantern) engineering example reuses the package unchanged. R0.3 merged in #13.

**R0.4 Foley and ambience**

[foley.py](../../../resonance/src/resonance/foley.py) synthesizes droplet impacts on a leaf or water, leaf rustle, rain, a flowing stream, wind and thunder, with intensity, surface and duration controls and a random stream per event. [The Last Drop opening](../../../examples/lastdrop/foley.md) times a quiet leaf, the falling bead and its stream impact from the Cinema export, without music, and renders separate effects and ambience stems. R0.4 merged in #14.

**R0.5 Spatial audio**

[spatial.py](../../../resonance/src/resonance/spatial.py) places a mono source along exported paths. It handles stereo side, 1/r distance, Doppler, propagation delay, first-order reflections for each environment and a submerged listener's low-pass. [Windward's tower passes](../../../examples/windward/music/README.md#hear-the-towers-pass) now move right, left and right along Director D0.3's validated fixture. They move the same way along a CPU export of the film's own camera. D0.3's strict fixture refuses that export. Director's opt-in `windward.aether.1` profile accepts it, and the profile reports its camera crossing each tower 375, 2,943 and 3,686 samples after the authored cues. R0.5 merged in #16.

**R0.6 Conductor**

[conductor.py](../../../resonance/src/resonance/conductor.py) turns authored picture beats into arrangement, orchestration, dynamics and silence. [Ascent and Release](../../../examples/lastdrop/conductor.md) score Atmosphere's storm-to-orbit flight with the same locked motif over the same picture stream. Both land the final D at sample 2,648,000, when the planet's edge enters the frame. Each holds one second of silence before it, exact zero in PCM. Full-band stereo review remains open. R0.6 merged in #18.


**R0.7 Studio**

[studio.py](../../../resonance/src/resonance/studio.py) exports post-gain, pre-master music, effects, ambience and reverb stems as float32 WAVs beside a float64 bus, checks that they sum to it, rebuilds a mix from the files and measures loudness, true peak, balance, mono fold, clipping, tail and timing after encoding. [The Last Drop opening](../../../examples/lastdrop/foley.md#stems-for-the-editor) now has four independently adjustable stems. Raising effects by 6 dB leaves the other three files untouched. The stems sum within 3.24 × 10⁻⁸ of full scale. The mono model audition favours the original effects level. R0.7 merged in #20.

**R1.0 · Full-length preview**

[The Last Drop soundtrack](../../../examples/lastdrop/production.md) scores Aether 0.8's whole continuous minute from Integration's first-mix pack: four statements of the drop motif, Motion-driven Foley, camera-height ambience, thunder after the off-screen discharge, the exact hush and the horn on the limb. It delivers four stems, a 24-bit master, a cue sheet, credits and a dubbed film with Aether's picture stream unchanged. `--remix` rebuilds the master and film directly from the stems. Nobody has listened to it yet. Keep audio rendering independent of Metal.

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

[Director](../director/README.md) owns duration, sample rate and integer cue positions. Resonance owns musical offsets, propagation and mastering. Use local fixtures until Director's exports and [Aether's CPU motion paths](../aether/README.md) are available. As of R0.5, Resonance reads Director D0.3 paths and Aether knots only by linear interpolation. Aether evaluates curves and supplies the listener's right axis, and Director validates the paths and owns the clock.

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

**Known limits carried forward.** The master normalizes against the RMS of the complete file after a 0.32 s compression window, so any local edit changes the master gain of every frame, by up to 5,467 24-bit steps in the first second of *Windward* for the v1 edits. Compare edits before mastering, as R0.1a does. A per-sample gain or pan passed to `Mixer.add` must match the clip length exactly. `Mixer.play` computes the note length internally, as the shorter of the requested duration and the remaining sample, so a per-sample gain curve must already be cut to that length. Neither limit is changed here.

### R0.1a · Independent random streams

The original score shared one generator across notes, effects and the hall response, so skipping a note altered unrelated noise. [`stream(seed, event, purpose)`](../../../resonance/src/resonance/streams.py) now derives each generator from a versioned, length-prefixed SHA-256 digest of project seed, stable event ID and purpose. The room draws from `room.hall`/`impulse`. Event time, list position, timeline revision, Python `hash()`, paths and shared draw counts are excluded. IDs and orchestration stay in the [score](../../../examples/windward/music/score.py).

**Proof** — [edits.py](../../../examples/windward/music/edits.py) inserts, removes, reorders and retimes one real Windward cue and hashes each event's isolated pre-master contribution and the room impulse response.

| Edit | Legacy: unrelated events changed | Legacy room | v1: unrelated events changed | v1 room |
| --- | --- | --- | --- | --- |
| Insert a light hit at 12.75 s | 79 of 541 | changed | 0 of 541 | identical |
| Remove the light hit at 13.5 s | 77 of 540 | changed | 0 of 540 | identical |
| Move the first drum row to the end | 12 of 541 | identical | 0 of 541, whole PCM identical | identical |
| Start bar E 0.3 s later | 329 of 516 | changed | 0 of 516 | identical |

With v1, the summed pre-master mix differs by less than one 24-bit step before each edit begins; the residue is FFT convolution roundoff. After the edit, reverb tails and the whole-file master gain spread differences as expected. The tests also move the closing chord to the top of the table. All 541 isolated events and the room response remain identical. The comparison counts any missing unrelated event as a change.

**What moves with a cue.** Delaying bar E by 0.3 s pushes two grid steps into the gate hush. The other 23 events retain all 27 of their original contributions, each exactly 14,400 samples later. Keep the [performance IDs](../../../examples/windward/music/README.md#stable-performance-ids) stable when connecting Director.

**Room decision.** At equal gain, the v1 impulse response produces a louder diffuse tail. The wet bus rises 1.68 dB RMS overall and about 2.4 dB in the 125–500 Hz band. The review found a 0.38 dB standard deviation across 150 additional room draws with a fixed v1 send. The two reference rooms are near opposite ends of that range. Dry music and effects change by only 0.02 dB.

Use a fixed return gain of **0.618 for v1** and **0.75 for legacy**. This preserves the seed, brings the full-cue reverb contribution to 0.0032 dB RMS above the original and avoids recalibrating the room on each edit. It leaves differences in timbre, timing jitter and noise texture. The original and v1 masters measure −13.8 and −13.9 LUFS respectively, both at −1.3 dBTP. Loudness range rises from 6.6 to 7.4 LU.

**Listening scope.** The orchestrator compared unlabeled excerpts from the original and both v1 settings using 48 kHz stereo sources and reviewed the complete adjusted cue in sections. The piano, gate hush and final decay remained clear at 0.618. This model audition establishes an engineering reference for R0.2. Human playback review remains open for the film mix. [Compare the four scenes](../../../examples/windward/music/README.md#compare-the-mixes).

### R0.2 · Cue playback

Consume exported integer positions or a matching fixture. Replace tests against literal start times with event IDs. Apply the offset rule above to each linked sound and automation point.

**Proof** — Move the reveal by half a second. All linked events move exactly 24,000 samples. The earlier tower passes, gate sounds and room response stay fixed. Check isolated events before reverb and master processing. Test negative offsets and half-sample ties.

**Result.** [sunrise.py](../../../examples/windward/music/sunrise.py) exports 21.40 and 21.90 with Director's own command and renders both through `score.py`'s timeline path. See [Play a Director export](../../../examples/windward/music/README.md#play-a-director-export).

- Director's reader verifies the manifest, hashes, revision and resolved inputs. The four warnings of the 21.90 cut are refused until `--review` names revision `bbfc9861…`, then printed and played as exported. An unsupported clock, a missing or retyped cue, a span that disagrees with the score's bar length and a tampered or stale export are refused before rendering.
- All 40 linked events (48 contributions) and the seven bound knots move exactly 24,000 samples. All 501 other events, including the tower passes and the gate, and the room impulse response are identical. The grid still starts 1,200 samples and the crash 480 samples before sunrise.
- Before the first changed automation ramp, at sample 986,400, the pre-master mixes differ by at most 2.3 × 10⁻¹². The master's whole-file gain then spreads the change, by up to 18,184 24-bit steps in the first second.
- `resonance.At` holds an exact sample and a signed musical offset that is rounded once, ties to even. Director's offsets arrive already rounded in its samples. Orchestration now follows bar IDs and roles, so moving the reveal row no longer drops the 25 ms grid lead or adds six violas, and the default and legacy hashes are unchanged.

**Limits.** The score supports only Windward's 36 s, 48 kHz clock and its current cue set. Events Director does not export keep authored seconds. Master gain is still whole-file. The reveal clips were compared by level and timing only. Human playback review of the overlaps the edit creates remains open.

### R0.3 · Composer

Represent motifs, harmony, tempo, phrasing and instrument assignments independently. Give composers a way to lock a phrase and vary the accompaniment with a seed.

**Proof**: Produce two arrangements of one motif. Repeat each render with the same seed and compare its note sequence. Audition both for a recognizable melody and a resolution on the target cue.

**Result.** [composer.py](../../../resonance/src/resonance/composer.py) adds `Motif`, `Harmony`, `Tempo`, `Phrasing`, `Voice` and `Arrangement`. A score previously placed each note in seconds and had no way to change the accompaniment without risking the melody. Now a phrase is locked by digest. Its beats are exact fractions mapped through `Tempo` to an integer cue sample, and a seed changes only the accompaniment. See [The Last Drop water crossing](../../../examples/lastdrop/music.md).

- `Motif(..., lock=digest)` refuses any changed pitch, onset or length. Leaf, at 72 bpm with a piano melody, and Stream, at 96 bpm with a horn melody, play the same 11 notes over different harmony, phrasing and instruments.
- Both arrangements pin beat 8 to the provisional centre crossing, sample 528,000 at 48 kHz. Every resolution note in all four renders is scheduled at exactly 528,000. The beat-8 group reaches −20 dB relative to peak RMS after 97–861 samples. The isolated melody takes 97 samples on piano and 3,809 on horn. The loudest pitch class changes from C♯ or E before the cue to D afterward, and the D-major triad accounts for 0.80–0.91 of the 65–2,100 Hz energy.
- Repeating a render with the same seed gives an identical note sequence and identical pre-master float64 PCM. With seed 2, all 11 melody notes and their isolated dry audio are bit-identical. In Leaf, 44 of 69 accompaniment notes change pitch. In Stream, 45 of 84 shared notes do. Another 12 piano-drop positions play in only one take. Reharmonizing a chord in place changes only that chord's accompaniment, as package tests confirm without instruments.
- None of the four masters has a sample at full scale. Each is 768,000 frames. Loudness is −15.3 to −15.4 LUFS, true peak is −2.0 to −4.7 dBTP and the last 100 ms is below −88 dBFS. Matched −18 LUFS AAC clips decode to 16.000 s.

**Limits.** The centre crossing at 11 s is illustrative until Director exports *The Last Drop*. A 16 kHz mono model audition of all four takes found the motif recognizable and the cadence resolved in both arrangements. Leaf gives the clearer crossing. See the [listening notes](../../../examples/lastdrop/music.md#listening-notes). Full-band stereo and human film review remain open. The master still normalizes the whole file.

### R0.4 · Foley and ambience

Build procedural rain, droplet impacts, stream noise, wind and thunder for *The Last Drop*. Let event intensity, surface and duration control each sound. Render separate effects and ambience tracks.

**Proof** — Audition a quiet leaf, a falling drop and a stream impact without music. Confirm that each impact follows its cue and that sustained ambience has no audible loop boundary.

**Engineering result.** Previously a sound could be placed only as a sampled instrument note or by hand-written synthesis in a score, and nothing marked the bead's first contact with the water. Now [foley.py](../../../resonance/src/resonance/foley.py) supplies `impact(surface="leaf" | "water")`, `rustle`, `rain`, `flow`, `wind` and `thunder`. [The Last Drop opening](../../../examples/lastdrop/foley.md) reads its cues from the Cinema export: leaf release at sample 384,000, first underside contact at 518,000 and the centre crossing at 528,000, which stays with the music.

- The impact's first nonzero sample is 518,000 with seeds 1 and 2. It reaches −20 dB of its peak within 6 samples. Decoded from 24-bit WAV and from AAC, it crosses a quarter of its peak at 518,002, as in the float64 stem. The leaf sounds from 384,001.
- Raising the impact's intensity from 0.6 to 1.0 changes only samples 518,000–532,399. The other five events, the ambience stem and the rest of the mix are bit-identical. The splash rises about 9 dB in 6–16 kHz.
- Repeat renders are identical, and seed 2 changes all six events without moving a cue. The stream and breeze are unlooped. Their largest autocorrelation from 0.1 s to 7.2 s of lag is at most 0.019, while a 4 s loop control scores 0.72. Float32 stems recombine within 6.15 × 10⁻⁹. No sample reaches full scale.
- Added to Leaf seed 1 at film level, the impact raises the 2–16 kHz level from −52.7 to −32.7 dBFS in the 50 ms after contact. The measurement filters the full track before taking the window RMS. The approximately 20 dB rise depends on that filter's skirts. Run forward and backward, the order-6 Butterworth band is 6.02 dB down at 2 and 16 kHz and still passes −40.8 dB at 1,414 Hz, so another band filter would report a different rise. The Foley stays 31 dB below the music from 200 Hz to 5 kHz as it lands. Loudness, true peak and stereo balance change by at most 0.1 dB.

**Limits.** The cues are provisional. The fall eases to a stop and the first visible ring trails the splash by six frames. The effects use fixed panning without reverb. A 16 kHz mono model [audition](../../../examples/lastdrop/foley.md#listening) found the impact distinct from the piano and no audible loop boundary. That audition could not judge stereo balance or the exposed splash energy above 8 kHz. Stereo playback review remains open for the film. The contact and first-ring timing carry forward as provisional into R0.5. Rain, wind and thunder are heard in a separate palette because they would crowd the quiet opening.

### R0.5 · Spatial audio

Use listener and source motion for stereo placement, distance attenuation, Doppler shift and propagation delay. Add underwater filtering and environment-specific reflections.

**Proof** — Reproduce *Windward's* right, left and right passes at 8, 11 and 14 seconds from a fixture, then repeat with Aether 0.4 paths validated by Director D0.3. Test a lightning cue at a specified distance and measure thunder delay in the waveform.

**Decision.** Keep D0.3 as the strict fixture check. For the film path, accept Director’s separate `windward.aether.1` profile in place of the planned D0.3 check. The camera crosses each tower after the authored cue. Keeping those times distinct preserves both the picture and the score.

**Result.** Before this phase a pass was a drawn pan, level and pitch curve, and nothing knew where the camera or tower was. Now `place(x, start, source, listener)` solves each output sample's retarded time, τ = t − |S(τ) − L(t)| / c. The delay is applied there once, and Doppler follows from it for a moving source, listener or both. Gain is reference / max(r, reference), unity inside the reference distance. Pan projects onto the listener's right axis with Mixer's constant-power law. Reflections are image sources through the same solver. A still source gets a whole-sample delay rounded once, ties to even. See [Hear the towers pass](../../../examples/windward/music/README.md#hear-the-towers-pass).

- **Fixture.** `score.render(spatial=...)` reads Director D0.3's export through Director's own reader. Measured right minus left at each cue is +9.17, −9.28 and +9.17 dB against +9.18, −9.29 and +9.18 dB from the pan law. A 1 kHz reference through the same paths reads 1020.414 and 979.593 Hz 1 s either side of the first pass, against 1020.412 and 979.588 Hz. Its pitch crosses 1 kHz within 12 samples of 384,000, 528,000 and 672,000. Level rises within 0.03 dB of 11 m / max(r, 11 m); towers 1 and 3 pass at 10.2 m, so their gain is flat at unity for 0.825 s near each pass. All 757 other contributions, keyed by event, bus and first sample, are bit-identical. Repeats are identical. Without `spatial` all four reference hashes are unchanged.
- **Aether.** [paths.cpp](../../../examples/windward/paths.cpp) evaluates the shader's camera, towers, z-plane crossings and closest approaches on the CPU with `engine/cinema.hpp`. It pins the three shader files, `cinema.hpp` and `paths.cpp` itself, and names its own frame, `windward.world.x-right.y-up.z-forward`.
  - **Before.** Strict D0.3 still refuses the integer view: `pass.tower.2: camera at z=-213 expected at 11 s, got no knot`. Pass 1 got through only by integer rounding (camera z −281.06, tower −280.9). At 11 s the camera trails the glider by 7.38 m.
  - **After.** Director's second, opt-in validation profile [`windward.aether.1`](../../../director/windward_aether.py) checks the full-precision export that the render reads. It checks the knots, right axes, frame, source pins, timeline, tower IDs and sides, and holds each scored cue to D0.3's 8, 11 and 14 s so a re-stamped, moved cue is refused. A cubic through four knots finds each crossing; Aether's must agree within 0.01 sample, clear the rounding boundary and round to the independently pinned samples 384,375, 530,943 and 675,686. Distances and signed right-axis offsets at the crossings match pins within 5 mm. Score anchors, crossings and the later closest approaches stay separate. The stamped payload, parsed from the bytes it hashed, feeds the render.
  - Authored times, camera, towers and hashes are unchanged by direction.
  - Rendered in open air like the fixture, right minus left at the cues is +8.28, −7.34 and +7.43 dB against +8.31, −7.33 and +7.51 dB from the pan law. Doppler on the reference matches within 0.15 Hz at 23–25 m/s.
  - A separate open-air-versus-sea control shows the sweep heard on tower 2 is the sea reflection's moving comb, not Doppler. The deepest notches lie within 10% of odd multiples of c / 2Δ.
- **Lightning.** A click 42.88571875 m away, scheduled on Director's flash sample 240,002, first sounds at 246,004, which is Director's `arrival_sample`. Rounding the summed time would give 246,003. Applying the delay twice would give 252,006. Thunder first sounds one sample later, at its own first nonzero sample.
- **Media and limits of speed.** Under water sound travels at 1,481 m/s. The surface reflects with inverted sign, the bottom softly, and a 1 kHz low-pass serves as a film convention. R0.4's contact arrives after 19 samples instead of 82, and its centroid falls from 3,400 to 898 Hz. Paths faster than half the medium's speed of sound are refused. The Last Drop's orbital camera, at 8.9 × 10⁶ m/s, never reaches the Doppler model.
- Windward clips are matched to −18 LUFS on a float probe and measure −18.0 to −18.1 LUFS after encoding. The first version measured a clipped 24-bit probe and missed by about 2 dB. Windward clips fold to mono within 0.4–0.7 dB. The underwater comparison measures −25.7 LUFS after encoding and folds by 1.2 dB. No sample reaches full scale, and The highest AAC true peak is −0.8 dBTP in the isolated tower passes.
- `place` refuses malformed knots, nonfinite or nonpositive parameters, a bad medium speed, a cutoff above Nyquist, and a zero right axis or one that passes through zero between knots. A single sample read between output samples is split across them, not dropped.

**Limits.** These are modeled approximations: point sources, 1/r with a chosen unity distance, no air absorption, level-only panning without interaural delay or front/back cues, first-order planes with assumed coefficients and a still medium. Fractional delays are read by linear interpolation, which rolls off highs (3 dB at 12 kHz at a half-sample position). The speed limit applies to a whole path. The fixture is illustrative. The real path's crossings trail the authored cues by direction, and the profile reports this without reconciling it. The profile is Windward-only. Director checks the structure of every knot and compares geometry with independent measurements around the three crossings. Elsewhere it trusts Aether’s exporter and declared source hashes. A modified export can still contain detours or gradual rolls between passes. The closest knot must follow the crossing interval, be a local distance minimum and be nearer than the crossing. Aether reports `closest_sample`. Director bounds the time to within one knot (1,000 samples) of that minimum. The sea coefficient is assumed, and its moving comb is audible. The Last Drop opening keeps its fixed pans, and its contact and ring timing are still provisional. A 16 kHz mono model audition found the sea reflection most apparent on the second tower. Open air keeps that sweep out of the path comparison. Human full-band stereo review on headphones and speakers remains open.

### R0.6 · Conductor

Map authored emotional changes to arrangement, orchestration and dynamics. Preserve locked motifs, cue times and deliberate silence as the score evolves.

**Proof** — Score the climb from storm to orbit two ways. Review both against the same picture and verify that the final reveal and silence remain aligned.

**Result.** Composer already supported beat-based dynamics. [R0.3’s Leaf control](../../../examples/lastdrop/conductor.md#before-and-after) starts 5.15 s into the excerpt and plays through the intended pause. Conductor adds instrument changes keyed to five camera events, a held pause before the reveal and an exact PCM silence that also cuts the hall tail. Director’s `Clock` converts Cinema’s camera knots to samples.

- **Two scores.** In equal 32,000-frame windows of pre-master audio, the 66 bpm Ascent rises 20.5 dB from storm to space. Its horn enters at 46.4 s. The 84 bpm Release drops the brass at breakthrough and brings in piano at 47.95 s. Its reveal begins 3.6 dB below the storm and 1.0 dB above the phrase before the fade. Both keep the same 11 melody rows and schedule the final D at sample 2,648,000. The Ascent piano accent depends on the seed.
- **Silence.** Each note plays into its own segment's mixer. `hush()` fades each segment to exact zero over 12,000 samples and bounds it on both sides, so no note or reverb tail crosses the silence. The window is all zeros in the pre-master and in the decoded 24-bit master for both scores and both seeds. AAC does not keep it. An FFmpeg f32le decode of the preview movies finds 1,088 nonzero stereo frames in [680,000, 728,000) of the clip. Their peaks are −108.4 dBFS in Ascent and −81.3 dBFS in Release. Only the interior, trimmed by 1,024 samples at each edge, decodes to zero.
- **Isolation and refusals.** Re-orchestrating Release’s space changes 11 of 65 contributions, all in that section. Editing its level also changes the preceding ramp. The melody checks protect onsets. A later fade or silence can still shorten a note. Rows report requested lengths and every earlier reference hash is unchanged.
- The A/B movies share one half-size picture stream with identical `framemd5` digests. Each soundtrack is matched to −18.0 LUFS and decodes to 20.000 s, with a true peak of −5.0 dBTP or lower.

**Listening review.** In a 16 kHz mono model audition with picture frames checked around the cues, the pause gave Ascent’s horn a clear entrance as the limb appeared. Release’s sudden thinning at cloud breakthrough and return to piano recall the opening. Try Ascent for the orbital finish. Review horn balance and the timing of the reveal against the complete film in stereo. Dynamics are set per note and the master still normalizes the whole file. This comparison retains Cinema cues. Integration now supplies the provisional Director timeline for the full film.

### R0.7 · Studio

Export music, effects, ambience and reverb stems alongside the mix. Record loudness, true peak, channel balance and tail length.

**Proof** — Sum four post-gain, pre-master float32 stems in float64. Target a maximum absolute difference of 0.000001 of full scale against the original float64 bus. Investigate larger errors using float64 comparison stems. Check clipping, tails and mono compatibility after encoding.

**Result.** R0.4 already supplied effects and ambience alongside [Foley with Leaf](../../../examples/lastdrop/proof/foley-leaf-seed1.mp4). The piano and hall return shared one mastered track. Now `studio.export` writes each department's post-gain, pre-master bus as a float32 WAV and the bus itself as float64, then reads the files back and compares the sum. `studio.remix` rebuilds a mix from stem files alone, and `studio.check` and `resonance check FILE` report what an editor needs to trust a stem or an encode. See [Stems for the editor](../../../examples/lastdrop/foley.md#stems-for-the-editor).

- **Material.** [studio.py](../../../examples/lastdrop/studio.py) reuses R0.3's *Leaf* seed 1, R0.4's opening Foley and R0.3's 384-frame clay picture. The initial export renders the existing music and Foley once. The remix reads only WAVs. The effects and ambience stems keep R0.4's float64 hashes. Music and reverb are *Leaf*'s dry and hall buses under its pre-master gains, scaled −0.05 dB to R0.4's clip level by least squares. Every reference hash, locked motif, silence and earlier proof is unchanged. `cue.render` now also returns the two stems, and its pre-master arithmetic is untouched.
- **Sum.** The four float32 stem files summed in float64 differ from the original float64 bus by at most **3.24 × 10⁻⁸** of full scale, against a target of 1 × 10⁻⁶. Summing the float64 stems in memory gives 3.3 × 10⁻¹⁶. The remaining error is float32 rounding, at most 2.98 × 10⁻⁸ in a single stem. Over tolerance, `export` writes float64 comparison stems and reports the worst frame and channel. A test exercises that path with a contribution that no stem carries.
- **One stem, no resynthesis.** B rebuilds the same files with the effects stem raised 6 dB. B − A matches (10^(6/20) − 1) × the effects file within 8.3 × 10⁻¹⁷. Only frames 1–532,399, the span of the effects stem, change. The contact peak rises from −15.63 to −9.63 dBFS, and the 2–16 kHz band in the 50 ms after contact rises from −32.7 to −26.7 dBFS. The music stem stays unchanged. Both mixes measure −17.9 LUFS.
- **Director positions.** Release, contact and the impact marker go through Director's `Clock` for *The Last Drop* to samples 384,000, 518,000 and 528,000 (frames 192, 259 and 264). These are the historical clay cues. The [Integration timeline](../../../director/lastdrop.json) puts both first contact and piano at sample 526,000, with the centroid still crossing at 528,000. Rebuild the stems for that cut.
- **After encoding.** For A, B, the A/B excerpt and each stem, the measurements cover 24-bit PCM and 128 kb/s AAC. AAC loudness stays within 0.1 LU of PCM, and true peak within 0.4 dB. No PCM or AAC sample reaches full scale. True peaks are −2.0 dBTP or lower, mono folds lose 0–2.7 dB, and every decode lags its source by 0 samples. In the AAC effects stem, the contact reaches a quarter of its peak 2 samples after 518,000, as in float64. The two movies share the picture’s `framemd5` and decode to 768,000 audio frames. The PCM mixes are identical after the effects finish. Separate AAC encodes still differ by up to −32.42 dBFS there.
- **Tails.** At −60 dB relative to each stem’s peak, reverb outlasts the music by 0.36 s. Reverb and ambience peak at −91.9 and −35.2 dBFS respectively in the final 100 ms. The 20 ms ambience fade ends at zero in the WAV. Its decoded AAC copy ends at −68.36 dBFS. Carry it across the 16 s edit in the full film.
- The proof takes about 16 s with encoding on an Apple M2. One export writes 35 MiB: four 5.9 MiB float32 stems and an 11.7 MiB float64 bus. The clips bring the folder to about 70 MiB. The committed proof media total 4.0 MB.

**Limits.** The A/B mix is unmastered. `master()` still normalizes the whole file, so mastering after a stem change would move every frame. The bus is not R0.4's baked track: R0.4 mastered *Leaf* before adding the Foley, and the two differ by −27.3 dB RMS, up to 0.197 on the landing chord. The reverb stem holds only the music's hall because the Foley has no send. A shared room would need a per-department send or a reverb stem per department. Tails are measured relative to each stem's own peak. Loudness and true peak come from FFmpeg's `ebur128`. `resonance check` preserves the source rate and channel count and counts both endpoints for full-width linear PCM, FLAC and ALAC with known precision. See the [codec limits](../../../resonance/README.md#environment). Stereo-only measures are null on other layouts. Only the opening has stems so far. The climb's scores and *Windward* still deliver one mix.

**Listening.** No human listening review is recorded for Studio or Conductor. A 16 kHz mono model audition favoured A. In B, the extra 6 dB made the splash sound like a sharp click. Check the new Motion contact against the piano, the ambience transition, the high end and the stereo balance on headphones and speakers before mastering.

### R1.0 · Production

Deliver a reproducible *The Last Drop* soundtrack, stems, cue sheet, asset credits and stereo master.

For synchronization, report normalized correlation strength alongside offset and reject unrelated clips. Check the production WAV at its declared precision and flag unsupported codecs or mismatched storage and valid bit depths before relying on endpoint counts.

**Proof** — Rebuild from a clean checkout using documented sample sources. Check duration and cue alignment against the approved timeline, then listen to the full encoded film on headphones and speakers.

**Preview result.** Until now the repository could score the leaf opening for 16 s on clay cues and the climb for 20 s, and nothing covered 16–40 s. [production.py](../../../examples/lastdrop/production.py) renders the whole minute on the CPU in about 8 s, and the full proof takes about 35 s. See [The Last Drop soundtrack](../../../examples/lastdrop/production.md).

- **Timeline.** Every position comes from Aether 0.8's [first-mix pack](../../../examples/integration/proof/sound.json), checked against the pinned timeline and file hashes. Local builds also run Integration’s handoff reader. The pack is pinned by `sound.json` hash and Director revision `6bcaaee8…`. Each bound cue is checked against Director's export, and a stale or edited pack is refused. Leaf seed 1's final D and the splash share sample 526,000; the centroid at 528,000 stays separate. River's violins enter on the World join at 864,000. Valley's cellos land on B minor at the storm, 1,920,000. Thunder is scheduled at the discharge, and the 72,000-sample delay is applied once. Its quiet precursor starts at 1,992,000 and the main rumble rises about 400 ms later. Ascent, which matches R0.6 within 2.2 × 10⁻¹⁶, puts the horn's final D on the reveal at 2,648,000. Foley follows Motion's checked trajectory at R0.4's original effects gain. Ambience follows the camera's height.
- **Delivery.** The four float32 stems sum to the float64 bus within 3.47 × 10⁻⁸. One linear master gain gives −18.0 LUFS and −2.8 dBTP in full-width 24-bit PCM, checked with `check_file(pcm_bits=24)`. The hush is exact zero in every stem and in the decoded master. The AAC decodes keep 2,880,000 frames. Windows at 0.5, 25 and 58 s each match at offset 0 with normalized strength of at least 0.998862. No drift was measured at those points. An unrelated window was refused. Both joins passed the sample-step comparison. The dubbed film's picture `framemd5` equals the source's.
- **Studio carry-forwards.** `studio.match` reports the normalized correlation strength and refuses weak, inverted or out-of-window matches. `wav_format` reads storage and valid bits from the WAV header. `check_file` names the codec and whether endpoints can be counted, and with `pcm_bits` it refuses anything but full-width linear PCM at that precision. `lag` is unchanged.
- **Matched demonstration.** On one picture excerpt from 9 to 21 s, with identical gain staging, the earlier material lands the splash 8,000 samples early and the D 2,000 samples late against frame 263. It then falls to digital silence through the World join. The production lands both on the contact and carries the river and violins through the join.

**Remix checks.** Compare each stem’s decoded samples and the master PCM with the committed reference before accepting edits. An equal and opposite change in two stems can preserve their sum and still change the next remix. Reject PCM remixes above −1.5 dBTP before replacing an audition.

**Limits.** Nobody has auditioned the complete soundtrack. The pack and timeline remain provisional. Listen on headphones and speakers against the approved cut before closing R1.0. Check the perceived thunder delay, opening Foley and stereo balance. The master has no limiter. Ambience panning is fixed and its level follows height only. Float stem file hashes carry a PEAK timestamp, so compare rebuilds by the audio hashes in the report.

## Scope

Keep surround output, learned composition models and a real-time backend outside the first offline release.

## Windward audio reference

Hashes are SHA-256 over interleaved signed 24-bit little-endian PCM of the 36-second 48 kHz stereo master, 1,728,000 frames. The WAV header is excluded.

| Version | Command, from `examples/windward/music` | SHA-256 |
| --- | --- | --- |
| Original, since `1c6114c` | `score.py --streams legacy` | `fce7100c46bd3b5d4f8bcea3ad3012eefefdf514696e01cbe8dac87c7362ae77` |
| Stream contract v1, R0.1a | `score.py` | `489170b9d2a7691fb51f599f8a9b44490d5c452bec2be00740fd9b2c3f76e7e8` |
| Director baseline export, R0.2 | `score.py --timeline DIR` | `41039cf37384d0dbffe938557000b56cec68132f42988dbeeb9f233bf62918fc` |
| Sunrise at 21.90, R0.2 | `score.py --timeline DIR --review bbfc9861…` | `84794878e651d6c2d9cfe5b65d78df60a8a95f0f57894362d45bbb73d3276aa4` |

Run from the repository root after building the score.

```sh
ffmpeg -v error -i examples/windward/music/score.wav -f s24le - | shasum -a 256
uv run --frozen --project resonance resonance hash examples/windward/music/score.wav
```
