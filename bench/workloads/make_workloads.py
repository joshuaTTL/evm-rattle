#!/usr/bin/env python3
"""Regenerate every benchmark job deterministically.

    ~/work/venv/bin/python bench/workloads/make_workloads.py [options]

Writes, for each workload NAME:
    bench/jobs/NAME.job            the job (docs/FORMAT.md, version 1, repeat 1)
    bench/jobs/NAME.json           metadata (description, gas limit, expected answer, ...)
and the same under bench/jobs-heldout/ for the held-out set.

Every job is one type-2 transaction (has_signature 0, repeat 1) from a funded EOA to a
contract in the pre-state, gas limit <= 16,777,216 (the EIP-7825 cap), rules of Osaka.

Inputs (all local, nothing is fetched):
    bench/workloads/erc20/BenchToken.bin-runtime   compiler output, committed
    bench/workloads/snailtracer/scene-storage.json committed; see --rebuild-snailtracer-scene
    ~/work/baselines/revm/bins/revme/src/cmd/bench/snailtracer.hex   (revm tag v120)
    ~/work/baselines/evm-benchmarks/benchmarks/main/*.json           (held-out set)

The expected answer in the metadata (status, gas_used, output, logs hash) is revm's:
the script runs bench/drivers/revm-bench once per job. With --no-expected the jobs are
written without it (then run the script again once the driver is built).

Before writing, each hand-assembled loop is also evaluated by a small Python model of
its arithmetic; after revm ran, revm's output must equal the model's (this checks the
assembler and the documented loop bodies against an independent calculation).

Options:
    --no-expected                 do not run revm-bench
    --no-heldout                  skip bench/jobs-heldout
    --rebuild-snailtracer-scene   recompute bench/workloads/snailtracer/scene-storage.json
                                  (needs both drivers; see snailtracer_scene())
    --revm-bench PATH             default bench/drivers/revm-bench/target/release/revm-bench
    --evmone-bench PATH           default bench/drivers/evmone-bench/build/evmone-bench
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "harness"))
sys.path.insert(0, HERE)

import evmfmt  # noqa: E402  (harness/evmfmt.py)
from evmasm import assemble  # noqa: E402
from Crypto.Hash import keccak as _keccak  # noqa: E402  (pycryptodome, in the venv)

HOME = os.path.expanduser("~")
REVM_SNAILTRACER_HEX = os.path.join(
    HOME, "work/baselines/revm/bins/revme/src/cmd/bench/snailtracer.hex")
REVM_SNAILTRACER_SHA256 = "2bd26e153c7c023a45b359f68a5ff7afa7b150d88d2cd1dd06b41a2c7c26210d"
EVM_BENCHMARKS = os.path.join(HOME, "work/baselines/evm-benchmarks")
EVM_BENCHMARKS_COMMIT = "d8b88f4046a87d6b902378cef752591f95427b43"

TX_GAS_CAP = 16_777_216  # EIP-7825
M256 = (1 << 256) - 1


def keccak256(data):
    return _keccak.new(digest_bits=256, data=bytes(data)).digest()


def u256(n):
    return int(n).to_bytes(32, "big")


def const(tag, bits=256):
    """A fixed, arbitrary-looking constant: the first `bits` bits of sha256(tag)."""
    v = int.from_bytes(hashlib.sha256(tag.encode()).digest(), "big")
    return v >> (256 - bits)


# ------------------------------------------------------------------ the job frame

SENDER = bytes.fromhex("a94f5374fce5edbc8e2a8697c15331677e6ebf0b")
COINBASE = bytes.fromhex("2adc25665018aa1fe0e6bc666dac8fc2697ff9ba")
CONTRACT = bytes.fromhex("c0de000000000000000000000000000000000001")
GWEI = 10**9
ETHER = 10**18


def make_job(to, data, gas_limit, contracts):
    """One type-2 transaction from SENDER to `to`.

    `contracts` is a list of (address, code, [(key int, value int)]).
    Environment: chain 1, block 24,000,000, timestamp 1,800,000,000, block gas limit
    60,000,000, base fee 1 gwei, no blob gas, no block hashes. The transaction offers
    max fee 2 gwei and priority fee 1 gwei, so the effective gas price is 2 gwei.
    Sender: 1000 ether, nonce 0. The coinbase exists (1 ether) so that paying the
    priority fee does not create an account.
    """
    assert gas_limit <= TX_GAS_CAP
    accounts = [
        {"address": SENDER, "nonce": 0, "balance": 1000 * ETHER, "code": b"", "storage": []},
        {"address": COINBASE, "nonce": 0, "balance": 1 * ETHER, "code": b"", "storage": []},
    ]
    for address, code, storage in contracts:
        accounts.append({
            "address": address, "nonce": 1, "balance": 0, "code": code,
            "storage": [(u256(k), u256(v)) for k, v in sorted(storage) if v != 0],
        })
    return {
        "repeat": 1,
        "chain_id": 1,
        "coinbase": COINBASE,
        "number": 24_000_000,
        "timestamp": 1_800_000_000,
        "block_gas_limit": 60_000_000,
        "base_fee": 1 * GWEI,
        "prev_randao": hashlib.sha256(b"evm-rattle/bench/prev_randao").digest(),
        "excess_blob_gas": 0,
        "block_hashes": [],
        "tx_type": 2,
        "sender": SENDER,
        "to": to,
        "nonce": 0,
        "gas_limit": gas_limit,
        "value": 0,
        "gas_price": 0,
        "max_fee_per_gas": 2 * GWEI,
        "max_priority_fee_per_gas": 1 * GWEI,
        "max_fee_per_blob_gas": 0,
        "data": data,
        "access_list": [],
        "blob_hashes": [],
        "authorizations": [],
        "has_signature": 0,
        "sig_v": 0,
        "sig_r": 0,
        "sig_s": 0,
        "tx_chain_id": 1,
        "accounts": accounts,
    }


# --------------------------------------------------------------- hand-written loops
#
# Every loop has the same frame:
#
#     <prologue: push the loop state>      stack (bottom..top): i, s1, .., sk
#     loop:                                JUMPDEST
#         <body> repeated UNROLL times     (the bodies leave the stack shape unchanged)
#         <footer: i = i - 1; jump to loop while i != 0>
#     <epilogue: RETURN one 32-byte word computed from the state>
#
# The counter i starts at ITERATIONS and sits below the k state words. The footer is
#     SWAPk PUSH1 1 SWAP1 SUB SWAPk DUP(k+1) PUSH2 loop JUMPI      (k > 0)
#     PUSH1 1 SWAP1 SUB DUP1 PUSH2 loop JUMPI                      (k = 0)
# which with the JUMPDEST costs 32 gas (26 for k = 0) per iteration.
#
# ITERATIONS is chosen so that the transaction uses a little under 10,000,000 gas.

RETURN_TOP = "PUSH0 MSTORE PUSH1 32 PUSH0 RETURN"


def footer(k):
    if k == 0:
        return "PUSH1 1 SWAP1 SUB DUP1 PUSH @loop JUMPI"
    return "SWAP%d PUSH1 1 SWAP1 SUB SWAP%d DUP%d PUSH @loop JUMPI" % (k, k, k + 1)


def loop_program(prologue, bodies, k, epilogue):
    return "\n".join([prologue, "loop:"] + bodies + [footer(k), epilogue])


def loop_arith():
    K = const("evm-rattle/loop_arith/K") | 1
    A0 = const("evm-rattle/loop_arith/a")
    B0 = const("evm-rattle/loop_arith/b")
    n, unroll = 41_570, 8
    body = """
        DUP2        ; i K a b a
        MUL         ; i K a (a*b)
        DUP3        ; i K a (a*b) K
        ADD         ; i K a b'            b' = a*b + K
        SWAP1       ; i K b' a
        DUP2        ; i K b' a b'
        SWAP1       ; i K b' b' a
        SUB         ; i K b' (a - b')     new (a, b) = (b', a - b')
    """
    text = loop_program(
        "PUSH %d PUSH32 %#x PUSH32 %#x PUSH32 %#x" % (n, K, A0, B0), [body] * unroll, 3,
        RETURN_TOP)

    def model():
        a, b = A0, B0
        for _ in range(n * unroll):
            b2 = (a * b + K) & M256
            a, b = b2, (a - b2) & M256
        return u256(b)

    return {
        "name": "loop_arith", "k": 3,
        "description": "Tight loop of 256-bit ADD / MUL / SUB on full-width values: "
                       "(a, b) <- (a*b + K, a - (a*b + K)), 8 times per iteration.",
        "code": text, "iterations": n, "unroll": unroll, "body": body, "model": model,
        "state": "i K a b (K odd 256-bit constant; a, b 256-bit, change every body)",
        "returns": "b",
        "constants": {"K": hex(K), "a0": hex(A0), "b0": hex(B0)},
        "body_ops": {"MUL": 1, "ADD": 1, "SUB": 1, "DUP": 3, "SWAP": 2},
    }


def loop_divmod():
    MOD = M256 - 188                                   # 2^256 - 189, odd
    K = const("evm-rattle/loop_divmod/K") | 1
    D0 = const("evm-rattle/loop_divmod/D0", 150) | (1 << 149) | 1   # exactly 150 bits
    X0 = const("evm-rattle/loop_divmod/x") | (1 << 255)
    DD0 = D0 + 12345
    n, unroll = 36_680, 4
    body = """
        DUP1        ; .. x d d
        DUP3        ; .. x d d x
        DIV         ; .. x d q           q = x / d
        SWAP1       ; .. x q d
        DUP3        ; .. x q d x
        MOD         ; .. x q r           r = x % d
        SWAP2       ; .. r q x
        DUP6        ; .. r q x M
        SWAP1       ; .. r q M x
        DUP6        ; .. r q M x K
        MULMOD      ; .. r q x1          x1 = (K * x) % M
        SWAP1       ; .. r x1 q
        DUP4        ; .. r x1 q D0
        ADD         ; .. r x1 d'         d' = q + D0
        SWAP2       ; .. d' x1 r
        ADD         ; .. d' x'           x' = x1 + r
        SWAP1       ; .. x' d'
    """
    text = loop_program(
        "PUSH %d PUSH32 %#x PUSH32 %#x PUSH %#x PUSH32 %#x PUSH %#x" % (n, MOD, K, D0, X0, DD0),
        [body] * unroll, 5, "XOR " + RETURN_TOP)

    stats = {}

    def model():
        x, d = X0, DD0
        qbits, dbits, xbits = [], [], []
        for _ in range(n * unroll):
            q, r = divmod(x, d)
            xbits.append(x.bit_length())
            dbits.append(d.bit_length())
            qbits.append(q.bit_length())
            x1 = (K * x) % MOD
            d = (q + D0) & M256
            x = (x1 + r) & M256
        stats.update({
            "dividend_bits_min": min(xbits), "dividend_bits_median": sorted(xbits)[len(xbits) // 2],
            "divisor_bits_min": min(dbits), "divisor_bits_max": max(dbits),
            "quotient_bits_min": min(qbits), "quotient_bits_median": sorted(qbits)[len(qbits) // 2],
        })
        return u256(x ^ d)

    return {
        "name": "loop_divmod", "k": 5,
        "description": "Tight loop of DIV / MOD / MULMOD with non-trivial operands that "
                       "change every time: a ~256-bit dividend x and a 150-bit divisor d; "
                       "q = x / d, r = x % d, x <- (K*x mod M) + r, d <- q + D0; 4 times "
                       "per iteration.",
        "code": text, "iterations": n, "unroll": unroll, "body": body, "model": model,
        "state": "i M K D0 x d (M = 2^256 - 189, K odd 256-bit, D0 150-bit: constants)",
        "returns": "x XOR d",
        "constants": {"M": hex(MOD), "K": hex(K), "D0": hex(D0), "x0": hex(X0), "d0": hex(DD0)},
        "body_ops": {"DIV": 1, "MOD": 1, "MULMOD": 1, "ADD": 2, "DUP": 5, "SWAP": 6},
        "operand_stats": stats,
    }


def loop_exp():
    H = 1 << 255
    B0 = const("evm-rattle/loop_exp/b") | 1
    E0 = const("evm-rattle/loop_exp/e") | H | 1
    n, unroll = 1_530, 4
    body = """
        SWAP1       ; i H e b
        EXP         ; i H b'             b' = b ** e mod 2^256   (b odd, so b' is odd)
        DUP1        ; i H b' b'
        DUP3        ; i H b' b' H
        OR          ; i H b' e'          e' = b' | 2^255         (a 32-byte exponent)
    """
    text = loop_program(
        "PUSH %d PUSH32 %#x PUSH32 %#x PUSH32 %#x" % (n, H, B0, E0), [body] * unroll, 3,
        "POP " + RETURN_TOP)

    def model():
        b, e = B0, E0
        for _ in range(n * unroll):
            b = pow(b, e, 1 << 256)
            e = b | H
        return u256(b)

    return {
        "name": "loop_exp", "k": 3,
        "description": "Tight loop of EXP with a full 32-byte exponent (1610 gas each): "
                       "b <- b ** e, e <- b | 2^255, 4 times per iteration.",
        "code": text, "iterations": n, "unroll": unroll, "body": body, "model": model,
        "state": "i H b e (H = 2^255 constant; b odd 256-bit; e 256-bit with the top bit set)",
        "returns": "b",
        "constants": {"H": hex(H), "b0": hex(B0), "e0": hex(E0)},
        "body_ops": {"EXP": 1, "OR": 1, "DUP": 2, "SWAP": 1},
    }


def loop_keccak32():
    H0 = const("evm-rattle/loop_keccak32/h")
    n, unroll = 24_940, 8
    body = """
        PUSH0 MSTORE            ; memory[0..32] = h
        PUSH1 32 PUSH0 KECCAK256 ; h' = keccak256(memory[0..32])
    """
    text = loop_program("PUSH %d PUSH32 %#x" % (n, H0), [body] * unroll, 1, RETURN_TOP)

    def model():
        h = u256(H0)
        for _ in range(n * unroll):
            h = keccak256(h)
        return h

    return {
        "name": "loop_keccak32", "k": 1,
        "description": "Tight loop of KECCAK256 over 32 bytes: a hash chain "
                       "h <- keccak256(h), 8 times per iteration.",
        "code": text, "iterations": n, "unroll": unroll, "body": body, "model": model,
        "state": "i h", "returns": "h", "constants": {"h0": hex(H0)},
        "body_ops": {"KECCAK256": 1, "MSTORE": 1, "PUSH": 3},
    }


def loop_keccak1k():
    H0 = const("evm-rattle/loop_keccak1k/h")
    n, unroll = 1_332, 32
    bodies = []
    for j in range(unroll):
        bodies.append("""
        PUSH2 %d MSTORE                ; memory[%d..%d] = h        (word %d of the buffer)
        PUSH2 1024 PUSH0 KECCAK256     ; h' = keccak256(memory[0..1024])
        """ % (32 * j, 32 * j, 32 * j + 32, j))
    text = loop_program("PUSH %d PUSH32 %#x" % (n, H0), bodies, 1, RETURN_TOP)

    def model():
        mem = bytearray(1024)
        h = u256(H0)
        for _ in range(n):
            for j in range(unroll):
                mem[32 * j:32 * j + 32] = h
                h = keccak256(mem)
        return h

    return {
        "name": "loop_keccak1k", "k": 1,
        "description": "Tight loop of KECCAK256 over 1024 bytes: body j (0..31) stores the "
                       "previous hash in word j of a 1024-byte buffer and hashes the whole "
                       "buffer; 32 hashes per iteration.",
        "code": text, "iterations": n, "unroll": unroll, "body": bodies[1], "model": model,
        "state": "i h", "returns": "h", "constants": {"h0": hex(H0)},
        "body_ops": {"KECCAK256": 1, "MSTORE": 1, "PUSH": 3},
    }


def loop_memory():
    K = const("evm-rattle/loop_memory/K") | 1
    V0 = const("evm-rattle/loop_memory/v")
    n, unroll = 25_450, 8
    #        a     src   dst   len      a: where v is stored; then MCOPY(dst, src, len);
    table = [                 #         then v' = MLOAD(dst + (a - src) + 5) + K
        (64, 64, 1024, 32),
        (1100, 1088, 2048, 64),
        (2100, 2080, 2100, 96),      # overlapping, dst > src
        (2200, 2190, 2170, 128),     # overlapping, dst < src
        (3000, 2990, 300, 160),
        (400, 333, 3333, 224),
        (3500, 3401, 501, 256),
        (700, 611, 1211, 320),
    ]
    bodies = []
    for a, src, dst, ln in table:
        c = dst + (a - src) + 5
        assert src <= a and a + 32 <= src + ln and c + 32 <= 4096 and dst + ln <= 4096
        bodies.append("""
        PUSH2 %d MSTORE                       ; memory[%d..+32] = v
        PUSH2 %d PUSH2 %d PUSH2 %d MCOPY      ; memory[%d..+%d] = memory[%d..+%d]
        PUSH2 %d MLOAD                        ; w = memory[%d..+32]
        DUP2 ADD                              ; v' = w + K
        """ % (a, a, ln, src, dst, dst, ln, src, ln, c, c))
    text = loop_program(
        "PUSH0 PUSH2 4064 MSTORE PUSH %d PUSH32 %#x PUSH32 %#x" % (n, K, V0), bodies, 2,
        RETURN_TOP)

    def model():
        mem = bytearray(4096)
        v = V0
        for _ in range(n):
            for a, src, dst, ln in table:
                mem[a:a + 32] = u256(v)
                mem[dst:dst + ln] = bytes(mem[src:src + ln])
                c = dst + (a - src) + 5
                v = (int.from_bytes(mem[c:c + 32], "big") + K) & M256
        return u256(v)

    return {
        "name": "loop_memory", "k": 2,
        "description": "Tight loop of MSTORE / MCOPY / MLOAD over a 4096-byte memory: each "
                       "of the 8 bodies stores v, copies 32..320 bytes (unaligned, two of "
                       "them overlapping) and loads a word 5 bytes off the copy; "
                       "v <- loaded word + K.",
        "code": text, "iterations": n, "unroll": unroll, "body": "".join(bodies),
        "model": model,
        "state": "i K v (K odd 256-bit constant); memory pre-expanded to 4096 bytes",
        "returns": "v", "constants": {"K": hex(K), "v0": hex(V0)},
        "mcopy_table_a_src_dst_len": table,
        "body_ops": {"MSTORE": 1, "MCOPY": 1, "MLOAD": 1, "ADD": 1, "DUP": 1, "PUSH": 5},
    }


def loop_jumpi():
    X0 = const("evm-rattle/loop_jumpi/x")
    Y0 = const("evm-rattle/loop_jumpi/y")
    n, unroll = 18_480, 8
    bodies = []
    for j in range(unroll):
        bodies.append("""
        DUP1 PUSH @a{j} JUMPI             ; taken (x is never 0)
    a{j}:
        PUSH0 PUSH @b{j} JUMPI            ; never taken
    b{j}:
        DUP1 PUSH1 {mask} AND PUSH @c{j} JUMPI   ; taken when bit {j} of x is set
        SWAP1                             ; otherwise exchange x and y
    c{j}:
        PUSH1 1 ADD                       ; x = x + 1
        """.format(j=j, mask=1 << j))
    text = loop_program(
        "PUSH %d PUSH32 %#x PUSH32 %#x" % (n, Y0, X0), bodies, 2, "ADD " + RETURN_TOP)

    def model():
        x, y = X0, Y0
        for _ in range(n):
            for j in range(unroll):
                assert x != 0
                if not (x >> j) & 1:
                    x, y = y, x
                x = (x + 1) & M256
        return u256((x + y) & M256)

    return {
        "name": "loop_jumpi", "k": 2,
        "description": "Tight loop of JUMPI with PUSH / DUP / SWAP: per body one always-taken "
                       "JUMPI, one never-taken JUMPI and one data-dependent JUMPI (bit j of "
                       "x) that skips a SWAP1; then x <- x + 1. 8 bodies (j = 0..7) per "
                       "iteration, 3 JUMPI each.",
        "code": text, "iterations": n, "unroll": unroll, "body": bodies[1], "model": model,
        "state": "i y x", "returns": "x + y", "constants": {"x0": hex(X0), "y0": hex(Y0)},
        "body_ops": {"JUMPI": 3, "JUMPDEST": 3, "PUSH": 6, "DUP": 2, "SWAP": "0 or 1",
                     "AND": 1, "ADD": 1},
    }


def storage_warm():
    init = [const("evm-rattle/storage_warm/slot%d" % s) | 1 for s in range(4)]
    n, unroll = 7_820, 4
    bodies = []
    for s in range(4):
        t = (s + 1) % 4
        bodies.append("""
        PUSH1 %d SLOAD PUSH1 %d SLOAD ADD   ; storage[%d] + storage[%d]
        PUSH1 %d SSTORE                     ; storage[%d] = that sum
        """ % (s, t, s, t, s, s))
    text = loop_program("PUSH %d" % n, bodies, 0,
                        "PUSH0 SLOAD PUSH0 MSTORE PUSH1 32 PUSH0 RETURN")

    def model():
        st = list(init)
        for _ in range(n):
            for s in range(4):
                st[s] = (st[s] + st[(s + 1) % 4]) & M256
        return u256(st[0])

    return {
        "name": "storage_warm", "k": 0,
        "description": "Loop of warm SLOAD and SSTORE over 4 slots that hold non-zero "
                       "256-bit values in the pre-state: storage[s] <- storage[s] + "
                       "storage[(s+1) % 4] for s = 0..3, i.e. 8 SLOAD and 4 SSTORE per "
                       "iteration. After the first iteration (cold SLOAD 2100, first SSTORE "
                       "2900) every SLOAD costs 100 and every SSTORE 100 (warm, dirty slot).",
        "code": text, "iterations": n, "unroll": unroll, "body": "".join(bodies),
        "model": model, "state": "i", "returns": "storage[0]",
        "constants": {"slot%d" % s: hex(v) for s, v in enumerate(init)},
        "storage": [(s, v) for s, v in enumerate(init)],
        "body_ops": {"SLOAD": 2, "SSTORE": 1, "ADD": 1, "PUSH": 3},
    }


LOOPS = [loop_arith, loop_divmod, loop_exp, loop_keccak32, loop_keccak1k, loop_memory,
         loop_jumpi, storage_warm]


def loop_workload(spec):
    code = assemble(spec["code"])
    job = make_job(CONTRACT, b"", TX_GAS_CAP, [(CONTRACT, code, spec.get("storage", []))])
    meta = {
        "kind": "hand-assembled loop (bench/workloads/evmasm.py)",
        "iterations": spec["iterations"],
        "bodies_per_iteration": spec["unroll"],
        "stack_at_loop_head": spec["state"],
        "loop_body": [ln.rstrip() for ln in spec["body"].splitlines() if ln.strip()],
        "body_instruction_counts": spec["body_ops"],
        "loop_overhead": "JUMPDEST " + footer(spec["k"]).replace("@loop", "loop"),
        "returns": spec["returns"],
        "constants": spec["constants"],
        "code_size": len(code),
        "code_sha256": hashlib.sha256(code).hexdigest(),
    }
    for extra in ("mcopy_table_a_src_dst_len",):
        if extra in spec:
            meta[extra] = spec[extra]
    return {"name": spec["name"], "description": spec["description"], "job": job,
            "meta": meta, "model": spec["model"], "stats": spec.get("operand_stats")}


# -------------------------------------------------------------------------- ERC-20

ERC20_DIR = os.path.join(HERE, "erc20")
RECIPIENT = bytes.fromhex("00000000000000000000000000000000000b0b01")


def erc20_code():
    with open(os.path.join(ERC20_DIR, "BenchToken.bin-runtime")) as f:
        return bytes.fromhex(f.read().strip())


def balance_slot(address):
    """Slot of balanceOf[address]: the mapping is at slot 1."""
    return int.from_bytes(keccak256(b"\x00" * 12 + address + u256(1)), "big")


def selector(signature):
    return keccak256(signature.encode())[:4]


def erc20_storage():
    supply = 1_000_000 * ETHER
    return [(0, supply), (balance_slot(SENDER), supply - 5 * ETHER),
            (balance_slot(RECIPIENT), 5 * ETHER)]


def erc20_transfer():
    code = erc20_code()
    amount = 1 * ETHER
    data = selector("transfer(address,uint256)") + b"\x00" * 12 + RECIPIENT + u256(amount)
    job = make_job(CONTRACT, data, 200_000, [(CONTRACT, code, erc20_storage())])
    return {
        "name": "erc20_transfer",
        "description": "One transfer(to, 1e18) on BenchToken (bench/workloads/erc20). Sender "
                       "and recipient both hold a non-zero balance before and after, so both "
                       "balance writes are non-zero to non-zero. Emits one Transfer event; "
                       "returns true.",
        "job": job,
        "meta": {"kind": "Solidity (solc 0.8.39, optimizer 200 runs, evm version osaka)",
                 "source": "bench/workloads/erc20/BenchToken.sol",
                 "calldata": "0x" + data.hex(),
                 "code_size": len(code), "code_sha256": hashlib.sha256(code).hexdigest()},
    }


def erc20_mint_loop():
    code = erc20_code()
    n = 3000
    data = selector("mintLoop(uint256)") + u256(n)
    job = make_job(CONTRACT, data, TX_GAS_CAP, [(CONTRACT, code, erc20_storage())])
    return {
        "name": "erc20_mint_loop",
        "description": "One mintLoop(3000) on BenchToken: 3000 mints, mint i gives i + 1 "
                       "units to address(0x1000 + i % 64). The 64 recipients start with a "
                       "zero balance, so the first 64 mints write a fresh storage slot and "
                       "the other 2936 update a warm one. 3000 Transfer events; returns the "
                       "new total supply.",
        "job": job,
        "meta": {"kind": "Solidity (solc 0.8.39, optimizer 200 runs, evm version osaka)",
                 "source": "bench/workloads/erc20/BenchToken.sol",
                 "mints": n, "calldata": "0x" + data.hex(),
                 "code_size": len(code), "code_sha256": hashlib.sha256(code).hexdigest()},
    }


# --------------------------------------------------------------------- snailtracer
#
# `revme bench snailtracer` (revm v120, bins/revme/src/cmd/bench/snailtracer.rs) calls
# Benchmark() -- calldata 0x30627b7c -- on the runtime code in snailtracer.hex with a gas
# limit of 1,000,000,000, the transaction gas cap disabled (tx_gas_limit_cap = u64::MAX)
# and the nonce check disabled. Benchmark() uses 161,088,532 gas (revm, Osaka): almost ten times
# the EIP-7825 cap. It cannot complete in a valid Osaka transaction, and it takes no size
# argument. Two valid variants are generated, under names that say what they are:
#
#   snailtracer_pixel  (in the default suite) the same code; calldata
#       TracePixel(600, 600, 8), i.e. the third of the four pixels that Benchmark()
#       traces, with the same 8 samples per pixel; pre-state storage = the scene that
#       Benchmark() itself builds before it traces (Benchmark() starts from empty
#       storage, writes the scene, traces, and deletes the scene again). Completes
#       under the cap and returns the pixel's colour. Of the four pixels it is the
#       only one whose 8-sample trace fits under the cap (the others need 17.7 to
#       19.2 million gas).
#   snailtracer_oog    (not in the default suite) exactly revme's code and calldata with
#       gas limit 16,777,216: runs the first 16.8 million gas of Benchmark() and halts
#       out of gas.

SNAIL_DIR = os.path.join(HERE, "snailtracer")
SCENE_FILE = os.path.join(SNAIL_DIR, "scene-storage.json")
SNAIL_PIXEL = (600, 600, 8)


def snailtracer_code():
    with open(REVM_SNAILTRACER_HEX, "rb") as f:
        raw = f.read()
    got = hashlib.sha256(raw).hexdigest()
    if got != REVM_SNAILTRACER_SHA256:
        raise SystemExit("snailtracer.hex sha256 is %s, expected %s"
                         % (got, REVM_SNAILTRACER_SHA256))
    return bytes.fromhex(raw.decode().strip())


def snailtracer_scene(revm_bench, evmone_bench):
    """Recompute the scene storage that the TracePixel variant starts from.

    Benchmark() writes the scene (image size, camera, spheres, triangles) to storage,
    traces four pixels, and deletes the scene again, so its post-state does not hold
    it. The scene is therefore read off an instruction trace: evmone executes the
    snailtracer_oog job (Benchmark() under the gas cap) with the EVMC option `trace`,
    and the scene is every SSTORE before the first write to slot 0x13, the random seed
    that trace() resets when it starts on the first pixel.

    The reconstruction is then checked against revm, with the gas cap lifted as revme
    lifts it: Benchmark() must return the average of TracePixel(x, y, 8) over the four
    pixels it traces, each run from the reconstructed scene.
    """
    code = snailtracer_code()
    benchmark = bytes.fromhex("30627b7c")

    def write_job(job):
        fd, path = tempfile.mkstemp(suffix=".job")
        with os.fdopen(fd, "wb") as f:
            f.write(evmfmt.encode_job(job))
        return path

    def revm_uncapped(data, storage):
        job = make_job(CONTRACT, data, TX_GAS_CAP, [(CONTRACT, code, storage)])
        job["gas_limit"] = 1_000_000_000          # revme's gas limit; not a valid Osaka job
        job["block_gas_limit"] = 1_000_000_000
        path = write_job(job)
        out = subprocess.run(
            [revm_bench, path, "--iters", "1", "--runs", "0", "--lift-tx-gas-cap"],
            check=True, capture_output=True, text=True).stdout
        os.remove(path)
        r = json.loads(out)
        if r["status"] != 0:
            raise SystemExit("snailtracer call %s failed with the cap lifted" % data.hex()[:8])
        return r

    # 1. The SSTOREs of the scene set-up, from evmone's trace.
    path = write_job(make_job(CONTRACT, benchmark, TX_GAS_CAP, [(CONTRACT, code, [])]))
    proc = subprocess.Popen(
        [evmone_bench, path, "--iters", "1", "--runs", "0", "--evmc-option", "trace"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    scene = {}
    seed_seen = False
    for line in proc.stderr:
        if '"opName":"SSTORE"' not in line:
            continue
        stack = json.loads(line)["stack"]
        key, value = int(stack[-1], 16), int(stack[-2], 16)
        if key == 0x13:
            seed_seen = True
            break
        scene[key] = value
    proc.kill()
    proc.wait()
    os.remove(path)
    if not seed_seen:
        raise SystemExit("the trace ended before the first write to the seed slot")
    storage = sorted((k, v) for k, v in scene.items() if v != 0)

    # 2. Check: Benchmark() == average of the four TracePixel(x, y, 8) on this scene.
    full = revm_uncapped(benchmark, [])
    want = [full["output"][i * 64:i * 64 + 2] for i in range(3)]
    pixels = [(512, 384), (325, 540), (600, 600), (522, 524)]
    sums = [0, 0, 0]
    for x, y in pixels:
        r = revm_uncapped(
            selector("TracePixel(int256,int256,int256)") + u256(x) + u256(y) + u256(8), storage)
        for i in range(3):
            sums[i] += int(r["output"][i * 64:i * 64 + 2], 16)
    got = ["%02x" % (v // 4) for v in sums]
    if got != want:
        raise SystemExit("scene check failed: Benchmark() returned %s, the four pixels "
                         "average to %s" % (want, got))

    doc = {
        "comment": "Storage of the snailtracer contract at the moment Benchmark() (calldata "
                   "0x30627b7c) has built its scene and starts tracing: every SSTORE that "
                   "evmone v0.26.0 traced before the first write to slot 0x13 (the seed). "
                   "Checked with revm v120 (gas cap lifted, as `revme bench snailtracer` "
                   "runs): Benchmark() returns the average of TracePixel(x, y, 8) over its "
                   "four pixels on this storage. Written by make_workloads.py "
                   "--rebuild-snailtracer-scene.",
        "benchmark_gas_used": full["gas_used"],
        "benchmark_output_rgb": want,
        "storage": {"%064x" % k: "%064x" % v for k, v in storage},
    }
    os.makedirs(SNAIL_DIR, exist_ok=True)
    with open(SCENE_FILE, "w") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
        f.write("\n")
    return doc


def snailtracer_pixel():
    code = snailtracer_code()
    with open(SCENE_FILE) as f:
        scene = json.load(f)
    storage = [(int(k, 16), int(v, 16)) for k, v in scene["storage"].items()]
    x, y, spp = SNAIL_PIXEL
    data = selector("TracePixel(int256,int256,int256)") + u256(x) + u256(y) + u256(spp)
    job = make_job(CONTRACT, data, TX_GAS_CAP, [(CONTRACT, code, storage)])
    return {
        "name": "snailtracer_pixel",
        "description": "Snailtracer under the Osaka gas cap: the bytecode of `revme bench "
                       "snailtracer`, calldata TracePixel(%d, %d, %d) -- the third of the "
                       "four pixels that Benchmark() traces, with the same %d samples -- "
                       "starting from the scene storage that Benchmark() builds before it "
                       "traces. NOT revme's workload: Benchmark() itself needs %d gas, "
                       "far above the 16,777,216 cap, and takes no size argument."
                       % (x, y, spp, spp, scene["benchmark_gas_used"]),
        "job": job,
        "meta": {"kind": "snailtracer bytecode from revm v120 "
                         "(bins/revme/src/cmd/bench/snailtracer.hex)",
                 "calldata": "0x" + data.hex(),
                 "storage_slots": len(storage),
                 "storage_source": "bench/workloads/snailtracer/scene-storage.json",
                 "revme_benchmark_gas_used": scene["benchmark_gas_used"],
                 "code_size": len(code), "code_sha256": hashlib.sha256(code).hexdigest()},
    }


def snailtracer_oog():
    code = snailtracer_code()
    data = bytes.fromhex("30627b7c")
    job = make_job(CONTRACT, data, TX_GAS_CAP, [(CONTRACT, code, [])])
    return {
        "name": "snailtracer_oog",
        "default": False,
        "description": "Exactly the bytecode and calldata of `revme bench snailtracer` "
                       "(Benchmark(), 0x30627b7c, empty storage) in a valid Osaka "
                       "transaction: gas limit 16,777,216. Benchmark() needs about 161 "
                       "million gas, so this executes its first 16.8 million gas and halts "
                       "out of gas. Not in the default suite.",
        "job": job,
        "meta": {"kind": "snailtracer bytecode from revm v120 "
                         "(bins/revme/src/cmd/bench/snailtracer.hex)",
                 "calldata": "0x" + data.hex(),
                 "code_size": len(code), "code_sha256": hashlib.sha256(code).hexdigest()},
    }


# ------------------------------------------------------------------------ held-out
#
# Two workloads of the main suite of github.com/ipsilon/evm-benchmarks, taken from the
# local clone. Only the contract code and the calldata come from the fixture; the
# transaction frame is this file's (type 2, gas limit 16,777,216), because the fixtures
# are London state tests with a gas limit of 1,000,000,000.

HELDOUT = [
    # (job name, fixture file, fixture key, index into transaction.data, label)
    ("sha1_shifts", "sha1_shifts.json", "sha1_shifts", 1, "5311"),
    ("blake2b_shifts", "blake2b_shifts.json", "blake2b_shifts", 0, "8415nulls"),
]


def heldout_workloads():
    out = []
    for name, fname, key, index, label in HELDOUT:
        path = os.path.join(EVM_BENCHMARKS, "benchmarks", "main", fname)
        with open(path) as f:
            fixture = json.load(f)[key]
        to = bytes.fromhex(fixture["transaction"]["to"][2:])
        code = bytes.fromhex(fixture["pre"]["0x" + to.hex()]["code"][2:])
        storage = fixture["pre"]["0x" + to.hex()]["storage"]
        assert not storage
        assert fixture["_info"]["labels"][str(index)] == label
        data = bytes.fromhex(fixture["transaction"]["data"][index][2:])
        job = make_job(to, data, TX_GAS_CAP, [(to, code, [])])
        out.append({
            "name": name,
            "heldout": True,
            "description": "Held-out: %s of ipsilon/evm-benchmarks (benchmarks/main/%s), "
                           "input '%s' (transaction.data[%d])." % (key, fname, label, index),
            "job": job,
            "meta": {"kind": "ipsilon/evm-benchmarks, commit " + EVM_BENCHMARKS_COMMIT,
                     "fixture": "benchmarks/main/" + fname,
                     "input_label": label, "calldata_size": len(data),
                     "code_size": len(code), "code_sha256": hashlib.sha256(code).hexdigest()},
        })
    return out


# ---------------------------------------------------------------------------- main

def run_revm(revm_bench, job_path):
    out = subprocess.run([revm_bench, job_path, "--iters", "1", "--runs", "0"],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def write_workload(w, directory, revm_bench):
    os.makedirs(directory, exist_ok=True)
    blob = evmfmt.encode_job(w["job"])
    assert evmfmt.encode_job(evmfmt.decode_job(blob)) == blob
    job_path = os.path.join(directory, w["name"] + ".job")
    with open(job_path, "wb") as f:
        f.write(blob)
    meta = {
        "name": w["name"],
        "description": w["description"],
        "suite": "heldout" if w.get("heldout") else "main",
        "default": w.get("default", True),
        "gas_limit": w["job"]["gas_limit"],
        "job_file": w["name"] + ".job",
        "job_sha256": hashlib.sha256(blob).hexdigest(),
        "details": w["meta"],
    }
    model_output = w["model"]() if "model" in w else None
    if w.get("stats"):
        meta["details"]["operand_stats"] = w["stats"]
    if revm_bench:
        r = run_revm(revm_bench, job_path)
        output = bytes.fromhex(r["output"])
        meta["expected"] = {
            "source": "revm v120 (bench/drivers/revm-bench)",
            "status": r["status"],
            "gas_used": r["gas_used"],
            "output_size": len(output),
            "output_sha256": hashlib.sha256(output).hexdigest(),
            "logs_hash": r["logs_hash"],
        }
        if len(output) <= 96:
            meta["expected"]["output"] = "0x" + output.hex()
        if model_output is not None:
            if output != model_output:
                raise SystemExit("%s: revm returned %s, the Python model %s"
                                 % (w["name"], output.hex(), model_output.hex()))
            meta["details"]["python_model"] = "output equals the Python model of the loop"
    with open(os.path.join(directory, w["name"] + ".json"), "w") as f:
        json.dump(meta, f, indent=1, sort_keys=True)
        f.write("\n")
    return meta


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-expected", action="store_true")
    ap.add_argument("--no-heldout", action="store_true")
    ap.add_argument("--rebuild-snailtracer-scene", action="store_true")
    ap.add_argument("--revm-bench", default=os.path.join(
        REPO, "bench/drivers/revm-bench/target/release/revm-bench"))
    ap.add_argument("--evmone-bench", default=os.path.join(
        REPO, "bench/drivers/evmone-bench/build/evmone-bench"))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    revm_bench = None if args.no_expected else args.revm_bench
    if revm_bench and not os.path.exists(revm_bench):
        raise SystemExit("%s not found: build it (bench/drivers/revm-bench/build.sh) or "
                         "pass --no-expected" % revm_bench)
    if args.rebuild_snailtracer_scene:
        if not revm_bench:
            raise SystemExit("--rebuild-snailtracer-scene needs revm-bench")
        scene = snailtracer_scene(revm_bench, args.evmone_bench)
        print("scene: %d slots, Benchmark() gas %d" % (
            len(scene["storage"]), scene["benchmark_gas_used"]))

    main_set = [loop_workload(f()) for f in LOOPS]
    main_set = [snailtracer_pixel(), snailtracer_oog(), erc20_transfer(), erc20_mint_loop()] \
        + main_set
    for w in main_set:
        meta = write_workload(w, os.path.join(REPO, "bench", "jobs"), revm_bench)
        if not args.quiet:
            e = meta.get("expected", {})
            print("%-18s status %s gas %s output %s" % (
                w["name"], e.get("status"), e.get("gas_used"),
                e.get("output", "(%s bytes)" % e.get("output_size"))))
    if not args.no_heldout:
        for w in heldout_workloads():
            write_workload(w, os.path.join(REPO, "bench", "jobs-heldout"), revm_bench)
            if not args.quiet:
                print("%-18s written (held-out)" % w["name"])


if __name__ == "__main__":
    main()
