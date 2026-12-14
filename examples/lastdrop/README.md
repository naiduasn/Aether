# The Last Drop · Cinema 0.4

[Watch the continuous move](proof/journey.mp4) · 60 seconds · 24 fps · 960 × 402 · silent H.264 · 6.1 MiB

[Hear the same opening with piano or horn](music.md) · [Leaf](proof/leaf.mp4) · [Stream](proof/stream.mp4)

[Hear the first splash](foley.md) · [Foley only](proof/foley-opening.mp4) · [Foley with Leaf](proof/foley-leaf-seed1.mp4)

[Remix the opening from four stems](foley.md#stems-for-the-editor) · [A: stems at unity](proof/studio-a.mp4) · [B: effects +6 dB](proof/studio-b.mp4)

[Score the climb to orbit two ways](conductor.md) · [Ascent](proof/conductor-ascent.mp4) · [Release](proof/conductor-release.mp4)

[Hear the whole minute](production.md) · [Film with sound](proof/production.mp4) · [Before and after the World join](proof/production-after.mp4)

![A bead slides off a leaf, rings spread, stones and trees give way to a winding valley, clouds clear and a blue planet fills the bead’s place.](proof/sequence.png)

The camera follows the bead until its centre reaches the water at 11 s. It pulls back past the same leaf,
travels upstream, climbs above the trees and clears the cloud bank. The opening
and closing circles align horizontally. The planet sits about ten pixels lower. Timing is illustrative. This clay animatic
uses one pinhole ray per pixel at the centre of each frame. Focus sets camera
distance and the scale of the local grid. There is no depth of field or motion blur.

## Climbing out of the river

[Compare the climb at 31–37 seconds](proof/climb.mp4). The top panel
tracks each bend. At valley speed this rocks the whole image sideways.
The lower panel follows the revised path. From 26 to 32 seconds a
quintic curve eases out the short bends while retaining the long valley
curve. The stream geometry stays fixed.

The CPU test projects the second difference of successive eye positions
onto camera right and scales by focal length divided by focus distance.
Over 32–44 seconds the peak fell from 2.099 to 0.104 pixels per frame
squared. This measures lateral camera acceleration at focus depth.
Objects closer to the camera can still move faster.

## Why change coordinates?

![Left, the world-float control shows only water. Right, a bright blue bead rests on a veined green leaf.](proof/comparison.png)

The [preview host](../../engine/aether.mm) sends float time to its shader.
The left panel applies that time precision and absolute float32 world positions
to **this** scene at frame zero. The right uses the same scene, lens and shading
with double time and local positions. This is a controlled reproduction of the
precision constraint, independent of the existing preview scenes.

At y = 6,371,000 m, adjacent float values are 0.5 m apart. The camera,
droplet centre and water plane all round to that height. Even double evaluation
followed by a direct float cast loses up to 68.15 mm of camera position during
the first eight seconds. The bead radius is 1.35 mm. Rebased eye error over
those frames peaks at 0.29 nanometres relative to the CPU result.

A fixed origin at the reference pole also works for this particular move.
The image above compares against the planet centre. A separate [CPU
test](remote.cpp) moves the camera 64 km along x from the pole and measures a
1.35 mm separation. With the pole as origin both float positions coincide.
With the camera grid the separation survives to within one nanometre.
This test covers coordinate packing only. The terrain, leaf and water shader
still evaluates positions relative to the pole.

[Camera math](../../engine/cinema.hpp) uses cubic Hermite curves with shared
tangents, interpolating focus in log space. [The shot](path.hpp) keys pitch
and yaw in radians, linear exposure gain, travel, slide and fall. The camera
stays level in roll. The target and eye are continuous even as the snapped
origin changes. Grid spacing is the largest power of two no greater than focus
in metres. The [host](render.mm) subtracts the origin in double before packing
the eye, source, water anchor and scenery. [Metal](world.metal) forms ray
offsets locally. The world translation stays on the CPU.

## Reproduce from the repository root

Use Apple Clang with C++17 and Python 3.12 or newer. The export and CPU tests
need neither Metal nor FFmpeg. Picture commands require macOS, Metal, FFmpeg
with libx264 and FFprobe. Use a fresh output directory per checkout.

```sh
make test
cd examples/lastdrop
out=$(mktemp -d)
python3 -S -m unittest -v
python3 -S run.py export "$out"
otool -L "$out/export"
/usr/bin/time -l python3 -S run.py render "$out"
/usr/bin/time -l python3 -S run.py render "$out"
/usr/bin/time -l python3 -S run.py preview "$out"
python3 -S run.py comparison "$out"
python3 -S check.py "$out" --boundaries
```

Open `journey.mp4` for the full move and `comparison.png` for the control.
The optional `preview.mp4` uses every fourth original shutter centre at 6 fps
for a quick framing pass. These commands stream RGBA8 directly into FFmpeg.
Repeated invocations replace outputs in the chosen directory.

## Motion handoff

[export.cpp](export.cpp) links only libc++ and libSystem here. [run.py](run.py)
writes `motion.json` and its SHA-256 sidecar. The digest covers the resolved
clock, all positions and lens values. It detects changes given a trusted pin.
It does not authenticate the producer or describe unrelated scene edits.

The standalone `aether.cinema.1` format follows [Director's interval and clock
conventions](../../director/README.md#what-the-path-evidence-proves) where applicable.
The named frame has its origin at planet centre, +x right, +y up and +z forward
at the reference pole. Positions are decimal metres. Each of camera, co-located
listener and moving source `drop` has 2,880 contiguous
`[start_seconds, end_seconds, from_xyz, to_xyz]` intervals. Times are reduced
integer pairs at 48 knots per second, including both endpoints. The odd knots
are the 1,440 shutter centres, each at audio sample 2000 × frame + 1000 on the
illustrative 48 kHz clock. The source stays at impact after 11 s.
`camera_knots` supplies forward vectors, focus and exposure on that same grid.
Keep positions in double precision until subtracting a local origin.
`projection` describes a centred, square-pixel 960 × 402 pinhole image with
a focal length of 1.05 picture widths (1,008 px). The principal point is
(480, 201) in pixels from the top left. Pixel centres start at (0.5, 0.5)
and row numbers increase downwards. Camera right is the
normalized cross product of world up and forward. Screen up is forward
cross right. The illustrative `drop.impact` marker is a rational time
of [11, 1] seconds, the start of frame 264 and sample 528,000. The checker
requires the bead centre to remain above the water at all earlier knots
and on the plane from this marker onward. The first exported knot with the
bead’s underside touching or below the plane is 518 of the 48 Hz grid
(10.792 s, frame 259, sample 518,000). The 11 s cue marks the centre
reaching the plane five frames later. Use it for the musical resolution.
Revisit first contact for Foley once the fall and rings share a physical model.
The current shader times the rings independently.
The listener follows the camera even at orbital speeds. A sound designer
will need a separate acoustic trajectory or time mapping for Doppler and delay.
Use the C++ evaluator for intermediate times.

Director's D0.3 fixture requires integer metres, decimal time strings and
project-specific crossing checks. D0.4 stamps those validated schedules.
This independent export needs a future fractional-position consumer and a
Director timing revision before synchronized use. The impact marker is provisional.

## Measurements and inspection

Apple M2, 16 GB, macOS 27.2.1 (26B131), Apple Clang 21.0.0, Python 3.12.9,
FFmpeg 9.0.2. Shared machine during parallel Radiance work. Simultaneous GPU
load was uncontrolled and unmeasured. Single runs, three encoder threads,
veryfast CRF 21. External wall times include startup through MP4 close.

| Work | Seconds | Maximum RSS reported by time |
| --- | ---: | ---: |
| CPU export including build, internal timer | 0.65 | unmeasured |
| Full 24 fps, fresh executable | 7.68 | 163 MiB |
| Full 24 fps, warm executable | 6.29 | 106 MiB |
| Sparse 6 fps preview, warm executable | 1.93 | 102 MiB |

Driver and shader caches may already be warm. RSS excludes any accounting
for aggregate simultaneous GPU and child memory. The warm full run averaged
4.37 ms per frame including encoding. No audio, denoising, EXR or production
lighting was timed. Both full copies hashed to
`682226fd35933ace48d857bd14497193681b1106402f8f59724a13fd3398e964`.

[check.py](check.py) reconstructs each expected Metal input from the export
and grid. The host records the exact struct passed to setBytes after each
successful dispatch, with the CPU origin and frame number. All 16 floats
matched after rounding at all 1,440 frames, including **60 origin changes**.
This compares host inputs, independent of subsequent shader arithmetic.
Changing the eye height in the trace at the first rebase failed at frame 104.

| Maximum difference from double export | Result |
| --- | ---: |
| Eye error / focus, all frames | 1.87e-8 |
| Eye error / focus, first frame on each new grid origin | 1.68e-8 |
| Source-to-eye vector error / focus | 2.83e-8 |
| Absolute eye error across the full move | 0.455 m at orbital scale |
| Unit direction vector difference | 4.02e-8 |
| Relative focus error | 5.89e-8 |
| Absolute exposure gain error | 5.93e-8 |
| Shader clock error after CPU evaluation | 1.28 µs |

With `--boundaries`, the checker also renders the same shutter instant
twice at each change, once on each grid. This isolates the effect of
changing coordinates from actual camera motion. Of 23,155,200 raw pixel
pairs on the M2, 1,362 differed and only three differed by more than one
8-bit RGB code value in any channel. The largest difference was 25.
The checker uses about 185 MB of temporary storage during this test.

The decoded copy has exact frame timestamps from 0 through 1439/24 s.
A horizontal blue-channel threshold above 200 at row 200 gives widths of
312 and 302 pixels, both centred at x = 479.5. Inspected adjacent decoded
triplets at every rebase and sampled frames around detachment, impact,
leaf re-entry, stones, canopy, valley, cloud entry and departure, weather
detail and limb reveal. The river stayed visible through the climb and the
planet edge contracted smoothly. No visible rebase snap in those samples.
Peak mean absolute frame-to-frame luma change was 14.26 code values at frame
1336 during the fast orbital pullback. At rebase frames it peaked at 13.98.
The checker flags changes above 20 as a review aid. It cannot certify motion
quality or rule out smaller localized defects.

The narrow stem and distant river edges can alias. The valley fades into
haze while painted weather detail replaces local terrain. The aerial texture
softens around 51–52 s. Cloud lobes are ellipsoids, the water is opaque,
and impact uses an animated radius and rings. The source eases to a stop
at contact. Accelerating fall and physical contact belong to the Motion phase. These choices test composition
and camera continuity ahead of later material, atmosphere and motion work.
