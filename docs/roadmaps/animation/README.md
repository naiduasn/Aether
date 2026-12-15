# Aether 1.3 · From a 15-second performance to a five-minute short

[All roadmaps](../../../README.md#roadmaps) · [Director](../../../director/sequence.md) · [Resonance](../resonance/README.md) · [Render Farm](../../../farm/README.md)

**Next up · Review the finished minute and the integrated 30 seconds.** [Tea-cake](../../../director/cartoon_perform.md#13fg--tea-cake), a 60-second two-location short, passed all 23 worker-03 checks. [Quite calmly](../../../director/cartoon_perform.md#14e--quite-calmly) (1.4E) puts acting beats, face views, the SVG set kit and directed camera into one 30-second scene, with a matched simple control, and passed all 20 worker-03 checks at 540p and 1080p. Watch both at normal speed, muted and with sound, and approve or list retakes before starting the five-minute production. Final casting and worldwide voice rights remain open.

## What we decided

- **Godot solves motion.** Bake the rig, planted steps, reaches and follow-through into editable, time-indexed actions. Hand contact is solved by constraint. Gravity and floor collision after a release are solved by Godot Physics 2D and baked to keys.
- **ThorVG draws the cartoon on the Farm.** Select it explicitly. The Godot picture adapter stays available for comparisons and the CLI still defaults to synthetic test pictures. Aether’s Metal renderer stays in use for cinematic 3D work.
- **Aether directs the film.** Keep the cast, cues, camera, cuts, sound, version locks, caching, recovery and delivery independent of the picture adapter. Keep recordings, movies and working media out of Git.

In the [F5 comparison](../../../director/cartoon_f5.md) and [Godot motion rerun](../../../director/cartoon_perform.md), the same motion fixes worked on both renderers. All 79 sampled ground contacts held within one pixel on both. For a 15-second take with cold picture keys on worker-03, median Director time was 3.26 seconds with ThorVG and 13.71 with Godot. A revised three-second ThorVG reaction took 15.68 seconds from submission through fetch. Worker pickup alone took about 8.4 seconds. Track that delay separately from animation work and keep the ten-second revision target open.

## Route to release

Start story and voice work alongside the engine work. Plan for two speaking characters, two main sets and limited 2D animation at 1080p24. Juniper and Milo are test characters. The story and final casting are open.

| Phase | Make | Ready to advance when |
| --- | --- | --- |
| **Preproduction · weeks 1–2** | A one-page story with a clear emotional turn, a timed script and a full five-minute storyboard cut with temporary voices. Start voice permissions and art approvals immediately. | Watch all five minutes. Lock the beats, shot list, running time and asset list before polishing individual shots. |
| **1.3A · Reusable motion, verified on one role** | Recast the 15-second performance with different limbs and grip. Then change costume and retime a reaction independently. | [Recast, restore and both edits verified](../../../director/cartoon_perform.md#13a--recast-the-biscuit). The costume edit kept identical motion. A 12-frame delay changed only frames 60–98. Both kept identical audio. |
| **1.3B · Contact and weight** | Put two actors in one shot. Reach, transfer the biscuit, accidentally drop it and recover it. Use hand constraints while held and a deterministic gravity and collision solve after release. Bake the result for direct seeking. | [Verified on worker-03](../../../director/cartoon_perform.md#13b--contact-and-weight): one owner per frame, both paws on the biscuit at transfer (an authored 8-unit grip offset), a continuous release, and landing, bounce and sound on the solved frames. A fresh export and a mid-drop seek matched. Moving the handoff 12 frames moved the landing and its sound 12 frames. The edit also changed every later frame slightly (frames 100–335), because the fall depends on the release pose. |
| **1.3C–E · 30 seconds by week 3** | Produce a scene from the chosen script with a handoff, two distinct voices, a silent reaction and a cut mid-sentence. Add gaze, listening, anticipation and a pause before the payoff. | [27 checks passed on worker-03](../../../director/cartoon_perform.md#13ce--one-muffin-left). The fresh and cached movies matched byte for byte. The line crossed frame 502 once and the seek matched the full cut. Replacing the line changed exactly 65 raw frames. Director rejected the stale mouth correction. The 1080p export took 34.71 s through fetch. Normal-speed creative review and worldwide voice clearance remain open. |
| **1.3F–G · One finished minute by week 4** | Finish a representative minute across both sets with final art, voices, music, effects and captions. Include the hardest interaction. | [23 checks passed on worker-03](../../../director/cartoon_perform.md#13fg--tea-cake). The 1080p minute decoded to 1,440 frames and 2,880,000 samples, with one score across the bakery-to-terrace cut and a silent beat after the fall. Every line sat 14–23 dB over any music beneath it, and Whisper base recovered 32 of 35 words. A cancelled HD job reused 1,200 frames on resubmit and matched byte for byte. **Still open:** normal-speed creative approval, final casting and worldwide voice rights. The art and voices are a working cast. |
| **1.4A–E · Integrated acting, faces, sets and camera** | Reusable acting beats, multi-angle faces, an SVG set and prop kit, and a cinematic camera plan. Then one 30-second scene that uses all four, against a matched simple control with the same timing and sound. | [20 checks passed on worker-03](../../../director/cartoon_perform.md#14e--quite-calmly). The control, directed, edit, fresh and HD exports carry identical PCM. The fresh repeat reused 0 frames and matched byte for byte. A seek across the cut matched. Moving the double take changed exactly frames 486–499. Every line started on its sample, with a silent reaction from 462 to 572. **Still open:** normal-speed creative approval and worldwide voice rights. |
| **1.3H · Full cut and release** | Finish the remaining shots in batches, locking approved shots. Assemble the full edit, mix, captions, credits and title. | Verify the fetched master independently, including 7,200 frames and 14,400,000 samples per channel at 48 kHz for exactly five minutes. Watch the complete encode muted and with sound. Check continuity, intelligibility, lip closures, captions, rights and credits. Restore the project and reproduce a revised shot before release. |

**Reforecast from the finished minute (15 December 2026).** The rendering is not the constraint:
- **Worker time.** One verified minute took about 2 minutes of worker render time per suite round. A full suite, including HD, ran in under 5 minutes from submission to fetch.
- **Authoring time.** Authoring and fixing the minute took one agent about 85 minutes elapsed. That figure includes a music engine PR and two worker repairs. About 15 bake retakes were spent on reach, bite cover and staging. The suite was rerun once after its own balance check caught a mix flaw.
- **Approved seconds.** None yet. No seconds are approved until the normal-speed review signs off, so approved seconds per week is still unmeasured.
- **The remaining four minutes.** Repeating this rate per minute would mean roughly 6–8 agent-hours of authoring and under an hour of worker time.
- **What actually sets the schedule.** Story and shot approval, retakes from review, casting and rights clearance.
- **No date yet.** Commit to a date only after one review cycle on Tea-cake gives a measured approval rate. The earlier aim of a full cut in weeks 7–8 still holds, but only if review approves about a minute per week.

**After release.** Make a second story with the same cast and style using project and Library edits alone. Track every engine patch it needs. Defer a full Studio timeline, a custom vector renderer, multilingual voice generation and mixed 2D/3D lighting until a concrete production need emerges.

---

## Foundation · original F0–F5 brief

The following brief records the original comparison criteria. See the linked reports above for measured results and outstanding checks. The test dialogue is synthetic. A production voice and full-speed creative approval remain open.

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
