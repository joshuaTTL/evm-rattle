#!/usr/bin/env python3
"""Differential fuzzer: an interpreter binary against revm.

    fuzz.py BINARY [--also BINARY2] --count N --seed S --jobs J --out DIR

Every case is a job (docs/FORMAT.md) built by one of two generators
(fuzzgen.py): even case numbers are random programs, odd case numbers are
real fixture jobs with mutated bytecode. The job goes to BINARY (one process
per job) and to the oracle, revm, through bench/revm-job in batch mode.

Verdict of a case, in this order:

  error       a side crashed, timed out, exited with a code that does not
              belong to its status, wrote something that is not a result, or
              answered MALFORMED (every generated job is well-formed).
  internal    BINARY answered UNSUPPORTED with reason `internal-fault`: a
  fault       check inside the interpreter that cannot fail did fail. That is
              not "out of scope" but a wrong answer: counted as a mismatch,
              under the signature `internal-fault`, and saved like one.
  unsupported a side answered UNSUPPORTED with any other reason: counted per
              side and reason, not compared.
  mismatch    status, gas_used or output differ. REJECTED on both sides is a
              match whatever the reasons; REJECTED on one side only is a
              status mismatch.
  extended    status, gas and output agree but the logs or the post-state
              accounts differ.
  known       a mismatch or extended mismatch in which the Osaka executable
              specification, run on that very job (specrun.py), gives exactly
              BINARY's answer, and which fits a named class of
              KNOWN_REVM_DEVIATIONS: revm, not BINARY, departs from the
              specification. Counted per class, kept apart from the
              mismatches. Without the specification's confirmation (it could
              not run, it timed out, --no-spec) the case stays a mismatch.
  match       none of the above.

With --also BINARY2, every case additionally requires BINARY2's exit code
and output bytes to equal BINARY's ("variant mismatch"); that check does not
depend on the verdict above.

Everything is a pure function of (seed, case number, corpus): two runs with
the same seed, count and fixtures produce the same jobs, whatever --jobs is.

Exit code 0 only when mismatches, extended mismatches, variant mismatches and
errors are all zero; 1 otherwise; 2 for a usage or setup problem.

Other modes:
    fuzz.py BINARY --replay FILE.job [...]   run saved jobs, print the verdicts
    fuzz.py --emit I --seed S [--out FILE]   write the job of case I
    fuzz.py --self-test [--count N]          show that the fuzzer can fail:
                                             runs against deliberately wrong
                                             binaries (the stub with --mutate
                                             and --wrong-fork) and checks
                                             that each is caught
"""

import argparse
import hashlib
import json
import os
import random
import select
import shlex
import subprocess
import sys
import tempfile
import time
from collections import Counter
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evmfmt  # noqa: E402
import fuzzgen  # noqa: E402

REPO = os.path.dirname(HERE)
DEFAULT_ORACLE = os.path.join(REPO, "bench", "revm-job", "target", "release", "revm-job")
DEFAULT_FIXTURES = os.path.expanduser("~/work/fixtures/fixtures/state_tests/for_osaka")
DEFAULT_EXTRA = os.path.join(REPO, "bench", "jobs")
CHUNK = 100

SUCCESS, REVERT, HALT, REJECTED, UNSUPPORTED, MALFORMED = range(6)
# The one UNSUPPORTED reason that is a failure and not "out of scope".
INTERNAL_FAULT = "internal-fault"

# ------------------------------------------------- known revm deviations
#
# Each entry: (name, what the specification says and what revm does,
# predicate(job, binary_result, oracle_result, primary_diffs, extended_diffs)).
# A disagreement is filed under the first class whose predicate holds, and
# only if the specification, run on the same job, agrees with BINARY in every
# compared field. See NOTES-harness.md for the evidence of each class.


def _empty_account_left_alone(job, rb, ro, primary, extended):
    if primary or len(extended) != 1 or not extended[0].startswith("accounts"):
        return False
    pre = {a["address"]: a for a in job["accounts"]}
    ab, ao = live_accounts(rb), live_accounts(ro)
    differing = [a for a in set(ab) | set(ao) if ab.get(a) != ao.get(a)]
    for a in differing:
        p = pre.get(a)
        if p is None or p["nonce"] or p["balance"] or p["code"]:
            return False  # not an empty account of the pre-state
        if a in ao or ab.get(a) != (0, 0, b"", tuple(sorted(p["storage"]))):
            return False  # not "unchanged in the binary, gone in revm"
    return bool(differing)


KNOWN_REVM_DEVIATIONS = [
    ("empty-account-left-alone",
     "The pre-state holds an account with nonce 0, balance 0 and no code (impossible on mainnet "
     "since EIP-7523) and the transaction touches it without writing to it, for example with a "
     "zero-value call. The specification leaves it in the state: it deletes an empty account "
     "only when the account is written (state_tracker.modify_state), and a message moves ether "
     "only `if message.should_transfer_value and message.value != 0` (vm/interpreter.py, "
     "process_message). revm deletes every touched empty account (EIP-161 state clearing in "
     "CacheState::apply_account_state), so the account is missing from its post-state. Status, "
     "gas, output and logs agree.",
     _empty_account_left_alone),
]

SPEC_TIMEOUT = 180.0


def arbitrate(raw, rb, ro):
    """Ask the specification. -> (side, text, its result or None): side is
    "binary", "oracle", "neither" or "unavailable"."""
    with tempfile.TemporaryDirectory() as d:
        jp, rp = os.path.join(d, "job"), os.path.join(d, "result")
        with open(jp, "wb") as f:
            f.write(raw)
        try:
            p = subprocess.run([sys.executable, os.path.join(HERE, "specrun.py"), jp,
                                "--result", rp], stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, timeout=SPEC_TIMEOUT)
        except subprocess.TimeoutExpired:
            return "unavailable", "specification: no answer within %gs" % SPEC_TIMEOUT, None
        if p.returncode != 0:
            tail = p.stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
            return "unavailable", "specification: %s" % (tail[0] if tail else "failed"), None
        with open(rp, "rb") as f:
            rs = evmfmt.decode_result(f.read())
    db = [x for part in compare(rb, rs) for x in part]
    do = [x for part in compare(ro, rs) for x in part]
    if not db and do:
        return "binary", "specification: agrees with the binary; the oracle (revm) deviates", rs
    if not do and db:
        return "oracle", "specification: agrees with the oracle (revm); the binary is wrong", rs
    return "neither", ("specification: agrees with neither (binary vs spec: %s | oracle vs "
                       "spec: %s)" % ("; ".join(db), "; ".join(do))), rs


# ------------------------------------------------------------- the oracle


class Oracle:
    """revm-job --batch: one process, many jobs. A job that kills or stalls
    the process is reported as an error and the next job gets a new one."""

    def __init__(self, cmd):
        self.cmd = list(cmd) + ["--batch"]
        self.p = None
        self.err = None

    def _start(self):
        self.err = tempfile.TemporaryFile()
        self.p = subprocess.Popen(self.cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=self.err, bufsize=0)

    def _stop(self):
        """Kill the process; returns (exit code, tail of its stderr)."""
        p, err = self.p, self.err
        self.p = self.err = None
        if p is None:
            return None, ""
        try:
            p.kill()
        except OSError:
            pass
        code = p.wait()
        for f in (p.stdin, p.stdout):
            try:
                f.close()
            except OSError:
                pass
        tail = ""
        try:
            err.seek(0)
            tail = err.read()[-600:].decode("utf-8", "replace")
            err.close()
        except OSError:
            pass
        return code, tail

    def close(self):
        if self.p is not None:
            try:
                self.p.stdin.close()
                self.p.wait(timeout=5)
            except Exception:
                pass
            self._stop()

    def _read(self, n, deadline):
        fd = self.p.stdout.fileno()
        out = b""
        while len(out) < n:
            left = deadline - time.monotonic()
            if left <= 0:
                return None, "timeout"
            ready, _, _ = select.select([fd], [], [], left)
            if not ready:
                return None, "timeout"
            chunk = os.read(fd, n - len(out))
            if not chunk:
                return None, "eof"
            out += chunk
        return out, None

    def run(self, raw, timeout):
        """-> ("result", bytes) or ("error", text)."""
        if self.p is None or self.p.poll() is not None:
            self._stop()
            self._start()
        try:
            self.p.stdin.write(len(raw).to_bytes(4, "little") + raw)
            self.p.stdin.flush()
        except OSError as e:
            code, tail = self._stop()
            return "error", "oracle: writing the job failed (%s), exit %s %s" % (e, code, tail)
        deadline = time.monotonic() + timeout
        head, why = self._read(5, deadline)
        if head is not None:
            body, why = self._read(int.from_bytes(head[1:], "little"), deadline)
        if head is None or body is None:
            died = self.p.poll()
            code, tail = self._stop()
            if why == "timeout":
                return "error", "oracle: timeout after %gs" % timeout
            return "error", "oracle: process ended mid-job (exit %s) %s" % (
                died if died is not None else code, tail.strip())
        if head[0] == 0:
            return "result", body
        if head[0] == 1:
            return "error", "oracle: could not run the job: %s" % body.decode("utf-8", "replace")
        self._stop()
        return "error", "oracle: unknown response kind %d" % head[0]


def run_binary(cmd, raw, timeout):
    """-> (exit code, stdout, None) or (None, None, error text)."""
    try:
        p = subprocess.run(cmd, input=raw, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, None, "timeout after %gs" % timeout
    except OSError as e:
        return None, None, "could not start: %s" % e
    if p.returncode < 0:
        return None, None, "killed by signal %d %s" % (
            -p.returncode, p.stderr[-400:].decode("utf-8", "replace").strip())
    if p.returncode not in (0, 2, 3):
        return None, None, "exit code %d %s" % (
            p.returncode, p.stderr[-400:].decode("utf-8", "replace").strip())
    return p.returncode, p.stdout, None


# -------------------------------------------------------------- comparing


def decode_checked(side, code, out):
    """-> (result dict, None) or (None, error text)."""
    try:
        res = evmfmt.decode_result(out)
    except evmfmt.FormatError as e:
        return None, "%s: output is not a result: %s" % (side, e)
    if code is not None and evmfmt.STATUS_EXIT_CODE[res["status"]] != code:
        return None, "%s: exit code %d with status %s" % (
            side, code, evmfmt.STATUS_NAMES[res["status"]])
    if res["status"] == MALFORMED:
        return None, "%s: answered MALFORMED (%s) to a well-formed job" % (side, res["reason"])
    return res, None


def live_accounts(res):
    """address -> (nonce, balance, code, storage) for the accounts that
    exist. An account reported with exists = 0 and one not reported at all
    are the same thing here: the two sides need not list the same set of
    untouched or deleted accounts."""
    out = {}
    for a in res["accounts"]:
        if a["exists"]:
            out[a["address"]] = (a["nonce"], a["balance"], a["code"],
                                 tuple(sorted(a["storage"])))
    return out


def status_name(res):
    return evmfmt.STATUS_NAMES[res["status"]]


def compare(rb, ro):
    """-> (primary differences, extended differences), lists of short
    strings; rb is BINARY's result, ro the oracle's."""
    primary, extended = [], []
    if rb["status"] != ro["status"]:
        primary.append("status %s != %s" % (status_name(rb), status_name(ro)))
    if rb["status"] == REJECTED and ro["status"] == REJECTED:
        return primary, extended
    if rb["gas_used"] != ro["gas_used"]:
        primary.append("gas_used %d != %d" % (rb["gas_used"], ro["gas_used"]))
    if rb["output"] != ro["output"]:
        primary.append("output (%d bytes != %d bytes)" % (len(rb["output"]), len(ro["output"]))
                       if len(rb["output"]) != len(ro["output"]) else "output (same length)")
    lb = [(l["address"], tuple(l["topics"]), l["data"]) for l in rb["logs"]]
    lo = [(l["address"], tuple(l["topics"]), l["data"]) for l in ro["logs"]]
    if lb != lo:
        extended.append("logs (%d != %d)" % (len(lb), len(lo)) if len(lb) != len(lo)
                        else "logs (same count)")
    ab, ao = live_accounts(rb), live_accounts(ro)
    if ab != ao:
        parts = []
        for addr in sorted(set(ab) | set(ao)):
            x, y = ab.get(addr), ao.get(addr)
            if x == y:
                continue
            if x is None or y is None:
                parts.append("%s %s" % (addr.hex(), "only in oracle" if x is None else "only in binary"))
                continue
            what = [n for n, i in (("nonce", 0), ("balance", 1), ("code", 2), ("storage", 3))
                    if x[i] != y[i]]
            parts.append("%s %s" % (addr.hex(), "+".join(what)))
        extended.append("accounts: " + "; ".join(parts[:6]) + (" ..." if len(parts) > 6 else ""))
    return primary, extended


def signature(primary, extended, rb, ro):
    """A coarse label for grouping mismatches by look."""
    if primary:
        kinds = []
        for d in primary:
            k = d.split(" ")[0]
            if k == "status":
                kinds.append("status %s/%s" % (status_name(rb), status_name(ro)))
            else:
                kinds.append(k)
        return ", ".join(kinds)
    return ", ".join(d.split(" ")[0].rstrip(":") for d in extended)


def judge(job, raw, bin_cmd, also_cmd, oracle, timeout, use_spec=True):
    """Run one job everywhere. -> dict with
       verdict: error | unsupported | mismatch | extended | known | match
       and the pieces needed to report it."""
    v = {"verdict": None, "variant": None, "errors": [], "unsupported": [], "detail": [],
         "rb": None, "ro": None, "rs": None, "bin_out": None, "also_out": None, "known": None,
         "spec": None}
    code, out, err = run_binary(bin_cmd, raw, timeout)
    rb = None
    if err:
        v["errors"].append("binary: " + err)
    else:
        v["bin_out"] = out
        rb, err = decode_checked("binary", code, out)
        if err:
            v["errors"].append(err)
    if also_cmd:
        code2, out2, err2 = run_binary(also_cmd, raw, timeout)
        if err2:
            v["errors"].append("also: " + err2)
        else:
            v["also_out"] = out2
            if v["bin_out"] is not None and (code2, out2) != (code, out):
                why = []
                if code2 != code:
                    why.append("exit code %d != %d" % (code, code2))
                if out2 != out:
                    why.append("output bytes differ (%d, %d bytes)" % (len(out), len(out2)))
                v["variant"] = "; ".join(why)
    kind, body = oracle.run(raw, timeout)
    ro = None
    if kind == "error":
        v["errors"].append(body)
    else:
        ro, err = decode_checked("oracle", None, body)
        if err:
            v["errors"].append(err)
    v["rb"], v["ro"] = rb, ro
    if v["errors"]:
        v["verdict"] = "error"
        return v
    if rb["status"] == UNSUPPORTED and rb["reason"] == INTERNAL_FAULT:
        v["verdict"] = "mismatch"
        v["signature"] = INTERNAL_FAULT
        v["internal_fault"] = True
        v["detail"] = ["binary: UNSUPPORTED internal-fault (a check inside the interpreter "
                       "failed); the oracle answered %s%s" % (
                           status_name(ro), (" " + ro["reason"]) if ro["reason"] else "")]
        return v
    for side, r in (("binary", rb), ("oracle", ro)):
        if r["status"] == UNSUPPORTED:
            v["unsupported"].append((side, r["reason"]))
    if v["unsupported"]:
        v["verdict"] = "unsupported"
        return v
    primary, extended = compare(rb, ro)
    v["detail"] = primary + extended
    v["signature"] = signature(primary, extended, rb, ro)
    if (primary or extended) and use_spec:
        v["spec"], text, v["rs"] = arbitrate(raw, rb, ro)
        v["detail"].append(text)
        if v["spec"] == "binary":
            for name, _doc, pred in KNOWN_REVM_DEVIATIONS:
                if pred(job, rb, ro, primary, extended):
                    v["verdict"] = "known"
                    v["known"] = name
                    return v
    v["verdict"] = "mismatch" if primary else "extended" if extended else "match"
    return v


# ---------------------------------------------------------------- workers

G = {}


def case_job(seed, i, corpus):
    """The job of case i: (generator name, job dict)."""
    rng = random.Random("evm-rattle-fuzz/%d/%d" % (seed, i))
    if i % 2 == 0:
        return "random", fuzzgen.gen_random(rng)
    return "mutated", fuzzgen.gen_mutated(rng, corpus)


def case_id(gen, i):
    return "%s%07d" % (gen[0], i)


def save_case(folder, cid, raw, v, note):
    d = os.path.join(G["out"], folder)
    os.makedirs(d, exist_ok=True)
    base = os.path.join(d, cid)
    with open(base + ".job", "wb") as f:
        f.write(raw)
    lines = [note] + v["errors"] + v["detail"]
    if v["variant"]:
        lines.append("variant: " + v["variant"])
    with open(base + ".diff.txt", "w") as f:
        f.write("\n".join(lines) + "\n")
    for name, res in (("binary", v["rb"]), ("oracle", v["ro"]), ("spec", v["rs"])):
        if res is not None:
            with open("%s.%s.txt" % (base, name), "w") as f:
                f.write(evmfmt.format_result(res, full=True) + "\n")
    if folder == "variant" and v["also_out"] is not None:
        try:
            text = evmfmt.format_result(evmfmt.decode_result(v["also_out"]), full=True)
        except evmfmt.FormatError as e:
            text = "not a result: %s\n%s" % (e, v["also_out"].hex())
        with open(base + ".also.txt", "w") as f:
            f.write(text + "\n")
    if folder == "errors" and v["bin_out"] is not None and v["rb"] is None:
        with open(base + ".binary.raw", "wb") as f:
            f.write(v["bin_out"])


def init_worker(cfg, corpus):
    G.update(cfg)
    G["corpus"] = corpus
    G["oracle"] = Oracle(cfg["oracle_cmd"])


def run_chunk(indices):
    c = Counter()
    listed = []
    oracle = G["oracle"]
    for i in indices:
        gen, job = case_job(G["seed"], i, G["corpus"])
        cid = case_id(gen, i)
        try:
            raw = evmfmt.encode_job(job)
        except Exception as e:  # a generator bug: report it, do not hide it
            c["cases", gen] += 1
            c["error", gen] += 1
            c["errkind", "generator: %s" % type(e).__name__] += 1
            listed.append((cid, "error", "generator: %r" % (e,)))
            continue
        v = judge(job, raw, G["bin_cmd"], G["also_cmd"], oracle, G["timeout"], G["use_spec"])
        c["cases", gen] += 1
        if v["spec"]:
            c["spec", v["spec"]] += 1
        c[v["verdict"], gen] += 1
        if v["variant"]:
            c["variant", gen] += 1
            save_case("variant", cid, raw, v, "variant mismatch")
            listed.append((cid, "variant", v["variant"]))
        if v["verdict"] == "error":
            for e in v["errors"]:
                c["errkind", " ".join(e.split()[:4])] += 1
            save_case("errors", cid, raw, v, "error")
            listed.append((cid, "error", " | ".join(v["errors"])[:300]))
        elif v["verdict"] == "unsupported":
            for side, reason in v["unsupported"]:
                c["unsup", side, reason] += 1
        else:
            rb, ro = v["rb"], v["ro"]
            c["pair", gen, "%s/%s" % (status_name(rb), status_name(ro))] += 1
            if ro["status"] in (HALT, REJECTED):
                c["oracle_reason", gen, status_name(ro), ro["reason"]] += 1
            if ro["logs"]:
                c["feature", "logs"] += 1
            if ro["status"] <= HALT:
                c["gas_sum"] += ro["gas_used"]
                c["gas_n"] += 1
            if v.get("internal_fault"):
                c["internal_fault"] += 1
            if v["verdict"] == "mismatch":
                c["sig", v["signature"]] += 1
                save_case("mismatches", cid, raw, v, "mismatch")
                listed.append((cid, "mismatch", "; ".join(v["detail"])[:400]))
            elif v["verdict"] == "extended":
                c["sig", v["signature"]] += 1
                save_case("extended", cid, raw, v, "extended mismatch")
                listed.append((cid, "extended", "; ".join(v["detail"])[:400]))
            elif v["verdict"] == "known":
                c["knownclass", v["known"]] += 1
                if c["knownclass", v["known"]] <= 2:  # a few examples per chunk
                    save_case(os.path.join("known", v["known"]), cid, raw, v,
                              "known revm deviation: " + v["known"])
    return dict(c), listed


# ------------------------------------------------------------------- main


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def corpus_digest(corpus):
    h = hashlib.sha256()
    for k in ("plain", "curve", "extra"):
        for raw in corpus[k]:
            h.update(hashlib.sha256(raw).digest())
    return h.hexdigest()


def replay(args, bin_cmd, also_cmd, oracle_cmd):
    oracle = Oracle(oracle_cmd)
    bad = 0
    for path in args.replay:
        with open(path, "rb") as f:
            raw = f.read()
        job = evmfmt.decode_job(raw)
        v = judge(job, raw, bin_cmd, also_cmd, oracle, args.timeout, not args.no_spec)
        print("%s: %s%s" % (path, v["verdict"], (" (%s)" % v["known"]) if v["known"] else ""))
        for line in v["errors"] + v["detail"] + ["%s unsupported: %s" % u for u in v["unsupported"]]:
            print("    " + line)
        if v["variant"]:
            print("    variant mismatch: " + v["variant"])
        if args.verbose:
            for name, res in (("binary", v["rb"]), ("oracle", v["ro"]), ("spec", v["rs"])):
                if res is not None:
                    print("  -- %s\n%s" % (name, evmfmt.format_result(res, full=True)))
        if v["verdict"] in ("error", "mismatch", "extended") or v["variant"]:
            bad += 1
    oracle.close()
    return 1 if bad else 0


def self_test(args):
    """The fuzzer against binaries that are wrong on purpose. Every check
    runs fuzz.py itself as a subprocess and reads its report."""
    import shutil

    stub = shlex.split(args.oracle)[0]
    if not os.path.exists(stub):
        print("not found: %s" % stub, file=sys.stderr)
        return 2
    n = args.count
    failures = []
    top = tempfile.mkdtemp(prefix="fuzz-self-test-")

    def run(name, binary, extra=(), count=n):
        out = os.path.join(top, name)
        cmd = [sys.executable, os.path.abspath(__file__), binary, "--count", str(count),
               "--seed", str(args.seed), "--jobs", str(args.jobs), "--out", out, "--quiet",
               "--oracle", args.oracle, "--fixtures", args.fixtures,
               "--extra-jobs", args.extra_jobs] + list(extra)
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            with open(os.path.join(out, "report.json")) as f:
                rep = json.load(f)
        except OSError:
            print(p.stderr.decode("utf-8", "replace"), file=sys.stderr)
            raise
        pairs = Counter()
        for g in rep["status_pairs_binary_oracle"].values():
            pairs.update(g)
        rep["_exit"] = p.returncode
        rep["_saved"] = len([x for x in os.listdir(os.path.join(out, "mismatches"))
                             if x.endswith(".job")]) if os.path.isdir(
                                 os.path.join(out, "mismatches")) else 0
        # transactions the oracle included (status SUCCESS, REVERT or HALT)
        rep["_included"] = sum(c for k, c in pairs.items() if not k.endswith("/REJECTED"))
        rep["_oracle_rejected"] = sum(c for k, c in pairs.items() if k.endswith("/REJECTED"))
        return rep

    def check(name, rep, **want):
        got = {"mismatches": rep["mismatches"], "extended": rep["extended_mismatches"],
               "variant": rep["variant_mismatches"], "errors": rep["errors"]["cases"],
               "exit": rep["_exit"], "saved": rep["_saved"]}
        bad = ["%s is %s, expected %s" % (k, got[k], v) for k, v in want.items() if got[k] != v]
        line = "%-34s %6d cases: %d mismatch, %d extended, %s variant, %d error, exit %d" % (
            name, rep["cases"], got["mismatches"], got["extended"],
            "no" if got["variant"] is None else got["variant"], got["errors"], got["exit"])
        print(("ok    " if not bad else "FAIL  ") + line + ("" if not bad else "  <- " + "; ".join(bad)))
        if bad:
            failures.append(name)

    q = shlex.quote(stub)
    # the stub against itself in batch mode: nothing to report
    rep = run("clean", q, ["--no-spec"])
    check("revm-job (unchanged)", rep, mismatches=0, extended=0, errors=0, exit=0)
    included, rejected, with_logs = rep["_included"], rep["_oracle_rejected"], rep["oracle_cases_with_logs"]
    if not (included and rejected and with_logs):
        print("FAIL  the sample has no included, no rejected or no logging transaction")
        failures.append("sample")
    # corrupted results: each must be caught exactly where it applies
    rep = run("gas", q + " --mutate gas", ["--no-spec"])
    check("--mutate gas", rep, mismatches=included, extended=0, errors=0, exit=1, saved=included)
    rep = run("output", q + " --mutate output", ["--no-spec"])
    check("--mutate output", rep, mismatches=included, extended=0, errors=0, exit=1)
    rep = run("status", q + " --mutate status", ["--no-spec"])
    check("--mutate status", rep, mismatches=included + rejected, extended=0, errors=0, exit=1)
    rep = run("balance", q + " --mutate balance", ["--no-spec"])
    check("--mutate balance", rep, mismatches=0, extended=included, errors=0, exit=1)
    rep = run("log", q + " --mutate log", ["--no-spec"])
    check("--mutate log", rep, mismatches=0, extended=with_logs, errors=0, exit=1)
    # --also: the second binary differs
    rep = run("also", q, ["--no-spec", "--also", q + " --mutate gas"])
    check("--also with --mutate gas", rep, mismatches=0, extended=0, variant=included, errors=0,
          exit=1)
    # a wrong interpreter rather than a corrupted result: revm under an older fork
    for fork in ("prague", "cancun"):
        rep = run(fork, q + " --wrong-fork " + fork, ["--no-spec"])
        ok = rep["mismatches"] > 0 and rep["_exit"] == 1 and rep["errors"]["cases"] == 0
        print("%s--wrong-fork %-21s %6d cases: %d mismatch, %d extended, exit %d" % (
            "ok    " if ok else "FAIL  ", fork, rep["cases"], rep["mismatches"],
            rep["extended_mismatches"], rep["_exit"]))
        if not ok:
            failures.append(fork)
    # binaries that do not answer at all
    small = min(n, 200)
    for name in ("false", "cat"):
        path = shutil.which(name)
        if path:
            rep = run(name, path, ["--no-spec"], small)
            check("%s as the binary" % name, rep, mismatches=0, errors=small, exit=1)
    # the arbiter: the specification must side with revm against the corrupted result
    if not args.no_spec:
        rep = run("spec", q + " --mutate gas", [], small)
        spec = rep["specification_on_disagreements"]
        ok = (spec["agrees_with_oracle"] == rep["mismatches"] > 0 and spec["agrees_with_binary"] == 0
              and rep["known_revm_deviations"]["total"] == 0)
        print("%sspecification as arbiter           %6d cases: %d mismatch, specification with "
              "the oracle %d, with the binary %d, neither %d, unavailable %d" % (
                  "ok    " if ok else "FAIL  ", rep["cases"], rep["mismatches"],
                  spec["agrees_with_oracle"], spec["agrees_with_binary"],
                  spec["agrees_with_neither"], spec["unavailable"]))
        if not ok:
            failures.append("spec")
    shutil.rmtree(top, ignore_errors=True)
    print("self-test: %s" % ("FAILED: " + ", ".join(failures) if failures else "passed"))
    return 1 if failures else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("binary", nargs="?", help="interpreter under test (may be quoted with arguments)")
    ap.add_argument("--also", help="a second binary whose result must equal BINARY's byte for byte")
    ap.add_argument("--count", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out", help="directory for the report and the saved cases")
    ap.add_argument("--oracle", default=DEFAULT_ORACLE,
                    help="the revm stub (default bench/revm-job/target/release/revm-job); may be "
                         "quoted with arguments")
    ap.add_argument("--fixtures", default=DEFAULT_FIXTURES,
                    help="state-test fixtures, the source of real bytecode")
    ap.add_argument("--extra-jobs", default=DEFAULT_EXTRA,
                    help="directory of job files also used as real bytecode (default bench/jobs)")
    ap.add_argument("--timeout", type=float, default=30.0, help="seconds per job and side")
    ap.add_argument("--no-spec", action="store_true",
                    help="do not ask the executable specification about disagreements (then no "
                         "case is filed as a known revm deviation)")
    ap.add_argument("--start", type=int, default=0, help="first case number (default 0)")
    ap.add_argument("--replay", nargs="+", metavar="JOB", help="run these job files instead")
    ap.add_argument("--emit", type=int, metavar="I", help="write the job of case I and stop")
    ap.add_argument("--self-test", action="store_true",
                    help="run the fuzzer against deliberately wrong binaries")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="no progress lines")
    args = ap.parse_args()

    if args.self_test:
        return self_test(args)
    oracle_cmd = shlex.split(args.oracle)
    need_corpus = not args.replay
    corpus = None
    if need_corpus:
        cache_dir = os.path.join(HERE, "out")
        corpus, corpus_path = fuzzgen.load_corpus(args.fixtures, args.extra_jobs, cache_dir,
                                                  jobs=max(1, min(args.jobs, 8)))
        if not corpus["plain"]:
            print("no real bytecode found under %s" % args.fixtures, file=sys.stderr)
            return 2

    if args.emit is not None:
        gen, job = case_job(args.seed, args.emit, corpus)
        raw = evmfmt.encode_job(job)
        path = args.out or (case_id(gen, args.emit) + ".job")
        with open(path, "wb") as f:
            f.write(raw)
        print(path)
        return 0

    if not args.binary:
        ap.error("BINARY is required")
    bin_cmd = shlex.split(args.binary)
    bin_cmd[0] = os.path.expanduser(bin_cmd[0])
    also_cmd = None
    if args.also:
        also_cmd = shlex.split(args.also)
        also_cmd[0] = os.path.expanduser(also_cmd[0])
    for cmd in (bin_cmd, also_cmd, oracle_cmd):
        if cmd and not os.path.exists(cmd[0]):
            print("not found: %s" % cmd[0], file=sys.stderr)
            return 2

    if args.replay:
        return replay(args, bin_cmd, also_cmd, oracle_cmd)

    if not args.out:
        ap.error("--out DIR is required")
    os.makedirs(args.out, exist_ok=True)
    if os.path.exists(os.path.join(args.out, "report.json")) or any(
            os.path.isdir(os.path.join(args.out, d))
            for d in ("mismatches", "extended", "variant", "errors", "known")):
        print("%s already holds a run; give an empty directory" % args.out, file=sys.stderr)
        return 2

    cfg = {"seed": args.seed, "bin_cmd": bin_cmd, "also_cmd": also_cmd, "oracle_cmd": oracle_cmd,
           "timeout": args.timeout, "out": os.path.abspath(args.out),
           "use_spec": not args.no_spec}
    indices = list(range(args.start, args.start + args.count))
    chunks = [indices[k:k + CHUNK] for k in range(0, len(indices), CHUNK)]
    total = Counter()
    listed = []
    t0 = time.monotonic()
    done = 0
    last = t0
    with Pool(args.jobs, initializer=init_worker, initargs=(cfg, corpus)) as pool:
        for c, l in pool.imap_unordered(run_chunk, chunks):
            total.update(c)
            listed.extend(l)
            done += sum(n for k, n in c.items() if isinstance(k, tuple) and k[0] == "cases")
            now = time.monotonic()
            if not args.quiet and now - last >= 10:
                last = now
                print("  %d/%d cases, %.0f s" % (done, args.count, now - t0), file=sys.stderr,
                      flush=True)
    wall = time.monotonic() - t0

    def per(kind, gen=None):
        return sum(n for k, n in total.items()
                   if isinstance(k, tuple) and k[0] == kind and (gen is None or k[1] == gen))

    def table(kind, gen=None):
        skip = 1 if gen is None else 2
        return {" ".join(k[skip:]): n
                for k, n in sorted(total.items(), key=lambda kv: str(kv[0]))
                if isinstance(k, tuple) and k[0] == kind and (gen is None or k[1] == gen)}

    listed.sort()
    generators = {}
    for gen in ("random", "mutated"):
        generators[gen] = {
            "cases": per("cases", gen),
            "matches": per("match", gen),
            "mismatches": per("mismatch", gen),
            "extended_mismatches": per("extended", gen),
            "known_revm_deviations": per("known", gen),
            "variant_mismatches": per("variant", gen),
            "unsupported": per("unsupported", gen),
            "errors": per("error", gen),
        }
    known = {name: total.get(("knownclass", name), 0) for name, _d, _p in KNOWN_REVM_DEVIATIONS}
    n_known = sum(known.values())
    unsupported_cases = per("unsupported")
    report = {
        "tool": "harness/fuzz.py",
        "seed": args.seed,
        "count": args.count,
        "start": args.start,
        "jobs": args.jobs,
        "binary": " ".join(bin_cmd),
        "binary_sha256": sha256_file(bin_cmd[0]),
        "also": " ".join(also_cmd) if also_cmd else None,
        "also_sha256": sha256_file(also_cmd[0]) if also_cmd else None,
        "oracle": " ".join(oracle_cmd),
        "oracle_sha256": sha256_file(oracle_cmd[0]),
        "corpus": {"fixtures": args.fixtures, "plain_jobs": len(corpus["plain"]),
                   "curve_jobs": len(corpus["curve"]), "extra_jobs_dir": args.extra_jobs,
                   "extra_jobs": len(corpus["extra"]), "sha256": corpus_digest(corpus)},
        "generators": generators,
        "cases": per("cases"),
        "compared": per("match") + per("mismatch") + per("extended") + n_known,
        "matches": per("match"),
        "mismatches": per("mismatch"),
        "internal_faults_among_mismatches": total.get("internal_fault", 0),
        "extended_mismatches": per("extended"),
        "variant_mismatches": per("variant") if also_cmd else None,
        "known_revm_deviations": {"total": n_known, "by_class": known,
                                  "classes": {n: d for n, d, _p in KNOWN_REVM_DEVIATIONS}},
        "specification_on_disagreements": (
            "not asked (--no-spec)" if args.no_spec else
            {"agrees_with_binary": total.get(("spec", "binary"), 0),
             "agrees_with_oracle": total.get(("spec", "oracle"), 0),
             "agrees_with_neither": total.get(("spec", "neither"), 0),
             "unavailable": total.get(("spec", "unavailable"), 0)}),
        "unsupported": {"cases": unsupported_cases,
                        "by_side_and_reason": table("unsup")},
        "errors": {"cases": per("error"), "by_kind": table("errkind")},
        "status_pairs_binary_oracle": {g: table("pair", g) for g in ("random", "mutated")},
        "oracle_halt_and_reject_reasons": {g: table("oracle_reason", g)
                                           for g in ("random", "mutated")},
        "oracle_cases_with_logs": total.get(("feature", "logs"), 0),
        "oracle_mean_gas_used": (total["gas_sum"] // total["gas_n"]) if total["gas_n"] else 0,
        "mismatch_signatures": table("sig"),
        "wall_seconds": round(wall, 2),
        "cases_per_second": round(args.count / wall, 1) if wall > 0 else None,
        "saved_cases": [{"id": cid, "kind": kind, "detail": detail} for cid, kind, detail in listed],
    }
    with open(os.path.join(args.out, "report.json"), "w") as f:
        json.dump(report, f, indent=1, sort_keys=False)
        f.write("\n")
    bad = (report["mismatches"] + report["extended_mismatches"]
           + (report["variant_mismatches"] or 0) + report["errors"]["cases"])
    print("fuzz: seed %d, %d cases (%d random, %d mutated): %d match, %d mismatch, %d extended "
          "mismatch, %s variant mismatch, %d known revm deviation, %d unsupported, %d error; "
          "%.1f s; report %s" % (
              args.seed, report["cases"], generators["random"]["cases"],
              generators["mutated"]["cases"], report["matches"], report["mismatches"],
              report["extended_mismatches"],
              report["variant_mismatches"] if also_cmd else "no", n_known, unsupported_cases,
              report["errors"]["cases"], wall, os.path.join(args.out, "report.json")))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
