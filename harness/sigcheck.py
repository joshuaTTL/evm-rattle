#!/usr/bin/env python3
"""Check the two conventions the job format relies on, with real secp256k1
recovery (pure Python, no dependency):

  * the transaction's sender is supplied (fixture `sender`), not recovered;
  * an authorization's authority is supplied (fixture `signer`), not recovered.

For every post entry it recovers the sender from the entry's txbytes and the
authority of every authorization tuple, and compares with what the fixture
supplies. The interesting outputs are the entries where the range checks of
FORMAT.md pass and yet recovery fails or gives another address: a binary
without curve arithmetic cannot get those right.

    sigcheck.py [FIXTURES_DIR] [--jobs N] [--list]
"""

import argparse
import os
import sys
from collections import Counter
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import convert  # noqa: E402
from secp256k1 import (  # noqa: E402
    auth_signing_hash,
    range_ok,
    recover_address,
    tx_signing_hash,
)

def _check_file(arg):
    path, fork = arg
    c = Counter()
    notes = []
    for name, i, test, entry in convert.iter_entries(path, fork):
        eid = convert.entry_id(name, i)
        expect = entry.get("expectException")
        tag = "expects-exception" if expect else "expects-execution"
        sender = bytes.fromhex(test["transaction"]["sender"][2:])
        ty, h, recid, r, s = tx_signing_hash(bytes.fromhex(entry["txbytes"][2:]))
        if h is None or recid is None or not range_ok(r, s):
            verdict = "range-checks-fail"
        else:
            got = recover_address(h, r, s, recid)
            if got is None:
                verdict = "range-checks-pass,unrecoverable"
            elif got == sender:
                verdict = "recovered==sender"
            else:
                verdict = "recovered!=sender"
        c["tx: %s, %s" % (verdict, tag)] += 1
        if verdict not in ("recovered==sender",):
            notes.append("tx\t%s\t%s\t%s" % (verdict, expect, eid))
        for j, a in enumerate(test["transaction"].get("authorizationList") or []):
            yp = int(a.get("yParity", a.get("v")), 16)
            ar, as_ = int(a["r"], 16), int(a["s"], 16)
            signer = a.get("signer")
            if yp not in (0, 1) or not range_ok(ar, as_):
                verdict = "range-checks-fail"
            else:
                h = auth_signing_hash(
                    int(a["chainId"], 16), bytes.fromhex(a["address"][2:]), int(a["nonce"], 16)
                )
                got = recover_address(h, ar, as_, yp)
                if got is None:
                    verdict = "range-checks-pass,unrecoverable"
                elif signer is None:
                    verdict = "range-checks-pass,recovers-to-0x%s" % got.hex()
                elif got == bytes.fromhex(signer[2:]):
                    verdict = "recovered==signer"
                else:
                    verdict = "recovered!=signer"
            key = "auth: %s, %s" % (
                verdict.split("0x")[0],
                "signer supplied" if signer else "no signer",
            )
            c[key] += 1
            if verdict != "recovered==signer":
                notes.append("auth %d\t%s\tsigner=%s\t%s" % (j, verdict, signer, eid))
    return c, notes


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("fixtures", nargs="?", default=os.environ.get(
        "EVM_RATTLE_FIXTURES",
        os.path.expanduser("~/work/fixtures/fixtures/state_tests/for_osaka")))
    ap.add_argument("--fork", default="Osaka")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--list", action="store_true",
                    help="list every entry/tuple that is not a plain match")
    args = ap.parse_args()
    files = convert.fixture_files(args.fixtures)
    total = Counter()
    notes = []
    with Pool(args.jobs) as pool:
        for c, n in pool.imap_unordered(_check_file, [(f, args.fork) for f in files], chunksize=4):
            total.update(c)
            notes.extend(n)
    for k in sorted(total):
        print("%-70s %d" % (k, total[k]))
    if args.list:
        for n in sorted(notes):
            print(n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
