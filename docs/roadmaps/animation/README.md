# Aether 1.3 · Character animation integration

[All roadmaps](../../../README.md#roadmaps) · [Director](../../../director/sequence.md) · [Resonance](../resonance/README.md) · [Render Farm](../../../farm/README.md)

**Proposed plan.** Give a creator a recurring cast, editable performances and a scored movie they can revise one shot at a time. Start with one 15-second original cartoon on a remote Mac. Choose one 2D renderer from the results. Keep the existing Metal path for current films.

## First film · The Biscuit

Use one kitchen, one biscuit, one visible character and an offscreen parent. Draw Milo as an original young otter. Give him a strong silhouette, a movable tail and a readable three-quarter face. A viewer watching on mute should understand why he hides the biscuit.

| Frames at 24 fps | Picture | Sound and direction |
| --- | --- | --- |
| [0, 96) | Wide. Milo walks to the table, plants both feet and spots the biscuit. | Time two soft footsteps to planted feet. Let his eyes find the biscuit before his head turns. |
| [96, 192) | Medium. He checks both ways and reaches. At frame 168 the biscuit moves from the table to his paw. | A plate tap marks contact. Keep the biscuit under his paw across the cut. |
| [192, 264) | Close. His ears rise, he freezes, then hides the biscuit behind his back. | Mum calls “Milo!” at frame 204. Hold the reaction long enough to read. |
| [264, 360) | Medium. Milo smiles and says “What biscuit?” A crumb drops from his whiskers. | Animate his mouth from the recording. Leave a quiet beat before the crumb lands. |

The reply gives us a visible speaking test. Use one 15-second performance with four camera trims on the same source clock. Each range includes its first frame and excludes its end. Keep the drawings, poses, recording and timing identical between candidates. Start at 960 × 540, 24 fps and 48 kHz stereo. That gives 360 frames, 2,000 samples per frame and 720,000 samples per channel. Render one 1920 × 1080 close-up to check outline and mouth quality.

## What Aether owns

| Owner | Integration work | Boundary |
| --- | --- | --- |
| Aether Library | Versioned cast, model sheets, layered art, pivot points, named joints, expression and mouth drawings, action clips, props and sets. | Store reusable content and its rights information once. An episode references exact revisions and instance IDs. |
| Director | Compile actions, dialogue, holds, gaze, attachment changes and camera cuts into an editable shot plan. | Own absolute source time and continuity. A renderer can reconstruct any frame directly. |
| Picture adapter | Convert a prepared shot and a frame range into ordered RGBA frames. | One selected backend per shot. Keep audio, transitions and encoding in the existing pipeline. |
| Resonance | Mix recorded dialogue with music, effects and ambience. Generate editable mouth cues from the same recording. | Keep speech on a separate stem. Record the clip hash, speaker, script, timing and cue overrides. |
| Farm | Deliver frozen inputs, select a compatible worker, run the adapter, verify and return results. | Use the worker's internal SSD for active outputs and cache. Return the movie and receipts by default. |

## Implementation order

### F0 · Freeze the shared contract first

1. Add an opt-in cartoon project type and one small, redistributable test rig. A project references cast, set, dialogue and action versions. The Library resolves them into a lock. Preserve the existing JSON and Metal behavior when the type is absent.
2. Separate picture preparation from [the current Metal checks](../../../director/preview.py) and [sequence source identity](../../../director/sequence.py). A prepared cartoon shot carries a version, dimensions, clock, camera, cast IDs, drawing hashes, pose tracks, visible layers, mouth cues and prop ownership. Specify canvas coordinates, pivot units, draw order, color conversion and alpha handling. Keep a common opaque RGBA8 output for the first film.
3. Define an absolute-frame evaluator. Start with keyed local transforms, stepped drawing changes and named attachment points. At pickup, preserve the prop's world transform as its parent changes. Seeking to frame 220 must show the correct owner without replaying frame 168.
4. Use a synthetic renderer and a short recorded line to prove a local CLI export, a trimmed sequence and an offline restore. Reject missing drawings, unknown joints, cyclic parents, overlapping prop owners and mismatched audio pins before rendering. Re-run legacy shot, sequence and cache tests.

**First deliverable** — Review the fixture, schema, expected poses at frames 167, 168 and 220, and a failing edit before building the artist tools. Keep project data independent of Godot nodes and ThorVG objects.

### One edit through the pipeline

This is a proposed fragment of the test fixture. The Library supplies the named poses, socket and clip. Director resolves relative times before either adapter runs.

```json
{
  "cues": { "pickup": 168, "mum_calls": 204 },
  "time_unit": "source_frame",
  "attachments": [
    { "prop": "biscuit", "from": "table.plate", "to": "milo.paw_l", "at": "pickup" }
  ],
  "dialogue": [
    { "speaker": "mum", "clip": "mum_call_01", "at": "mum_calls" }
  ],
  "actions": [
    { "actor": "milo", "pose": "ears_up", "after": "mum_calls", "offset_frames": 3 },
    { "actor": "milo", "pose": "freeze", "after": "mum_calls", "offset_frames": 6 }
  ]
}
```

Moving `mum_calls` from frame 204 to 216 moves the voice from sample 408,000 to 432,000. The ears now rise at frame 219 and the freeze begins at 222. Keep the pickup at 168 and the cut at 264. Reject a take if the shifted line no longer fits its assigned span. Render the affected range, compare it to a fresh full export and verify that earlier pictures, music and the plate tap are unchanged. Compare the isolated stems before mastering to separate timing from changes in master gain.

### F1–F4 · Run in parallel once F0 is agreed

| Track | Work | Evidence to bring back |
| --- | --- | --- |
| F1 · Godot | Build a trusted, pinned [Godot cutout rig](https://docs.godotengine.org/en/stable/tutorials/animation/cutout_animation.html) adapter. Exercise skeletons, pose clips and fixed-rate [movie output](https://docs.godotengine.org/en/stable/tutorials/animation/creating_movies.html). | Run from the actual worker account with no editor interaction. Test a fresh process starting mid-action. [Seeking skips intervening events](https://docs.godotengine.org/en/stable/classes/class_animationplayer.html), so read prop ownership and visibility from Director on every frame. |
| F2 · ThorVG | Use [ThorVG](https://github.com/thorvg/thorvg) as a C++ vector renderer. Start with CPU rasterization, a constrained SVG subset, per-part transforms, masks and explicit stacking. | Render the same poses and artwork. Measure the extra rigging, deformation and authoring code Aether would need to maintain. Document unsupported artwork. |
| F3 · Speech | Start with original recorded WAVs. Use [Rhubarb](https://github.com/DanielSWolf/rhubarb-lip-sync) to time six basic mouth shapes and a rest pose. Convert JSON timestamps to sample offsets once and save corrections separately. Extend [score preparation](../../../director/preview.py) and the [score cache](../../../director/score_cache.py) to bind the dialogue stem to verified clip bytes and timing. | Replace one line, check silence, lip closures and onset, and preserve hand-edited cues when the audio is unchanged. Flag stale overrides after replacement. Review both the isolated voice and the mixed film. |
| F4 · Farm and assets | Extend the [job bundle](../../../farm/bundle.py) and [worker](../../../farm/render.py) for a versioned, allowlisted set of rig JSON, artwork, dialogue WAV and cue files. Carry the backend, version and aspect ratio through submission and verification. | Send one shot from a clean editor to a worker with an empty cache, interrupt it, retry and fetch. Refuse missing capabilities, damaged assets, external SVG references, unsafe paths and submitted scripts. |

Install approved runtimes and adapter code on the worker. Keep drawings, clips and JSON as data. Pin dependency versions and retain license notices, including third-party dependencies. Check redistribution rights for drawings, voices, fonts and recordings separately. Keep private series content outside the public engine repository.

### F5 · Decide which renderer ships

Run the same film through both adapters on the same Mac. Alternate order over three trials. Record setup time, artist time to rig and revise, peak memory, scratch space, bytes transferred, cold and warm export time, and submission-to-verified-fetch time. Separate queue and network time from worker time. Include runtime startup and any image-sequence conversion.

**Required evidence**

- **Performance and acting.** Watch both decoded movies at normal speed and muted. Check planted feet, eye direction, hand contact, layer changes, the freeze and the comic pause. Inspect the close-up for outline shimmer and lip closure. Record an explicit creative review.
- **Repeatability.** Within each pinned backend and worker configuration, compare full output against shuffled seeks, a fresh-process range [192, 264), and a resumed attempt. Require identical raw frame hashes and matching PCM slices. Across backends compare pose, contact and cue timing, then judge the images side by side. Rasterizers can draw different edge pixels.
- **Editing.** Move Mum's cue 12 frames later and move only the linked reaction. Replace Milo's voice with an equal-length take. Verify his mouth and dialogue update while unrelated shots and music retain their hashes. Change the camera alone and require identical score PCM.
- **Speed.** Target a three-second revised preview in under 10 seconds and the first complete 15-second preview in under 60 seconds on the worker. Report the median and range separately for each edit. Also report what the creator waits from submission through fetch. These are proposed targets. The 1.2 measurements were for a different film.

Prefer Godot if both pass and its rigging workflow saves author time. Choose ThorVG if its simpler worker deployment or frame access outweighs the additional rigging work. If neither passes, identify the failed shot and rerun a focused experiment. Record the decision and retire the losing prototype before expanding the cast.

## Integration after selection

1. **1.3A–B · Renderer and cast.** Integrate the winner into [picture caching](../../../director/picture_cache.py) and the Library catalog and preservation flow. Bind frame keys to backend version, adapter, visual inputs, resolved performance, absolute frame and settings. Keep voice-only data out of the picture key when the visible cues are identical. Reopen the pilot from a clean cache and change Milo's costume without changing his motion.
2. **1.3C–E · Performance and dialogue.** Add a second rig, walk, stop, reach, hold, release, look, blink, speak and react. Start from authored clips with editable timing. Prove a 30-second conversation with a prop handoff, a silent reaction and a mid-line camera cut. Give the line one continuous audio owner across the cut.
3. **1.3F–G · Sets and story direction.** Add a second set and reusable props. Create a 60-second short from a shot list. Translate a short script into suggested actions only after the same actions work through project edits. A creator can change a beat, preserve approved performances and preview just the affected range.
4. **1.3H · Series proof.** Deliver a 3–5 minute pilot, then a second story using the same cast, voices and style through Library and project edits alone. Record how long the second episode takes to author, revise and render. Any required engine patch identifies a missing capability.

Defer a full Studio timeline, a custom vector rasterizer, multilingual voice generation and mixed 2D/3D lighting until the first film demonstrates where creators actually need them.
