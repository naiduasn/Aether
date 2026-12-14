#!/bin/zsh
# Refresh both trusted main branches without resetting local commits or edits.
set -eu
setopt pipefail
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
unset VIRTUAL_ENV PYTHONHOME PYTHONPATH UV_PROJECT_ENVIRONMENT
engine="${AETHER_ENGINE:-$HOME/codebase/Aether}"
library="${AETHER_LIBRARY:-$HOME/codebase/aether-library}"
check_only=0

stop_setup() {
    print -u2 -- "Setup incomplete. $*"
    exit 1
}
case "${1:-}" in
    --check) check_only=1 ;;
    --refresh|--refresh-engine) ;;
    "") ;;
    *) stop_setup "Usage: $0 [--check]" ;;
esac
[[ $(uname -sm) == "Darwin arm64" ]] || stop_setup "Run on an Apple silicon Mac in native mode."

stage=""
trap 'if [[ -n $stage && -d $stage ]]; then rm -rf -- "$stage"; fi' EXIT
prepare_checkout() {
    local target=$1 repo=$2 url="https://github.com/naiduasn/$2.git" current branch latest
    if [[ ! -e $target && ! -L $target ]]; then
        [[ -z $mode ]] || stop_setup "Missing $target. Run Prepare-Aether-Worker.command."
        mkdir -p "${target:h}"
        stage=$(mktemp -d "${target:h}/.aether-install.XXXXXXXX")
        git clone --branch main --single-branch --depth=1 --no-tags "$url" "$stage"
        mv "$stage" "$target"
        stage=""
    fi
    [[ $(git -C "$target" rev-parse --show-toplevel) == ${target:A} ]] ||
        stop_setup "$target is not the root of a Git checkout."
    current=$(git -C "$target" rev-parse HEAD)
    branch=$(git -C "$target" branch --show-current)
    [[ $branch == main || -z $branch ]] ||
        stop_setup "Preserved $branch in $target. Use a dedicated main checkout."
    if (( check_only )); then
        latest=$(git ls-remote --exit-code "$url" refs/heads/main)
        [[ $current == ${latest%%[[:space:]]*} ]] || stop_setup "$repo is behind or differs from main."
    else
        git -C "$target" fetch --no-tags "$url" refs/heads/main
        latest=$(git -C "$target" rev-parse FETCH_HEAD)
        if [[ $current != $latest ]]; then
            [[ -z $(git -C "$target" status --porcelain) ]] ||
                stop_setup "Preserved local changes in $target. Use a clean checkout."
            git -C "$target" merge-base --is-ancestor "$current" "$latest" ||
                stop_setup "Cannot fast-forward $repo. Preserved the current checkout."
            git -C "$target" merge --ff-only "$latest"
        fi
    fi
    print "$repo main: $(git -C "$target" rev-parse HEAD)"
}

print "Checking Apple developer tools…"
if ! xcode-select -p >/dev/null 2>&1; then
    if (( ! check_only )); then xcode-select --install || true; fi
    stop_setup "Finish installing the developer tools and run this script again."
fi
mode=${1:-}
prepare_checkout "$engine" Aether
[[ $mode != --refresh-engine ]] || exit 0
prepare_checkout "$library" aether-library
[[ $mode != --refresh ]] || exit 0
for tool in clang++ make git; do
    "$tool" --version >/dev/null || stop_setup "Open Xcode and finish its first-launch setup."
done
if ! xcrun -sdk macosx metal --version >/dev/null 2>&1; then
    (( ! check_only )) || stop_setup "Missing Xcode Metal toolchain."
    print "Installing Apple's Metal toolchain…"
    xcodebuild -downloadComponent metalToolchain ||
        stop_setup "Open full Xcode, finish setup and install Metal Toolchain under Settings > Components."
fi
xcrun -sdk macosx metal --version || stop_setup "Check the Xcode selected by xcode-select."
print '#include <metal_stdlib>\nkernel void check() {}' |
    xcrun -sdk macosx metal -std=metal3.0 -x metal -c - -o /dev/null ||
    stop_setup "Metal shader compilation failed."

for tool in uv ffmpeg; do
    if ! command -v "$tool" >/dev/null || [[ "$tool" == ffmpeg && ! -x ${commands[ffprobe]:-} ]]; then
        (( ! check_only )) || stop_setup "Missing $tool."
        command -v brew >/dev/null || stop_setup "Install Homebrew or provide $tool on PATH, then retry."
        brew install "$tool" || stop_setup "Homebrew could not install $tool."
        rehash
    fi
done
uv --version
ffprobe -version >/dev/null || stop_setup "Missing FFprobe."
encoders=$(ffmpeg -hide_banner -encoders)
for codec in libx264 libx265 aac alac; do
    [[ "$encoders" == *" $codec "* ]] || stop_setup "Use an FFmpeg build with $codec."
done
formats=$(ffmpeg -hide_banner -h encoder=libx264 2>&1)
[[ "$formats" == *yuv420p10le* ]] || stop_setup "Install libx264 with 10-bit support."

[[ -f $engine/director/preview.py && -f $library/tools/aetherlib.py ]] ||
    stop_setup "Missing Director or Library tools."
[[ -z $(git -C "$engine" status --porcelain -- engine director examples resonance/src resonance/uv.lock resonance/pyproject.toml Makefile) ]] ||
    stop_setup "Render sources changed in $engine. Use a clean checkout."
[[ -z $(git -C "$library" status --porcelain -- tools) ]] || stop_setup "Library tools changed in $library."

cd "$engine"
preview="$engine/resonance/.venv"
linear="$engine/build/linear"
check_python() {
    "$1/bin/python" -I -c 'import sys; sys.exit(sys.version_info[:3] != (3,12,9))'
}
check_preview() {
    "$preview/bin/python" -I -c 'import resonance,numpy,scipy,soundfile,sys; sys.exit((numpy.__version__,scipy.__version__,soundfile.__version__) != ("2.5.5","1.18.1","0.14.0"))'
}
check_linear() {
    "$linear/bin/python" -I -c 'import numpy,OpenEXR,PIL,sys; sys.exit((numpy.__version__,OpenEXR.__version__,PIL.__version__) != ("2.5.5","3.5.5","13.0.0"))'
}
for envdir in "$preview" "$linear"; do
    if [[ -e $envdir || -L $envdir ]]; then
        [[ ! -L $envdir && -f $envdir/pyvenv.cfg ]] && check_python "$envdir" ||
            stop_setup "Preserved incompatible environment $envdir. Expected a Python 3.12.9 venv."
    fi
done
if ! check_preview 2>/dev/null; then
    (( ! check_only )) || stop_setup "Missing Resonance environment."
    print "Installing Python 3.12.9 and locked Resonance dependencies…"
    UV_PROJECT_ENVIRONMENT="$preview" uv sync --frozen --inexact --no-dev --python 3.12.9 --project resonance
fi
if ! check_linear 2>/dev/null; then
    (( ! check_only )) || stop_setup "Missing production environment."
    print "Installing production dependencies…"
    if [[ ! -d $linear ]]; then
        mkdir -p build
        uv venv --python 3.12.9 "$linear"
    fi
    uv pip install --python "$linear/bin/python" --only-binary :all: numpy==2.5.5 OpenEXR==3.5.5 pillow==13.0.0
fi
check_python "$preview" && check_preview || stop_setup "Resonance import check failed."
check_python "$linear" && check_linear || stop_setup "Production import check failed."
print "Checking the Library and production plan…"
stage=$(mktemp -d "${TMPDIR:-/tmp}/aether-check.XXXXXXXX")
"$preview/bin/python" -B -m director.preview "$library" "$library/fixtures/after-the-rain.json" \
    "$stage" --check
"$linear/bin/python" -B -m examples.integration.recovery --plan >/dev/null
print "Prerequisites verified. Stop the old worker with Control-C."
if [[ -z ${AETHER_ENGINE:-} && -z ${AETHER_LIBRARY:-} ]]; then
    print "Open Start-Render-Worker.command in your worker folder."
else
    print "From the worker folder run:"
    print -r -- "AETHER_ENGINE=${(q)engine} AETHER_LIBRARY=${(q)library} ./Start-Render-Worker.command"
fi
