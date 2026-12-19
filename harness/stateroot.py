"""Keccak-256, RLP, the Merkle Patricia trie root, the state root and the
logs hash, as the Ethereum execution specification defines them.

Reference: execution-specs, src/ethereum/merkle_patricia_trie.py (`root`,
`patricialize`, `encode_internal_node`, `encode_account`), src/ethereum/state_mpt.py
(`state_root`) and src/ethereum/forks/osaka/fork.py (the receipt and its logs).

  state root = root of the secured trie  keccak256(address) -> rlp([nonce,
               balance, storage_root, keccak256(code)])
  storage root = root of the secured trie keccak256(key32) -> rlp(value)
               over the non-zero slots
  logs hash  = keccak256(rlp([[address, [topic...], data] ...]))
"""

from Crypto.Hash import keccak as _keccak


def keccak256(data):
    return _keccak.new(digest_bits=256, data=bytes(data)).digest()


# ---------------------------------------------------------------------- RLP


def int_to_be(v):
    """Minimal big-endian bytes of a non-negative integer (0 -> empty)."""
    if v < 0:
        raise ValueError("negative integer")
    return v.to_bytes((v.bit_length() + 7) // 8, "big")


def _rlp_len(n, offset):
    if n < 56:
        return bytes([offset + n])
    b = int_to_be(n)
    return bytes([offset + 55 + len(b)]) + b


def rlp_encode(item):
    """item is bytes, an int (encoded as minimal big-endian), or a list/tuple."""
    if isinstance(item, int) and not isinstance(item, bool):
        item = int_to_be(item)
    if isinstance(item, (bytes, bytearray)):
        if len(item) == 1 and item[0] < 0x80:
            return bytes(item)
        return _rlp_len(len(item), 0x80) + bytes(item)
    if isinstance(item, (list, tuple)):
        payload = b"".join(rlp_encode(x) for x in item)
        return _rlp_len(len(payload), 0xC0) + payload
    raise TypeError("cannot RLP-encode %r" % type(item))


class RLPError(Exception):
    pass


def _rlp_decode_at(data, pos, end):
    if pos >= end:
        raise RLPError("unexpected end of input")
    b0 = data[pos]
    if b0 < 0x80:
        return data[pos : pos + 1], pos + 1
    if b0 < 0xB8:
        n = b0 - 0x80
        s, e = pos + 1, pos + 1 + n
        if e > end:
            raise RLPError("string runs past the end")
        if n == 1 and data[s] < 0x80:
            raise RLPError("non-canonical single byte")
        return data[s:e], e
    if b0 < 0xC0:
        ll = b0 - 0xB7
        if pos + 1 + ll > end:
            raise RLPError("length runs past the end")
        if data[pos + 1] == 0:
            raise RLPError("length with leading zero")
        n = int.from_bytes(data[pos + 1 : pos + 1 + ll], "big")
        if n < 56:
            raise RLPError("non-canonical long string")
        s, e = pos + 1 + ll, pos + 1 + ll + n
        if e > end:
            raise RLPError("string runs past the end")
        return data[s:e], e
    if b0 < 0xF8:
        n = b0 - 0xC0
        s, e = pos + 1, pos + 1 + n
    else:
        ll = b0 - 0xF7
        if pos + 1 + ll > end:
            raise RLPError("length runs past the end")
        if data[pos + 1] == 0:
            raise RLPError("length with leading zero")
        n = int.from_bytes(data[pos + 1 : pos + 1 + ll], "big")
        if n < 56:
            raise RLPError("non-canonical long list")
        s, e = pos + 1 + ll, pos + 1 + ll + n
    if e > end:
        raise RLPError("list runs past the end")
    items = []
    p = s
    while p < e:
        item, p = _rlp_decode_at(data, p, e)
        items.append(item)
    return items, e


def rlp_decode(data):
    """Strict RLP decoding to nested lists of bytes. No trailing bytes."""
    data = bytes(data)
    item, pos = _rlp_decode_at(data, 0, len(data))
    if pos != len(data):
        raise RLPError("trailing bytes")
    return item


# --------------------------------------------------------------------- trie

EMPTY_TRIE_ROOT = keccak256(rlp_encode(b""))
EMPTY_CODE_HASH = keccak256(b"")


def _nibbles(key):
    out = bytearray()
    for b in key:
        out.append(b >> 4)
        out.append(b & 0x0F)
    return bytes(out)


def _hex_prefix(nibbles, is_leaf):
    """Compact ("hex-prefix") encoding of a nibble path."""
    flag = 2 if is_leaf else 0
    if len(nibbles) % 2:
        out = bytearray([((flag + 1) << 4) | nibbles[0]])
        rest = nibbles[1:]
    else:
        out = bytearray([flag << 4])
        rest = nibbles
    for i in range(0, len(rest), 2):
        out.append((rest[i] << 4) | rest[i + 1])
    return bytes(out)


def _build(kv, lo, hi, depth):
    """Node (as an RLP-able structure) for the sorted slice kv[lo:hi], whose
    keys all share their first `depth` nibbles."""
    if hi - lo == 1:
        key, value = kv[lo]
        return [_hex_prefix(key[depth:], True), value]
    first = kv[lo][0]
    last = kv[hi - 1][0]
    # The slice is sorted, so the common prefix of first and last is the
    # common prefix of all.
    limit = min(len(first), len(last))
    cp = depth
    while cp < limit and first[cp] == last[cp]:
        cp += 1
    if cp > depth:
        return [_hex_prefix(first[depth:cp], False), _ref(kv, lo, hi, cp)]
    children = []
    value = b""
    i = lo
    if len(kv[i][0]) == depth:
        value = kv[i][1]
        i += 1
    for nib in range(16):
        j = i
        while j < hi and kv[j][0][depth] == nib:
            j += 1
        children.append(_ref(kv, i, j, depth + 1) if j > i else b"")
        i = j
    children.append(value)
    return children


def _ref(kv, lo, hi, depth):
    """How a parent refers to a child: the node itself when its encoding is
    shorter than 32 bytes, otherwise its hash."""
    node = _build(kv, lo, hi, depth)
    enc = rlp_encode(node)
    if len(enc) < 32:
        return node
    return keccak256(enc)


def trie_root(items):
    """Root of the Merkle Patricia trie holding `items` (dict or iterable of
    (key bytes, value bytes)). Keys are used as given: hash them first for a
    secured trie. Empty values must not be passed (an empty value means the
    key is absent)."""
    if isinstance(items, dict):
        items = items.items()
    kv = sorted((_nibbles(k), bytes(v)) for k, v in items)
    if not kv:
        return EMPTY_TRIE_ROOT
    for i in range(1, len(kv)):
        if kv[i][0] == kv[i - 1][0]:
            raise ValueError("duplicate trie key")
    for _, v in kv:
        if not v:
            raise ValueError("empty trie value")
    return keccak256(rlp_encode(_build(kv, 0, len(kv), 0)))


# -------------------------------------------------------------------- state

_code_hash_cache = {}


def code_hash(code):
    code = bytes(code)
    if not code:
        return EMPTY_CODE_HASH
    h = _code_hash_cache.get(code)
    if h is None:
        h = keccak256(code)
        if len(_code_hash_cache) < 4096:
            _code_hash_cache[code] = h
    return h


def _as_int(v):
    return v if isinstance(v, int) else int.from_bytes(v, "big")


def _as_key32(k):
    if isinstance(k, int):
        return k.to_bytes(32, "big")
    if len(k) != 32:
        raise ValueError("storage key is not 32 bytes")
    return bytes(k)


def storage_root(storage):
    """storage: dict or iterable of (key, value); key is bytes32 or int,
    value is bytes32 or int. Zero values are left out, as in the state."""
    if isinstance(storage, dict):
        storage = storage.items()
    items = []
    for k, v in storage:
        v = _as_int(v)
        if v == 0:
            continue
        items.append((keccak256(_as_key32(k)), rlp_encode(v)))
    if not items:
        return EMPTY_TRIE_ROOT
    return trie_root(items)


def account_rlp(nonce, balance, storage, code):
    return rlp_encode([nonce, balance, storage_root(storage), code_hash(code)])


def state_root(accounts):
    """accounts: iterable of dicts {"address": bytes20, "nonce": int,
    "balance": int, "code": bytes, "storage": dict or [(key, value)]}.
    Every account passed in is part of the state (also an empty one)."""
    items = []
    for acc in accounts:
        address = bytes(acc["address"])
        if len(address) != 20:
            raise ValueError("address is not 20 bytes")
        items.append(
            (
                keccak256(address),
                account_rlp(acc["nonce"], acc["balance"], acc["storage"], acc["code"]),
            )
        )
    return trie_root(items)


def logs_hash(logs):
    """logs: iterable of dicts {"address": bytes20, "topics": [bytes32],
    "data": bytes}, in emission order."""
    return keccak256(
        rlp_encode(
            [
                [bytes(l["address"]), [bytes(t) for t in l["topics"]], bytes(l["data"])]
                for l in logs
            ]
        )
    )


EMPTY_LOGS_HASH = logs_hash([])


# --------------------------------------------------- fixture-side helpers


def _hex_bytes(s):
    if not s.startswith("0x"):
        raise ValueError("not a 0x string: %r" % s)
    h = s[2:]
    if len(h) % 2:
        h = "0" + h
    return bytes.fromhex(h)


def _hex_int(s):
    if not s.startswith("0x"):
        raise ValueError("not a 0x string: %r" % s)
    return int(s[2:] or "0", 16)


def fixture_accounts(state):
    """Turn a fixture `pre` or `post[...].state` object into the account
    dicts that state_root() takes."""
    out = []
    for address, a in state.items():
        out.append(
            {
                "address": _hex_bytes(address),
                "nonce": _hex_int(a.get("nonce", "0x0")),
                "balance": _hex_int(a.get("balance", "0x0")),
                "code": _hex_bytes(a.get("code", "0x")),
                "storage": {
                    _hex_int(k): _hex_int(v) for k, v in a.get("storage", {}).items()
                },
            }
        )
    return out


def fixture_logs(receipt_logs):
    return [
        {
            "address": _hex_bytes(l["address"]),
            "topics": [_hex_bytes(t) for t in l["topics"]],
            "data": _hex_bytes(l["data"]),
        }
        for l in receipt_logs
    ]


def check_fixtures(root_dir, fork="Osaka", jobs=1):
    """Recompute, for every post entry under root_dir, the state root from
    the entry's `state` and the logs hash from its `receipt.logs`, and compare
    with the entry's `hash` and `logs`. Also check, for entries that expect an
    exception, that `hash` is the root of the fixture's `pre`."""
    import os
    from multiprocessing import Pool

    files = []
    for dp, _, fns in os.walk(root_dir):
        for fn in fns:
            if fn.endswith(".json"):
                files.append(os.path.join(dp, fn))
    files.sort()
    totals = {}
    bad = []
    with Pool(jobs) as pool:
        for counts, b in pool.imap_unordered(
            _check_file, [(f, fork) for f in files], chunksize=4
        ):
            for k, v in counts.items():
                totals[k] = totals.get(k, 0) + v
            bad.extend(b)
    return len(files), totals, bad


def _check_file(arg):
    import json

    path, fork = arg
    counts = {}
    bad = []

    def bump(k):
        counts[k] = counts.get(k, 0) + 1

    with open(path) as f:
        doc = json.load(f)
    for name, test in doc.items():
        pre_root = None
        for i, entry in enumerate(test.get("post", {}).get(fork, [])):
            bump("entries")
            want = _hex_bytes(entry["hash"])
            got = state_root(fixture_accounts(entry["state"]))
            if got == want:
                bump("state_ok")
            else:
                bump("state_bad")
                bad.append((path, name, i, "state", got.hex(), want.hex()))
            if "receipt" in entry and "logs" in entry["receipt"]:
                got = logs_hash(fixture_logs(entry["receipt"]["logs"]))
                want = _hex_bytes(entry["logs"])
                if got == want:
                    bump("logs_ok")
                else:
                    bump("logs_bad")
                    bad.append((path, name, i, "logs", got.hex(), want.hex()))
            else:
                bump("logs_no_receipt")
                if _hex_bytes(entry["logs"]) == EMPTY_LOGS_HASH:
                    bump("logs_no_receipt_empty_hash")
            if "expectException" in entry:
                if pre_root is None:
                    pre_root = state_root(fixture_accounts(test["pre"]))
                if pre_root == _hex_bytes(entry["hash"]):
                    bump("exception_pre_ok")
                else:
                    bump("exception_pre_bad")
                    bad.append(
                        (path, name, i, "pre", pre_root.hex(), entry["hash"][2:])
                    )
    return counts, bad


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(
        description="Check stateroot.py against every fixture: state -> hash, "
        "receipt.logs -> logs, and pre -> hash for entries expecting an exception."
    )
    ap.add_argument("fixtures", help="directory of state test fixtures")
    ap.add_argument("--fork", default="Osaka")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    nfiles, totals, bad = check_fixtures(args.fixtures, args.fork, args.jobs)
    print("files: %d" % nfiles)
    for k in sorted(totals):
        print("%-28s %d" % (k, totals[k]))
    for b in bad[:50]:
        print("MISMATCH %s" % (b,))
    sys.exit(1 if bad else 0)
