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
    --refresh|--refresh-engine|--cartoon) ;;
    "") ;;
    *) stop_setup "Usage: $0 [--check | --cartoon]" ;;
esac
[[ $(uname -sm) == "Darwin arm64" ]] || stop_setup "Run on an Apple silicon Mac in native mode."

stage=""
trap 'if [[ -n $stage && -d $stage ]]; then rm -rf -- "$stage"; fi' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
prepare_checkout() {
    local target=$1 repo=$2 url="https://github.com/naiduasn/$2.git" current branch latest
    if [[ ! -e $target && ! -L $target ]]; then
        [[ -z $mode || $mode == --cartoon ]] || stop_setup "Missing $target. Run Prepare-Aether-Worker.command."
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
rm -rf -- "$stage"
stage=""

if [[ $mode == --cartoon ]]; then
    # Opt-in cartoon tools: pinned Godot and ThorVG outside Git. A valid install makes no network call.
    cartoon_py() {
        PYTHONPATH="$engine:$engine/resonance/src" PYTHONNOUSERSITE=1 "$preview/bin/python" -B -m "$@"
    }
    godot_pin=$(sed -n 's/^GODOT_SHA256 = "\([0-9a-f]\{64\}\)".*/\1/p' director/cartoon_godot.py)
    [[ ${#godot_pin} == 64 ]] || stop_setup "Cannot read the Godot pin from $engine."
    godot_ok() {
        [[ -f $1/Contents/MacOS/Godot && -x $1/Contents/MacOS/Godot && ! -L $1 ]] &&
            [[ $(shasum -a 256 "$1/Contents/MacOS/Godot") == "$godot_pin "* ]] &&
            codesign --verify --deep --strict "$1" 2>/dev/null
    }
    app="$HOME/Applications/aether/Godot-4.7.1.app"
    if [[ -n ${AETHER_GODOT:-} ]]; then
        print "Using AETHER_GODOT=$AETHER_GODOT; the probe below verifies it."
    elif godot_ok "$app"; then
        print "Godot 4.7.1 verified at $app"
    else
        print "Installing Godot 4.7.1 into $app…"
        mkdir -p "${app:h}"
        stage=$(mktemp -d "${app:h}/.godot-install.XXXXXXXX")
        archive=${AETHER_GODOT_ZIP:-$stage/godot.zip}
        if [[ -z ${AETHER_GODOT_ZIP:-} ]]; then
            curl -fL --retry 2 --connect-timeout 30 -o "$archive" \
                https://github.com/godotengine/godot/releases/download/4.7.1-stable/Godot_v4.7.1-stable_macos.universal.zip ||
                stop_setup "Could not download Godot. Check the network and retry; $app was not changed."
        fi
        ditto -xk "$archive" "$stage/unpacked" || stop_setup "Could not unpack $archive."
        godot_ok "$stage/unpacked/Godot.app" ||
            stop_setup "The Godot archive does not match the pinned binary or its signature; $app was not changed."
        if [[ -e $app || -L $app ]]; then
            broken="$app.broken-$(date +%Y%m%d%H%M%S)-$$"
            mv "$app" "$broken"
            print "Moved the damaged copy aside to $broken"
        fi
        mv "$stage/unpacked/Godot.app" "$app"
        rm -rf -- "$stage"
        stage=""
        godot_ok "$app" || stop_setup "Godot changed after installation at $app."
    fi
    print "Checking ThorVG ${AETHER_THORVG_TARBALL:+from $AETHER_THORVG_TARBALL }(builds once, then reuses the verified build)…"
    cartoon_py director.cartoon_thorvg install ${AETHER_THORVG_TARBALL:+"$AETHER_THORVG_TARBALL"} ||
        stop_setup "ThorVG did not build. Read the compiler output above."
    cartoon_py director.cartoon_thorvg probe >/dev/null || stop_setup "ThorVG probe failed."
    print "Probing Godot drawing (a small window opens briefly)…"
    cartoon_py director.cartoon_godot probe >/dev/null || stop_setup "Godot could not draw. Run this from Terminal \
in a logged-in, unlocked session with a display (or dummy plug) attached and awake, not over SSH. Then retry."
    found=$(cartoon_py director.cartoon_backend available) || stop_setup "Cartoon backend discovery failed."
    for b in synthetic godot thorvg; do
        [[ $found == *"\"$b\": \""* ]] || stop_setup "Cartoon backend $b is not available: $found"
    done
    print "Cartoon backends ready: $found"
    if [[ -n ${AETHER_GODOT:-}${AETHER_THORVG_HOME:-} ]]; then
        print "AETHER_GODOT or AETHER_THORVG_HOME is set here. A worker started from Finder will not see it; start it from this shell."
    fi
    print "Keep the display awake while the worker runs (for example: caffeinate -dis in another Terminal)."
fi
print "Prerequisites verified. Stop the old worker with Control-C."
if [[ -z ${AETHER_ENGINE:-} && -z ${AETHER_LIBRARY:-} ]]; then
    print "Open Start-Render-Worker.command in your worker folder."
else
    print "From the worker folder run:"
    print -r -- "AETHER_ENGINE=${(q)engine} AETHER_LIBRARY=${(q)library} ./Start-Render-Worker.command"
fi
