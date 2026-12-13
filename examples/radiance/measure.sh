#!/bin/sh
# Run from the repository root with the NumPy environment active.
set -eu
shot=$1
py=${PYTHON:-python}
sh examples/droplet/build.sh
"$py" -u -m examples.radiance.baseline "$shot" > "$shot/baseline.log" 2>&1
"$py" examples/droplet/bench.py focus "$shot/old"
"$py" examples/droplet/report.py focus "$shot/old" >> "$shot/baseline.log"
"$py" -m examples.radiance.baseline "$shot" --view >> "$shot/baseline.log"
"$py" -u -m examples.radiance.proof "$shot" > "$shot/sweep.log" 2>&1
"$py" -u -m examples.radiance.maps "$shot" > "$shot/maps.log" 2>&1
echo 'spp treatment view_s filter_s' > "$shot/views.log"
for spp in 1024 256; do
  "$py" -m examples.radiance.proof "$shot" --encode "$spp" >> "$shot/views.log"
done
for mode in rgb guided; do
  "$py" -m examples.radiance.proof "$shot" --encode 1024 --treatment "$mode" >> "$shot/views.log"
done
ffmpeg -v error -xerror -y -i "$shot/old.mp4" -i "$shot/focus-1024.mp4" \
  -filter_complex 'vstack=shortest=1' -c:v libx264 -crf 16 -pix_fmt yuv420p \
  -movflags +faststart -x264-params colorprim=bt709:transfer=bt470m:colormatrix=bt709 "$shot/pair.mp4"
ffmpeg -v error -xerror -y -i "$shot/focus-1024.mp4" -vf 'select=eq(n\,24),scale=in_color_matrix=bt709:out_color_matrix=bt601' \
  -frames:v 1 -q:v 2 "$shot/drop.jpg"
"$py" -u -m examples.radiance.motion "$shot" > "$shot/motion.log" 2>&1
