# Windward

Original orchestral cue and sound design, written for the 36-second continuous flight. The piano motif is answered by cello, horn and violin. The tower passes move right, left and right at 8, 11 and 14 seconds. A brief hush inside the gate precedes the change from B minor to D major at 21.40 seconds, or wherever a [Director export](#play-a-director-export) places sunrise. The final chord begins at 33 seconds.

The master is `score.wav`, 48 kHz stereo 24-bit PCM. Running `make score` replaces that file with the v1 mix. To keep an existing master, pass a different filename to `score.py --out` from this directory.

## Rebuild

Run `make score` from the repository root, or these commands from the music directory. The download step skips instruments whose SHA-256 already matches.

```sh
uv run --frozen --project ../../../resonance python fetch.py
uv run --frozen --project ../../../resonance python score.py
```

The score uses the [Resonance](../../../resonance) package and its locked environment. Every event in `CUES` has a stable ID. By default each event and purpose draws from its own Resonance stream, and the hall draws from `room.hall`. The original single shared generator remains available:

```sh
uv run --frozen --project ../../../resonance python score.py --streams legacy --out score-legacy.wav
```

| Version | Decoded PCM SHA-256 over 1,728,000 stereo frames |
| --- | --- |
| Default, stream contract v1 | `489170b9d2a7691fb51f599f8a9b44490d5c452bec2be00740fd9b2c3f76e7e8` |
| `--streams legacy`, the original | `fce7100c46bd3b5d4f8bcea3ad3012eefefdf514696e01cbe8dac87c7362ae77` |

Both are recorded in the [audio reference](../../../docs/roadmaps/resonance/README.md#windward-audio-reference). The original measures −13.8 LUFS and v1 measures −13.9 LUFS, both at −1.3 dBTP. At equal gain the new hall adds 1.68 dB of reverb. Fixed gains of 0.75 for legacy and 0.618 for v1 match the original reverb level to within 0.01 dB RMS over the full cue. Individual frequencies and moments can still differ.

## Compare the mixes

Listen for the piano beneath the tower passes and the space around the orchestra as the gate opens. Each pair uses the same six seconds, with 20 ms fades and loudness matched to −18 LUFS before AAC encoding.

| Scene | Original | Independent streams |
| --- | --- | --- |
| Opening · 0–6 s | [Legacy](proof/windward-opening-original.m4a) | [v1](proof/windward-opening-new.m4a) |
| Tower passes · 6.5–12.5 s | [Legacy](proof/windward-pass-original.m4a) | [v1](proof/windward-pass-new.m4a) |
| Reveal · 19–25 s | [Legacy](proof/windward-reveal-original.m4a) | [v1](proof/windward-reveal-new.m4a) |
| Ending · 30–36 s | [Legacy](proof/windward-ending-original.m4a) | [v1](proof/windward-ending-new.m4a) |

[edits.py](edits.py) inserts, removes, reorders and retimes one cue under each generator. It reports which unrelated events and whether the room impulse response changed, and `--ab DIR` writes all eight comparison clips as WAV and AAC. It renders ten times and takes about a minute.

```sh
uv run --frozen --project ../../../resonance python edits.py --ab ab > report.json
```

## Stable performance IDs

A Director cue selects timing. Its name can differ from the performance ID that seeds a sound. R0.2 should map the following names without changing the v1 seeds.

| Director cue | Performance ID | Meaning |
| --- | --- | --- |
| `melody.next` | `dawn.2` | Next melody note at 22.5 s |
| `orchestra.next` | `bar.G` | Next bar at 24 s |
| `sound.grid` | `orchestra.bar.tick.<i>` | Zero-based tick within the reveal bar |

A chord voice includes the pitch in its ID. Changing that pitch creates a new performance. A timing change leaves the ID intact. `PERFORMANCE` in score.py holds these two mappings, and every other Director cue times the performance of the same ID.

## Play a Director export

`score.py --timeline DIR` plays a [Director D0.4](../../../director/README.md#export-and-sync-one-edit) export in place of the authored reveal times. Director's own reader verifies the manifest, file hashes, revision and resolved inputs. The export must use 36 s at 48 kHz and supply exactly the resonance cues listed in `DIRECTOR`; anything else is refused before rendering. Windward also requires a 14-tick reveal grid, matching bar and melody lengths, and a shared endpoint for the mix attack and decay. The score checks these before opening the instrument bank, even when Director’s authoring rules omit those checks. A mute can close at the project boundary.

Each linked sound, grid tick and bus automation knot starts at Director's integer sample. Only the score's musical offsets, such as a bow lead or timing jitter, are added, and each is rounded once, ties to even, by `resonance.At`. Director's signed offsets are already in its samples and are never applied again. Events Director does not know, such as the opening, keep their authored seconds on the same 48 kHz grid. Without `--timeline`, the score renders the authored times and both reference hashes are unchanged.

An export with warnings is refused unless `--review` names its exact revision. `--expected-revision` refuses any other cut. Warnings print on every run, and the score does not shorten notes or drop ticks to hide them.

```sh
cd ../../..
uv run --python 3.12.9 python -S -m director.motion director/windward.json director/paths.json director/contract.json \
  --delay-seconds 0.12503125 --set sunrise 21.90 --export output/sunrise
cd examples/windward/music
uv run --frozen --project ../../../resonance python score.py --timeline ../../../output/sunrise \
  --review bbfc9861dc4fd5035f069e6181e6aa76720d333928bddf401bd88ed7857e4f3d --out sunrise.wav
```

Orchestration follows bar IDs and roles, not times. `orchestra.bar` is the reveal: its grid leads by 25 ms and violas start at step 6 wherever it lands. In R0.1a, moving that row to 21.90 dropped the lead, so tick 0 sounded 1,200 samples late, and added six viola notes on ticks 0–5. Every derived performance ID belongs to one row or fixed sound. A row that would reuse another source's ID, such as `chimes` or `bar.A.bass`, is refused, while the layers of one hit, the two sides of the air and a new ID such as `bar.A.layer` are kept.

### Sunrise at 21.90

[sunrise.py](sunrise.py) exports the baseline and the 21.90 cut with Director's command, pins their revisions, renders both and the default score, and compares every isolated contribution before reverb and mastering. It takes about 20 seconds. [proof/sunrise.json](proof/sunrise.json) is its output without `--clips`.

```sh
uv run --frozen --project ../../../resonance python sunrise.py ../../../output/r02 --clips ../../../output/r02-clips
```

| Check | 21.40 export | 21.90 export |
| --- | --- | --- |
| Sunrise, orchestra entry sample | 1,027,200 | 1,051,200 |
| Grid tick 0 and crash, relative to sunrise | −1,200 and −480 | −1,200 and −480 |
| Reveal ticks that sound | 0, 3, 6–13 | 0, 3, 6–13 |
| Warnings | none | two overlaps and two late ticks, reviewed and kept |

- All 40 linked events, 48 contributions from 11 Director cues, move exactly 24,000 samples with identical content. The seven bound knots move exactly 24,000 samples. The other 21 knots stay fixed.
- All 501 other events are identical, including the six tower-pass and nine gate parts, `paper.flutter`, the fixed `bar.G` and `dawn.2` and the fleet. The room impulse response is identical.
- Before sample 986,400, where the first automation ramp changes, the pre-master mixes differ by at most 2.3 × 10⁻¹² (FFT roundoff). The reverb return differs by at most 2.0 × 10⁻¹³ there. Whole-file master gain then differs by up to 18,184 24-bit steps in the first second. Compare before mastering.
- The baseline export reproduces all 541 isolated events of the default score. Its pre-master mix differs by at most 3.9 × 10⁻¹² because automation is interpolated over samples instead of seconds.

Master RMS in 0.25 s windows shows the hush held 0.5 s longer and the reveal 0.5 s later.

| From (s) | 20.75 | 21.00 | 21.25 | 21.50 | 21.75 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 21.40 export (dBFS) | −31.7 | −31.9 | −12.5 | −12.7 | −13.6 |
| 21.90 export (dBFS) | −31.2 | −38.5 | −43.6 | −32.9 | −12.5 |

Listen to [21.40](proof/windward-sunrise-2140.m4a) and [21.90](proof/windward-sunrise-2190.m4a), 19.5–25.5 s of each master, with 20 ms fades and loudness matched to −18 LUFS. In the 21.90 clip the third gate pass stays fixed. The hush lasts longer, and the drum, crash and melody arrive half a second later. The melody's first note now overlaps `dawn.2` at 22.5 and the bar overlaps `bar.G` at 24. This is what Director's warnings describe.

| Render | Decoded PCM SHA-256 |
| --- | --- |
| `--timeline` baseline export, revision `16aa4788…` | `41039cf37384d0dbffe938557000b56cec68132f42988dbeeb9f233bf62918fc` |
| `--timeline` sunrise 21.90, revision `bbfc9861…` | `84794878e651d6c2d9cfe5b65d78df60a8a95f0f57894362d45bbb73d3276aa4` |

## Hear the towers pass

Until R0.5 every tower pass was a hand-drawn curve around its cue: a fixed width, a pan from 0.88 toward its side, a field that peaks on the cue and a pitch bend of 1 / (1 + 0.43 × radial), about +6.3 semitones one pass width before the cue and −4.6 after it. Nothing knew where the camera or the tower was. Now `score.render(spatial=...)` hands each tower's sound, without the drawn pitch, pan or field, to [`resonance.place`](../../../resonance/src/resonance/spatial.py) with a tower and a listener path. Distance, side, Doppler and delay then come from the paths. The wake, the gate passes and every other sound are untouched. Without `spatial` the score and all four [reference hashes](../../../docs/roadmaps/resonance/README.md#windward-audio-reference) are unchanged.

| Clip | What changes |
| --- | --- |
| [Authored](proof/windward-spatial-authored.m4a) | The score as it was, 6.5–15.5 s |
| [Fixture](proof/windward-spatial-fixture.m4a) | The passes placed along Director D0.3's validated [illustrative paths](../../../director/paths.json), in open air |
| [Aether](proof/windward-spatial-aether.m4a) | The passes placed along the [CPU export](../paths.py) of the film's own camera and towers, as accepted by Director's [windward.aether.1 profile](../../../director/windward_aether.py), in open air like the fixture |
| [Passes alone](proof/windward-spatial-passes.m4a) | Only the three tower sounds: authored, 0.5 s silence, fixture, silence, Aether, at one gain |
| [Sea control](proof/windward-spatial-sea-control.m4a) | A separate control, not part of the comparison: only the Aether tower sounds in open air, 0.5 s silence, then the same path with a sea reflection, at one gain |

The separate underwater example measures −25.7 LUFS after encoding. Each Windward clip has 20 ms fades and is matched to −18 LUFS, 128 kb/s AAC. The loudness probe is float WAV because the pre-master mix exceeds full scale. The first version of this PR measured a 24-bit probe, which clipped, and its clips landed at −16.1, −15.8 and −15.9 LUFS. Every encoded Windward clip now measures −18.0 or −18.1 LUFS. **On headphones** listen for the first tower arriving from the right, the second from the left and the third from the right. Each one grows louder and slides from near the centre to its side, falls slightly in pitch as it passes, then fades back toward the centre. The authored passes swing harder in pitch and snap to their side. Start with *Passes alone*. On speakers the sides are narrower but stay in order. Pan is level only, so front and back sound alike and panning adds no comb filtering in mono. Every Windward clip loses 0.4–0.7 dB in a mono fold, the same as the authored mix. The fixture and Aether versions are both in open air, so they differ only in their paths. In the second half of *Sea control*, expect a sweeping, faintly pitched colouring on each tower, strongest on tower 2. That colouring is the reflection, not Doppler; see the control below.

```sh
uv run --frozen --project ../../../resonance python spatial.py --prove proof
```

It exports both path sets, renders the score five times (authored, fixture, Aether, a fixture repeat and the sea control) and writes [proof/spatial.json](proof/spatial.json) and the clips in about 90 s. It needs clang++ and FFmpeg, and no GPU.

### What was measured

| Pass | Fixture listener: distance at cue · delay | Doppler on a 1 kHz reference, 1 s before · after, expected | Right minus left at cue, measured · pan law |
| --- | --- | --- | --- |
| 1, right, 8 s | 10.2 m · 29.7 ms | 1020.414 · 979.593 Hz, 1020.412 · 979.588 | +9.17 · +9.18 dB |
| 2, left, 11 s | 12.2 m · 35.5 ms | 1018.513 · 981.489 Hz, 1018.513 · 981.487 | −9.28 · −9.29 dB |
| 3, right, 14 s | 10.2 m · 29.7 ms | 1020.414 · 979.593 Hz, 1020.412 · 979.588 | +9.17 · +9.18 dB |

- The reference tone runs through the same path in open air. Expected pitch is f₀ (1 + v · u / 343) for a moving listener and a still tower. The pitch crosses 1 kHz within 12 samples of the closest approach, 384,000, 528,000 and 672,000. Over the last second before it the level rises 2.25, 2.27 and 2.25 dB against 2.27, 2.24 and 2.27 dB from the gain law 11 m / max(r, 11 m), all within 0.03 dB. That law is flat at unity inside 11 m: the fixture passes towers 1 and 3 at 10.2 m, so their gain stays at unity for the 0.825 s the listener is within 11 m, and only the second before that is a 1/r rise. The fixture moves at 10 m/s, so the whole bend is about 0.7 semitone.
- All 757 other contributions in the score, keyed by event, bus and first sample, are bit-identical to the authored render in both spatial versions. A repeat render is identical. Every output is finite. The last tower sample is at 15.60 s for the fixture and 15.65 s for Aether (sample 750,973), so no tail is cut. No clip has a sample at full scale. The highest AAC true peak is −0.8 dBTP in the isolated tower passes.
- On the film's own path, also in open air, right minus left at each cue is +8.28, −7.34 and +7.43 dB against +8.31, −7.33 and +7.51 dB from the pan law on the camera's right axis. The sides sit narrower than the fixture's because the camera looks 20–24° off the towers' axis.
- Over 6.5–15.5 s the tower stem is 5.3 dB louder on the fixture and 2.3 dB louder on the Aether path than on the authored pass. The 1/r gain falls more slowly than the drawn field. Unity gain is at 11 m. The matching gains of the three mixes differ by 0.6 dB.

**Lightning at a known distance.** Director places the synthetic flash at 5.00003125 s and an arrival 0.12503125 s later. Both are half-sample ties at 48 kHz. A still source 42.88571875 m away at 343 m/s has exactly that delay. A click scheduled on the flash cue, sample 240,002, first sounds at **246,004**, which is Director's `arrival_sample`. Each value is rounded to even and then added: 240,002 + 6,002. Rounding the sum would give 246,003, and applying the delay twice would give 252,006. Thunder from the same place first sounds at 246,005, one sample after the arrival, because its own attack starts at zero.

### The film's own paths

[paths.cpp](../paths.cpp) transcribes the shader's `track`, roll and camera into double-precision C++ using `engine/cinema.hpp`. [paths.py](../paths.py) exports half-frame knots, the camera's right axis and towers 4, 9 and 12 of `towers()`. It refuses to run if `base.metal`, `world.metal`, `flight.metal`, `engine/cinema.hpp` or `paths.cpp` itself no longer match their pinned SHA-256, and Director's contract pins the same five. The export names its own frame, `windward.world.x-right.y-up.z-forward`: the shader's world in metres, from the shader's origin. The listener is the camera. Each tower is a still point on its axis at the glider's height when the pass is scored. Aether also evaluates when the camera crosses each tower's z plane and when it is closest. A separate comparison of the Metal camera with all 1,729 CPU knots stayed within 0.1 mm.

**The authored times stay.** Pass cues at 8, 11 and 14 s follow the glider's choreography. The camera trails the glider and reaches the same z plane later. The camera, the towers, the score's times and every reference hash are unchanged, and so is Director's strict D0.3 fixture.

**Before: D0.3 refuses the film's paths.** The export writes D0.3's integer-metre view on a 0.5 s grid, pins it and runs `director.motion` unchanged. That view carries D0.3's demo frame name so D0.3 rules on timing alone. D0.3 requires the camera to be level with each tower at exactly 8, 11 and 14 s. Pass 1 gets through only by integer rounding: at 8 s the camera is at z = −281.06 and the tower at −280.9, and both round to −281. It stops at pass 2: `pass.tower.2: camera at z=-213 expected at 11 s, got no knot`. At 11 s the camera trails the glider by 7.38 m. That refusal is still recorded and tested.

**After: Director's opt-in profile accepts them.** Profile `windward.aether.1` is a second, opt-in Director validation profile alongside D0.3. It checks the full-precision `motion.json` that the render reads. Director checks the structure of every knot and compares geometry with independent measurements around the three crossings. Elsewhere it trusts Aether’s exporter and declared source hashes. A modified export can still contain detours or gradual rolls between passes. The score anchors, z-plane crossings and closest approaches stay separate.

```sh
uv run --python 3.12.9 python -S examples/windward/paths.py output/real
uv run --python 3.12.9 python -S -m director.windward_aether director/windward.json output/real/motion.json director/windward_aether.json
```

What the profile checks:

- The [contract](../../../director/windward_aether.json) pins the format, the profile's own metre frame, listener, knot rate, the five source hashes, tower IDs and order, shader indices and sides. Per tower it pins the crossing sample, the distance at the crossing and the signed offset along the camera's right axis, all measured independently from the half-frame knots. The pin file contains no export hash.
- Director requires the project, clock and timeline stamp, all 1,729 knots at exact times [i, 48] with finite positions, and unit right axes that never turn 60° or more between knots.
- Each scored cue must still be D0.3's 8, 11 or 14 s on the project clock, the single point `score.render` plays. A timeline that moves a pass and is re-stamped is refused; retiming sunrise, which the paths do not depend on, is accepted with the same handoff.
- Exactly one knot interval may bracket each tower. Director finds the crossing with a cubic through the four knots around it, rounds it once and compares it with the pin. Aether's reported crossing must agree within 0.01 sample, and the crossing must clear the rounding boundary by more than that. Two-knot linear interpolation is not enough here: it misses the curved crossing by up to 0.18 sample, and on tower 3 it lands at 675,686.49, 0.01 sample from the other rounding. The cubic puts tower 3 at 675,686.32 and agrees with Aether to 0.0001 sample.
- Distance at the crossing must be 13.280, 13.928 and 13.475 m, and the signed right-axis offset +12.390, −12.625 and +12.387 m, each within 5 mm.
- The side must agree on both the exported right axis used for panning and world x.
- The closest knot must follow the crossing interval, be a local distance minimum and be nearer than the crossing. Aether reports `closest_sample`. Director bounds the time to within one knot (1,000 samples) of that minimum.
- The handoff is stamped and carries the export's SHA-256. `spatial.py` builds its paths only from the payload `director.windward_aether.check` parses from the bytes it hashed. The report records both hashes as evidence. They hash this machine's double-precision output, so no contract or test pins them; the tests compare a fresh report with the committed one on stable fields instead.

| Pass | Authored cue | z-plane crossing | Crossing − cue | Closest approach | Distance at crossing · closest |
| --- | ---: | ---: | ---: | ---: | --- |
| 1, right | 384,000 | 384,375 | +375 (7.8 ms) | 394,877 | 13.28 · 12.37 m |
| 2, left | 528,000 | 530,943 | +2,943 (61.3 ms) | 540,703 | 13.93 · 13.06 m |
| 3, right | 672,000 | 675,686 | +3,686 (76.8 ms) | 684,028 | 13.48 · 12.78 m |

The camera also drifts sideways, so it is closest about a quarter of a second after each cue. In the render each tower is therefore loudest after its musical cue. That is the picture's geometry, reported here rather than hidden. At 23–25 m/s the reference bends by about +1.0 and −1.1 semitones, within 0.15 Hz of the prediction at 1 kHz. Its pitch crosses 1 kHz within 37 samples of each closest approach. During the passes the camera looks 20–24° off the z axis, so pan follows its right axis, not world x.

[test_director_aether.py](../../../tests/test_director_aether.py) feeds the profile wrong, missing and stale data, and each must be refused:

- stale or missing source pins (a shader, `cinema.hpp` or `paths.cpp`), a stale timeline, wrong format, frame (including D0.3's demo frame), unit, listener or clock, extra fields
- a timeline re-stamped after moving pass 1 to 8.5 s
- a missing knot, inexact or float times, NaN, infinity, strings or bools as numbers
- a zero, non-unit, flipped or swinging right axis
- swapped or renamed towers, a wrong shader index or side
- a moved tower, even with matching evidence: the independent pin still refuses it
- wrong crossing knots or crossing time, a crossing 0.02 sample off, tower 3's linear-interpolation crossing, a bound wide enough to reach a rounding boundary, a tower 1 cm wider, a wrong pinned distance or offset sign, and a closest approach that is not a minimum

**Sea control.** The sea is modeled as a plane at y = 0 that reflects 0.8 of the sound, rolled off above 4 kHz. Its image is Δ metres farther away, so the sum has notches at odd multiples of c / 2Δ, 16–39 dB deep. As the camera approaches and leaves a tower, Δ changes and the notches sweep. Noise through both environments puts the deepest notch within 10% of a predicted odd multiple at every row of the table below.

| Tower, 1 s before · at · 1 s after closest | First notch, predicted | Deepest notch measured (multiple) |
| --- | --- | --- |
| 1 | 112 · 47 · 90 Hz | 111 (1) · 231 (5) · 85 (1) Hz |
| 2 | 199 · 138 · 322 Hz | 205 (1) · 680 (5) · 290 (1) Hz |
| 3 | 162 · 55 · 87 Hz | 161 (1) · 56 (1) · 79 (1) Hz |

Tower 2 stands lowest, at 2.4 m, so its Δ is smallest and its notches sit highest: about 200 Hz down to 140 Hz and back up past 300 Hz. They sweep through the drone's 128–333 Hz noise band. This matches the pitched sweep the reviewer's 16 kHz mono audition heard on tower 2. The [control clip](proof/windward-spatial-sea-control.m4a) plays the open-air render and then the same path with the sea. Its first segment carries only the Doppler bend. The reflection raises the tower stem by 1.2 dB and, being nearly central, narrows each side: right minus left at the cues becomes +7.54, −7.13 and +6.91 dB. Whether the film keeps this flanging, softens the sea coefficient or drops it is a creative call left open. Human full-band stereo approval is still pending.

**Orbit is refused.** The Last Drop's Cinema camera reaches 8.9 × 10⁶ m/s. `place` refuses any source or listener faster than half the speed of sound in its medium, so the path never reaches the Doppler model.

### Under water

[lastdrop-underwater.m4a](proof/lastdrop-underwater.m4a) plays R0.4's water contact three times. First it is dry and centred, as in R0.4. Then it is heard from 0.6 m away in the air. Last it rings 0.1 m below the surface and is heard 0.4 m down. Each version is set to the same RMS. These placements are modeled for this comparison, not taken from a Cinema path. Both listeners are 0.58 m from the source. Sound arrives after 82 samples in air and 19 under water at 1,481 m/s. The spectral centroid falls from 3,400 Hz to 898 Hz. Under water the surface reflects with inverted sign. Close to the surface this cancels much of the low end, so the submerged version needed 13 dB more gain. The 1 kHz low-pass stands in for hearing through water. It is a film convention, not propagation loss over half a metre.

### Limits

These are modeled approximations. The model uses point sources radiating evenly, 1/r spreading with unity at a chosen distance, and no air absorption, ground effect or wind. Panning is level-only, with no interaural delay or HRTF. Reflections are first-order from infinite planes with assumed coefficients. The medium is still. Moving paths are read by linear interpolation between knots, so a path with sparse knots bends pitch in steps. The source signal is read at fractional delays by linear interpolation too, which rolls off high frequencies: at a half-sample position by 1.2 dB at 8 kHz and 3 dB at 12 kHz. The half-speed-of-sound limit applies to the fastest interval anywhere on a path, not only while it sounds. The tower sound is the authored drone, stationary at the tower. The authored cue times and the shader's towers are kept by direction. The profile reports the picture's offsets and does not reconcile them. It is specific to Windward and is not a general scene validator. The fixture does not reproduce the shader's geometry. The sea coefficient and roll-off are assumed. These checks are engineering measurements. A 16 kHz mono model audition found the sea reflection most apparent on the second tower. Open air keeps that sweep out of the path comparison. Human full-band stereo review remains open.

## Instruments

The acoustic instrument samples are from [Versilian Studios Chamber Orchestra 2 Community Edition](https://github.com/sgossner/VSCO-2-CE/tree/440300901dfe9275fd84e0b7763af1f8443ae62e) under CC0 1.0. The complete license is in LICENSE-VSCO.txt. [samples.json](samples.json) records the source revision, license, path, size and SHA-256 of each sample, and the key and MIDI pitch it is mapped to. All musical sequencing, sound effects and mix settings are in score.py.
