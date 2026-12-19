#!/bin/bash
# Plants a bug, writes the answers again from the names that the changed code gives, builds, and
# puts the good text back.
cd ~/work/evm-rattle-l3fast || exit 1
d=~/work/scratch/l3fast
good=$d/good3.rt
cmp -s $good interp/fast/src/local.rt || { echo "local.rt is not the good text"; exit 1; }
cmp -s $d/FastRun.good3.antt interp/fast/proofs/FastRun.antt || { echo "FastRun.antt is not the good text"; exit 1; }
for n in "$@"; do
  arms=$d/arms.json
  if [ $n = 13 ]; then
    (cd $d && python3 gen2_bug13.py ~/work/evm-rattle-l3fast/interp/fast/src/local.rt arms_bug.json) ; arms=$d/arms_bug.json
  else
    python3 $d/bug.py $n $good interp/fast/src/local.rt
  fi
  python3 $d/bare.py interp/fast/proofs/FastRun.antt
  bazel run //interp:engine.dev --define=variant=fast -- --only local- > $d/bugs/bug$n.dev.log 2>&1
  python3 $d/ans_bug.py $d/bugs/bug$n.dev.log $arms $d/fixed.antt interp/fast/proofs/FastRun.antt
  bazel build //cli:evm-rattle --define=variant=fast --jobs 10 > $d/bugs/bug$n.again.log 2>&1
  code=$?
  echo "bug $n, answers written again: exit $code; errors: $(grep -c '^error' $d/bugs/bug$n.again.log)"
  grep -m3 '^error' -A7 $d/bugs/bug$n.again.log | cut -c1-300
  grep "^    goal" $d/bugs/bug$n.again.log | cut -c1-330 | head -5
  cp $good interp/fast/src/local.rt
  cp $d/FastRun.good3.antt interp/fast/proofs/FastRun.antt
done
git status --short
echo done
