# Local scored preview

`python -m director.preview` is the supported local path from an editable project to a checked, scored MP4.
It runs one project at a time on a Mac with Metal, Apple Clang, Xcode's `metal` compiler and FFmpeg. Run it
from the repository root in the Resonance environment. See [connected shots](connected.md) for the project fields and [camera direction](camera.md) for optional framing and focus. Opt-in [cartoon shots](cartoon.md) use the same command with a cartoon Library and no Metal.

```sh
preview() { uv run --frozen --project resonance python -B -m director.preview "$@"; }
preview "$LIBRARY" project.json "$OUT" --lock    # only for a new or deliberately updated pin
preview "$LIBRARY" project.json "$OUT" --check --seeks  # omit --seeks on legacy projects
preview "$LIBRARY" project.json "$OUT" --instruments "$INS"
preview "$LIBRARY" revised.json "$LOOP" --instruments "$INS" --frames 144:216
preview "$LIBRARY" project.json "$OUT2" --instruments "$INS" --expect "$OUT/receipt.json"
```

`LIBRARY` is an installed Aether Library: preview loads its own `tools/aetherlib.py`, checks the package and
composes every project, legacy or connected, through `director.connected.prepare`. `INS` holds the Windward
instruments listed in `examples/windward/music/samples.json`; each sample is hashed before use. Only projects
with sampled music need it. Keep outputs outside the repository or under the ignored `output/`. Use a fresh folder for each export.
The command refuses to overwrite a previous receipt. The Library is trusted executable Python.

## Setup and locking

`--lock` composes against the installed package without the pin and writes its lock into the project's
`library` field, keeping every other field. Review the diff before committing it. Every other mode refuses
a project whose pin differs from the installed package, so a library change is always an explicit relock.
Projects that already carry a pin, including the starter fixtures, need no relock.

## What runs, in order

1. **Validate.** Duplicate JSON keys and `NaN` are refused. The package check, Director scheduling and
   composition must pass, and `engine/base.metal` must match the package's `base_metal_sha256`. A broken
   binding, cycle or stale pin exits 2 before anything is rendered. `--check` stops here.
2. **Compile.** The composed scene compiles against `base.metal`; `engine/preview.cpp` is built into
   `build/preview` once per source and flag digest.
3. **Score.** Resonance mixes effects, music and ambience on separate buses. The pre-master stems are
   written to `stems/` and must sum to the bus. The bus is mastered to `score.wav`; `range.wav` is the
   requested range cut from that full master. A Foley generator may finish early. Longer sounds
   are cropped to the scheduled end sample (exclusive) before applying the fades.
4. **Render and mux.** The engine pipes frames to FFmpeg: H.264 CRF 15, BT.709, AAC 320 kb/s.
5. **Decode and check.** Frame count, size and timestamps, and stereo audio at the project rate that
   correlates above 0.98 with `range.wav` in each channel. Failures exit 1.

## Outputs

`scene.metal`, `plan.json` (sound plan, resolved controls, lock) and `schedule.json` come from the compose.
`receipt.json` is written only after decode and any requested comparison pass. A failed check can leave
media and timings for diagnosis. The project hash covers the bytes read at startup, even if the file is
edited during export. The receipt records the library identity, engine head and build digest, settings, hashes of
the schedule, controls, plan and scene, the scheduled events inside the range with range-relative frame and
sample, stem and score PCM hashes, the MP4 hash and the decoded checks. It holds no timings or absolute
paths. Use the same `--seeks` setting for both runs because the probes are part of the schedule.
To test reproducibility, `--expect` fails on any differing key. `timing.json` holds the
phase times for cold and warm measurements: the first run includes the engine build.

## Limits

- One shot per run. By default only the engine binary persists for reuse. Add `--cache "$CACHE"` to share verified scores and source frames with [sequence exports](sequence.md#reusing-work-across-edits). The cached path stages an additional raw RGBA stream before encoding. Allow four bytes per pixel per requested frame for that temporary stream. Keep the cache separate from output directories.
- Dry mix. Connected sound instances can set pan.
- Each isolated mixer contribution records its scheduled start, PCM hash and first sample reaching
  −80 dBFS in either channel (null if absent). This threshold is a pre-master diagnostic. Check audible
  onset in the decoded mix separately, particularly under other music or ambience.
- Reproducing the MP4 hash assumes the same machine, engine build and FFmpeg version.
