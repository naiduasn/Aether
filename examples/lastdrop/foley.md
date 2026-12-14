# The Last Drop · Foley for the opening

A quiet leaf, the falling bead and its stream impact, with no music, built from the [Resonance Foley module](../../resonance/src/resonance/foley.py) and timed from the bead’s path in the [Cinema export](README.md#motion-handoff). Every sound comes from procedural noise, damped vibrations and synthesized bubbles.

[Watch the opening with Foley](proof/foley-opening.mp4) · [effects stem](proof/foley-opening-effects.m4a) · [ambience stem](proof/foley-opening-ambience.m4a) · [Leaf seed 1 with Foley](proof/foley-leaf-seed1.mp4) · [impact edit, before then after](proof/foley-impact-edit.m4a) · [full palette](proof/foley-palette.m4a) · [stems for the editor, A/B](#stems-for-the-editor)

The two videos copy the picture stream of R0.3’s [leaf.mp4](proof/leaf.mp4), the same 384 clay frames, and replace only its audio. No frame was rendered for this phase.

## Which cue drives what

| Cue | Sample | Source | Drives |
| --- | ---: | --- | --- |
| Clip start | 0 | Cinema clock | `leaf.slide`, a faint contact hiss that follows the bead’s exported sideways speed. `stream.flow` and `air.breeze` fade in over 1.5 s, as the music does |
| Leaf release | 384,000 | Last knot before the bead starts to fall, knot 384 (8 s) | `leaf.release`, the leaf springing back. `bead.fall` starts here |
| First underside contact | 518,000 | First knot with the underside at or below the water, knot 518 (10.792 s, frame 259) | `bead.contact`, the click, splash, plop and bubble. `bead.fall` has ended 2 samples earlier |
| Centre crossing | 528,000 | `drop.impact` marker, the bead’s centre on the water (11 s, frame 264) | The music’s landing, the final D. No Foley |

Sound starts when the underside touches the water, so the impact follows first contact. The music resolves 10,000 samples (208 ms) later, when the eye reads the bead as landed, as R0.3 set. `foley.py` reads all three from `motion.json`, uses Cinema’s validator to check the checksum, timing grid and path continuity, then checks all three times against this opening. All three cues are provisional until Director exports *The Last Drop*. The animated fall eases to a stop at contact, so `bead.fall` swells mid-fall and fades by contact, following the picture, not physics. The shader times the rings independently, so no sound follows them.

## Controls

`impact(rng, surface, intensity, size)` gives one droplet on `"leaf"` or `"water"`. Its sample 0 is contact and is already sounding on water. `rustle`, `flow`, `wind`, `rain(surface=…)` and `thunder` take `intensity` and `seconds`. Intensity runs from 0 (silence) to 1. Higher settings give more splash, more bubbles, more raindrops, stronger gusts and a thunder crack above 0.4. Each takes its own generator, so `stream(seed, event_id, "foley")` gives a repeatable take, and a new seed a new one. Sustained sounds are synthesized for their whole length, with nothing looped. Each function documents its draws.

The example runs at 48 kHz. Durations must span at least one sample. Drop size and bubble radius must be positive. A short upward pitch sweep gives larger water impacts a distinct plop. The leaf has two short resonances under a noise burst, with diffuse patter behind the individual rain taps.

The opening uses these settings. `PARAMS` in [foley.py](foley.py) holds every gain and intensity.

| Event | Stem | Sound |
| --- | --- | --- |
| `leaf.slide` | effects | 1.8–5.2 kHz noise × exported slide speed |
| `leaf.release` | effects | `rustle`, intensity 0.35, 0.8 s, 6–11 Hz sway |
| `bead.fall` | effects | 0.7–4.2 kHz air × the square of exported fall speed |
| `bead.contact` | effects | `impact` on water, intensity 0.6, 1.35 mm bead |
| `stream.flow` | ambience | `flow`, intensity 0.35, 16 s |
| `air.breeze` | ambience | `wind`, intensity 0.2, 16 s |

Rain, stronger wind and thunder would crowd the quiet opening, so they are heard in [the palette](proof/foley-palette.m4a) (34 s): leaf then water impacts at intensity 0.2, 0.5 and 0.9 by 4 s, light rain on leaves, heavy rain on water, gusting wind at 0.7, then distant thunder at 0.3 and near thunder at 1.0 from 28.5 s.

## Proof

Run from this directory after `make score`. It takes about 10 seconds.

```sh
out=$(mktemp -d)
python3 -S run.py export "$out"
uv run --frozen --project ../../resonance python foley.py "$out/motion.json" --prove out > out-foley-report.json
uv run --frozen --project ../../resonance python foley.py "$out/motion.json" --seed 2 --out out/foley-2
```

[proof/foley-report.json](proof/foley-report.json) is the output of the first command. `--prove` also writes the clips, the float32 stems and both videos.

**Cue accuracy.** Attack is measured on each event’s isolated contribution, as summed, relative to its cue.

| Event, seed 1 · seed 2 | First nonzero | −20 dB of peak | −6 dB of peak | Peak |
| --- | ---: | ---: | ---: | ---: |
| `bead.contact` from 518,000 | 0 · 0 | 0 · 6 | 43 · 243 | 118 · 269 |
| `leaf.release` from 384,000 | 1 · 1 | 12 · 3 | 24 · 9 | 66 · 96 |

The contact’s first nonzero sample is 518,000 in both seeds, 10,000 before the centre crossing. The leaf’s attack ramp is zero at its first sample, so it sounds from 384,001. On a centred 5 ms RMS, the measure R0.3 used for the piano, the contact reaches −20 dB 109 samples *before* the cue, because a centred window looks ahead by up to 120 samples. Instantaneous thresholds are used here for that reason. In the effects stem decoded from the 24-bit WAV and from the AAC clip, the first sample above a quarter of the impact’s peak is 518,002, the same as in the float64 stem.

**Repeatability and variation.** Rendering twice gives identical float64 effects, ambience and mix. Seed 2 changes every one of the six events, while their cues, lengths and first samples stay fixed. Effects SHA-256 `ce4ea4f8…`, ambience `c7007597…`.

**One local edit.** Raising `bead.contact` intensity from 0.6 to 1.0 changes the mix only from sample 518,000 to 532,399, the impact’s 300 ms. All five other events’ contributions and the whole ambience stem are bit-identical, and so is every mix sample outside that span. The impact peak rises from −15.6 to −10.3 dBFS, mix RMS over 300 ms from −36.9 to −30.8 dBFS and the 6–16 kHz splash over the first 50 ms from −36.9 to −27.8 dBFS. [Hear it](proof/foley-impact-edit.m4a): 9.5–12 s before the edit, half a second of silence, then the same span after it.

**Sustained ambience.** After the fade-in, no 50 ms block differs from the next by more than 1.5 dB in the combined ambience, 1.5 dB in the stream and 2.1 dB in the breeze. The largest normalized autocorrelation between 0.1 s and 7.2 s of lag is 0.014, 0.013 and 0.019. As a control, the same ambience repeating a 4 s section scores 0.72 at exactly 4.0 s. The block-level test cannot see that loop, so the autocorrelation is the loop detector.

**Band measurements.** Fold the full stereo signal to mono, apply a Butterworth band-pass with order parameter 6 forward and backward, then take RMS in the specified time window. Cropping before filtering leaked the piano’s lower notes into the splash band. The corrected measurement uses the same audio. Use unfiltered samples for onset timing because the backward filter can spread energy before contact.

**Levels and stems.** The raw generators can exceed ±1. Allow headroom before encoding. Use the float32 WAV stems for remixing. The AAC copies are for listening only. No sample reaches full scale in the stems, the mix, the palette or any clip. Pre-master, the effects peak at −15.6 dBFS and the ambience at −30.7 dBFS. The effects and ambience stems written as float32 WAV and summed in float64 differ from the float64 mix by at most 6.15 × 10⁻⁹ of full scale.

**With Leaf seed 1.** [This comparison](proof/foley-leaf-seed1.mp4) adds the film-level Foley to R0.3’s Leaf seed 1 clip, which is unchanged at its −2.6 dB clip gain and keeps its stereo.

| Measurement | Leaf alone, R0.3 | With Foley |
| --- | ---: | ---: |
| 2–16 kHz in the 50 ms after first contact | −52.7 dBFS | −32.7 dBFS |
| 200–5,000 Hz in the 800 ms after the centre crossing, music · Foley | −17.4 dBFS · none | −17.4 · −48.6 dBFS |
| Integrated loudness, true peak | −18.0 LUFS, −4.6 dBTP | −18.0 LUFS, −4.5 dBTP |
| Left minus right RMS, correlation, mono fold | −0.95 dB, 0.379, −1.62 dB | −0.94 dB, 0.380, −1.62 dB |

Before, nothing marked first contact. The impact now raises the 2–16 kHz level by 20.0 dB in the first 50 ms. That figure depends on the band filter. Run forward and backward, the Butterworth pass band is 6.02 dB down at 2 and 16 kHz, not 3 dB, and its skirts still count some energy outside the band, for example at −40.8 dB at 1,414 Hz. A different filter would give a different number. Treat it as a measure of this filter, not an absolute band level. The Foley stays 31 dB below the music in the 200 Hz to 5 kHz band during the landing. The Foley alone is balanced within 0.02 dB and folds to mono with a 1.05 dB loss. The leaf release is panned slightly left. The rest of the effects are centred. The 0.95 dB right lean belongs to R0.3’s Leaf arrangement.

**Standalone clips.** The opening, effects, ambience and edit clips are raised 8 dB above film level, the same for every layer, so the quiet opening can be heard. The opening then measures −32.7 LUFS and −7.5 dBTP. The comparison and palette are not raised. All clips are 128 kb/s AAC and the 16 s clips decode to 768,000 frames.

## Listening

The first implementation was checked by measurement. During review a model auditioned the revised 16 kHz mono downmixes. The release sounds like a brief brush, followed by a soft rush and a distinct water drop. The stream continues through the splash without an obvious repeat. In the scored version the splash reads as a pickup to the piano’s final D about 208 ms later. Keep the quieter impact at 0.6. The louder variant draws attention away from the tail of the fall.

In the clay picture the underside first meets the water at frame 259. The bead sinks through frame 264, and the first clear ring appears at 265. The splash leads the ring by six frames (250 ms). Keep the splash at contact for this preview. Its sharp attack feels stronger than the slow settling motion, so revisit it when the fall and ring animation are coupled. With music, the splash is mostly a high tick. Its lower plop is clearer in the Foley-only clip.

The isolated slide and fall still sound airy. The rain and thunder stay in the separate palette. Check the rightward balance of Leaf on stereo speakers and headphones before the final mix. The 16 kHz mono audition could not judge stereo balance at all, and its 8 kHz Nyquist limit hid the splash energy above 8 kHz, which is where intensity raises the impact most (6–16 kHz). Those judgments remain open for full-band stereo playback.

## Stems for the editor

R0.4 already exported effects and ambience. R0.7 separates dry music from its hall return and checks the sum of all four stems. [studio.py](studio.py) renders *Leaf* seed 1 and Foley once, then copies the clay picture from R0.3. All subsequent changes use just the exported WAV files.

[A: the stems at unity](proof/studio-a.mp4) · [B: effects stem +6 dB](proof/studio-b.mp4) · [A then B, 9.5–12 s](proof/studio-ab.m4a) · stems: [music](proof/studio-music.m4a), [effects](proof/studio-effects.m4a), [ambience](proof/studio-ambience.m4a), [reverb](proof/studio-reverb.m4a) · [report](proof/studio-report.json) · before: [R0.4's baked track](proof/foley-leaf-seed1.mp4)

**Before and after.** In R0.4 the mastered music track combined the piano and its room sound. Studio lets an editor remove the hall return without rendering the score again. On this take, subtracting that dry version from A recovers the isolated reverb to within 9 × 10⁻¹⁹ of full scale. For a second example, B raises effects by 6 dB (×1.995) while keeping the other three files unchanged.

| Check | Result |
| --- | --- |
| Four float32 stems summed in float64, compared with the original float64 bus | max abs difference 3.24 × 10⁻⁸ of full scale (frame 429,908, left). Target ≤ 1 × 10⁻⁶ |
| The same four stems in float64 | 3.3 × 10⁻¹⁶: the bus and stems are added in different orders. The float32 difference is the stems' rounding, at most 2.98 × 10⁻⁸ (music) |
| B − A against (10^(6/20) − 1) × the effects stem file | max abs 8.3 × 10⁻¹⁷ |
| Frames changed by the edit | 1 to 532,399, exactly the effects stem's span. Music, ambience and reverb are the same arrays in A and B |
| Effects peak at contact, 300 ms | −15.63 → −9.63 dBFS |
| 2–16 kHz, 50 ms after contact, whole mix | −32.68 → −26.74 dBFS (the band filter described above) |
| Music, 200 Hz–5 kHz, 800 ms after the landing | −17.42 dBFS in both, the same stem |
| Integrated loudness, A and B | −17.9 LUFS for both. The change is local |

The effects and ambience stems are R0.4's float64 stems unchanged (`ce4ea4f8…`, `c7007597…`). The music and reverb stems are *Leaf*'s dry and hall buses multiplied by the same gains as its pre-master: `MIX_GAIN`, the 0.6 return and the 1.5 s closing fade. They are then scaled by 0.9941 (−0.05 dB). That factor is a least-squares fit of the pre-master to R0.4's mastered *Leaf* clip, so the music sits where R0.4 placed it against the Foley. The Foley sends nothing to the hall, so the reverb stem contains only the music's hall. The bus is not R0.4's baked track. R0.4 mastered *Leaf* with a soft clip and a limiter before adding the Foley. The difference is −27.3 dB RMS relative to the bus, with a largest single difference of 0.197 at frame 530,014, the landing chord. A and B are unmastered. If `master()` were applied, its whole-file gain would spread a one-stem change across every frame.

**Cues.** The release (knot 384), the contact (knot 518) and the `drop.impact` marker (11 s) are passed through Director's `Clock` for *The Last Drop*. They land on samples 384,000, 518,000 and 528,000, frames 192, 259 and 264, as the export says. These are still the clay animatic's provisional cues. The Motion phase's newer contact is not used here. This opening is not synchronized to it.

**After encoding.** Each clip is written as 24-bit PCM, then encoded as 128 kb/s AAC and decoded with FFmpeg to f32le. A and B copy the picture stream of [leaf.mp4](proof/leaf.mp4). Both have the same `framemd5` digest (`246a5ffa…`) and decode to 768,000 frames, 16.000 s. The cross-correlation lag between every source and its AAC decode is 0 samples. In the effects stem, the contact reaches a quarter of its peak 2 samples after 518,000. This holds in float64 and in AAC, as in R0.4.

**Edit isolation applies to the WAVs.** Beyond frame 532,399, A and B have identical PCM. Their independently compressed AAC copies still differ by up to −32.42 dBFS in that region. Use the float WAVs to test an edit or reconstruct the mix.

| Clip, 24-bit · AAC | Loudness | True peak | L − R | Correlation | Mono fold | Full-scale samples |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | −17.9 · −17.9 LUFS | −2.0 · −2.0 dBTP | −0.98 · −0.98 dB | 0.385 · 0.387 | −1.60 · −1.60 dB | 0 · 0 |
| B | −17.9 · −17.9 | −2.0 · −2.0 | −0.98 · −0.97 | 0.387 · 0.387 | −1.60 · −1.60 | 0 · 0 |
| music | −18.6 · −18.6 | −2.7 · −2.8 | −1.17 · −1.15 | 0.476 · 0.478 | −1.33 · −1.33 | 0 · 0 |
| effects | −41.3 · −41.4 | −15.5 · −15.8 | 0.01 · 0.00 | 1.000 · 1.000 | 0.00 · 0.00 | 0 · 0 |
| ambience | −42.6 · −42.7 | −30.6 · −31.0 | 0.00 · 0.01 | 0.382 · 0.372 | −1.61 · −1.64 | 0 · 0 |
| reverb | −24.8 · −24.9 | −9.0 · −9.0 | −0.49 · −0.49 | 0.072 · 0.074 | −2.71 · −2.70 | 0 · 0 |

Stems are encoded at film level, so they play as they sit in the mix. Correlation is mean(L·R) / (RMS L · RMS R). Mono fold is the RMS change of (L + R) / 2. The reverb's low correlation makes it lose the most in mono, 2.7 dB.

**Tails.** `studio.check` reports the last frame within 60 dB of the signal’s peak, the peak of the last frame and peaks over the last 1 ms and 100 ms.

- The music falls below that floor at 15.34 s and ends at exact zero. The reverb lasts 0.36 s longer and falls below it at 15.70 s. Its final 100 ms peaks at −91.9 dBFS. The file end does not cut the hall. Both tails come from *Leaf*'s 1.5 s closing fade, not from the hall's own decay time.
- The effects stem ends at frame 532,399, 300 ms after contact.
- **Ambience** peaks at −35.2 dBFS over the last 100 ms and −89.95 dBFS over the last millisecond. The last frame at or above the relative floor is 767,956. The WAV reaches zero on both channels at the end of the 20 ms fade. In the decoded AAC copies the last frame peaks at −68.36 dBFS for ambience and −72.76 dBFS for both mixes. Carry the stream across this edit for the continuous film.

**Listening.** No human listening review has been recorded. A 16 kHz mono model audition compared the encoded A/B and the original R0.4 mix. The piano stands out over the water in both A and the original. At +6 dB the splash sounds like a sharp click before the note. Keep A as the starting balance. The ambience stops quickly at the clip boundary. Check the transition in the continuous film and listen for splash brightness above 8 kHz and stereo balance on headphones and speakers.

**Reproduce.** Run from this directory with the instruments in place. The proof takes about 16 s, including encoding.

```sh
mkdir -p ../../build
work=$(mktemp -d "$PWD/../../build/studio.XXXXXX")
python3 -S run.py export "$work"
uv run --frozen --project ../../resonance python studio.py "$work/motion.json" --out "$work/out" --clips > "$work/studio-report.json"
uv run --frozen --project ../../resonance resonance check "$work/out/studio-b.m4a"
uv run --frozen --project ../../resonance python - "$work/out" <<'PYTHON'
from pathlib import Path
import sys
import numpy as np
from resonance import studio

files = {name: Path(sys.argv[1]) / f"stem-{name}.wav" for name in studio.STEMS}
mix = studio.remix(files)
dry = studio.remix(files, {"reverb": 0.0})
room = studio.remix({"reverb": files["reverb"]})
print(np.max(np.abs(mix - dry - room)))
PYTHON
```

`--out` keeps `stem-{music,effects,ambience,reverb}.wav` (float32, 5.9 MiB each) and `stem-bus-float64.wav` (11.7 MiB). Any tool that reads float WAVs can repeat the sum. `--clips` adds the 24-bit and AAC clips and the two movies. In total, the folder uses about 70 MiB.

## Limits

- The cues are provisional. The fall eases to a stop instead of accelerating, and the rings are timed separately. Revisit contact Foley when the fall and rings share a physical model.
- The effects have fixed pan positions. R0.5 adds movement, distance, Doppler, delay and reflections in [`resonance.place`](../../resonance/src/resonance/spatial.py). This opening does not use them yet, so its stems are unchanged. R0.5 plays the same contact from [under the water](../windward/music/README.md#under-water) as a modeled comparison. The contact at 518,000 and the first ring six frames later stay provisional.
- The opening has no reverb. Foley and music share no room yet.
- `rain` calls `impact` once per drop. Six seconds of heavy rain on water take about 3 s to render on an M2.
- The model is simple: a leaf has two damped modes, and wind and thunder are filtered noise under slow random curves.
