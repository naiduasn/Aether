# The Last Drop · From gravel to cloud

[Watch the river climb](proof/flight.mp4) · [Watch clay and World together](proof/compare.mp4) · [Compare water controls](proof/water.jpg)

The first frame is 18 s into Cinema. Look through the shallows at the gravel below the nearest boulder. As the lens levels, the same water catches the bright right bank and the shaded left one. The bends become a blue thread below the ridge. The last second belongs to Atmosphere.

The silent film covers frames 432–1031 at 24 fps, 960 × 402. Each pair below uses the same shutter centre, with Cinema on the left and World on the right. The rows are frames 442, 570, 710, 865, 959 and 999.

![Opaque clay water beside the gravel bed, river bends and climb through the weather](proof/compare.jpg)

## How the stream works

[Height fields](../../engine/heightfield.metal) take a callable elevation in pole-relative metres, a ray interval, a footprint that widens with distance and a step policy. They refine the first sampled crossing seven times. The [river](river.metal) uses that interface for direct and reflected rays. The valley follows Cinema's basic centreline with extra meanders upstream. Crown relief, bank stones, gravel and wave frequencies soften over different footprint ranges. The tapered crowns suggest a canopy. There are no individual trunks or branches.

The water plane stays at the pole. Moving slopes advect toward −Z. A Schlick weight combines a reflection of terrain or clear sky with transmission through water at index 1.333. Three depth updates approximate the intersection with a separate gravel bed. RGB transmittance falls exponentially with the underwater path in metres, with artistic extinction coefficients (4.8, 1.65, 1.05) per metre. The lost signal gives way to a blue-green fill. Reflection rays stop at 120 m. Between 16 and 160 mm per pixel the water gradually takes on a cheaper aerial material.

![Frame 442 with full optics, straight transmission and zero extinction](proof/water.jpg)

Top to bottom, frame 442 uses full optics, straight transmission with the corresponding path length, then normal refraction with zero extinction. Reflection, ripples, lighting and exposure stay fixed. The last two changed mean absolute RGB by 10.45 and 9.87 levels against the top in raw graded RGBA8, excluding alpha. The straight ray changes both the sample position and the distance travelled. The zero-extinction image isolates the colour loss.

## Handoff

The [shared flight](../atmosphere/flight.metal) supplies 0.5's sun, beam, air, cloud field and grade. Local terrain adds a blue distance veil and soft horizon tests toward the sun. The projected cloud shadow uses at least a 135 m footprint with reduced contrast. World stays active through 959–960. Blending earlier produced two shorelines in clear air. Inside the cloud from 41.6 to 42⅓ seconds we interpolate surface radiance, depth and shadow toward the original flight before integrating the air. Four spatial samples converge to the centre as the camera enters cloud. At frame 1016 the original projection and sampling take over. **For assembly use World through 1015 and Atmosphere from 1016**, with no repeated frames.

The shared cloud interval starts at the exit from the inner sphere for a camera below 1,350 m. The Metal probes cover up and down at 500, 2,000 and 4,000 m, a clipped ray and an oblique upward ray. From 500 m the vertical path spans 850–3,050 m. This solver handles the first visible interval, without a second far-side segment on grazing chords.

## Reproduce from the repository root

Use macOS on Apple silicon with Apple Clang, Metal, Foundation, FFmpeg with libx264, FFprobe and uv. Choose a fresh output directory. Run the sparse framing pass with `--stride 24` in a separate directory.

```sh
uv venv --python 3.12 build/env
py="$PWD/build/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 pillow==13.0.0
"$py" -m examples.world.run build/world
"$py" -m examples.world.check build/world
make test
make build/core
"$py" -m unittest tests.core tests.radiance tests.radiance_proof
(cd examples/lastdrop && "$py" -S -m unittest test_cinema)
"$py" -m examples.atmosphere.run build/air
"$py" -m examples.atmosphere.check build/air
cmp build/air/flight.mp4 examples/atmosphere/proof/flight.mp4
```

The checker exports Cinema, compares the dispatch trace, checks every decoded timestamp and generates both comparisons. It rerenders the optical controls and the last 16 poses with and without World. The original Camera and Atmosphere examples keep their own commands and outputs.

## Motion and cost

All 600 poses matched Cinema after float conversion across 17 origin changes. FFprobe found one H.264 stream with every timestamp from 0 through 599/24 s. Mean absolute adjacent luma change was 11.20 levels, peaking at 18.92 at frame 558. The changes into 959, 960 and 961 were 7.42, 7.33 and 7.20. The largest absolute second difference of frame mean was 2.27 at 1010. All 16 raw frames from 1016 through 1031 matched standalone Atmosphere byte for byte. Separate H.264 encodes differed by 0.49 luma levels on average, reaching 38 locally. Encode once when assembling.

I inspected decoded sequences of 48 consecutive frames each. The table counts reversals over the 46 overlapping triples in each sequence, where both luma changes exceed 24 codes and have opposite signs. Each column measures a third of the image. These screen-space measurements include camera travel and moving ripples.

| First frame | Centre | Right |
| ---: | ---: | ---: |
| 432 | 6.25% | 5.90% |
| 552 | 9.59% | 11.30% |
| 672 | 6.57% | 13.51% |
| 792 | 0.38% | 11.49% |
| 936 | 0.51% | 4.85% |
| 984 | 0.004% | 0.13% |

Reflection patterns stayed near the projecting banks as the gravel receded. I saw no obvious screen-locked sliding, sudden detail switch or cut at 960. Fine ripples sparkle and the fast sunlit crowns shimmer. The crowns look sculpted up close. Sharp local shadows persist on steep slopes, especially at snow edges. The broad cloud shadow is softer over the river. The cloud bank obscures much of the change to the simpler flight terrain, though the right ridge visibly softens. The sampled march can miss thin peaks. Ripples perturb normals only, foam is procedural and the bed is approximate. No impact simulation, shutter blur, audio or complete assembly.

On Apple M2, macOS 27.2.1, Python 3.12.9 and FFmpeg 9.0.2, fresh native build and noise setup took 0.82 s. Rendering through H.264 close took 134.57 s (224 ms/frame), excluding verification. Other local verification shared the GPU for part of this run. Driver caches may have been warm. This exceeds the 20 s whole-preview target. The 8.3 MiB movie has SHA-256 `c7b396ce90b02d1fcea6a9ff2483398c04fecd4cc4835427954027e627665076`. The Cinema and Atmosphere movies reproduced byte for byte on the same machine.
