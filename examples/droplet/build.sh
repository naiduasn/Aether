#!/bin/sh
set -eu
mkdir -p build
clang++ -O3 -std=c++17 -Wall -Wextra -fobjc-arc examples/droplet/main.mm \
    -framework Metal -framework Foundation -o build/droplet
