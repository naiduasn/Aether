# Cinematic camera for cartoon films (opt-in)

A cartoon project's `camera` is a list of stepped keys `{at, center, zoom}`. It holds each value until the next key, so it can cut but not move. `director/cartoon_camera.py` lets you author camera direction as a plan: shots, framed subjects, and eased pushes, pulls and pans. It then writes the plan back into a copy of the project as ordinary stepped keys, one wherever the rounded value changes and one at every shot start. Renderers, the sequence editor and the Farm read the result as plain F0 data, and nothing else in the project changes. Acting, poses, dialogue, contact, ownership, cues and sound stay byte-identical.

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
py() { uv run --frozen --project resonance python -B "$@"; }
py -m director.cartoon_camera direct LIBRARY PROJECT.json PLAN.json OUT.json [--report REPORT.json]
py -m unittest tests.test_cartoon_camera -v
```

Run it on a baked project, after `cartoon_perform bake` or `cartoon_acting expand`, since framing reads the final poses.

## A plan

```json
{"cartoon_camera": 1,
 "bounds": [0, 20, 960, 560],
 "defaults": {"safe": 0.05, "headroom": 0.08, "max_zoom": 3.2},
 "shots": [
  {"name": "wide", "at": 0, "keys": [
    {"center": [480, 290], "zoom": 1.0},
    {"at": "milo_stop", "offset": -25, "ease": 36, "frame": {"subjects": {"milo": "body", "juniper": "body"}, "max_zoom": 1.5}}]},
  {"name": "offer", "at": "cut_offer", "keys": [
    {"frame": {"subjects": {"milo": "body", "juniper": "body"}}},
    {"at": "tea_cake", "offset": -4, "ease": 30, "frame": {"subjects": {"milo": "head"}, "look": 0.18}},
    {"at": "spot", "offset": -2, "ease": 16, "curve": "out", "frame": {"subjects": {"milo": "body", "juniper": "body"}}}]},
  {"name": "rest", "at": "cut_terrace", "keep": true}]}
```

- **Shots are the cuts.** Each shot starts at a frame or cue (plus an optional `offset`), and the first starts at 0. The camera changes instantly only at a shot start. A shot with `"keep": true` keeps the project's own stepped camera over its span.
- **Keys move inside a shot.** The first key opens the shot without easing. Each later key starts its move at `at` and lands `ease` frames later (`ease` ≥ 1), on a `curve`: `inout` (the default, a smoothstep), `in`, `out` or `linear`. All four are monotone, so a move never reverses. Zoom eases geometrically, so a push feels even, and the center eases linearly.
- **No spill.** A move must land before the next key starts and before the shot ends, which leaves at least one held frame. A move that would cross a cut is refused. Make a new shot instead.
- **Holds are exact.** Between landing and the next move the value is constant, so a held shot cannot drift or jitter.

A key gives either `center` and `zoom`, or `frame` for group framing:

| `frame` field | Default | Meaning |
| --- | --- | --- |
| `subjects` | required | Actor or prop → part or list of parts. Each part brings its whole subtree: `"head"` includes ears, eyes, brow, mouth and cheek, `"body"` adds the arms, and `"root"` is the whole figure. |
| `held` | `true` | Also frame the props these actors hold on each frame, by current owner socket. |
| `safe` | 0.05 | Minimum clearance on every side, as a fraction of the shown width or height. |
| `headroom` | 0.06 | Extra space above the subjects, as a fraction of the shown height. Spare height falls below. |
| `look` | 0 | Signed look room, as a fraction of the shown width. Positive leaves room on the right, for a subject facing right. |
| `min_zoom`, `max_zoom` | 0.5, 4 | Zoom limits. |
| `over` | the hold | The frame span whose subject boxes are framed. |

Framing is computed once per hold, not per frame. It takes the union of the subjects' drawn boxes over the whole hold (or `over`), then picks the widest zoom that keeps that union inside the safe area with the headroom and look room. That is Phantom Camera's group framing with a dead zone as large as the hold: subjects move freely inside a still frame, and the camera moves only where the plan says. Boxes are exact for the drawn polygons and for ellipses under each layer's world transform. Undrawn parts are ignored, and so is anything outside the chosen subtrees.

`bounds` (plan-wide or per key) is an optional `[x0, y0, x1, y1]` in stage units that the shown rectangle never leaves. Use the painted extent of the set, for example the view of an approved wide shot, or the union of a set's part bounds from a kit's anchors sidecar. It raises zoom and shifts the center as needed. An eased move between two in-bounds framings stays in bounds, and each frame is checked anyway.

## Checks and the report

`direct` refuses a plan that crops:

- **Holds.** On every held frame, each framed subject box keeps its `safe` clearance, within 0.02 canvas units for the rounding of the written center.
- **Moves.** During a move, the subjects framed at both ends stay inside the frame. A reveal may bring new subjects in, and a push may leave some out.
- **Bounds.** Every frame stays inside `bounds`.
- **Result.** It also runs `cartoon.prepare` on the result.

The report lists, for each shot and key, the start, landing frame, hold, center, zoom, framed box and worst clearance. It counts the camera keys and moving frames (frames whose value differs from the previous frame inside a shot, landing frames included). Keys also carry their `curve` and framed `subjects`, and the report carries digests of the plan, source and result. For each cut it gives the zoom ratio and the center shift (as a fraction of the tighter view's width), with `jump: true` when both are small (under 1.25× and under 0.15). A cut between near-identical framings reads as a jump cut. This is reported, not refused, since a cut to a new location may keep the framing.

Every value is a pure function of the plan and the absolute frame. Centers round to 0.01 and zoom to 0.0001, so a seek in any order evaluates the same stepped key, and two runs write identical JSON.

## Tea-cake: control, directed take and a revision

[`camera_bakery.json`](../examples/biscuit/camera_bakery.json) and [`camera_terrace.json`](../examples/biscuit/camera_terrace.json) direct the 1.3F–G film's ten shots on its nine existing cuts. [`camera_check.py`](../examples/biscuit/camera_check.py) builds four films from the same bake:

| Variant | Camera |
| --- | --- |
| `control` | The delivered film: one stepped value per shot |
| `directed` | The plans |
| `revised` | The plans, with one local edit: Juniper's eyebrow snap starts 6 frames later and eases 4 frames longer |
| `fresh` | `directed` with only the undrawn title changed, so picture keys are cold |

The directed take:

- **Bakery.** The establishing wide creeps in as Milo reaches the counter. The offer opens on a two-shot, pushes slowly onto Milo's "I don't like tea-cake" with look room toward Juniper, and pulls back when he spots the stand. Juniper's close-up, tighter than the two-shots around it, adjusts as she lifts the muffin. The handoff pulls out after the transfer.
- **Terrace.** The wide pushes in as they reach the table. The two-shot pushes onto the insistence, then pulls out quickly on the slip to take in the falling muffin. The silent low shot is kept from the control. The recovery rises from Milo's crouch into a full two-shot that holds through the share and the bites. The gobble is a close-up with look room. The payoff opens on a full two-shot, snaps onto Juniper's raised eyebrow, the beat the 1.3F–G review found too subtle, then widens for "hungry" and relaxes for the last line.

Every cut stays on its original frame. Only the terrace cut is flagged as a jump. That is the change of location, where both projects hold the same wide.

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
py examples/biscuit/camera_check.py build LIBRARY BAKE OUT       # BAKE from film_check.py build
py examples/biscuit/camera_check.py report SCRATCH --engine-head SHA --prior PRIOR/remote/base
```

### Measured before rendering

`direct` takes about 4 s per half on this Mac, data only. The directed bakery has 141 camera keys and 136 moving frames. The terrace has 155 keys and 148 moving frames. In the film, the directed take differs from the control on 1,182 of 1,440 frames. The revision changes frames 1321–1347 only (27 frames), all inside the payoff shot [1296, 1440). The 21 tests in `tests.test_cartoon_camera` pass in under a second.

**Faces (1.4B).** As a data-only integration fixture, 1.4B's flattened turned-view demo and its profile control were framed with a two-shot, a push onto Milo's head, a pan to both heads, a cut to Juniper's head and a pull-out, all across view swaps. Head boxes follow the drawing shown on each frame, for example Juniper's top edge at 178.2 turned against 175.2 in profile at frame 30. Every hold kept its clearance, and the layers and sound plan of both projects were unchanged.

### Remote check

<!-- EVIDENCE -->

## Limits

- **No tracking.** Framing is static per hold. A subject that crosses the frame during a long hold widens the whole hold. Split it with keys when that matters.
- **Look room is authored.** `look` is a signed number in the plan. The camera does not read facing or gaze.
- **Boxes include occluded parts.** A character behind the counter still counts its legs, so pick `head` or `body` there. `body` leaves out legs and tail, so a medium two-shot may crop feet and tail at the frame edge, as the Tea-cake two-shots do. Juniper's scarf is a body part, so `head` alone does not frame it.
- **Moves are not checked for motion quality.** An `ease` that is too short is allowed. The report and decoded review show how far it moves per frame.
