#!/usr/bin/env python3
"""Counts the lines of code, specification and proof of each crate, for RESULTS.md.

  code   non-blank lines of src/*.rt that are not contract clauses (nor a lone `{`, which a
         body has on a line of its own only after a contract)
  spec   contract clauses in src/*.rt (requires, ensures, always, ghost fields) and the
         non-blank lines of specs/*.antt, leaving out specs/Lemmas.antt
  proof  non-blank lines of proofs/*.antt, lemmas/*.antt and specs/Lemmas.antt

Comments are counted with the file that they are in.

`interp` (the fast variant) holds copies of the files of `reference` (tools/sync_interp.sh keeps
them the same) and its own loop. Its row counts only its own lines: a line of a file of `interp`
is left out when the file of the same name in `reference` has the same line.
"""
import glob
from collections import Counter
import os
import sys

CRATES = ["u256", "keccak", "common", "host", "precompiles", "reference", "tx", "cli", "interp"]
CLAUSES = ("requires", "ensures", "always", "ghost ")


def nonblank(path):
    with open(path, encoding="utf-8") as f:
        return [line for line in f.read().split("\n") if line.strip()]


def own(path, root, crate):
    """The non-blank lines of the file; for `interp`, without those of the reference's file."""
    lines = nonblank(path)
    if crate != "interp":
        return [(line, True) for line in lines]
    twin = os.path.join(root, "reference", os.path.relpath(path, os.path.join(root, crate)))
    theirs = Counter(nonblank(twin)) if os.path.exists(twin) else Counter()
    out = []
    for line in lines:
        if theirs[line] > 0:
            theirs[line] -= 1
            out.append((line, False))
        else:
            out.append((line, True))
    return out


def split_source(lines):
    code = spec = 0
    depth = 0
    for line, counted in lines:
        text = line.strip()
        if depth > 0 or text.startswith(CLAUSES):
            spec += counted
            depth += text.count("{") - text.count("}")
            depth = max(depth, 0)
        elif text != "{":
            # A body's brace has a line of its own only after a contract: not counted.
            code += counted
    return code, spec


def count(lines):
    return sum(1 for _, counted in lines if counted)


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    print("| Crate | Lines of code | Lines of spec | Lines of proof |")
    print("|---|---:|---:|---:|")
    for crate in CRATES:
        code = spec = proof = 0
        for path in sorted(glob.glob(os.path.join(root, crate, "src", "*.rt"))):
            c, s = split_source(own(path, root, crate))
            code += c
            spec += s
        for path in sorted(glob.glob(os.path.join(root, crate, "specs", "**", "*.antt"), recursive=True)):
            if os.path.relpath(path, os.path.join(root, crate)) == os.path.join("specs", "Lemmas.antt"):
                proof += count(own(path, root, crate))
            else:
                spec += count(own(path, root, crate))
        for folder in ("proofs", "lemmas"):
            for path in sorted(glob.glob(os.path.join(root, crate, folder, "**", "*.antt"), recursive=True)):
                proof += count(own(path, root, crate))
        print(f"| {crate} | {code:,} | {spec:,} | {proof:,} |")


if __name__ == "__main__":
    main()
