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
and leaves 31 fixed instructions unchanged. Snapping the original orchestra to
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

## Clock and bindings

- The file supplies the only duration, fps numerator and denominator, and integer sample rate. Frame count rounds up to include a partial frame. Audio length rounds to nearest, ties to even.
- Events use decimal strings in seconds. Optional bindings use absolute `times_seconds` or an event ID and signed `offsets_seconds`. Use one value for a point and two increasing values for a span or ramp. Spans are half-open. Ramp endpoints mark key times in chronological order. The source retains direction, values and easing parameters.
- All marked points must lie in [0, duration) and have valid sample indices. The report uses reduced integer pairs for exact seconds and fps. Frames start at zero and use floor of exact time × fps. For sound, round event time × rate and offset × rate separately to nearest even, then add. Frame position never determines audio placement.
- See the [ownership inventory](../docs/roadmaps/director/inventory.md) for source mappings and independent timings outside the fixture. This is an intended cue map. No shader, score, encoder or verifier reads it yet. The comparison covers instructions only. It cannot establish transform, pixel or audio equality. Fractional fps is supported for calculation only.
