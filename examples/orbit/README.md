# Orbit

A 16:9 planet study at 30 fps. The shading function in [orbit.metal](orbit.metal) uses the sample time to move the light and cloud bands. The [host](main.cpp) supplies only the shader path, aspect ratio and frame rate.

Render a six-second silent clip from the repository root.

```sh
make build/orbit
mkdir -p output
./build/orbit 1280 0 180 4 - | ffmpeg -v error -y -f rawvideo -pix_fmt rgba \
  -s 1280x720 -framerate 30 -i pipe:0 -c:v libx264 -pix_fmt yuv420p output/Orbit.mp4
```
