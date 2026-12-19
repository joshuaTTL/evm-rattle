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


def in_arm(op, old, new):
    """An edit inside the arm of the fast loop for the opcode `op` (written as in the source,
    for example "0x01"): the text from `            OP => {` to the arm's closing brace."""
    return ("arm", op, old, new)


def before_arm(op, new):
    """New text put in front of the arm for the opcode `op`."""
    return ("before-arm", op, None, new)


FAST = "interp/fast/src/local.rt"
SLOAD_ARM = """            0x54 => {
                let len = frame.stack.len();
                if gas >= 100 && len >= 1 && len <= LIMIT {
                    put_1(&mut frame.stack, len, U256::ZERO);
                    gas -= 100;
                    pc += 1;
                    continue;
                }
            }
"""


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
    # Bugs in the fast variant's own loop (its arms do the common instructions in place). The
    # reference variant does not have this file, so only the fast variant is built for them.
    ("fast-add-gas", "fast loop: the ADD arm charging 2", "L3", FAST, [
        in_arm("0x01", "gas -= VERY_LOW;", "gas -= BASE;")]),
    ("fast-sub-order", "fast loop: the SUB arm with its operands swapped", "L3", FAST, [
        in_arm("0x03", "x.sub(y)", "y.sub(x)")]),
    ("fast-lt-gt", "fast loop: the LT arm computing GT", "L3", FAST, [
        in_arm("0x10", "x.lt(y)", "y.lt(x)")]),
    ("fast-dup-deeper", "fast loop: the DUP1 arm copying the item one deeper", "L3", FAST, [
        in_arm("0x80", "len - 1 - 0", "len - 1 - 1")]),
    ("fast-swap-deeper", "fast loop: the SWAP1 arm swapping with the item one deeper", "L3", FAST, [
        in_arm("0x90", "swap_items(&mut frame.stack, len, 1)", "swap_items(&mut frame.stack, len, 2)")]),
    ("fast-push2-pc", "fast loop: the PUSH2 arm advancing the counter one short", "L3", FAST, [
        in_arm("0x61", "pc = end;", "pc = end - 1;")]),
    ("fast-mstore-offset", "fast loop: the MSTORE arm writing at offset + 1", "L3", FAST, [
        in_arm("0x52", "holds_word(&frame.memory, start)", "holds_word(&frame.memory, start + 1)"),
        in_arm("0x52", "let value = item(&frame.stack, len - 2);\n                            write_word(&mut frame.memory, start, value);",
               "let value = item(&frame.stack, len - 2);\n                            write_word(&mut frame.memory, start + 1, value);")]),
    ("fast-growth-free", "fast loop: the MSTORE arm growing the memory without paying for it", "L3", FAST, [
        in_arm("0x52", "gas = gas - VERY_LOW - cost;", "gas = gas - VERY_LOW;")]),
    ("fast-mload-cover", "fast loop: the MLOAD arm not checking that the memory covers the word", "L3", FAST, [
        in_arm("0x51", "if frame.size_with(size, start, 32) == size {", "if frame.size_with(size, start, 32) >= size {")]),
    ("fast-no-writeback", "fast loop: the locals not written back before the plain path", "L3", FAST, [
        in_file("        frame.pc = pc;\n        frame.gas_left = gas;\n        if ops::asks_host(op) {", "        if ops::asks_host(op) {")]),
    ("fast-sload-arm", "fast loop: an arm for SLOAD, which asks the host, pushing zero", "L3", FAST, [
        before_arm("0x56", SLOAD_ARM)]),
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
        if kind in ("arm", "before-arm"):
            a = text.find("            %s => {\n" % fn)
            b = text.find("\n            }\n", a)
            if a < 0 or b < 0:
                return "arm `%s` not found in %s" % (fn, path)
            b += len("\n            }\n")
            if kind == "before-arm":
                text = text[:a] + new + text[a:]
                continue
            body = text[a:b]
            if body.count(old) != 1:
                return "text occurs %d times in arm `%s` of %s" % (body.count(old), fn, path)
            text = text[:a] + body.replace(old, new) + text[b:]
        elif kind == "function":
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
    ap.add_argument("--check", action="store_true",
                    help="only see that every bug's edits apply to the tree in --repo; builds nothing")
    args = ap.parse_args()
    if args.list:
        for name, what, level, path, _ in BUGS:
            print("%-16s %-3s %-24s %s" % (name, level, path, what))
        return
    if args.check:
        import shutil
        import tempfile
        repo = os.path.abspath(args.repo)
        bad = 0
        for name, what, level, path, edits in BUGS:
            with tempfile.TemporaryDirectory() as scratch:
                os.makedirs(os.path.dirname(os.path.join(scratch, path)), exist_ok=True)
                shutil.copy(os.path.join(repo, path), os.path.join(scratch, path))
                problem = apply(scratch, path, edits)
            print("%-18s %s" % (name, "applies" if not problem else "DOES NOT APPLY: " + problem))
            bad += 1 if problem else 0
        sys.exit(1 if bad else 0)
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
        # Nothing to do for the fast variant: its build takes the files of `reference/` itself
        # (interp/BUILD.bazel), so a bug planted in a shared file is in both variants.
        for variant in variants:
            if path.startswith("interp/") and variant != "fast":
                continue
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
            if v not in e["builds"]:
                cells.append("not in this variant")
                continue
            b = e["builds"][v]
            cells.append("refused (exit %d)" % b["exit"] if b["refused"] else "**accepted** (exit 0)")
        first = [v for v in variants if v in e["builds"]][0]
        goals = e["builds"][first]["open_goals"]
        shown = ", ".join("`%s`" % g for g in goals[:3]) + (" and %d more" % (len(goals) - 3) if len(goals) > 3 else "")
        if not goals and e["builds"][first]["refused"]:
            shown = "none listed; first error: " + e["builds"][first]["first_error"][:120]
        lines.append("| %s | %s | `%s` | %s | %s |" % (e["what"], e["level"], e["file"], " | ".join(cells), shown))
    planted = [e for e in results if e["planted"]]
    refused = [e for e in planted if all(b["refused"] for b in e["builds"].values())]
    lines += ["", "Refused in every variant built: %d of %d planted." % (len(refused), len(planted))]
    open(os.path.join(out, "planted.md"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines[-1:]))


if __name__ == "__main__":
    main()
