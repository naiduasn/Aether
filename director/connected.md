# Directing a connected shot

The [local preview command](preview.md) accepts a pinned project from a trusted
installed Library. Omit `connected` for the original composer and unchanged
locks. Adding it requires a world-aware Library. A project contains data only.
The small [adapter tests](../tests/test_connected.py) run without packages,
instruments or Metal. They exercise the contract with synthetic components,
not the physical motion or appearance of a finished shot.

See [subject dynamics](dynamics/README.md) for opt-in moving-anchor
velocity, skip restitution, turn safety and shutter-time checks.

## First interaction

Start with a motion instance named `seed` and a moving shape named `boat`
whose Library component provides a deck anchor. This fragment uses metres,
seconds, +Y up and the boat's local right, up and forward axes.

```json
{
  "duration_s": 12, "fps": 24, "sample_rate": 48000,
  "cues": {"gust": 3},
  "connected": {
    "events": {
      "lift": {"after": "gust", "offset_s": 0.5},
      "land": {"after": "lift", "offset_s": 3.5}
    },
    "tracks": {
      "seed": [
        {"kind": "settle", "start": "lift", "end": "land", "height_m": 1,
         "target": {"instance": "boat", "anchor": "deck", "offset": [0, 0, 0]}},
        {"kind": "ride"}
      ]
    }
  }
}
```

Bind the wind and rustle seconds controls to `{"cue":"gust"}`, the rustle end
to `{"cue":"lift","offset_s":0.2}` and the phrase start to `{"contact":"land"}`.
A contact start also accepts an optional numeric `offset_s`. A missing contact
omits the sound and records its instance, component and reason in `omitted`.
Change just the gust from 3 to 4. Landing moves from frame 168, sample 336000
to frame 192, sample 384000. The deck is queried at the new time. The ride
lasts four seconds in the revision. A plant wind control may point to the
same field with `{"wind":"breeze"}`.

A track belongs to one motion instance. Before its first start the base
motion runs. Subsequent starts inherit the preceding end. An omitted final
end uses the duration. Explicit event times must be inside the shot.
Actions refer to named targets, never a copied trajectory.

* Follow a settle with a ride. To detach, end the ride at a cue and add a
  release with world `velocity_mps`. It carries the entry frame and coasts.
* For skips use successive `skip` actions with positive `height_m`, a surface
  target (anchor `surface`, world X and Z in the offset) and unique end events.
  Finish with `sink` and downward `velocity_mps`. Attach the Library ring
  effect to the surface. Bind each tap's start to its contact. Delete the
  third skip while keeping its cue and tap definition. The sink starts at the
  second touch, and the absent contact omits both its ring and tap.
* For a fork, use a common approach turn followed by a turn to a group
  `center`. Set positive `speed_mps` when starting from rest. A turn coasts
  after its end. Define top-level `"choices":{"side":"left"}`. Use
  `{"choice":"side","values":{"left":A,"right":B}}` with complete target
  objects for A and B. The same selector can switch emitter controls and
  `connected.pans` values keyed by sound instance (−1 left to +1 right).
* `connected.locks` maps instance ids to required resolved control values,
  e.g. `{"camera":{"zoom":2}}` for a camera exposing zoom. A locked instance
  cannot also own an action track. Lock the motion driving a shape to protect
  its trajectory. Optional `max_distance_m` bounds straight-line displacement
  between entry and the scheduled destination. It does not constrain arc length.

## Contract v1

`director.connected.prepare(project, library, pkg, width)` works on a copy.
Director validates identifiers, dependencies including attachment slots,
event chains, action order, locks and contact endpoints. Clock positions
use rational sums of decimal seconds and round absolute sample times once.
Director checks the Library's resolved sound plan including phrase spacing,
note lengths and clipped intervals. Disagreements fail before export.

Director passes `world` by keyword to the installed module's `resolve` and
`compose`, preserving the positional `pinned` argument of compose. Its fields
are `version: 1`, pixel `width`, topological `order` of all instance ids,
absolute `cues`, motion `tracks` with numeric `start_s` and `end_s`, and
`contacts` keyed by event with `subject`, `target` and `time_s`. Library returns
active instances from resolve and echoes world, contact events and omissions
alongside the original compose result. Library owns CPU and Metal primitives,
anchor and surface queries, projection, wind and ring response. The CPU call
`sample_pose(project, pkg, world, instance, anchor="origin", offset=(0,0,0), t=seconds)`
returns `pos, right, up, fwd` as three-element arrays.

## Proof sequence

Freeze engine and package, then work offline. Use distinct output directories.
Run `--check --seeks` before each original and revision. Inspect schedule.json
for exact boundaries, omissions and repeatable CPU samples at joins, ±1 ms
where available and interval midpoints. Ride and release checks allow 0.1 mm
position error and 0.0001 axis error. Test a missing target, cycle, impossible
distance and mismatched lock. Each must fail without writing the take.
Restore the exact project bytes, reopen and compare schedules and plans.

After review and merge, run the [preview commands](preview.md) sequentially.
Check all original and revised clips at normal speed and decoded frame by
frame around joins. Record first visible pixels separately from scheduled
frames. Check cropping, deck drift, contact and ring positions, turn direction,
both audio channels, isolated contribution onsets and final silence. Compare
unchanged control values and pre-master PCM hashes, including the unchanged
prefix of edited stems. Retain the original starter and earlier extension
projects with their matching installations as controls. Reopen and repeat
with `--expect`. Record setup separately, then cold and warm wall time through
verification at 960 × 402, 24 fps and 48 kHz. Targets are under 60 s for first
playback and under 10 s for a revised 72-frame loop. These are acceptance
checks still to run, not performance claims.
