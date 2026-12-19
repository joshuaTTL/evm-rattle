"""Fixture post entry -> job (docs/FORMAT.md).

    job_dict  = build_job(test, entry)        # raises ConvertError
    job_bytes = evmfmt.encode_job(job_dict)

Where each job field comes from (see NOTES-harness.md for the reasoning):

  environment     test["env"], chain_id from test["config"]["chainid"]
  block_hashes    the state-test convention: hash of block k is
                  keccak256(decimal string of k), for the last
                  min(number, 256) blocks
  tx_type         first byte of the entry's txbytes
  sender          test["transaction"]["sender"] when the harness's own
                  recovery from txbytes gives that address (has_signature 1);
                  otherwise 20 zero bytes and has_signature 2
  data/gas/value  test["transaction"][...][entry["indexes"][...]]
  access_list     test["transaction"]["accessLists"][indexes.data]
  other tx fields test["transaction"]
  authorizations  test["transaction"]["authorizationList"]; has_signer is 1
                  exactly when the tuple has a "signer"
  sig v/r/s       RLP-decoded from the entry's txbytes
  tx_chain_id     the typed transaction's chain id from txbytes; 0 for legacy
  pre-state       test["pre"], zero-valued storage slots left out

Run as a program to convert one entry or to check every entry of a directory:

    convert.py FIXTURE.json --name SUBSTRING [--index N] --out job.bin
    convert.py --check DIR
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import evmfmt  # noqa: E402
import secp256k1  # noqa: E402
from stateroot import RLPError, keccak256, rlp_decode  # noqa: E402

U256_MAX = (1 << 256) - 1
U64_MAX = (1 << 64) - 1


class ConvertError(Exception):
    """The entry cannot be expressed as a job. `kind` is a short stable
    label, `detail` says what exactly."""

    def __init__(self, kind, detail=""):
        Exception.__init__(self, "%s: %s" % (kind, detail) if detail else kind)
        self.kind = kind
        self.detail = detail


# ------------------------------------------------------------- hex helpers


def hex_int(s, what):
    if not isinstance(s, str) or not s.startswith("0x"):
        raise ConvertError("bad-fixture-value", "%s: %r" % (what, s))
    try:
        return int(s[2:] or "0", 16)
    except ValueError:
        raise ConvertError("bad-fixture-value", "%s: %r" % (what, s))


def hex_u256(s, what):
    v = hex_int(s, what)
    if v > U256_MAX:
        raise ConvertError("field-does-not-fit", "%s exceeds 256 bits" % what)
    return v


def hex_bytes(s, what):
    if not isinstance(s, str) or not s.startswith("0x"):
        raise ConvertError("bad-fixture-value", "%s: %r" % (what, s))
    h = s[2:]
    if len(h) % 2:
        raise ConvertError("bad-fixture-value", "%s: odd-length hex" % what)
    try:
        return bytes.fromhex(h)
    except ValueError:
        raise ConvertError("bad-fixture-value", "%s: %r" % (what, s[:40]))


def hex_fixed(s, n, what):
    b = hex_bytes(s, what)
    if len(b) != n:
        raise ConvertError(
            "field-does-not-fit", "%s is %d bytes, the format needs %d" % (what, len(b), n)
        )
    return b


def hex_word(s, what):
    """A storage key or value: a number, written to 32 bytes."""
    return hex_u256(s, what).to_bytes(32, "big")


# ------------------------------------------------------- txbytes decoding


def _be_int(b, what):
    if not isinstance(b, bytes):
        raise ConvertError("txbytes-undecodable", "%s is a list" % what)
    return int.from_bytes(b, "big")


def _addr_or_none(b, what):
    if not isinstance(b, bytes) or len(b) not in (0, 20):
        raise ConvertError("txbytes-undecodable", "%s is not an address" % what)
    return b if b else None


def _decode_access_list(item):
    if not isinstance(item, list):
        raise ConvertError("txbytes-undecodable", "access list is not a list")
    out = []
    for e in item:
        if (
            not isinstance(e, list)
            or len(e) != 2
            or not isinstance(e[0], bytes)
            or not isinstance(e[1], list)
        ):
            raise ConvertError("txbytes-undecodable", "bad access list entry")
        if any(not isinstance(k, bytes) for k in e[1]):
            raise ConvertError("txbytes-undecodable", "bad access list key")
        out.append((e[0], list(e[1])))
    return out


def decode_txbytes(txbytes):
    """Structural decoding of a signed transaction. Integers are returned as
    Python ints of any size; the caller decides what fits. Raises
    ConvertError('txbytes-undecodable') when the bytes are not a transaction
    of a known type."""
    if not txbytes:
        raise ConvertError("txbytes-undecodable", "empty")
    b0 = txbytes[0]
    if b0 >= 0xC0:
        tx_type, payload = 0, txbytes
    elif 1 <= b0 <= 4:
        tx_type, payload = b0, txbytes[1:]
    else:
        raise ConvertError("txbytes-undecodable", "unknown type byte 0x%02x" % b0)
    try:
        f = rlp_decode(payload)
    except RLPError as e:
        raise ConvertError("txbytes-undecodable", "RLP: %s" % e)
    if not isinstance(f, list):
        raise ConvertError("txbytes-undecodable", "payload is not a list")
    want = {0: 9, 1: 11, 2: 12, 3: 14, 4: 13}[tx_type]
    if len(f) != want:
        raise ConvertError(
            "txbytes-undecodable",
            "type %d transaction with %d fields, expected %d" % (tx_type, len(f), want),
        )
    tx = {"type": tx_type}
    if tx_type == 0:
        tx["chain_id"] = None
        tx["nonce"] = _be_int(f[0], "nonce")
        tx["gas_price"] = _be_int(f[1], "gas_price")
        tx["gas_limit"] = _be_int(f[2], "gas")
        tx["to"] = _addr_or_none(f[3], "to")
        tx["value"] = _be_int(f[4], "value")
        tx["data"] = f[5]
        sig = f[6:9]
    else:
        tx["chain_id"] = _be_int(f[0], "chain_id")
        tx["nonce"] = _be_int(f[1], "nonce")
        if tx_type == 1:
            tx["gas_price"] = _be_int(f[2], "gas_price")
            rest = f[3:]
        else:
            tx["max_priority_fee_per_gas"] = _be_int(f[2], "max_priority_fee_per_gas")
            tx["max_fee_per_gas"] = _be_int(f[3], "max_fee_per_gas")
            rest = f[4:]
        tx["gas_limit"] = _be_int(rest[0], "gas")
        tx["to"] = _addr_or_none(rest[1], "to")
        tx["value"] = _be_int(rest[2], "value")
        tx["data"] = rest[3]
        tx["access_list"] = _decode_access_list(rest[4])
        rest = rest[5:]
        if tx_type == 3:
            tx["max_fee_per_blob_gas"] = _be_int(rest[0], "max_fee_per_blob_gas")
            if not isinstance(rest[1], list) or any(
                not isinstance(h, bytes) for h in rest[1]
            ):
                raise ConvertError("txbytes-undecodable", "bad blob hash list")
            tx["blob_hashes"] = list(rest[1])
            rest = rest[2:]
        elif tx_type == 4:
            if not isinstance(rest[0], list):
                raise ConvertError("txbytes-undecodable", "bad authorization list")
            auths = []
            for a in rest[0]:
                if (
                    not isinstance(a, list)
                    or len(a) != 6
                    or any(not isinstance(x, bytes) for x in a)
                ):
                    raise ConvertError("txbytes-undecodable", "bad authorization tuple")
                auths.append(
                    {
                        "chain_id": _be_int(a[0], "auth chain_id"),
                        "address": a[1],
                        "nonce": _be_int(a[2], "auth nonce"),
                        "y_parity": _be_int(a[3], "auth y_parity"),
                        "r": _be_int(a[4], "auth r"),
                        "s": _be_int(a[5], "auth s"),
                    }
                )
            tx["authorizations"] = auths
            rest = rest[1:]
        sig = rest
    if not isinstance(tx["data"], bytes):
        raise ConvertError("txbytes-undecodable", "data is a list")
    tx["v"] = _be_int(sig[0], "v")
    tx["r"] = _be_int(sig[1], "r")
    tx["s"] = _be_int(sig[2], "s")
    return tx


# ------------------------------------------------------------- job fields


def block_hashes(number):
    """FORMAT.md: with n entries, entry i is the hash of block number-n+i;
    the hash of block k is keccak256(decimal string of k)."""
    n = min(number, 256)
    return [keccak256(str(k).encode("ascii")) for k in range(number - n, number)]


def _pre_nonce(s, address):
    v = hex_u256(s, "pre nonce")
    if v > U64_MAX:
        # FORMAT.md: a pre-state nonce of 2^64 or more makes the job malformed.
        raise ConvertError("field-does-not-fit", "pre nonce of %s is 2^64 or more" % address)
    return v


def sender_vouched(test, entry):
    """True when the harness's own secp256k1 recovery on the entry's txbytes
    succeeds (range checks included, as the specification's recover_sender)
    and gives the fixture's `sender`. Then the job carries has_signature 1
    and the sender; otherwise has_signature 2 and a zero sender."""
    raw = hex_bytes(entry["txbytes"], "txbytes")
    decode_txbytes(raw)  # raises ConvertError if this is not a transaction
    sender = hex_fixed(test["transaction"]["sender"], 20, "sender")
    return secp256k1.recover_tx_sender(raw) == sender


def _pre_accounts(pre):
    accounts = []
    seen = set()
    for address, a in pre.items():
        addr = hex_fixed(address, 20, "pre address")
        if addr in seen:
            raise ConvertError("bad-fixture-value", "pre lists %s twice" % address)
        seen.add(addr)
        storage = []
        keys = set()
        for k, v in a.get("storage", {}).items():
            key = hex_word(k, "pre storage key")
            value = hex_word(v, "pre storage value")
            if key in keys:
                raise ConvertError(
                    "bad-fixture-value", "pre %s lists key %s twice" % (address, k)
                )
            keys.add(key)
            if value == b"\x00" * 32:
                continue  # the job lists only non-zero values
            storage.append((key, value))
        accounts.append(
            {
                "address": addr,
                "nonce": _pre_nonce(a.get("nonce", "0x0"), address),
                "balance": hex_u256(a.get("balance", "0x0"), "pre balance"),
                "code": hex_bytes(a.get("code", "0x"), "pre code"),
                "storage": storage,
            }
        )
    return accounts


def _index(lst, i, what):
    if not isinstance(lst, list) or not 0 <= i < len(lst):
        raise ConvertError("bad-fixture-value", "index %r out of range for %s" % (i, what))
    return lst[i]


def build_job(test, entry, repeat=1, vouched=None):
    """Build the job dict for one post entry of one fixture test.

    `vouched` is the cached answer of sender_vouched(test, entry); None means
    compute it now (a few milliseconds of pure-Python curve arithmetic)."""
    env = test["env"]
    txf = test["transaction"]
    idx = entry["indexes"]

    job = {"repeat": repeat}

    # -- environment
    config = test.get("config", {})
    job["chain_id"] = hex_u256(config.get("chainid", "0x01"), "config.chainid")
    job["coinbase"] = hex_fixed(env["currentCoinbase"], 20, "currentCoinbase")
    job["number"] = hex_u256(env["currentNumber"], "currentNumber")
    if job["number"] > U64_MAX:
        # FORMAT.md: a block number of 2^64 or more makes the job malformed.
        raise ConvertError("field-does-not-fit", "currentNumber is 2^64 or more")
    job["timestamp"] = hex_u256(env["currentTimestamp"], "currentTimestamp")
    job["block_gas_limit"] = hex_u256(env["currentGasLimit"], "currentGasLimit")
    job["base_fee"] = hex_u256(env.get("currentBaseFee", "0x0"), "currentBaseFee")
    job["prev_randao"] = hex_fixed(
        env.get("currentRandom", "0x" + "00" * 32), 32, "currentRandom"
    )
    job["excess_blob_gas"] = hex_u256(
        env.get("currentExcessBlobGas", "0x0"), "currentExcessBlobGas"
    )
    job["block_hashes"] = block_hashes(job["number"])

    # -- transaction
    raw = hex_bytes(entry["txbytes"], "txbytes")
    dec = decode_txbytes(raw)
    tx_type = dec["type"]
    job["tx_type"] = tx_type
    if vouched is None:
        vouched = secp256k1.recover_tx_sender(raw) == hex_fixed(txf["sender"], 20, "sender")
    if vouched:
        job["sender"] = hex_fixed(txf["sender"], 20, "sender")
    else:
        # Recovery failed or gave another address: nobody vouches for a sender.
        job["sender"] = b"\x00" * 20
    to = txf.get("to", "")
    if to in ("", "0x", None):
        job["to"] = None
    else:
        job["to"] = hex_fixed(to, 20, "to")
    job["nonce"] = hex_u256(txf["nonce"], "nonce")
    job["gas_limit"] = hex_u256(_index(txf["gasLimit"], idx["gas"], "gasLimit"), "gasLimit")
    job["value"] = hex_u256(_index(txf["value"], idx["value"], "value"), "value")
    job["data"] = hex_bytes(_index(txf["data"], idx["data"], "data"), "data")

    job["gas_price"] = 0
    job["max_fee_per_gas"] = 0
    job["max_priority_fee_per_gas"] = 0
    job["max_fee_per_blob_gas"] = 0
    if tx_type in (0, 1):
        if "gasPrice" not in txf:
            raise ConvertError(
                "fixture-txbytes-mismatch", "type %d txbytes but no gasPrice" % tx_type
            )
        job["gas_price"] = hex_u256(txf["gasPrice"], "gasPrice")
    else:
        if "maxFeePerGas" not in txf or "maxPriorityFeePerGas" not in txf:
            raise ConvertError(
                "fixture-txbytes-mismatch", "type %d txbytes but no maxFeePerGas" % tx_type
            )
        job["max_fee_per_gas"] = hex_u256(txf["maxFeePerGas"], "maxFeePerGas")
        job["max_priority_fee_per_gas"] = hex_u256(
            txf["maxPriorityFeePerGas"], "maxPriorityFeePerGas"
        )

    access_list = []
    lists = txf.get("accessLists")
    if lists:
        al = lists[idx["data"]] if idx["data"] < len(lists) else None
        for e in al or []:
            access_list.append(
                (
                    hex_fixed(e["address"], 20, "access list address"),
                    [hex_fixed(k, 32, "access list key") for k in e["storageKeys"]],
                )
            )
    if tx_type == 0 and access_list:
        raise ConvertError(
            "field-does-not-fit", "legacy transaction with a non-empty access list"
        )
    job["access_list"] = access_list

    job["blob_hashes"] = []
    if tx_type == 3:
        if "maxFeePerBlobGas" not in txf:
            raise ConvertError(
                "fixture-txbytes-mismatch", "type 3 txbytes but no maxFeePerBlobGas"
            )
        job["max_fee_per_blob_gas"] = hex_u256(txf["maxFeePerBlobGas"], "maxFeePerBlobGas")
        job["blob_hashes"] = [
            hex_fixed(h, 32, "blob versioned hash")
            for h in txf.get("blobVersionedHashes", [])
        ]
    elif txf.get("blobVersionedHashes"):
        raise ConvertError(
            "field-does-not-fit", "blob hashes on a type %d transaction" % tx_type
        )

    job["authorizations"] = []
    if tx_type == 4:
        for a in txf.get("authorizationList", []):
            yp = a["yParity"] if "yParity" in a else a["v"]
            signer = a.get("signer")
            job["authorizations"].append(
                {
                    "chain_id": hex_u256(a["chainId"], "authorization chainId"),
                    "address": hex_fixed(a["address"], 20, "authorization address"),
                    "nonce": hex_u256(a["nonce"], "authorization nonce"),
                    "y_parity": hex_u256(yp, "authorization yParity"),
                    "r": hex_u256(a["r"], "authorization r"),
                    "s": hex_u256(a["s"], "authorization s"),
                    "signer": None
                    if signer is None
                    else hex_fixed(signer, 20, "authorization signer"),
                }
            )
    elif txf.get("authorizationList"):
        raise ConvertError(
            "field-does-not-fit", "authorizations on a type %d transaction" % tx_type
        )

    # -- signature and the typed transaction's own chain id, from txbytes
    for name in ("v", "r", "s"):
        if dec[name] > U256_MAX:
            raise ConvertError(
                "field-does-not-fit", "signature %s exceeds 256 bits" % name
            )
    job["has_signature"] = 1 if vouched else 2
    job["sig_v"] = dec["v"]
    job["sig_r"] = dec["r"]
    job["sig_s"] = dec["s"]
    if tx_type == 0:
        job["tx_chain_id"] = 0
    else:
        if dec["chain_id"] > U256_MAX:
            raise ConvertError("field-does-not-fit", "tx chain id exceeds 256 bits")
        job["tx_chain_id"] = dec["chain_id"]

    # -- pre-state
    job["accounts"] = _pre_accounts(test["pre"])
    return job


def crosscheck(job, entry):
    """Compare the job (built from the fixture's transaction object) with
    what the entry's txbytes say. Returns a list of field names that differ.
    Used by --check; a difference is not an error, it is reported."""
    dec = decode_txbytes(hex_bytes(entry["txbytes"], "txbytes"))
    diffs = []

    def cmp(name, a, b):
        if a != b:
            diffs.append(name)

    cmp("nonce", job["nonce"], dec["nonce"])
    cmp("gas_limit", job["gas_limit"], dec["gas_limit"])
    cmp("to", job["to"], dec["to"])
    cmp("value", job["value"], dec["value"])
    cmp("data", job["data"], dec["data"])
    if dec["type"] in (0, 1):
        cmp("gas_price", job["gas_price"], dec["gas_price"])
    else:
        cmp("max_fee_per_gas", job["max_fee_per_gas"], dec["max_fee_per_gas"])
        cmp(
            "max_priority_fee_per_gas",
            job["max_priority_fee_per_gas"],
            dec["max_priority_fee_per_gas"],
        )
    if dec["type"] >= 1:
        cmp("access_list", job["access_list"], dec["access_list"])
    if dec["type"] == 3:
        cmp("max_fee_per_blob_gas", job["max_fee_per_blob_gas"], dec["max_fee_per_blob_gas"])
        cmp("blob_hashes", job["blob_hashes"], dec["blob_hashes"])
    if dec["type"] == 4:
        ja = [
            {k: a[k] for k in ("chain_id", "address", "nonce", "y_parity", "r", "s")}
            for a in job["authorizations"]
        ]
        cmp("authorizations", ja, dec["authorizations"])
    return diffs


# ---------------------------------------------------------------- iteration


def fixture_files(root):
    if os.path.isfile(root):
        return [root]
    out = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if fn.endswith(".json"):
                out.append(os.path.join(dp, fn))
    out.sort()
    return out


def entry_id(name, index):
    """The identifier used everywhere: full fixture test name + '#' + the
    index of the entry in post[fork]."""
    return "%s#%d" % (name, index)


def iter_entries(path, fork="Osaka"):
    """Yield (name, index, test, entry) for every post entry of one file."""
    with open(path) as f:
        doc = json.load(f)
    for name, test in doc.items():
        for i, entry in enumerate(test.get("post", {}).get(fork, [])):
            yield name, i, test, entry


def _check_file(arg):
    path, fork = arg
    from collections import Counter

    c = Counter()
    notes = []
    for name, i, test, entry in iter_entries(path, fork):
        c["entries"] += 1
        eid = entry_id(name, i)
        try:
            job = build_job(test, entry)
            raw = evmfmt.encode_job(job)
        except ConvertError as e:
            c["convert-error:" + e.kind] += 1
            notes.append((eid, "convert-error", str(e), entry.get("expectException")))
            continue
        if evmfmt.decode_job(raw) != job:
            c["roundtrip-mismatch"] += 1
            notes.append((eid, "roundtrip-mismatch", "", None))
        c["jobs"] += 1
        c["has_signature_%d" % job["has_signature"]] += 1
        if job["has_signature"] == 2:
            notes.append((eid, "has-signature-2", "", entry.get("expectException")))
        c["tx_type_%d" % job["tx_type"]] += 1
        if "expectException" in entry:
            c["expect_exception"] += 1
        diffs = crosscheck(job, entry)
        if diffs:
            c["txbytes-differs"] += 1
            notes.append(
                (eid, "txbytes-differs", ",".join(diffs), entry.get("expectException"))
            )
        if "secretKey" not in test["transaction"]:
            c["no_secret_key"] += 1
        for a in job["authorizations"]:
            c["auth_tuples"] += 1
            if a["signer"] is None:
                c["auth_tuples_without_signer"] += 1
                notes.append((eid, "auth-without-signer", "", entry.get("expectException")))
            if a["nonce"] >= 1 << 64:
                c["auth_nonce_ge_2^64"] += 1
            if a["y_parity"] >= 1 << 8:
                c["auth_y_parity_ge_2^8"] += 1
        if job["tx_type"] == 0:
            if job["sig_v"] in (27, 28):
                c["legacy_v_27_28"] += 1
            else:
                c["legacy_v_other"] += 1
        for acc in test["pre"].values():
            for v in acc.get("storage", {}).values():
                if int(v, 16) == 0:
                    c["pre_zero_storage_values_dropped"] += 1
    return c, notes


def check_dir(root, fork="Osaka", jobs=4):
    from collections import Counter
    from multiprocessing import Pool

    files = fixture_files(root)
    total = Counter()
    notes = []
    with Pool(jobs) as pool:
        for c, n in pool.imap_unordered(_check_file, [(f, fork) for f in files], chunksize=4):
            total.update(c)
            notes.extend(n)
    notes.sort()
    return len(files), total, notes


def main():
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("path", help="a fixture .json file, or a directory with --check")
    ap.add_argument("--check", action="store_true",
                    help="convert every entry under PATH and report what could not "
                    "be converted and where txbytes disagree with the fixture fields")
    ap.add_argument("--fork", default="Osaka")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--name", default="", help="substring of the test name (single-entry mode)")
    ap.add_argument("--index", type=int, default=None, help="post entry index (single-entry mode)")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--out", help="write the job here (single-entry mode)")
    ap.add_argument("--notes", help="with --check: write the per-entry notes to this file")
    args = ap.parse_args()

    if args.check:
        nfiles, total, notes = check_dir(args.path, args.fork, args.jobs)
        print("files: %d" % nfiles)
        for k in sorted(total):
            print("%-36s %d" % (k, total[k]))
        if args.notes:
            with open(args.notes, "w") as f:
                for n in notes:
                    f.write("\t".join("" if x is None else str(x) for x in n) + "\n")
            print("notes written to %s (%d lines)" % (args.notes, len(notes)))
        else:
            for n in notes[:40]:
                print(n)
        return 0

    for name, i, test, entry in iter_entries(args.path, args.fork):
        if args.name not in entry_id(name, i):
            continue
        if args.index is not None and i != args.index:
            continue
        job = build_job(test, entry, args.repeat)
        raw = evmfmt.encode_job(job)
        if args.out:
            with open(args.out, "wb") as f:
                f.write(raw)
            print("%s: %d bytes -> %s" % (entry_id(name, i), len(raw), args.out), file=sys.stderr)
        else:
            print(entry_id(name, i))
            print(evmfmt.format_job(job))
        return 0
    print("no entry matches", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
