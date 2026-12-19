#!/usr/bin/env python3
"""Benchmark evm-rattle builds against revm and evmone on the jobs in bench/jobs.

    ~/work/venv/bin/python bench/run_bench.py --label LABEL \\
        --evm-rattle "NAME=PATH" [--evm-rattle "NAME2=PATH2"] \\
        [--engines revm,evmone-baseline,evmone-advanced] [--workloads a,b,...] \\
        [--runs 10] [--core K] [--out bench/results/LABEL] [--heldout] [--check-only]

For each workload:

 1. Check. Every engine executes the job once. Status, gas used, return data and the
    hash of the logs must be identical across all engines (and equal to the answer
    recorded in the job's metadata). Otherwise the workload is marked MISMATCH, the
    differing fields are printed, and nothing is timed for it.
 2. Calibrate. Per engine, an iteration count N is chosen so that N executions take
    about --target-ms (default 1000 ms).
 3. Time. --runs rounds (default 10) after one discarded warm-up round. In every round
    each engine is measured once, in an order that rotates from round to round, so that
    slow drift of the machine hits all engines alike. Every process is pinned to one
    core with `taskset -c K`.

How one run is timed:

  revm, evmone-baseline, evmone-advanced
      bench/drivers/{revm-bench,evmone-bench}: the driver builds the pre-state, runs
      N/10 untimed executions, then times N executions of the whole transaction with a
      monotonic clock inside the process. One process per run.
  evm-rattle (no clock of its own)
      The job is written with repeat = N1 and with repeat = N2 = N1 + N (the u32 at
      byte offset 8). The binary is run on each (stdin from the file, stdout to a
      pipe) and the wall time is taken around the process with time.perf_counter_ns.
      The run's time is t(N2) - t(N1): process start, parsing, state set-up and
      writing the result cancel. The order of the two measurements alternates from
      round to round. N1 = max(1, N/4).

Reported per engine and workload: median, minimum and spread ((max - min) / median) of
the time of ONE execution, and Mgas/s = gas used / median time. "time / revm" is the
engine's median time divided by revm's (2.00 means twice as slow as revm).

Outputs in --out: timings.json (all raw runs) and table.md. Both carry the label.
--out defaults to bench/results/LABEL, or bench/results/LABEL-heldout with --heldout.

--revm-bench PATH, --evmone-bench PATH
              use another build of a driver (for example evmone-bench built against a
              different evmone build tree). The path and sha256 of every binary are
              recorded in both outputs.
--heldout     use bench/jobs-heldout instead of bench/jobs
--check-only  step 1 only: no calibration, no timing. Writes check.json and check.md,
              and only when --out is given. For held-out jobs it prints nothing but
              the verdict.

Exit code: 0 all workloads agreed (and were timed), 1 a mismatch or an engine error,
2 bad usage.
"""

import argparse
import datetime
import hashlib
import json
import math
import os
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "harness"))

import evmfmt  # noqa: E402  (harness/evmfmt.py)

REVM_BENCH = os.path.join(HERE, "drivers/revm-bench/target/release/revm-bench")
EVMONE_BENCH = os.path.join(HERE, "drivers/evmone-bench/build/evmone-bench")
DEFAULT_CORE = 12
DRIVER_ENGINES = ("revm", "evmone-baseline", "evmone-advanced")
# The order of the table. Other jobs found in the directory follow alphabetically.
ORDER = ["snailtracer_pixel", "snailtracer_oog", "erc20_transfer", "erc20_mint_loop",
         "loop_arith", "loop_divmod", "loop_exp", "loop_keccak32", "loop_keccak1k",
         "loop_memory", "loop_jumpi", "storage_warm"]
FIELDS = ("status", "gas_used", "output", "logs_hash")


class EngineError(Exception):
    pass


def keccak256(data):
    from Crypto.Hash import keccak  # pycryptodome, in the venv
    return keccak.new(digest_bits=256, data=bytes(data)).digest()


def logs_hash(logs):
    """keccak256 of the log list as FORMAT.md's result encodes it (as the drivers do)."""
    enc = bytearray(struct.pack("<I", len(logs)))
    for log in logs:
        enc += log["address"]
        enc += struct.pack("<I", len(log["topics"]))
        for t in log["topics"]:
            enc += t
        enc += struct.pack("<I", len(log["data"]))
        enc += log["data"]
    return keccak256(enc).hex()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------------ engines

class Engine:
    """One thing that executes jobs. `name` is what tables and JSON call it."""

    def __init__(self, name, kind, path, core, timeout):
        self.name = name
        self.kind = kind            # "driver" or "evm-rattle"
        self.path = path
        self.core = core
        self.timeout = timeout
        self.extra = []
        if name == "evmone-baseline":
            self.extra = ["--vm", "baseline"]
        elif name == "evmone-advanced":
            self.extra = ["--vm", "advanced"]

    def describe(self):
        return {"kind": self.kind, "path": self.path, "sha256": sha256_file(self.path),
                "args": self.extra}

    def _taskset(self):
        return ["taskset", "-c", str(self.core)]

    # -- drivers

    def _driver(self, job_path, iters, runs, warmup_iters):
        cmd = self._taskset() + [self.path, job_path, "--iters", str(iters), "--runs",
                                 str(runs), "--warmup-iters", str(warmup_iters)] + self.extra
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            raise EngineError("%s: timed out after %d s" % (self.name, self.timeout))
        if p.returncode != 0:
            raise EngineError("%s: exit code %d: %s" % (
                self.name, p.returncode, p.stderr.decode(errors="replace").strip()[-400:]))
        try:
            return json.loads(p.stdout)
        except ValueError:
            raise EngineError("%s: unreadable output %r" % (self.name, p.stdout[:200]))

    # -- evm-rattle

    def _rattle(self, job_file):
        """Run the binary on `job_file`; return (wall ns, stdout bytes)."""
        with open(job_file, "rb") as f:
            start = time.perf_counter_ns()
            try:
                p = subprocess.run(self._taskset() + [self.path], stdin=f,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=self.timeout)
            except subprocess.TimeoutExpired:
                raise EngineError("%s: timed out after %d s" % (self.name, self.timeout))
            elapsed = time.perf_counter_ns() - start
        if p.returncode not in (0, 2, 3):
            raise EngineError("%s: exit code %d: %s" % (
                self.name, p.returncode, p.stderr.decode(errors="replace").strip()[-400:]))
        return elapsed, p.stdout

    @staticmethod
    def _rattle_answer(stdout):
        try:
            r = evmfmt.decode_result(stdout)
        except Exception as e:  # noqa: BLE001
            raise EngineError("unreadable result (%s): %r" % (e, stdout[:60]))
        a = {"status": r["status"], "gas_used": r["gas_used"], "output": r["output"].hex(),
             "logs_hash": logs_hash(r["logs"])}
        if r["status"] != 0 and r["reason"]:
            a["reason"] = r["reason"]
        return a

    # -- the three operations

    def answer(self, job):
        """Execute once; return {status, gas_used, output, logs_hash}."""
        if self.kind == "driver":
            r = self._driver(job.path, 1, 0, 0)
            return {k: r[k] for k in FIELDS}
        _, out = self._rattle(job.with_repeat(1))
        return self._rattle_answer(out)

    def calibrate(self, job, target_ns):
        """Pick N so that N executions take about target_ns. Returns (N, ns per exec)."""
        if self.kind == "driver":
            k = 1
            while True:
                t = self._driver(job.path, k, 1, 0)["runs_ns"][0]
                if t >= 50_000_000 or k >= 1 << 30:
                    break
                k = max(2 * k, min(1 << 30, math.ceil(k * 200_000_000 / max(t, 1))))
            per = t / k
        else:
            base = min(self._rattle(job.with_repeat(1))[0] for _ in range(3))
            m = 1
            while True:
                t = self._rattle(job.with_repeat(1 + m))[0]
                diff = t - base
                if diff >= 200_000_000:
                    break
                if m >= 1 << 24:
                    raise EngineError(
                        "%s: the run time does not grow with the repeat count (repeat 1: "
                        "%.1f ms, repeat %d: %.1f ms); does the binary honour `repeat`?"
                        % (self.name, base / 1e6, 1 + m, t / 1e6))
                if diff > 5_000_000:
                    m = max(2 * m, math.ceil(m * 400_000_000 / diff))
                else:
                    m *= 8
            per = max(diff, 1) / m
        n = min(max(1, round(target_ns / per)), 1 << 30)   # repeat is a u32
        return n, per

    def timed_run(self, job, n, expected, flip):
        """Time n executions. Returns (ns for n executions, raw detail)."""
        if self.kind == "driver":
            r = self._driver(job.path, n, 1, max(1, n // 10))
            if {k: r[k] for k in FIELDS} != expected:
                raise EngineError("%s: the answer changed during timing" % self.name)
            return r["runs_ns"][0], None
        n1 = max(1, n // 4)
        n2 = n1 + n
        times = {}
        for count in ((n2, n1) if flip else (n1, n2)):
            t, out = self._rattle(job.with_repeat(count))
            a = self._rattle_answer(out)
            if {k: a[k] for k in FIELDS} != expected:
                raise EngineError("%s: the answer changed during timing (repeat %d)"
                                  % (self.name, count))
            times[count] = t
        return times[n2] - times[n1], {"n1": n1, "n2": n2, "t_n1_ns": times[n1],
                                       "t_n2_ns": times[n2]}


class Job:
    def __init__(self, directory, name, scratch):
        self.name = name
        self.path = os.path.join(directory, name + ".job")
        with open(self.path, "rb") as f:
            self.blob = f.read()
        with open(os.path.join(directory, name + ".json")) as f:
            self.meta = json.load(f)
        if hashlib.sha256(self.blob).hexdigest() != self.meta["job_sha256"]:
            raise SystemExit("%s: the job file does not match its metadata (job_sha256); "
                             "regenerate with bench/workloads/make_workloads.py" % name)
        if self.blob[:4] != b"EVMJ" or struct.unpack("<I", self.blob[8:12])[0] != 1:
            raise SystemExit("%s: not a job with repeat 1" % name)
        self.scratch = scratch
        self._written = {}

    def with_repeat(self, n):
        """Path of a copy of the job with repeat = n (the u32 LE at byte offset 8)."""
        if n not in self._written:
            path = os.path.join(self.scratch, "%s.repeat%d.job" % (self.name, n))
            with open(path, "wb") as f:
                f.write(self.blob[:8] + struct.pack("<I", n) + self.blob[12:])
            self._written[n] = path
        return self._written[n]

    def cleanup(self):
        for path in self._written.values():
            os.remove(path)
        self._written = {}


# ---------------------------------------------------------------------- the machine

def siblings(core):
    try:
        with open("/sys/devices/system/cpu/cpu%d/topology/thread_siblings_list" % core) as f:
            text = f.read().strip()
    except OSError:
        return [core]
    out = []
    for part in text.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def cpu_busy(cores, seconds=0.5):
    """Fraction of time each of `cores` was not idle over `seconds`."""
    def sample():
        vals = {}
        with open("/proc/stat") as f:
            for line in f:
                parts = line.split()
                if parts[0].startswith("cpu") and parts[0][3:].isdigit() \
                        and int(parts[0][3:]) in cores:
                    nums = [int(x) for x in parts[1:9]]
                    vals[int(parts[0][3:])] = (sum(nums), nums[3] + nums[4])
        return vals
    a = sample()
    time.sleep(seconds)
    b = sample()
    out = {}
    for c in cores:
        total = b[c][0] - a[c][0]
        idle = b[c][1] - a[c][1]
        out[c] = 0.0 if total <= 0 else round(1 - idle / total, 3)
    return out


def cpu_ticks(core):
    """(total, idle) jiffies of one core since boot."""
    with open("/proc/stat") as f:
        for line in f:
            parts = line.split()
            if parts[0] == "cpu%d" % core:
                nums = [int(x) for x in parts[1:9]]
                return sum(nums), nums[3] + nums[4]
    return 0, 0


def busy_between(a, b):
    total = b[0] - a[0]
    return 0.0 if total <= 0 else round(1 - (b[1] - a[1]) / total, 3)


def pick_core():
    """The least busy core (over one second) whose sibling is idle too; never core 0."""
    n = os.cpu_count()
    busy = cpu_busy(list(range(n)), 1.0)
    best = None
    for c in range(n):
        group = siblings(c)
        if 0 in group or c != max(group):     # one candidate per physical core
            continue
        load = max(busy[x] for x in group)
        if best is None or load < best[0] or (load == best[0] and c > best[1]):
            best = (load, c)
    return best[1] if best else DEFAULT_CORE


def machine_info():
    model = ""
    with open("/proc/cpuinfo") as f:
        for line in f:
            if line.startswith("model name"):
                model = line.split(":", 1)[1].strip()
                break
    u = os.uname()
    return {"host": u.nodename, "kernel": u.release, "cpu": model,
            "logical_cpus": os.cpu_count(), "loadavg": list(os.getloadavg())}


# ---------------------------------------------------------------------- formatting

def fmt_ms(ns):
    ms = ns / 1e6
    if ms >= 100:
        return "%.1f" % ms
    if ms >= 1:
        return "%.3f" % ms
    return "%.5f" % ms


def fmt_ratio(x):
    return "" if x is None else "%.2f" % x


def geomean(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def short(value):
    s = str(value)
    if len(s) <= 72:
        return s
    return "%s... (%d hex digits, sha256 %s)" % (
        s[:40], len(s), hashlib.sha256(s.encode()).hexdigest()[:16])


# ----------------------------------------------------------------------------- main

def parse_args():
    ap = argparse.ArgumentParser(
        description="Benchmark evm-rattle builds against revm and evmone.",
        epilog="See the module docstring for the method.")
    ap.add_argument("--label", required=True,
                    help="names the build(s) being measured; printed in every output")
    ap.add_argument("--evm-rattle", action="append", default=[], metavar="NAME=PATH",
                    help="an evm-rattle binary (job on stdin, result on stdout); repeatable")
    ap.add_argument("--engines", default=",".join(DRIVER_ENGINES),
                    help="baseline engines, comma separated (default: %(default)s); "
                         "'none' for no baseline")
    ap.add_argument("--workloads", default=None,
                    help="comma separated job names (default: every job of the suite "
                         "whose metadata says default)")
    ap.add_argument("--runs", type=int, default=10, help="timed runs per engine (>= 10)")
    ap.add_argument("--core", default=str(DEFAULT_CORE),
                    help="the core every process is pinned to (default %(default)s); "
                         "'auto' picks the least busy core whose hyperthread sibling is "
                         "also idle, never core 0")
    ap.add_argument("--out", default=None)
    ap.add_argument("--heldout", action="store_true", help="use bench/jobs-heldout")
    ap.add_argument("--check-only", action="store_true",
                    help="equality check only, no timing")
    ap.add_argument("--target-ms", type=float, default=1000.0,
                    help="aimed duration of one timed run (default %(default)s)")
    ap.add_argument("--timeout", type=int, default=1800,
                    help="seconds before one engine process is given up (default %(default)s)")
    ap.add_argument("--revm-bench", default=REVM_BENCH,
                    help="the revm driver binary (default: bench/drivers/revm-bench/...)")
    ap.add_argument("--evmone-bench", default=EVMONE_BENCH,
                    help="the evmone driver binary (default: bench/drivers/evmone-bench/...)")
    ap.add_argument("--allow-fewer-runs", action="store_true",
                    help="permit --runs below 10 (for testing the tooling only)")
    return ap.parse_args()


def main():
    args = parse_args()
    sys.stdout.reconfigure(line_buffering=True)   # progress is visible when redirected
    if args.runs < 10 and not args.allow_fewer_runs and not args.check_only:
        print("--runs must be at least 10 (or pass --allow-fewer-runs)", file=sys.stderr)
        return 2
    if not args.label.strip() or any(c in args.label for c in "/\\\n"):
        print("bad --label", file=sys.stderr)
        return 2
    if args.core == "auto":
        args.core = pick_core()
    else:
        try:
            args.core = int(args.core)
        except ValueError:
            print("--core takes a number or 'auto'", file=sys.stderr)
            return 2

    # ---- engines
    engines = []
    names = [] if args.engines in ("", "none") else args.engines.split(",")
    for name in names:
        if name not in DRIVER_ENGINES:
            print("unknown engine %r (known: %s)" % (name, ", ".join(DRIVER_ENGINES)),
                  file=sys.stderr)
            return 2
        path = os.path.abspath(os.path.expanduser(
            args.revm_bench if name == "revm" else args.evmone_bench))
        if not os.path.exists(path):
            print("%s not built: %s" % (name, path), file=sys.stderr)
            return 2
        engines.append(Engine(name, "driver", path, args.core, args.timeout))
    seen = set(names)
    for spec in args.evm_rattle:
        if "=" not in spec:
            print("--evm-rattle takes NAME=PATH", file=sys.stderr)
            return 2
        name, path = spec.split("=", 1)
        path = os.path.abspath(os.path.expanduser(path))
        full = "evm-rattle:" + name
        if not name or full in seen or not os.path.isfile(path) or not os.access(path, os.X_OK):
            print("--evm-rattle %s: empty or repeated name, or not an executable file" % spec,
                  file=sys.stderr)
            return 2
        seen.add(full)
        engines.append(Engine(full, "evm-rattle", path, args.core, args.timeout))
    if not engines:
        print("no engines", file=sys.stderr)
        return 2
    if shutil.which("taskset") is None:
        print("taskset not found", file=sys.stderr)
        return 2

    # ---- workloads
    suite = "heldout" if args.heldout else "main"
    directory = os.path.join(HERE, "jobs-heldout" if args.heldout else "jobs")
    available = sorted(f[:-4] for f in os.listdir(directory) if f.endswith(".job"))
    available.sort(key=lambda n: (ORDER.index(n) if n in ORDER else len(ORDER), n))
    scratch = tempfile.mkdtemp(prefix="run_bench.")
    if args.workloads:
        wanted = args.workloads.split(",")
        missing = [w for w in wanted if w not in available]
        if missing:
            print("no such job in %s: %s" % (directory, ", ".join(missing)), file=sys.stderr)
            return 2
    else:
        wanted = available
    jobs = [Job(directory, n, scratch) for n in wanted]
    if not args.workloads:
        jobs = [j for j in jobs if j.meta.get("default", True)]

    out_dir = args.out
    if out_dir is None and not args.check_only:
        out_dir = os.path.join(HERE, "results", args.label + ("-heldout" if args.heldout else ""))
    if out_dir:
        out_dir = os.path.abspath(os.path.expanduser(out_dir))
        os.makedirs(out_dir, exist_ok=True)

    # ---- the core: keep this process off it, and see whether it is idle
    cores = siblings(args.core)
    try:
        others = set(os.sched_getaffinity(0)) - set(cores)
        if others:
            os.sched_setaffinity(0, others)
    except (AttributeError, OSError):
        pass
    busy_start = cpu_busy(cores)
    quiet = args.heldout and args.check_only
    print("label: %s   suite: %s   core: %d (hyperthread siblings %s, busy before the run: %s)"
          % (args.label, suite, args.core, cores, busy_start))
    if max(busy_start.values()) > 0.05:
        print("WARNING: core %d or its sibling is not idle" % args.core)

    started = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc = {
        "label": args.label,
        "suite": suite,
        "mode": "check-only" if args.check_only else "timing",
        "started_utc": started,
        "machine": machine_info(),
        "core": args.core,
        "core_siblings": cores,
        "core_busy_before": busy_start,
        "runs": args.runs,
        "target_ms": args.target_ms,
        "time_unit": "runs_ns is the time of `iters` executions; per_exec_ns = runs_ns / iters",
        "engines": {e.name: e.describe() for e in engines},
        "workloads": {},
    }
    target_ns = args.target_ms * 1e6
    failures = 0

    for job in jobs:
        w = {"gas_limit": job.meta["gas_limit"], "description": job.meta["description"],
             "job_sha256": job.meta["job_sha256"]}
        doc["workloads"][job.name] = w

        # ---- 1. check
        answers, errors = {}, {}
        for e in engines:
            try:
                answers[e.name] = e.answer(job)
            except EngineError as err:
                errors[e.name] = str(err)
        w["answers"] = answers
        expected = job.meta.get("expected")
        reference = None
        if expected:
            reference = {"status": expected["status"], "gas_used": expected["gas_used"],
                         "logs_hash": expected["logs_hash"]}
        differing = []
        if answers:
            first = next(iter(answers.values()))
            for field in FIELDS:
                values = {n: a[field] for n, a in answers.items()}
                if len(set(values.values())) > 1:
                    differing.append(field)
                elif reference is not None and field in reference \
                        and first[field] != reference[field]:
                    differing.append(field + " (differs from the metadata)")
            if reference is not None and "output" not in differing and hashlib.sha256(
                    bytes.fromhex(first["output"])).hexdigest() != expected["output_sha256"]:
                differing.append("output (differs from the metadata)")
        if errors:
            w["verdict"] = "ERROR"
            w["errors"] = errors
        elif differing:
            w["verdict"] = "MISMATCH"
            w["differing"] = differing
        else:
            w["verdict"] = "AGREE"
            w["status"] = first["status"]
            w["gas_used"] = first["gas_used"]

        if w["verdict"] != "AGREE":
            failures += 1
            print("%-18s %s" % (job.name, w["verdict"]))
            for n, msg in errors.items():
                print("    %s" % msg)
            for field in differing:
                print("    %s:" % field)
                base = field.split(" ")[0]
                for n, a in answers.items():
                    print("        %-28s %s" % (n, short(a[base])))
                if reference is not None and base in reference:
                    print("        %-28s %s" % ("(metadata, from revm)", short(reference[base])))
            for n, a in answers.items():
                if "reason" in a:
                    print("    %s reason: %s" % (n, a["reason"]))
            job.cleanup()
            continue
        if quiet:
            print("%-18s AGREE (%d engines)" % (job.name, len(engines)))
        else:
            print("%-18s AGREE (%d engines)  status %d  gas %d  output %s" % (
                job.name, len(engines), first["status"], first["gas_used"],
                short(first["output"])))
        if args.check_only:
            job.cleanup()
            continue

        # ---- 2. calibrate, 3. time
        answer = {k: first[k] for k in FIELDS}
        timings = {}
        others = [c for c in cores if c != args.core]
        ticks_before = {c: cpu_ticks(c) for c in others}
        try:
            for e in engines:
                n, per = e.calibrate(job, target_ns)
                timings[e.name] = {"iters": n, "calibration_ns_per_exec": round(per),
                                   "runs_ns": [], "detail": []}
            for rnd in range(args.runs + 1):          # round 0 is the warm-up round
                order = engines[rnd % len(engines):] + engines[:rnd % len(engines)]
                for e in order:
                    t = timings[e.name]
                    ns, detail = e.timed_run(job, t["iters"], answer, flip=bool(rnd % 2))
                    if rnd == 0:
                        continue
                    t["runs_ns"].append(ns)
                    if detail:
                        t["detail"].append(detail)
        except EngineError as err:
            failures += 1
            w["timing_error"] = str(err)       # the equality verdict stays AGREE
            print("    ERROR while timing: %s" % err)
            job.cleanup()
            continue
        bad = [name for name, t in timings.items() if statistics.median(t["runs_ns"]) <= 0]
        if bad:
            # Only possible for the difference of two process times.
            failures += 1
            w["timing_error"] = "non-positive median time for " + ", ".join(bad)
            w["raw_timings"] = timings
            print("    ERROR: non-positive median time for %s" % ", ".join(bad))
            job.cleanup()
            continue
        for name, t in timings.items():
            if not t["detail"]:
                del t["detail"]
            per = [r / t["iters"] for r in t["runs_ns"]]
            med = statistics.median(per)
            t["per_exec_ns"] = per
            t["median_ns"] = med
            t["min_ns"] = min(per)
            t["max_ns"] = max(per)
            t["spread"] = (max(per) - min(per)) / med
            t["mgas_per_s"] = first["gas_used"] / med * 1e3
        for name, t in timings.items():
            for base in ("revm", "evmone-advanced"):
                if base in timings:
                    t["time_ratio_to_" + base] = t["median_ns"] / timings[base]["median_ns"]
            print("    %-28s N=%-8d median %s ms  min %s ms  spread %.1f%%  %.1f Mgas/s%s" % (
                name, t["iters"], fmt_ms(t["median_ns"]), fmt_ms(t["min_ns"]),
                100 * t["spread"], t["mgas_per_s"],
                "  %.2fx revm" % t["time_ratio_to_revm"] if "time_ratio_to_revm" in t else ""))
        w["timings"] = timings
        # How busy the hyperthread sibling(s) of the pinned core were meanwhile: work
        # there shares the physical core with the measurement.
        w["sibling_busy"] = max(
            [busy_between(ticks_before[c], cpu_ticks(c)) for c in others] or [0.0])
        if w["sibling_busy"] > 0.05:
            print("    WARNING: the hyperthread sibling was %.0f%% busy during this workload"
                  % (100 * w["sibling_busy"]))
        job.cleanup()

    shutil.rmtree(scratch, ignore_errors=True)
    doc["core_busy_after"] = cpu_busy(cores)
    doc["machine"]["loadavg_end"] = list(os.getloadavg())
    doc["finished_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")

    # ---- geometric means over the workloads that were timed
    if not args.check_only:
        doc["geomean"] = {}
        for e in engines:
            g = {}
            for base in ("revm", "evmone-advanced"):
                key = "time_ratio_to_" + base
                vals = [w["timings"][e.name][key] for w in doc["workloads"].values()
                        if "timings" in w and key in w["timings"].get(e.name, {})]
                if vals:
                    g[key] = geomean(vals)
                    g[key + "_workloads"] = len(vals)
            doc["geomean"][e.name] = g

    text = render(doc, quiet)
    if out_dir:
        stem = "check" if args.check_only else "timings"
        with open(os.path.join(out_dir, stem + ".json"), "w") as f:
            json.dump(doc, f, indent=1)
            f.write("\n")
        with open(os.path.join(out_dir, "check.md" if args.check_only else "table.md"), "w") as f:
            f.write(text)
        print("\nwritten: %s" % out_dir)
    print()
    print(text)
    return 1 if failures else 0


def render(doc, quiet):
    """The Markdown report (table.md, or check.md in check-only mode)."""
    L = []
    check_only = doc["mode"] == "check-only"
    L.append("# evm-rattle benchmark: `%s`%s" % (
        doc["label"], " (equality check only)" if check_only else ""))
    L.append("")
    L.append("- Label: **%s**" % doc["label"])
    L.append("- Suite: %s (%d workloads)" % (
        "held-out (bench/jobs-heldout)" if doc["suite"] == "heldout" else "main (bench/jobs)",
        len(doc["workloads"])))
    L.append("- Run: %s to %s on %s (%s, kernel %s)" % (
        doc["started_utc"], doc["finished_utc"], doc["machine"]["host"], doc["machine"]["cpu"],
        doc["machine"]["kernel"]))
    L.append("- Core: every process pinned with `taskset -c %d`; busy fraction of the core "
             "and its hyperthread sibling before the run %s, after %s; load average at "
             "start %.2f, at end %.2f" % (
                 doc["core"], doc["core_busy_before"], doc["core_busy_after"],
                 doc["machine"]["loadavg"][0], doc["machine"]["loadavg_end"][0]))
    L.append("- Engines:")
    for name, e in doc["engines"].items():
        L.append("  - `%s`: `%s` %s (sha256 %s)" % (
            name, e["path"], " ".join(e["args"]), e["sha256"][:16]))
    L.append("")
    verdicts = [w["verdict"] for w in doc["workloads"].values()]
    L.append("Equality check (status, gas used, return data, logs hash identical across all "
             "engines and equal to the job's metadata): %d of %d workloads agree." % (
                 verdicts.count("AGREE"), len(verdicts)))
    L.append("")
    if check_only:
        if quiet:
            L.append("| workload | verdict |")
            L.append("| --- | --- |")
            for name, w in doc["workloads"].items():
                L.append("| %s | %s |" % (name, w["verdict"]))
        else:
            L.append("| workload | verdict | status | gas used | output sha256 |")
            L.append("| --- | --- | --- | ---: | --- |")
            for name, w in doc["workloads"].items():
                if w["verdict"] == "AGREE":
                    out = next(iter(w["answers"].values()))["output"]
                    L.append("| %s | AGREE | %d | %d | %s |" % (
                        name, w["status"], w["gas_used"],
                        hashlib.sha256(bytes.fromhex(out)).hexdigest()[:16]))
                else:
                    L.append("| %s | %s | | | |" % (name, w["verdict"]))
        L.append("")
        return "\n".join(L) + "\n"

    L.append("Times are for ONE execution of the transaction: median and minimum over %d "
             "runs, spread = (max - min) / median. Mgas/s = gas used / median time. "
             "\"time / revm\" = this engine's median time divided by revm's (above 1: slower "
             "than revm); likewise \"time / evmone-advanced\"." % doc["runs"])
    L.append("")
    L.append("N is the number of executions in one timed run. \"sibling busy\" is how busy "
             "the hyperthread sibling of the pinned core was while the workload was timed "
             "(work there shares the physical core; it should be near 0%).")
    L.append("")
    L.append("| workload | gas used | engine | N | median ms | min ms | spread | Mgas/s | "
             "time / revm | time / evmone-advanced | sibling busy |")
    L.append("| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for name, w in doc["workloads"].items():
        if "timings" not in w:
            L.append("| %s | | **%s** (not timed) | | | | | | | | |" % (
                name, "TIMING ERROR" if w["verdict"] == "AGREE" else w["verdict"]))
            continue
        for i, (ename, t) in enumerate(w["timings"].items()):
            L.append("| %s | %s | %s | %d | %s | %s | %.1f%% | %.1f | %s | %s | %s |" % (
                name if i == 0 else "", "{:,}".format(w["gas_used"]) if i == 0 else "",
                ename, t["iters"], fmt_ms(t["median_ns"]), fmt_ms(t["min_ns"]),
                100 * t["spread"], t["mgas_per_s"],
                fmt_ratio(t.get("time_ratio_to_revm")),
                fmt_ratio(t.get("time_ratio_to_evmone-advanced")),
                "%.0f%%" % (100 * w["sibling_busy"]) if i == 0 else ""))
    L.append("")
    timed = sum(1 for w in doc["workloads"].values() if "timings" in w)
    L.append("## Geometric mean over the %d timed workloads (label `%s`)" % (
        timed, doc["label"]))
    L.append("")
    if doc["suite"] != "main":
        L.append("(Held-out suite: these means are not part of the main result.)")
        L.append("")
    L.append("| engine | time / revm | time / evmone-advanced | workloads |")
    L.append("| --- | ---: | ---: | ---: |")
    for name, g in doc["geomean"].items():
        L.append("| %s | %s | %s | %s |" % (
            name, fmt_ratio(g.get("time_ratio_to_revm")),
            fmt_ratio(g.get("time_ratio_to_evmone-advanced")),
            g.get("time_ratio_to_revm_workloads",
                  g.get("time_ratio_to_evmone-advanced_workloads", ""))))
    L.append("")
    bad = [n for n, w in doc["workloads"].items() if "timings" not in w]
    if bad:
        L.append("Not timed (excluded from the means): %s." % ", ".join(bad))
        L.append("")
    for n, w in doc["workloads"].items():
        if "timing_error" in w:
            L.append("- %s: %s" % (n, w["timing_error"]))
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())
