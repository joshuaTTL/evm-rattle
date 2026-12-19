#!/usr/bin/env python3
"""Run Ethereum state-test post entries through a binary that speaks
docs/FORMAT.md (job on stdin, result on stdout) and classify every entry.

    run.py BINARY [--fixtures DIR] [--jobs N] [--timeout S]
                  [--filter SUBSTRING] [--limit N] [--report FILE]
                  [--diff] [--dump-job FILE] [--dump-result FILE]

BINARY may carry arguments when quoted: run.py "path/to/revm-job --mutate balance".

Each entry is exactly one of:

  pass           no expectException: status 0, 1 or 2, and the state root
                 built from the result's account list and the logs hash both
                 equal the fixture's `hash` and `logs`.
                 With expectException: status 3 (REJECTED).
  fail           the binary answered and the answer is wrong. That includes
                 status 4 with reason `internal-fault`: a check inside the
                 interpreter that cannot fail did fail, so there is no answer
                 (kind `internal-fault`).
  unsupported    status 4 with any other reason, counted per reason.
  harness-error  anything else: crash, timeout, malformed output, exit code
                 that does not match the status, status 5, or the converter
                 could not build a job.

An entry is named  <full fixture test name>#<index in post[fork]>.
--filter matches a substring of  "<file path relative to the fixtures dir> <entry name>".

Exit code: 0 when there is no fail and no harness-error, 1 otherwise.
"""

import argparse
import hashlib
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import convert  # noqa: E402
import evmfmt  # noqa: E402
import stateroot  # noqa: E402

DEFAULT_FIXTURES = os.environ.get(
    "EVM_RATTLE_FIXTURES",
    os.path.expanduser("~/work/fixtures/fixtures/state_tests/for_osaka"),
)
CLASSES = ("pass", "fail", "unsupported", "harness-error")
# The one UNSUPPORTED reason that is a failure and not "out of scope".
INTERNAL_FAULT = "internal-fault"
CHUNK = 12  # entries per worker task (small: a few entries take seconds)


# ------------------------------------------------------------------- index


def _scan_file(arg):
    """For one file: [(test name, [flag per post entry])]. The flag caches
    the harness's sender recovery, which is the slow part of building a job:
    1 the signature recovers to the fixture's sender, 2 it does not, 0 the
    question could not be answered (the converter will say why)."""
    path, fork = arg
    with open(path) as f:
        doc = json.load(f)
    out = []
    for name, t in doc.items():
        flags = []
        for entry in t.get("post", {}).get(fork, []):
            try:
                flags.append(1 if convert.sender_vouched(t, entry) else 2)
            except Exception:
                flags.append(0)
        out.append((name, flags))
    return path, out


def build_index(root, fork, jobs, cache_dir=None):
    """[(path, [(test name, [sender flag per post entry])])] in sorted file
    order (see _scan_file). Cached on disk, keyed by the file list with sizes
    and mtimes."""
    files = convert.fixture_files(root)
    h = hashlib.sha1()
    h.update(("v2\0%s\0%s\0" % (os.path.abspath(root), fork)).encode())
    for p in files:
        st = os.stat(p)
        h.update(("%s\0%d\0%d\0" % (p, st.st_size, st.st_mtime_ns)).encode())
    cache = None
    if cache_dir:
        cache = os.path.join(cache_dir, "index-%s.json" % h.hexdigest()[:16])
        if os.path.exists(cache):
            try:
                with open(cache) as f:
                    return [(p, [(n, fl) for n, fl in tests]) for p, tests in json.load(f)]
            except (ValueError, OSError):
                pass
    if jobs > 1 and len(files) > 1:
        with Pool(jobs) as pool:
            scanned = dict(pool.imap_unordered(_scan_file, [(p, fork) for p in files], chunksize=8))
    else:
        scanned = dict(_scan_file((p, fork)) for p in files)
    index = [(p, scanned[p]) for p in files]
    if cache:
        try:
            os.makedirs(cache_dir, exist_ok=True)
            tmp = cache + ".tmp%d" % os.getpid()
            with open(tmp, "w") as f:
                json.dump(index, f)
            os.replace(tmp, cache)
        except OSError:
            pass
    return index


def select_entries(index, root, substring, limit):
    """[(path, rel, name, i, sender flag)] after --filter and --limit, in
    fixture order."""
    out = []
    for path, tests in index:
        rel = os.path.relpath(path, root) if os.path.isdir(root) else os.path.basename(path)
        for name, flags in tests:
            for i, flag in enumerate(flags):
                if substring and substring not in "%s %s" % (rel, convert.entry_id(name, i)):
                    continue
                out.append((path, rel, name, i, flag))
                if limit and len(out) >= limit:
                    return out
    return out


# ---------------------------------------------------------- classification


def _hx(b):
    return "0x" + bytes(b).hex()


def _tail(b, n=400):
    s = b.decode("utf-8", "replace").strip()
    return s[-n:]


def classify(entry, returncode, stdout, stderr):
    """Classify one entry from the binary's exit code and output.
    Returns (class, info dict, decoded result or None)."""
    if returncode < 0:
        try:
            signame = signal.Signals(-returncode).name
        except ValueError:
            signame = "signal %d" % -returncode
        return (
            "harness-error",
            {"cause": "crash: killed by %s" % signame, "stderr": _tail(stderr)},
            None,
        )
    try:
        res = evmfmt.decode_result(stdout)
    except evmfmt.FormatError as e:
        return (
            "harness-error",
            {
                "cause": "malformed output: %s (exit code %d, %d bytes on stdout)"
                % (e, returncode, len(stdout)),
                "stderr": _tail(stderr),
            },
            None,
        )
    status = res["status"]
    want_code = evmfmt.STATUS_EXIT_CODE[status]
    if returncode != want_code:
        return (
            "harness-error",
            {
                "cause": "exit code %d does not match status %d (%s), which needs %d"
                % (returncode, status, evmfmt.STATUS_NAMES[status], want_code),
                "stderr": _tail(stderr),
            },
            res,
        )
    if status == 5:
        return (
            "harness-error",
            {"cause": "binary reported MALFORMED: %s" % res["reason"]},
            res,
        )
    if status == 4:
        if res["reason"] == INTERNAL_FAULT:
            # Not "out of scope": the interpreter gave up on a job it should
            # have answered. Always a failure, whatever the fixture expects.
            return (
                "fail",
                {"status": status, "reason": res["reason"], "kind": INTERNAL_FAULT,
                 "cause": INTERNAL_FAULT},
                res,
            )
        return "unsupported", {"reason": res["reason"]}, res

    info = {"status": status, "reason": res["reason"]}
    expect = entry.get("expectException")
    if expect is not None:
        if status == 3:
            return "pass", info, res
        info["kind"] = "accepted-where-rejection-expected"
        info["expected_exception"] = expect
        return "fail", info, res
    if status == 3:
        info["kind"] = "rejected-where-execution-expected"
        return "fail", info, res

    # The post-state is built from the result's account list alone.
    got_root = stateroot.state_root(a for a in res["accounts"] if a["exists"])
    got_logs = stateroot.logs_hash(res["logs"])
    want_root = bytes.fromhex(entry["hash"][2:])
    want_logs = bytes.fromhex(entry["logs"][2:])
    receipt = entry.get("receipt") or {}
    if "cumulativeGasUsed" in receipt:
        want_gas = int(receipt["cumulativeGasUsed"], 16)
        if want_gas != res["gas_used"]:
            info["gas_mismatch"] = {"expected": want_gas, "got": res["gas_used"]}
    root_ok = got_root == want_root
    logs_ok = got_logs == want_logs
    if root_ok and logs_ok:
        return "pass", info, res
    info["kind"] = (
        "state-root-and-logs-mismatch"
        if not root_ok and not logs_ok
        else "state-root-mismatch"
        if not root_ok
        else "logs-hash-mismatch"
    )
    info["state_root"] = {"expected": _hx(want_root), "got": _hx(got_root)}
    info["logs_hash"] = {"expected": _hx(want_logs), "got": _hx(got_logs)}
    return "fail", info, res


# -------------------------------------------------------------------- diff


def _fmt_int(v):
    return "%d (0x%x)" % (v, v)


def _code_summary(code):
    if not code:
        return "empty"
    return "%d bytes, keccak %s" % (len(code), _hx(stateroot.keccak256(code))[:18] + "…")


def diff_state(expected_state, result_accounts):
    """Human-readable differences between a fixture post `state` object and
    the accounts of a result. Returns a list of lines (empty: no difference)."""
    exp = {a["address"]: a for a in stateroot.fixture_accounts(expected_state)}
    got_all = {a["address"]: a for a in result_accounts}
    got = {k: a for k, a in got_all.items() if a["exists"]}
    lines = []
    for address in sorted(set(exp) | set(got)):
        e = exp.get(address)
        g = got.get(address)
        if g is None:
            how = (
                "the result lists it with exists=0"
                if address in got_all
                else "the result does not list it"
            )
            lines.append("account %s: expected to exist, but %s" % (_hx(address), how))
            lines.append(
                "    expected nonce %d, balance %s, code %s, %d storage slots"
                % (e["nonce"], _fmt_int(e["balance"]), _code_summary(e["code"]),
                   sum(1 for v in e["storage"].values() if v))
            )
            continue
        g_storage = {int.from_bytes(k, "big"): int.from_bytes(v, "big") for k, v in g["storage"]}
        if e is None:
            lines.append("account %s: not expected to exist, but the result has it" % _hx(address))
            lines.append(
                "    got nonce %d, balance %s, code %s, %d storage slots"
                % (g["nonce"], _fmt_int(g["balance"]), _code_summary(g["code"]), len(g_storage))
            )
            continue
        sub = []
        if e["nonce"] != g["nonce"]:
            sub.append("    nonce:   expected %d, got %d" % (e["nonce"], g["nonce"]))
        if e["balance"] != g["balance"]:
            sub.append(
                "    balance: expected %s, got %s  (got - expected = %+d)"
                % (_fmt_int(e["balance"]), _fmt_int(g["balance"]), g["balance"] - e["balance"])
            )
        if e["code"] != g["code"]:
            sub.append(
                "    code:    expected %s, got %s"
                % (_code_summary(e["code"]), _code_summary(g["code"]))
            )
            if len(e["code"]) <= 64 and len(g["code"]) <= 64:
                sub.append("             expected %s" % _hx(e["code"]))
                sub.append("             got      %s" % _hx(g["code"]))
        e_storage = {k: v for k, v in e["storage"].items() if v}
        for key in sorted(set(e_storage) | set(g_storage)):
            ev = e_storage.get(key, 0)
            gv = g_storage.get(key, 0)
            if ev != gv:
                sub.append("    storage[0x%x]: expected 0x%x, got 0x%x" % (key, ev, gv))
        if sub:
            lines.append("account %s:" % _hx(address))
            lines.extend(sub)
    return lines


def diff_logs(receipt_logs, result_logs):
    exp = stateroot.fixture_logs(receipt_logs)
    lines = []
    if len(exp) != len(result_logs):
        lines.append("logs: expected %d, got %d" % (len(exp), len(result_logs)))
    for i, (e, g) in enumerate(zip(exp, result_logs)):
        if e["address"] != g["address"]:
            lines.append("log %d address: expected %s, got %s" % (i, _hx(e["address"]), _hx(g["address"])))
        if e["topics"] != g["topics"]:
            lines.append("log %d topics: expected %s" % (i, [_hx(t) for t in e["topics"]]))
            lines.append("log %d topics: got      %s" % (i, [_hx(t) for t in g["topics"]]))
        if e["data"] != g["data"]:
            lines.append("log %d data: expected %s" % (i, _hx(e["data"])))
            lines.append("log %d data: got      %s" % (i, _hx(g["data"])))
    return lines


def describe_failure(eid, rel, test, entry, cls, info, res):
    """The text printed by --diff for one entry."""
    out = []
    out.append("=" * 78)
    out.append("%s  %s" % (cls.upper(), eid))
    out.append("  file: %s" % rel)
    if cls == "harness-error":
        out.append("  cause: %s" % info.get("cause"))
        if info.get("stderr"):
            out.append("  stderr: %s" % info["stderr"])
        return "\n".join(out)
    if cls == "unsupported":
        out.append("  reason: %s" % info.get("reason"))
        return "\n".join(out)
    out.append("  kind: %s" % info.get("kind", "-"))
    out.append(
        "  result: status %d (%s)%s, gas_used %d, output %d bytes, %d logs, %d accounts"
        % (
            res["status"],
            evmfmt.STATUS_NAMES[res["status"]],
            (" reason %r" % res["reason"]) if res["reason"] else "",
            res["gas_used"],
            len(res["output"]),
            len(res["logs"]),
            len(res["accounts"]),
        )
    )
    if info.get("kind") == INTERNAL_FAULT:
        out.append("  the interpreter reported an internal fault: it gave no answer to compare")
        return "\n".join(out)
    expect = entry.get("expectException")
    if expect is not None:
        out.append("  fixture expects the transaction to be rejected: %s" % expect)
        return "\n".join(out)
    receipt = entry.get("receipt") or {}
    if "cumulativeGasUsed" in receipt:
        want_gas = int(receipt["cumulativeGasUsed"], 16)
        out.append(
            "  gas_used: fixture receipt %d, result %d%s"
            % (
                want_gas,
                res["gas_used"],
                "" if want_gas == res["gas_used"] else "  (got - expected = %+d)" % (res["gas_used"] - want_gas),
            )
        )
    if "status" in receipt:
        out.append(
            "  fixture receipt status: %s (result status %d)"
            % (
                "success" if receipt["status"] in (True, "0x1", "0x01") else "failure",
                res["status"],
            )
        )
    if res["status"] == 3:
        out.append("  fixture expects the transaction to execute")
        return "\n".join(out)
    for label, key in (("state root", "state_root"), ("logs hash ", "logs_hash")):
        d = info.get(key)
        if d:
            out.append(
                "  %s: expected %s, got %s%s"
                % (label, d["expected"], d["got"], "" if d["expected"] != d["got"] else "  (equal)")
            )
    fixture_root = stateroot.state_root(stateroot.fixture_accounts(entry["state"]))
    if _hx(fixture_root) != entry["hash"]:
        out.append("  NOTE: the fixture's own `state` does not hash to its `hash`; the diff below is unreliable")
    lines = diff_state(entry["state"], res["accounts"])
    if lines:
        out.append("  post-state differences (expected = fixture post state):")
        out.extend("  " + l for l in lines)
    else:
        out.append("  post-state: no difference in the accounts")
    if "logs" in receipt:
        lines = diff_logs(receipt["logs"], res["logs"])
        if lines:
            out.append("  log differences (expected = fixture receipt):")
            out.extend("  " + l for l in lines)
    return "\n".join(out)


# ------------------------------------------------------------------ worker

_loaded = (None, None)


def _load(path):
    global _loaded
    if _loaded[0] != path:
        with open(path) as f:
            _loaded = (path, json.load(f))
    return _loaded[1]


def run_entry(cmd, timeout, test, entry, flag=0):
    """Build the job, run the binary. Returns (class, info, result, job bytes
    or None, raw stdout or None). `flag` is the cached sender flag of the
    index (0: not known, recover now)."""
    try:
        vouched = {1: True, 2: False}.get(flag)
        job = evmfmt.encode_job(convert.build_job(test, entry, vouched=vouched))
    except convert.ConvertError as e:
        return "harness-error", {"cause": "convert: %s" % e}, None, None, None
    except evmfmt.FormatError as e:
        return "harness-error", {"cause": "convert: job does not fit the format: %s" % e}, None, None, None
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, input=job, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "harness-error", {"cause": "timeout after %g s" % timeout, "seconds": timeout}, None, job, None
    except OSError as e:
        return "harness-error", {"cause": "cannot run the binary: %s" % e}, None, job, None
    seconds = time.monotonic() - t0
    cls, info, res = classify(entry, p.returncode, p.stdout, p.stderr)
    info["seconds"] = round(seconds, 4)
    return cls, info, res, job, p.stdout


def run_chunk(task):
    path, rel, items, cmd, timeout, fork, want_diff = task
    doc = _load(path)
    records = []
    for name, i, flag in items:
        test = doc[name]
        entry = test["post"][fork][i]
        eid = convert.entry_id(name, i)
        try:
            cls, info, res, _, _ = run_entry(cmd, timeout, test, entry, flag)
        except Exception as e:  # a bug in the harness itself: report, do not die
            cls, info, res = "harness-error", {"cause": "harness exception: %r" % (e,)}, None
        rec = {"id": eid, "file": rel, "class": cls}
        if flag == 2:
            rec["has_signature"] = 2
        rec.update(info)
        if want_diff and cls != "pass":
            try:
                rec["diff"] = describe_failure(eid, rel, test, entry, cls, info, res)
            except Exception as e:
                rec["diff"] = "%s: could not describe the failure: %r" % (eid, e)
        records.append(rec)
    return records


# -------------------------------------------------------------------- main


def make_report(args, cmd, records, elapsed, started):
    counts = {c: 0 for c in CLASSES}
    unsupported_by_reason = {}
    fail_by_kind = {}
    failures, harness_errors, unsupported, gas_warnings = [], [], [], []
    for r in records:
        counts[r["class"]] += 1
        if r["class"] == "fail":
            fail_by_kind[r["kind"]] = fail_by_kind.get(r["kind"], 0) + 1
            failures.append(
                {k: v for k, v in r.items() if k not in ("class", "diff", "seconds", "has_signature")}
            )
        elif r["class"] == "harness-error":
            harness_errors.append({k: r[k] for k in ("id", "file", "cause", "stderr") if k in r})
        elif r["class"] == "unsupported":
            unsupported_by_reason[r["reason"]] = unsupported_by_reason.get(r["reason"], 0) + 1
            unsupported.append({"id": r["id"], "file": r["file"], "reason": r["reason"]})
        if r["class"] == "pass" and "gas_mismatch" in r:
            gas_warnings.append({"id": r["id"], "file": r["file"], **r["gas_mismatch"]})
    slow = sorted(records, key=lambda r: -r.get("seconds", 0))[:10]
    report = {
        "format_version": 1,
        "binary": cmd,
        "fixtures": os.path.abspath(args.fixtures),
        "fork": args.fork,
        "filter": args.filter,
        "limit": args.limit,
        "jobs": args.jobs,
        "timeout_seconds": args.timeout,
        "started": started,
        "elapsed_seconds": round(elapsed, 2),
        "counts": dict(counts, total=len(records)),
        "unsupported_by_reason": dict(sorted(unsupported_by_reason.items())),
        "fail_by_kind": dict(sorted(fail_by_kind.items())),
        "failures": failures,
        "harness_errors": harness_errors,
        "unsupported": unsupported,
        "warnings": {"pass_but_gas_used_differs_from_receipt": gas_warnings},
        # Entries whose signature the harness could not recover to the
        # fixture's sender: their jobs carry has_signature 2 and no sender.
        "has_signature_2": [
            {"id": r["id"], "class": r["class"]} for r in records if r.get("has_signature") == 2
        ],
        "slowest": [{"id": r["id"], "seconds": r.get("seconds", 0)} for r in slow],
    }
    if args.all_entries:
        report["entries"] = {r["id"]: r["class"] for r in records}
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("binary", nargs="?", help="the binary (quote it to pass arguments)")
    ap.add_argument("--fixtures", default=DEFAULT_FIXTURES,
                    help="fixture directory or one .json file (default: %(default)s)")
    ap.add_argument("--fork", default="Osaka")
    ap.add_argument("--jobs", "-j", type=int, default=8, help="parallel workers (default 8)")
    ap.add_argument("--timeout", type=float, default=60.0,
                    help="seconds allowed per entry (default 60)")
    ap.add_argument("--filter", default="", metavar="SUBSTRING",
                    help='keep entries whose "<relative file> <name>#<index>" contains this')
    ap.add_argument("--limit", type=int, default=0, metavar="N", help="keep the first N entries")
    ap.add_argument("--report", default=os.path.join(HERE, "out", "report.json"),
                    help="where to write the JSON report (default: %(default)s)")
    ap.add_argument("--all-entries", action="store_true",
                    help="also list every entry's class in the report")
    ap.add_argument("--diff", action="store_true",
                    help="print expected vs actual post-state for entries that do not pass")
    ap.add_argument("--diff-max", type=int, default=20, metavar="N",
                    help="print at most N diffs (default 20; 0 = all)")
    ap.add_argument("--dump-job", metavar="FILE",
                    help="write the job of the first selected entry to FILE; "
                    "without a binary, stop there")
    ap.add_argument("--dump-result", metavar="FILE",
                    help="write the binary's raw stdout for the first selected entry to FILE")
    ap.add_argument("--list", action="store_true", help="print the selected entry names and stop")
    ap.add_argument("--no-index-cache", action="store_true")
    ap.add_argument("--quiet", "-q", action="store_true", help="no progress on stderr")
    args = ap.parse_args(argv)

    if not os.path.exists(args.fixtures):
        ap.error("fixtures path does not exist: %s" % args.fixtures)
    cache_dir = None if args.no_index_cache else os.path.join(HERE, "out")
    index = build_index(args.fixtures, args.fork, args.jobs, cache_dir)
    selected = select_entries(index, args.fixtures, args.filter, args.limit)
    if not selected:
        print("no entry selected", file=sys.stderr)
        return 1

    if args.list:
        for _, rel, name, i, _ in selected:
            print("%s  [%s]" % (convert.entry_id(name, i), rel))
        return 0

    cmd = shlex.split(args.binary) if args.binary else None
    if cmd:
        cmd[0] = os.path.expanduser(cmd[0])
        if not os.path.exists(cmd[0]):
            ap.error("binary does not exist: %s" % cmd[0])
        if os.sep in cmd[0]:
            cmd[0] = os.path.abspath(cmd[0])

    if args.dump_job or args.dump_result:
        path, rel, name, i, flag = selected[0]
        test = _load(path)[name]
        entry = test["post"][args.fork][i]
        eid = convert.entry_id(name, i)
        if args.dump_job:
            job = evmfmt.encode_job(convert.build_job(test, entry))
            with open(args.dump_job, "wb") as f:
                f.write(job)
            print("job of %s: %d bytes -> %s" % (eid, len(job), args.dump_job), file=sys.stderr)
        if not cmd:
            if args.dump_result:
                ap.error("--dump-result needs a binary")
            return 0
        if args.dump_result:
            cls, info, res, job, raw = run_entry(cmd, args.timeout, test, entry, flag)
            with open(args.dump_result, "wb") as f:
                f.write(raw or b"")
            print("result of %s: %d bytes -> %s (%s)" % (eid, len(raw or b""), args.dump_result, cls),
                  file=sys.stderr)
        selected = selected[:1]
    if not cmd:
        ap.error("a binary is required")

    # Tasks: chunks of entries of one file, biggest files first so that they
    # do not end up alone at the tail.
    by_file = {}
    for path, rel, name, i, flag in selected:
        by_file.setdefault((path, rel), []).append((name, i, flag))
    tasks = []
    for (path, rel), items in sorted(by_file.items(), key=lambda kv: -len(kv[1])):
        for k in range(0, len(items), CHUNK):
            tasks.append((path, rel, items[k : k + CHUNK], cmd, args.timeout, args.fork, args.diff))

    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    t0 = time.monotonic()
    records = []
    done = 0
    last = t0
    total = len(selected)
    if args.jobs > 1 and len(tasks) > 1:
        pool = Pool(min(args.jobs, len(tasks)))
        results = pool.imap_unordered(run_chunk, tasks)
    else:
        pool = None
        results = map(run_chunk, tasks)
    try:
        for recs in results:
            records.extend(recs)
            done += len(recs)
            now = time.monotonic()
            if not args.quiet and (now - last >= 5 or done == total):
                print("  %d/%d entries, %.0f s" % (done, total, now - t0), file=sys.stderr)
                last = now
    finally:
        if pool:
            pool.terminate()
            pool.join()
    elapsed = time.monotonic() - t0

    order = {(rel, convert.entry_id(name, i)): n for n, (_, rel, name, i, _) in enumerate(selected)}
    records.sort(key=lambda r: order[(r["file"], r["id"])])

    report = make_report(args, cmd, records, elapsed, started)
    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w") as f:
            json.dump(report, f, indent=1)
            f.write("\n")

    if args.diff:
        shown = 0
        for r in records:
            if "diff" in r:
                if args.diff_max and shown >= args.diff_max:
                    print("… more entries do not pass; raise --diff-max to see them")
                    break
                print(r["diff"])
                shown += 1
        if shown:
            print("=" * 78)

    c = report["counts"]
    print(
        "entries %d: pass %d, fail %d, unsupported %d, harness-error %d   (%.1f s, %d workers)"
        % (c["total"], c["pass"], c["fail"], c["unsupported"], c["harness-error"], elapsed, args.jobs)
    )
    for reason, n in report["unsupported_by_reason"].items():
        print("  unsupported  %-40s %d" % (reason, n))
    for kind, n in report["fail_by_kind"].items():
        print("  fail         %-40s %d" % (kind, n))
    causes = {}
    for h in report["harness_errors"]:
        key = h["cause"].split(":")[0]
        causes[key] = causes.get(key, 0) + 1
    for cause, n in sorted(causes.items()):
        print("  harness-error %-39s %d" % (cause, n))
    for f in report["failures"][:5]:
        print("  FAIL %s" % f["id"])
    if len(report["failures"]) > 5:
        print("  … %d more failures in the report" % (len(report["failures"]) - 5))
    for h in report["harness_errors"][:5]:
        print("  HARNESS-ERROR %s: %s" % (h["id"], h["cause"]))
    nwarn = len(report["warnings"]["pass_but_gas_used_differs_from_receipt"])
    if nwarn:
        print("  warning: %d passing entries report a gas_used that differs from the fixture receipt" % nwarn)
    if args.report:
        print("report: %s" % args.report)
    return 0 if c["fail"] == 0 and c["harness-error"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
