# The Paper Boat · story contract (1.5A)

This draft awaits creative approval. `story.json` is the single timeline every other
`examples/paper_boat/` folder reads: B art, C boards, D voices, E performance, F post, G delivery.
[story.md](story.md) has the story, the characters and the screenplay.

## Clock

- 24 fps, 7200 frames (300 s), 1920×1080, stereo 48 kHz, 2000 samples per frame.
- One clock for the whole film. Frames are absolute and zero-based, from the first title frame.
- Every range is half-open: `[start, end)`. A frame's audio is samples `[frame·2000, (frame+1)·2000)`.
- The stage is the 960×540 cartoon canvas from `director/cartoon.md`, output at scale 2. Cartoon projects use
  `time_unit: "source_frame"`. A per-shot project should keep these absolute frames, not reset them to 0.

## Required fields (the minimal contract)

| Field | Type | Rule |
| --- | --- | --- |
| `film_id` | string | `"paper_boat"` |
| `fps`, `frames`, `sample_rate` | int | `24`, `7200`, `48000` |
| `shots` | `[{id, start, end, set, action}]` | Ordered, contiguous and non-overlapping. The first starts at 0 and the last ends at `frames` |
| `lines` | `[{id, speaker, start, end, text}]` | Ordered by `start`, no overlap. Each line falls inside one shot. `speaker` is a `cast` key |
| `cues` | `{name: frame}` | `0 ≤ frame < frames` |

IDs are lowercase snake_case and unique within their list. The cast IDs are `milo` and `juniper`. `set` is
`card`, `porch` or `pond`. A consumer reads only the fields it needs and ignores the rest. A field can be added
without breaking anyone. Renaming or removing a field, or changing an ID, breaks the contract: announce it first.

A line's `[start, end)` is the span its clip must fit in, the same as `dialogue.at/end` in `director/cartoon.md`.
D fits recorded takes inside it. When a take runs long, A moves the span. D does not stretch the take.

## Extra fields (optional to consumers)

| Field | Meaning |
| --- | --- |
| `title`, `status`, `width`, `height`, `channels`, `samples_per_frame` | Context. `samples_per_frame` is `sample_rate / fps` |
| `cast` | `{id: {ref, who}}`. Existing listener rigs, the rigs with face tables |
| `sets` | `{id: {ref, evening_ref?, need}}`. `ref` is `null` for the card. `porch.evening_ref` applies from `porch_evening` (5760) onward |
| `props` | `{id: {ref, need}}`. All new, for B |
| `contacts` | `[{id, frame, kind, prop?, from, to}]`. `kind: "prop"` is an ownership change, a Director `attachments` entry with `at: frame`. `kind: "touch"` is a physical contact with no prop, for E's acting |
| `titles`, `credits` | `[{id, start, end, text}]`. On-screen text ranges inside the `title` and `credits` shots |

Socket names follow the Director convention `instance.socket`. `milo.paw_l` and `juniper.paw_l` exist on the
rigs. `room.table_top`, `room.water` and `room.bank` are sockets on B's set layouts, with `room` as the set
instance. See `examples/paper_boat/art/manifest.json` (1.5B). `room.water` is a fixed point at `[450, 440]`. E
animates the boat's drift on its own carrier, and B owns the waterline.

## Asset needs

- **Sets** (from B, 1.5B): `porch` uses `sets/paper_porch@1` for the morning and `sets/paper_porch_evening@1` from
  `porch_evening` onward. `pond` uses `sets/paper_pond@1`.
- **Props:** `paper_boat`, `galleon`, `galleon_soggy`, `small_boat`, `small_boat_tipped`. See `props` in
  `story.json`. The soggy and tipped props replace their originals by swapping visibility on the cut or the cue.
- **Cast:** `cast/milo_listener@1`, `cast/juniper_listener@1`. Use the socket variant below for the rescue.

## Timeline checks

From the repository root, run `python3 -B -m unittest discover -s examples/paper_boat/story -p test_story.py`.
The tests compare the screenplay with the timeline, check ownership through both launches and limit
dialogue to 2.5 words per second for planning. Recorded takes still need individual timing checks.

## Staging and open checks

- Keep the cue ID `tail_grab` for existing timing references. At 3120 Juniper holds the paper boat
  in her left paw and catches Milo’s left paw with her right. Use B’s socket-compatible
  `cast/juniper_pb@1` for this shot. Check the free paw in the performance bake.
- Card artwork is independent of live prop ownership. Composite the painted water and boat for
  the title and the evening tabletop with both boats for credits. Cut to black at 7152.
- The small boat is offscreen until the evening gift reveal. Its starting owner applies only
  once it appears. Swap to the tipped drawing at `tip_over`. The refolding happens offscreen.
- `title_in` and `credits_in` mark shot starts. Use the text ranges for lettering.
- `galleon_soggy` has no contact before `galleon_retrieve`. Its initial owner is `room.water`, hidden until the swap.
- Credits use no personal names until voices and crew are confirmed.
