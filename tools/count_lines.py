#!/usr/bin/env python3
"""Counts the lines of code, specification and proof of each crate, for RESULTS.md.

  code   non-blank lines of src/*.rt that are not contract clauses (nor a lone `{`, which a
         body has on a line of its own only after a contract)
  spec   contract clauses in src/*.rt (requires, ensures, always, ghost fields) and the
         non-blank lines of specs/*.antt, leaving out specs/Lemmas.antt
  proof  non-blank lines of proofs/*.antt, lemmas/*.antt and specs/Lemmas.antt

Comments are counted with the file that they are in.
"""
import glob
import os
import sys

CRATES = ["u256", "keccak", "common", "host", "precompiles", "reference", "tx", "cli", "interp"]
CLAUSES = ("requires", "ensures", "always", "ghost ")


def nonblank(path):
    with open(path, encoding="utf-8") as f:
        return [line for line in f.read().split("\n") if line.strip()]


def split_source(path):
    code = spec = 0
    depth = 0
    for line in nonblank(path):
        text = line.strip()
        if depth > 0 or text.startswith(CLAUSES):
            spec += 1
            depth += text.count("{") - text.count("}")
            depth = max(depth, 0)
        elif text != "{":
            # A body's brace has a line of its own only after a contract: not counted.
            code += 1
    return code, spec


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    print("| Crate | Lines of code | Lines of spec | Lines of proof |")
    print("|---|---:|---:|---:|")
    for crate in CRATES:
        code = spec = proof = 0
        for path in sorted(glob.glob(os.path.join(root, crate, "src", "*.rt"))):
            c, s = split_source(path)
            code += c
            spec += s
        for path in sorted(glob.glob(os.path.join(root, crate, "specs", "**", "*.antt"), recursive=True)):
            if os.path.relpath(path, os.path.join(root, crate)) == os.path.join("specs", "Lemmas.antt"):
                proof += len(nonblank(path))
            else:
                spec += len(nonblank(path))
        for folder in ("proofs", "lemmas"):
            for path in sorted(glob.glob(os.path.join(root, crate, folder, "**", "*.antt"), recursive=True)):
                proof += len(nonblank(path))
        print(f"| {crate} | {code:,} | {spec:,} | {proof:,} |")


if __name__ == "__main__":
    main()
