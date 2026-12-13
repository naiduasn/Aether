#!/bin/zsh
set -euo pipefail
cd "${0:A:h}/../.."
mkdir -p output
case "${1:-preview}" in
    preview) width=960; height=402; samples=2; name=Windward-preview ;;
    film) width=3840; height=1608; samples=6; name=Windward-4K ;;
    *) print -u2 'Usage: render.zsh [preview|film]'; exit 2 ;;
esac
score=examples/windward/music/score.wav
typeset -a sound
if [[ -f $score ]]; then
    sound=(-i "$score" -map 0:v -map 1:a -c:a aac -b:a 320k)
elif [[ $name == Windward-4K ]]; then
    print -u2 'Run make score first to build the soundtrack.'
    exit 1
else
    print -u2 'Rendering a silent preview. Run make score to include audio.'
    sound=(-an)
fi

./build/windward "$width" 0 864 "$samples" - .52 | \
  ffmpeg -loglevel error -y -f rawvideo -pixel_format rgba -video_size "${width}x${height}" \
    -framerate 24 -i pipe:0 "${sound[@]}" \
    -vf 'scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p' \
    -color_primaries bt709 -colorspace bt709 -color_trc bt709 -c:v libx264 -preset fast \
    -crf 15 -g 48 -movflags +faststart -metadata title=Windward "output/$name.mp4"
if [[ $name == Windward-4K ]]; then
    ffmpeg -loglevel error -y -i output/Windward-4K.mp4 -vf 'scale=1920:804:flags=lanczos+accurate_rnd' \
      -c:v libx264 -crf 16 -preset fast -g 48 -c:a copy -movflags +faststart output/Windward.mp4
fi
