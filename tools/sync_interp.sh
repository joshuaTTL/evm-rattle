#!/bin/sh
# Copies the files that `interp` shares with `reference`: the sources but `run.rt`, the specs and
# the proofs. Two of them differ in one place each, which this script writes:
#   src/frame.rt             the stack has its room from the start (`Vec::with_capacity(1024)`)
#   proofs/Invariants.antt   the record for the loop of `run`, which is `interp`'s own
# `interp/src/run.rt` is the one file that this script leaves alone.
# With `--check`, only reports whether the files are what a copy would give.
cd "$(dirname "$0")/.." || exit 1
status=0

# What `interp` holds for the file `reference/$1`.
shared() {
    case "$1" in
        src/frame.rt)
            sed 's|^            stack: Vec::new(),$|            // Room for the most items that it can hold, so that pushing never moves it.\n            stack: Vec::with_capacity(1024),|' "reference/$1"
            ;;
        proofs/Invariants.antt)
            sed 's|^run-run = record { loop-frame = λ _. Unit {0}; loop-frame-measure = λ now. now.frame.gas_left }$|run-run = record { steps = λ _. Unit {0}; steps-measure = λ now. now.gas }|' "reference/$1"
            ;;
        *)
            cat "reference/$1"
            ;;
    esac
}

names=$(cd reference && find src specs proofs -type f ! -path src/run.rt | sort)
for name in $names; do
    if [ "$1" = "--check" ]; then
        shared "$name" | cmp -s - "interp/$name" || { echo "interp/$name differs from reference"; status=1; }
    else
        mkdir -p "$(dirname "interp/$name")"
        shared "$name" > "interp/$name.new" && mv "interp/$name.new" "interp/$name"
    fi
done
# A file that only `interp` has, apart from `src/run.rt`, is not shared text.
for name in $(cd interp && find src specs proofs -type f ! -path src/run.rt | sort); do
    [ -f "reference/$name" ] || { echo "interp/$name is not in reference"; status=1; }
done
# The two edits must have found their lines.
grep -q "Vec::with_capacity(1024)" interp/src/frame.rt || { echo "interp/src/frame.rt: the stack capacity line is missing"; status=1; }
grep -q "^run-run = record { steps = " interp/proofs/Invariants.antt || { echo "interp/proofs/Invariants.antt: the record for the fast loop is missing"; status=1; }
exit $status
