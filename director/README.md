# Director D0.1 · Review a sunrise edit

Run from the repository root with uv and Python 3.12. The tool reads only the
[fixture](windward.json). It writes a table or JSON to stdout. No media is generated.

```sh
uv run --python 3.12.9 python -S director/timeline.py director/windward.json
uv run --python 3.12.9 python -S director/timeline.py director/windward.json --set sunrise 21.90
uv run --python 3.12.9 python -S director/timeline.py director/windward.json --json > before.json
uv run --python 3.12.9 python -S director/timeline.py director/windward.json --set sunrise 21.90 --json > after.json
uv run --python 3.12.9 python -S -m unittest discover -s tests -p test_director.py -v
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
and leaves 33 fixed instructions unchanged. Snapping the original orchestra to
the start of frame 513 would place it at sample 1,026,000, **1,200 samples early**.

The two JSON reports contain these respective `cues["sound.grid"]` objects.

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

### Limits of other edits

The CLI checks project bounds and the order of each individual pair. It does
not check neighboring instructions or generate overlap warnings. The overlap
figures above come from reviewing the 21.90 edit. Two other edits resolve
successfully but would need further work before scoring.

- At `--set sunrise 22.60`, the last linked mix knot lands at 23.87, after the fixed 23.80 knot.
- At `--set sunrise 20.80`, the music recovery starts at 20.67 before the fixed 20.74 knot, reverb recovery at 20.75 precedes 20.92, and mix attack at 20.48 precedes 20.55. The grid starts at 20.775 inside the fixed mute.

Keep the input and command with each report. D0.1 reports resolved times only.
[Versioned exports, edit provenance and neighbor checks](../docs/roadmaps/director/README.md#d02--validation-and-exports)
are planned for D0.2.

## Clock and bindings

- The file supplies the only duration, fps numerator and denominator, and integer sample rate. Frame count rounds up to include a partial frame. Audio length rounds to nearest, ties to even.
- Events use decimal strings in seconds. Optional bindings use absolute `times_seconds` or an event ID and signed `offsets_seconds`. Use one value for a point and two increasing values for a span or ramp. A `span` includes its start and excludes its end. An `open_span` excludes both endpoints, so the score's grid mute leaves 20.34 and 21 unmuted. Ramp endpoints mark key times in chronological order. The source retains direction, values and easing parameters.
- Events, point cues and starts must lie in [0, duration) and have valid sample indices. Only the second endpoint of a ramp or interval may equal duration. At that boundary the table says `(exclusive end)` and JSON uses `frame_end_exclusive` and `sample_end_exclusive` in place of playable indices. These are the project counts even for a partial last frame or a separately rounded offset. For example, the camera ending (29–36) and full reverb envelope (0–36) close at 864 and 1,728,000. Their final playable indices are 863 and 1,727,999.
- For positions before the end, rounded sample indices must also be in range. The report uses reduced integer pairs for exact seconds and fps. Frames start at zero and use floor of exact time × fps. For sound, round event time × rate and offset × rate separately to nearest even, then add. Frame position never determines audio placement.
- See the [ownership inventory](../docs/roadmaps/director/inventory.md) for source mappings and independent timings outside the fixture. This is an intended cue map. No shader, score, encoder or verifier reads it yet. The comparison covers instructions only. It cannot establish transform, pixel or audio equality. Fractional fps is supported for calculation only.
