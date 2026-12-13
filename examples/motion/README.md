# The Last Drop · Motion

[Opening](proof/flight.mp4) · [Cinema above Motion](proof/compare.mp4) · [Release against footage](proof/release.mp4) · [Event export](proof/markers.json)

Follow the bright vein through the water. As the lens pulls back, the leaf rolls out of the image inside the bead. The drop hangs from the tip, releases and gathers itself, then the stream takes over. All three movies are silent and text-free. The opening runs 19 seconds at 960 × 402 and 24 fps. Both versions in the comparison use Cinema’s original camera and shutter centres.

## Which landing to use

| Zero-based event | Frame | 48 kHz sample | Position in mm from Cinema’s pole |
| --- | ---: | ---: | --- |
| leaf.release | 192 | 384000 | (0,55,0), last attachment |
| drop.contact and ripple.first | 263 | 526000 | (2,0,0), underside |
| drop.impact | 264 | 528000 | (2,0,0), centroid |

[Motion](profile.py) exports integer frame starts and rational seconds. The first image of contact samples half a frame later, with the front already 1.52 mm out. The [water shader](water.metal) takes its epoch and centre from the same model. The impact control below turns off the wave. The original [Foley](../lastdrop/foley.md) triggers at 259 (518000), four frames early for this version. Clay’s first visible ring was 265. Keep the score’s final D at 264. Rebuild Foley from the new trajectory and contact for integration. No audio has been changed. This sidecar is a proposal for Director and Resonance. Cinema’s trace still contains its clay source, which Motion uses only for the clock. Do not feed its XYZ to the new Foley pass.

## Shape and light

The wet face translates and contracts as the bead approaches the edge. Its axis turns through half a circle about the tip. The cross-section develops a narrow neck and recoils over 2½ frames into a damped oscillation. Thirty-two intervals interpolate squared radius. Their trapezoidal integral times π gives the exact volume of this piecewise profile. Normalize to a 1.35 mm equivalent sphere, integrate the first moment and translate the free shape to its prescribed centroid. The falling height is a power curve fixed by the two crossings. This is slow motion with increasing downward speed. The old contact at 259 would require deceleration. After contact the stream clips the same shape as it sinks. The expanding slope packet changes World’s reflected and transmitted rays and carries a fading highlight. There is no displaced surface or splash simulation.

[Macro](macro.metal) solves a quadratic per interval, smooths normals between stations, bends rays at index 1.333 and allows up to three internal intersections. The blade, sky and stream use the 0.5 sun. The distant canopy and out-of-focus pool are procedural approximations. World’s gravel resolves by 10.55 s. The leaf fades between 15 and 18 s. Its planar edge approximates the rotating wet face and does not model a full meniscus.

**Caustics remain open.** The moving patch on the blade is a soft shadow and a sun-offset lobe. No fixed Radiance map follows the changing profile. This preview samples one instant with four spatial rays. It does not validate animated flux maps, shutter integration, energy conservation or the 1,024-spp close-up quality target.

## Optical and contact checks

![Straight and refracted rays at the opening](proof/optics.png)

Frame 0, straight rays on the left and bending at both interfaces on the right. The central 280 × 280 crop changes by 15.51 RGB levels on average. The glint stays in place while the vein bends through the lower half. The dark wet footprint and the sharp transition to the approximated canopy deserve review.

![Frames 262–264 with the packet off above and on below](proof/impact.png)

Left to right, 262–264. The upper row disables the wave normal and highlight while keeping the falling bead. Between 20 and 75 pixels from image centre, 0, 6,676 and 10,830 pixels change by more than three levels in at least one channel. The first ring survives encoding on the fourth image below.

![Decoded landing from 260 to 267](proof/landing.png)

## Detachment review

[Play the two-second comparison at 1×](proof/release.mp4). Left is the water-in-air panel from Matthieu Roché’s [Pinch-off in two-fluid systems](https://commons.wikimedia.org/wiki/File:Pinch-off_in_two-fluid_systems.webm), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The comparison crops, scales and mutes the recording, converts 30000/1001 to 24 fps at its published playback speed and pairs it with frames 168–215. The strip uses consecutive original frames without rate conversion. Both align the separation near one second. This is a high-speed nozzle recording. Neither physical time nor magnification is calibrated to the leaf.

![Ten consecutive frames of the filmed neck above the rendered release](proof/release.png)

- Above, source 162–171. At y=288 in the original, dark widths in the crop fall from 48 to 34, 21 and 10 pixels over the first four frames. Frame 166 still has a connection farther down. Frame 167 has a clear horizontal gap. The top of the lower mass looks nearly flat. The upper thread retracts into smaller beads.
- Below, Motion 187–196. Wet diameter falls through 0.515, 0.410, 0.259, 0.110 and 0.015 mm before release. At shutter centres 192, 193 and 194 the upper pole has moved 0.17, 1.06 and 1.45 mm below the tip. These are model distances. The last attached diameter is subpixel.
- At playback speed the neck narrows over roughly a sixth of a second in the source and a fifth here. The release reads as a single recoil in Motion. The filmed thread survives above the gap. Here the entire thread follows the lower drop. A single-valued profile cannot overturn or form a separate satellite. The footage supports a silhouette check only. A calibrated leaf release and independent real-time viewing sign-off remain open.

## Cost and handoff

On an Apple M2, fresh output setup took 0.86 s and Metal through H.264 mux took 144.89 s (0.318 s/frame). The timer starts inside Atmosphere’s render function after profile generation. Separate control renders overlapped part of this run. Comparison encoding and verification are excluded. The opening alone exceeds the whole-preview iteration target.

- Six Motion tests include quarter-frame volume checks and a float32 table error bound of 1e−7 relative to 10.306 mm³. Seven Cinema tests passed. All 456 camera poses matched the exported float inputs through 12 origin changes. The decoded 240 × 100 luma scan found no repeated adjacent images. Its largest mean step was 21.35 levels into 414 as the banks rush past.
- Use **Motion 0–431, World from 432**. Frames 432–455 are review handles. They matched a separate World run exactly in graded RGB8. The published encodes differ by 2.29 levels on average over the overlap. Frame 431 to World’s published 432 changes by 20.51 levels, within the 20.00–20.97 range of neighbouring steps in the opening. The camera is moving quickly here. Inspect the apparent gravel speed and sharp polygonal bed boundaries before assembly.

## Reproduce

Use Apple silicon, Metal, Apple Clang, Python 3.12, NumPy, Pillow, FFmpeg with libx264 and FFprobe. From the repository root use a fresh directory on a volume with space. Only the release comparison needs network access. The script pins the source by SHA-256.

```sh
mkdir -p build
out=$(mktemp -d "$PWD/build/motion.XXXXXX")
export TMPDIR="$out"
uv venv --python 3.12 "$out/env"
py="$out/env/bin/python"
uv pip install --python "$py" numpy pillow
"$py" -m unittest examples.motion.test_motion
(cd examples/lastdrop && "$py" -m unittest test_cinema)
"$py" -m examples.motion.run "$out/opening"
"$py" -m examples.motion.controls "$out/check"
curl -fLsS https://upload.wikimedia.org/wikipedia/commons/3/3e/Pinch-off_in_two-fluid_systems.webm -o "$out/pinch.webm"
"$py" -m examples.motion.proof "$out/opening" "$out/pinch.webm"
```

Use `--export` on the render command for markers alone, or `--first 180 --end 200` in a separate directory for a short review. The full proof expects frames 0–455. It validates the generated table and markers, compares host uniforms to the independent Cinema export, decodes all three H.264 streams and checks for a single stream, dimensions, cadence and frame count. The controls run separately on raw graded RGB8.
