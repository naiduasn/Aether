# Windward time ownership · D0.1

Times are seconds from the start of the film. The [fixture](../../../director/windward.json)
encodes every linked instruction and selected fixed controls for the
[comparison](../../../director/). The inventory groups additional independent
timestamps by source. Local durations, delays, random jitter, oscillation rates
and envelope parameters stay with the source. They travel with their parent
when its start moves. No existing consumer reads Director output.

## Project settings

Director takes 36 s, 24/1 fps and 48,000 Hz from the file. The original
[scene](../../../examples/windward/main.cpp) still declares 24 fps.
[render.zsh](../../../examples/windward/render.zsh) requests frames [0, 864)
and encodes at 24 fps. Its shutter fraction, sampling and GOP remain local.
[score.py](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L13-L17) allocates 36 s at
48 kHz and prints 36 one-second diagnostics.
[check-film.py](../../../examples/windward/check-film.py#L52-L54) checks those
rates, duration, frame count and timestamps. Its 12 kHz correlation analysis
is independent of the project sample rate.

## Picture

| Source | Ownership and original timing |
| --- | --- |
| [Light](../../../examples/windward/light.metal) | **Linked** sun 17–27 and daylight 19.90–22.85. **Independent** early daylight 3–16. Sun and daylight consumers inherit the light change, including reflections, paper, sky, clouds, towers and terrain. |
| [Track and roll](../../../examples/windward/world.metal#L1-L13) | **Independent** lateral 1–6, 13–18, 21–27. Vertical 1–5, 6–8.5, 8.7–11.5, 12.5–19.6, 21–34. Depth uses 9 and 20. Roll uses 1–6, 13–18, 21–26. |
| [Camera and plane](../../../examples/windward/flight.metal#L44-L89) | **Independent** tangent samples ±0.02, opening 0–6.7, distance 7–12 and 19.5–23.4, climb 14–19.5, launch 21–30, ending 29–36. Fleet visible after 22.7. Plane gate shading 14–18 and 20–21, gold 16–19.4 and 20.4–21.7, sparks until 21.7. |
| [Fleet](../../../examples/windward/flock.h) | **Independent** first four start at 23.25 + 0.66i with 5 s easing. Others start at 23.55 + 0.070i + seeded variation up to 1.48 with 3 s easing. |
| [World](../../../examples/windward/world.metal#L62) | **Independent** gate reflection 14–19 and 20–23, tower path samples 8, 11, 14 and tint 9–17, gate power 13–19.35 and hue 16–19.4, embers 0–3, 14–19.5 and 20.32–21.7. |
| [Vapor](../../../examples/windward/vapor.metal#L13), [sky](../../../examples/windward/sky.metal), [paper](../../../examples/windward/paper.metal) | **Independent** cloud fade 22.8–28. Continuous drift, planet rotation, flex, waves, gate pulses and flight oscillations use unchanged shutter time. |

## Sound

All references below point into the original score. Linked offsets are relative
to sunrise at 21.40. Only the first melody note and sunrise bar move within
their respective lists. Later authored entries remain independent.

| Source | Linked starts or knots | Independent times |
| --- | --- | --- |
| [Prologue](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L291) | None | Piano 0.22, 0.267, 0.38, 1.38, 1.79, 2.46, 3.01, 3.08, 3.22, 3.87, 4.56, 4.95, 5.65. Harmony 0, 3 and lines 1.55, 3. |
| [Bars and grid](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L317) | Bar 21.40 (+0), grid 21.375 (−0.025), 0.1875 spacing. Both 21.40 equality checks identify this phrase and would need ID selection in a consumer. | Bars 6, 9, 12, 15, 18, 24, 27, 28.5, 30, 31.5, 32.25, 33. Arrangement thresholds 9, 12, 21 and 33. Grid skips strictly between 20.34 and 21 and after 32.7. |
| [Melodies](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L414) | 21.40 (+0) | 6, 7.125, 7.5, 8.25, 9, 10.5, 11.25, 12, 14.25, 15, 17.25, 18. Then 22.5, 22.875, 23.625, 24, 24.75, 25.5, 27, 28.5, 29.25, 30, 31.125, 31.5, 33. Piano 33.09, 33.23. |
| [Percussion](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L465) | Drum and cymbal 21.40 (+0), crash and gong 21.39 (−0.010) | Deep hits 6, 9, 12, 15, 18, 24, 27, 28.5, 30, 31.5, 33. Other hits 7.14, 8.27, 10.14, 11.25, 11.63, 13.125, 13.5, 14.25, 14.62, 16.13, 16.50, 17.25, 17.625, 18.75, 19.125, 19.5, 19.87, 20.065, 20.25, 23.62, 25.125, 26.25, 26.625, 27.75, 28.13, 29.63, 31.13, 32.25, 32.63. Cymbals 6, 12, 15, 24, 27, 30, 33. Chimes 23.62. |
| [Air and flutter](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L538) | Both air bands 21.34 (−0.06) | Air preroll −0.2, −0.15 stays local to the score, then 3.2. Flutter 0.02, 1.8, 2.84, 4.61, 6.2, 9.66, 13.04, 21.02, 23.74, 25.15, 27.2, 30.04, 34.14. |
| [Pass centers](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L612) | None | Towers 8, 11, 14. Gate 19, 19.66, 20.31. Later passes 24.1, 25.38, 26.46, 28.27, 30.32. |
| [Gate and release](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L628) | Air swell 20.97 (−0.43), bass 21.40 (+0), noise swell 20.99 (−0.41) | Gate 14.98, 17.21. Other swells 4.3, 10.5, 13.21, 25.24, 31.54. |
| [Music bus](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L691) | 21.27, 21.40 (−0.13, 0) | 0, 5.8, 6.2, 20.50, 20.74, 34, 35.85 |
| [Reverb](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L696) | 21.35, 21.80 (−0.05, +0.40) | 0, 20.50, 20.92, project end 36 |
| [Mix](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L700) | 21.08, 21.36, 22.67 (−0.32, −0.04, +1.27) | 0, 6, 15, 18, 20.55, 23.8, 30, 32.89, 33, 35.9 |

The independent [master fade](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L708)
uses the [sine-squared envelope](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L33-L39)
with a 0.13 s attack from zero and a 1.62 s release ending at the last
sample (1,727,999 / 48,000 s). The fixed reverb automation instead has its
final knot at the exclusive 36 s boundary.

The score owns sample preroll, internal note offsets, impulse responses and
master processing. The automation keeps its linear interpolation. Moving knots
changes the slope of connections to adjacent fixed knots. Comparing unaffected
sounds before mastering requires a future score consumer.
