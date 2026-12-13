# The Last Drop · Music for the water crossing

An original eleven-note motif in two arrangements built with the [Resonance composer](../../resonance/src/resonance/composer.py). Both schedule the final D as the bead’s centre reaches the water in the [clay preview](README.md#motion-handoff), at **sample 528,000 (11 s at 48 kHz)**. The underside first reaches the water on the exported grid five frames earlier. This timing is provisional and illustrative until Director exports *The Last Drop*. Both arrangements use one locked melody. A seed changes only the accompaniment.

[Watch Leaf](proof/leaf.mp4) or [watch Stream](proof/stream.mp4). Both play seed 1 over the same first 384 frames of the camera move. Compare the leap to D as the bead moves, then listen for the final D as it sinks and the rings appear.

| Arrangement | Seed 1 | Seed 2 |
| --- | --- | --- |
| **Leaf** · piano, violas and cello at 72 bpm | [lastdrop-leaf-seed1.m4a](proof/lastdrop-leaf-seed1.m4a) | [lastdrop-leaf-seed2.m4a](proof/lastdrop-leaf-seed2.m4a) |
| **Stream** · horn, spiccato celli, high violins and piano at 96 bpm | [lastdrop-stream-seed1.m4a](proof/lastdrop-stream-seed1.m4a) | [lastdrop-stream-seed2.m4a](proof/lastdrop-stream-seed2.m4a) |

Each clip covers the same 16 seconds of film time, from 0 to 16 s. The music enters near 1.0 s and the final chord starts at 11.000 s. Its tail decays below −80 dBFS before the clip ends. The clips have 20 ms edge fades and are matched to −18 LUFS before AAC encoding at 128 kb/s. The two videos are second-generation clay previews without Foley.

## Listening notes

A model audition covered the audio from both preview movies and both seed 2 clips as 16 kHz mono downmixes. The repeated opening notes, leap and descending answer remain recognizable across both tempos. Leaf’s exposed piano gives the clearest cue at the crossing. In Stream the repeated cello strokes compete with the horn’s first notes, then the horn opens up over the rings. The final chord feels settled in both. Keep the horn on the beat so it swells into the ripples. Leaf seed 1 is the preferred opening for the next sound comparison. This model audition covers the musical example only. Human review remains open for the film. Leaf seed 1’s stereo balance needs human listening: its right channel measures 0.95 dB louder in RMS, with an inter-channel correlation of 0.38 and a 1.6 dB loss when folded to mono ([foley-report.json](proof/foley-report.json)). [Foley for the opening](foley.md) adds sound effects under this take.

## The motif

Two repeated drops on A, a leap to D, then a descent through F♯ and E to the leading tone C♯ and home to D. The motif is written in beats and semitones above the tonic, and the arrangement supplies the key.

| Beat | 0 | ½ | 1 | 2½ | 3 | 4 | 5 | 5½ | 6 | 7½ | **8** |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Note in D | A4 | A4 | D5 | C♯5 | A4 | F♯4 | G4 | F♯4 | E4 | C♯4 | **D4** |
| Beats | ½ | ½ | 1½ | ½ | 1 | 1 | ½ | ½ | 1½ | ½ | 4 |

`Motif("drop", rows, lock="4cf7119a…")` refuses to build if any pitch, onset or length changes. The lock checks the supplied rows at construction. They are immutable. The composer can still supply a new motif, change the tonic or choose a different performance. Leaf and Stream use the following settings.

| | Leaf | Stream |
| --- | --- | --- |
| Harmony | Intro G△7, Asus4. Motif I, V⁶, vi, IV△7, ii7, V7, I | Intro vi, IV△7, vi, Vsus4. Motif vi7, IV△7, ii7, Vsus4, V7, I |
| Tempo | 72 bpm, 40,000 samples per beat, motif from sample 208,000 | 96 bpm, 30,000 samples per beat, motif from sample 288,000 |
| Melody | Piano, dry and close | Horn with a slow attack |
| Accompaniment | Piano arpeggios in eighths, a three-voice viola pad and cello roots | Spiccato cello eighths, a high violin pad, a cello pedal and sparse high piano drops |
| Phrasing | Arpeggios sustain 1.8× and swell toward beat 6 | Spiccato plays 50% length with 1.25× downbeat accents |

Both arrangements start at sample 48,000, so the Leaf intro is one bar and the Stream intro is two. `Tempo(bpm, CONTACT, cue_beat=8)` pins beat 8 to sample 528,000. It places every other beat as an exact signed offset, rounded once, with ties to even. Accompaniment notes on beat 8 are not humanized, so every resolution note is scheduled at exactly 528,000.

## Proof

Run from this directory after `make score` has fetched Windward's instruments. It takes about 10 seconds.

```sh
uv run --frozen --project ../../resonance python prove.py --clips out > out-report.json
uv run --frozen --project ../../resonance python cue.py stream --seed 2 --out out/stream-2.wav
ffmpeg -v error -xerror -i proof/journey.mp4 -frames:v 384 -an -c:v libx264 -threads 2 -crf 16 -preset fast out/opening.mp4
for version in leaf stream; do
  ffmpeg -v error -xerror -i out/opening.mp4 -i "out/lastdrop-$version-seed1.m4a" -map 0:v:0 -map 1:a:0 -c copy -movflags +faststart "out/$version.mp4"
done
```

`prove.py` renders each arrangement twice with seed 1 and twice with seed 2. It compares the note sequence and every isolated dry contribution before reverb and mastering. [proof/report.json](proof/report.json) is its output. [proof/notes.csv](proof/notes.csv) lists every performed note with its stable ID, beat, MIDI pitch, start sample and velocity.

| Measurement | Leaf 1 | Leaf 2 | Stream 1 | Stream 2 |
| --- | --- | --- | --- | --- |
| Notes | 80 | 80 | 100 | 102 |
| Note sequence and pre-master PCM after a repeat | identical | identical | identical | identical |
| Resolution notes scheduled at 528,000 | 6 of 6 | 6 of 6 | 7 of 7 | 6 of 6 |
| All beat-8 notes, samples to −20 dB | 98 | 97 | 306 | 861 |
| Final melody D alone, samples to −20 dB | 97 | 97 | 3,809 | 3,809 |
| Final melody D alone, samples to −6 dB | 364 | 364 | 6,108 | 6,108 |
| Final melody D alone, samples to peak RMS | 1,227 | 1,227 | 8,743 | 8,743 |
| Loudest pitch class, 0.75 s before → 0.05–0.8 s after | C♯ → D | C♯ → D | E → D | E → D |
| D-major triad share of 65–2,100 Hz energy after the cue | 0.81 | 0.80 | 0.89 | 0.91 |
| Dry accompaniment alone, D-major triad share after the cue | 0.578 | 0.565 | 0.825 | 0.784 |
| Melody over accompaniment, dry RMS from motif start to 12 s | +7.5 dB | +7.5 dB | +6.6 dB | +7.1 dB |
| Pre-master peak | −2.0 dBFS | −2.5 dBFS | −3.5 dBFS | −4.2 dBFS |
| Master loudness and true peak | −15.4 LUFS, −2.0 dBTP | −15.4 LUFS, −2.2 dBTP | −15.4 LUFS, −4.2 dBTP | −15.3 LUFS, −4.7 dBTP |
| Samples at full scale, pre-master and master | 0 | 0 | 0 | 0 |
| First and last sample above −100 dBFS | 47,101 · 764,608 | 47,219 · 764,542 | 48,025 · 758,485 | 48,238 · 758,413 |

Every master is 768,000 frames, and each AAC clip decodes to 16.000 s. For each isolated dry signal we measure the louder channel at each sample, take a centred 5 ms RMS and report offsets relative to the cue at fractions of that signal’s peak RMS. The first nonzero sample of the isolated final D is 528,001 in all four takes. Leaf’s piano reaches −20 dB in under 5 ms. The centred window looks ahead 2.5 ms, so this figure, 97 samples, can read earlier than the piano’s audible attack. Stream’s horn reaches it after 79 ms, reaches −6 dB after 127 ms and peaks after 182 ms. In Stream the group reaches −20 dB before the horn, especially with seed 1’s extra piano drop on beat 8. These thresholds describe how the sound builds. Perceived timing requires listening.

The full mix emphasizes the locked melody. In the isolated dry accompaniment, A is the strongest pitch class in Leaf seed 2 and D leads the other three takes. Chroma alone cannot establish whether the cadence feels resolved.

**Seed 1 compared with seed 2.** In both arrangements, all 11 melody notes, their performed samples and velocities, and their isolated dry audio are bit-identical. In Leaf, 44 of 69 accompaniment notes change pitch, and every accompaniment note changes timing or velocity. In Stream, 45 of 84 shared accompaniment notes change pitch and all 84 change performance. Four piano-drop positions sound under both seeds, and 12 sound under just one. A rest reserves its step index in each chord. The proof rejects matching IDs at different beats or in different roles. This changed the phrasing of some piano drops and both Stream master hashes. Leaf was unchanged. The room uses its own stream, seeded 11, so changing the arrangement seed does not alter it.

**Leaf compared with Stream.** The melody beats, pitches and written lengths are identical. Sample positions and performance lengths follow the tempo and phrasing, and both final D notes begin at sample 528,000.

| Master, decoded 24-bit PCM SHA-256 | |
| --- | --- |
| `cue.py leaf --seed 1` | `edc9419daa9674ff690c690f98914f72cef461964ce75c1419f1142fef2aacb4` |
| `cue.py leaf --seed 2` | `29bbcf014f723f689b2e1c5a8b643e613d199c0b719caae092b8e49e6c6287c1` |
| `cue.py stream --seed 1` | `e00f273ccf48c25a85b8a6c6b9abafe5833f742056415ab55288228cd6896e0d` |
| `cue.py stream --seed 2` | `4297a100def09881b80ec0d6d8523550952084dc03b3f0b649b759d4788c0558` |

## Limits

- The centre crossing at 11 s is provisional. Swap `CONTACT` for Director's exported sample when *The Last Drop* has a timeline. Nothing else in the cue depends on its value.
- The music example uses a fixed melody performance. Optional timing and velocity variation on the melody use seed 0 independently of the accompaniment.
- The master still normalizes the whole file, so masters of different seeds differ everywhere. Compare variations before mastering.
- A sample is used up to 6 s. The 4-beat final notes, plus their release, fit within that limit.
