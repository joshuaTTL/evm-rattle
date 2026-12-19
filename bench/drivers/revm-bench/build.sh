#!/bin/bash
# Build revm-bench with the flags the baseline revme was built with
# (~/baselines.sh): release, fat LTO, 1 codegen unit, target-cpu=native.
# Usage: bench/drivers/revm-bench/build.sh [cargo -j N] [more cargo arguments]   (default 8)
#   e.g. build.sh 8 --features asm-keccak --target-dir ~/work/scratch/revm-bench-asm-keccak
set -e
source ~/.cargo/env
cd "$(dirname "$0")"
REVM=../../../../baselines/revm
# Start from revm's own lock file so that every shared dependency resolves to
# the version revme was built with.
if [ ! -f Cargo.lock ]; then
    cp "$REVM/Cargo.lock" Cargo.lock
fi
JOBS="${1:-8}"
[ $# -gt 0 ] && shift
RUSTFLAGS="-C target-cpu=native" nice -n 10 cargo build -j "$JOBS" --release "$@"
