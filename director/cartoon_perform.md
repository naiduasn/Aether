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
