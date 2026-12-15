# Reusable acting beats (opt-in)

A small library of acting intentions that any rigged actor can play, retimed, scaled and mirrored, without new keys per shot. It follows the reuse decision to invest first in repeatable acting choices. Director keeps the clock, speech, contacts, ownership and cuts. Godot is an offline authoring and import tool, and the result is ordinary F0 keys. Nothing here renders, scores or touches the Farm.

## Try a four-second exchange

The [example generator](../examples/biscuit/acting_demo.py) creates a new, self-contained Library and three JSON files. Milo starts to reach and hesitates. Juniper listens. They turn in succession. Use the [drawing bank guide](cartoon_art.md) for the layered SVG contract.

```sh
cargo +1.95.0 build --locked --manifest-path director/svg_art/Cargo.toml --target-dir build/svg-art
python3 -B -m examples.biscuit.acting_demo build/acting-demo
python3 -B -m director.cartoon_acting expand build/acting-demo/library build/acting-demo/source.json build/acting-demo/revised.json --report build/acting-demo/revised-report.json
```

Edit `source.json` and repeat the last command. `expanded.json` is the original F0 control. `report.json` lists the timing and channels for each beat. The two listener variants inherit the brow-equipped cast mappings. Rust is only needed to generate new drawings. Existing JSON Libraries can expand beats using Python alone.

## What is in the library

[`library/acting/beats.json`](../library/acting/beats.json) holds editable clips at 24 fps with integer frames. Each clip has an `intent`, a `length`, markers `hit` (the accent) and `hold` (where the release begins), and tracks keyed `role.channel`.

| Beat | Frames | What plays |
| --- | --- | --- |
| `hesitate` | 30 | An aborted reach leads, the body pulls back on the catch, the brow knits, the eyes drop while it withholds, then it lets go |
| `listen` | 40 | A half-blink glance, then the head follows late with a tilt. The front ear perks and the brow cocks on one side. A reply opens and is withheld, then it settles |
| `surprise` | 28 | An anticipation blink, then the take: eyes wide, brow and ears up, head and body back, mouth open. A hold, then it settles |
| `nod` | 20 | A small lift and two nods down, eyes half-closed on the first |
| `sigh` | 36 | An inhale back, then a deflate: body and head sink, ears droop, eyes lower, brow falls. A slow recovery |

Clip rules, checked on load and import:

- Roles are `head eyes brow mouth ear_l ear_r body arm_l fore_l arm_r fore_r tail tail_tip`. Root and legs are never moved, so stance and footfalls stay with the walk and the solver.
- Channels are `angle x y`, which blend linearly between keys exactly as Director evaluates them, and `drawing` for `eyes mouth brow`, which steps.
- Every track starts at frame 0 at rest (`0` or `"rest"`), keys increase strictly with no duplicates, and the track ends at rest.
- Values are offsets for a right-facing actor: a positive angle is clockwise on screen and a negative `y` is up. Drawing values name a state (`open`, `wide`, `half`, `closed`, `down`, `smile`, `rest`), not a drawing.
- A hold is a pair of equal keys. There are no eases: add keys to shape a curve.

The same clips are a native Godot 4.7.1 `AnimationLibrary` in [`library/acting/acting.tres`](../library/acting/acting.tres). Each clip is one `Animation` with value tracks at `NodePath("role:channel")`. Moving tracks are linear and continuous, drawing tracks discrete. Markers are Godot animation markers, and the intent is metadata. Sub-resource ids are the clip names, so authoring is byte-repeatable.

## Cast maps

[`library/acting/cast.json`](../library/acting/cast.json) maps each rig version:

- `facing`, `left` or `right`, checked against the rig: its tail trails, as the solver reads it.
- `parts`, role to part. Roles not listed map to the part of the same name. `null` marks a role the rig does not draw, and its tracks are skipped and reported as `absent`. A role that is neither present nor `null` is refused.
- `views`, the direction-aware drawing tables. `forward` and `back` each map a role's state to a drawing ID. Facing `back` uses the `back` table: open eyes become `eyes_back`. A missing combination is refused, for example `wide` eyes facing back.
- `scale`, a per-channel factor such as Juniper's `body.angle` 0.85.
- `timing`, the actor's own attack, pause and release. Juniper attacks at 0.75, pauses 3 frames longer and releases at 1.25.
- `base` inherits another entry. `parts`, `scale` and `timing` merge, and other fields replace.

The map covers committed Milo @3/@4 and Juniper @2/@3, where the brow is `null`. It also covers the F–G brow rigs Milo @5 and Juniper @4 with `brow: "brow"`. The tests use a temporary Library and exercise the brow as a child of the head at z 6.1.

## Using a beat

A project or performance action may name a beat in place of joints:

```json
{"actor": "juniper", "after": "spot", "offset_frames": 2, "beat": "listen",
 "intensity": 0.8, "retime": {"attack": 1.0, "pause": 6, "release": 1.0}, "facing": "forward", "drop": ["head", "eyes"]}
```

- `at` / `after` + `offset_frames` time it like any action.
- `intensity` (0–2, default 1) multiplies every offset. Drawings keep their timing.
- `retime` multiplies onto the actor's timing. `attack` stretches `[0, hit]`, `pause` holds the pose at `hold` for whole extra frames, and `release` stretches what follows. Keys round to whole frames, and a stretch that lands two keys of a channel on one frame is refused.
- `facing` is `forward` or `back`. `back` mirrors horizontal channels (`angle`, `x`) and uses the `back` drawing table.
- `drop` leaves out channels or whole roles, for example to let `gaze` drive head and eyes.

`expand` replaces each beat with ordinary F0 actions. A blended key is `rest + sign × intensity × scale × offset`, where `rest` is the channel's value at the beat start from Director's own tracks. The sign is the rig's facing times the beat's facing. The last key returns to exactly `rest`, and a `"rest"` drawing restores the drawing shown at the start. Consecutive keys become `at`/`frames` ramps that reach each value on its frame, and holds produce no keys. The result passes `cartoon.prepare`. In a performance, solver actions pass through untouched and the generated keys feed the solver as FK.

**Refusals.** A beat never keys a channel something else owns:

- **Keys.** Another key of that channel inside the beat, or a blend still running into it.
- **Overlaps.** Another beat on the same actor channel.
- **Gaze.** `head.angle` and `eyes.drawing` over `[at, until)`.
- **Blink.** `eyes.drawing` for the blink's frames.
- **IK.** `arm_l`, `fore_l` and `paw_l` for the whole film, because the solver owns the arm.
- **Speech.** The speaker's `mouth.drawing` over each dialogue span.
- **Contact.** Every part on the chain from an attachment's socket up to the root, within 6 frames either side of the handoff. Before a bite, the cheek chain includes the head.
- **Solve-placed cues.** Any channel an action keys when it is timed from a cue only the solve places, such as a fall's `land`, over the whole film.

The beat must also end inside the shot.

## Godot authoring and import

`author` sends the clips as data to `director/godot_acting/acting.gd`, run headless with the pinned binary (`--headless --script`, no scene, viewport or playback). The script builds an `AnimationLibrary` and saves it with `ResourceSaver`. Python then imports the result and requires the same clips.

`import` reads an `AnimationLibrary` edited in Godot and returns the clips:

- Use trusted local authoring files only. The importer checks the staged text for AnimationLibrary and Animation headers and refuses external resource declarations, script assignments and unexpected constructors. This check is not a sandbox.
- Only enabled value tracks are read, on non-looping animations. Moving tracks must be linear and continuous with plain transitions, and drawing tracks discrete.
- Key times and markers must fall on whole frames (within 0.001 frame), with no duplicates.
- Godot samples every track at each whole frame by forward lookup, and those samples must match Director's linear or stepped value, within 1e-4. Saved float32 times are rounded after sampling.

## Commands

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
py() { uv run --frozen --project resonance python -B "$@"; }
py -m director.cartoon_acting expand LIBRARY PROJECT.json OUT.json [--report REPORT.json]
py -m director.cartoon_acting author [BEATS.json] OUT.tres        # pinned Godot; reads back before writing
py -m director.cartoon_acting import IN.tres OUT.json [--fps 24]   # pinned Godot
py -m unittest tests.test_cartoon_acting -v
```

Bake an expanded performance as before: `python -m director.cartoon_perform bake LIBRARY OUT.json BAKED.json`. The report lists each beat's actor and rig, absolute start, end and markers, effective timing, and moved, absent and dropped channels. It also gives digests of the clips and cast map used.

## Tested here

`tests.test_cartoon_acting` makes 16 checks, all passing with the pinned Godot 4.7.1 present. They use the committed Library in a temporary copy, plus the brow rigs and a synthetic half-second line:

- **Repeatable.** Clean expansions produce identical keys. Sound plan, schedule, mouth cues and prop ownership are unchanged from the project without beats.
- **Local.** Only the beat's mapped channels change, and only inside `[start, end]`. Roots, legs and feet keep identical world transforms on every frame.
- **Per actor.** On the same `surprise`, Milo's head reaches −7° at 36. Juniper's reaches −6 + 6.3 from her smile, mirrored and scaled, at 35, with the hold three frames longer, and returns to −6. The ears mirror and the eyes go `eyes_wide`, then back to `eyes_front`.
- **Brow.** On Milo @5 and Juniper @4 the brow rises 5 units on both and tilts −4° and +4°. On @4 and @3 it is reported absent.
- **Edits.** Moving a beat six frames changes frames only in the union of both spans. Half intensity halves the offsets inside the same span. A pause of 4 moves `hold` and `end` by 4. An over-tight attack is refused.
- **Clip edits.** Changing one clip key changes only `head.angle`, inside that key's interpolation spans. The same edit made in the `.tres`, as the Godot editor saves it, then imported, behaves identically. An off-frame key time is refused.
- **Seeks.** Sequential, shuffled and reverse seeks evaluate identically.
- **Refusals.** Each refusal above is tested, along with the safe variants: dropping the mouth during speech, and dropping body and arm near the handoff.
- **Performance.** In `examples/biscuit/contact.json`, a Juniper `listen` is refused while her look-down follows the solve-placed landing, and accepted with head and eyes dropped. Solver actions pass through unchanged, and `cartoon_perform.request` takes the keys as FK. Overlapping gaze is refused unless head and eyes are dropped.
- **Godot.** The committed `acting.tres` equals a fresh `author`, and imports back as the clips.

## Limits

- **Views.** The original rigs are profile-only. The listener variants support coordinated profile, three-quarter and front bundles during silent reactions. Keep dialogue, gaze and contact on profile art. The `back` table indicates a glance, not a head turn.
- **Shape.** Clip shape is linear between keys. Easing means more keys.
- **Contact.** The contact margin is a fixed six frames.
- **Solve-placed cues.** A beat cannot share a channel with anything timed from a cue only the solve places, until that cue is pinned.
- **Arms.** Beats leave the arm alone whenever the actor has `ik`.
- **Integration.** The 96-frame demo test shifts Milo's hesitation by six frames, checks isolation and expands every beat on both listener rigs. A separate local data-only check used `contact.json` with Juniper gazing at Milo's head during [150,175), lead 2 and 6 frames of easing. Compared with that control, adding `listen` at 150 at intensity 0.8 with head and eyes dropped changed Juniper layers only on frames 151–193. Both headless bakes agreed on schedule, sound plan, feet and prop ownership. This fixture uses Juniper @2, without brow.
- **Farm demo.** Worker-03 rendered 96 frames at 24 fps, 1920×1080, with ThorVG on engine `bce4724`. The initial demo (`e3f4c9135e1d68bede92b4996618cb3a`) held the bodies still during the turns. The revised example (`40b532c1fcf99a0c3ae0a271c2d6b810`) layers a forearm gesture, an offset shoulder recoil and ear and tail settling over the view swaps. The decoded frame review showed staggered reactions with feet planted. The head turns still use stepped drawings and the torsos remain in profile. This is a silent acting test, with no speech or held props.
