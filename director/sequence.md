# Editing a scored sequence

From the same environment as [single-shot preview](preview.md), put an edit file beside its pinned projects. Array order is playback order. Each occurrence gets a unique id, even when it reuses a project. Project paths must resolve inside the edit directory. Use fresh output directories.

```json
{
  "sequence": 1,
  "clips": [
    {"id":"wide", "project":"wide.json", "first":0, "end":144},
    {"id":"detail", "project":"detail.json", "first":144, "end":240,
     "transition":{"kind":"cut", "frames":0, "audio":"incoming"},
     "continuity":{"camera":"reset", "subjects":{"boat":"pose"}}},
    {"id":"return", "project":"wide.json", "first":216, "end":288,
     "transition":{"kind":"dissolve", "frames":24, "audio":"crossfade"},
     "continuity":{"camera":"reset", "subjects":{"boat":"identity"}}}
  ]
}
```

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
sequence_preview() { uv run --frozen --project resonance python -B -m director.sequence "$@"; }
sequence_preview "$LIBRARY" edit.json "$OUT/check" --check
sequence_preview "$LIBRARY" edit.json "$OUT/full" --instruments "$INS"
sequence_preview "$LIBRARY" edit.json "$OUT/loop" --instruments "$INS" --frames 192:264
sequence_preview "$LIBRARY" edit.json "$OUT/reopen" --instruments "$INS" --expect "$OUT/full/receipt.json"
```

Use the shot command to lock or intentionally relock individual sources. The sequence never edits them. Check mode validates projects, pins, edit decisions and continuity and writes only `sequence.json`. It needs an installed Library. Sample files are verified by the scored path before any picture render. Omit instruments for projects without sampled music. Width, aspect, samples and shutter are common preview settings. The adapter forwards the latter three to camera-aware preflight when supported.

## Clocks and ownership

- Trims and global `--frames` are half-open integer frames. All projects share integer fps and sample rate with whole samples per frame. Each has whole frames. There is no time stretch or resampling.
- For a clip beginning at global frame G with trim F, source frame S maps to G + S − F. The same offset in samples maps absolute scheduled cues, including subframe offsets. The containing frame and nearest audio sample are trimmed independently. If a cue falls just before a cut and its sample rounds up to the cut, the outgoing clip reports `sample: null` and the incoming continuation reports `frame: null`. Cue names are scoped by clip. Both sides can report a cue during a dissolve. These records do not trigger playback. See the source schedule for contact bindings and omissions.
- A cut switches picture and stereo at the same boundary. A dissolve starts N frames before the preceding stop. N must be at least two and shorter than both trims. Three simultaneous clips are rejected. The incoming display RGBA weight is i/(N−1) over the overlap. This is a display-space dissolve.
- Audio uses one full mastered stereo bus per occurrence. Trimming after mastering preserves existing tails and avoids replaying cue events. The dissolve owner is `incoming` for the entire overlap, `outgoing` for the entire overlap, or `crossfade` for complementary linear weights from 0 to 1 over the overlap's samples. Aligned identical samples remain unchanged. A hard switch can click between unrelated scores.
- `director.sequence_clock.seek(report["edit"], frame)` returns source ids, absolute source frames and weights without stepping simulation. Range exports keep these source times, shutter and overlap weights. They cut audio from the same full mix.

## Boundary evidence

Continuity is checked at the outgoing exclusive end and incoming first instant for a cut, or at the start of the overlap for a dissolve. Shared ids refer to shapes or geometry. Unlisted shared visuals are reported without a claim.

- `identity` checks component, resolved controls, attachments and direct material. `pose` additionally compares CPU world position within 0.1 mm and basis vectors within 0.0001. It needs a connected, sampleable subject. `reset` allows an intentional break or appearance on just one side.
- Camera `reset` permits reframing. For `match`, the baseline rig requires matching resolved inputs, target pose, held anchor when used, and equal local times for sway. On installations with directed cameras the adapter evaluates each prepared lens with its own live pose sampler. Tolerances are 0.1 mm for origin and focus distance and 0.000001 for basis, focal, frame and aperture. Switching rig types needs a reset.
- These are boundary checks. They cannot guarantee velocity, visibility, framing quality or agreement throughout a dissolve. For integration, split a curved action with directed aim and focus on that subject at an interior frame. Require pose and camera match. Then change only the incoming curve, relax the subject to identity and confirm that the changed view fails. Separately verify that reopening the edited project with the old world fails.

## Evidence and cost

The plan hashes authored bytes, library locks, composition, schedule and controls separately from placement. A reused shot retains its identity when trims change. Each numbered directory follows clip order and contains composition, stems and full score. The receipt binds the plan to those source identities, audio hashes, rendered source intervals, engine, encoder, assembled frame hashes in `frames.json`, range PCM and decoded MP4 checks. `--expect` compares the plan before export and the entire receipt after decode. A failed export can leave diagnostics without an accepted receipt.

Each run scores every occurrence again and renders only intersecting source spans sequentially. Allow four temporary bytes per source pixel per rendered frame including overlap, plus scores, stems and output. Keep `timing.json` separate from receipt comparisons. Inspect decoded frames around each boundary, both sound channels and real-time playback. For a camera-only recut compare per-frame hashes outside the changed interval and full PCM hashes. Compare a range with the corresponding uncompressed full-film slice before drawing conclusions from lossy encodes.
