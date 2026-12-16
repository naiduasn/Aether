# Cartoon shots (Aether 1.3 · F0)

F0 freezes the shared contract from the [animation plan](../docs/roadmaps/animation/). It adds an opt-in, versioned cartoon project, a small redistributable test Library and a renderer-neutral prepared picture. `director.cartoon` evaluates that picture at any absolute source frame. A synthetic RGBA renderer then drives the existing preview, sequence, cache, score and FFmpeg paths. The Godot and ThorVG adapters consume the same prepared picture.

A project opts in with `"cartoon": 1`. Projects without that key take the existing Metal path unchanged.

## Try The Biscuit

Run these commands from the repository root in the Resonance environment. They need FFmpeg and no Metal.

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
preview()  { uv run --frozen --project resonance python -B -m director.preview "$@"; }
sequence() { uv run --frozen --project resonance python -B -m director.sequence "$@"; }
cartoon()  { uv run --frozen --project resonance python -B -m director.cartoon "$@"; }
LIB=examples/biscuit/library OUT=output/biscuit

preview  $LIB examples/biscuit/biscuit.json $OUT/check --check --aspect 16:9
preview  $LIB examples/biscuit/biscuit.json $OUT/shot --aspect 16:9
sequence $LIB examples/biscuit/film.json $OUT/full --aspect 16:9
sequence $LIB examples/biscuit/film.json $OUT/close --aspect 16:9 --frames 192:264
cartoon  restore $LIB examples/biscuit/biscuit.json $OUT/restored
sequence $OUT/restored examples/biscuit/film.json $OUT/close-restored --aspect 16:9 --frames 192:264
cartoon  pose $OUT/check/picture.json 220
cartoon  render $OUT/check/picture.json 960 540 220 221 > $OUT/frame-220.rgba   # a fresh process seeks directly
uv run --frozen --project resonance python -B -m unittest tests.test_cartoon -v
```

`film.json` cuts one 15-second performance into four trims on the same clock: `[0, 96)`, `[96, 192)`, `[192, 264)` and `[264, 360)`. The project is 24 fps and 48 kHz stereo. That gives 360 frames, 2,000 samples per frame and 720,000 samples per channel. `frames.json` in each sequence output lists the SHA-256 of every raw RGBA frame before encoding. A range's hashes and PCM equal the matching slice of the full export. [expected.json](../examples/biscuit/expected.json) records the poses, owners, drawings and camera at frames 167, 168 and 220.

### One edit, and one that fails

```sh
mkdir -p $OUT/later $OUT/overrun
edit() { python3 -c 'import json,sys; p=json.load(open("examples/biscuit/biscuit.json")); p["cues"]["mum_calls"]=int(sys.argv[1]); json.dump(p,open(sys.argv[2],"w"),indent=1)' "$@"; }
edit 216 $OUT/later/biscuit.json && cp examples/biscuit/film.json $OUT/later/
sequence $LIB $OUT/later/film.json $OUT/later-close --aspect 16:9 --frames 192:264
edit 256 $OUT/overrun/biscuit.json
preview $LIB $OUT/overrun/biscuit.json $OUT/overrun-check --check --aspect 16:9
# invalid: dialogue[0]: mum_call_01 overruns its span by 8000 samples   (exit 2, nothing written)
```

Moving `mum_calls` from 204 to 216 moves Mum's line from sample 408,000 to 432,000. The linked reaction follows: ears rise at 219 and the freeze begins at 222. The pickup stays at 168 and the cuts stay at 96, 192 and 264. Pictures before frame 207 and the effects, ambience and music stems keep identical samples. Only the dialogue stem shifts. Compare isolated stems, because mastering applies gain to the whole mix. At 256 the 12-frame line would end at 268. Its span ends at the cut at 264, so the take is refused.

## Library and lock

A cartoon Library is a folder with `library.json` (`"cartoon_library": 1`, title, rights) and items at `kind/name/version.json`. A project names each item once in `refs` as `kind/name@version`, for example `cast/milo@1`. Kinds are `cast` (rig), `sets`, `props` and `dialogue`. Every item carries `rights` with `license`, `author` and `note`. A dialogue item records its speaker, script, WAV file, the WAV's SHA-256 and its mouth cues. All public fixture content is original and CC0. Keep private series content in a private Library.

`preview … --lock --aspect 16:9` writes `library`: `{cartoon_lock, files, digest}`. This pins the SHA-256 of every file read, including `library.json` and the WAVs. The command keeps every other project field. Every other mode reads through the pin. A changed byte, an extra or unused pin or an edited lock digest is refused before preparation. `restore` copies exactly the pinned files into a new folder and re-verifies them there. The restored folder reproduces the prepared picture, plan and lock without the source Library.

## Project fields

| Field | Meaning |
| --- | --- |
| `fps`, `sample_rate`, `duration_s` | Integers with whole samples per frame |
| `time_unit` | `"source_frame"`. Every time is an absolute integer frame on the source clock. |
| `canvas` | Stage `width`, `height` and `background` |
| `refs`, `props` | Library items by instance ID. Each prop has one initial owner socket, such as `"table.plate"`. |
| `cues` | Named frames |
| `camera` | Stepped keys `{at, center, zoom}` starting at frame 0, with optional [parallax](cartoon_camera.md#multiplane-parallax-15b) |
| `actions` | `{actor, pose?, joints?, drawings?, at \| after + offset_frames, frames?}` |
| `staging` | Optional set paint keys `[{at, set, z: {part: value}}]`. See [foreground staging](cartoon_kit.md#foreground-staging-15c). |
| `focus` | Optional stepped lens keys `[{at, depth, radius}]`. See [depth of field](cartoon_kit.md#focus-and-atmosphere-15d). |
| `atmosphere` | Optional depth-dependent paint tint `{color, strength}`. See [atmospheric perspective](cartoon_kit.md#focus-and-atmosphere-15d). |
| `attachments` | `{prop, from, to, at}` ownership changes |
| `dialogue` | `{speaker, clip, at, end, gain_db?, pan?}`. `end` is the last frame of the line's span, exclusive. |
| `sounds` | Foley or music `{id, generator, at, frames, seed, args, gain_db?, pan?, stem?}`. See [Music](#music). |
| `mouth_overrides` | Optional. Corrections to generated mouth cues, by clip. See [Dialogue and lip-sync](#dialogue-and-lip-sync-f3). |

`at` accepts a frame or a cue name. Director resolves `after` and offsets before an adapter runs.

## Prepared picture

`prepare` writes `picture.json` in place of `scene.metal`. It carries the version, canvas, clock, stepped camera, cast references, drawings with their hashes, sockets, layers, pose tracks, mouth cues and prop ownership. Each layer records its parent, pivot, base z, default drawing and any authored depth. Opt-in focus carries absolute lens keys. Opt-in atmosphere compiles tinted drawings with their own hashes. A backend needs only this file and a frame number. Its key binds the frame cache, and its hash enters the sequence source identity.

## Semantics

- **Canvas.** Stage units are canvas pixels at zoom 1. The origin is the top-left corner, and y points down. The camera maps `center` to the middle of the output frame with scale `output_width / canvas_width × zoom`. The output must have the canvas aspect.
- **Pivots and joints.** A part's `at` is its pivot in its parent's units. A root's pivot is relative to the stage. A part's local transform translates to `at + (x, y)` and then rotates by `angle` degrees. Positive angles turn clockwise on screen. Drawings and sockets use the part's local units, measured from its pivot. World transforms are `parent ∘ local`. Each rig has one root. Parents must exist, and cycles are refused.
- **Keys.** `angle`, `x` and `y` blend linearly. A key at frame A over N frames reaches its value at A + N − 1, starting from the value at A − 1. `z` and drawings step at A. Two keys for one channel on the same frame are refused. Every frame derives directly from its keys. No evaluation replays earlier frames.
- **Ownership.** A prop's world transform is `owner socket ∘ grip`. An attachment at frame F stores `grip' = socket_to(F)⁻¹ ∘ socket_from(F) ∘ grip`, so the prop has the same world transform before and after the change. `from` must name the current owner. Two changes for one prop on the same frame are refused. A prop cannot own another prop.
- **Draw order.** Layers paint in ascending `(z, instance order in refs, part order)`. Later layers paint over earlier ones. A prop paints immediately after the part that holds its current socket, so it follows that part's paint order. Hiding the biscuit behind Milo steps both `arm_l` and `paw_l` behind his body.
- **Color and alpha.** Fills are `#rrggbb` or `#rrggbbaa`. These are display sRGB code values with straight alpha. The synthetic renderer samples pixel centers without anti-aliasing. It composites in integer sRGB as `(src·a + dst·(255 − a) + 127) // 255` without linearization. The background is opaque, and output is opaque RGBA8. The existing encoder converts it to BT.709 limited-range 4:2:0.
- **Sound.** Dialogue clips are 16-bit PCM WAVs at the project rate. They are placed at `frame × samples_per_frame` on a separate `dialogue` stem. The whole clip must fit before `end`. Mouth cues are frame offsets from the line start. They step the speaker's `mouth` drawing to `mouth_<shape>`, so they move with the line. An offscreen speaker has no mouth cues. Legacy plans keep exactly three stems.

## Music

A sound with `"generator": "tune"` plays scheduled notes on [`resonance.tune`](../resonance/src/resonance/tune.py). This is a small pitched instrument that needs no sample files, so a worker can score it without an instrument bank. It goes on the `music` stem unless the sound names another stem.

```json
{"id": "theme", "generator": "tune", "at": "open", "frames": 96, "seed": 1, "gain_db": -14,
 "args": {"seconds": 4, "instrument": "mallet", "notes": [[0, 72, 0.4, 0.6], [0.5, 76, 0.4, 0.5, -0.3]]}}
```

- **Instruments.** `mallet` is a struck bar, `pluck` is a string and `bass` is a low pluck.
- **Notes.** Each note is `[start_s, midi_pitch, length_s, velocity]` with an optional `pan`. Times are seconds from the sound's `at`.
- **Limits.** Prepare refuses unknown instruments and arguments. It also refuses more than 512 notes, more than 600 seconds, starts outside `[0, seconds)`, non-integer pitches outside 24–108, lengths outside (0, 8] s, velocities outside (0, 1] and pans outside [-1, 1].
- **Window.** As with Foley, `frames` is the scheduled window. The sound is cut at its end and faded over its last frame.
- **Randomness.** Each event draws only from its own stream: a detune of at most 4 cents and a phase per partial for each note. The same project gives the same samples. The score cache key covers the Resonance source, so a change to the instrument invalidates cached scores.

## Dialogue and lip-sync (F3)

[director/speech.py](speech.py) imports a recorded line and times its mouth with [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync) 1.14.0. Rhubarb gives six basic shapes, `A`–`F`, and the rest pose `X`. A dialogue item carries exactly one of two cue forms. F0's hand-authored `mouth` holds `[frame_offset, shape]`. F3's generated `lipsync` holds `{generator, version, recognizer, cues}`, and each cue is `[sample_offset, shape]`. Import converts Rhubarb's seconds to integer samples once, with exact rational arithmetic. Cues must increase strictly and lie inside the clip. An unknown shape is refused. A speaker rig must draw `mouth_a` … `mouth_f` and `mouth_x`, the lowercase shape, for every shape it shows. A missing drawing is refused at prepare.

```sh
speech() { uv run --frozen --project resonance python -B -m director.speech "$@"; }
export AETHER_RHUBARB=/path/to/rhubarb     # must report version 1.14.0; only import needs it
python3 examples/biscuit/speech_synth.py  # generate and verify the local example WAVs
mkdir -p "$OUT"
cp examples/biscuit/speech.json "$OUT/speech.json"
speech import $LIB dialogue/my_line@1 line.wav --speaker milo --script "What biscuit?" \
       --license CC0-1.0 --author "…" --note "original recording, consent on file"
speech cues $LIB examples/biscuit/speech.json milo_reply_01          # sample, frame offset, shape, source
speech override $LIB $OUT/speech.json milo_reply_01 13920 A          # or - to remove the cue at that sample
```

`import` copies the WAV's exact bytes into a new, immutable version. It refuses an existing version, a WAV other than 16-bit PCM and empty rights. Prepare, lock, restore and score never run Rhubarb. They read the stored cues through the lock.

**Frames.** A cue shows from the frame holding its first sample: `line_start + sample_offset // samples_per_frame`. When several cues start in one frame, the last one wins. A closure, `A`, takes priority for that frame. The last shape resumes on the next frame if it is still active inside the clip. Moving a line moves its mouth with it.

**Corrections.** Corrections stay outside the Library, in the project's optional `mouth_overrides`. Each clip ID maps to `{audio_sha256, cues_sha256, set}`. Each `set` entry is `[sample_offset, shape]`, or `[sample_offset, null]` to remove a generated cue. The first two fields bind the corrections to the clip bytes and to the digest of the generated cues. A replaced take or regenerated cues make them stale, and prepare refuses them until someone reviews and removes them. Corrections change only the picture. The sound plan, score and lock stay identical.

**Score.** Scoring and every score cache lookup check that each `director.clip` event names bytes that prepare verified in this process. The event's `sha256`, `start_sample` and `samples` are part of the cache key. Corrections never enter it.

**Fixture.** [speech.json](../examples/biscuit/speech.json) is The Biscuit with `cast/milo@2` and `dialogue/milo_reply_01@2`. The new rig adds the seven Rhubarb mouths. Take 3 is an equal-length replacement. `biscuit.json` and its lock stay the F0 control. Both takes are **synthetic stand-ins**, not recordings. [speech_synth.py](../examples/biscuit/speech_synth.py) generates these Git-ignored WAVs locally before first use and checks their pinned hashes with a small formant synthesizer. Their cues come from a real Rhubarb 1.14.0 run. No rights-cleared recording of the line exists for the public fixture.

## Limits

- The dialogue WAVs are **synthetic test fixtures**, not recordings. [synth.py](../examples/biscuit/synth.py) makes F0's tone bursts, and [speech_synth.py](../examples/biscuit/speech_synth.py) makes F3's formant stand-ins. A short rights-cleared recorded line is still pending. Import accepts one with its rights.
- The synthetic renderer proves timing, ownership and order. It does not judge the look. It is point-sampled, CPU-only and has no anti-aliasing. A 960 × 540 export of 360 frames takes about 15 seconds on an M-series Mac, including H.264.
- `--instruments`, `--samples` and `--shutter` have no effect on cartoon shots. Receipts record `library_commit` as the Library folder's git HEAD, so `--expect` across a restored folder differs only in that field. Compare `rgba_sha256`, `range_pcm_sha256`, `frames.json` and `sources` instead.
- F5 compared both backends on a farm worker and recommends ThorVG. See [cartoon_f5.md](cartoon_f5.md). Defaults are unchanged.
- An opt-in Godot-solved performance (IK walk, pickup path, hide, follow-through) bakes to ordinary actions and fixes F5's walk, pickup and hide defects on both backends. See [cartoon_perform.md](cartoon_perform.md).
- `--backend godot` and `--backend thorvg` use the pinned [Godot](cartoon_godot.md) and [ThorVG](cartoon_thorvg.md) adapters. [cartoon_backend.py](cartoon_backend.py) holds the fixed list. An unavailable backend fails before writing output. Studio integration is pending. The [Farm](../farm/README.md#cartoon-jobs-aether-13--f4) carries cartoon Libraries as pinned bundles. A cartoon project needs `--aspect` that matches its canvas. `--seeks` and `--instruments` do not apply.
