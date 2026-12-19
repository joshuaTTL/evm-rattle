#!/bin/sh
# Copies the files that `interp` shares word for word with `reference`.
# With `--check`, only reports whether they are the same.
cd "$(dirname "$0")/.." || exit 1
status=0
for name in lib.rt address.rt ops.rt system.rt; do
    if [ "$1" = "--check" ]; then
        cmp -s "reference/src/$name" "interp/src/$name" || { echo "interp/src/$name differs from reference"; status=1; }
    else
        cp "reference/src/$name" "interp/src/$name"
    fi
done
exit $status
