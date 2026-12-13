# Radiance · A second path to the leaf

[![A bead refracting a sunlit vein. Follow the link for the two-second focus pull.](proof/drop.jpg)](proof/focus.mp4)

[Focus pull](proof/focus.mp4) · [Matched motion, 0.15 above and Radiance below](proof/pair.mp4) · [Original experiment](../droplet/)

Watch the lower right of the bead. The old shadow darkens the underside almost uniformly. In the new shot the vein bends through a pool of light, with a bright spot at the contact line and a shadow beyond it. Blocking transmission removes the pool. The comparison keeps the original framing, lens radius, 24 fps clock, display curve and focus endpoints. The lighting, sampler, water paths and sample counts change together. Use the separate same-seed measurements below to isolate the lighting changes.

## Run from the repository root

Use an Apple silicon Mac with Metal 3.2, Apple Clang, Python 3.12 and FFmpeg with libx264. Use a **new** directory for a new scene. The first invocation copies the example, exports the Director timeline and bakes the lighting. The runner publishes the scene directory only once the timeline and bake are complete. Restart the same command if preparation stops early. Later invocations reuse that local snapshot, including any local edits. The engine files are read from the checkout each time. Each 48-frame EXR set occupies 2.67 GB. Allow 7 GB for the commands below.

```sh
make build/core
uv venv --python 3.12 build/rad-env
uv pip install --python build/rad-env/bin/python numpy==2.5.5
py=build/rad-env/bin/python
root=output/radiance
"$py" -m examples.radiance.run "$root" 1024
"$py" -m examples.radiance.proof "$root" --encode 1024
"$py" -m examples.radiance.run "$root" 256
export OIDN_LIBRARY=/absolute/path/to/libOpenImageDenoise.dylib
"$py" -m examples.radiance.proof "$root"
"$py" -m examples.radiance.proof "$root" --encode 256
"$py" -m examples.radiance.soak "$root" --frames 12
```

The unfiltered 1,024-spp movie needs no denoiser. The sweep and 256-spp viewing copy call the unchanged 0.15 Metal OIDN helper. Repeat a run after an interruption to verify each completed EXR and regenerate missing or corrupt frames. The wrapper removes the old receipt list before starting a run and publishes a complete list only after Core exits successfully. The encoder checks all 48 receipts and pixel hashes, grades in a temporary directory, decodes to count frames and checks cadence and transfer before publishing. An existing good movie survives a failed replacement. This viewing copy uses the same filmic curve and 1/2.2 power as 0.15, with Rec. 709 primaries and matrix and a gamma 2.2 transfer tag. The EXRs remain unclipped linear FLOAT.

For a single frame after preparation, or to change one segment in the local scene, call Core directly.

```sh
"$py" -m engine.core "$root/scene.json" "$root/clock/aether.json" "$root/timeline.json" \
  "$root/cache" 24 25 --width 1920 --height 804 --spp 64 --shutter 0
"$py" -m tests.core
"$py" -m tests.radiance
"$py" -m tests.radiance_proof
sh examples/droplet/build.sh
"$py" tests/droplet.py
make test
```

## Transport and recovery

[Core](../../engine/core.py) compiles [Radiance](../../engine/radiance.metal) when the scene specifies segments. Each exclusive end must advance, the final end must equal the frame count and each limit must be in 1–16. For example, `[{"end":12,"bounces":2},{"end":48,"bounces":4}]` changes the water budget at frame 12. The scene digest covers the whole schedule, so editing it invalidates the whole scene. A segment counts entry as the first interaction. The terminal leaf and environment are evaluated directly. RGB scenes keep the original shade function. The cache now identifies this integrated GPU by model, with OS build, binary and compiler settings in the key. It doesn't distinguish two machines of the same model.

The local lens takes an eye, forward and right vectors, aperture, focal distance and film scale. The camera is stationary and the focus cue eases from 6.46 to 8.20 over two seconds. Core samples frame centers with zero shutter. The old experiment used frame index divided by 47, so intermediate distances differ slightly. The thin lens uses Philox dimensions 4–5, the cosine hemisphere 6–7 and the uniform solid-angle sun 8–9. The procedural texture hash is separate.

The sky uses Rayleigh and Henyey–Greenstein phase functions in a single-scattering slab with an artistic fill and procedural grove. The enlarged warm disk has cosine radius .99885. Specular escape rays see the disk. The leaf samples the continuous sky without the disk, then estimates the disk once with a sphere visibility test. The point control collapses that cone to its axis with the same solid angle. The cosine control samples the disk with the sky direction and its cosine PDF instead. The rough leaf combines Lambert and Smith-masked GGX. Water splits exact unpolarized Fresnel branches at IOR 1.33 with chord absorption and total internal reflection.

[The static solve](bake.py) draws 4,194,304 packets (seed 42) over the projected sphere and sun cone. It refracts through the cap, deposits on the leaf under water or exits once and intersects the plane. Packet power includes Fresnel transmission and neutral absorption. Tent splats accumulate projected area per leaf area on a 256² grid with spacing 1/64, then the shader interpolates irradiance for the diffuse lobe. The grid integral was 2.5793 against π incident projected area and the peak was 13.74. The table took 1.363 s to build and write once and is hashed as a Core asset. It needs rebaking if the geometry, sun direction or angular size changes. It omits reflected photon branches, discards distant hits and smooths subcell peaks. Contact sky occlusion is approximate. The direct-light solve applies only to this static close-up.

The EXR order is B, G, N.X, N.Y, N.Z, R, albedo.B, albedo.G, albedo.R. Guides average signed local first-hit normals and material colors over lens samples, with white water and zero for the environment. They can disagree with transmitted texture. The opt-in Metal tests cover pass-size invariance, damaged guide recovery, segment boundaries, Fresnel and total internal reflection. A lossless Lambert surface sampled under uniform unit radiance gave maximum absolute RGB error 0 at 48 × 20 and 37 spp. The cosine PDF cancels the cosine-weighted BRDF in this test. It checks normalization only. OpenEXR C++ decoded all nine channels of frame 24 byte-for-byte using the [Core probe](../firstlight/#exr-choice). Both preview smoke tests and the five Windward hashes matched.

## Viewing check

Both checked-in H.264 files decode to 48 frames in 2.000 seconds. In the all-frame crops the upper-left glint narrows, stays present and broadens as focus passes it. The refracted vein sharpens into the concentrated patch while the foreground veins blur. The bright core clips to white in the viewing curve. The linear frame retains values above 33. Fine grain remains around the blurred foliage. The 256-spp RGB-filtered encode also kept the spot attached and the vein visible, with smoother foliage. In FFmpeg gray decode the glint crop (x 325–369, y 145–179) contained 41–140 pixels above 240 for raw 1,024 and 42–140 for filtered 256. RMS across consecutive decoded gray differences in that crop was 1.30 and 1.35 levels respectively, and .72 and .73 on the leaf (x 670–869, y 292–381). These include focus change and compression. This check cannot exclude subtle temporal noise.

To rebuild the comparison from the 1,024-spp clip, assume the untagged old H.264 uses the SD matrix used by its RGB conversion. The bottom image is already tagged Rec. 709.

```sh
ffmpeg -v error -xerror -i examples/droplet/proof/focus.mp4 -i "$root/focus-1024.mp4" \
  -filter_complex '[0:v]scale=in_color_matrix=bt601:out_color_matrix=bt709[old];[old][1:v]vstack=shortest=1' \
  -c:v libx264 -crf 16 -pix_fmt yuv420p -movflags +faststart \
  -x264-params colorprim=bt709:transfer=bt470m:colormatrix=bt709 "$root/pair.mp4"
ffprobe -v error -count_frames -show_streams "$root/pair.mp4"
```

## Frame 24 · linear light

Apple M2 Mac mini, 16 GB, macOS 26B131, Apple Clang 21.0.0, MSL 3.2 safe math, NumPy 2.5.5, Python 3.12.9. Metal OIDN RT HDR used the [same local library](../droplet/#matched-frame-24) with SHA-256 `2d86f1ebb45cf98afab34e7d0f5c768314f276f3f1b3f18936b0232592a296f9`. No guide prefilter. The independent reference averages three raw 1,024-spp draws (731, 941, 1237). Each candidate uses seed 15. These share the static photon map, so the experiment measures camera and shading noise conditional on that one map.

[Full measurements](proof/errors.csv) report RMSE across all linear RGB components. Glint and leaf use the 0.15 rectangles. The contact patch spans x 1060–1179, y 520–599. Filter seconds include packing, file I/O, a fresh process and readback after EXR decoding.

| spp and treatment | Frame | Glint | Leaf | Contact | Filter s |
|---|---:|---:|---:|---:|---:|
| 64 raw | .02159 | .24583 | .01046 | .02156 | — |
| 64 RGB | .01354 | .20629 | .00230 | .00975 | 1.44 |
| 64 guided | .01518 | .23256 | .00204 | .01131 | 2.61 |
| 256 raw | .01135 | .13153 | .00541 | .01109 | — |
| 256 RGB | .00878 | .13110 | .00194 | .00699 | 1.32 |
| 256 guided | .00884 | .13201 | .00179 | .00796 | 2.33 |
| 1,024 raw | .00621 | .07104 | .00300 | .00618 | — |
| 1,024 RGB | .00521 | .07266 | .00173 | .00491 | 1.33 |
| 1,024 guided | .00530 | .07414 | .00165 | .00598 | 2.38 |

The three reference draws have a glint RMS sample deviation of .06007. Independent equal-variance draws imply .03468 noise in their mean and .06936 expected RMSE for one additional draw against that mean. The observed .07104 is close. This estimate comes from only three seeds. The filter reduces error on the leaf, but at high spp the glint slightly worsens. Adding guides helps the leaf at every rate while increasing whole-frame error and cost.

![Same 256-spp contact line, transmitted sun disabled on the left and enabled on the right](proof/transmission.jpg)

At 256 spp, zeroing the flux map reduces contact mean RGB from .28132 to .03627. The distant leaf stays at .09722. This isolates transmitted light including concentration. Both variants pay for the lookup. The measured added work is the one-off bake. Explicit disk, point and cosine variants used .676, .618 and .595 GPU seconds respectively at frame 24 ([sweep log](proof/sweep.log), with explicit disk timing in the sequence). Leaf RMSE was .00541, .00813 and .10011. The cosine estimate produces rare bright samples up to 1.58 on that leaf versus .36 for explicit sampling. Mean leaf RGB was .09790 versus .09722. A separate white-plane cone test returned 1.75074 against the analytic 1.75, checking the disk normalization independently of the reference renderer.

## What survives the grade

The [display measurements](proof/display.csv) use the same frame, seeds, crops and filters as the linear sweep. Average the three reference images in linear light, then apply the viewing curve to the mean and to each candidate separately. The table reports RGB RMSE in 8-bit code values before scaling or H.264 compression.

| Treatment | Frame | Glint | Leaf | Contact |
| --- | ---: | ---: | ---: | ---: |
| 64 RGB | 1.76 | 2.28 | 1.76 | 2.33 |
| 256 RGB | 1.57 | 1.79 | 1.54 | 1.97 |
| 1,024 raw | 2.61 | 1.35 | 2.48 | 3.01 |
| 1,024 RGB | 1.45 | 1.17 | 1.43 | 1.76 |
| 1,024 guided | 1.44 | 1.18 | 1.37 | 1.78 |

The viewing curve clips the brightest glint values and makes small changes in dark areas more visible. Against filtered 64, raw 1,024 cuts glint error by 41% after grading and increases whole-frame error by 48%. At 1,024, RGB filtering slightly raises linear glint error but reduces graded glint error. Both filtered 1,024 treatments merit a moving test before choosing a final film setting. This single frame cannot tell us how stable the filters will be in motion.

## Measured cost

[48-frame timings](proof/times.csv) start with a fresh Core process per sequence and record intervals to each flushed receipt. They include Metal, host readback, EXR write, sync, verification and publication. GPU time sums command start-to-end intervals. It excludes gaps between passes and can include contention. Each pass is bounded to eight samples.

| 1920 × 804 | Core total s | Mean s | p95 s | Worst s | GPU total s |
|---|---:|---:|---:|---:|---:|
| 256 | 184.21 | 3.84 | 5.34 | 5.78 | 32.97 |
| 1,024 | 230.73 | 4.81 | 6.58 | 6.75 | 136.17 |

The 256 run overlapped CPU grading, I/O and encoding of the 1,024 copy for its first 26 frames. First and last 12-frame means were 4.79 and 2.53 s. The 1,024 run included brief regression checks and slow frames around 13–14 and 32–33. These wall times cannot isolate incremental sampling cost. The 64-spp Radiance single frame took 2.070 s to receipt (.174 GPU s). The raw 1,024 viewing pass took another 123.71 s for EXR verification, grade, encode and probe under contention. The 256 viewing pass including RGB denoising took 157.76 s and overlapped the final regression run. Summing each run’s separately timed stages gives 7.38 and 7.12 s/frame respectively for raw 1,024 and filtered 256, excluding the shared bake. These are observed stage costs under different loads.

[GPU-heavy repeat](proof/soak.csv) ran 12 consecutive 4,096-spp frames through Core with fresh temporary caches and no OIDN or concurrent render of ours. Summed process time was 176.37 s including startup, durable EXR and exit, excluding per-frame directory cleanup. Metal command intervals totaled 149.58 s (84.8%). First versus last four means were 14.24 versus 16.27 s wall and 12.13 versus 14.24 s GPU. Load averages are recorded alongside each frame. There were several slow command intervals on this shared M2. CPU and storage work continued, including a small crop export. This short run does not establish thermals, exclusive GPU occupancy or overnight throughput.

### Against the old shot

After building the original example, run `"$py" -m examples.radiance.baseline "$root"`. [The local rerun](proof/baseline.log) uses the same seed policy with the old shader and its own three references. The last three rows are reference sample deviation, raw error and filtered error for the frame, glint and leaf respectively. Old raw 64 took .595 s plus .738 s RGB filtering. Filtered RMSE was .00263 overall, .02705 at the glint and .00114 on the leaf. Reference glint deviation was .00712. The old renderer writes packed RGB without durable EXR or guides. Its filter reads that packed file directly.

**Choose raw 1,024 for this example.** Against the new 64-spp RGB treatment, it reduces linear glint error by 66% and preserves detail without a frame-local filter. RGB filtering at 256 is useful for iteration. The new shot meets the original 20 s/frame target on this machine. Both cost and absolute linear error exceed the old baseline. The enlarged HDR glint and transmitted pool change the signal, so the two scenes' errors against their respective references are not a pixel match or a perceptual ranking. Keep the cheaper original for its own workload.
