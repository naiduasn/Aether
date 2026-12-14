#!/bin/zsh
set -eu
cd "${0:A:h}"
if [[ ! -s worker.json || ! -s coordinator.pem ]]; then
    echo "Extract the complete enrollment ZIP before running setup."
    exit 1
fi
./Prepare-Aether-Worker.command
echo "Starting the render worker now. Keep this window open."
exec ./Start-Render-Worker.command "$@"
