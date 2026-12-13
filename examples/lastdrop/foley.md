# The Last Drop · Foley for the opening

A quiet leaf, the falling bead and its stream impact, with no music, built from the [Resonance Foley module](../../resonance/src/resonance/foley.py) and timed from the bead’s path in the [Cinema export](README.md#motion-handoff). Every sound is procedural: noise, damped modes and Minnaert bubbles, with no recordings.

[Watch the opening with Foley](proof/foley-opening.mp4) · [effects stem](proof/foley-opening-effects.m4a) · [ambience stem](proof/foley-opening-ambience.m4a) · [Leaf seed 1 with Foley](proof/foley-leaf-seed1.mp4) · [impact edit, before then after](proof/foley-impact-edit.m4a) · [full palette](proof/foley-palette.m4a)

The two videos copy the picture stream of R0.3’s [leaf.mp4](proof/leaf.mp4), the same 384 clay frames, and replace only its audio. No frame was rendered for this phase.

## Which cue drives what

| Cue | Sample | Source | Drives |
| --- | ---: | --- | --- |
| Clip start | 0 | Cinema clock | `leaf.slide`, a faint contact hiss that follows the bead’s exported sideways speed. `stream.flow` and `air.breeze` fade in over 1.5 s, as the music does |
| Leaf release | 384,000 | Last knot before the bead starts to fall, knot 384 (8 s) | `leaf.release`, the leaf springing back. `bead.fall` starts here |
| First underside contact | 518,000 | First knot with the underside at or below the water, knot 518 (10.792 s, frame 259) | `bead.contact`, the click, splash, plop and bubble. `bead.fall` has ended 2 samples earlier |
| Centre crossing | 528,000 | `drop.impact` marker, the bead’s centre on the water (11 s, frame 264) | The music’s landing, the final D. No Foley |

Sound starts when the underside touches the water, so the impact follows first contact. The music resolves 10,000 samples (208 ms) later, when the eye reads the bead as landed, as R0.3 set. `foley.py` reads all three from `motion.json`, refuses an export that fails its SHA-256 sidecar and checks them against its constants. All three cues are provisional until Director exports *The Last Drop*. The animated fall eases to a stop at contact, so `bead.fall` swells mid-fall and fades by contact, following the picture, not physics. The shader times the rings independently, so no sound follows them.

## Controls

`impact(rng, surface, intensity, size)` gives one droplet on `"leaf"` or `"water"`. Its sample 0 is contact and is already sounding on water. `rustle`, `flow`, `wind`, `rain(surface=…)` and `thunder` take `intensity` and `seconds`. Intensity makes a sound louder, brighter and busier: more splash, more bubbles, more raindrops, stronger gusts and a thunder crack above 0.4. Each takes its own generator, so `stream(seed, event_id, "foley")` gives a repeatable take, and a new seed a new one. Sustained sounds are synthesized for their whole length, with nothing looped. Each function documents its draws.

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

**Repeatability and variation.** Rendering twice gives identical float64 effects, ambience and mix. Seed 2 changes every one of the six events, while their cues, lengths and first samples stay fixed. Effects SHA-256 `3cdf13c5…`, ambience `c7007597…`.

**One local edit.** Raising `bead.contact` intensity from 0.6 to 1.0 changes the mix only from sample 518,000 to 532,399, the impact’s 300 ms. All five other events’ contributions and the whole ambience stem are bit-identical, and so is every mix sample outside that span. The impact peak rises from −15.6 to −10.3 dBFS, mix RMS over 300 ms from −38.9 to −32.0 dBFS and the 6–16 kHz splash over the first 50 ms from −36.8 to −27.6 dBFS. [Hear it](proof/foley-impact-edit.m4a): 9.5–12 s before the edit, half a second of silence, then the same span after it.

**Sustained ambience.** After the fade-in, no 50 ms block differs from the next by more than 1.5 dB in the combined ambience, 1.5 dB in the stream and 2.1 dB in the breeze. The largest normalized autocorrelation between 0.1 s and 7.2 s of lag is 0.014, 0.013 and 0.019. As a control, the same ambience repeating a 4 s section scores 0.72 at exactly 4.0 s. The block-level test cannot see that loop, so the autocorrelation is the loop detector.

**Levels and stems.** No sample reaches full scale in the stems, the mix, the palette or any clip. Pre-master, the effects peak at −15.6 dBFS and the ambience at −30.7 dBFS. The effects and ambience stems written as float32 WAV and summed in float64 differ from the float64 mix by at most 6.1 × 10⁻⁹ of full scale.

**With Leaf seed 1.** [This comparison](proof/foley-leaf-seed1.mp4) adds the film-level Foley to R0.3’s Leaf seed 1 clip, which is unchanged at its −2.6 dB clip gain and keeps its stereo.

| Measurement | Leaf alone, R0.3 | With Foley |
| --- | ---: | ---: |
| 2–16 kHz in the 50 ms after first contact | −41.5 dBFS | −32.1 dBFS |
| 200–5,000 Hz in the 800 ms after the centre crossing, music · Foley | −17.3 dBFS · none | −17.3 · −48.5 dBFS |
| Integrated loudness, true peak | −18.0 LUFS, −4.6 dBTP | −18.0 LUFS, −4.5 dBTP |
| Left minus right RMS, correlation, mono fold | −0.95 dB, 0.379, −1.62 dB | −0.94 dB, 0.380, −1.62 dB |

Before, nothing marked first contact. The impact now adds 9.4 dB of high-frequency energy at 518,000, while the Foley stays 31 dB below the piano’s landing in its own range. The Foley alone is balanced within 0.02 dB and folds to mono with a 1.1 dB loss. Its effects are centred and lose nothing in mono. The 0.95 dB right lean belongs to R0.3’s Leaf arrangement.

**Standalone clips.** The opening, effects, ambience and edit clips are raised 8 dB above film level, the same for every layer, so the quiet opening can be heard. The opening then measures −32.8 LUFS and −7.5 dBTP. The comparison and palette are not raised. All clips are 128 kb/s AAC and the 16 s clips decode to 768,000 frames.

## Listening

No one has listened to these clips yet, including the model that made them. The checks above cover timing, level, spectrum and repetition only. Whether the bead reads as a water drop, whether the slide and fall layers are too faint or too hissy, whether the 208 ms gap between the splash and the piano’s D feels intended, and Leaf’s stereo balance all need human listening on headphones and speakers.

## Limits

- The cues are provisional. The fall eases to a stop instead of accelerating, and the rings are timed separately. Revisit contact Foley when the fall and rings share a physical model.
- The effects sit at the picture centre. Movement, distance, Doppler and delay belong to R0.5.
- The opening has no reverb. Foley and music share no room yet.
- `rain` calls `impact` once per drop. Six seconds of heavy rain on water take about 3 s to render on an M2.
- The model is simple: a leaf has two damped modes, and wind and thunder are filtered noise under slow random curves.
