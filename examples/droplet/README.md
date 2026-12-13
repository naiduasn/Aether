# The Last Drop · Aether 0.15

[![A sunlit water bead bending a leaf vein](proof/drop.jpg)](proof/focus.mp4)

[Watch the two-second focus pull](proof/focus.mp4) · [Roadmap and Windward reference hashes](../../docs/roadmaps/aether/README.md#windward-reference-frames)

**Proceed to Core.** The tested baseline for this caustic-free close-up is 64 spp at 1920 × 804, RGB-only Metal OIDN, up to four water interactions and eight samples per command buffer. At frame 24, denoising cut linear RGB RMSE by 62% for 0.327 s extra. Doubling from 32 to 64 spp cost another 0.048 s end to end and reduced filtered highlight error by 28%. The 20 s target also accommodates a raw 1,024-spp frame in this experiment. Keep the unfiltered floats for grading decisions.

Between 64 and 1,024 spp the marginal render cost was about 1.6 ms per additional sample per pixel across the whole frame. Use 64 spp as the comparison point in 0.3. Retest 256 spp with filtering and 1,024 spp without it on the full focus pull before selecting the production setting.

## Reproduce

From the repository root on Apple silicon with the Xcode command line tools, run the following for an unfiltered frame and the short regression suite. Orbit and Windward still use their original host, sampler and finish pass. The default smoke test does no droplet work.

```sh
sh examples/droplet/build.sh
build/droplet 1920 24 64 8 15 > build/drop.rgbf
python3 tests/droplet.py
make test
```

Arguments are width (160–1920), frame (0–47), spp (1–1024), pass size (1–8), unsigned 32-bit seed and optional guides (0 or 1). Height rounds to the nearest even pixel at 1920:804. Output is headerless, top row first, little-endian float32 RGB in linear Rec. 709 primaries. Guides append two same-sized RGB planes for mean first-hit albedo and mean signed leaf-space normal.

The benchmark needs Python 3 and a local OIDN 2 shared library with its CPU and Metal devices. Point `OIDN_LIBRARY` to its absolute dylib path. No library or model weights are bundled. The report uses NumPy and FFmpeg with libx264. Use fresh output directories and allow about 2.5 GB for the sweep, eight seeds and clip. The soak repeatedly writes and unlinks two 18.52 MB files per frame.

```sh
export OIDN_LIBRARY=/path/to/libOpenImageDenoise.dylib
python3 examples/droplet/bench.py sweep output/sweep
python3 examples/droplet/bench.py seeds output/seeds
python3 examples/droplet/bench.py focus output/focus
python3 examples/droplet/bench.py soak output/soak   # 30 minutes
uv venv build/venv
uv pip install --python build/venv/bin/python numpy==2.5.5
build/venv/bin/python examples/droplet/report.py sweep output/sweep
build/venv/bin/python examples/droplet/report.py seeds output/seeds
build/venv/bin/python examples/droplet/report.py focus output/focus
build/venv/bin/python examples/droplet/report.py temporal output/focus
build/venv/bin/python examples/droplet/report.py soak output/soak
```

The sweep report writes [errors.csv](proof/errors.csv) and [crops.png](proof/crops.png) inside the sweep directory. The seeds report writes [variation.csv](proof/variation.csv). To regenerate the viewing copy and independently check the [original per-process log](proof/soak-times.csv.gz) without repeating the soak, run the following after the focus report.

```sh
ffmpeg -v error -i output/focus/focus.mp4 -vf scale=960:402:flags=lanczos -c:v libx264 -crf 16 -pix_fmt yuv420p -movflags +faststart output/focus/view.mp4
mkdir -p output/audit
gzip -dc examples/droplet/proof/soak-times.csv.gz > output/audit/times.csv
build/venv/bin/python examples/droplet/report.py soak output/audit
cmp output/audit/minutes.csv examples/droplet/proof/soak.csv
```

The focus report writes `focus.mp4` at full resolution. The linked clip is a 960 × 402 viewing copy of that encode. The temporal report renders another 48 references to compute residuals. Neither grade nor H.264 enters the linear measurements.

## What the rays see

The camera samples a disk of radius 0.127, with focus easing from 6.46 to 8.20 over 48 frames at 24 fps. The camera basis puts the blade on a diagonal. The scene uses leaf-local units, a finite elliptical plane and a unit sphere centered 0.45 above it. The plane cuts off the underside of the water.

[The shader](drop.metal) traces both Fresnel branches at the first surface (IOR 1.33). Rays leaving the convex cap can only reach the leaf or environment. Each subsequent water hit adds the transmitted path and continues the internally reflected path, up to four dielectric encounters including entry. It accounts for absorption along the chord. The leaf terminates paths with procedural veins, direct sunlight and a cosine-weighted sky sample. The analytic sky includes a warm disk for specular rays. Diffuse sky samples exclude that disk to avoid counting direct sun twice. The soft shadow and illumination under the bead are approximations. There is no focused caustic solve, moving contact line or shutter blur.

The four encounters cap a deterministic Fresnel split on a spherical surface. Only the pixel, lens and diffuse sky direction are sampled randomly. There are no stochastic material bounces or traced shadow rays. The flat blade estimates an unoccluded sky term that could be precomputed. The lighting weights are artistic. The cost and appearance of physically consistent illumination, especially the patch of sunlight concentrated by the drop, remain open questions for 0.3.

The key hashes seed, frame, pixel, global sample and dimension. Dimensions 0–1 jitter the pixel, 2–3 sample the lens and 4–5 sample the sky. One thread owns each pixel. Each command completes before the next starts, carrying the same float32 running sum across passes and dividing only at the end. The 1,024-spp render uses 128 passes. Only the viewing copy applies exposure, a filmic curve, clipping and a 1/2.2 display power.

## Matched frame 24

Apple M2, 16 GB, macOS build 26B131, Apple Clang 21.0.0, OIDN 2.5.0 RT HDR. The reproduction used the OIDN library shipped with Blender 5.3.1 for macOS (SHA-256 of `libOpenImageDenoise.dylib` is `2d86f1ebb45cf98afab34e7d0f5c768314f276f3f1b3f18936b0232592a296f9`). The independent raw 1,024-spp reference uses seed 731 (1.646 s, 30.4 MiB RSS). All candidates use seed 15, so the last row measures two different draws. Reference noise remains in the errors. Each RMSE averages squared differences over all linear RGB components, then takes the square root.

| spp | Raw RMSE | Metal RMSE | Render s | Filter s | Total s | Peak RSS MiB, render / filter |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | .015853 | .003912 | .082 | .332 | .413 | 30.3 / 111.9 |
| 32 | .011294 | .003659 | .114 | .327 | .442 | 30.4 / 112.0 |
| 64 | .008067 | .003051 | .163 | .327 | .489 | 30.4 / 112.0 |
| 256 | .004387 | .002399 | .453 | .432 | .885 | 30.5 / 111.6 |
| 1,024 | .002774 | .002157 | 1.679 | .483 | 2.163 | 30.4 / 111.9 |

[Single-run timings](proof/sweep.csv) use monotonic wall time around fresh processes, including launch, runtime shader setup, file transfers and process exit. OS caches were warm. Totals use unrounded measurements. Peak RSS is from macOS `/usr/bin/time -l` for each sequential process. It excludes any GPU allocations outside process RSS. File writes use normal buffering without a durability barrier.

At 64 spp, Metal took 5 ms to read and allocate, 18 ms for device setup and upload, 12 ms to configure the filter, 223 ms to execute, 4 ms to download and 13 ms to write. The rest includes interpreter and library startup and teardown. CPU also ran, with .003046 RMSE, .645 s filter time and 889 MiB peak RSS. The guided Metal trial tripled input size, raised total time to .751 s and filter RSS to 171 MiB, and increased RMSE to .003299. Its read/allocation and device/upload stages took 14 and 23 ms. These lens-averaged guides describe the front water surface even where transmitted detail comes from the leaf. The trial used no guide prefilter. Retain albedo and normals in 0.3 and evaluate better guides there.

![Native crops of the highlight, background and leaf](proof/crops.png)

Top to bottom, the same native-size areas show raw 64 spp, filtered 64 spp and raw 1,024 spp. The left panel includes context around the measured glint and the right panel is the exact measured leaf region. The filter suppresses background speckles and softens some fine leaf texture. It leaves a little grain at the rim. In the highlight crop (x 650–739, y 290–359), RMSE only fell from .02746 to .02688 at 64 spp. In the leaf area (x 1340–1739, y 585–764), it fell from .00298 to .00128.

## Focus and throughput

[48 consecutive frames](proof/focus.csv) took 46.05 s through denoised file output, averaging .959 s with p95 1.277 s and maximum 1.583 s. Decoding confirmed 48 frames in 2.0 s at 24 fps. Reviewing the sequence and native crops showed foreground veins going soft as the rim and refracted vein came into focus. The glint narrows, stays visible and broadens slightly at the end. The defocused boundary has some fine shimmer. No full-frame flashes or abrupt focus jumps stood out.

[Temporal measurements](proof/temporal.csv) subtract a separate seed-731 raw 1,024-spp render at each focus distance. Across 48 frames, mean per-frame RMSE fell from .00833 to .00307. Across 47 transitions, the mean RMS of the difference between consecutive error images fell from .01178 to .00420 (.05051 to .03841 at the glint and .00401 to .00167 on the leaf). This removes most of the intended focus change but includes reference noise. OIDN processes each frame independently and gives no temporal guarantee.

The residual differences alone cannot establish visible flicker. For a separate fixed-focus test, render frame 24 at 64 spp with seeds 15 through 22. For each pixel and linear RGB channel, compute the sample standard deviation across eight draws (divisor 7). The table reports the root mean square of those deviations within each region.

| Region | Raw | Metal OIDN |
| --- | ---: | ---: |
| Whole frame | .007880 | .002320 |
| Highlight | .028863 | .028084 |
| Leaf | .002901 | .000932 |

Filtering reduced overall variation by 71% but glint variation by only 3%. This experiment isolates seed sensitivity at one focus distance. It cannot measure bias or replace viewing the moving shot.

### Sustained run

The [30-minute run](proof/soak.csv) cycled frames 0–47 with the same settings, including process startup, file writes and filtering. It completed 3,246 frames in 1,800.18 s. Mean, p95 and worst frame times were .555, .826 and 16.060 s. Peak process RSS was 30.7 MiB for rendering and 112.8 MiB for filtering.

| Window by completion time | Frames | Elapsed s | Frames/s | Mean filter write ms | Mean system load (1 min) |
| --- | ---: | ---: | ---: | ---: | ---: |
| First five minutes | 478 | 299.24 | 1.597 | 67.1 | 2.78 |
| Last five minutes | 613 | 300.39 | 2.041 | 8.6 | 4.13 |

Each window includes the entire duration of its completed frames. Late throughput rose 27.8% while file writes got faster. This was a shared machine. The early window included viewing-copy encoding. The independent temporal reference pass shared the GPU around seconds 314–426, outside both windows. The worst stall came later at second 480, including 14.82 s in OIDN execution. System load peaked at 180.6 during the run, with indexing and storage processes active during a spike. Neither the stall nor the change in throughput can be attributed to thermal behavior from these data.

At the slower early rate, 1,440 repetitions of this shot would take about 15 minutes through filtering. This estimates only the fixed droplet workload. Terrain, clouds, other camera moves, production frame storage, grading, encoding and audio remain unmeasured.

### Regression boundary

Before and after the experiment, all five raw Windward frames (0, 445, 513, 558, 705) matched the linked roadmap SHA-256 values at 320 × 134, two samples and shutter .52. The opt-in checks compare packed float bytes across pass sizes including a short last pass, independent seeds, guide output, highlights above 1 and invalid arguments. No shared renderer code changed.
