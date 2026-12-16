# Godot-solved performances for The Biscuit (opt-in)

This experiment follows [F5](cartoon_f5.md). F5's creative review found faults in the authored performance itself: feet slid, the biscuit passed through the table, the hide popped and the holds looked dead. These faults appeared on both renderers. This record tests whether motion solved by Godot's own animation nodes fixes them, independent of the renderer. It reruns the same F5 suite on the same worker and compares the result with the frozen [#52](https://github.com/naiduasn/Aether/pull/52) movies.

The work is opt-in. Defaults, the F0 contract, both adapters, the Farm and the original F5 harness behave exactly as before. All benchmark pictures and audio came from `worker-03`. The editor machine ran headless Godot for pose data and decoded fetched movies for review. One separate local unit test generated temporary synthetic frames and audio, excluded from the benchmark.

## How it works

`examples/biscuit/performance.json` starts from `speech.json`. It keeps the same cues, cuts, camera, set, props, dialogue and sound. It uses `cast/milo@3`, which is Milo's `@2` art split into articulated parts: thigh, shin, foot, upper arm, forearm, paw, a two-bone tail and half-closed and closed eye drawings. Alongside ordinary F0 actions, a performance may hold four high-level solver actions:

| Action | What the author writes | What Godot solves |
| --- | --- | --- |
| `walk` | `to_x`, step interval, footfall cues to `sync`, `at`/`until` | Root travel along a sine-ramped path that ends on the last contact. Stance plants under the hip. Each swing follows an eased arc with a lift. Both legs are solved by `SkeletonModification2DTwoBoneIK`, with a hip bob derived from leg reach. Every `sync` cue must land on a contact, or the bake refuses. |
| `ik` | Arm target path of points or set sockets (`table.plate`), frames, ease and optional `behind` | `Curve2D` path sampled with `Tween.interpolate_value` easing, then the arm solved by `TwoBoneIK`. Each path continues from the previous one's last point. `behind` names occluders, and the depth swap lands on the frame of least overlap. |
| `blink` / `breath` | Blink frame and count / a single breath at frame 0 with angle and positive period | Half-closed and closed eye drawings. A small body breath on twos, counter-rotated in the head. |
| Follow-through (implicit) | Nothing | `SkeletonModification2DJiggle` on the tail and both ears, driven by root acceleration as gravity and settled exactly when at rest |

`python -m director.cartoon_perform bake LIBRARY PERFORMANCE.json OUT.json [--metrics M.json]` resolves the project with Director. It writes a data-only request, runs the pinned Godot 4.7.1 (`--headless --script`, no viewport, drawing or movie) and reads back per-frame joint values. It then writes an ordinary F0 project: one key per channel wherever a value rounded to 0.01 changes, plus the authored drawing and z steps. The result passes `cartoon.prepare`, so renderers and the Farm read it unchanged. Farm inputs gain no executable code, because the worker receives only the baked JSON.

**Seekability.** The bake is a plain time-indexed key list, and Director evaluates any frame directly. The shuffled seeks below stitch to identical hashes.

**Editability.** `cartoon_f5 variants --perform` applies each F5 edit to the high-level performance, then re-bakes it. Predicted ranges come from comparing two bakes, not from hard-coded expectations.

### What Godot solved, and what Python does

Godot solves the bones. `Skeleton2D`/`Bone2D` hold the rig. `TwoBoneIK` places both legs and the arm. `Jiggle` provides the tail and ear follow-through. `Tween.interpolate_value` handles every eased channel, and `Curve2D` defines the arm paths. Python only resolves the project and writes the request, then turns Godot's answer into keys and checks it. The metrics file records the Godot version and binary hash with each bake.

Three corrections were needed to make Godot's answer usable as deterministic keys:

- **Jiggle leans into steady motion.** Godot 2D Jiggle leaned the ears about 19° forward during a steady walk. The solve runs in the root's frame and feeds the root's acceleration in as Jiggle gravity. A chain within 0.3° of its pose with the root at rest is `reset()`, so holds come out exactly still.
- **Float32 IK drifts with history.** The arm angles shifted about 1e-4° depending on earlier frames, which flipped rounded keys in frames an edit never touched. `refine_arm` re-solves the same two-bone configuration Godot chose in double precision. The largest correction in the film is 0.078°.
- **The rig cannot reach behind itself.** The arm (20 + 18 + paw) cannot carry the biscuit outside Milo's back silhouette. The hide therefore shifts the shoulder 18 units toward his back while the arm swings, and only then swaps depth. The elbow keeps one bend direction throughout.

## Measured motion

Bake metrics are identical across all six F5 variants unless the edit moves that beat:

| Defect in #52 | Measure | #52 original | Godot-solved |
| --- | --- | --- | --- |
| Feet slide | Solved stance drift of each planted ankle | — | ≤ 0.011 stage units over 6 stances per leg |
| | Consecutive walk frames with at least one ground-level foot edge within 1 px of its previous position | ThorVG 3/79, Godot 1/79 | **79/79 on both** |
| Pickup through the table | Paw-to-biscuit at attach (frame 168, unchanged) | — | 0.005 units |
| | Decoded biscuit centre, frames 168 → 176 → 178 → 182 → 188 | (612,363) → (608,376) → (605,381) → (599,388) → (599,388), sinking through the table top while over it | (612,363) → (605,349) → (591,349) → (578,374) → (578,392): lifted, pulled clear inward, then lowered |
| | Minimum clearance of the held biscuit's ellipse above the table top while over it | negative | 3.0 units over 12 frames |
| Hide pops | Decoded visible biscuit area (world units², ThorVG) at frames 236, 237, 245, 246, 247, 248, 249 | 71, 0, 0, 0, 0, 0, 0 (half gone at 236, gone at 237) | 150, 150, 135, 97, 43, 6, **0** |
| | Solved arm overlap with the body at the depth swap | — | Swap at 243 with 47/606 samples overlapping. The biscuit is then 92% → 86% → 60% → 23% → 3% → 0% visible over 244–249 and stays hidden. |
| Dead holds | Within-shot frame transitions with changed pixels (356 total, a measure of activity only) | ThorVG 162, Godot 172 | ThorVG 316, Godot 337 |

The arm IK misses its target by at most 0.06 units, at the full stretch to the plate. Attachment stays at frame 168, and shot boundaries, camera, cues, dialogue and sound are unchanged. Full-film PCM matches #52 (`193d038c7fc3`) on both backends.

**Visual difference from #52** (mean absolute RGB difference / fraction of pixels changed by more than 24, base film):

| Shot | ThorVG | Godot |
| --- | --- | --- |
| wide `[0, 96)` | 1.58 / 1.4% | 1.62 / 1.3% |
| medium `[96, 192)` | 1.31 / 1.1% | 1.32 / 1.0% |
| close `[192, 264)` | 3.15 / 2.7% | 3.18 / 2.4% |
| reply `[264, 360)` | 0.84 / 0.7% | 0.83 / 0.5% |

**Creative review** of decoded contact sheets at frames 36–51, 166–196, 238–253 and 296–359, on both backends:

- **Gait.** It now reads as a step. One foot stays planted while the other lifts and swings, the body bobs, and the tail trails.
- **Pickup.** It reads as a deliberate lift off the plate and back to the chest.
- **Hide.** It reads as Milo swinging the biscuit behind his back. It is still visible outside the back silhouette for about four frames, then goes behind the body. The upper arm stays visible tucked behind him.
- **Reply.** Blinks, breath and ear settle keep it alive, but it remains a gentle performance.

Godot and ThorVG show the same motion. Godot's edges are still aliased, as recorded in F5.

**Recommendation.** Use Godot to solve the motion and ThorVG to draw it. Both renderers show the improved walk, pickup and hide in the decoded frames. The experiment changed the rig, choreography and solvers together, so it cannot isolate the contribution of any one change. A real-time viewing with sound and muted remains open.

## F5 rerun

Settings are the same as F5: `worker-03`, one job at a time at priority −10, Godot `75dbe40f…` and ThorVG `fd5b8d95…` pinned on every job, and worker revision `04c9bdc`. **Submitted engine `185216d`**, from receipts, is pinned separately with `--engine` and checked against every receipt. The run used code `d4b27d4`. Later changes add metrics and validate inputs. The recovery check compares both projects with the submitted baseline, including the baked keys. Only the title may differ.

The suite ran 76 main jobs (75 published and 1 cancelled on purpose) plus 3 ThorVG 1440p recovery jobs. **`report.json`: 239 checks passed, 0 failures, 0 gaps.** That covers:

- cold, warm, fresh-export and shuffled-seek hash equality
- edits changing exactly the predicted frames on both backends
- stem and PCM equality, including the 24,000-sample Mum shift
- no shimmer on held frames
- Godot resume reusing 192 verified frames

As in #52, the ThorVG 960 × 540 cancel missed its job. The 1440p recovery's interrupted job reused 192 frames on resubmit (wide and medium), and a fresh-title control reused 0. Both produced the same MP4 (`6c8b1d944b98ae1b`) and the #52 PCM.

**Predicted and verified edit ranges** (start inclusive, end exclusive):

| Edit | #52 | Godot-solved |
| --- | --- | --- |
| `spot+12` | `[60, 83)` | `[60, 99)` — the ear follow-through extends three frames into the medium shot, verified in the full export beyond the 96-frame preview |
| `mum+12` | `[207, 223)` | `[207, 249)` — the startle and blink shift. The hide cue stays at 236, with pose differences through 248. |
| `reply+12` | `[276, 288) [289, 295) [299, 316)` | Those, plus `[322, 328)` for the re-timed blink |
| `voice` | `[276, 279) [280, 287) [295, 298) [300, 302)` | Same |
| `camera` | `[192, 264)` | Same |

**Wall times.** These are medians in seconds with ranges in brackets, three trials. The control is the frozen #52 F5 run.

| Job | Godot Director | Godot creator wait | ThorVG Director | ThorVG creator wait |
| --- | --- | --- | --- | --- |
| Full film, cold | 13.71 [11.76–14.41] (#52 11.45) | 28.48 [26.13–28.80] (#52 26.05) | 3.26 [3.26–3.37] (#52 3.17) | 17.50 [17.38–17.60] (#52 17.55) |
| Full film, warm | 3.57 (#52 3.61) | 17.47 (#52 17.97) | 2.60 (#52 2.65) | 16.67 (#52 16.55) |
| `spot+12` | 3.99 (#52 4.11) | 18.39 (#52 18.84) | 1.47 (#52 1.43) | 15.41 (#52 15.79) |
| `mum+12` | 3.35 (#52 3.69) | 17.93 (#52 18.39) | 1.31 (#52 1.36) | 15.68 (#52 15.34) |
| `reply+12` | 3.96 (#52 4.37) | 18.21 (#52 19.56) | 1.46 (#52 1.39) | 16.00 (#52 15.51) |
| `voice` | 4.31 (#52 3.86) | 18.48 (#52 18.21) | 1.43 (#52 1.42) | 15.64 (#52 16.33) |
| `camera` | 3.42 (#52 3.57) | 18.13 (#52 17.89) | 1.30 (#52 1.28) | 14.99 (#52 15.47) |
| 1080p close-up | 6.52 (#52 7.00) | 20.53 (#52 21.36) | 2.32 (#52 2.40) | 16.57 (#52 16.36) |

Godot's cold pictures take about 1.3 s longer (10.80 vs 9.45). The baked film carries 334 actions with about 2,650 keyed values over 21 parts, against 18 authored actions in `speech.json`. The measurements include only three trials per timing row. Claim latency is still about 8.4 s, so neither backend meets 10 s end to end, as before.

**Bake time.** The bake runs on the editor before submission and is not in these numbers. It takes about 2.5 s per variant on this machine.

## Limits of the Milo benchmark

- **One character and one film.** The solver handles one rig actor per performance. The original benchmark used fixed Milo proportions. The [recast below](#13a--recast-the-biscuit) keeps the joint names and spring tuning and measures the limbs from the rig.
- **Walk.** The walk is crouched, with a 5.5–7 unit bob, because a 41-unit stride must stay inside a 44-unit leg. Only the contacts at frames 40 and 80 carry the existing footstep sounds. Sound is deliberately unchanged.
- **Hide.** It depends on the shoulder shift. The biscuit shows outside the back silhouette for about four frames before going behind the body. No matte or back-turned pose was needed.
- **Contacts are kinematic.** Contacts are planned by the solver, not simulated. There is no foot–floor collision or physics body.
- **Rounding.** Keys are rounded to 0.01. The rounding plus the double-precision arm refinement is what keeps edits local. A different Godot build could solve differently, so the metrics record the binary hash.
- **Requirements.** The bake needs the pinned Godot on the editor machine. Its tests skip without it, or without the synthetic WAV library (`AETHER_BISCUIT_LIBRARY`).

## Reproduce

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
f5() { uv run --frozen --project resonance python -B -m director.cartoon_f5 "$@"; }
LIB=/path/to/biscuit/library      # verified synthetic WAVs, plus cast/milo/3.json
OUT=/path/to/internal-disk/evidence
mkdir -p "$OUT"
ENGINE=$(git rev-parse origin/main)  # freshly fetched Farm engine revision
uv run --frozen --project resonance python -B -m director.cartoon_perform bake $LIB examples/biscuit/performance.json $OUT/baked.json --metrics $OUT/metrics.json
f5 variants --perform --library $LIB --out $OUT
f5 run --library $LIB --out $OUT --release /path/to/farm-release --engine "$ENGINE"
f5 recovery --perform --library $LIB --out $OUT --release /path/to/farm-release --engine "$ENGINE"
f5 report --library $LIB --out $OUT
AETHER_BISCUIT_LIBRARY=$LIB uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_perform -v
```

Without `--perform` and `--engine`, `cartoon_f5` behaves exactly as in #52.

## 1.3A · Recast The Biscuit

Use the same performance with [Juniper](../examples/biscuit/library/cast/juniper/1.json), a red squirrel. The actor ID stays `milo` so all authored cues, camera trims, attachments, dialogue and temporary audio still apply. Only the cast reference and its Library pin change before solving. The original project and its lock stay untouched. First verify the original Library, then resolve the replacement and require every unrelated file to match its original pin.

Use a materialized Biscuit Library containing both rigs and the pinned speech WAVs. Write the baked data to a new folder outside the checkout. The following steps solve poses and restore the inputs without drawing frames.

```sh
mkdir -p "$OUT/juniper"
cp examples/biscuit/speech-film.json "$OUT/juniper/film.json"
uv run --frozen --project resonance python -B -m director.cartoon_perform bake \
  "$LIB" examples/biscuit/performance.json "$OUT/juniper/speech.json" \
  --cast cast/juniper@1 --metrics "$OUT/juniper-metrics.json"
uv run --frozen --project resonance python -B -m director.cartoon restore \
  "$LIB" "$OUT/juniper/speech.json" "$OUT/restored"
```

The solver accepts the shared biped hierarchy with a root at the origin, level hips and two legs of equal total reach. Rest segments point down the positive Y axis. It reads the left paw socket, both leg chains and the left arm from the replacement. Juniper has 25 + 26 unit legs and a 23 + 21 arm with a five-unit grip offset. Milo has 22 + 22 legs and a 20 + 18 arm with a four-unit offset. Both use the same authored stride, targets, spring settings and role. Check reach and occlusion for each new rig. This does not solve two simultaneous actors or automatically fit arbitrary skeletons.

**Remote check.** Submit the sequence through [the Farm](../farm/README.md) at width 960 with ThorVG. Compare against a separate bake without `--cast`. Repeat frames [144, 264) with the same project, then again with only its undrawn title changed to force fresh picture keys.

- On worker-03, engine `c6bdf90`, ThorVG `fd5b8d95…`, all six jobs passed decoded verification. The two full 360-frame exports had identical score PCM (`193d038c…`). Every Milo frame matched the previous motion benchmark. Every Juniper frame differed from Milo.
- The 120-frame cuts reused 120 and zero frames respectively. Both matched the full Juniper frame hashes at [144, 264) and produced the same MP4 (`4abe6c35…`). Preparing Juniper from the restored Library reproduced the original preparation.
- Two independent edits used restored inputs on fresh full exports with zero frame reuse. Adding `{"actor":"milo","at":0,"drawings":{"scarf":null}}` to the source actions removed the scarf across all 360 frames with identical joint keys. Separately, changing `cues.spot` from 60 to 72 affected only frames [60, 99), exactly the predicted interval. Both retained the full score PCM.
- Before rendering, Director measured a maximum planted ankle drift of 0.012 stage units across 12 stances. The grip came within 0.004 units of the biscuit at frame 168. The biscuit cleared the table by at least three units. Decoded stills showed the lift and gradual hide. The close shot crops the lower body. Review the acting at playback speed with production voices before approving a scene.

## 1.3B · Contact and weight

[`examples/biscuit/contact.json`](../examples/biscuit/contact.json) is a 14-second, two-actor scene in one room:

1. Milo and Juniper walk in from opposite sides.
2. Milo offers the biscuit and Juniper takes it.
3. It slips from her paw, lands and bounces.
4. Both look down, then at each other, and pause.
5. Juniper crouches and picks it up, breaks it in half and shares it.
6. Both eat and smile.

[`contact-film.json`](../examples/biscuit/contact-film.json) cuts it into a two-shot of frames [0, 172) and a closer shot of [172, 336). The source is data only. Director and the Farm read the baked F0 project unchanged, and no worker code changed.

**Two actors.** A scene names several rig actors, and each solver action carries `actor`. Each actor is solved by its own Godot pass. A path point may be a moving target: `{"socket": "milo.paw_l", "at": "transfer", "offset": [8, -1]}` or `{"prop": "biscuit_left", "at": "pickup"}`. Such targets are read from the previous pass's picture. The bake repeats until the requests stop changing, and refuses after eight passes. [`cast/juniper@2`](../examples/biscuit/library/cast/juniper/2.json) is Juniper mirrored to face left. The solver derives facing from the rig, so mirrored walks, lean, toe roll, leg and arm bend directions and follow-through all come out correctly. Late `root.y` keys after the last contact make a crouch, and the change feeds the tail's Jiggle.

**Contact.** Ownership stays the F0 attachment table. A row such as `{"prop":"biscuit_left","from":"milo.paw_l","to":"juniper.paw_l","at":"transfer"}` keeps the prop's world transform at the switch, so exactly one socket owns it on every frame. The taker's reach targets the giver's paw at that frame.

**Weight.** A `fall` action releases props at a frame:

```json
{"actor": "carrier", "after": "transfer", "offset_frames": 16,
 "fall": {"props": ["biscuit_left", "biscuit_right"], "floor": 474, "gravity": 1500, "bounce": 0.35,
          "friction": 0.8, "angular_damp": 6.0, "impacts": ["land", "bounce"]}}
```

It is timed like any action (`at`, or `after` a cue plus `offset_frames`). The bake rejects a release more than 0.5 units below the floor. Each named impact needs a unique cue across all carriers. A duplicated name is refused before the first solver pass.

- Godot Physics 2D (`godot_perform/fall.gd`, a `RigidBody2D` on a `WorldBoundaryShape2D`, 10 substeps per frame) runs from the props' world pose at release.
- The body inherits the hand's linear and angular velocity, a backward difference over frames R-1 and R. Its collision shape is the convex hull of the prop drawings.
- The answer keys the root of `cast/carrier@1`, an undrawn rig, and the props are attached to `carrier.hold` at release. The worker contract is therefore unchanged and every frame stays seekable.
- The first contacts take the names listed in `impacts`, in order. A contact uses the nearest frame after release and the first contact pose assigned to that frame. This lets the picture and sound meet on the same frame. Sounds and reactions may say `"at": "land"`. Moving the release therefore moves the landing, its sound and the reactions together.

### Measured before rendering

These numbers come from `bake --metrics` with pinned Godot 4.7.1 on the editor machine, with no pictures drawn.

- **Handoff (frame 116).** Milo's and Juniper's paw sockets are 8.07 units apart, the authored `[8, -1]` grip offset, so the paws close on opposite sides of the biscuit rather than coinciding. The biscuit moved 0.001 units on the frame its owner changed and 0 on the next.
- **Owners.** Each prop had exactly one socket owner on every frame. Both halves go Milo [0, 116), Juniper [116, 132), carrier [132, 222), then Juniper. `biscuit_left` passes to Milo at the share (250).
- **Release (frame 132).** Juniper is bringing the biscuit down to her chest when it slips. Its inherited velocity, the backward difference over frames 131–132, was (-45.9, -9.2) units/s. The per-frame steps across the release were (-1.91, -0.38), (-1.91, -0.38), (-1.90, 1.05) and (-1.90, 3.64): continuous, with gravity taking over. The first free step gains 1.43 units/frame of fall rather than the 2.6 of a whole frame of gravity, because of substep integration.
- **Impacts.** Landing was at frame 140 (675 units/s), the bounce at 146, and a quieter third contact at 148 (75 units/s) has no sound. Each contact frame shows the biscuit within 0.6 units of the floor. Maximum penetration was 0.064 units, or 0.143 after the handoff edit. The biscuit came to rest at frame 172, 7.9 units from Juniper's front foot and 12.2 from Milo's.
- **Feet.** Planted ankles drifted at most 0.011 units over 9 stances per actor, including Juniper's 40-unit crouch. Soles stayed at 473.995–474.005, against a floor at 474.
- **Reach.** Every arm reach was solved to within 0.0001 units, and no frame was a hold.
- **Original films.** `performance.json` baked byte-identically to the previous code for Milo (`77e90d8f…`) and the Juniper recast (`c5baf664…`).

### Remote check

All five scene exports ran on the worker. A separate run of `tests.test_cartoon` generated temporary synthetic clips and audio locally. Those fixtures are excluded from these results. For data-only checks, use the test command below.

Five jobs ran one at a time at priority -10 through the Farm CLI of release `04c9bdc`, pinned to worker-03 and ThorVG `fd5b8d95…`:

- `base`: full, with stems.
- `fresh`: a full export with its own undrawn title, so its picture keys were cold.
- `seek`: frames [138, 172), starting mid-drop.
- `handoff+12`: full, with stems, with the transfer moved 12 frames later.
- `handoff+12-seek`: frames [150, 184).

Worker revision `04c9bdc` and engine head `5b5f201` were recorded separately for every job. Each job took 15.5–26.2 seconds from submission to fetch. A script checked every claim below using only the fetched receipts, frame hashes, stems and decoded MP4s, and all 26 checks passed.

**Pictures**

- All five jobs passed decoded verification.
- The fresh export matched `base` frame for frame (`507ba3f1…`) and produced the same MP4 (`bd00a725…`).
- Both mid-drop seeks matched their full exports' raw frame hashes over the same range.
- The handoff edit changed exactly the 236 frames predicted by comparing the two bakes, [100, 336).
- No evaluated hold drew different pixels.

**Audio**

- The returned stem bus reproduced each full film's PCM receipt. The fresh export's audio equals `base`, and each seek's range PCM equals the matching slice of its full export.
- `biscuit_land` and `biscuit_bounce` start at samples 280000 and 292000 (frames 140 and 146). After the edit they start at 304000 and 316000 (frames 152 and 158). The receipts and the decoded effect stem agree.

**Motion in the decoded pictures**

- The biscuit's lowest point first reaches the floor on the land cue (140, or 152 after the edit) and never goes below its resting row.
- Across the release, its centroid moved 1.1, 2.3, 2.3, 3.3, 6.6 and 2.0 px per frame: no jump.
- After the walks, the outer bounds of the sole masks stayed fixed in both shots, including the crouch. Tracking each foot separately on two rows near the floor gave a maximum horizontal centroid change of 0.24 px or less. The whole foot band, including the ankle, changed by at most 2 px as Juniper’s shin bent.

**Earlier runs.** Three earlier full runs on the same worker were replaced:

1. The first drew `biscuit_left` with a self-intersecting outline.
2. The second, after review, showed Juniper lifting the biscuit before it left her paw, which read as a toss. Its landing also fell between two frames, so no frame showed the touch.
3. The third tried a 48-unit crouch, which folded Juniper's thighs to the floor.

Each was fixed in data or code and all five jobs were run again. The numbers above are from the final run.

### Limits

- **Edits are not local after a fall.** Moving the transfer 12 frames later moved the landing from 140 to 152 and the bounce from 146 to 158, as intended. The edit also changed every later frame slightly, so frames [100, 336) differ rather than only the handoff. The body leaves the paw from a slightly different pose, and the biscuit's rest point shifts by 0.042 units. The cause is probably Juniper's breathing phase at the new release; this is not isolated.
- **Collision is floor-only.** The biscuit does not collide with feet or other bodies. Its resting place is checked against the actors' feet, not solved.
- **Contact frames.** The contacts in this scene are within half a frame of the simulated touch. A touch in the first half-frame after release moves to the next frame to preserve the release pose. Two contacts assigned to one frame share the first pose.
- **Heads overlap.** The overlap metric compares bounding boxes only.
  - At the handoff (111–119) the boxes overlap by up to 61 square units, and the noses nearly meet. After the handoff edit, they overlap by up to 148 at frames 122–132.
  - During the crouch (209–229) the overlap reaches 117. In decoded frames, Juniper's ear passes behind Milo's muzzle.
  - These overlaps are accepted for this test scene, not solved.
- **Walks and crouches.** An actor's walks run one after another, each starting where the last stopped (the request's `walk.then`), and a crouch may come only after the last walk's last contact.
- **Carrier rig.** A falling prop needs an attachment row to a carrier rig at the release frame. In `--metrics`, a step outside the clip is `null`. A carrier-only scene reports `null` for ground soles.
- **Staging.** Milo's idle near arm reads as a dark shape against his belly.
- **Review.** The acting has been reviewed only on contact sheets decoded from the fetched movie, not watched at playback speed. There is no interactive viewer yet.

### Reproduce

Bake and inspect with no drawing:

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
LIB=examples/biscuit/library
mkdir -p "$HOME/.aether/verification"
OUT=$(mktemp -d "$HOME/.aether/verification/contact.XXXXXXXX")
mkdir "$OUT/contact"
uv run --frozen --project resonance python -B -m director.cartoon_perform bake \
  "$LIB" examples/biscuit/contact.json "$OUT/contact/contact.json" --metrics "$OUT/contact-metrics.json"
cp examples/biscuit/contact-film.json "$OUT/contact/film.json"
AETHER_BISCUIT_LIBRARY=$LIB uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_contact -v
```

For the handoff edit, add 12 to `cues.transfer` in a copy of `contact.json` and bake it the same way. Submit each baked folder from a Farm release:

```sh
python -B -m farm submit sequence "$OUT/contact/film.json" --library "$LIB" --worker worker-03 \
  --backend thorvg --backend-identity "$THORVG" --priority -10 [--frames A:B] [--outputs stems]
```

Then run `fetch` with `--stems`. For the seek check, give the fresh export a different undrawn title so its picture keys are cold, and use `--frames 138:172` for the mid-drop seek.

## 1.3C–E · One muffin left

[`examples/biscuit/scene.json`](../examples/biscuit/scene.json) is a 30-second dialogue scene (720 frames at 24 fps, stereo at 48 kHz) built on the 1.3B contact machinery. [`scene-film.json`](../examples/biscuit/scene-film.json) cuts it into six shots: wide [0, 142), medium [142, 304), floor [304, 396), share [396, 502), close [502, 612) and end [612, 720).

**Story.** Milo spots the last muffin: *"There is still one muffin left."* He offers it and Juniper refuses: *"Oh, I couldn't possibly."* Their politeness passes it back and forth until it slips. *"Oh, no."* It falls under Godot physics and bounces. Then comes a silent beat where they look down, then at each other, and pause. Juniper picks it up, snaps it in half and shares it: *"Do look happy."* Milo starts the payoff, *"One should always eat muffins quite calmly,"* and the film cuts to the close-up mid-sentence. They take slow, deliberate bites, which contrast with the scramble. *"I am so glad."*

**Voices.** The voices are temporary, from LibriVox volunteer dramatic readings of Oscar Wilde's *The Importance of Being Earnest* (1895). Milo uses John Fricker's Algernon and Juniper uses Arielle Lipshaw's Cecily, both from Act II of version 3 (2012). The alternate payoff take is Rob Marland's Algernon from version 5 (2020-12-15) and is used only for the replacement test.

[`scene_voices.py`](../examples/biscuit/scene_voices.py) rebuilds every WAV from pinned archive.org URLs and SHA-256 hashes. It trims and converts formats only, writing exact 48 kHz sample ranges; nothing is synthesized or mixed. archive.org marks the recordings with the Public Domain Mark. LibriVox calls them public domain *in the USA* only, so the voices are **not cleared for a worldwide release**. Each dialogue item repeats that notice and names its source, range and reader.

Lip sync uses Rhubarb 1.14.0 (pocketSphinx with the script). The payoff line has one editable mouth correction, a `B` at sample 65760, which is offset 32: the cut frame 502.

### Gaze

A solver action turns the head toward a target frame by frame:

```json
{"actor": "milo", "at": "share", "gaze": {"target": {"part": "juniper.head", "offset": [0, -30]}, "lead": 1, "frames": 6}, "until": "smile"}
```

- **Target.** A target is a point, a set socket, another rig's part or socket, or a prop. Moving targets are read from the previous scene pass, like moving path points, so gaze needs a contact scene.
- **Eyes and head.** The eyes switch to `eyes_down` when the target is well below, `lead` frames before the head moves. The head then eases in over `frames` and follows every frame after that. It uses 0.7 of the parent-relative angle to the target, clamped to `limit` (default 20°).
- **Refusals.** An authored `head.angle` or `eyes.drawing` key inside the gaze is refused instead of being overwritten.
- **Output.** The result is ordinary FK keys.
- **Existing bakes.** `contact.json` and `performance.json` bake byte-identically to 1.3B.

### Muffin and bites

`props/muffin_left@1` and `muffin_right@1` are a domed, chocolate-chip top over a fluted paper cup, split along one ragged line. On the bite, the cut-out piece leaves the half, so the half visibly loses the bite.

F0 has no prop drawing channel on the worker's `main`, so each bite is built from existing contract features:

- **Pieces.** Each half carries two small bite props (`muffin_{left,right}_bite_{1,2}@1`). They sit over scalloped notches in the dome and overlap it by 0.4 units, so no seam shows while the muffin is whole. They follow every handoff with their half, including the fall.
- **Rigs.** `cast/milo@4` and `cast/juniper@3` keep the 1.3B art and add one undrawn `cheek` part, a child of the head at z 4.9, so it is drawn behind the head.
- **On the bite.** On each bite closure (Juniper 538 and 624, Milo 564 and 674), the piece is attached to the eater's `cheek`. At that frame every vertex of the piece lies inside the eater's head drawing, so the piece is hidden from then on and the half shows the tooth marks.
- **Earlier props.** The 1.3B biscuit, its halves, `milo@3` and `juniper@2` are unchanged.

### Measured before rendering

Pinned Godot 4.7.1, no drawing (`bake --metrics`), about 53 seconds:

- **Owners.** Every prop had one owner on every frame. Paw-to-paw handoffs: plate to Milo at 162, Milo to Juniper at 244 (paws 9.5 apart across the muffin), Juniper to Milo at the share at 404 (taker 7.9 from the prop).
- **Release and impacts.** The release at 266 was continuous, with per-frame steps (0.93, -0.45), (0.84, -0.42), (0.84, 1.01) and (0.83, 3.61). It landed at 274 (633 units/s) and bounced at 279, with maximum penetration 0.175. It rested at (615.9, 465.0), 20.4 units from Milo's front foot and 18.6 from Juniper's. Adding the bite pieces changed none of the fall, owner or foot numbers. Raising two paws to the mouth added two small reach misses (at most 2.2 units).
- **Feet and heads.** Planted ankles drifted at most 0.019 units, with soles at 473.994–474.006. `head_clash` was empty. The actors stand 128 units apart, so ears and noses keep clear.
- **Reach.** Arm reaches missed by at most 4.3 units.
- **Bites.** At each bite frame the worst vertex of every piece lay inside the eater's head ellipses, with interior scores 0.125, 0.206, 0.101 and 0.386 (above 0 is hidden).
- **Replacement.** Swapping in `milo_calmly@2` and removing its mouth correction changes exactly 65 frames, all within that line's span, [484, 557]. Keeping the correction is refused at prepare: `stale overrides made for clip 9817256c079b, clip is now 60509fab8874`.

### Remote check

Worker-03 rendered the baked scene on engine `85e9297`, worker release `04c9bdc` and ThorVG `fd5b8d95…`. After the preview cache was cleared, six jobs ran serially. The earlier failed staging attempt ran out of disk and is excluded from these timings.

| Export | Resolution | Worker render phase | Submit through verified fetch |
| --- | --- | ---: | ---: |
| Revised look | 960×540 | 11.71 s | 24.28 s |
| Base with stems | 960×540 | 7.03 s | 35.56 s |
| Fresh picture keys | 960×540 | 9.85 s | 22.24 s |
| Frames [480, 530) | 960×540 | 3.82 s | 10.71 s |
| Alternate line with stems | 960×540 | 9.80 s | 43.55 s |
| Full HD | 1920×1080 | 23.24 s | 34.71 s |

These are individual runs. The worker phase includes encoding and verification. The two stem jobs each returned about 418 MB.

All 27 [evidence checks](../examples/biscuit/scene_check.py) passed. The base reused 720 picture frames and the fresh job reused zero. Both movies and the revised look had the same SHA-256. The 50-frame seek matched the corresponding raw frames and PCM from the full film.

Milo’s line starts at sample 940,000 and crosses the cut at frame 502 (sample 1,004,000). All 122,640 samples matched the recording exactly in both dialogue channels. The decoded AAC correlation peaked at the scheduled sample. The alternate line changed 65 raw picture frames within [484, 558) and only the corresponding dialogue interval. Decoding the two H.264 exports also showed small pixel differences outside those frames, spanning frames 463–597. Use the raw frame hashes to measure which source pictures changed. Music, ambience and effects were identical. The old mouth correction was rejected.

The 1080p movie decoded to 720 frames at 24 fps. It had the same master PCM and decoded audio as the base. The HD movie SHA-256 was `811fb7b122d20c505ecd1b0c3094aa95ab16e09c0c329f2e41dbcad76209bb4d`.

### Limits

- **Voice rights.** The voices are US public domain only and are a test cast, not final casting.
- **Bite pieces.** The bite trick depends on the eater's head covering the piece. Its geometry is checked at the bite frames, not solved, and it needs the piece in the paw at the mouth.
- **Collision.** As in 1.3B, collision is floor-only.
- **Review.** Decoded frames show the fall, the exchanged look and the split. The bite marks are easier to see in close-up. The floor shot leaves little room above the ears. Speech recognition recovered all six lines. Normal-speed acting review muted and with sound remains open.

### Reproduce

In `predicted.json`, `mouth`, `closures` and `mouth_drawn` describe the base performance only. The replacement uses the cues in `milo_calmly@2` without the base correction. The `changed` list compares both takes frame by frame.

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
OUT=$(mktemp -d "$HOME/.aether/verification/scene.XXXXXXXX")
cp -R examples/biscuit/library "$OUT/library"
python3 examples/biscuit/scene_voices.py "$OUT/library" --sources "$OUT/sources"   # downloads, then writes the pinned WAVs
uv run --frozen --project resonance python -B -m director.cartoon_perform bake \
  "$OUT/library" examples/biscuit/scene.json "$OUT/scene.json" --metrics "$OUT/scene-metrics.json"
uv run --frozen --project resonance python -B examples/biscuit/scene_check.py variants "$OUT/library" "$OUT/scene.json" "$OUT/v"
uv run --frozen --project resonance python -B examples/biscuit/scene_check.py predict "$OUT/library" \
  "$OUT/v/base/scene.json" "$OUT/v/replace/scene.json" "$OUT/v/stale/scene.json" "$OUT/predicted.json"
AETHER_SCENE_LIBRARY="$OUT/library" uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_scene -v
```

Submit `$OUT/v/base/film.json` (full, `--outputs stems`), a copy with a different title (fresh), `--frames 480:530` (the seek across the cut at 502), `$OUT/v/replace/film.json` (full, stems) and the base at `--width 1920`. Run each through the Farm CLI one at a time, with `--worker worker-03 --backend thorvg --backend-identity "$THORVG" --priority -10`. Fetch into `$OUT/remote/KEY` (with `--stems` where requested). Write each job's line to `$OUT/remote/runs.jsonl` and worker-03's `farm workers --json` entry to `$OUT/remote/tools.json`. Copy `predicted.json` into `$OUT`, keep each job's Farm `status` JSON as `$OUT/KEY.state.json`, then run `scene_check.py report "$OUT" --library "$OUT/library" --engine-head <the engine commit worker-03 runs>`. The report refuses to run without the base, fresh, seek and replace evidence.

## 1.3F–G · Tea-cake

"Tea-cake" is an original 60-second, two-location short that continues Milo and Juniper from [One muffin left](#13ce--one-muffin-left). It runs 1,440 frames at 24 fps, with 2,880,000 samples per channel at 48 kHz, and it is delivered at 1920×1080. Two performances, [`film_bakery.json`](../examples/biscuit/film_bakery.json) and [`film_terrace.json`](../examples/biscuit/film_terrace.json), share one sound plan, [`film_sound.json`](../examples/biscuit/film_sound.json). [`film_check.py`](../examples/biscuit/film_check.py) bakes both halves, then cuts them into ten shots on one source clock:

| Set | Shots |
| --- | --- |
| Bakery | wide [0, 120), offer [120, 312), close [312, 384), handoff [384, 624) |
| Terrace | terrace [624, 756), two [756, 912), low [912, 1008), recover [1008, 1200), gobble [1200, 1296), payoff [1296, 1440) |

**Story.**
- **Bakery.** The shop bell rings. Milo walks up to the counter. Juniper lifts a plate of tea-cakes: *"Cake? Or bread and butter?"* Milo droops: *"I don't like tea-cake."* She sets the plate down and he spots the stand: *"There is still one muffin left."* In close-up, she lifts the muffin and hands it across the counter. She picks the plate up again.
- **Terrace.** The film cuts to the garden terrace behind the shop. Juniper carries the plate out and sets it on the bistro table while Milo walks in. He offers her the muffin: *"Oh, I couldn't possibly."* He insists. The handoff slips and the muffin falls under Godot physics: *"Oh, no."* A low shot holds four silent seconds as they look down, then at each other.
- **Sharing.** Milo picks the muffin up, dusts it and snaps it in half to share: *"Do look happy."* They each take a bite. He takes a big second bite, chews, and sets the rest beside the tea-cakes. His look goes from the tea-cakes to Juniper and back, the change of heart reading on mute. Then he takes one.
- **Payoff.** He bites the tea-cake. Juniper's eyebrow goes up and he freezes, caught: *"That is because I am hungry."* *"I am so glad."*

**Sets, props and cast.** [`film_art.py`](../examples/biscuit/film_art.py) generates the new original CC0 art deterministically:
- **Sets.** `sets/bakery@1` has wallpaper, loaf shelves, a window, a chalkboard, two doors and a counter part that hides whoever stands behind it. `sets/terrace@1` has sky, trees, a picket fence, the bakery's back wall with an open door, flagstones and a bistro table.
- **Props.** `teacake_plate@1`, `teacake@1` and `teacake_bite@1`.
- **Cast.** `cast/milo@5` and `cast/juniper@4` keep the art of @4 and @3: Milo the otter, and Juniper the red squirrel with her teal scarf. Each adds one `brow` part (z 6.1) for listening, worry and the raised eyebrow.
- **Earlier versions.** The generator refuses to change any existing file, so earlier rigs and sets stay byte-identical.

**Voices and lip sync.**
- **Source and readers.** The voices are temporary, from the same LibriVox dramatic reading of Wilde's *The Importance of Being Earnest*, version 3, Act II, as 1.3C–E. Milo is John Fricker's Algernon and Juniper is Arielle Lipshaw's Cecily.
- **New lines.** Three new ranges are pinned in [`scene_voices.py`](../examples/biscuit/scene_voices.py): `juniper_cake@1`, `milo_tea_cake@1` and `milo_hungry@1`. Each speaker was checked against Wilde's text. "I don't like tea-cake" and "That is because I am hungry" are both Algernon's. The second is spoken when only Algernon and Cecily are on stage. "Cake or bread and butter?" is Cecily's, and its F0 (about 305 Hz) matches her other lines.
- **Reused lines.** The five other lines are reused from 1.3C–E.
- **Rights.** As before, the recordings are public domain in the USA only.
- **Lip sync.** Rhubarb 1.14.0, built for arm64 from its source, reproduced the stored cues of three existing lines exactly before it cued the new ones.

**Sound.** One plan serves both halves, so every shot plays the same full-length mastered bus and the score carries across the change of set without a seam. The music uses the [`tune`](cartoon.md#music) instrument from #57:
- **Bakery.** An F-major theme on pluck, bass and mallet pad runs 0–612. A rising sting marks the cut to the terrace.
- **Terrace.** A brighter C-major theme runs 648–864.
- **The slip.** A tumbling figure plays at the slip. Then the score stops, so the reaction has a quiet beat from about 890 to 1000.
- **Recovery and payoff.** A recovery theme runs 1000–1196. The music then rests through the gobble and the tea-cake, apart from a dry two-note comment on the raised eyebrow (1322–1344). It is silent under "hungry" and returns as a small cadence under the last line (from 1404).
- **Ducking.** Melody, bass and pad all duck under every line.
- **Juniper's level.** Juniper's recordings sit about 5 dB under Milo's, so her lines carry +3 to +6 dB of `gain_db`, with peaks still below -2 dBFS.
- **Event and note windows.** Every note starts inside its event's frame window. Events are centered and note pans stay within [-1, 1].
- **Effects and ambience.** Effects are Foley footsteps, taps, the land and bounce on Godot's impact frames, a snap, bites, chews and a crunch. A tuned shop bell rings at frame 1. Ambience is a room tone in the bakery and garden air on the terrace.

**Captions.**
- **Files.** [`film.srt`](../examples/biscuit/film.srt) and [`film.vtt`](../examples/biscuit/film.vtt) are sidecar captions, generated from the bake. They carry speaker labels, sound descriptions and music notes.
- **Timing.** A cue that would overlap the next one shares a two-line caption instead, so nothing flashes by.
- **Master.** The master itself stays clean. Burn-in or a selectable in-file track would need a Farm or Director change, and local muxing is out of scope.

### Measured before rendering

Pinned Godot 4.7.1, headless, no drawing (`film_check.py build --metrics`). Both halves bake in about 90 seconds:
- **Owners and handoffs.** Every prop had one owner on every frame. In the bakery the plate goes to Juniper at 134, back to the counter at 266 and up again at 516. The muffin halves come off the stand at 366 and pass to Milo at 434. On the terrace they pass back at 834, then to the fall carrier at 870. He picks them up at 1030 and shares one half at 1074. The remainder goes onto the table at 1226 and the tea-cake into his paw at 1290.
- **Fall.** The release at 870 was continuous. The muffin landed at 878 (630 units/s) and bounced at 883, with maximum penetration 0.179. It came to rest at frame 885.
- **Feet and heads.** Planted ankles drifted at most 0.015 units. `head_clash` was empty in both halves. Arm reach missed by at most 6.6 units, during the slip itself.
- **Bites.** Every bitten piece lay inside the eater's head at its bite frame. The interior scores were 0.798, 0.188, 0.298 and 0.377. A whole muffin half cannot fit inside Milo's head, so he sets the rest down instead of gobbling it.
- **Edit isolation.** The eyebrow and its music sting use separate cues (`brow` and `brow_sting`) on the same frame. Holding the eyebrow 12 frames later moves picture only.

### Remote check

Worker-03 rendered the baked film with worker release `04c9bdc` and ThorVG `a6c135d9…`. The parent approved that identity: #57 changed the identity input, `cartoon.py`, so the earlier `fd5b8d95…` no longer applies. The engine was `82573c1`, the `main` that Farm pinned at submission. That commit changes Farm only relative to `590edf0` and leaves Director untouched.

Every job ran serially at priority -10, behind the same gates:
- the farm idle
- worker-03 online with the approved identity
- `main` unchanged
- free disk of at least twice the raw frame bytes plus 3 GiB

| Export | Resolution | Worker render phase | Submit through publish | Fetch |
| --- | --- | ---: | ---: | ---: |
| Base with stems | 960×540 | 15.33 s | 72.54 s | 4.94 s (1.39 GB) |
| Fresh picture keys | 960×540 | 17.57 s | 23.56 s | 0.42 s |
| Frames [600, 660) | 960×540 | 6.12 s | 18.14 s | 0.40 s |
| Eyebrow +12 frames | 960×540 | 13.64 s | 29.18 s | 0.45 s |
| Full HD | 1920×1080 | 34.61 s | 50.71 s | 0.41 s |
| HD, cold keys, cancelled | 1920×1080 | 13.7 s, then cancelled | — | — |
| HD, the same job resubmitted | 1920×1080 | 34.38 s | 45.06 s | 0.42 s |

These are single runs.

All 23 [evidence checks](../examples/biscuit/film_check.py) passed:
- **Format.** 1,440 frames and 2,880,000 samples per channel.
- **Determinism.** The fresh export reused zero frames and matched the base raw frames, MP4 (`44e002ab…`) and PCM. The seek across the location cut matched the corresponding base frames and PCM slice.
- **Score.** All ten shots carried the same full-length bus, which reproduced the PCM receipt. That is one score across both sets.
- **Cuts.** Each cut changed the decoded picture by a mean absolute 38–64, against an in-shot 99th percentile of 2.8. The largest in-shot step was 3.8.
- **Speech timing.** Every line started on its scheduled sample.
- **Music and quiet.** The music stem sat at -34 dB in the bakery and -33 dB on the terrace. It was silent from 906 to 996, as was the dialogue.
- **Balance.** Dialogue sat 14–23 dB over the music for each line's full length, wherever music played under it. There is no music under "hungry". The decoded channels were within 0.2 dB of each other.
- **Captions.** Every spoken line was on screen from its scheduled onset.
- **Edit isolation.** The eyebrow edit changed only frames 1322–1340 (19 frames) and left the PCM identical.
- **Recovery.** The cold-key HD job was cancelled after 13.7 s. Its resubmission reused 1,200 finished frames, and the result was byte-identical to the base HD (`bac1601f…`, 11.3 MB).

Whisper base, run on the decoded HD audio with every stem mixed, recognized 32 of 35 script words. Its only misses were "happy" (heard as "at") and "I am" (heard as "I'm"). The first round of the same suite failed one real check: Juniper's lines sat only 6–9 dB over the music. Her recordings are about 5 dB quieter than Milo's, and only the melody had ducked. The mix fixes above brought that to 14–23 dB. The parent's look and an accidental duplicate look were byte-identical.

An independent check (Claude Sonnet 5.5), run on the fetched files, reproduced the stream facts, the frame and audio hashes, the isolation and the 32-of-35 recognition. It confirmed the speakers by pitch: Milo 113–159 Hz, Juniper 215–336 Hz. It also raised these points:
- **A caption shown too early.** A merged caption put Milo's "hungry" line on screen 1.65 s before he spoke. Sound notes now give way to a following line whenever they can still show for a second, so the line starts on time.
- **A meaningless margin.** The "dialogue over music" margin was undefined where no music plays. The report now says "no music" instead.
- **Breath before speech.** Several clips begin with up to 0.44 s of quiet breath, so audible speech starts after the scheduled sample.
- **A hard trim.** The reused "Do look happy" clip ends hard on "-py".
- **Creative notes (not fixed).** The two creative notes below are left for review.

**Labor and resources.** This session ran from 20:40 to 22:05 IST on 15 December 2026, about 85 minutes elapsed, with one agent plus two helper agents. The time also covers the engine PR #57 (music) and waits for two worker repairs.
- **Picture retakes.** The bake was rebuilt about 15 times to fix gaze conflicts, reach, head clashes, bite cover and the set-down.
- **Worker jobs.** 16 jobs ran on the worker:
  - one failed on a dirty worker checkout
  - two identical looks
  - two full rounds of the suite: the second after the mix fix, with one cancel each
- **Worker time.** About 2 minutes of render phase per suite round.
- **Disk.** Free space on worker-03 fell from 126.4 GB to 84.7 GB over the session, mostly cached frames. Local scratch peaked at about 1.7 GB, of which 1.3 GB is the base stems.

**Interruptions.**
- Compiled modules disappeared from three Python environments on this Mac during the session: the release's Farm CLI venv, a private copy of it, and the worktree's Resonance venv. Each was reinstalled from the uv cache. The running coordinator was unaffected.
- A session restart interrupted the second suite. Its running base job was fetched by hand instead of being resubmitted.

### Limits

- **Voice rights.** The voices are US public domain only and are a working cast. Final casting, worldwide rights and normal-speed creative approval are still open.
- **Captions.** Captions are sidecar files only. No caption track is muxed in and there is no burned-in version.
- **Collision and bites.** Collision is floor-only. The bite trick depends on the eater's head covering the piece. It is checked at the bite frames, not solved.
- **Intelligibility.** Speech recognition was Whisper base on the decoded mix. It is a proxy, not a listening test. Whisper heard "I am so glad" as "I'm so glad"; the caption keeps the script's wording.
- **Creative review.**
  - **The eyebrow.** Juniper's raised eyebrow is timed correctly but subtle. Her brow sits high between the ears and can read as a forehead mark.
  - **Her design.** At a glance Juniper's pointed ears and narrow muzzle read as a fox. Only her tail says squirrel. That design is inherited from 1.3B.
  - **Milo's mouth.** His mouth dash can look detached while he chews (about 1228–1244).
  - **Next step.** These are candidates for the normal-speed review, not fixed here.

### Reproduce

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
OUT=$(mktemp -d "$HOME/.aether/verification/film.XXXXXXXX")
cp -R examples/biscuit/library "$OUT/library"
python3 examples/biscuit/scene_voices.py "$OUT/library" --sources "$OUT/sources"   # downloads, then writes the pinned WAVs
python3 examples/biscuit/film_art.py "$OUT/library"                               # refuses to change existing art
uv run --frozen --project resonance python -B examples/biscuit/film_check.py build "$OUT/library" "$OUT/bake" --metrics
uv run --frozen --project resonance python -B examples/biscuit/film_check.py variants "$OUT/library" "$OUT/bake"
uv run --frozen --project resonance python -B examples/biscuit/film_check.py captions "$OUT/bake/terrace.json" examples/biscuit/film --library "$OUT/library"
uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_film -v
```

Submit each job through the Farm CLI, one at a time, with `--worker worker-03 --backend thorvg --backend-identity "$THORVG" --priority -10`:
- `$OUT/bake/film.json`, full, with `--outputs stems` (base)
- `$OUT/bake/v/fresh/film.json`, full (fresh)
- the base with `--frames 600:660` (a seek across the location cut)
- `$OUT/bake/v/brow/film.json`, full (brow)
- the base at `--width 1920` (hd)
- the fresh variant at 1920, cancelled mid-render and then resubmitted (hd_fresh)

Fetch each into `$OUT/remote/KEY`, with `--stems` for base. Append each job's line to `$OUT/remote/runs.jsonl`, keep its `status` JSON as `$OUT/check/KEY.state.json`, and save the cancelled job's status as `$OUT/check/hd_cut.state.json`. Write worker-03's `farm workers --json` entry to `$OUT/remote/tools.json`, copy `$OUT/bake/terrace.json` to `$OUT/terrace.json`, then run:

```sh
uv run --frozen --project resonance python -B examples/biscuit/film_check.py report "$OUT" --library "$OUT/library" --engine-head <engine commit>
```

## 1.4E · Quite calmly

"Quite calmly" is an original 30-second park scene. It brings together the 1.4A acting beats, the 1.4B face views, the 1.4C SVG set kit and the 1.4D camera plans in one film, with a matched simple control. It runs 720 frames at 24 fps, with 1,440,000 samples per channel at 48 kHz in stereo, and is delivered at 1920×1080. [`short_check.py`](../examples/biscuit/short_check.py) builds the film, cuts it into six shots on one source clock and checks the fetched worker evidence.

**Story.** Milo tells Juniper there is still one muffin left. She politely refuses with a paw on her chest, and her eyes slide back to it. He shrugs and takes it. Then, eyes shut and nose up, he turns to the audience to lecture: *"One should always eat muffins quite calmly."* While he holds the pose, she lifts the muffin out of his raised paw and bites it. He opens his eyes to an empty paw, double-takes at the camera and freezes in silence, then slowly turns to her. *"I am so glad,"* she says, chewing. He sighs. *"Do look happy."* He turns to the camera with a forced smile.

| Shot | Frames | Picture |
| --- | --- | --- |
| wide | [0, 120) | Both walk to the park table and stop. A cake stand holds the muffin. The camera pushes in as Milo points it out |
| refuse | [120, 240) | Juniper turns a polite three-quarter to refuse. Milo shrugs and takes the muffin from the stand |
| lecture | [240, 372) | Milo, close, with his eyes shut, turns to front. The camera widens to Juniper listening as she leans in |
| steal | [372, 456) | Two-shot held still: the handoff from his paw to hers, then her bite in profile |
| empty | [456, 576) | Milo and his empty raised paw. A double take to the camera. The music stops. The camera widens to her |
| payoff | [576, 720) | Full two-shot for her lines and his sigh, then a push onto his forced smile |

**How it is built.** The source is split so that the control and the directed take share everything except the acting:
- **Shared.** [`short.json`](../examples/biscuit/short.json) holds the blocking: walks, reaches, contact, the bite, blinks and speech. [`short_sound.json`](../examples/biscuit/short_sound.json) holds the dialogue, Foley, ambience and the ducked `tune` score. Together they form the **control**: faces stay in profile, and one static camera frames the table.
- **Directed.** It adds four layers, in this order:
  1. [`short_acting.json`](../examples/biscuit/short_acting.json): beats (`nod`, `listen`, `surprise`, `sigh`), gaze, expressions and body keys. These are expanded with `cartoon_acting` and then **baked**.
  2. [`short_views.json`](../examples/biscuit/short_views.json): flattened by `cartoon_face` onto the baked poses.
  3. [`short_camera.json`](../examples/biscuit/short_camera.json): framed by `cartoon_camera` on the final poses.
- **The result.** Each layer writes ordinary F0 keys. Plain F0, fixed absolute time and every edit stay in JSON.

**Set, cast and voices.**
- **Set.** `sets/park_tea@1` is C's park layout, built from the same pieces, plus one new original CC0 piece, `sets/cake_stand@1`. Its socket sits 9 units over the plate, because a muffin's grip is the top of its paper case. The piece was imported with `cartoon_kit` and was not edited by hand.
- **Cast.** The cast are the listener rigs `milo_listener@1` and `juniper_listener@1`, the only rigs with face tables.
- **Props.** The muffin halves and bite pieces are from Tea-cake.
- **Voices.** The five lines are the existing pinned LibriVox clips: `milo_one_left`, `juniper_couldnt`, `milo_calmly@1`, `juniper_so_glad` and `juniper_look_happy`. They are rebuilt by [`scene_voices.py`](../examples/biscuit/scene_voices.py). They are **public domain in the USA only**, not cleared for worldwide release, and they are a working cast.
- **Release.** No public release.

**Captions.** [`short.srt`](../examples/biscuit/short.srt) and [`short.vtt`](../examples/biscuit/short.vtt) are generated from the bake with Tea-cake's merge rule. They carry speaker labels and sound notes, including "[Music stops]" at 18.6 s, where the theme's last note ends.

### Measured before rendering

Both films come from pinned Godot 4.7.1, headless, with no drawing (`short_check.py build --metrics`). The bake, faces and camera together take about 16 seconds on this Mac.
- **Feet.** Planted ankles drifted at most 0.018 units in both films. `head_clash` is empty in both.
- **Contact.**
  - The muffin has one owner on every frame: the stand until 198, Milo's paw until 392, Juniper's paw after that.
  - The bite piece goes to Juniper's cheek at 414 and is fully inside her head, with an interior score of 0.44.
  - The steal lands with a 9.3-unit grip offset, the authored 5 plus about 4 of arm reach. Arm IK misses by at most 4.9 units.
  - These numbers are identical in the control and the directed take, because the shared blocking places the contacts.
- **Faces.**
  - Juniper's turned view ends at 168, and she stays in profile from 6 frames before her bite to the end. That is the profile-bite rule.
  - Milo's lecture and his double take turn through three-quarter. His closing smile turns to front.
- **Camera.** 114 keys and 108 moving frames. No cut is flagged as a jump. Every hold keeps its 5% clearance.
- **Edit.** The isolated edit moves Milo's double take (his views after `look_paw`) 6 frames later. It predicts drawn-layer changes on frames 486–499 only, inside the empty-paw shot.

### Remote check

Worker-03 rendered every job serially at priority -10 with ThorVG `a6c135d9…`, worker release `04c9bdc`, on engine `73bb9c2`, the `main` that Farm pinned at submission (#62 merged). Before each job a gate checked four things: the farm was idle, worker-03 was online with that ThorVG identity, `main` had not moved, and the worker's free disk was at least twice the raw frame bytes plus 3 GiB. The worker received only baked JSON and the pinned Library.

| Job | Frames | Width | Worker render | Submit through publish |
| --- | --- | ---: | ---: | ---: |
| directed, with stems | 0–720 | 960 | 9.9 s | 28.7 s |
| control | 0–720 | 960 | 8.1 s | 17.9 s |
| edit | 0–720 | 960 | 8.6 s | 18.0 s |
| seek | 440–470 | 960 | 3.5 s | 12.6 s |
| fresh (cold keys) | 0–720 | 960 | 8.6 s | 18.0 s |
| directed | 0–720 | 1920 | 20.7 s | 34.1 s |

These are single runs. All 20 [evidence checks](../examples/biscuit/short_check.py) passed on the fetched files:
- **Format.** Every full export has 720 frames and 1,440,000 samples per channel. HD is 1920×1080.
- **Sound preserved.** Control, directed, edit, fresh and HD carry the same PCM (`7ccc3fd2…`). Only the picture differs.
- **Repeat.** The fresh export reused 0 frames and reproduced the directed raw frames, MP4 and PCM.
- **Seek.** The absolute range [440, 470), across the cut to the empty paw, matches the directed frames. Its PCM is the matching slice of the returned bus.
- **Isolated edit.** Exactly frames 486–499 changed (12 frames), the predicted set. The audio is unchanged.
- **One score.** All six shots carry the same full-length bus, which reproduces the PCM receipt.
- **Dialogue.** Every line started on its scheduled sample. Dialogue sat 17–23 dB over the music under each line.
- **Silent reaction.** Music, dialogue and effects are all silent (below -70 dB) from 462 to 572. Only the ambience plays.
- **Stereo.** The decoded channels are within 0.3 dB of each other.
- **Captions.** Every line is on screen from its measured onset. The committed SRT and VTT match the bake.
- **Cuts.** Decoded at 64×36, every cut is a mean absolute change of 36.0–39.1. The 99th percentile of in-shot steps is 13.5. The largest in-shot step is 25.0, at 681→682, the push onto Milo's forced smile.

**Muted look.** The first look (job `ba19564b`, 960 wide) was decoded into contact sheets and checked for the gag reading in sequence:
- Milo's closed eyes in the front-view lecture.
- Juniper's paw lifting the muffin from his.
- His raised paw, empty and in frame, as he looks at it and double-takes.

That look found one fix: his closing "forced smile" used the open `mouth_wide`, which read as a gasp. It is now `mouth_smile`. The HD stills show Juniper's three-quarter line with the mouth under the muzzle and the scarf intact.

**Independent check (Claude Sonnet 5.5).** It worked from the raw fetched files.
- **Muted description.** Before reading any script, it described the joke from the muted HD contact sheets as "the pompous speaker is so absorbed in his speech (eyes closed) that she takes the muffin out of his paw and he only notices afterwards." It also confirmed that the closed eyes, the take and the empty paw read in order.
- **Re-derived evidence.** It re-derived the hashes, frame counts, identical PCM, the seek, the zero-reuse repeat, the 12 changed edit frames, the onsets, the silence and the captions. Speaker pitch medians were plausible: Milo 124–159 Hz, Juniper 216–293 Hz.
- **Fixes from its findings.**
  - The edit check now requires exactly the predicted frames.
  - The silence check includes effects.
  - The dialogue check requires exactly one onset per line.
  - The music captions follow the measured stem.
- **Open, not fixed.** These are creative notes:
  - Milo finds the loss by looking at Juniper, not down at his paw, which is raised at head height.
  - The silent smug hold before the steal (314–392) may feel long.
  - The reaction shots crop Juniper's muffin paw near the bottom edge.
  - The 2-frame face turns were not measured for popping.

### Limits

- **Voices and rights.** The voices are US public domain only and a working cast. Final casting, worldwide rights and **normal-speed creative approval, muted and with sound, are still open**. The checks above are measurements, not approval.
- **Views.** Head turns are stepped drawing swaps, and torsos stay in profile while a head faces front (1.4B). Juniper must stay in profile after her bite, because the bite piece rests on her cheek. Gaze in front view reads as a tilt.
- **Arm reach.** The steal needs Juniper to lean 12° and hold a 9-unit grip offset. The arms cannot reach farther, so the actors stand 108 units apart behind a low table.
- **Scale.** The muffin is small in the wide shot, about 12 stage units. The story relies on the closer shots to show it.
- **Control.** The matched control is deliberately plain: no beats, gaze or views, and one camera. It shares blocking and contacts, so Milo's eyes are open during the steal in the control. It is a timing and sound match, not a performance.
- **Reviews.** The decoded review covered contact sheets and stills. Nobody has watched the film at normal speed yet.

### Reproduce

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
py() { uv run --frozen --project resonance python -B "$@"; }
OUT=$(mktemp -d "$HOME/.aether/verification/short14e.XXXXXXXX")
cargo +1.95.0 build --locked --manifest-path director/svg_art/Cargo.toml --target-dir build/svg-art
py examples/biscuit/short_check.py library "$OUT/library" VOICE_LIBRARY     # VOICE_LIBRARY: see scene_voices.py
py examples/biscuit/short_check.py build "$OUT/library" "$OUT/bake" --metrics
py examples/biscuit/short_check.py captions "$OUT/bake/directed/short.json" examples/biscuit/short "$OUT/library"
AETHER_VOICES="$OUT/library" py -m unittest tests.test_cartoon_short -v
```

Submit each job through the Farm CLI, one at a time, with `--library "$OUT/library" --worker worker-03 --backend thorvg --backend-identity "$THORVG" --priority -10`:
- `$OUT/bake/directed/film.json`, full, with `--outputs stems` (directed)
- `$OUT/bake/control/film.json` (control)
- `$OUT/bake/edit/film.json` (edit)
- the directed film with `--frames 440:470` (seek)
- `$OUT/bake/fresh/film.json` (fresh)
- the directed film at `--width 1920` (hd)

Then:
1. Fetch each job into `$OUT/remote/KEY`, with `--stems` for directed.
2. Append each job's line to `$OUT/remote/runs.jsonl`.
3. Keep each job's `status` JSON as `$OUT/check/KEY.state.json`.
4. Write worker-03's tools to `$OUT/remote/tools.json`.
5. Run `py examples/biscuit/short_check.py report "$OUT" --library "$OUT/library" --engine-head <engine commit>`.
