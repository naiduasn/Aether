# Director · Offline timeline and handoff

[D1.0 work in progress · Verify a lossless master](handoff.md) includes a reproducible
encoded example and a one-sample failure. [Check The Last Drop preview](encoded.md)
against the Integration picture, Resonance master and stems. Measure splash and
thunder independently and check both channels throughout the minute. Final-film
acceptance remains open.

## Connected shots

[Direct a moving contact](connected.md) and [export a scored preview](preview.md) with a trusted installed Library.

## D0.4 · Synchronize Windward schedules offline

A mix edit can now leave the entire picture schedule untouched. A sunrise
edit can reuse the reviewed camera, listener and tower evidence. The
[fixture consumer](sync.py) builds indices from exported JSON. No shader,
score, frame cache or audio stem runs here.

## Reproduce the comparison

Run from the repository root with Python 3.12 and the standard library.
Replace `python3.12` with `uv run --python 3.12.9 python` if needed.
Read the [four overlap and grid warnings](#d02--review-and-hand-off-a-sunrise-edit)
before opting into the two retimed examples with `--review`.

```sh
mkdir -p output
python3.12 -S -m director.demo output/d04 --review > output/director-results.json
diff -u director/results.json output/director-results.json
python3.12 -S -m unittest discover -s tests -p 'test_director*.py' -v
```

Use a new directory. The [comparison](demo.py) runs each row against the
previous row's schedules in `work/` and against an empty `<cut>-fresh/`.
It checks byte equality against the fresh build and unchanged inode, mtime
and content on every reuse. [Results](results.json) give each full revision,
input digest, action and output SHA-256. These are file sizes in bytes.

| Cut | Schedules written | Fresh | Incremental | Export |
| --- | --- | ---: | ---: | ---: |
| Baseline | All three | 52,233 | 52,233 | 79,552 |
| Mix attack starts at −0.30 instead of −0.32 relative to sunrise | Sound | 52,233 | 8,822 | 79,536 |
| Keep that mix and move sunrise from 21.40 to 21.90 | Picture and sound | 52,263 | 50,313 | 82,726 |
| Repeat with 21.9 | None | 52,263 | 0 | 82,726 |

The mix knot moves from sample 1,011,840 to 1,012,800. Inspect
`mix-fresh/resonance.schedule.json` at `schedule.by_sample["1012800"]`.
Compare `mix/aether.json` and `sunrise/aether.json` for daylight, and
the matching sound files for orchestra entry at samples 1,027,200 and
1,051,200. All passes remain fixed. Each cut still writes a complete
export and sync reads and hashes the export and existing schedules.
These counts exclude stdout, filesystem overhead and the extra control
build. They measure schedule writes only.

## Export and sync one edit

```sh
python3.12 -S -m director.motion director/windward.json director/paths.json director/contract.json \
  --delay-seconds 0.12503125 --export output/original > /dev/null
python3.12 -S -m director.sync output/original output/schedules
python3.12 -S -m director.motion director/windward.json director/paths.json director/contract.json \
  --delay-seconds 0.12503125 --set sunrise 21.90 --export output/edited > /dev/null
pin=bbfc9861dc4fd5035f069e6181e6aa76720d333928bddf401bd88ed7857e4f3d
python3.12 -S -m director.sync output/edited output/schedules --review --expected-revision "$pin" > output/sync.json
python3.12 -S -m director.sync output/edited output/schedules --review --expected-revision "$pin" --check
```

Sync refuses warnings even on a cache hit unless explicitly reviewed.
Every sync `--review` requires `--expected-revision SHA256` with a previously
recorded full revision. The comparison demo pins its two identical edits
internally. Sync and media verification regenerate warnings from the pinned
clock, cues and rules. Clearing warnings and updating the manifest fails
even when all three JSON files agree. This preserves existing revision IDs.
Without warnings or a pin the supplied cut is authoritative.
Sync checks all schedule destinations before replacing any file. `--check` writes nothing and exits 1 for schedule mismatches.
Normal sync replaces only missing, corrupt, swapped or stale schedules.
The JSON report on stdout names each file, expected digest, action and
reason. Invalid exports fail with status 2 before schedule writes.
Use a dedicated single-writer folder. Replacement is atomic per file.
After interruption rerun sync before consuming the set.

- [Revision](revision.py) hashes compact sorted UTF-8 JSON over the resolved project, clock, cues by ID, validation rules in authored order and optional motion, including delay. Exact times and fps use reduced integer pairs. Source basename, edit history, warning messages and raw file pins stay outside that identity.
- `input_sha256` selects resolved owner bindings, including event IDs and offsets. Unused Director events and validation metadata do not enter schedules. Picture uses exact time, fps, frame positions, camera, towers and flash. Sound uses exact time, sample positions and rate, listener, towers, flash and delay. The optional motion schedule holds the validated paths and pass evidence with their clock and timing stamp. Cue-only exports use two schedules.
- `by_frame` indexes binding ranges, while `by_sample` indexes playable points and unmuted ticks. Each schedule carries its inputs and a checksum covering its track, input digest and payload. Bump `input_version` if interpretation changes. Consumers still own all actual rendering and scoring decisions.
- The manifest protects the exact published files against accidental changes. Keep it with the original export. A new export can have different file hashes and the same revision. Checksums assume trusted local producers and storage. They cannot authenticate a rewritten manifest or a deliberately forged schedule.

## D0.3 · Check motion and markers offline

Run from the repository root with Python 3.12 and its standard library.
The [paths](paths.json) are **illustrative** until Aether 0.4 can export motion
on the CPU. No Metal, renderer, score or sample library runs here.

```sh
python3.12 -S -m director.motion director/windward.json director/paths.json director/contract.json \
  --delay-seconds 0.12503125 --export output/motion
python3.12 -S -m unittest discover -s tests -p 'test_director*.py' -v
```

With uv, replace `python3.12` with `uv run --python 3.12.9 python`.
Omit `--export` to validate and print the same report without writing files.
Use a new destination. Validation precedes publication. Errors go to stderr
with exit status 2 and empty stdout. Successful runs print JSON and send any
warnings to stderr. **Refuse a nonempty `warnings` list by default.** The
[example reader](../tests/test_director_export.py) requires `review=True` to
inspect such an export and still skips muted ticks.

Each worker JSON and the report carry the same optional `motion` object.
Check `motion_version == 1` and `illustrative == true`. A motion consumer
must require that object. The original timeline CLI and cue CSV remain
cue-only. For example, read these fields directly from `resonance.json`.

```json
{
  "lightning": {"seconds":[160001,32000],"frame":120,"cue_sample":240002},
  "delay_seconds":[4001,32000],
  "arrival_sample":246004
}
```

Lightning is a synthetic test marker in the [contract](contract.json).
Resonance would supply the acoustic delay separately. At 48 kHz the marker
and delay are 240001.5 and 6001.5 samples. Round each to nearest even and
add 240002 + 6002. Rounding the sum gives 246003 and loses one sample.
Rerun with `--delay-seconds 0` to get arrival 240002 at the identical flash.
Both times and playable samples must fit the project.

### Windward's real camera: profile windward.aether.1

D0.3 stays strict and illustrative. [windward_aether.py](windward_aether.py) is a second, opt-in validation profile. It checks the full-precision export of the film's own camera from [examples/windward/paths.py](../examples/windward/paths.py), in its own frame `windward.world.x-right.y-up.z-forward`, against an independently pinned [contract](windward_aether.json). The contract holds the hashes of the three shaders, `engine/cinema.hpp` and `paths.cpp`, tower IDs, sides, crossing samples, distances and right-axis offsets, but no hash of the export. Director checks the structure of every knot and compares geometry with independent measurements around the three crossings. Elsewhere it trusts Aether’s exporter and declared source hashes. A modified export can still contain detours or gradual rolls between passes. The score anchors, z-plane crossings and closest approaches stay three separate things.

- Each scored cue must still be D0.3's 8, 11 or 14 s on the project clock. A timeline re-stamped after moving one is refused; an unrelated sunrise retime keeps the handoff.
- Director finds each z-plane crossing with a cubic through the four surrounding knots and requires 384,375, 530,943 and 675,686. Aether's reported crossing must agree within 0.01 sample, and each crossing must clear its rounding boundary by more. Two-knot linear interpolation would miss by up to 0.18 sample, and on tower 3 it sits 0.01 sample from the other rounding.
- Distances at the crossings, 13.280, 13.928 and 13.475 m, and signed right-axis offsets, +12.390, −12.625 and +12.387 m, must match within 5 mm.
- It keeps the authored cues 384,000, 528,000 and 672,000 separate and reports the differences, 375, 2,943 and 3,686 samples.
- The closest knot must follow the crossing interval, be a local distance minimum and be nearer than the crossing. Aether reports `closest_sample`. Director bounds the time to within one knot (1,000 samples) of that minimum.
- It checks the right axis used for panning against world x.

It is specific to Windward. See [Hear the towers pass](../examples/windward/music/README.md#hear-the-towers-pass).

## What the path evidence proves

The [shader](../examples/windward/world.metal#L112-L125) selects towers
4, 9 and 12 with alternating signs and the [score](../examples/windward/music/score.py)
uses those same times and signs. The fixture models a straight pass in its
own frame. It does not reproduce the shader's track, camera or tower positions.

| motion.passes key | Seconds | Frame | Sample | Source x minus camera / listener x (m) | Side |
| --- | ---: | ---: | ---: | ---: | --- |
| pass.tower.1 | 8 | 192 | 384000 | +11 / +10 | right |
| pass.tower.2 | 11 | 264 | 528000 | −11 / −12 | left |
| pass.tower.3 | 14 | 336 | 672000 | +11 / +10 | right |

- Each path declares metres and the same named frame (+x right, +y up, +z forward). Rows are `[start_seconds, end_seconds, from_xyz, to_xyz]` with decimal strings and integer triples. Ordered intervals must tile [0, duration) on the camera grid. Adjacent endpoints must agree exactly in time and position. The final position closes coverage.
- Each source is stationary. Both observers advance strictly in z. Locate the unique supplied knot where observer z equals tower z. Check its exact time against the fixed timeline point and score reference, then derive side from the signed x difference for each observer. No interpolation, velocity checks, coordinate conversion or inference about motion between knots.
- The path header pins the resolved project, duration, fps, sample rate and the camera, glider and three tower bindings via [timeline_stamp](motion.py). These are the timing dependencies of the illustrative paths. Sunrise, mix, visibility and other sound cues can change independently. The independently reviewed contract pins the exact path file bytes, including whitespace. Check both stamps after structural validation so broken intervals get local diagnostics. To replace the fixture, regenerate the header from the resolved timeline, review the new evidence and update the contract with `shasum -a 256 director/paths.json`. These checks assume a trusted contract. They cannot detect unreported renderer changes or authenticate the producer.

Try two failures in a temporary directory. The first removes listener
coverage from 8 to 11. The second keeps coverage continuous but moves a
listener boundary off the camera grid. Both fail before any output appears.

```sh
python3.12 -S -m unittest -v \
  tests.test_director_motion.Motion.test_bad_paths_even_with_new_pin \
  tests.test_director_motion.Motion.test_mismatched_grid_and_malformed_knots
```

## D0.2 · Review and hand off a sunrise edit

Run from the repository root with uv and Python 3.12. The tool reads only the
[fixture](windward.json). It writes a table or JSON to stdout and can publish a handoff to a new directory. As of D0.3, both modes print warning lines to stderr. JSON also preserves the structured warnings. No media is generated.

```sh
uv run --python 3.12.9 python -S director/timeline.py director/windward.json
uv run --python 3.12.9 python -S director/timeline.py director/windward.json --set sunrise 21.90
uv run --python 3.12.9 python -S director/timeline.py director/windward.json --export output/before
uv run --python 3.12.9 python -S director/timeline.py director/windward.json --set sunrise 21.90 --export output/after
uv run --python 3.12.9 python -S -m unittest discover -s tests -p 'test_director*.py' -v
```

`--set` replaces one event time in memory. To keep the edit, change just
`"time_seconds": "21.40"` to `"time_seconds": "21.90"` in the fixture.
Both methods resolve the same instructions by ID.

| Instruction | Original seconds | Edited seconds | Frame before → after | Sample before → after |
| --- | --- | --- | --- | --- |
| Sunrise, orchestra entry | 21.40 | 21.90 | 513 → 525 | 1,027,200 → 1,051,200 |
| Sun direction | 17–27 | 17.50–27.50 | 408–648 → 420–660 | 816,000–1,296,000 → 840,000–1,320,000 |
| Main daylight | 19.90–22.85 | 20.40–23.35 | 477–548 → 489–560 | 955,200–1,096,800 → 979,200–1,120,800 |
| Rhythm grid | 21.375 | 21.875 | 513 → 525 | 1,026,000 → 1,050,000 |
| Glider climb and camera launch onset | 21 | 21 | 504 → 504 | 1,008,000 → 1,008,000 |
| First tower pass | 8 | 8 | 192 → 192 | 384,000 → 384,000 |

Both runs cover 864 frames and 1,728,000 sample positions per channel.
One edit moves 18 linked instructions (26 points including ramp and span ends)
and leaves 35 fixed instructions unchanged. Snapping the original orchestra to
the start of frame 513 would place it at sample 1,026,000, **1,200 samples early**.

The two reports include these fields of `cues["sound.grid"]`, followed by the full tick list in each file.

```json
[
  {"kind":"point","event":"sunrise","offsets_seconds":[[-1,40]],"points":[{"seconds":[171,8],"frame":513,"cue_sample":1026000}]},
  {"kind":"point","event":"sunrise","offsets_seconds":[[-1,40]],"points":[{"seconds":[175,8],"frame":525,"cue_sample":1050000}]}
]
```

**Review before scoring.** The 2.60 s bar now ends at 24.50 instead of 24,
overlapping the fixed next bar by 0.50 s. The 1.04 s melody note ends at
22.94 instead of 22.44, turning a 0.06 s gap into a 0.44 s overlap at 22.50.
The last two of 14 grid ticks now land after 24 (24.125 and 24.3125).
These are nominal timings before articulation, sample attacks, tails or mastering.
The tool neither shortens phrases nor shifts later notes to hide the conflict.

## Read the handoff

Open `report.json` for the complete cue map and warnings. The two worker files
`aether.json` and `resonance.json` each include Director events and just that
worker's bindings. All three carry the same project clock, edit and warnings,
including cross-track context. Check `export_version` (1) and `track` before use.
For example, the edited picture file includes these fields.

```json
{
  "export_version": 1, "track": "aether",
  "source_timeline": "windward.json", "source_version": 2,
  "edit": {"event": "sunrise", "original_seconds": [107,5], "replacement_seconds": [219,10]},
  "duration_seconds": [36,1], "fps": [24,1], "sample_rate_hz": 48000
}
```

The source is the input basename. Keep the source file with the handoff.
An unedited input has `edit: null`, even if someone previously changed the file
on disk. This records one CLI edit and does not establish file identity or history.
Use `--json` for the full report on stdout without a track selector.
`cues.csv` is a review sheet with one row per point and per generated tick.
The grid anchor and tick zero coincide. Schedule the ticks once, skipping muted
ones. Each tick uses the anchor's event and its total signed offset, rounded
separately. See the [standalone reader test](../tests/test_director_export.py).

`frame_range` is a zero-based half-open pair. A point gets its containing frame.
For an interval or ramp use floor(start × fps) through ceil(end × fps) exclusive,
covering every frame window intersecting the interval. For example, edited
daylight covers [489, 561) even though its last key is in frame 560.
At a frame boundary the next frame is excluded. The range describes the
transition only. Evaluate exact endpoints and mute membership using cue kind
and seconds. Grid ticks each carry their own frame and sample.

## Validate a change

Schema 2 requires an explicit `owner` on each binding and four arrays in
`checks`. Use empty arrays for unused checks. Schema 1 still supports the
original table and JSON inspection without neighbor checks or file export.

- `before` requires the left cue's last knot to precede the right cue's first in both seconds and samples. `joins` requires equality in both for a shared knot. Invalid order blocks publication.
- `phrases` warns if a span ends after its next entry. `grids` expands a start, count and step, checks every tick against the mute and warns at or beyond the next phrase boundary. Tick indices start at zero. These warnings allow review exports.
- Only declared relationships are checked. A missing rule cannot be inferred from names. The baseline has no warnings. The 21.90 edit has the four warnings above.

Try the following rejected edits. Both exit with status 2 before writing files.
An existing destination is also refused. Use a fresh directory for each cut.

```sh
uv run --python 3.12.9 python -S director/timeline.py director/windward.json --set sunrise 22.60 --export output/late
uv run --python 3.12.9 python -S director/timeline.py director/windward.json --set sunrise 20.80 --export output/early
```

At 22.60 the mix decay ends at 23.87 after the fixed 23.80 knot.
At 20.80 music recovery starts at 20.67 before 20.74, reverb at 20.75
before 20.92 and mix attack at 20.48 before 20.55. Grid ticks 0 and 1
at 20.775 and 20.9625 fall inside the open mute (20.34, 21).

## Clock and bindings

- The file supplies the only duration, fps numerator and denominator, and integer sample rate. Frame count rounds up to include a partial frame. Audio length rounds to nearest, ties to even.
- Events use decimal strings in seconds. Optional bindings use absolute `times_seconds` or an event ID and signed `offsets_seconds`. Use one value for a point and two increasing values for a span or ramp. A `span` includes its start and excludes its end. An `open_span` excludes both endpoints, so the score's grid mute leaves 20.34 and 21 unmuted. Ramp endpoints mark key times in chronological order. The source retains direction, values and easing parameters.
- Events, point cues and starts must lie in [0, duration) and have valid sample indices. Only the second endpoint of a ramp or interval may equal duration. At that boundary the table says `(exclusive end)` and JSON uses `frame_end_exclusive` and `sample_end_exclusive` in place of playable indices. These are the project counts even for a partial last frame or a separately rounded offset. For example, the camera ending (29–36) and full reverb envelope (0–36) close at 864 and 1,728,000. Their final playable indices are 863 and 1,727,999.
- For positions before the end, rounded sample indices must also be in range. The report uses reduced integer pairs for exact seconds and fps. Frames start at zero and use floor of exact time × fps. For sound, round event time × rate and offset × rate separately to nearest even, then add. Frame position never determines audio placement.
- See the [ownership inventory](../docs/roadmaps/director/inventory.md) for source mappings and independent timings outside the fixture. This is an intended cue map. No shader, score, encoder or verifier reads it yet. The comparison covers instructions only. It cannot establish transform, pixel or audio equality. Fractional fps is supported for calculation and export only. At 24000/1001 fps, 60.06 s covers 1,440 frames and 2,882,880 samples at 48 kHz.
