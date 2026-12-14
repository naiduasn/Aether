# The Last Drop · Integration 0.8

[Play the film](proof/flight.mp4) · [Compare clay above the new picture](proof/compare.mp4) · [Try the two camera aims](proof/aim.mp4)

One silent move, 60 seconds at 24 fps, 960 × 402. The camera stays with the bead as it leaves the blade. The first ring opens onto the gravel bed, then the banks recede into cloud and the planet takes the place of the bead. The clay panel in the comparison is the original [Cinema animatic](../lastdrop/proof/journey.mp4) aligned by frame ID. No clay frames, titles, dissolves between movies, audio assets or score imports enter the preview.

![Clay above Integration at each instant](proof/comparison.png)

Read across each row of pairs. Frames 0, 189, 270, 589, then 790, 945, 1040 and 1439.

## Rebuild

From the repository root on Apple silicon with Xcode command line tools, FFmpeg and ffprobe. Measured on M2, macOS 27.2.1 build 26B131, Apple Clang 21, FFmpeg 9.0.2 with libx264. Use a fresh directory with at least 4 GB free.

```sh
work=build/drop08
uv venv --python 3.12.9 "$work/env"
uv pip install --python "$work/env/bin/python" numpy==2.5.5 pillow==13.0.0
py="$work/env/bin/python"
"$py" -m examples.integration.aim "$work/aim"
"$py" -m examples.integration.bank "$work/bank"
"$py" -m examples.integration "$work/film" --handoff
"$py" -m examples.integration.check "$work/film"
"$py" -m examples.integration.handoff "$work/film"
"$py" -m unittest examples.integration.test_integration examples.motion.test_motion
"$py" -m unittest discover -s tests -p 'test_director*.py'
```

Only the third module invocation renders the film. Omit `--handoff` for picture alone. Use `--reuse` on the same film directory to recheck the receipts and encode again. This deliberately consumes that saved take. The saved shader hash is informational. This mode cannot detect stale shaders or reuse individual parts, and it rejects a different timeline revision even for a sound-only edit. Use a new directory after a renderer edit. Run the checker again after encoding. The optional historical mixer test uses `uv run --frozen --project resonance python -m unittest examples.motion.test_foley`.

## The camera test

The [aim comparison](proof/aim.mp4) uses the same 151 shutter centres from frame 144 through 294, with the standalone 120-step water shader in both panels. Cinema above, pitch tracking below. Projected Motion centroid in pixels below centre, with negative values above it.

| Frame | Cinema | Integrated aim |
|---:|---:|---:|
| 169 | 9.4 | −42.8 |
| 189 | 112.4 | −1.7 |
| 192 | 110.3 | −0.7 |
| 250 | −92.5 | 33.6 |
| 263 | −5.6 | 50.1 |

The pitch leads the leaf turn, so the bead moves up briefly before the hang. It travels down about 51 px from release to first touch with small deviations. Peak forward-vector step was 0.0108 and peak second difference 0.00143. The Hermite correction eases out by 294. Cinema’s eye, focus, exposure, listener and default aim are unchanged. The bead still follows [Motion](../motion/profile.py).

![Decoded landing, frames 262 through 265](proof/landing.png)

The matched wave-off control changed 0, 313 and 5,914 pixels by more than three levels in any RGB channel at 262–264. Those are raw test counts. The strip above comes from the actual H.264 film. Look under the bead at 263 and outside it at 264. First contact and visible growth are different sync choices.

## River reflections

[Frame 589, 120 steps above 600](proof/bank.png). On nine poses from 552 through 600 every six frames, the diagnostic used 24,000 primary rays per pose. For the 62,770 visible water samples it traced the masked reflection from 3 mm above the surface with the production 0.006 cone. The quarter-step march found 22,030 terrain hits before trees within 120 m.

| Cap | Missed hits | Depth error over 5% on hits | Horizontal neighbouring miss pairs | 49 frames incl. setup |
|---:|---:|---:|---:|---:|
| 120 | 2,851 | 2,909 | 1,211 | 32.11 s |
| 600 | 19 | 114 | 0 | 35.02 s |

Both timed passes overlapped the aim test. The observed 9% increase is indicative. Fewer long streaks cross the channel. In the lower right third (x ≥ 640, y ≥ 201), both runs had 1,585 bright pixel observations (RGB mean > 220) and 3,121 changes in that mask between frames. Sparkle persists. Integration uses 600 in both water renderers to preserve their overlap. Standalone defaults remain 120. The primary-ray test at 576 measured 0.629% over 5% error before trees and 0.383% after, bounded at 0.8% and 0.5%. The shared forest test cannot detect trees missed in both marches.

## Director and sound

[Timeline](../../director/lastdrop.json) · [Picture receipt](proof/picture.json) · [Frame ledger](proof/frames.csv) · [First-mix pack](proof/sound.json)

The provisional Director revision is `6bcaaee8faaef87dbf7d4a2e5ef33c1eca60aaa7ca0e1f1ae3c8e78cfbbbd356`. The revision identifies the clock and cues. File hashes separately identify this render. Director v2 takes decimal seconds. Where frame starts repeat in decimal, point cues round up to the next nanosecond and exclusive span stops round down. The two decimal edges at 1016 differ by 1 ns. Both round to sample 2032000. Use the resolved half-open frame ranges and integer samples, never floor the end timestamp to get a stop. The Motion markers retain exact rational seconds.

The renderer consumes the three ranges and two overlap ranges. It checks release, underside contact, first ripple and centroid against the model. Every trace ID and packed Metal pose is checked against the tracked CPU export, including the overlaps. Handles are rendered twice and must match in RGBA before encoding. Only the incoming copy appears in the movie. The CSV records zero-based IDs, PTS, source hashes and decoded luma measurements. The checker tests every timestamp and duration and compares decoded limited-range luma to the raw input every fourth pixel on each axis. The global luma limits can miss a neighbouring frame substitution during slow movement. Frame ordering relies on the raw traces, sequential encode and timestamps. Lossless master verification remains open.

Read the published pack without Metal or instruments with `python -m examples.integration.handoff examples/integration/proof`. The [reader](handoff.py) returns the cue sheet, camera and trajectory from `load_pack(Path(...))`. The `lastdrop.sound.1` JSON has a revision, clock, sibling file hashes, thunder policy and `cues`. Each value is a one-element array for a point or a half-open pair for a span, in absolute 48 kHz samples per channel. There are 2,880,000 per channel. These are targets for Resonance. No listening approval or mixed-track measurements are implied.

| Event | Frame or interval | Sample or interval |
|---|---:|---:|
| Slide | [0,192) | [0,384000) |
| Release and fall | [192,263) | [384000,526000) |
| Underside, ripple, piano D and splash | 263 | 526000 |
| Centroid (historical drop.impact) | 264 | 528000 |
| Storm and off-screen discharge | 960 | 1920000 |
| Cloud base | 976 | 1952000 |
| Thunder arrival | 996 | 1992000 |
| Breakthrough | 1028.5 | 2057000 |
| Space | 1180 | 2360000 |
| Orbital hush | [1300,1324) | [2600000,2648000) |
| Limb reveal | 1324 | 2648000 |

Use Ascent for the first orbital audition. Thunder is an editorial delay of 72,000 samples from discharge. The listed arrival already includes it. There is no visible lightning or distance simulation. Mute the full mix including tails during the hush. Picture continues throughout. The reader checks the 1,350 m, 3,550 m and 90 km crossings and first corner ray missing Earth on the half-frame grid. The historical [Conductor](../lastdrop/climb.py) and [Motion proofs](../motion/proof/) remain unchanged.

[Camera](proof/camera.json.gz) is gzip JSON `aether.camera.1` with Cinema projection, camera knots and camera/listener paths only. [Trajectory](proof/trajectory.json) is `aether.trajectory.1` through frame 264 with [markers](proof/markers.json). Both use planet-centred metres, X right, Y up, Z forward, and intervals of [start rational seconds, stop rational seconds, start XYZ, stop XYZ]. Drive the slide from horizontal speed and fall from vertical speed using Motion’s trajectory reader. Cinema’s historical source in the working export positions the dolly only.

## Joins and cost

All 24 Motion and 16 World tail frames matched their incoming counterparts byte for byte. The 1,440 decoded presentation timestamps were exactly i/24 s with duration 1/24 s. No consecutive decoded luma images were identical. Peak sampled mean absolute luma error against source was 1.76 levels. Frame-to-frame mean absolute changes around 432 were 18.49, **18.26**, 18.15 levels, and around 1016 were 1.37, **1.36**, 1.40. The largest change was 19.58 into frame 416 as the gravel races past. Shadow edges on snow remain sharp. The right ridge loses detail in cloud well before the second handoff. Hush frames still move, with mean luma from 108.13 to 121.44.

**The 20-second goal remains open.** A fresh directory took 386.07 s for build, generation and raw receipts plus 16.37 s for verified assembly through MP4, **402.44 s combined**. These were separately timed stages, excluding the intervening pause, review media and decoder checks. Metal system caches may be warm from the probes. A second silent `--reuse` invocation took **10.02 s wall** including startup (9.90 s internally) and reproduced the MP4 byte for byte. This rechecked and encoded existing pixels. The roadmap target includes changed sound and muxing after an edit.

The published pack corrects the fall and orbital silence stops to frames 263 and 1324 exclusive. For this one revision change we compared the resolved Aether digest, all picture cues and all sound sample positions against the original take. All matched. We carried the raw receipts into the corrected cut, preserving their original revision in `rendered_revision`, and repeated validation and assembly. That run took 49.39 s for silent assembly alone. The MP4 revision tag and file hash changed. The encoded video packets, camera knots and frame ledger stayed identical. A fresh render from this checkout uses the corrected revision throughout.

![Joins, climb and orbital passage](proof/joins.png)

Rows show 430–433, 1014–1017, storm through breakthrough (960, 976, 996, 1028) and orbit (1300, 1323, 1324, 1439).

| Renderer | In film | Extra tail | Measured seconds incl. tail | Seconds per rendered frame | Modelled production minutes |
|---|---:|---:|---:|---:|---:|
| Motion | [0,432) | [432,456) | 136.49 | 0.299 | 34.5 |
| World | [432,1016) | [1016,1032) | 218.97 | 0.365 | 56.8 |
| Atmosphere | [1016,1440) | none | 28.79 | 0.068 | 7.7 |

**Planning model.** Multiply each measured mean by its 432, 584 or 424 delivered frames, four times the pixels at 1920 × 804 and four shutter evaluations with today’s spatial sampling per evaluation. At linear scaling, allow another 20% for I/O, filtering and export, giving 1.98 h. Substituting the [Radiance fixed-shot](../radiance/) 8.36 s/frame benchmark for all 432 opening frames instead gives 2.49 h with that allowance. Neither model measures production quality, animated caustics, EXR throughput, retries, sustained thermals or a ten-hour run. The fixed-shot estimate does not include extra shutter evaluations for the opening.

**Credits.** Built on Aether’s [Cinema](../lastdrop/), [Motion](../motion/), [World](../world/), [Atmosphere](../atmosphere/) and [Director](../../director/) examples. Fable flagged the reversed screen travel. World’s review supplied the reflection hypothesis. The [Resonance climb](../lastdrop/conductor.md) supplies the geometric cue definitions and Ascent suggestion. All new footage is procedural. No external reference footage or music is embedded.
