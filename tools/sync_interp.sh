#!/bin/sh
# Copies the files that `interp` shares with `reference`: every source but `local.rt`, the specs
# and the proofs. `interp/src/local.rt` (the fast loop) is the one file of its own. Three shared
# files differ in one place each, and `interp` has proof files of its own for the fast loop
# (`proofs/Fast*.antt`, listed in its `proofs/Lib.antt` after `Run`):
#   src/frame.rt             the stack has its room from the start (`Vec::with_capacity(1024)`);
#                            this script writes that line
#   proofs/Invariants.antt   the records of the loops of `local.rt` (`local-run`, `local-plain`)
#   proofs/Run.antt          the answers for the goals of `local.rt` (`local-run-...`)
# The last two are never overwritten: copy the other paragraphs by hand when the reference's
# change. With `--check`, reports whether the files are what a copy would give; for the last two,
# whether they are the same apart from the paragraphs that name `local-run` or `local-plain`.
cd "$(dirname "$0")/.." || exit 1
status=0

# What `interp` holds for the file `reference/$1`.
shared() {
    case "$1" in
        proofs/Lib.antt)
            # The reference's modules, and after `Run` the modules that only the fast loop has
            # (`proofs/Fast*.antt`), as `interp/proofs/Lib.antt` lists them.
            own=$(grep "^pub mod Fast" interp/proofs/Lib.antt)
            awk -v own="$own" '{ print } $0 == "pub mod Run" && own != "" { print own }' "reference/$1"
            ;;
        src/frame.rt)
            sed 's|^            stack: Vec::new(),$|            // Room for the most items that it can hold, so that pushing never moves it.\n            stack: Vec::with_capacity(1024),|' "reference/$1"
            ;;
        *)
            cat "reference/$1"
            ;;
    esac
}

# The file without the paragraphs about the loops of `local.rt`.
without_loops() {
    awk 'BEGIN { RS = ""; ORS = "\n\n" } !/local-run|local-plain/' "$1"
}

names=$(cd reference && find src specs proofs -type f ! -path src/local.rt | sort)
for name in $names; do
    case "$name" in
        proofs/Invariants.antt | proofs/Run.antt)
            without_loops "reference/$name" > "interp/$name.reference"
            without_loops "interp/$name" | cmp -s - "interp/$name.reference" || { echo "interp/$name differs from reference outside the loops of local.rt"; status=1; }
            rm -f "interp/$name.reference"
            ;;
        *)
            if [ "$1" = "--check" ]; then
                shared "$name" | cmp -s - "interp/$name" || { echo "interp/$name differs from reference"; status=1; }
            else
                mkdir -p "$(dirname "interp/$name")"
                shared "$name" > "interp/$name.new" && mv "interp/$name.new" "interp/$name"
            fi
            ;;
    esac
done
# A file that only `interp` has, apart from `src/local.rt`, is not shared text.
for name in $(cd interp && find src specs proofs -type f ! -path src/local.rt | sort); do
    case "$name" in proofs/Fast*.antt) continue ;; esac
    [ -f "reference/$name" ] || { echo "interp/$name is not in reference"; status=1; }
done
grep -q "Vec::with_capacity(1024)" interp/src/frame.rt || { echo "interp/src/frame.rt: the stack capacity line is missing"; status=1; }
exit $status
