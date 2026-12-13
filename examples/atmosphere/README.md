# The Last Drop · Through the weather

[Watch the 20-second flight](proof/flight.mp4) · [Original clay move](../lastdrop/proof/journey.mp4) · [Linear sky measurements](proof/sky.csv)

Start the clay film at 40 s. In the new shot the river disappears into a cloud, returns between moving gaps and recedes under a spiral of weather. The atmosphere thins to a single transitional pixel at the planet’s edge in the last frame. This is one continuous, silent 960 × 402 shot at 24 fps, Cinema frames 960–1439.

![Clay left, Atmosphere right at frames 1000, 1060, 1170, 1350 and 1439](proof/compare.jpg)

## Reproduce from the repository root

Use Apple silicon, Apple Clang with Metal and Foundation, FFmpeg with libx264, FFprobe and uv. Allow 500 MiB of working storage plus the Python environment. Use a new directory for the close-up snapshots.

```sh
uv venv --python 3.12 build/air-env
py="$PWD/build/air-env/bin/python"
uv pip install --python "$py" numpy==2.5.5 pillow==13.0.0
root=$(mktemp -d "$PWD/build/air.XXXXXXXX")
"$py" -m examples.atmosphere.run "$root"
"$py" -m examples.atmosphere.check "$root"
"$py" -m examples.atmosphere.reference "$root/sky.csv"
make -B build/core
"$py" -m examples.atmosphere.control "$root"
make test
"$py" -m unittest tests.core tests.radiance tests.radiance_proof
(cd examples/lastdrop && "$py" -S -m unittest test_cinema)
```

The first command after setup creates flight.mp4, its trace and a 2 MiB noise volume. For quick composition checks use `--stride 24` in a separate directory. The checker expects the full cadence. It exports Cinema independently, checks every shutter centre and rerenders both grid choices at origin changes. Keep the generated shader and noise beside the trace. Proof images come from decoded movies and checked Core EXRs.

## One light, two scales

Use Cinema's planet-centred metres, +X right, +Y up at the river pole (0, 6371000, 0), +Z forward. Light vectors point toward the sun. Radiance uses parallel local axes with the origin on the leaf below the bead centre. Subtract that anchor before converting metres to bead radii. One unit is 0.00135 m. The fixed Radiance contact places the sphere centre 0.45 radii above the leaf. Cinema's opening bead rests one radius above it. The close-up looks toward −Z and has a separate lens and focus pull. This control reconciles scale and light without changing either pose or contact.

[Shared settings](run.py) normalize (−0.86, 0.33, 0.39), about 19.3° elevation. The 0.266° solar half-angle is rounded once in cosine space for the Metal disk and CPU photon bake. The [sky](../../engine/atmosphere.metal) starts with RGB irradiance (6.2, 6.05, 5.85) in relative linear units. The close-up divides the ground beam by disk solid angle. The flight approximates direct surface illumination with the disk centre. Neither the visible disk nor the grove is in the flight's field of view.

Legacy Cinema uses (−0.68, 0.64, +0.36), painted mist and a graphic rim. Legacy Radiance uses normalized (−0.65, 0.62, −0.44), a roughly 2.75° half-angle and artistic fill. Both defaults remain. The conditional shader changes the Core cache key for newly prepared scenes. Existing snapshots retain their original source.

![Legacy, shared light at 1.35 mm, then shared light at 0.90 mm](proof/control.jpg)

[Control](control.py) renders frame 24 at 1920 × 804, 64 spp, seed 15, with the same grade. Each lighting change rebakes transmitted flux. The smaller disk concentrates the caustic and the reduced fill darkens the leaf. With lens position, aperture and focus in metres, the fraction of pixels with |mean normal X| above 0.05 was 14.0254%, 14.0254% and 6.1543%. Shrinking the whole local bead scene to 0.90 mm gives 0.439× coverage against a projected-area estimate of 0.444×. This is a scale sensitivity check, not validation of moving contact or sampling quality.

## A horizon that also lights the scene

The [flight shader](flight.metal) integrates extinction and in-scattering to the visible surface or the edge of a 90 km spherical atmosphere. The same solver supplies sky light for the surface (two directions), the clouds (zenith approximation) and the Radiance hemisphere sampler. The 32-step integrator uses a quadratic approximation to height along the solar path and a scaled complementary error function. Rayleigh coefficients are (5.8, 13.5, 33.1) × 10⁻⁶ per metre with an 8 km scale height. Aerosol scattering is 21 × 10⁻⁶ per metre with a 1.2 km scale height and Henyey–Greenstein g = 0.76.

The [independent NumPy reference](reference.py) uses exact spherical heights, 4,096 uniform midpoint intervals along the view and 64-point Gauss–Legendre quadrature along each sun ray. Doubling view resolution agrees within 10⁻⁵ relative tolerance. At sea level, look along +Z at 90° relative azimuth to the sun. Compare ungraded Metal RGB with the reference using ‖GPU − reference‖₂ / ‖reference‖₂.

| Sun elevation | Horizon | 1° up | 5° up |
| --- | ---: | ---: | ---: |
| 5° | 0.185% | 0.139% | 0.226% |
| 20° | 0.467% | 0.179% | 0.081% |
| 60° | 0.566% | 0.267% | 0.025% |

The first slant-column approximation missed by 6.05% at the 5° sun horizon. The curved calculation brings all nine sea-level probes below 1%. A separate review compared rays that cross the atmosphere from space against double-precision quadrature. Across those limb chords the RGB error reached 2.2–3.3% at 1 km tangent altitude, 1.4–2.3% at 3 km and 0.8–1.1% at 8 km. The CSV covers the sea-level test only. This checks numerics within a common single-scattering model. It excludes multiple scattering, ozone, measured skies, clouds and the orbital terminator.

## Motion and cost

The 1.35–3.55 km cloud shell uses a periodic 128³ volume baked from five noise octaves with seed 729. Six spatial scales, a fixed spiral and filtered mip levels carry one field from inside the cloud to orbit. Up to 48 extinction steps and five light probes per occupied step produce self-shadow. A single projected shadow sample darkens the ground. Air in front of the cloud uses its opacity centroid. The camera moves through stationary weather. Four spatial samples gradually separate as focus grows from 50 to 450 km.

All 480 centre poses matched the exported values after float conversion. Across 37 paired origin changes, 7,195 of 14,279,040 raw pixels differed, seven by more than one level, maximum two. FFprobe found exact 1/24 s spacing. The decoded luma checks below use 8-bit code values over the same 479 transitions.

| Measure | Clay | Atmosphere |
| --- | ---: | ---: |
| Mean absolute adjacent change | 5.27 | 8.34 |
| Peak adjacent change | 14.26 | 19.50 |
| Peak at an origin change | 13.98 | 18.81 |
| Peak absolute second difference of frame mean | 0.77 | 2.23 |

The initial cloud entry reached 3.17 on the last measure. A 32 m minimum filter footprint lowered it to 2.23. Decoded consecutive frames around 998, 1010, 1274, the limb reveal and the ending showed continuous motion without a visible grid seam or hard cut. The bank briefly washes out the river. Small clouds break into a sparkling pattern around 53 s. In a review of raw frames 1264–1280, 13.1% of pixel histories over three consecutive frames reversed direction with both luma changes exceeding 24 codes, up from 5.3% over frames 1162–1178. Fast motion contributes to this measure. The high-contrast valley and flat bright storm core are still stylized. Whole-frame metrics also count real motion and can miss local flicker. No shutter blur, temporal filtering, new terrain or drop simulation is included.

On an Apple M2 with internal storage, fresh native build and noise setup took 0.82 s. Metal rendering through H.264 mux took 26.76 s (55.8 ms/frame, 3.8 MiB movie), excluding verification. A warm repeat took 0.13 s setup plus 26.99 s through mux and reproduced the movie and comparison JPEG byte for byte. This silent segment alone exceeds the 20 s whole-preview iteration goal. The [0.3 close-up](../radiance/#sampling-decision) measured 8.36 s/frame at 1,024 spp with RGB filtering on external /Volumes/CodebaseSSD against a separate 20 s/frame close-up target. The 25 s/frame production planning average includes denoising and export over 1,440 frames. The preview does not establish production throughput.

## What remains before assembly

- The [flight shader](flight.metal) tints the ground toward a linear RGB multiplier of (0.11, 0.21, 0.40) by 125 km focus before integrating the air. A single cloud probe reduces ground light by up to 65%, producing hard shadow edges at entry. Both choices affect the look independently of the sky calculation.
- The current cloud interval handles this downward flight. Viewed from below 1,350 m, upward rays miss the cloud layer. World needs the exit distance from the inner sphere as the start for those rays. Test from below, inside and above the layer.
- The clay shot ends its first 40 seconds with a different sun and grade. Joining clay frame 959 directly to flight frame 960 would show a cut. World needs a matched overlap through the valley. Check that join again in the full preview.
- Measure a faster preview with cached constant sky values. Test shutter sampling on the fast pullback and compare consecutive cloud crops as well as whole-frame changes.
