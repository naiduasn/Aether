# Multi-angle faces through speech (opt-in, 1.4B)

Turn Milo's and Juniper's faces between profile, three-quarter and near-front while they speak, blink, gaze and play beats. Every writer keeps naming **profile** drawings, because they own the expression. A per-actor **view schedule** owns the angle. [`cartoon_face.py`](cartoon_face.py) flattens both into an ordinary F0 project. Director, the Farm and ThorVG receive an unchanged contract. No change to `cartoon.prepare`, rigs or pictures. It builds on the [listener rigs](cartoon_art.md) and [acting beats](cartoon_acting.md).

## Try it

```sh
cargo +1.95.0 build --locked --manifest-path director/svg_art/Cargo.toml --target-dir build/svg-art
python3 -B -m examples.biscuit.face_demo build/face-demo VOICE_LIBRARY
python3 -B -m director.cartoon_face expand build/face-demo/library build/face-demo/control.json \
    build/face-demo/views-turned.json OUT.json --report REPORT.json
```

`VOICE_LIBRARY` is any Library holding the pinned Tea-cake WAVs. They are not in Git. [`scene_voices.py`](../examples/biscuit/scene_voices.py) rebuilds them. The lock checks their hashes. The [demo](../examples/biscuit/face_demo.py) is eight seconds. Milo says *"There is still one muffin left."* and turns to the audience mid-line while Juniper listens and glances. Then they swap roles: Juniper says *"Oh, I couldn't possibly."* and turns back before the line ends. Blinks cross turns. It writes the source, the expanded beats, each schedule and report, and four F0 projects that share one source:

| File | What differs from `turned.json` |
| --- | --- |
| `control.json` | Every face held in profile: the matched neutral control |
| `turned.json` | — |
| `expression.json` | Milo's eyes widen at 104–109. Views unchanged |
| `retimed.json` | Juniper's turn is six frames later. Expressions unchanged |

## View schedules

A views file maps actors to keys. Each key is timed like an action, with `at` (frame or cue) or `after` + `offset_frames`. Before the first key the face is in profile.

```json
{"milo": [{"at": 16, "view": "quarter"}, {"at": 18, "view": "front"},
          {"after": "reply", "offset_frames": 6, "view": "quarter"}, {"at": 52, "view": "profile"}]}
```

`cartoon_face.turn(at, path=("profile", "quarter", "front"), every=2)` returns the keys for a turn that holds each breakdown `every` frames. Keys must increase, and each key moves to a neighbouring view, so a turn always passes through three-quarter.

## Face tables

[`library/acting/faces.json`](../library/acting/faces.json) lists the rigs that can turn and how:

- `views`, in turning order, starting with `profile`.
- `drawings`, a name pattern for each face part. `{drawing}` is the profile drawing being shown and `{view}` the angle. Milo and Juniper use `head`, `eyes` and `brow` → `{drawing}_{view}`, `ear_l` → `ear_l_{view}` and `ear_r` → `ear_r_{view}`. The far ear stays behind the head at its own depth. `None` (hidden) stays hidden.
- `mouth`, the placement in each turned view, an `at` offset from the mouth's rest, and optionally `z`. Milo's mouth sits under the turned nose at `[-11, -5]` and `[-26, -5]`. Juniper's is mirrored at `[10, -6]` and `[26, -6]` with `z` 5.45. Her scarf (5.5) then covers an open jaw instead of the jaw covering the scarf. Profile uses the rig's own placement.

## What expand does

`expand(root, project, views)` runs last, on a project whose beats are expanded and whose performance is baked. It returns `(project, report)`.

- **One swap per frame.** At every expression key and every view change, each face part takes its view's drawing on the same frame, as stepped keys. A frame depends only on keys at or before it, so seeks agree in any order. All face parts on a frame come from one view. Keys that would not change a drawing are left out.
- **Speech.** Director still turns Rhubarb's A–F and X cues into `mouth_*` keys and owns the sound plan. The view moves the mouth part, by a stepped `x`, `y` and `z` key on the turn frame, so every shape plays on the turned muzzle. Mouth drawings are shared across views.
- **Blinks and gaze.** Solver blinks (`eyes_half`, `eyes_closed`) and gaze (`eyes_front`, `eyes_down`) arrive as profile drawings after the bake and map like any expression. Gaze still turns the head by rotation.
- **Beats and poses.** Beat drawings come from the cast's tables. A pose that sets a face drawing is inlined so its other channels survive.
- **Report.** Each actor's resolved keys, the face parts it swapped, the keys it wrote, and for each line the turns that fall inside it. It also gives a digest of the face table.

It refuses, with the actor and frame:

- a rig without a face table, an unknown view, or keys that skip a view, repeat or fall outside the shot
- a pattern whose drawing is missing (`no front drawing 'eyes_back_front' …`)
- an action, beat or pose that keys a drawing which already names a view (`head_quarter`, `mouth_rest_front`, `listener_art.bundle`). Schedule the view instead.
- any other key of `mouth.x`, `mouth.y` or `mouth.z`
- a turned face while a prop rests on a socket under the head, such as Milo's cheek during a bite, from 6 frames before the attachment (or frame 0, if it starts there) to 6 frames after its release
- unexpanded beats or solver actions

## Evidence

Run the data-only tests with `AETHER_VOICES=VOICE_LIBRARY python3 -B -m unittest tests.test_cartoon_face -v`. The 16 tests pass, among them a headless no-draw Godot bake with gaze and a cheek contact. Demo tests skip when the voice WAVs are absent, gaze tests when Godot 4.7.1 is absent. An independent verification also checked the contract, determinism, seeks in any order, view truncation, isolation, refusals and bypass attempts.

On 15 December 2026 worker-03 rendered all four projects at 1920×1080, 24 fps, two samples per pixel, with ThorVG identity `a6c135d9…` on engine `e5dbfe0`, serially at priority −10. The receipts decoded with no failures. Private evidence, receipts and comparison sheets are in `~/.aether/verification/face14b.MQszSf`. Decoding the fetched movies showed:

- **Audio.** The decoded PCM was byte-identical across control, turned and both edits. The hashes are in `evidence.json`.
- **Turned against control.** The movies differ only on frames 16–59 and 102–143, the union of the two actors' non-profile spans. The differences stay within the head band of the frame. That is a 480×270 grayscale diff thresholded at 24 levels: localisation, not a score. Data checks show every non-face layer identical.
- **Expression edit.** Changes are confined to frames 104–109, inside Milo's eyes.
- **Retime edit.** Changes are confined to Juniper, on frames 102–109 and 128–137, the old and new turn spans.
- **Faces.** Frame-by-frame crops show speaking mouths under the nose in every view, a half-blink held through three-quarter, and Juniper's open jaw tucked behind her scarf.
- **First take.** It reused the listener bank's mouth offsets (`y` −2). Juniper's turned mouth then sat on the muzzle edge and drew over her scarf. That take is kept for comparison as `farm-turned-take1`.

## Limits

- **Stepped turns.** Each view is a drawing swap with no in-between rotation. Two-frame breakdowns read as a turn at 24 fps, but a head swing faster than that pops.
- **Torso.** Bodies, arms and legs stay in profile while the head faces front. Add shoulder motion with ordinary keys or beats.
- **Mouth shapes.** One mouth bank serves every view. Profile-drawn shapes read as slightly asymmetric on a front face.
- **Gaze.** Gaze rotates the whole head. In a front view this reads as a tilt, not a look. Use it in profile and three-quarter.
- **Contacts.** Face-socket props force profile within 6 frames of a handoff. A bite cannot be played toward the camera.
- **Rigs.** Only the two listener rigs have face tables. Other rigs are refused rather than shown in profile.
- **Review.** All checks are data-level, plus decoded localisation of the fetched movies. No scoring. Naturalness still needs review at speed, muted and with sound.
