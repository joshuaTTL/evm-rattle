#!/bin/bash
# Plants each bug in turn, builds, records the verdict, and puts the good text back.
cd ~/work/evm-rattle-l3fast || exit 1
good=~/work/scratch/l3fast/good3.rt
out=~/work/scratch/l3fast/bugs
mkdir -p $out
cmp -s $good interp/fast/src/local.rt || { echo "local.rt is not the good text"; exit 1; }
for n in "$@"; do
  python3 ~/work/scratch/l3fast/bug.py $n $good interp/fast/src/local.rt || { echo "bug $n: not planted"; cp $good interp/fast/src/local.rt; continue; }
  bazel build //cli:evm-rattle --define=variant=fast --jobs 10 > $out/bug$n.log 2>&1
  code=$?
  echo "bug $n: exit $code; errors: $(grep -c '^error' $out/bug$n.log); diff lines: $(diff $good interp/fast/src/local.rt | grep -c '^[<>]')"
  grep -m2 '^error' -A6 $out/bug$n.log | cut -c1-260
  cp $good interp/fast/src/local.rt
done
cmp -s $good interp/fast/src/local.rt && echo "restored"
git status --short
