# Directing a single connected shot

Add `camera` inside [connected](connected.md) in a copy of a pinned project.
This example follows a lantern, moves closer over two seconds, then turns
and pulls focus. Replace the instance names and measured radii with your own.

```json
{
  "aim": {"instance": "lantern"},
  "keys": [
    {"time_s": 0, "offset_m": [-0.5, 0.3, -3], "focal": 0.9,
     "frame": [-0.08, 0], "aperture_m": 0.012, "focus_m": 3.06},
    {"time_s": 2, "offset_m": [-0.4, 0.2, -2], "focus_m": 2.05},
    {"time_s": 4, "pan_rad": 0.08, "frame": [0, 0.02], "focus_m": 4}
  ],
  "subjects": [
    {"instance": "lantern", "radius_m": 0.12, "margin": 0.08, "min_px": 36},
    {"instance": "kite", "radius_m": 0.24, "offscreen": [[0, 1.5]]}
  ]
}
```

Use a shot at least four seconds long with one unlocked camera. Direction
replaces its entire ray setup, including any follow, sway, roll and lens
controls. The package still validates its original instance. Any camera
lock rejects this override, even a partial lock. Keep a locked take intact.
Removing `connected.camera` restores the original composition. Director never
edits the project, releases a lock, enlarges a subject or changes the score.

## Position, aim and focus

* Target a shape or geometry with a CPU pose and a live shader pose.
  `{"instance":"cart","anchor":"handle","offset":[0,0.05,0]}` follows a
  declared rigid point plus local right/up/forward metres. Defaults are
  origin and zero offset. Surface, indirect and procedural anchors cannot
  drive this camera. The installation must expose the same rigid anchor
  on CPU and in the extension manifest.
* For a stationary viewpoint, use `"aim":{"world_m":[1,0.5,2]}` and
  hold the offset constant. Key pan and tilt to follow a fast subject
  without inheriting its bounce. You can still focus on a moving target.
* Author 1–256 keys at increasing absolute seconds starting at zero,
  ending at or before shot end. Times must remain distinct in float32.
  Set the first `offset_m` in **world** metres from the current aim
  point to the camera. The subject carries the camera at every shutter
  time. Reduce offset length for a dolly. No follow filter or lookahead.
  Further keys inherit omitted values. Each segment uses cubic smoothstep
  with zero relative velocity at keys. The last value holds. Abrupt subject
  changes still carry through. Add a side key if the horizontal offset path
  comes within 0.1 mm of zero, where heading becomes undefined.
* Positive pan turns toward camera right, positive tilt looks up. Both
  default to zero radians. Pitch stops 0.001 rad short of vertical. The
  horizon remains level. `focal` defaults to 1 and must be at least 0.00001.
  Both focal and `frame` use image widths. With zero pan and tilt the aim
  projects to the centre plus `frame` (default [0,0], right/up positive).
  At 960 × 402, vertical 0.1 moves the subject up 96 pixels.
* For automatic focus put `"focus":{"instance":"kite"}` beside `aim` and
  remove every `focus_m`. This tracks axial depth along the optical axis.
  Alternatively key `focus_m` in metres (default 1). Focus must stay at
  least 1 mm ahead. It never steers the camera. A zero aperture (default)
  is a pinhole. With positive aperture radius in metres, rays start on
  a sampled disk and converge on the focal plane. Use at least two samples,
  preferably 16 or more to check blur. Low counts can show grain.
  Pixel, lens and shutter samples share the same sample budget.

## Checking a take

```sh
python -B -m director.preview "$LIBRARY" shot.json check-wide --check --seeks --samples 8
python -B -m director.preview "$LIBRARY" shot.json check-tall --check --seeks --samples 8 --aspect 16:9
```

Match the intended width, aspect, sample count and shutter. Director checks
the full shot even for a [preview loop](preview.md). Each sample uses
`(frame + 0.5 + ((sample + 0.5)/samples - 0.5) * shutter) / fps`
(default shutter 0.48). CPU calculations use doubles and actual even output
height. Allow float rounding at native boundaries. `--seeks` also replays
keys, action boundaries, start/middle/end frame samples and nearby times
in shuffled order and hashes the views.

Inspect `schedule.json` under `camera`, also included in a successful
receipt. Each subject needs one explicit positive bounding sphere radius
in metres about its target, including deformation and any local displacement.
Set margin per edge as a fraction of that dimension (default 0.05, below
0.5), minimum pixel diameter (default 12) and camera-wide `near_m`
(default 0.01). Minima include depth, diameter and fractional edge clearance
with frame and sample indices where measurable outside intentional intervals.

Ranges are zero-based, end exclusive. A single offending shutter sample
flags the frame. Several reasons can overlap. Intentional `offscreen`
intervals are ordered half-open pairs in seconds. Issues there remain
visible as info. Errors and warnings describe framing and allow export.
Invalid data, lock conflicts and unsupported scene layouts fail composition.

| Reason | Severity | Adjustment |
| --- | --- | --- |
| behind / near | error | Centre behind the eye or sphere reaching the advisory near plane. Back up or turn toward it. |
| outside / clipped | warning | Projected box misses or crosses the frame. Change pan, frame, focal or offset. |
| margin | warning | Move the subject farther from an edge or revise the safe area. |
| small | warning | Move closer or increase focal, then check the other subjects. |

The pinhole check uses the exact axis-aligned tangent bounds of a sphere
and the projected ellipse's minor diameter. A loose sphere can overstate
both cropping and size. It cannot measure occlusion, optical blur, visible
silhouette, contrast, water coverage or perceptual readability. Check decoded
frames at contacts, fast turns and focus changes before approving a take.

The adapter requires the generated shade entry point, live pose variables,
camera declaration and known glow call. It replaces that declaration,
uses the live focal length for glow and receiver pixel scale, and passes disk samples through a scene-local
shade macro. The shared sampling kernel and package sources stay unchanged.
Run the offline camera and connected tests and compile composed scenes
against the installed package after generator changes.

For a source-local trim use the original project and the package and result
from `preview.prepare`. Bind `sample = connected.pose_sampler(project, library,
pkg, result["schedule"]["world"])` with `library = preview.library(root)`.
For `c = result["schedule"]["camera"]`, call
`lens.evaluate(c["keys"], c["aim"], c["focus"], t, sample)` at absolute
source seconds. Compare origin, right, up, forward, focal, frame, focus_m
and aperture_m. Keep the same project bytes and package pin throughout.
