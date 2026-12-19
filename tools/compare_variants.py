#!/usr/bin/env python3
"""Runs every state-test job through two binaries and compares their whole answers: the exit
code and every byte of the result. For checking the fast variant against the reference.

usage: compare_variants.py BINARY_A BINARY_B [--fixtures DIR] [--jobs N] [--filter TEXT]
Exit code 0 when no job differs.
"""
import argparse
import os
import subprocess
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "harness"))

import convert  # noqa: E402
import evmfmt  # noqa: E402
import run as runner  # noqa: E402


def work(task):
    path, items, a, b, fork = task
    doc = runner._load(path)
    out = []
    for name, i, flag in items:
        test = doc[name]
        entry = test["post"][fork][i]
        eid = convert.entry_id(name, i)
        try:
            vouched = {1: True, 2: False}.get(flag)
            job = evmfmt.encode_job(convert.build_job(test, entry, vouched=vouched))
        except Exception as e:
            out.append((eid, "convert: %r" % (e,)))
            continue
        answers = []
        for binary in (a, b):
            p = subprocess.run([binary], input=job, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
            answers.append((p.returncode, p.stdout))
        if answers[0] != answers[1]:
            out.append((eid, "exit %d / %d, %d / %d bytes" % (answers[0][0], answers[1][0], len(answers[0][1]), len(answers[1][1]))))
        else:
            out.append((eid, None))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--fixtures", default=os.path.expanduser("~/work/fixtures/fixtures/state_tests/for_osaka"))
    ap.add_argument("--fork", default="Osaka")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--filter", default="")
    args = ap.parse_args()
    index = runner.build_index(args.fixtures, args.fork, args.jobs, None)
    by_file = {}
    for path, rel, name, i, flag in runner.select_entries(index, args.fixtures, args.filter, 0):
        by_file.setdefault(path, []).append((name, i, flag))
    tasks = [(path, items, args.a, args.b, args.fork) for path, items in by_file.items()]
    total = 0
    differing = []
    with Pool(args.jobs) as pool:
        for records in pool.imap_unordered(work, tasks):
            for eid, problem in records:
                total += 1
                if problem:
                    differing.append((eid, problem))
    for eid, problem in sorted(differing)[:50]:
        print("DIFF %s: %s" % (eid, problem))
    print("compared %d jobs: %d differ" % (total, len(differing)))
    sys.exit(1 if differing else 0)


main()
