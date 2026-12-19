#!/usr/bin/env python3
"""Checks that the fast variant (`interp`) is the plain one (`reference`) outside the loop inside
the frame, by construction: that `interp/` stores no file of the plain crate, and that its build
takes every one of them.

    tools/check_shared.py            reads the tree only
    tools/check_shared.py --built    also assembles the fast crate's files (`bazel build
                                     //interp:crate_files`, no proving) and compares each with
                                     the file that it is made from

Exits 0 and says "by construction" when all holds, 1 with the list of what does not.

What it checks, from `interp/BUILD.bazel`'s lists (SHARED_*, OWN_*):
- `interp/` holds only `BUILD.bazel`, notes (`*.md`) and the files under `fast/`, and those are
  exactly the OWN_* lists;
- every file of `reference/src`, `reference/specs`, `reference/proofs` is in a SHARED_* list (a
  genrule copies it), or is one of the two that a genrule edits (EDITED), or is one of the three
  of the loop, which the fast crate replaces with its own (LOOP);
- the lists name no file that is not there.
"""
import os
import re
import subprocess
import sys

# Made from the plain crate's file by one `sed` edit each (interp/BUILD.bazel: `frame`, `proof_modules`).
EDITED = {"src/frame.rt", "proofs/Lib.antt"}
# The loop inside the frame, its invariant and its answers: each crate has its own.
LOOP = {"src/local.rt", "proofs/Invariants/Local.antt", "proofs/Local.antt"}


def names(text, name):
    m = re.search(r"^%s = \[\n(.*?)^\]" % name, text, re.S | re.M)
    if not m:
        sys.exit("interp/BUILD.bazel: no list %s" % name)
    return re.findall(r'"([^"]+)"', m.group(1))


def files(folder):
    out = set()
    for d, _, fs in os.walk(folder):
        for f in fs:
            out.add(os.path.relpath(os.path.join(d, f), folder))
    return out


def main():
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    os.chdir(root)
    build = open("interp/BUILD.bazel").read()
    shared = {"%s/%s" % (folder, n)
              for folder, name in (("src", "SHARED_SOURCES"), ("specs", "SHARED_SPECS"), ("proofs", "SHARED_PROOFS"))
              for n in names(build, name)}
    own = {"%s/%s" % (folder, n)
           for folder, name in (("src", "OWN_SOURCES"), ("proofs", "OWN_PROOFS"))
           for n in names(build, name)}
    problems = []

    stored = files("interp")
    for f in sorted(stored):
        if f == "BUILD.bazel" or (f.endswith(".md") and "/" not in f):
            continue
        if not f.startswith("fast/"):
            problems.append("interp/%s: a file outside interp/fast/" % f)
        elif f[len("fast/"):] not in own:
            problems.append("interp/%s: not in OWN_SOURCES or OWN_PROOFS" % f)
    for f in sorted(own):
        if "fast/" + f not in stored:
            problems.append("interp/fast/%s: listed in interp/BUILD.bazel, and not there" % f)

    plain = {"%s/%s" % (folder, f) for folder in ("src", "specs", "proofs") for f in files("reference/" + folder)}
    for f in sorted(plain - shared - EDITED - LOOP):
        problems.append("reference/%s: not in a SHARED list of interp/BUILD.bazel" % f)
    for f in sorted((shared | EDITED | LOOP) - plain):
        problems.append("reference/%s: named for interp, and not there" % f)
    for f in sorted(shared & (EDITED | LOOP | own)):
        problems.append("%s: shared, and also edited or interp's own" % f)
    for f in sorted(LOOP - own):
        problems.append("interp/fast/%s: the fast crate has no file of its own for the loop" % f)

    if "--built" in sys.argv[1:] and not problems:
        code = subprocess.call(["bazel", "build", "//interp:crate_files"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if code != 0:
            problems.append("bazel build //interp:crate_files: exit %d" % code)
        else:
            def same(a, b):
                return open(a, "rb").read() == open(b, "rb").read()
            for f in sorted(shared):
                if not same("reference/" + f, "bazel-bin/interp/" + f):
                    problems.append("%s: the fast crate's file is not the plain crate's" % f)
            for f in sorted(own):
                if not same("interp/fast/" + f, "bazel-bin/interp/" + f):
                    problems.append("%s: the fast crate's file is not interp/fast's" % f)
            for f in sorted(EDITED):
                diff = subprocess.run(["diff", "reference/" + f, "bazel-bin/interp/" + f],
                                      stdout=subprocess.PIPE).stdout.decode()
                print("%s, edited by the build:" % f)
                print("".join("    %s\n" % line for line in diff.split("\n") if line), end="")
            print("compared in bazel-bin/interp: %d shared files the same as reference/'s, "
                  "%d own files the same as interp/fast/'s, %d edited" % (len(shared), len(own), len(EDITED)))

    for p in problems:
        print(p)
    if problems:
        sys.exit(1)
    print("by construction: interp/ stores none of the %d files of reference/{src,specs,proofs}; "
          "its build copies %d, edits %d (%s) and replaces %d with its own (%s); "
          "%d more files are its own (%s)" % (
              len(plain), len(shared), len(EDITED), ", ".join(sorted(EDITED)),
              len(LOOP), ", ".join(sorted(LOOP)), len(own - LOOP), ", ".join(sorted(own - LOOP))))


if __name__ == "__main__":
    main()
