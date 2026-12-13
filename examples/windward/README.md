# Windward

A 36-second, 24 fps film rendered in one camera move. The shot begins at the copper compass on a folded wing, dives between towers and climbs through seven rotating rings. At sunrise, 112 more gliders join the flight.

![Windward sunrise](../../docs/windward.jpg)

## Rebuild the film

Run from the repository root on an Apple silicon Mac with the Xcode command line tools, FFmpeg with libx264 and AAC, Python 3 and uv.

```sh
make score
make preview
make film
python3 examples/windward/check-film.py output/Windward-4K.mp4 output/Windward.mp4
```

| Target | Output |
| --- | --- |
| `make score` | Downloads and verifies the samples in [samples.json](music/samples.json) and writes a 48 kHz stereo master to `examples/windward/music/score.wav` |
| `make preview` | `output/Windward-preview.mp4` at 960 × 402 with two shutter samples. Can run without a soundtrack |
| `make film` | `output/Windward-4K.mp4` at 3840 × 1608 with six shutter samples and `output/Windward.mp4` at 1920 × 804. Requires the soundtrack |

The film checker verifies video timestamps, frame count, changes between frames and alignment with the local audio master. It accepts any scored output including the preview.

## Explore the shot

- [flight.metal](flight.metal) sets the camera offset, roll and focal length. [flock.h](flock.h) supplies the fleet paths for each shutter sample.
- [paper.metal](paper.metal) intersects the folded triangles and shades the fibre grain and foil markings.
- [world.metal](world.metal) builds the sea, ridges, towers, rings and particles.
- [light.metal](light.metal), [sky.metal](sky.metal) and [vapor.metal](vapor.metal) control the sunrise, planet and cloud layer.
- [paths.cpp](paths.cpp) and [paths.py](paths.py) evaluate the camera and the three scored towers on the CPU, without Metal, for [spatial audio](music/README.md#hear-the-towers-pass).
- [The music project](music) contains the composition and sound design.

For a single frame of the gateway, use the following commands.

```sh
make build/windward
./build/windward 1920 445 446 6 - .52 | ffmpeg -v error -y \
  -f rawvideo -pix_fmt rgba -s 1920x804 -i pipe:0 -frames:v 1 gate.png
```
