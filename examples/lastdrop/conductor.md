# The Last Drop · Scoring the climb two ways

Two scores for the same 20 seconds of picture, the [Atmosphere flight](../atmosphere/README.md) from storm to orbit, conducted by the [Resonance conductor](../../resonance/src/resonance/conductor.py). Both keep the locked eleven-note "drop" motif from [the water crossing](music.md#the-motif), land its final D on the frame where the planet's edge enters the picture and hold one second of silence in the PCM master before it.

[Watch Ascent](proof/conductor-ascent.mp4) · [watch Release](proof/conductor-release.mp4) · [watch the composer alone](proof/conductor-before.mp4)

The three movies carry the same picture stream. It was encoded once at 480 × 202 from [flight.mp4](../atmosphere/proof/flight.mp4) and copied into each file without re-encoding. The `framemd5` digests of the three video streams match. Each soundtrack is matched to −18 LUFS before 128 kb/s AAC encoding and decodes to 960,000 samples, 20.000 s. Film time 40 s is at 0:00 in each movie, and the limb appears at 0:15.17.

![Spectrograms, top to bottom: the composer alone, Ascent and Release. Each is normalized separately and spans 20 s and 0–8 kHz on a log scale.](proof/conductor-spectra.jpg)

## Before and after

Composer already supported beat-based dynamics and could pin a resolution to a cue. Here the control is R0.3’s existing Leaf arrangement with beat 8 pinned to the reveal. Its first harp note starts 5.15 s into the excerpt (sample 2,167,080). It keeps one orchestration and plays through the second before the reveal at −3.8 dBFS peak. The new capabilities are instrument changes at picture cues, a held pause in the tempo and silence that also cuts the reverb tail.

The conductor maps each authored beat on the picture clock to an arrangement (which roles play and in what balance), an orchestration (which instrument plays each role) and a dynamic level. It also guarantees silence. The same picture now carries two scores with opposite emotional arcs.

| | Composer alone (before) | Ascent | Release |
| --- | --- | --- | --- |
| Tempo, melody | 72 bpm, piano | 66 bpm, horn | 84 bpm, piano |
| Arc | one arrangement | build into a horn melody | brass gives way to piano |
| Storm, 40.000–40.667 s | silent | spiccato celli, cello · −35.6 dBFS | spiccato celli, trombones, cello · −23.1 dBFS |
| Cloud, to 42.854 s | silent | celli, **trombones** take the bass, violins enter · −30.4 | the full storm · −21.6 |
| Breakthrough, to 49.167 s | Leaf intro and motif · −25.2 | horn motif, viola drive, violins · −19.3 | **subito**: storm and brass tacet, high violins, piano motif · −30.3 |
| Space, to 54.167 s | Leaf · −19.1 | the storm pulse falls away · −16.5 | piano motif, high violins, piano drops · −29.8 |
| Silence, 54.167–55.167 s | music at −3.8 dBFS peak | exact zero | exact zero |
| Reveal, from 55.167 s | Leaf's final chord · −23.3 | horn D, violins, **trombones**, piano drops · −17.6 | piano D, high violins, cello · −34.2 |
| Notes played, dropped as tacet | 80, 0 | 101, 42 | 65, 113 |

The table gives pre-master RMS by section. The space measurement stops before the 0.25 s fade. The reveal includes 4.83 s of decay, so its section average understates the attack.

For equal durations, the [report](proof/conductor-report.json) compares 32,000 stereo frames (⅔ s) starting at the storm, space and reveal cues, plus the last 32,000 frames before the fade.

| Pre-master RMS in dBFS | Storm | Space | Before fade | Reveal |
| --- | ---: | ---: | ---: | ---: |
| Ascent | −35.55 | −15.07 | −16.13 | −15.05 |
| Release | −23.12 | −31.90 | −27.73 | −26.73 |

Ascent gains 20.5 dB from storm to space. Release begins its reveal 3.6 dB below the storm and 1.0 dB above the phrase before the fade. Each score is mastered separately.

## The cues

Every position comes from the camera path in the [Cinema export](README.md#motion-handoff). [climb.py](climb.py) converts each knot time through Director's `Clock` for *The Last Drop* (60 s, 24 fps, 48 kHz). It then checks the results against the pinned values.

| Cue | Sample | Frame | Source |
| --- | ---: | ---: | --- |
| `storm` | 1,920,000 | 960 | First frame over the valley at 990 m, below the cloud base |
| `cloud` | 1,952,000 | 976 | First knot at or above the 1,350 m cloud base in [flight.metal](../atmosphere/flight.metal) |
| `breakthrough` | 2,057,000 | 1028 | First knot at or above the 3,550 m cloud top |
| `space` | 2,360,000 | 1180 | First knot at or above the 90 km atmosphere |
| `reveal` | 2,648,000 | 1324 | First knot where a frame-corner ray misses the planet, so its edge enters the picture |
| silence | 2,600,000–2,648,000 | | Authored: one second of nothing before the limb, with a 12,000-sample raised-cosine fade into it |

Exported knots are 1,000 samples apart. The two upper corner rays miss the planet at knot 2648. In the decoded film the lit edge becomes visible at the upper left around frames 1325–1326. The upper right faces the night side.

## How the conductor works

```python
CONDUCTOR = Conductor(CUES, "reveal", [SILENCE], FADE)
"cloud": Mood(0.5, {"pulse": 1.0, "low": 1.0, "pad": 0.5}, {"low": TROMBONES}),
"breakthrough": Mood(0.4, {"melody": 1.0, "air": 1.0, "low": 0.5, "drops": 0.6}, {...}, subito=True),
```

- **Arrangement.** A `Mood` names the roles that play and their balance. An omitted role is tacet. A note takes the mood in force at its scheduled sample and keeps it for its whole length.
- **Orchestration.** `voices` reassigns a role's instrument for that section. For example, Ascent's bass line moves from cello to trombones in the cloud and again on the reveal.
- **Dynamics.** `level` ramps linearly in samples toward the next cue, unless that cue is `subito`. Each note's gain is the level at its start multiplied by its balance. A sustained note therefore keeps its level and does not swell during its sustain.
- **Reveal.** The arrangement's tempo must pin the motif's beat 8 to the reveal cue. The conductor refuses any other position, including a position with an offset. A `Caesura` tempo moves every earlier beat 1.5 s earlier. The leading tone C♯ sounds, the music fades into the silence, and the D arrives on the limb. All three renders schedule the final D at exactly 2,648,000. For seed 1 in both scores, the first sample above −120 dBFS after the silence is 2,648,004 because the attacks start from zero.
- **Silence.** Each note plays into the mixer for its segment, the stretch between silences. `hush()` fades each segment to exact zero as its own silence begins. It also zeroes a later segment before that silence ends. No note or reverb tail from before the silence can sound during or after it. The first version used one mixer and gated only the window. It let the pre-silence reverb tail return under the reveal, and the per-segment mixers fixed that.
- **Melody onsets.** Conductor refuses a melody role marked tacet, nonpositive combined gain, an onset in a silence or its fade, or timing variation that moves the onset across a silence. This protects the start time only. A later silence can truncate a note, and a positive gain can be too quiet to hear. The note log gives requested lengths including releases. It rounds levels to six decimals, so tiny positive values may display as zero. A zero-balance accompaniment part still generates a row. Accompaniment onsets in a silence or crossing its boundary are dropped. Accompaniment may start during the fade.

## Measurements

[proof/conductor-report.json](proof/conductor-report.json) is the output of `climb.py`. [proof/conductor-notes.csv](proof/conductor-notes.csv) lists every played note with its stable ID, start sample, MIDI pitch, velocity, cue, instrument and conductor level.

| Measurement | Before | Ascent | Release |
| --- | --- | --- | --- |
| Final melody D scheduled at | 2,648,000 | 2,648,000 | 2,648,000 |
| Motif rows (beat, pitch, length) | 11, lock `4cf7119a…` | identical | identical |
| Nonzero samples in the silence, pre-master and 24-bit master | 96,000 and 96,000 | 0 and 0 | 0 and 0 |
| Silence in the AAC preview, FFmpeg f32le decode: nonzero stereo frames, peak | 48,000, −5.9 dBFS | 1,088, −108.4 dBFS | 1,088, −81.3 dBFS |
| The same with 1,024 samples trimmed from each edge | nonzero | exact zero | exact zero |
| Repeat render, same seed | | identical pre-master | identical pre-master |
| Seed 2: melody, accompaniment notes changed, silence | | identical, 90, 0 | identical, 58, 0 |
| Pre-master peak | −2.0 dBFS | −2.0 dBFS | −8.5 dBFS |
| Clip loudness and true peak, 24-bit and AAC | −18.0 LUFS, −5.0 / −5.0 dBTP | −18.0 LUFS, −6.1 / −6.2 dBTP | −18.0 LUFS, −5.1 / −5.2 dBTP |

Exact zero holds only in PCM: the pre-master, the 24-bit master and the 24-bit clip WAVs are all zero from film sample 2,600,000 through 2,647,999 (clip samples 680,000–727,999). AAC does not preserve digital silence. Decoding the preview movies with FFmpeg to f32le gives 1,088 nonzero stereo frames in that window for each score, all within 1,024 samples of its edges. Ascent peaks at −108.4 dBFS. Release peaks at −81.3 dBFS, probably from pre-echo of its reveal attack. Only the interior, trimmed by 1,024 samples at each edge, decodes to exact zero. The report fields `pcm24_silence_nonzero_frames`, `aac_silence_nonzero_frames`, `aac_silence_peak_dbfs` and `aac_silence_interior_trimmed_1024_nonzero_frames` record each case separately.

**Isolation.** Each Release edit changes one mood, and the proof compares every isolated dry contribution.

| Edit to Release's `space` | Contributions changed | Sections reached | Pre-master difference before the first change |
| --- | ---: | --- | --- |
| Drops tacet, the air pad moved to solo cello, balance 0.8 to 1.0 | 11 of 65 | space only | 7.2 × 10⁻¹⁵ |
| Level 0.3 to 0.5 | 37 of 65 | breakthrough and space | 7.3 × 10⁻¹⁵ |

A level edit also reaches the preceding section, because breakthrough ramps toward space's level. Marking `space` as subito would confine it. The remaining difference is FFT reverb roundoff, far below one 24-bit step of 1.2 × 10⁻⁷. Storm, cloud and reveal contributions are bit-identical in both edits, and the silence remains exact zero.

| Master, decoded 24-bit PCM SHA-256 | |
| --- | --- |
| `climb.py MOTION --score before` | `289d523912118f62c61ee03961c5e3656dadf372a2f1708709f77d92513db22e` |
| `climb.py MOTION --score ascent` | `21d3b643906c67659c0dc5de7b012b2fb5024e3ada2744cc53d760dae2fc0cb1` |
| `climb.py MOTION --score release` | `28526d91178108cdf26d4268e4e733a2d499d1aca6f9d24dc92b0eee37be5e70` |

## Reproduce

Run these commands from this directory. The instruments are Windward's VSCO 2 CE files, fetched and verified by `make score`. The proof takes about 20 s.

```sh
work=$(mktemp -d "$PWD/../../build/climb.XXXXXX")
python3 -S run.py export "$work"
uv run --frozen --project ../../resonance python climb.py "$work/motion.json" --clips "$work/clips" > "$work/report.json"
uv run --frozen --project ../../resonance python climb.py "$work/motion.json" --score ascent --out "$work/ascent.wav"
uv run --frozen --project ../../resonance resonance hash "$work/ascent.wav"
```

`--clips` writes the shared half-size picture, the three movies, the matched clips and the note list. The package tests cover the conductor without instruments. The example test re-renders all three masters and checks their hashes:

```sh
cd ../.. && RESONANCE_REQUIRE_INSTRUMENTS=1 uv run --frozen --project resonance python -m unittest discover resonance/tests
```

## Creative choices

- **Ascent** builds toward the horn entry at 46.4 s. Trombones take the bass in the cloud and the spiccato pulse drops out in space. Horn, violins and trombones return together on the limb. Seed 1 adds a piano attack there. Seed 2 omits that attack while keeping the same melody and reveal time.
- **Release** opens with celli and trombones. At breakthrough the brass and storm parts stop playing new notes. Existing notes and the hall decay continue. The piano enters at 47.95 s over high violins and raises the level again. A piano D returns after the pause.
- Both scores use the same caesura, silence and fade. Only the arrangement, orchestration, dynamics, tempo and harmony differ.

## Limits and open judgments

- **No one has listened yet.** There has been no human or model audition. The spectrograms and levels show the intended structure, but they cannot show whether the arcs feel right. Several judgments remain open: whether one second of silence reads as deliberate rather than as a dropout, whether the reveal should fall on the limb's first corner pixel at 55.167 s or on a later, fuller view of the disk, whether the trombones overpower the horn on the reveal, and whether Release's breakthrough cut is too abrupt.
- Silence is exact only in PCM. In the AAC previews, 1,088 frames at the edges of the window are nonzero, peaking at −108.4 dBFS in Ascent and −81.3 dBFS in Release.
- Dynamics are set per note. A held chord does not follow a ramp, and a ramp is audible only through re-articulated notes.
- Cues are the first knot at or above each threshold, so they can be up to 1,000 samples (one half-frame) late. The flight's camera path and cloud shell are illustrative, and *The Last Drop* still has no Director timeline. The cues come from the Cinema export through Director's `Clock` rounding.
- The master still normalizes the whole file, so each score's master gain depends on all of its sections.
- The movies use a half-size re-encode of the locked picture. They do not include the full-resolution flight or R0.4's Foley.
