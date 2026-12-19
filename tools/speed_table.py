#!/usr/bin/env python3
"""speed_table.py TIMINGS.json : the tables of RESULTS.md's Speed section, from the file that
bench/run_bench.py writes. Nothing is computed here but the formatting: medians, minima,
spreads, Mgas/s and ratios are the ones in the file."""
import json
import sys

ENGINES = ["evm-rattle:fast", "evm-rattle:reference", "revm", "evmone-baseline", "evmone-advanced"]
HEADS = ["fast", "reference", "revm", "evmone baseline", "evmone advanced"]


def ms(ns):
    v = ns / 1e6
    if v >= 100:
        return "%.1f" % v
    if v >= 0.1:
        return "%.3f" % v
    return "%.5f" % v


def main():
    t = json.load(open(sys.argv[1]))
    names = list(t["workloads"])
    out = []
    out.append("Label `%s`; %d timed runs per engine and workload after a warm-up, one process pinned to core %s; "
               "started %s, finished %s; load average before %s, after %s." % (
                   t["label"], t["runs"], t["core"], t["started_utc"], t.get("finished_utc", "?"),
                   t["machine"].get("loadavg"), t["machine"].get("loadavg_end")))
    out.append("")
    out.append("Median, ms per execution:")
    out.append("")
    out.append("| Workload | Gas | " + " | ".join("%s (ms)" % h for h in HEADS) + " | fast / revm |")
    out.append("|---|---:|" + "---:|" * (len(HEADS) + 1))
    for n in names:
        w = t["workloads"][n]
        tm = w.get("timings", {})
        cells = [ms(tm[e]["median_ns"]) if e in tm else "not reached" for e in ENGINES]
        ratio = "%.2f" % tm["evm-rattle:fast"]["time_ratio_to_revm"] if "evm-rattle:fast" in tm else "not reached"
        out.append("| %s | %s | %s | %s |" % (n, format(w["gas_used"], ","), " | ".join(cells), ratio))
    out.append("")
    out.append("Minimum, ms per execution, and spread ((max − min) / median) of the timed runs:")
    out.append("")
    out.append("| Workload | " + " | ".join(HEADS) + " |")
    out.append("|---|" + "---:|" * len(HEADS))
    for n in names:
        tm = t["workloads"][n].get("timings", {})
        cells = ["%s, %.1f%%" % (ms(tm[e]["min_ns"]), 100 * tm[e]["spread"]) if e in tm else "not reached" for e in ENGINES]
        out.append("| %s | %s |" % (n, " | ".join(cells)))
    out.append("")
    out.append("Mgas/s (gas used / median time):")
    out.append("")
    out.append("| Workload | " + " | ".join(HEADS) + " |")
    out.append("|---|" + "---:|" * len(HEADS))
    for n in names:
        tm = t["workloads"][n].get("timings", {})
        cells = ["%.0f" % tm[e]["mgas_per_s"] if e in tm else "not reached" for e in ENGINES]
        out.append("| %s | %s |" % (n, " | ".join(cells)))
    out.append("")
    g = t.get("geomean", {})
    out.append("Geometric mean of the time ratios over these %d workloads:" % len(names))
    out.append("")
    out.append("| Engine | time / revm | time / evmone advanced |")
    out.append("|---|---:|---:|")
    for e, h in zip(ENGINES, HEADS):
        if e in g:
            out.append("| %s | %.2f | %.2f |" % (h, g[e]["time_ratio_to_revm"], g[e]["time_ratio_to_evmone-advanced"]))
    print("\n".join(out))


if __name__ == "__main__":
    main()
