#!/bin/bash
# Step 10 of the spec: the final measurements, each from the proved O3 binaries that a clean
# tree builds. Run in the main repository, at the commit to be measured, with a clean work tree:
#
#   tools/final.sh build conformance fuzz bench heldout plant audit
#
# Phases can be given one at a time; each writes under bench/results/final/ and prints the lines
# that RESULTS.md quotes. The binaries go to dist/.
#
#   build        fresh clone of HEAD in $CLEAN with its own Bazel output base; proved build of the
#                reference variant, `bazel clean`, proved build of the fast variant; times, sizes
#   conformance  the Osaka state tests on each binary, and the two compared entry by entry
#   fuzz         the differential check against revm: $FUZZ_COUNT cases on the fast binary, the
#                reference binary required to give the same bytes
#   bench        the timings of the eleven workloads (run it on a quiet machine)
#   heldout      the two held-out workloads (only after the last optimisation)
#   plant        the planted bugs, each built by the proved build in a scratch tree
#   audit        tools/audit.sh, tools/check_shared.py --built, tools/count_lines.py
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
out=$repo/bench/results/final
dist=$repo/dist
py=${PY:-$HOME/work/venv/bin/python}
clean=${CLEAN:-$HOME/work/final-tree}
fuzz_count=${FUZZ_COUNT:-120000}
fuzz_seed=${FUZZ_SEED:-20261220}
runs=${RUNS:-15}
core=${CORE:-12}
jobs=${JOBS:-24}
mkdir -p "$out" "$dist"
cd "$repo"

phase_build() {
    if [ -n "$(git status --porcelain)" ]; then
        echo "the work tree is not clean; commit first" >&2
        exit 1
    fi
    local commit base
    commit=$(git rev-parse HEAD)
    if [ -d "$clean" ]; then
        (cd "$clean" && timeout 120 bazel shutdown >/dev/null 2>&1 || true)
        base=$HOME/.cache/bazel/_bazel_$USER/$(echo -n "$clean" | md5sum | cut -d" " -f1)
        if [ -d "$base" ]; then chmod -R u+w "$base"; rm -rf "$base"; fi
        rm -rf "$clean"
    fi
    git clone -q "$repo" "$clean"
    cd "$clean"
    {
        echo "commit $commit"
        echo "clean tree $clean (git clone of the commit, new Bazel output base)"
        echo "bazel $(bazel --version)"
    } > "$out/build.txt"
    for variant in reference fast; do
        local define=""
        if [ "$variant" = fast ]; then
            bazel clean >/dev/null 2>&1
            define="--define=variant=fast"
        fi
        local start end code
        start=$(date +%s)
        set +e
        bazel build //cli:evm-rattle $define ${BAZEL_JOBS:+--jobs $BAZEL_JOBS} > "$out/build-$variant.log" 2>&1
        code=$?
        set -e
        end=$(date +%s)
        echo "$variant: bazel build //cli:evm-rattle $define  exit $code  $((end - start)) s" | tee -a "$out/build.txt"
        if [ "$code" != 0 ]; then
            tail -30 "$out/build-$variant.log"
            exit 1
        fi
        cp -f bazel-bin/cli/bin/evm-rattle "$dist/evm-rattle-$variant"
        chmod 755 "$dist/evm-rattle-$variant"
        echo "$variant: $(stat -c %s "$dist/evm-rattle-$variant") bytes  sha256 $(sha256sum "$dist/evm-rattle-$variant" | cut -d" " -f1)" | tee -a "$out/build.txt"
        echo "$variant: lines starting with error in the build log: $(grep -c "^error" "$out/build-$variant.log" || true)" | tee -a "$out/build.txt"
    done
    cd "$repo"
    (cd "$dist" && sha256sum evm-rattle-reference evm-rattle-fast > SHA256SUMS)
}

phase_conformance() {
    for variant in fast reference; do
        set +e
        "$py" harness/run.py "$dist/evm-rattle-$variant" --jobs "$jobs" --quiet \
            --report "$out/conformance-$variant.json" > "$out/conformance-$variant.txt" 2>&1
        echo "exit $?" >> "$out/conformance-$variant.txt"
        set -e
        echo "$variant: $(grep '^entries' "$out/conformance-$variant.txt")  ($(tail -1 "$out/conformance-$variant.txt"))"
    done
    "$py" tools/compare_variants.py "$dist/evm-rattle-fast" "$dist/evm-rattle-reference" --jobs "$jobs" \
        > "$out/compare-variants.txt" 2>&1 || true
    tail -1 "$out/compare-variants.txt"
}

phase_fuzz() {
    set +e
    "$py" harness/fuzz.py "$dist/evm-rattle-fast" --also "$dist/evm-rattle-reference" \
        --count "$fuzz_count" --seed "$fuzz_seed" --jobs "$jobs" --out "$out/fuzz" --quiet \
        > "$out/fuzz.txt" 2>&1
    echo "exit $?" >> "$out/fuzz.txt"
    set -e
    grep '^fuzz:' "$out/fuzz.txt"
    tail -1 "$out/fuzz.txt"
}

phase_bench() {
    uptime > "$out/bench-load.txt"
    "$py" bench/run_bench.py --label "final-$(git rev-parse --short HEAD)" \
        --evm-rattle "fast=$dist/evm-rattle-fast" --evm-rattle "reference=$dist/evm-rattle-reference" \
        --runs "$runs" --core "$core" --out "$out/bench" > "$out/bench.txt" 2>&1
    uptime >> "$out/bench-load.txt"
    grep -A8 '^## Geometric mean' "$out/bench.txt"
}

phase_heldout() {
    uptime > "$out/heldout-load.txt"
    "$py" bench/run_bench.py --label "final-heldout-$(git rev-parse --short HEAD)" --heldout \
        --evm-rattle "fast=$dist/evm-rattle-fast" --evm-rattle "reference=$dist/evm-rattle-reference" \
        --runs "$runs" --core "$core" --out "$out/bench-heldout" > "$out/bench-heldout.txt" 2>&1
    uptime >> "$out/heldout-load.txt"
    grep -A8 '^## Geometric mean' "$out/bench-heldout.txt"
}

phase_plant() {
    set +e
    python3 tools/plant_bugs.py --repo "$repo" --work "$HOME/work/plant-work" --jobs "$jobs" \
        --out "$out/planted" > "$out/planted.txt" 2>&1
    echo "exit $?" >> "$out/planted.txt"
    set -e
    grep '^Refused' "$out/planted.txt"
    tail -1 "$out/planted.txt"
}

phase_audit() {
    tools/audit.sh > "$out/audit.txt" 2>&1 || true
    python3 tools/check_shared.py --built > "$out/shared.txt" 2>&1 || true
    python3 tools/count_lines.py . > "$out/lines.txt" 2>&1 || true
    tail -3 "$out/shared.txt"
    tail -12 "$out/lines.txt"
}

for phase in "$@"; do
    echo "==== $phase  $(date -u +%H:%M:%S)"
    "phase_$phase"
done
echo "==== done  $(date -u +%H:%M:%S)"
