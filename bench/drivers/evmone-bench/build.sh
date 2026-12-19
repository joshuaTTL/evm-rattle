#!/bin/bash
# Build evmone-bench against the evmone baseline build tree.
# Usage: bench/drivers/evmone-bench/build.sh [EVMONE_BUILD_DIR] [OUT_DIR]
#   EVMONE_BUILD_DIR  default ~/work/baselines/evmone/build
#   OUT_DIR           default bench/drivers/evmone-bench/build
set -e
cd "$(dirname "$0")"
EVMONE_SRC=~/work/baselines/evmone
EVMONE_BUILD="${1:-$EVMONE_SRC/build}"
OUT="${2:-build}"
cmake -S . -B "$OUT" -G Ninja -DEVMONE_SOURCE_DIR="$EVMONE_SRC" -DEVMONE_BUILD_DIR="$EVMONE_BUILD"
nice -n 10 cmake --build "$OUT" -j 8
ls -la "$OUT/evmone-bench"
