#!/bin/sh
# What RESULTS.md says about the proof's trusted parts, counted from the tree:
# targets built without proofs, axioms, unsafe blocks, foreign functions, and the functions that
# carry a `requires` (each must be private to its crate: its callers prove the condition).
cd "$(dirname "$0")/.." || exit 1
# `interp` (the fast variant) stores only its own files, under interp/fast/; the rest of its crate
# is the files of `reference`, which its build copies (interp/BUILD.bazel), so they are counted
# once, under `reference`.
crates="u256 keccak common host precompiles reference interp tx cli"
echo "targets with proved = False:"
grep -n "proved *= *False" -B4 $(find $crates -name BUILD.bazel) BUILD.bazel 2>/dev/null | grep "name *=" || echo "  none"
echo "axioms (BUILD attribute or AnTT postulate/axiom):"
{ grep -rnE "axioms *=" $(find . -maxdepth 2 -name BUILD.bazel); grep -rnwE "postulate|axiom" --include=*.antt $crates; } | grep -c . 
echo "unsafe blocks:"
grep -rnwE "unsafe" --include=*.rt $crates | grep -vE "^\S+:[0-9]+:\s*//" | grep -c .
echo "foreign functions (extern):"
grep -rnwE "extern" --include=*.rt $crates | grep -vE "^\S+:[0-9]+:\s*//" | grep -c .
echo "functions with a requires:"
for f in $(grep -rlE "^\s*requires" --include=*.rt $crates); do
    awk -v f="$f" '/fn [a-z_0-9]+[(<]/ { line = $0 } /^[ \t]*requires/ { sub(/^[ \t]+/, "", line); print "  " f ": " line }' "$f"
done
echo "re-exports of them (must be none):"
grep -rnE "pub use .*(long_division|long_remainder|shl_small|shr_small|lane_at|last_block|word_at|next_word|[^_]step)" --include=*.rt $crates || echo "  none"
