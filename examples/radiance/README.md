# Radiance · A second path to the leaf

[![A bead refracting a sunlit vein. Follow the link for the RGB-filtered focus pull.](proof/drop.jpg)](proof/focus-1024-rgb.mp4)

[0.15 above and Radiance below](proof/pair.mp4) · [Raw 1,024](proof/focus.mp4) · [RGB 1,024](proof/focus-1024-rgb.mp4) · [RGB 256](proof/focus-256.mp4) · [Guided 1,024](proof/focus-1024-guided.mp4)

Watch the lower right edge of the bead. In [0.15](../droplet/) the sphere can darken the leaf but cannot focus sunlight onto it. Here a vein bends through a pool of transmitted light with a bright contact edge and a darker patch beyond it. The camera can see the lit leaf through water. The two shots share framing, aperture, focus endpoints, cadence and grade. Lighting, transport, sampler, intermediate focus positions and sample counts change together.

![Same 256-spp contact line, transmitted sun disabled on the left and enabled on the right](proof/transmission.jpg)

This control changes only the flux table. At frame 24, seed 15, the contact mean rises from .029522 to .253926 while the distant leaf stays at .097217. Both pay for the lookup. The table adds a one-time 1.30 s bake to the fixed shot. A camera path ending on the submerged leaf crosses just one interface, so its radiance carries the entry factor 1/1.33². Paired entry and exit factors cancel. All evidence here uses that correction.

## Reproduce the proof

Use an Apple silicon Mac with Metal 3.2, Apple Clang, Python 3.12, NumPy and FFmpeg with libx264. Run from the repository root. Allow 20 GB on local storage for four 48-frame EXR sets, the old floats and temporary files. Use a fresh directory for measurements. The commands run serially.

```sh
make -B build/core
uv venv --python 3.12 build/rad-env
uv pip install --python build/rad-env/bin/python numpy==2.5.5
export PYTHON="$PWD/build/rad-env/bin/python"
export OIDN_LIBRARY=/absolute/path/to/libOpenImageDenoise.dylib
root=$(mktemp -d /Volumes/CodebaseSSD/radiance.XXXXXXXX)
export TMPDIR="$root"
for spp in 1024 256; do
  "$PYTHON" -m examples.radiance.run "$root/shot" "$spp" > "$root/run-$spp.log" 2>&1 || exit 1
done
sh examples/radiance/measure.sh "$root/shot"
caffeinate -i "$PYTHON" -m examples.radiance.soak "$root/shot" --seconds 1800 > "$root/shot/soak.csv"
"$PYTHON" -m examples.radiance.report "$root"
```

[Measurement order](measure.sh) includes the unchanged 0.15 benchmark, single-frame references, map experiments, four encodes, a stacked comparison and independent moving references. Outputs live under `$root/shot`. The old per-frame log is `old/times.csv` (checked in as `old-times.csv`). The raw 1,024 movie is published as `focus-1024.mp4` and checked in as `focus.mp4`. For that path alone, run only the 1,024 render followed by `"$PYTHON" -m examples.radiance.proof "$root/shot" --encode 1024`. It requires no OIDN. Add `--treatment rgb` or `--treatment guided` for separate filtered movies from those same EXRs.

[Preparation](run.py) publishes the local scene snapshot only after the timeline and bake succeed. Resume with the same command to verify completed frames and replace missing or corrupt ones. The snapshot retains its own scene and shader even across checkout edits. Start fresh to pick up example changes. The engine is read from the checkout on each run. Receipts publish only after a successful Core exit. The timings report requires all fresh frames. The encoder checks every pixel hash, grades to temporary storage and verifies the decoded movie before replacing an existing copy.

**Cache migration.** All 0.2 Core cache keys change, including RGB-only scenes. Channels, bounce limits and changed driver, host and kernel digests force a full first rerender. Existing files remain on disk. Budget space for both generations. The separate preview renderer and Windward hashes are unaffected.

```sh
"$PYTHON" -m tests.core
"$PYTHON" -m tests.radiance
"$PYTHON" -m tests.radiance_proof
sh examples/droplet/build.sh
"$PYTHON" tests/droplet.py
make test
```

## Transport and recovery

[Core](../../engine/core.py) compiles [Radiance](../../engine/radiance.metal) when the scene specifies segments. Each exclusive end must advance, the final end must equal the frame count and each limit must be in 1–16. For example, `[{"end":12,"bounces":2},{"end":48,"bounces":4}]` changes the water budget at frame 12. The scene digest covers the whole schedule, so editing it invalidates the whole scene. A segment counts entry as the first interaction. The terminal leaf and environment are evaluated directly. RGB scenes keep the original shade function. The cache now identifies this integrated GPU by model, with OS build, binary and compiler settings in the key. It doesn't distinguish two machines of the same model.

The local lens takes an eye, forward and right vectors, aperture, focal distance and film scale. The camera is stationary and the focus cue eases from 6.46 to 8.20 over two seconds. Core samples frame centers with zero shutter. The old experiment used frame index divided by 47, so intermediate distances differ slightly. The thin lens uses Philox dimensions 4–5, the cosine hemisphere 6–7 and the uniform solid-angle sun 8–9. The procedural texture hash is separate.

The sky uses Rayleigh and Henyey–Greenstein phase functions in a single-scattering slab with an artistic fill and procedural grove. The enlarged warm disk has cosine radius .99885. Specular escape rays see the disk. The leaf samples the continuous sky without the disk, then estimates the disk once with a sphere visibility test. The point control collapses that cone to its axis with the same solid angle. The cosine control samples the disk with the sky direction and its cosine PDF instead. The rough leaf combines Lambert and Smith-masked GGX. Water splits exact unpolarized Fresnel branches at IOR 1.33 with chord absorption and total internal reflection.

[The static solve](bake.py) draws 4,194,304 packets (seed 42) over the projected sphere and sun cone. It refracts through the cap, deposits on the leaf under water or exits once and intersects the plane. Packet power includes Fresnel transmission and neutral absorption. Tent splats accumulate projected area per leaf area on a 256² grid with spacing 1/64, then the shader interpolates irradiance for the diffuse lobe. The grid integral was 2.5793 against π incident projected area and the peak was 13.74. The table took 1.304 s to build and write once and is hashed as a Core asset. It needs rebaking if the geometry, sun direction or angular size changes. It omits reflected photon branches, discards distant hits and smooths subcell peaks. Contact sky occlusion is approximate. The direct-light solve applies only to this static close-up.

The EXR order is B, G, N.X, N.Y, N.Z, R, albedo.B, albedo.G, albedo.R. Guides average signed local first-hit normals and material colors over lens samples, with white water and zero for the environment. They can disagree with transmitted texture. The opt-in Metal tests cover pass-size invariance, damaged guide recovery, segment boundaries, Fresnel and total internal reflection. A lossless Lambert surface sampled under uniform unit radiance gave maximum absolute RGB error 0 at 48 × 20 and 37 spp. The cosine PDF cancels the cosine-weighted BRDF in this test. It checks normalization only. OpenEXR C++ decoded all nine channels of frame 24 byte-for-byte using the [Core probe](../firstlight/#exr-choice). Both preview smoke tests and the five Windward hashes matched.

### If the contact changes

[Map runs](proof/maps.csv) · [Receipt and GPU times](proof/maps.log) · [Rebuild code](maps.py)

With the same 256-spp camera samples, repeating seed 42 exactly reproduced the serialized grid values and contact pixels. Across seeds 42, 83 and 137 the integral ranged from 2.57932 to 2.57983 and the peak from 13.74 to 14.02. RMS sample deviation was .01412 on the grid, .00369 on the linear contact and .447 code values there after grading. The latter measures map noise shared by the camera references. A fixed map freezes that noise across the shot. Independent maps per frame could turn it into shimmer.

A separate static test raised the center from .45 to .50 in both the shader and bake, holding seed 42. Rebuilding and writing took 1.372 s, then 2.741 s to the 256-spp receipt including .683 GPU s. Contact mean reached .30206 and the crop moved by 28.64 graded levels RMS. This includes silhouette and optical changes. It measures one changed geometry, without conserving water volume.

For a moving contact, start with at most one 256² map of 4,194,304 packets per frame at shutter center, reusing packet coordinates across frames. Key it on geometry, sun, material, grid, code and seed. Reuse identical states and keep only the current and next maps resident. Reserve 1.5 s per changed frame for this solve based on four observed 1.34–1.42 s writes. Validate against higher packet counts and independently baked subframes at the fastest changes. If highlights jump or sweep during exposure, shorten the shot or revisit that bound before enabling motion blur. The current example has a single immutable map and zero shutter. Animated map binding, volume preservation, detachment and impact remain [0.7 Motion](../../docs/roadmaps/aether/README.md#07--motion) work.

## Frame 24

Apple M2 Mac mini, 16 GB, macOS 26B131, Apple Clang 21.0.0, MSL 3.2 safe math, NumPy 2.5.5, Python 3.12.9. Metal OIDN RT HDR used the [same local library](../droplet/#matched-frame-24) with SHA-256 `2d86f1ebb45cf98afab34e7d0f5c768314f276f3f1b3f18936b0232592a296f9`. No guide prefilter. Each scene has its own independent reference, the linear mean of three raw 1,024-spp draws (731, 941, 1237). Candidates use seed 15. Radiance draws share the same static map.

[Linear measurements](proof/errors.csv) · [Display measurements](proof/display.csv) · [0.15 rerun](proof/baseline.log) · [Sweep log](proof/sweep.log)

Each cell gives **linear RGB RMSE / graded RGB RMSE** in 8-bit code values, before scaling or compression. Apply the 0.15 filmic curve and 1/2.2 power to the linear mean and each candidate separately. Rectangles in half-open pixel coordinates are glint [650,740) × [290,360), leaf [1340,1740) × [585,765) and contact [1060,1180) × [520,600). Filter time includes packing, I/O, a fresh process and readback after EXR decode.

| spp and treatment | Frame | Glint | Leaf | Contact | Filter s |
|---|---:|---:|---:|---:|---:|
| 0.15 64 RGB | .00263 / .81 | .02705 / 1.24 | .00114 / .70 | .00045 / .69 | .76 |
| 64 raw | .02146 / 8.27 | .24583 / 4.55 | .01046 / 8.25 | .01894 / 8.14 | — |
| 64 RGB | .01349 / 1.73 | .20574 / 2.28 | .00231 / 1.76 | .00938 / 2.00 | 1.78 |
| 64 guided | .01514 / 1.65 | .23228 / 2.85 | .00204 / 1.56 | .01080 / 2.05 | 3.16 |
| 256 raw | .01128 / 4.50 | .13153 / 2.32 | .00541 / 4.40 | .00969 / 4.34 | — |
| 256 RGB | .00876 / 1.53 | .13109 / 1.79 | .00194 / 1.54 | .00654 / 1.67 | 1.61 |
| 256 guided | .00880 / 1.49 | .13173 / 1.85 | .00179 / 1.44 | .00740 / 1.69 | 2.64 |
| 1,024 raw | .00617 / 2.55 | .07104 / 1.35 | .00300 / 2.48 | .00541 / 2.46 | — |
| 1,024 RGB | .00518 / 1.42 | .07237 / 1.17 | .00173 / 1.43 | .00462 / 1.46 | 1.40 |
| 1,024 guided | .00529 / 1.40 | .07433 / 1.17 | .00165 / 1.37 | .00550 / 1.49 | 2.55 |

Glint RMS sample deviation is .06007 against .00712 in 0.15. Independent equal-variance draws imply .03468 noise in the Radiance mean and .06936 expected error for another raw draw against it. The observed .07104 is close. After grading, individual reference SDs are 1.11, 2.13 and 2.16 levels at glint, leaf and contact. Divide by √3 for approximate mean noise, with nonlinear clipping and rounding caveats. Small differences near this floor are weak evidence. The grade clips the glint core while linear values exceed 33. Filtering slightly worsens linear glint error at 1,024 but helps the graded result.

At 256 spp explicit disk, point and cosine sampling took .670, .618 and .593 GPU s. Leaf error was .00541, .00813 and .10011. Cosine sampling produced a leaf peak of 1.58 against .36 for explicit disk and mean .09790 against .09722. The point control changes the penumbra. All keep the transmitted map. A separate white-plane cone test returned 1.75074 against the analytic 1.75.

## Through the pull

[Native graded crops](proof/motion.csv) · [Decoded viewing copies](proof/decoded.csv) · [Method](motion.py)

At each focus position, average independent 1,024-spp seeds 731 and 941 in linear light and grade once. Subtract that frame from the candidate in signed RGB code values. Each cell gives **RMS residual / RMS change of residual** over 48 frames and 47 transitions. This removes the reference focus change but retains its noise. Half the difference of the two individually graded draws estimates noise in the mean to first order. It cannot detect shared bias. The reference uses two draws here and three in the still test.

| Treatment | Glint | Leaf | Contact |
|---|---:|---:|---:|
| Estimated reference noise | .96 / 1.34 | 1.51 / 2.13 | 1.53 / 2.16 |
| 256 RGB | 1.95 / 2.66 | 1.79 / 2.43 | 1.89 / 2.52 |
| 1,024 raw | 1.68 / 2.39 | 2.61 / 3.70 | 2.66 / 3.75 |
| 1,024 RGB | 1.51 / 2.12 | 1.67 / 2.30 | 1.72 / 2.36 |
| 1,024 guided | 1.51 / 2.11 | 1.62 / 2.24 | 1.75 / 2.36 |

RGB filtering at 1,024 cuts the worst glint transition from 3.42 to 2.90. Guides improve leaf stability slightly but cost another .79 s/frame in the viewing pass and raise contact error slightly. The glint is a harder case for 256 RGB. Its RMS residual change is 25% higher than 1,024 RGB.

Decoded gray differences include focus change, scaling and compression. Glint, leaf and contact RMS changes were .87/.71/.58 for 0.15, 1.31/.72/.84 for raw 1,024 and 1.30/.63/.78 for RGB 1,024. In RGB 1,024, 43–140 glint pixels and 71–89 contact pixels exceeded 240 throughout. The old contact had none. The stacked comparison uses the fresh 0.15 filtered floats and raw Radiance, both graded, scaled and encoded by the same routine before stacking. Every clip decodes to 48 frames at exact timestamps i/24 over 2 s with Rec. 709 primaries and matrix, gamma 2.2 transfer (bt470m) and yuv420p.

## Measured cost

[Core receipts](proof/times.csv) · [Viewing passes](proof/views.log) · [Old path](proof/baseline.log) · [Old timings](proof/old-times.csv)

All runs were sequential on the same shared M2. Core times run from a fresh invocation through the last receipt, including readback, durable EXR write, verification and publication. GPU time sums Metal command intervals, excluding gaps between eight-sample passes. Other load can affect both. The old benchmark reports elapsed render plus RGB filtering for packed files. Its host exposes no comparable GPU clock. The view column includes input read and verification where available, any Radiance filter, grade, 960 × 402 Lanczos conversion, H.264 encode and probe. Filter seconds in the last column are already included. Per-frame costs sum separately timed stages and exclude the shared bake and all research controls.

| 48 frames at 1920 × 804 | Render wall s | Core GPU s | View wall s | Combined s/frame | Filter wall s |
|---|---:|---:|---:|---:|---:|
| 0.15 64 RGB | 79.56 incl. filter | — | 36.47 | 2.42 | 43.75 |
| 256 RGB | 122.15 | 32.38 | 158.17 | 5.84 | 62.37 |
| 1,024 raw | 217.31 | 128.71 | 93.45 | 6.47 | — |
| 1,024 RGB | 217.31 | 128.71 | 184.09 | 8.36 | 82.53 |
| 1,024 guided | 217.31 | 128.71 | 221.93 | 9.15 | 128.03 |

Core mean/p95/worst were 2.54/2.88/3.42 s at 256 and 4.53/4.59/5.01 s at 1,024. Single-frame Radiance 64 took 2.77 s to receipt including .173 GPU s. The 0.15 64 single frame took .590 s plus .758 s for the filter. File paths and durability differ. Even the same RGB filter on 1,024 and 256 took different wall times, so the end-to-end spread includes I/O and load variability.

### Sustained GPU timing

![Core and GPU seconds by zero-based iteration](proof/soak.svg)

[All 141 frames](proof/soak.csv) ran uninterrupted at 4,096 spp with fresh temporary caches, no OIDN and no overlapping GPU work of ours. Core invocations totaled 1,802.12 s including startup, verified output and exit. The elapsed span to the final process exit was 1,802.27 s including inter-frame cleanup. Metal intervals totaled 1,510.41 s (83.8%). Each iteration renders scene frame i modulo 48.

| Seconds per frame | First 24 | Last 24 | Mean | p95 | Worst |
|---|---:|---:|---:|---:|---:|
| Core wall | 12.95 | 12.64 | 12.78 | 13.01 | 13.69 |
| Metal | 10.84 | 10.60 | 10.71 | 10.94 | 10.95 |

The slowest wall iterations were 1, 0 and 87 (scene frames 1, 0 and 39) at 13.69, 13.63 and 13.18 s. GPU time peaked at iteration 96, scene frame 0. Late throughput held up on this run. These intervals measure neither exclusive occupancy nor temperature. This stress test does not establish overnight throughput or include a filtered viewing pass.

## Sampling decision

For the fixed close-up with transmitted sunlight, use **[1,024 spp with RGB filtering](proof/focus-1024-rgb.mp4)** and retain the raw linear EXRs for grading. Use [256 spp with RGB filtering](proof/focus-256.mp4) for iteration. The 0.15 filtered 64-spp setting remains the reference for the simplified shadow.

**The original cost target was missed.** At 8.36 s/frame the new close-up costs 3.46× the 2.42 s/frame comparison. Its different lighting and reference noise prevent a claim of equal quality. Absolute linear errors are larger. This decision revises the [0.3 acceptance baseline](../../docs/roadmaps/aether/README.md#03--radiance) for the fixed shot because it shows the transmitted pool that 0.15 could not produce, while staying within the 20 s/frame allowance. The measured times include conversion to a viewing copy and exclude the shared 1.30 s bake.

Across 48 frames the glint narrows then widens, the lit patch stays attached and the vein sharpens as the foreground softens. Compared with 256 RGB, spending an additional 2.52 s/frame reduces the RMS change in graded glint residuals from 2.66 to 2.12 code values. Against raw 1,024, filtering cuts the corresponding contact error from 3.75 to 2.36. Adding guides costs another 0.79 s/frame and changes that last figure by less than 0.01. The clipped glint and frame-local filtering leave subtle flicker and detail loss possible.

The 30-minute stress run covers rendering with a fixed light map. The full film budget, moving caustics and exposure blur remain unverified. Revisit this choice for animated contact in 0.7.
