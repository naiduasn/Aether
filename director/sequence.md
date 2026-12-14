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

Every placement keeps its own score and stems. Identical plans with the same duration and rate share one full score calculation per export when the score store is writable. Without `--cache`, the store is temporary. If the store cannot save a new score, each placement that needs it recomputes it. Only source spans intersecting the requested range need pictures. Allow four temporary bytes per source pixel per rendered frame including overlap, plus scores, stems and output. Keep `timing.json` separate from receipt comparisons. Inspect decoded frames around each boundary, both sound channels and real-time playback. For a camera-only recut compare per-frame hashes outside the changed interval and full PCM hashes. Compare a range with the corresponding uncompressed full-film slice before drawing conclusions from lossy encodes.

## Reusing work across edits

Pass the same `--cache` directory on successive exports, with fresh output folders. For example, after saving a new cut, rerun the range with the same cache. For a reproducibility check, keep the input fixed and add `--expect`.

```sh
sequence_preview "$LIBRARY" edit.json "$OUT/before" --instruments "$INS" --frames 192:264 --cache "$CACHE"
sequence_preview "$LIBRARY" recut.json "$OUT/after" --instruments "$INS" --frames 192:264 --cache "$CACHE"
sequence_preview "$LIBRARY" recut.json "$OUT/control" --instruments "$INS" --frames 192:264 --expect "$OUT/after/receipt.json"
```

The score key uses the ordered plan, source duration, rate, scoring code and runtime versions. Each sampled plan pins its manifest. Even on a hit the selected instrument WAVs must pass their pins. During scoring the sampler decodes the same bytes it verified. An entry carries the full precision mix, master WAV, stem WAVs, reference bus, onset and PCM evidence. Every reuse checks the metadata and file digests. Outputs are independent copies, using copy-on-write where available.

Pictures are raw RGBA before blending. The key covers the composed scene, renderer sources and binary, shaders, host, picture settings, fps and absolute source frame. A recut can reuse a frame at a new placement. A camera change invalidates that scene's pictures. A sound change can reuse pictures if the composed scene stays identical. Adjacent missing frames render together. The exporter still validates every source, compiles each distinct scene, assembles the edit, encodes, decodes and compares the requested receipt.

Use a dedicated, trusted local directory on the rendering machine. Keep inputs and the toolchain stable during export. The cache contains project media. Checksums detect accidental damage. Only use a cache you control. Entries publish by rename. Score readers hold a shared lock while validating and copying. Publishers take an exclusive lock on the score directory and recheck the entry before replacing damaged data. Scoring and staging run outside the lock. Unavailable or damaged entries cost a recomputation. No automatic eviction occurs. Budget four bytes per cached source pixel per frame plus full-length audio, in addition to export scratch. Remove the cache between runs to reclaim space.

Force-stopping an export can leave temporary raw frames and a renderer that runs briefly after the command exits. Wait for that renderer to exit before removing scratch files. Retry in a fresh output directory with the same cache.

Measure wall time through process exit. In `timing.json`, each shot's `score_cache` is `computed`, `shared` (computed earlier this run) or `cached`. `reused_frames` counts source frames, including both sides of an overlap. Compare an empty cache, a repeat, a recut and the same request without `--cache`. Keep the cache path and timings out of receipt comparisons.
