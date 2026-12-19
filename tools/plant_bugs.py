#!/usr/bin/env python3
"""Plant bugs one at a time and record whether the proved build refuses each.

    plant_bugs.py --repo DIR --work DIR [--variants reference,fast] [--only NAME ...]
                  [--tests] [--out DIR] [--jobs N] [--list]

For each bug in BUGS: the tracked files of --repo are copied afresh into --work, the bug's edits
are applied there (each `old` text must occur exactly once in its function or file, or the bug
is reported as `not planted` and nothing is built), and for each variant

    bazel build //cli:evm-rattle [--define=variant=fast] --keep_going

is run in --work. A bug is `refused` when that build exits non-zero; the report keeps the exit
code, the number of error lines, the names of the goals left open, and the first error line, so
that a refusal by an open goal can be told from one where a hand-written answer no longer fits.
With --tests the unproved binary is also built from the bugged tree and the conformance suite is
run on it, to show what testing alone would have seen.

The tree in --repo is never changed. --work keeps its Bazel output base between bugs, so only
the crates that a bug touches are proved again.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time


def in_function(fn, old, new):
    """An edit inside the body of the function named `fn` (the text from its `fn` line to the
    next line that is just a closing brace at the function's indentation)."""
    return ("function", fn, old, new)


def in_file(old, new):
    return ("file", None, old, new)


# name, what it is, which level's contracts should see it, file, edits.
# The first ten are the ones the specification of this project lists.
BUGS = [
    ("add-carry", "a wrong carry in `add`", "L2", "u256/src/lib.rt", [
        in_function("carrying_add", "self.w2.carrying_add(other.w2, c1)", "self.w2.carrying_add(other.w2, c0)")]),
    ("mulmod-early", "`MULMOD` reducing early (the product taken modulo 2^256 first)", "L2", "u256/src/modular.rt", [
        in_function("mulmod", "        product.rem(z)\n", "        product.lo.rem(z)\n")]),
    ("slt-swapped", "a signed comparison swapped", "L2", "u256/src/signed.rt", [
        in_function("slt", "            return negative;\n", "            return !negative;\n")]),
    ("memory-gas", "an off-by-one in memory expansion gas", "L3", "reference/src/frame.rt", [
        in_function("memory_cost", "size_in_bytes.saturating_add(31) / 32", "size_in_bytes.saturating_add(32) / 32")]),
    ("stack-1025", "a stack limit of 1025", "L3", "reference/src/frame.rt", [
        in_function("push", "self.stack.len() >= 1024", "self.stack.len() >= 1025")]),
    ("jump-unchecked", "a missed jump-destination check", "L3", "reference/src/ops.rt", [
        in_function("jump", "    if !frame.is_jump_destination(target) {\n        return Err(Exit::Halt(HALT_INVALID_JUMP));\n    }\n", "")]),
    ("pop-order", "a pop in the wrong order (SUB's operands)", "L3", "reference/src/ops.rt", [
        in_function("sub", "x.sub(y)", "y.sub(x)")]),
    ("sar-fill", "a wrong `SAR` fill bit", "L2", "u256/src/signed.rt", [
        in_function("sar_bits", "return self.not().shr_bits(amount).not();", "return self.shr_bits(amount);")]),
    ("refund-kept", "a refund not rolled back on revert", "L4", "host/src/lib.rt", [
        in_function("revert", "        self.refund_added = to.refund_added;\n", "")]),
    ("cold-as-warm", "a cold access charged as warm", "L4", "reference/src/ops.rt", [
        in_function("account_access_gas", "if warm { WARM_ACCESS } else { COLD_ACCOUNT_ACCESS }", "if warm { WARM_ACCESS } else { WARM_ACCESS }")]),
]


def body_span(text, fn):
    """(start, end) of function `fn` in `text`: from its `fn NAME(` line to the closing brace."""
    m = re.search(r"^( *)(?:pub(?:\([a-z]+\))? )?fn %s[(<]" % re.escape(fn), text, re.M)
    if not m:
        return None
    indent = m.group(1)
    end = text.find("\n%s}\n" % indent, m.start())
    if end < 0:
        return None
    return m.start(), end + len(indent) + 3


def apply(work, path, edits):
    full = os.path.join(work, path)
    text = open(full).read()
    for kind, fn, old, new in edits:
        if kind == "function":
            span = body_span(text, fn)
            if span is None:
                return "function `%s` not found in %s" % (fn, path)
            a, b = span
            body = text[a:b]
            if body.count(old) != 1:
                return "text occurs %d times in `%s` of %s" % (body.count(old), fn, path)
            text = text[:a] + body.replace(old, new) + text[b:]
        else:
            if text.count(old) != 1:
                return "text occurs %d times in %s" % (text.count(old), path)
            text = text.replace(old, new)
    open(full, "w").write(text)
    return None


def run(cmd, cwd, log):
    start = time.time()
    with open(log, "w") as f:
        code = subprocess.call(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, shell=True)
    return code, time.time() - start


def read_log(log):
    errors, goals, first = 0, [], ""
    for line in open(log, errors="replace"):
        if line.startswith("error"):
            errors += 1
            if not first:
                first = re.sub(r"\s+", " ", line.strip())[:240]
        m = re.match(r"^    goal\s+(\S+)", line)
        if m:
            goals.append(m.group(1))
    return errors, goals, first


def fresh(repo, work):
    files = subprocess.check_output("git ls-files", cwd=repo, shell=True).decode().split("\n")
    files = [f for f in files if f and not f.startswith("bench/results/")]
    p = subprocess.Popen(["rsync", "-a", "--files-from=-", repo + "/", work + "/"], stdin=subprocess.PIPE)
    p.communicate("\n".join(files).encode())
    if p.returncode != 0:
        sys.exit("rsync failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo")
    ap.add_argument("--work")
    ap.add_argument("--variants", default="reference,fast")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--tests", action="store_true")
    ap.add_argument("--out", default="bench/results/planted")
    ap.add_argument("--jobs", type=int, default=16)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    if args.list:
        for name, what, level, path, _ in BUGS:
            print("%-16s %-3s %-24s %s" % (name, level, path, what))
        return
    repo, work = os.path.abspath(args.repo), os.path.abspath(args.work)
    out = os.path.join(repo, args.out)
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    variants = args.variants.split(",")
    commit = subprocess.check_output("git rev-parse --short HEAD", cwd=repo, shell=True).decode().strip()
    results = []
    for name, what, level, path, edits in BUGS:
        if args.only and name not in args.only:
            continue
        fresh(repo, work)
        entry = {"name": name, "what": what, "level": level, "file": path, "builds": {}}
        problem = apply(work, path, edits)
        if problem:
            entry["planted"] = False
            entry["problem"] = problem
            results.append(entry)
            print("%-16s NOT PLANTED: %s" % (name, problem), flush=True)
            continue
        entry["planted"] = True
        # A file that the fast variant shares is the same text in `interp/`: tools/sync_interp.sh
        # (if the repository has it) copies it there, as the build of the fast variant expects.
        if os.path.exists(os.path.join(work, "tools/sync_interp.sh")):
            subprocess.call("tools/sync_interp.sh", cwd=work, shell=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for variant in variants:
            define = "" if variant == "reference" else " --define=variant=%s" % variant
            log = os.path.join(out, "%s.%s.log" % (name, variant))
            code, seconds = run("bazel build //cli:evm-rattle%s --keep_going --jobs %d" % (define, args.jobs), work, log)
            errors, goals, first = read_log(log)
            entry["builds"][variant] = {
                "exit": code, "refused": code != 0, "seconds": round(seconds, 1),
                "error_lines": errors, "open_goals": sorted(set(goals)), "first_error": first}
            print("%-16s %-9s exit %d  errors %d  goals %d  %.0f s  %s" % (
                name, variant, code, errors, len(set(goals)), seconds, first[:100]), flush=True)
        if args.tests:
            log = os.path.join(out, "%s.unproved.log" % name)
            code, seconds = run("bazel build //cli:evm_rattle.unproved --jobs %d" % args.jobs, work, log)
            tests = {"build_exit": code}
            if code == 0:
                log2 = os.path.join(out, "%s.suite.log" % name)
                code2, _ = run("%s harness/run.py bazel-bin/cli/evm_rattle.unproved --jobs %d --quiet" % (
                    args.python, args.jobs), work, log2)
                line = [l for l in open(log2, errors="replace") if l.startswith("entries ")]
                tests["suite"] = line[-1].strip() if line else "no summary line (exit %d)" % code2
            entry["tests_alone"] = tests
            print("%-16s tests alone: %s" % (name, tests.get("suite", "unproved build exit %d" % code)), flush=True)
        results.append(entry)
    fresh(repo, work)
    report = {"commit": commit, "variants": variants, "bugs": results,
              "note": "refused = the proved build of the shipped binary exits non-zero with the bug planted"}
    json.dump(report, open(os.path.join(out, "planted.json"), "w"), indent=1)
    lines = ["# Planted bugs (tree at commit %s)" % commit, "",
             "Each bug is planted alone in a fresh copy of the tree and `bazel build //cli:evm-rattle` is run for each variant.",
             "", "| Bug | Level | File | " + " | ".join("%s build" % v for v in variants) + " | Open goals (first variant) |",
             "|---|---|---|" + "---|" * len(variants) + "---|"]
    for e in results:
        if not e["planted"]:
            lines.append("| %s | %s | `%s` | %s |  |" % (e["what"], e["level"], e["file"],
                         " | ".join("not planted" for _ in variants)))
            continue
        cells = []
        for v in variants:
            b = e["builds"][v]
            cells.append("refused (exit %d)" % b["exit"] if b["refused"] else "**accepted** (exit 0)")
        goals = e["builds"][variants[0]]["open_goals"]
        shown = ", ".join("`%s`" % g for g in goals[:3]) + (" and %d more" % (len(goals) - 3) if len(goals) > 3 else "")
        if not goals and e["builds"][variants[0]]["refused"]:
            shown = "none listed; first error: " + e["builds"][variants[0]]["first_error"][:120]
        lines.append("| %s | %s | `%s` | %s | %s |" % (e["what"], e["level"], e["file"], " | ".join(cells), shown))
    planted = [e for e in results if e["planted"]]
    refused = [e for e in planted if all(b["refused"] for b in e["builds"].values())]
    lines += ["", "Refused in every variant built: %d of %d planted." % (len(refused), len(planted))]
    open(os.path.join(out, "planted.md"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines[-1:]))


if __name__ == "__main__":
    main()
