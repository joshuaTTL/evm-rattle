#!/usr/bin/env python3
"""What the fuzzer's cases execute: opcode coverage of a sample.

    fuzzcov.py --count N --seed S --jobs J [--limit SECONDS] [--out FILE.json]

Runs the first N cases of fuzz.py's seed S through the Osaka executable
specification (specrun.py) with its tracer switched on and counts, per
generator: every opcode executed, every precompile entered, every exception
raised inside a frame, and the deepest call. It answers "do the generated
programs get anywhere", which the mismatch count of a clean run cannot.

The specification is slow, so a case that needs more than --limit seconds is
cut off; what it executed until then still counts, and the number of cut-off
cases is reported.
"""

import argparse
import json
import os
import signal
import sys
import time
from collections import Counter
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fuzz  # noqa: E402
import fuzzgen  # noqa: E402
import specrun  # noqa: E402

G = {}


class _TooSlow(BaseException):
    pass


def _alarm(_signum, _frame):
    raise _TooSlow()


def init_worker(seed, corpus, limit):
    G.update(seed=seed, corpus=corpus, limit=limit)
    specrun._load()
    signal.signal(signal.SIGALRM, _alarm)


def run_chunk(indices):
    import ethereum.trace as trace

    out = {g: Counter() for g in ("random", "mutated")}

    for i in indices:
        gen, job = fuzz.case_job(G["seed"], i, G["corpus"])
        c = out[gen]
        c["cases"] += 1
        depth = [0]

        def tracer(evm, event, c=c, depth=depth):
            if isinstance(event, trace.OpStart):
                c["op", event.op.name] += 1
                d = int(evm.message.depth)
                if d > depth[0]:
                    depth[0] = d
            elif isinstance(event, trace.PrecompileStart):
                c["precompile", int.from_bytes(event.address, "big")] += 1
            elif isinstance(event, trace.OpException):
                c["exception", type(event.error).__name__] += 1

        old = trace.set_evm_trace(tracer)
        signal.setitimer(signal.ITIMER_REAL, G["limit"])
        try:
            res = specrun.run_spec(job)
            c["status", res["status"]] += 1
        except _TooSlow:
            c["cut off"] += 1
        except specrun.SpecUnavailable:
            c["unavailable"] += 1
        except RecursionError:
            c["recursion limit"] += 1
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            trace.set_evm_trace(old)
        c["depth", min(depth[0], 9)] += 1
        if depth[0] > c["max depth"]:
            c["max depth"] = depth[0]
    return {g: dict(c) for g, c in out.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--count", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--limit", type=float, default=5.0, help="seconds per case")
    ap.add_argument("--fixtures", default=fuzz.DEFAULT_FIXTURES)
    ap.add_argument("--extra-jobs", default=fuzz.DEFAULT_EXTRA)
    ap.add_argument("--out", help="write the full counts here as JSON")
    args = ap.parse_args()

    corpus, _ = fuzzgen.load_corpus(args.fixtures, args.extra_jobs, os.path.join(HERE, "out"),
                                    jobs=max(1, min(args.jobs, 8)))
    m = specrun._load()
    from ethereum.forks.osaka.vm.instructions import Ops

    all_ops = [op.name for op in Ops]
    indices = list(range(args.count))
    chunks = [indices[k:k + 20] for k in range(0, len(indices), 20)]
    total = {g: Counter() for g in ("random", "mutated")}
    t0 = time.monotonic()
    with Pool(args.jobs, initializer=init_worker, initargs=(args.seed, corpus, args.limit)) as pool:
        for part in pool.imap_unordered(run_chunk, chunks):
            for g, c in part.items():
                mx = max(total[g]["max depth"], c.get("max depth", 0))
                total[g].update(c)
                total[g]["max depth"] = mx
    wall = time.monotonic() - t0

    report = {"seed": args.seed, "count": args.count, "limit_seconds": args.limit,
              "wall_seconds": round(wall, 1), "opcodes_in_osaka": len(all_ops), "generators": {}}
    both = Counter()
    for g, c in total.items():
        ops = {k[1]: n for k, n in c.items() if isinstance(k, tuple) and k[0] == "op"}
        both.update(ops)
        report["generators"][g] = {
            "cases": c["cases"],
            "cut_off": c["cut off"],
            "specification_unavailable": c["unavailable"],
            "recursion_limit": c["recursion limit"],
            "status": {fuzz.evmfmt.STATUS_NAMES[k[1]]: n for k, n in sorted(
                (k, n) for k, n in c.items() if isinstance(k, tuple) and k[0] == "status")},
            "opcodes_executed_total": sum(ops.values()),
            "distinct_opcodes_executed": len(ops),
            "opcodes_never_executed": [o for o in all_ops if o not in ops],
            "least_executed": sorted(ops.items(), key=lambda kv: kv[1])[:12],
            "deepest_call": c["max depth"],
            "cases_by_deepest_call": {("%d" % k[1]) + ("+" if k[1] == 9 else ""): n for k, n in sorted(
                (k, n) for k, n in c.items() if isinstance(k, tuple) and k[0] == "depth")},
            "precompile_calls": {"0x%x" % k[1]: n for k, n in sorted(
                (k, n) for k, n in c.items() if isinstance(k, tuple) and k[0] == "precompile")},
            "exceptions_in_frames": {k[1]: n for k, n in sorted(
                (k, n) for k, n in c.items() if isinstance(k, tuple) and k[0] == "exception")},
            "opcode_counts": dict(sorted(ops.items())),
        }
    report["distinct_opcodes_executed"] = len(both)
    report["opcodes_never_executed"] = [o for o in all_ops if o not in both]
    if args.out:
        with open(args.out, "w") as f:
            json.dump(report, f, indent=1)
            f.write("\n")
    for g, r in report["generators"].items():
        print("%s: %d cases (%d cut off after %gs), %d opcodes executed, %d of %d distinct, "
              "deepest call %d" % (g, r["cases"], r["cut_off"], args.limit,
                                   r["opcodes_executed_total"], r["distinct_opcodes_executed"],
                                   len(all_ops), r["deepest_call"]))
        print("  never executed: %s" % (", ".join(r["opcodes_never_executed"]) or "none"))
        print("  least executed: %s" % ", ".join("%s %d" % kv for kv in r["least_executed"]))
        print("  precompile calls: %s" % ", ".join("%s: %d" % kv for kv in r["precompile_calls"].items()))
        print("  exceptions: %s" % ", ".join("%s %d" % kv for kv in r["exceptions_in_frames"].items()))
        print("  cases by deepest call: %s" % r["cases_by_deepest_call"])
    print("both: %d of %d opcodes executed; never: %s; %.0f s" % (
        len(both), len(all_ops), ", ".join(report["opcodes_never_executed"]) or "none", wall))
    return 0


if __name__ == "__main__":
    sys.exit(main())
