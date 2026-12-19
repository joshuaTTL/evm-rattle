#!/usr/bin/env python3
"""Shrink a job on which an interpreter and revm disagree.

    fuzzreduce.py BINARY JOB [--also BINARY2] [--oracle STUB] [--out FILE]

Keeps making the job smaller for as long as fuzz.py's verdict on it stays the
same: the same kind (mismatch, extended mismatch, error, variant mismatch)
with the same signature (which fields differ, and for a status difference
which two statuses). The specification is not consulted while reducing; run
`fuzz.py BINARY --replay FILE --verbose` on the result to see what it says.

What it tries, round after round until nothing helps:
  * dropping pre-state accounts, storage slots, access-list entries,
    authorizations, blob hashes, block hashes, calldata, value;
  * for every piece of code (and the init code of a creation): cutting the
    tail off, deleting runs of instructions, and replacing runs of
    instructions by JUMPDESTs (which keeps every jump target where it was);
  * shortening PUSH constants to zero.
"""

import argparse
import os
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evmfmt  # noqa: E402
import fuzz  # noqa: E402
import fuzzgen  # noqa: E402


class Reducer:
    def __init__(self, bin_cmd, also_cmd, oracle_cmd, timeout):
        self.bin_cmd, self.also_cmd, self.timeout = bin_cmd, also_cmd, timeout
        self.oracle = fuzz.Oracle(oracle_cmd)
        self.tests = 0

    def key(self, job):
        try:
            raw = evmfmt.encode_job(job)
            evmfmt.decode_job(raw)  # still a well-formed job
        except Exception:
            return None
        self.tests += 1
        v = fuzz.judge(job, raw, self.bin_cmd, self.also_cmd, self.oracle, self.timeout, False)
        if v["verdict"] == "error":
            what = " | ".join(" ".join(e.split()[:4]) for e in v["errors"])
        elif v["verdict"] in ("mismatch", "extended"):
            what = v["signature"]
        else:
            what = ""
        return (v["verdict"], what, bool(v["variant"]))


def copy_job(job):
    out = dict(job)
    out["accounts"] = [dict(a, storage=list(a["storage"])) for a in job["accounts"]]
    out["access_list"] = [(a, list(k)) for a, k in job["access_list"]]
    out["authorizations"] = [dict(a) for a in job["authorizations"]]
    out["blob_hashes"] = list(job["blob_hashes"])
    out["block_hashes"] = list(job["block_hashes"])
    return out


def code_slots(job):
    """(getter, setter) for every piece of code in the job."""
    slots = []
    for i, a in enumerate(job["accounts"]):
        if a["code"] and not a["code"].startswith(b"\xef\x01\x00"):
            slots.append(("accounts", i))
    if job["to"] is None and job["data"]:
        slots.append(("data", None))
    return slots


def get_code(job, slot):
    return job["data"] if slot[0] == "data" else job["accounts"][slot[1]]["code"]


def with_code(job, slot, code):
    out = copy_job(job)
    if slot[0] == "data":
        out["data"] = bytes(code)
    else:
        out["accounts"][slot[1]]["code"] = bytes(code)
    return out


def reduce_job(r, job, log):
    want = r.key(job)
    if want is None or want[0] in ("match", "unsupported") and not want[2]:
        raise SystemExit("nothing to reduce: the verdict on this job is %r" % (want,))
    log("verdict to keep: %s" % (want,))

    def ok(candidate):
        return r.key(candidate) == want

    def size(j):
        return len(evmfmt.encode_job(j))

    progress = True
    while progress:
        progress = False
        before = size(job)

        # ---- whole items
        for field in ("accounts", "access_list", "authorizations", "blob_hashes"):
            i = 0
            while i < len(job[field]):
                if field == "accounts" and job[field][i]["address"] == job["sender"]:
                    i += 1
                    continue
                c = copy_job(job)
                del c[field][i]
                if ok(c):
                    job = c
                else:
                    i += 1
        for ai in range(len(job["accounts"])):
            si = 0
            while si < len(job["accounts"][ai]["storage"]):
                c = copy_job(job)
                del c["accounts"][ai]["storage"][si]
                if ok(c):
                    job = c
                else:
                    si += 1
        for li in range(len(job["access_list"])):
            ki = 0
            while ki < len(job["access_list"][li][1]):
                c = copy_job(job)
                del c["access_list"][li][1][ki]
                if ok(c):
                    job = c
                else:
                    ki += 1
        for field, value in (("block_hashes", []), ("value", 0), ("excess_blob_gas", 0)):
            if job[field]:
                c = copy_job(job)
                c[field] = value
                if ok(c):
                    job = c
        if job["to"] is not None:
            data = job["data"]
            while data:
                c = copy_job(job)
                c["data"] = data[: len(data) // 2]
                if not ok(c):
                    break
                job, data = c, c["data"]

        # ---- code
        for slot in code_slots(job):
            code = get_code(job, slot)
            # cut the tail off, at instruction boundaries
            ins = fuzzgen.instructions(code)
            lo, hi = 0, len(ins)  # shortest prefix (in instructions) that still works
            while lo < hi:
                mid = (lo + hi) // 2
                if ok(with_code(job, slot, code[: ins[mid]])):
                    hi = mid
                else:
                    lo = mid + 1
            if hi < len(ins) and ok(with_code(job, slot, code[: ins[hi]])):
                code = code[: ins[hi]]
                job = with_code(job, slot, code)
            # delete or neutralise runs of instructions, large runs first
            n = max(1, len(fuzzgen.instructions(code)) // 2)
            while n >= 1:
                ins = fuzzgen.instructions(code) + [len(code)]
                i = 0
                while i < len(ins) - 1:
                    a, b = ins[i], ins[min(i + n, len(ins) - 1)]
                    cut = code[:a] + code[b:]
                    if ok(with_code(job, slot, cut)):
                        code = cut
                        job = with_code(job, slot, code)
                        ins = fuzzgen.instructions(code) + [len(code)]
                        continue
                    if code[a:b] != b"\x5b" * (b - a):
                        pad = code[:a] + b"\x5b" * (b - a) + code[b:]
                        if ok(with_code(job, slot, pad)):
                            code = pad
                            job = with_code(job, slot, code)
                            ins = fuzzgen.instructions(code) + [len(code)]
                    i += n
                n //= 2
            # PUSH constants to zero
            for a in fuzzgen.instructions(code):
                if a < len(code) and 0x60 <= code[a] <= 0x7F:
                    w = code[a] - 0x5F
                    if code[a + 1:a + 1 + w] != bytes(w) and a + 1 + w <= len(code):
                        z = code[:a + 1] + bytes(w) + code[a + 1 + w:]
                        if ok(with_code(job, slot, z)):
                            code = z
                            job = with_code(job, slot, code)
        after = size(job)
        log("round: %d -> %d bytes, %d tests so far" % (before, after, r.tests))
        progress = after < before
    return job


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("binary")
    ap.add_argument("job")
    ap.add_argument("--also")
    ap.add_argument("--oracle", default=fuzz.DEFAULT_ORACLE)
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--out", help="where to write the reduced job (default JOB.min.job)")
    args = ap.parse_args()
    bin_cmd = shlex.split(args.binary)
    bin_cmd[0] = os.path.expanduser(bin_cmd[0])
    also_cmd = None
    if args.also:
        also_cmd = shlex.split(args.also)
        also_cmd[0] = os.path.expanduser(also_cmd[0])
    with open(args.job, "rb") as f:
        job = evmfmt.decode_job(f.read())
    job["repeat"] = 1
    r = Reducer(bin_cmd, also_cmd, shlex.split(args.oracle), args.timeout)
    small = reduce_job(r, job, lambda s: print(s, file=sys.stderr))
    out = args.out or (args.job[:-4] if args.job.endswith(".job") else args.job) + ".min.job"
    with open(out, "wb") as f:
        f.write(evmfmt.encode_job(small))
    r.oracle.close()
    print(evmfmt.format_job(small, full=True))
    print("reduced job: %s (%d bytes, %d tests)" % (out, len(evmfmt.encode_job(small)), r.tests))
    return 0


if __name__ == "__main__":
    sys.exit(main())
