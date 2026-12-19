#!/bin/bash
# Build revm-job with the flags revme was built with (see ~/baselines.sh):
# fat LTO, 1 codegen unit, target-cpu=native.
# Usage: bench/revm-job/build.sh [cargo -j N]   (default 8)
set -e
source ~/.cargo/env
cd "$(dirname "$0")"
REVM=../../../baselines/revm
# Start from revm's own lock file so that every shared dependency resolves to
# the version revme was built with.
if [ ! -f Cargo.lock ]; then
    cp "$REVM/Cargo.lock" Cargo.lock
fi
RUSTFLAGS="-C target-cpu=native" nice -n 10 cargo build -j "${1:-8}" --release
ls -la target/release/revm-job
