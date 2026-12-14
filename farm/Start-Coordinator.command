#!/bin/zsh
set -eu
cd "${0:A:h:h}"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if (( $# == 0 )); then set -- en0 en1; fi
for interface in "$@"; do
    if address=$(ipconfig getifaddr "$interface"); then
        exec uv run --frozen --project farm python -m farm serve --bind "$address"
    fi
done
echo "No LAN address. Pass the active interface, e.g. en1, as the first argument."
exit 1
