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
from stateroot import int_to_be, keccak256, rlp_decode, rlp_encode  # noqa: E402

P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8


def _jdouble(p):
    x, y, z = p
    if not y:
        return (0, 0, 0)
    ysq = y * y % P
    s = 4 * x * ysq % P
    m = 3 * x * x % P
    nx = (m * m - 2 * s) % P
    ny = (m * (s - nx) - 8 * ysq * ysq) % P
    nz = 2 * y * z % P
    return (nx, ny, nz)


def _jadd(p, q):
    if not p[2]:
        return q
    if not q[2]:
        return p
    x1, y1, z1 = p
    x2, y2, z2 = q
    z1z1 = z1 * z1 % P
    z2z2 = z2 * z2 % P
    u1 = x1 * z2z2 % P
    u2 = x2 * z1z1 % P
    s1 = y1 * z2 * z2z2 % P
    s2 = y2 * z1 * z1z1 % P
    if u1 == u2:
        if s1 != s2:
            return (0, 0, 0)
        return _jdouble(p)
    h = (u2 - u1) % P
    r = (s2 - s1) % P
    h2 = h * h % P
    h3 = h * h2 % P
    u1h2 = u1 * h2 % P
    nx = (r * r - h3 - 2 * u1h2) % P
    ny = (r * (u1h2 - nx) - s1 * h3) % P
    nz = h * z1 * z2 % P
    return (nx, ny, nz)


def _jmul(p, k):
    acc = (0, 0, 0)
    while k:
        if k & 1:
            acc = _jadd(acc, p)
        p = _jdouble(p)
        k >>= 1
    return acc


def _affine(p):
    if not p[2]:
        return None
    zi = pow(p[2], -1, P)
    zi2 = zi * zi % P
    return (p[0] * zi2 % P, p[1] * zi2 * zi % P)


def recover_address(msg_hash, r, s, y_parity):
    """secp256k1 public key recovery with recovery id y_parity (0 or 1), as
    the specification's secp256k1_recover. Returns the 20-byte address or
    None when no public key exists. The caller does the range checks."""
    if not (0 < r < N and 0 < s < N) or y_parity not in (0, 1):
        return None
    y2 = (pow(r, 3, P) + 7) % P
    y = pow(y2, (P + 1) // 4, P)
    if y * y % P != y2:
        return None  # r is not the x-coordinate of a curve point
    if y & 1 != y_parity:
        y = P - y
    z = int.from_bytes(msg_hash, "big")
    rinv = pow(r, -1, N)
    q = _jadd(_jmul((GX, GY, 1), (-z * rinv) % N), _jmul((r, y, 1), (s * rinv) % N))
    pub = _affine(q)
    if pub is None:
        return None  # the point at infinity is not a public key
    return keccak256(pub[0].to_bytes(32, "big") + pub[1].to_bytes(32, "big"))[12:]


def range_ok(r, s):
    return 0 < r < N and 0 < s <= N // 2


def tx_signing_hash(txbytes):
    """(tx type, signing hash or None, v-or-y_parity as recovery id or None,
    r, s) for a signed transaction, following the specification's
    signing_hash_* functions."""
    b0 = txbytes[0]
    if b0 >= 0xC0:
        f = rlp_decode(txbytes)
        v = int.from_bytes(f[6], "big")
        r = int.from_bytes(f[7], "big")
        s = int.from_bytes(f[8], "big")
        if v in (27, 28):
            return 0, keccak256(rlp_encode(f[:6])), v - 27, r, s
        if v < 35:
            return 0, None, None, r, s
        chain_id = (v - 35) >> 1
        h = keccak256(rlp_encode(f[:6] + [int_to_be(chain_id), b"", b""]))
        return 0, h, (v - 35) & 1, r, s
    f = rlp_decode(txbytes[1:])
    v = int.from_bytes(f[-3], "big")
    r = int.from_bytes(f[-2], "big")
    s = int.from_bytes(f[-1], "big")
    h = keccak256(bytes([b0]) + rlp_encode(f[:-3]))
    return b0, h, v if v in (0, 1) else None, r, s


def auth_signing_hash(chain_id, address, nonce):
    return keccak256(b"\x05" + rlp_encode([chain_id, address, nonce]))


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
