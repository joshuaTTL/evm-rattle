"""Binary job/result codec for docs/FORMAT.md, version 1.

Jobs and results are handled as plain dicts:

job = {
  "repeat": int,
  "chain_id": int, "coinbase": bytes20, "number": int, "timestamp": int,
  "block_gas_limit": int, "base_fee": int, "prev_randao": bytes32,
  "excess_blob_gas": int, "block_hashes": [bytes32],
  "tx_type": int, "sender": bytes20, "to": bytes20 | None, "nonce": int,
  "gas_limit": int, "value": int, "gas_price": int, "max_fee_per_gas": int,
  "max_priority_fee_per_gas": int, "max_fee_per_blob_gas": int, "data": bytes,
  "access_list": [(bytes20, [bytes32])], "blob_hashes": [bytes32],
  "authorizations": [{"chain_id", "address", "nonce", "y_parity", "r", "s",
                      "signer": bytes20 | None}],
  "has_signature": 0 | 1 | 2, "sig_v": int, "sig_r": int, "sig_s": int,
  "tx_chain_id": int,
  "accounts": [{"address": bytes20, "nonce": int, "balance": int,
                "code": bytes, "storage": [(bytes32, bytes32)]}],
}

result = {
  "status": int, "reason": str, "gas_used": int, "output": bytes,
  "logs": [{"address": bytes20, "topics": [bytes32], "data": bytes}],
  "accounts": [{"address": bytes20, "exists": 0 | 1, "nonce": int,
                "balance": int, "code": bytes, "storage": [(bytes32, bytes32)]}],
}
"""

import struct

JOB_MAGIC = b"EVMJ"
RESULT_MAGIC = b"EVMR"
VERSION = 1

STATUS_NAMES = {
    0: "SUCCESS",
    1: "REVERT",
    2: "HALT",
    3: "REJECTED",
    4: "UNSUPPORTED",
    5: "MALFORMED",
}
# Process exit code that FORMAT.md prescribes for each status.
STATUS_EXIT_CODE = {0: 0, 1: 0, 2: 0, 3: 0, 4: 2, 5: 3}

U256_MAX = (1 << 256) - 1
ZERO_ADDRESS = b"\x00" * 20


class FormatError(Exception):
    """The bytes (or the dict) do not follow FORMAT.md."""


# ----------------------------------------------------------------- writing


class Writer:
    def __init__(self):
        self.parts = []

    def raw(self, b):
        self.parts.append(bytes(b))

    def u8(self, v):
        if not 0 <= v <= 0xFF:
            raise FormatError("u8 out of range: %r" % (v,))
        self.parts.append(bytes([v]))

    def u32(self, v):
        if not 0 <= v <= 0xFFFFFFFF:
            raise FormatError("u32 out of range: %r" % (v,))
        self.parts.append(struct.pack("<I", v))

    def u64(self, v):
        if not 0 <= v <= 0xFFFFFFFFFFFFFFFF:
            raise FormatError("u64 out of range: %r" % (v,))
        self.parts.append(struct.pack("<Q", v))

    def u256(self, v):
        if not 0 <= v <= U256_MAX:
            raise FormatError("u256 out of range: %r" % (v,))
        self.parts.append(v.to_bytes(32, "big"))

    def fixed(self, b, n):
        if len(b) != n:
            raise FormatError("expected %d bytes, got %d" % (n, len(b)))
        self.parts.append(bytes(b))

    def bytes_(self, b):
        self.u32(len(b))
        self.parts.append(bytes(b))

    def getvalue(self):
        return b"".join(self.parts)


def _write_slots(w, storage):
    w.u32(len(storage))
    for key, value in storage:
        w.fixed(key, 32)
        w.fixed(value, 32)


def encode_job(job):
    w = Writer()
    w.raw(JOB_MAGIC)
    w.u32(VERSION)
    w.u32(job.get("repeat", 1))
    w.u256(job["chain_id"])
    w.fixed(job["coinbase"], 20)
    w.u256(job["number"])
    w.u256(job["timestamp"])
    w.u256(job["block_gas_limit"])
    w.u256(job["base_fee"])
    w.fixed(job["prev_randao"], 32)
    w.u256(job["excess_blob_gas"])
    w.u32(len(job["block_hashes"]))
    for h in job["block_hashes"]:
        w.fixed(h, 32)
    w.u8(job["tx_type"])
    w.fixed(job["sender"], 20)
    if job["to"] is None:
        w.u8(0)
        w.raw(ZERO_ADDRESS)
    else:
        w.u8(1)
        w.fixed(job["to"], 20)
    w.u256(job["nonce"])
    w.u256(job["gas_limit"])
    w.u256(job["value"])
    w.u256(job["gas_price"])
    w.u256(job["max_fee_per_gas"])
    w.u256(job["max_priority_fee_per_gas"])
    w.u256(job["max_fee_per_blob_gas"])
    w.bytes_(job["data"])
    w.u32(len(job["access_list"]))
    for address, keys in job["access_list"]:
        w.fixed(address, 20)
        w.u32(len(keys))
        for k in keys:
            w.fixed(k, 32)
    w.u32(len(job["blob_hashes"]))
    for h in job["blob_hashes"]:
        w.fixed(h, 32)
    w.u32(len(job["authorizations"]))
    for a in job["authorizations"]:
        w.u256(a["chain_id"])
        w.fixed(a["address"], 20)
        w.u256(a["nonce"])
        w.u256(a["y_parity"])
        w.u256(a["r"])
        w.u256(a["s"])
        if a.get("signer") is None:
            w.u8(0)
            w.raw(ZERO_ADDRESS)
        else:
            w.u8(1)
            w.fixed(a["signer"], 20)
    w.u8(job["has_signature"])
    w.u256(job["sig_v"])
    w.u256(job["sig_r"])
    w.u256(job["sig_s"])
    w.u256(job["tx_chain_id"])
    w.u32(len(job["accounts"]))
    for acc in job["accounts"]:
        w.fixed(acc["address"], 20)
        w.u256(acc["nonce"])
        w.u256(acc["balance"])
        w.bytes_(acc["code"])
        _write_slots(w, acc["storage"])
    return w.getvalue()


def encode_result(res):
    """Used by the harness's own tests (fake binaries)."""
    w = Writer()
    w.raw(RESULT_MAGIC)
    w.u32(VERSION)
    w.u8(res["status"])
    w.bytes_(res.get("reason", "").encode("ascii"))
    w.u64(res.get("gas_used", 0))
    w.bytes_(res.get("output", b""))
    logs = res.get("logs", [])
    w.u32(len(logs))
    for log in logs:
        w.fixed(log["address"], 20)
        w.u32(len(log["topics"]))
        for t in log["topics"]:
            w.fixed(t, 32)
        w.bytes_(log["data"])
    accounts = res.get("accounts", [])
    w.u32(len(accounts))
    for acc in accounts:
        w.fixed(acc["address"], 20)
        w.u8(acc["exists"])
        w.u256(acc.get("nonce", 0))
        w.u256(acc.get("balance", 0))
        w.bytes_(acc.get("code", b""))
        _write_slots(w, acc.get("storage", []))
    return w.getvalue()


# ----------------------------------------------------------------- reading


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def remaining(self):
        return len(self.data) - self.pos

    def take(self, n, what="bytes"):
        if n > self.remaining():
            raise FormatError(
                "ends early: need %d bytes for %s at offset %d, have %d"
                % (n, what, self.pos, self.remaining())
            )
        b = self.data[self.pos : self.pos + n]
        self.pos += n
        return b

    def u8(self, what="u8"):
        return self.take(1, what)[0]

    def u32(self, what="u32"):
        return struct.unpack("<I", self.take(4, what))[0]

    def u64(self, what="u64"):
        return struct.unpack("<Q", self.take(8, what))[0]

    def u256(self, what="u256"):
        return int.from_bytes(self.take(32, what), "big")

    def bytes_(self, what="bytes"):
        n = self.u32(what + " length")
        return self.take(n, what)

    def count(self, min_item_size, what):
        """A list count; it must fit in the remaining input."""
        n = self.u32(what + " count")
        if n * min_item_size > self.remaining():
            raise FormatError(
                "%s count %d does not fit in the remaining %d bytes"
                % (what, n, self.remaining())
            )
        return n

    def flag(self, what):
        v = self.u8(what)
        if v not in (0, 1):
            raise FormatError("%s must be 0 or 1, got %d" % (what, v))
        return v

    def end(self):
        if self.remaining():
            raise FormatError("%d trailing bytes" % self.remaining())


def _read_slots(r, what):
    n = r.count(64, what)
    out = []
    for _ in range(n):
        k = r.take(32, what + " key")
        v = r.take(32, what + " value")
        out.append((k, v))
    return out


def decode_job(data):
    r = Reader(data)
    if r.take(4, "magic") != JOB_MAGIC:
        raise FormatError("wrong job magic")
    if r.u32("version") != VERSION:
        raise FormatError("wrong job version")
    job = {}
    job["repeat"] = r.u32("repeat")
    if job["repeat"] == 0:
        raise FormatError("repeat is 0")
    job["chain_id"] = r.u256("chain_id")
    job["coinbase"] = r.take(20, "coinbase")
    job["number"] = r.u256("number")
    if job["number"] >= 1 << 64:
        raise FormatError("block number is 2^64 or more")
    job["timestamp"] = r.u256("timestamp")
    job["block_gas_limit"] = r.u256("block_gas_limit")
    job["base_fee"] = r.u256("base_fee")
    job["prev_randao"] = r.take(32, "prev_randao")
    job["excess_blob_gas"] = r.u256("excess_blob_gas")
    n = r.count(32, "block_hashes")
    if n > 256:
        raise FormatError("more than 256 block hashes")
    job["block_hashes"] = [r.take(32, "block hash") for _ in range(n)]
    job["tx_type"] = r.u8("tx_type")
    job["sender"] = r.take(20, "sender")
    has_to = r.flag("has_to")
    to = r.take(20, "to")
    job["to"] = to if has_to else None
    for name in (
        "nonce",
        "gas_limit",
        "value",
        "gas_price",
        "max_fee_per_gas",
        "max_priority_fee_per_gas",
        "max_fee_per_blob_gas",
    ):
        job[name] = r.u256(name)
    job["data"] = r.bytes_("data")
    n = r.count(24, "access_list")
    al = []
    for _ in range(n):
        address = r.take(20, "access address")
        nk = r.count(32, "access keys")
        al.append((address, [r.take(32, "access key") for _ in range(nk)]))
    job["access_list"] = al
    n = r.count(32, "blob_hashes")
    job["blob_hashes"] = [r.take(32, "blob hash") for _ in range(n)]
    n = r.count(32 + 20 + 32 * 4 + 1 + 20, "authorizations")
    auths = []
    for _ in range(n):
        a = {}
        a["chain_id"] = r.u256("auth chain_id")
        a["address"] = r.take(20, "auth address")
        a["nonce"] = r.u256("auth nonce")
        a["y_parity"] = r.u256("auth y_parity")
        a["r"] = r.u256("auth r")
        a["s"] = r.u256("auth s")
        has_signer = r.flag("has_signer")
        signer = r.take(20, "signer")
        a["signer"] = signer if has_signer else None
        auths.append(a)
    job["authorizations"] = auths
    job["has_signature"] = r.u8("has_signature")
    if job["has_signature"] not in (0, 1, 2):
        raise FormatError("has_signature must be 0, 1 or 2, got %d" % job["has_signature"])
    job["sig_v"] = r.u256("sig_v")
    job["sig_r"] = r.u256("sig_r")
    job["sig_s"] = r.u256("sig_s")
    job["tx_chain_id"] = r.u256("tx_chain_id")
    n = r.count(20 + 32 + 32 + 4 + 4, "accounts")
    accounts = []
    for _ in range(n):
        acc = {}
        acc["address"] = r.take(20, "account address")
        acc["nonce"] = r.u256("account nonce")
        if acc["nonce"] >= 1 << 64:
            raise FormatError("pre-state nonce is 2^64 or more")
        acc["balance"] = r.u256("account balance")
        acc["code"] = r.bytes_("account code")
        acc["storage"] = _read_slots(r, "storage")
        accounts.append(acc)
    job["accounts"] = accounts
    r.end()
    return job


def decode_result(data):
    """Strict decoder for a result. Raises FormatError on any violation of
    the layout or of the stated invariants of FORMAT.md."""
    r = Reader(data)
    if r.take(4, "magic") != RESULT_MAGIC:
        raise FormatError("wrong result magic")
    version = r.u32("version")
    if version != VERSION:
        raise FormatError("wrong result version %d" % version)
    res = {}
    status = r.u8("status")
    if status not in STATUS_NAMES:
        raise FormatError("unknown status %d" % status)
    res["status"] = status
    reason = r.bytes_("reason")
    try:
        res["reason"] = reason.decode("ascii")
    except UnicodeDecodeError:
        raise FormatError("reason is not ASCII")
    res["gas_used"] = r.u64("gas_used")
    res["output"] = r.bytes_("output")
    n = r.count(20 + 4 + 4, "logs")
    logs = []
    for _ in range(n):
        log = {}
        log["address"] = r.take(20, "log address")
        nt = r.count(32, "log topics")
        if nt > 4:
            raise FormatError("log with %d topics" % nt)
        log["topics"] = [r.take(32, "log topic") for _ in range(nt)]
        log["data"] = r.bytes_("log data")
        logs.append(log)
    res["logs"] = logs
    n = r.count(20 + 1 + 32 + 32 + 4 + 4, "accounts")
    accounts = []
    seen = set()
    for _ in range(n):
        acc = {}
        acc["address"] = r.take(20, "account address")
        acc["exists"] = r.flag("exists")
        acc["nonce"] = r.u256("account nonce")
        acc["balance"] = r.u256("account balance")
        acc["code"] = r.bytes_("account code")
        acc["storage"] = _read_slots(r, "storage")
        if acc["address"] in seen:
            raise FormatError(
                "account 0x%s listed twice" % acc["address"].hex()
            )
        seen.add(acc["address"])
        if not acc["exists"] and (
            acc["nonce"] or acc["balance"] or acc["code"] or acc["storage"]
        ):
            raise FormatError(
                "account 0x%s has exists=0 but non-empty fields"
                % acc["address"].hex()
            )
        keys = set()
        for k, v in acc["storage"]:
            if k in keys:
                raise FormatError(
                    "account 0x%s lists storage key 0x%s twice"
                    % (acc["address"].hex(), k.hex())
                )
            keys.add(k)
            if v == b"\x00" * 32:
                raise FormatError(
                    "account 0x%s lists a zero storage value at key 0x%s"
                    % (acc["address"].hex(), k.hex())
                )
        accounts.append(acc)
    res["accounts"] = accounts
    r.end()

    # Invariants stated in FORMAT.md.
    if status == 0 and res["reason"]:
        raise FormatError("status 0 with a non-empty reason")
    if status != 0 and logs:
        raise FormatError("logs present with status %d" % status)
    if status in (3, 4, 5):
        if accounts:
            raise FormatError("accounts present with status %d" % status)
        if res["gas_used"]:
            raise FormatError("gas_used non-zero with status %d" % status)
    if status == 4 and (res["output"]):
        raise FormatError("output present with status 4")
    return res


# ------------------------------------------------------------ pretty print


def _hx(b):
    return "0x" + bytes(b).hex()


def _clip(b, limit=64):
    h = bytes(b).hex()
    if len(b) > limit:
        return "0x%s… (%d bytes)" % (h[: 2 * limit], len(b))
    return "0x" + h


def format_job(job, full=False):
    clip = (lambda b: _hx(b)) if full else _clip
    out = []
    out.append("JOB version 1, repeat %d" % job["repeat"])
    out.append("environment:")
    out.append("  chain_id         %d" % job["chain_id"])
    out.append("  coinbase         %s" % _hx(job["coinbase"]))
    out.append("  number           %d" % job["number"])
    out.append("  timestamp        %d" % job["timestamp"])
    out.append("  block_gas_limit  %d" % job["block_gas_limit"])
    out.append("  base_fee         %d" % job["base_fee"])
    out.append("  prev_randao      %s" % _hx(job["prev_randao"]))
    out.append("  excess_blob_gas  %d" % job["excess_blob_gas"])
    n = len(job["block_hashes"])
    if n:
        out.append(
            "  block_hashes     %d entries (blocks %d..%d)"
            % (n, job["number"] - n, job["number"] - 1)
        )
    else:
        out.append("  block_hashes     0 entries")
    out.append("transaction:")
    out.append("  tx_type          %d" % job["tx_type"])
    out.append(
        "  sender           %s%s"
        % (_hx(job["sender"]), "  (not supplied: has_signature 2)" if job["has_signature"] == 2 else "")
    )
    out.append(
        "  to               %s"
        % ("(contract creation)" if job["to"] is None else _hx(job["to"]))
    )
    for name in (
        "nonce",
        "gas_limit",
        "value",
        "gas_price",
        "max_fee_per_gas",
        "max_priority_fee_per_gas",
        "max_fee_per_blob_gas",
    ):
        out.append("  %-16s %d" % (name, job[name]))
    out.append("  data             %s" % clip(job["data"]))
    out.append("  access_list      %d entries" % len(job["access_list"]))
    for address, keys in job["access_list"]:
        out.append("    %s" % _hx(address))
        for k in keys:
            out.append("      %s" % _hx(k))
    out.append("  blob_hashes      %d entries" % len(job["blob_hashes"]))
    for h in job["blob_hashes"]:
        out.append("    %s" % _hx(h))
    out.append("  authorizations   %d entries" % len(job["authorizations"]))
    for a in job["authorizations"]:
        out.append(
            "    chain_id %d address %s nonce %d y_parity %d"
            % (a["chain_id"], _hx(a["address"]), a["nonce"], a["y_parity"])
        )
        out.append("      r 0x%064x" % a["r"])
        out.append("      s 0x%064x" % a["s"])
        out.append(
            "      signer %s"
            % ("(none: has_signer 0)" if a["signer"] is None else _hx(a["signer"]))
        )
    out.append("  has_signature    %d" % job["has_signature"])
    out.append("  sig_v            %d" % job["sig_v"])
    out.append("  sig_r            0x%064x" % job["sig_r"])
    out.append("  sig_s            0x%064x" % job["sig_s"])
    out.append("  tx_chain_id      %d" % job["tx_chain_id"])
    out.append("pre-state: %d accounts" % len(job["accounts"]))
    for acc in sorted(job["accounts"], key=lambda a: a["address"]):
        out.extend(_format_account(acc, clip))
    return "\n".join(out)


def _format_account(acc, clip):
    out = []
    if "exists" in acc and not acc["exists"]:
        out.append("  %s  (does not exist)" % _hx(acc["address"]))
        return out
    out.append("  %s" % _hx(acc["address"]))
    out.append("    nonce   %d" % acc["nonce"])
    out.append("    balance %d (0x%x)" % (acc["balance"], acc["balance"]))
    out.append("    code    %s" % clip(acc["code"]))
    for k, v in sorted(acc["storage"]):
        out.append(
            "    storage 0x%x = 0x%x"
            % (int.from_bytes(k, "big"), int.from_bytes(v, "big"))
        )
    return out


def format_result(res, full=False):
    clip = (lambda b: _hx(b)) if full else _clip
    out = []
    out.append(
        "RESULT version 1: status %d (%s)%s"
        % (
            res["status"],
            STATUS_NAMES.get(res["status"], "?"),
            (" reason %r" % res["reason"]) if res["reason"] else "",
        )
    )
    out.append("  gas_used %d" % res["gas_used"])
    out.append("  output   %s" % clip(res["output"]))
    out.append("  logs: %d" % len(res["logs"]))
    for i, log in enumerate(res["logs"]):
        out.append("    [%d] address %s" % (i, _hx(log["address"])))
        for t in log["topics"]:
            out.append("        topic %s" % _hx(t))
        out.append("        data  %s" % clip(log["data"]))
    out.append("  accounts: %d" % len(res["accounts"]))
    for acc in sorted(res["accounts"], key=lambda a: a["address"]):
        out.extend(_format_account(acc, clip))
    return "\n".join(out)


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(
        description="Print a job or result file (FORMAT.md) in readable form."
    )
    ap.add_argument("file", help="job or result file, or - for stdin")
    ap.add_argument("--full", action="store_true", help="do not clip long byte strings")
    args = ap.parse_args()
    raw = sys.stdin.buffer.read() if args.file == "-" else open(args.file, "rb").read()
    try:
        if raw[:4] == JOB_MAGIC:
            print(format_job(decode_job(raw), args.full))
        elif raw[:4] == RESULT_MAGIC:
            print(format_result(decode_result(raw), args.full))
        else:
            sys.exit("neither a job (EVMJ) nor a result (EVMR)")
    except FormatError as e:
        sys.exit("malformed: %s" % e)
