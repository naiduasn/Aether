# The Last Drop · From gravel to cloud

[Watch the river climb](proof/flight.mp4) · [Watch clay and World together](proof/compare.mp4) · [Compare water controls](proof/water.jpg)

The first frame is 18 s into Cinema. Look through the shallows at the gravel below the nearest boulder. As the lens levels, the same water catches the bright right bank and the shaded left one. The bends become a blue thread below the ridge. The final 16 frames match Atmosphere.

The silent film covers frames 432–1031 at 24 fps, 960 × 402. Each pair below uses the same shutter centre, with Cinema on the left and World on the right. The rows are frames 442, 570, 710, 865, 959 and 999.

![Opaque clay water beside the gravel bed, river bends and climb through the weather](proof/compare.jpg)

## How the stream works

[Height fields](../../engine/heightfield.metal) take a callable elevation in pole-relative metres, a ray interval, a footprint that widens with distance and a step policy. They refine the first sampled crossing seven times. The [river](river.metal) uses that interface for direct and reflected rays. The valley follows Cinema's basic centreline with extra meanders upstream. The march slows near raised banks. Stones, gravel and wave frequencies soften over different footprint ranges.

The water plane stays at the pole. Moving slopes advect toward −Z. A Schlick weight combines a reflection of terrain or clear sky with transmission through water at index 1.333. Three depth updates approximate the intersection with a separate gravel bed. RGB transmittance falls exponentially with the underwater path in metres, with artistic extinction coefficients (4.8, 1.65, 1.05) per metre. The lost signal gives way to a blue-green fill. A facet can send a grazing reflection below the plane. The shader approximates masking by nearby waves with a smooth positive vertical component, ½(y + √(y² + 0.0016)), then normalizes the direction. It starts the reflected ray 3 mm above water and shades at the resulting hit. Reflection rays stop at 120 m or after 120 terrain steps, whichever comes first. A ray that exhausts its steps can show sky where the bank should be. Between 16 and 160 mm per pixel the water gradually takes on a cheaper aerial material.

![Frame 442 with full optics, straight transmission and zero extinction](proof/water.jpg)

Top to bottom, frame 442 uses full optics, straight transmission with the corresponding path length, then normal refraction with zero extinction. Reflection, ripples, lighting and exposure stay fixed. The last two changed mean absolute RGB by 10.94 and 10.46 levels against the top in raw graded RGBA8, excluding alpha. The straight ray changes both the sample position and the distance travelled. The zero-extinction image isolates the colour loss.

## Forest pass

The first version folded crowns into the elevation field. Step refinement helped with missing peaks, but even a perfectly sampled field joined each tree to the hillside like a pointed mound. The new pass tests trunks and six overlapping ellipsoids anchored at each root. The two stands have different spacing and orientation. Groups follow a broad noise field with gaps at the channel. The ray walks cells in depth order, so it can see beneath a crown and stop at a nearer rock. Foliage detail uses height and world position. Trunks have their own material. Short sun rays cast shadows on the bank and other trees. The same trees appear in reflections.

The cluster outlines use noise at the ray's closest approach, an approximation that can vary with view. Individual trees fade into a darker ground material over 160–330 m. There are no simulated branches, leaf cards or wind.

![Right bank before and after the forest revision at 600, 660, 696, 744, 774 and 816](proof/forest.jpg)

Left is the first World render at `66179f1`. Right is the revision. These are native-size crops from decoded movies.

[Coverage probes](coverage.metal) sample 24,000 rays at every 24th frame from 432 through 816. A second march takes quarter steps with the same footprint. At frame 744 the old height field differed by over 5% in depth on 1,074 rays. The new terrain differed on two. Both were hidden by trees. The worst revised frame was 576 with 0.63% before trees and 0.38% after. Both passes use the same tree intersections, so this isolates terrain sampling. It cannot detect a tree missed by both. Of 90,571 sampled water rays in reflection range, 4,592 pointed below the plane without masking and zero did with masking.

## Handoff

The [shared flight](../atmosphere/flight.metal) supplies 0.5's sun, beam, air, cloud field and grade. Local terrain adds a blue distance veil and soft horizon tests toward the sun. The projected cloud shadow uses at least a 135 m footprint with reduced contrast. World stays active through 959–960. Blending earlier produced two shorelines in clear air. During the cloud crossing from 41.6 to 42⅓ seconds we interpolate surface radiance, depth and shadow toward the original flight before integrating the air. Four spatial samples converge to the centre as the camera enters cloud. The right ridge remains visible through thin cloud and softens during the blend. At frame 1016 the original projection and sampling take over. **For assembly use World through 1015 and Atmosphere from 1016**, with no repeated frames.

The shared cloud interval starts at the exit from the inner sphere for a camera below 1,350 m. The Metal probes cover up and down at 500, 2,000 and 4,000 m, a clipped ray and an oblique upward ray. From 500 m the vertical path spans 850–3,050 m. This solver handles the first visible interval, without a second far-side segment on grazing chords.

## Reproduce from the repository root

Use macOS on Apple silicon with Apple Clang, Metal, Foundation, FFmpeg with libx264, FFprobe and uv. Choose a fresh output directory. Run the sparse framing pass with `--stride 24` in a separate directory.

```sh
uv venv --python 3.12 build/env
py="$PWD/build/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 pillow==13.0.0
"$py" -m examples.world.run build/world
"$py" -m examples.world.check build/world
# Optional comparison with the first PR head. Fetch the PR history after a squash.
git fetch origin refs/pull/17/head
git show 66179f1f09a00df7c4ae6502ccfbbf770b8fb0bc:examples/world/proof/flight.mp4 > build/previous.mp4
"$py" -m examples.world.forest build/previous.mp4 build/world
make test
make build/core
"$py" -m unittest tests.core tests.radiance tests.radiance_proof
(cd examples/lastdrop && "$py" -S -m unittest test_cinema)
"$py" -m examples.atmosphere.run build/air
"$py" -m examples.atmosphere.check build/air
cmp build/air/flight.mp4 examples/atmosphere/proof/flight.mp4
```

The checker exports Cinema, compares the dispatch trace, checks every decoded timestamp and generates both comparisons. It rerenders the optical controls and the last 16 poses with and without World. The original Cinema and Atmosphere examples keep their own commands and outputs.

## Motion and cost

All 600 poses matched Cinema after float conversion across 17 origin changes. FFprobe found one H.264 stream with every timestamp from 0 through 599/24 s. Mean absolute adjacent luma change was 10.05 levels, peaking at 18.04 at frame 433. The changes into 959, 960 and 961 were 7.26, 7.20 and 7.09. The largest absolute second difference of frame mean was 2.27 at 1010. All 16 raw frames from 1016 through 1031 matched standalone Atmosphere byte for byte. Separate H.264 encodes differed by 0.52 luma levels on average, reaching 33 locally. Encode once when assembling.

I inspected decoded 48-frame sequences beginning at 432, 552, 600, 660, 708, 756, 804, 936 and 984. The three consecutive forest sequences cover 660–803. The [comparison script](forest.py) measures the rightmost 320 columns over five 48-frame windows. A reversal means two opposite luma changes both exceeding 24 codes across a triple. An isolated bright pixel exceeds all eight neighbours by more than 24 codes. Compression, ripples and camera motion contribute to both measures.

| Start | Reversals before | Revised | Bright pixels/frame before | Revised |
| ---: | ---: | ---: | ---: | ---: |
| 600 | 14.12% | 11.87% | 15.77 | 14.35 |
| 660 | 13.18% | 10.00% | 5.98 | 0.50 |
| 672 | 13.51% | 10.52% | 6.40 | 0.46 |
| 727 | 6.91% | 6.53% | 14.75 | 0.94 |
| 792 | 11.49% | 4.96% | 17.50 | 0.75 |

The trees now stand clear of the slope. I saw no obvious detached crowns, screen-locked reflections or jump at 960. Individual shapes still repeat, close trunks are simple and cast shadows have hard edges. The early bank at 600 still contains bright points around the water. Fine ripples sparkle. Detail softens as the forest recedes and again on the right ridge in cloud. The march can miss thin peaks. Ripples perturb normals only, foam is procedural and the bed is approximate. No impact simulation, shutter blur, audio or complete assembly.

**Reflection coverage.** An independent review found that 9,719 of 90,808 sampled reflection rays exhausted their steps. Against a finer march, 3,448 of 28,623 bank hits were missed. That leaves streaks across the river, especially around frames 552 and 600. A 600-step experiment reduced the misses to 24, with about 12% more render time in the water-heavy window. It barely changed sparkle on the right third. The checked-in film uses 120 steps. The camera coverage probe does not measure reflected hits. The positive mirror direction follows from the masking formula alone.

**Budget roughly twice the original World render time on M2.** An independent run without competing GPU work took 101.02 s for the original and 214.56 s for the revision through mux (2.12×). Six alternating runs per shader across 13 poses took 2.33 s and 4.66 s respectively (2.00×).

On Apple M2, macOS 27.2.1, Python 3.12.9 and FFmpeg 9.0.2, native build and noise setup took 0.87 s. Rendering through H.264 close took 292.92 s (488 ms/frame), up from 134.57 s. Other verification shared the GPU during both runs. To compare the shaders more directly, I timed 13 poses in alternating order with a warm executable in each prepared directory, including Metal startup and excluding encoding. Run `time ./render 432 1032 48 timing.trace --atmosphere > /dev/null` from each directory. The original took 4.93 and 6.45 s, the revision 10.00 and 7.71 s, a ratio of 1.56× by summed times. These four short runs were too variable to use for planning. Grid traversal, range limits and the selective step reduction bound the additional work. The 20 s whole-preview goal remains open.

The 7.4 MiB movie has SHA-256 `4cbc0c9d75e5cce0ebb0e65b43fd2f7bd6dc8b0ef8ad51a961d680f8ef89af6e`. The Cinema and Atmosphere movies reproduced byte for byte on the same machine.
