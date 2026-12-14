# Directing motion at exposure time

Add a `dynamics` map inside [connected](../connected.md). Keys are motion
instance IDs already in `tracks`. Select a whole track with an empty object,
or specify restitution for a track containing successive skips.

```json
"dynamics": {"carrier": {}, "stone": {"restitution": 0.8}}
```

Omit this map for the original world, shaders and receipts. Selected tracks
require an installed Library advertising `DIRECTOR_CURVES = 1`. Keep the
original pins. A missing capability fails before export. Only the resolved
world gets curves. The same contact ID still drives the surface effect and
any sound bound with `{"contact":"touch"}`. The existing Director clock
rounds once to the absolute cue sample. Removing a contact omits its effects
even if its named cue remains. A failed contact never moves a cue.

## What a curve means

Each bounded non-ride action receives `curve` with world positions `p0,p1`
in metres, endpoint velocities `v0,v1` in m/s and `lift_m`. Evaluate cubic
Hermite at clamped fractional time u, scaling tangents by duration. Add
`16 * lift_m * u² * (1-u)²` in Y. No frame integration or history is needed.
`position(action, seconds)` is the independent Director position reference.
The installed Library evaluates the same curve for CPU poses and Metal.
Use `connected.build_world(data, raw, schedule, width, library, pkg)` on
bound project data both for preparation and when comparing a reopened
world for a trim. A changed coefficient must invalidate the old world.

* **Settle and ride.** Match base velocity at departure and moving anchor
  velocity at arrival. Height controls midpoint lift with zero endpoint
  slope. A one-sided second-order derivative uses up to 0.1 ms spacing
  inside the adjacent interval. The ride follows the live local offset
  and axes. Release starts with that point's velocity.
* **Release and sink.** Velocity follows a quadratic Bézier with entry,
  authored `velocity_mps` and exit as its controls. Exit equals the goal,
  or zero for an explicit stop before shot end. The endpoint is the exact
  integral. Sink is an inelastic impact. It takes the authored horizontal
  drift and the faster downward speed of the goal or a quarter of impact.
* **Turn.** Explicit `speed_mps` is the exit speed. Otherwise cap inherited
  speed at chord length divided by duration. Launch from rest needs a speed.
  The next turn inherits the solved velocity. The final turn coasts.
  Use an intermediate waypoint for opposite headings, vertical turns
  or a projected control polygon that runs backwards.
* **Skip.** Start the track with a skip or immediately follow another
  skip. A turn or release cannot launch a dynamic skip. Use a single
  surface with zero Y offset. Launch and impact
  are impulses. The first arc uses the positive authored height above its
  chord. Rebounds carry horizontal velocity through the join. Omit
  restitution for authored heights. With restitution in (0, 1], subsequent
  lifts are computed from the previous downward speed times restitution
  times flight duration divided by four. Vertical speeds are relative to
  the linear change in water height between contacts. The required positive
  height field remains available when switching back to authored heights.

**Comparison note for Stones A.** Restitution 0.8 changes the second and
third rebound lifts above the chord from 0.22 and 0.10 m to about 0.357
and 0.234 m. The same events still land at 2.20, 2.75 and 3.20 s. This is
a physical change. To isolate the curve change, also run a legacy control
with those same solved lifts. With the original heights the dynamic
preflight detects overlap with the first ripple shortly after takeoff.

## Numerical limits

The turn tangent is a quadratic Bézier. Subdivision bounds speed and the
horizontal fraction over each interval, including the exit. Both must
clear twice the renderer's 1e-6 fallback threshold after allowing for
float arithmetic. The check runs on both authored and float32-rounded
coefficients and durations. The error allowance uses 32 float32 unit
roundoffs times the position and tangent scale to cover the Hermite
multiply-adds, including cancellation far from the origin. This engineering
margin can reject usable moves. Unresolved bounds after ten splits fail.
For a launch from exact rest, factor out fractional time and require a
safe limiting direction with full clearance by 0.1% of the action. Until
then the evaluator can hold the entry frame while its blend weight is
below 0.000003. A second stop or a stop at turn exit is unsafe.

Half-turn blends can also cancel an axis. Nine orientation probes span
49–51% of the action, where the smooth blend approaches equal weights.
They reject degenerate bases and rotations within about 2.3 degrees of
opposition. Outside that region the weight difference alone bounds the
smallest singular value above 0.029 for orthonormal frames. Very fast
orientation changes between probes can escape this check. Use waypoints
to break up a large turn. Values must be zero or normal float32 magnitudes
no greater than 2^56 to leave room for intermediate products. The rounded
duration must agree within 0.01%.

The point trajectory has a continuous polynomial clearance and progress
test against that reference plane. It rejects penetration, grazing and
overshoot even between frames. A second check probes the actual surface
including preceding rings at cosine-spaced times, with at least 16 intervals,
96 per second and 64 per metre of chord, capped by rejection above 4096.
A separate closing-speed check rejects near tangency at 10 micrometres/s
or below. A transient wave between probes can escape detection. This
does not model a mesh footprint, water drag after submersion, or arbitrary
body collisions. Intervals must retain distinct start, midpoint and end
at renderer precision. Invalid revisions fail before rendering.

## Offline checks

```sh
python -m unittest tests.test_dynamics tests.test_dynamics_contact tests.test_dynamics_exposure tests.test_dynamics_tangent tests.test_dynamics_joins tests.test_connected tests.test_preview
python -m director.preview "$LIBRARY" "$PROJECT" "$OUT" --check --seeks --samples 8 --shutter .48
```

Inspect the schedule's per-track drift, curve endpoints and sound samples.
For a directed trim, reopen the bound world with the moving subject as
both aim and focus. Seek before, after and back across landing at source
seconds. Require identical repeated lens evaluations. Change one stored
lift by 0.01 m and require the pose sampler to refuse that world.

## Matched M2 comparison after review and merge

Use a fresh output root, the same installed package and two pinned projects
differing only by the dynamics map. For each pair, run sequentially from
the repository root in the [preview environment](../preview.md).

```sh
take() {
  /usr/bin/time -p python -m director.preview "$LIBRARY" "$1" "$2" \
    --instruments "$INS" --width 960 --aspect 160:67 --samples 8 --shutter "$3" --seeks "${@:4}"
}
take "$ORIGINAL" "$OUT/control" .48
take "$CURVED" "$OUT/motion" .48
take "$CURVED" "$OUT/reopen" .48 --expect "$OUT/motion/receipt.json"
take "$CURVED" "$OUT/loop" .48 --frames "$RANGE"
take "$CURVED" "$OUT/closed" 0 --frames "$RANGE"
cmp "$OUT/control/score.wav" "$OUT/motion/score.wav"
cmp "$OUT/closed/range.wav" "$OUT/loop/range.wav"
for pass in control motion loop closed; do
  mkdir "$OUT/$pass/decoded"
  ffmpeg -v error -i "$OUT/$pass/"*.mp4 -fps_mode passthrough "$OUT/$pass/decoded/%06d.png"
done
```

Use Bash or zsh. Pick a matching range around each join. Match absolute
frame numbers by adding the loop start to the zero-based decoded index.
Check visible slip, takeoff, ring origins, turn and coast, and blur along
the projected path. Keep focus, aperture, lights, pixel jitter budget and
score fixed. Compare preview timing files, decoded frame timestamps,
audio correlations, stem and PCM hashes and first versus repeat wall time.
Lossy loop encodes can differ from full-film frames.

The existing renderer averages linear samples before finishing. Shutter is
a fraction of a frame, 0 to 1, default .48. One sample always sees frame
centre. `exposure.times(frame, fps, samples, shutter)` mirrors the absolute
float clock. `exposure.span` measures travel between those samples in world
metres. It makes no claim about decoded blur width or camera focus.
