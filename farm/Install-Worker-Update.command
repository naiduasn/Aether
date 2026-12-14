#!/bin/zsh
set -eu
umask 077
cd "${0:A:h}"
payload="$PWD/.payload"
target="${1:-}"
if [[ -z $target ]]; then
    # Only suggest a registered sibling. Never start a different Mac's identity by guessing.
    candidates=(../*/device.key(N.))
    prompt='POSIX path of (choose folder with prompt "Select the ORIGINAL worker folder containing device.key (usually Aether-worker-02).")'
    if (( ${#candidates} == 1 )); then
        prompt='on run argv
            return POSIX path of (choose folder with prompt "Confirm the original worker folder containing device.key" default location (POSIX file (item 1 of argv)))
        end run'
        target=$(osascript -e "$prompt" "${candidates[1]:A:h}")
    else
        target=$(osascript -e "$prompt")
    fi
fi
target="${target:A}"
if [[ ! -s $target/device.key || ! -f $target/coordinator.pem || ! -d $target/farm || -L $target/farm ]]; then
    echo "No registered worker in $target. Select the original folder with device.key and coordinator.pem. A freshly extracted ZIP has no device key."
    exit 1
fi
cd "$payload"
if [[ ! -f $target/worker.json ]]; then
    if [[ ! -f server.json || ! -f coordinator.pem ]] || ! cmp -s coordinator.pem "$target/coordinator.pem"; then
        echo "Cannot restore worker.json. Export the update on the original coordinator."
        exit 1
    fi
    cp -n server.json "$target/worker.json"
    echo "Restored worker.json for the existing device key."
fi
# Replace only the shipped code. Leave the device key, invitation and CA untouched.
stage=$(mktemp -d "$target/.update.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/farm"
for file in farm/{__init__.py,worker.py,probe.py,probe.mm,render.py,transfer.py,upgrade.py} \
    Start-Worker.command Start-Render-Worker.command Prepare-Aether-Worker.command; do
    cp "$file" "$stage/$file"
    if [[ $file == *.command ]]; then chmod 700 "$stage/$file"; fi
done
for file in "$stage"/farm/* "$stage"/*.command; do
    mv -f "$file" "$target/${file#$stage/}"
done
rm -f -- "$target/.active-worker"
echo "Worker code updated. Registration preserved."
"$target/Prepare-Aether-Worker.command"
exec "$target/Start-Render-Worker.command"
