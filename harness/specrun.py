#!/usr/bin/env python3
"""Run a job (docs/FORMAT.md) through the Osaka executable specification.

    specrun.py JOB [--full]            print the specification's result
    specrun.py JOB --result FILE       also write it as a result file

This is the arbiter of the differential fuzzer: when an interpreter and revm
disagree on a job, the specification says which one is right. It is far too
slow to be the fuzzer's oracle (pure Python, roughly a million times slower
than either), so it only ever sees the disagreements.

The specification is taken from ~/work/execution-specs/src (or $EXECUTION_SPECS),
fork `ethereum.forks.osaka`, and is used unmodified with two exceptions that
FORMAT.md makes necessary, both applied by replacing a module attribute at
run time and never by editing the specification:

  * the sender: a job names its sender instead of carrying a signature that
    recovers to it. `recover_sender` is replaced by a function that applies
    the specification's own range checks to the job's signature fields (when
    has_signature is 1) and returns the job's sender.
  * the authorities of set-code authorizations: likewise, `recover_authority`
    applies the specification's range checks and returns the job's signer.

A job with has_signature 2, or with an authorization without signer whose
range checks pass, needs real recovery and is not run (SpecUnavailable).

`repeat` is ignored: the result of a job does not depend on it.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evmfmt  # noqa: E402

SPEC_SRC = os.path.join(
    os.environ.get("EXECUTION_SPECS", os.path.expanduser("~/work/execution-specs")), "src")


class SpecUnavailable(Exception):
    """The specification cannot be asked about this job."""


_loaded = {}


def _load():
    if _loaded:
        return _loaded
    if SPEC_SRC not in sys.path:
        sys.path.insert(0, SPEC_SRC)
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))
    try:
        from ethereum_types.bytes import Bytes, Bytes0, Bytes20, Bytes32
        from ethereum_types.numeric import U8, U64, U256, Uint
        from ethereum.crypto.elliptic_curve import SECP256K1N
        from ethereum.crypto.hash import keccak256
        from ethereum.exceptions import EthereumException, InvalidSignatureError
        from ethereum.forks.osaka import fork, fork_types, state_tracker, transactions, vm
        from ethereum.forks.osaka.vm import eoa_delegation, interpreter
        from ethereum.forks.osaka.vm.exceptions import Revert
        from ethereum.state import EMPTY_CODE_HASH, Account
    except ImportError as e:
        raise SpecUnavailable(
            "the specification could not be imported from %s (%s); it needs the packages "
            "spec256k1, py-ecc, cryptography and platformdirs" % (SPEC_SRC, e))
    _loaded.update(locals())
    return _loaded


def run_spec(job):
    """-> result dict as evmfmt.decode_result gives it. Raises
    SpecUnavailable when the job cannot be put to the specification."""
    m = _load()
    Bytes, Bytes0, Bytes20, Bytes32 = m["Bytes"], m["Bytes0"], m["Bytes20"], m["Bytes32"]
    U8, U64, U256, Uint = m["U8"], m["U64"], m["U256"], m["Uint"]
    fork, tr, vm, st = m["fork"], m["transactions"], m["vm"], m["state_tracker"]
    eoa, Account = m["eoa_delegation"], m["Account"]
    keccak256, EMPTY_CODE_HASH = m["keccak256"], m["EMPTY_CODE_HASH"]
    InvalidSignatureError, N = m["InvalidSignatureError"], m["SECP256K1N"]

    if job["has_signature"] == 2:
        raise SpecUnavailable("has_signature 2 needs sender recovery")
    if job["chain_id"] > 2**64 - 1:
        raise SpecUnavailable("chain_id does not fit the specification's U64")

    def rejected(reason):
        return {"status": 3, "reason": reason, "gas_used": 0, "output": b"", "logs": [],
                "accounts": []}

    # ---- pre-state
    accounts, storage, codes = {}, {}, {EMPTY_CODE_HASH: b""}
    for a in job["accounts"]:
        h = keccak256(a["code"])
        codes[h] = a["code"]
        address = Bytes20(a["address"])
        accounts[address] = Account(nonce=Uint(a["nonce"]), balance=U256(a["balance"]),
                                    code_hash=h)
        storage[address] = {Bytes32(k): U256(int.from_bytes(v, "big")) for k, v in a["storage"]}

    class Pre:
        def get_account_optional(self, address):
            return accounts.get(address)

        def get_storage(self, address, key):
            return storage.get(address, {}).get(key, U256(0))

        def get_code(self, code_hash):
            return Bytes(codes[code_hash])

    # ---- block
    number = job["number"]
    hashes = [Bytes32(h) for h in job["block_hashes"]]
    # FORMAT.md: a block the job does not list has hash zero. The
    # specification indexes its list from the end, so pad the front.
    hashes = [Bytes32(b"\x00" * 32)] * (min(number, 256) - len(hashes)) + hashes
    block_state = st.BlockState(pre_state=Pre())
    block_env = vm.BlockEnvironment(
        chain_id=U64(job["chain_id"]),
        state=block_state,
        block_gas_limit=Uint(job["block_gas_limit"]),
        block_hashes=hashes,
        coinbase=Bytes20(job["coinbase"]),
        number=Uint(number),
        base_fee_per_gas=Uint(job["base_fee"]),
        time=U256(job["timestamp"]),
        prev_randao=Bytes32(job["prev_randao"]),
        excess_blob_gas=U64(job["excess_blob_gas"]) if job["excess_blob_gas"] < 2**64 else None,
        parent_beacon_block_root=Bytes32(b"\x00" * 32),
    )
    if block_env.excess_blob_gas is None:
        raise SpecUnavailable("excess_blob_gas does not fit the specification's U64")

    # ---- transaction
    t = job["tx_type"]
    vouched = job["has_signature"] == 0
    to = Bytes0(b"") if job["to"] is None else Bytes20(job["to"])
    access = tuple(tr.Access(account=Bytes20(a), slots=tuple(Bytes32(k) for k in keys))
                   for a, keys in job["access_list"])
    r = U256(1) if vouched else U256(job["sig_r"])
    s = U256(1) if vouched else U256(job["sig_s"])
    y = U256(0) if vouched else U256(job["sig_v"])
    if t != 0 and job["tx_chain_id"] != job["chain_id"]:
        return rejected("wrong-chain-id")  # FORMAT.md; also covers what U64 cannot hold
    signers = {}
    try:
        if t == 0:
            tx = tr.LegacyTransaction(
                nonce=U256(job["nonce"]), gas_price=Uint(job["gas_price"]),
                gas=Uint(job["gas_limit"]), to=to, value=U256(job["value"]),
                data=Bytes(job["data"]), v=U256(27) if vouched else U256(job["sig_v"]), r=r, s=s)
        elif t == 1:
            tx = tr.AccessListTransaction(
                chain_id=U64(job["tx_chain_id"]), nonce=U256(job["nonce"]),
                gas_price=Uint(job["gas_price"]), gas=Uint(job["gas_limit"]), to=to,
                value=U256(job["value"]), data=Bytes(job["data"]), access_list=access,
                y_parity=y, r=r, s=s)
        elif t == 2:
            tx = tr.FeeMarketTransaction(
                chain_id=U64(job["tx_chain_id"]), nonce=U256(job["nonce"]),
                max_priority_fee_per_gas=Uint(job["max_priority_fee_per_gas"]),
                max_fee_per_gas=Uint(job["max_fee_per_gas"]), gas=Uint(job["gas_limit"]), to=to,
                value=U256(job["value"]), data=Bytes(job["data"]), access_list=access,
                y_parity=y, r=r, s=s)
        elif t == 3:
            if job["to"] is None:
                return rejected("blob-tx-creation")
            tx = tr.BlobTransaction(
                chain_id=U64(job["tx_chain_id"]), nonce=U256(job["nonce"]),
                max_priority_fee_per_gas=Uint(job["max_priority_fee_per_gas"]),
                max_fee_per_gas=Uint(job["max_fee_per_gas"]), gas=Uint(job["gas_limit"]), to=to,
                value=U256(job["value"]), data=Bytes(job["data"]), access_list=access,
                max_fee_per_blob_gas=U256(job["max_fee_per_blob_gas"]),
                blob_versioned_hashes=tuple(Bytes32(h) for h in job["blob_hashes"]),
                y_parity=y, r=r, s=s)
        elif t == 4:
            if job["to"] is None:
                return rejected("set-code-tx-creation")
            if job["nonce"] > 2**64 - 1:
                return rejected("nonce-is-max")
            auths = []
            for a in job["authorizations"]:
                if a["nonce"] > 2**64 - 1 or a["y_parity"] > 255:
                    return rejected("authorization-undecodable")  # FORMAT.md
                auth = m["fork_types"].Authorization(
                    chain_id=U256(a["chain_id"]), address=Bytes20(a["address"]),
                    nonce=U64(a["nonce"]), y_parity=U8(a["y_parity"]), r=U256(a["r"]),
                    s=U256(a["s"]))
                key = (a["chain_id"], a["address"], a["nonce"], a["y_parity"], a["r"], a["s"])
                if key in signers and signers[key] != a["signer"]:
                    raise SpecUnavailable("equal authorization tuples with different signers")
                signers[key] = a["signer"]
                auths.append(auth)
            tx = tr.SetCodeTransaction(
                chain_id=U64(job["tx_chain_id"]), nonce=U64(job["nonce"]),
                max_priority_fee_per_gas=Uint(job["max_priority_fee_per_gas"]),
                max_fee_per_gas=Uint(job["max_fee_per_gas"]), gas=Uint(job["gas_limit"]), to=to,
                value=U256(job["value"]), data=Bytes(job["data"]), access_list=access,
                authorizations=tuple(auths), y_parity=y, r=r, s=s)
        else:
            raise SpecUnavailable("tx_type %d" % t)
    except (OverflowError, ValueError) as e:
        raise SpecUnavailable("a field does not fit the specification's type: %s" % e)

    sender = Bytes20(job["sender"])

    def recover_sender(tx_):
        # the range checks of transactions.recover_sender, then the job's sender
        if tx_.r <= U256(0) or tx_.r >= N:
            raise InvalidSignatureError("bad r")
        if tx_.s <= U256(0) or tx_.s > N // U256(2):
            raise InvalidSignatureError("bad s")
        if not isinstance(tx_, tr.LegacyTransaction) and tx_.y_parity not in (U256(0), U256(1)):
            raise InvalidSignatureError("bad y_parity")
        return sender

    unavailable = []

    def recover_authority(auth):
        # the range checks of eoa_delegation.recover_authority, then the job's signer
        if auth.y_parity not in (0, 1):
            raise InvalidSignatureError("Invalid y_parity in authorization")
        if auth.r <= U256(0) or auth.r >= N:
            raise InvalidSignatureError("Invalid r value in authorization")
        if auth.s <= U256(0) or auth.s > N // U256(2):
            raise InvalidSignatureError("Invalid s value in authorization")
        signer = signers[(int(auth.chain_id), bytes(auth.address), int(auth.nonce),
                          int(auth.y_parity), int(auth.r), int(auth.s))]
        if signer is None:
            unavailable.append("an authorization without signer needs authority recovery")
            raise InvalidSignatureError("unavailable")
        return Bytes20(signer)

    captured = []
    real_call = m["interpreter"].process_message_call

    def process_message_call(message):
        out = real_call(message)
        captured.append(out)
        return out

    saved = (fork.recover_sender, eoa.recover_authority, fork.process_message_call)
    fork.recover_sender = recover_sender
    eoa.recover_authority = recover_authority
    fork.process_message_call = process_message_call
    block_output = vm.BlockOutput()
    try:
        try:
            fork.process_transaction(block_env, block_output, tx, Uint(0))
        except m["EthereumException"] as e:
            if unavailable:
                raise SpecUnavailable(unavailable[0])
            return rejected(type(e).__name__)
    finally:
        fork.recover_sender, eoa.recover_authority, fork.process_message_call = saved
    if unavailable:
        raise SpecUnavailable(unavailable[0])

    out = captured[-1]
    if out.error is None:
        status, reason = 0, ""
    elif isinstance(out.error, m["Revert"]):
        status, reason = 1, "revert"
    else:
        status, reason = 2, type(out.error).__name__
    logs = []
    if status == 0:
        for log in block_output.block_logs:
            logs.append({"address": bytes(log.address), "topics": [bytes(x) for x in log.topics],
                         "data": bytes(log.data)})

    # ---- post-state: the pre-state with the block's writes on top
    post = []
    for address in sorted(set(accounts) | set(block_state.account_writes)):
        acc = block_state.account_writes.get(address, accounts.get(address))
        if acc is None:
            post.append({"address": bytes(address), "exists": 0, "nonce": 0, "balance": 0,
                         "code": b"", "storage": []})
            continue
        slots = {} if address in block_state.storage_clears else dict(storage.get(address, {}))
        slots.update(block_state.storage_writes.get(address, {}))
        code = block_state.code_writes.get(acc.code_hash)
        if code is None:
            code = codes[acc.code_hash]
        post.append({
            "address": bytes(address), "exists": 1, "nonce": int(acc.nonce),
            "balance": int(acc.balance), "code": bytes(code),
            "storage": sorted((bytes(k), int(v).to_bytes(32, "big"))
                              for k, v in slots.items() if int(v) != 0),
        })
    return {"status": status, "reason": reason, "gas_used": int(block_output.block_gas_used),
            "output": bytes(out.return_data), "logs": logs, "accounts": post}


def main():
    import argparse

    ap = argparse.ArgumentParser(description="Run a job through the Osaka executable specification.")
    ap.add_argument("job")
    ap.add_argument("--full", action="store_true", help="do not clip long byte strings")
    ap.add_argument("--result", help="write the result file here")
    args = ap.parse_args()
    with open(args.job, "rb") as f:
        job = evmfmt.decode_job(f.read())
    try:
        res = run_spec(job)
    except SpecUnavailable as e:
        print("specification unavailable: %s" % e, file=sys.stderr)
        return 2
    if args.result:
        with open(args.result, "wb") as f:
            f.write(evmfmt.encode_result(res))
    print(evmfmt.format_result(res, args.full))
    return 0


if __name__ == "__main__":
    sys.exit(main())
