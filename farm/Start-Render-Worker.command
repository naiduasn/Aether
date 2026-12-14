#!/bin/zsh
set -eu
cd "${0:A:h}"
engine="${AETHER_ENGINE:-$HOME/codebase/Aether}"
library="${AETHER_LIBRARY:-$HOME/codebase/aether-library}"
if [[ ! -f "$engine/director/preview.py" || ! -f "$library/tools/aetherlib.py" ]]; then
    echo "Set AETHER_ENGINE and AETHER_LIBRARY to your trusted local checkouts."
    exit 1
fi
exec "./Start-Worker.command" --engine "$engine" --library "$library" "$@"
