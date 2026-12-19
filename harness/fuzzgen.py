"""Case generators of the differential fuzzer (see fuzz.py).

Two generators, each a pure function of a `random.Random`:

  gen_random(rng)            a job whose pre-state holds freshly generated
                             programs that call, create and destroy each other
  gen_mutated(rng, corpus)   a real job from the state-test fixtures (or from
                             bench/jobs) with the code of one of its contracts
                             mutated, and sometimes its gas limit, calldata or
                             value

Both return a job dict as evmfmt.encode_job takes it.
"""

import os
import pickle
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import convert  # noqa: E402
import evmfmt  # noqa: E402

# ------------------------------------------------------------------ opcodes

# name: (byte, items popped, items pushed)
OPS = {
    "STOP": (0x00, 0, 0), "ADD": (0x01, 2, 1), "MUL": (0x02, 2, 1), "SUB": (0x03, 2, 1),
    "DIV": (0x04, 2, 1), "SDIV": (0x05, 2, 1), "MOD": (0x06, 2, 1), "SMOD": (0x07, 2, 1),
    "ADDMOD": (0x08, 3, 1), "MULMOD": (0x09, 3, 1), "EXP": (0x0A, 2, 1),
    "SIGNEXTEND": (0x0B, 2, 1),
    "LT": (0x10, 2, 1), "GT": (0x11, 2, 1), "SLT": (0x12, 2, 1), "SGT": (0x13, 2, 1),
    "EQ": (0x14, 2, 1), "ISZERO": (0x15, 1, 1), "AND": (0x16, 2, 1), "OR": (0x17, 2, 1),
    "XOR": (0x18, 2, 1), "NOT": (0x19, 1, 1), "BYTE": (0x1A, 2, 1), "SHL": (0x1B, 2, 1),
    "SHR": (0x1C, 2, 1), "SAR": (0x1D, 2, 1), "CLZ": (0x1E, 1, 1),
    "KECCAK256": (0x20, 2, 1),
    "ADDRESS": (0x30, 0, 1), "BALANCE": (0x31, 1, 1), "ORIGIN": (0x32, 0, 1),
    "CALLER": (0x33, 0, 1), "CALLVALUE": (0x34, 0, 1), "CALLDATALOAD": (0x35, 1, 1),
    "CALLDATASIZE": (0x36, 0, 1), "CALLDATACOPY": (0x37, 3, 0), "CODESIZE": (0x38, 0, 1),
    "CODECOPY": (0x39, 3, 0), "GASPRICE": (0x3A, 0, 1), "EXTCODESIZE": (0x3B, 1, 1),
    "EXTCODECOPY": (0x3C, 4, 0), "RETURNDATASIZE": (0x3D, 0, 1),
    "RETURNDATACOPY": (0x3E, 3, 0), "EXTCODEHASH": (0x3F, 1, 1),
    "BLOCKHASH": (0x40, 1, 1), "COINBASE": (0x41, 0, 1), "TIMESTAMP": (0x42, 0, 1),
    "NUMBER": (0x43, 0, 1), "PREVRANDAO": (0x44, 0, 1), "GASLIMIT": (0x45, 0, 1),
    "CHAINID": (0x46, 0, 1), "SELFBALANCE": (0x47, 0, 1), "BASEFEE": (0x48, 0, 1),
    "BLOBHASH": (0x49, 1, 1), "BLOBBASEFEE": (0x4A, 0, 1),
    "POP": (0x50, 1, 0), "MLOAD": (0x51, 1, 1), "MSTORE": (0x52, 2, 0),
    "MSTORE8": (0x53, 2, 0), "SLOAD": (0x54, 1, 1), "SSTORE": (0x55, 2, 0),
    "JUMP": (0x56, 1, 0), "JUMPI": (0x57, 2, 0), "PC": (0x58, 0, 1), "MSIZE": (0x59, 0, 1),
    "GAS": (0x5A, 0, 1), "JUMPDEST": (0x5B, 0, 0), "TLOAD": (0x5C, 1, 1),
    "TSTORE": (0x5D, 2, 0), "MCOPY": (0x5E, 3, 0), "PUSH0": (0x5F, 0, 1),
    "LOG0": (0xA0, 2, 0), "LOG1": (0xA1, 3, 0), "LOG2": (0xA2, 4, 0), "LOG3": (0xA3, 5, 0),
    "LOG4": (0xA4, 6, 0),
    "CREATE": (0xF0, 3, 1), "CALL": (0xF1, 7, 1), "CALLCODE": (0xF2, 7, 1),
    "RETURN": (0xF3, 2, 0), "DELEGATECALL": (0xF4, 6, 1), "CREATE2": (0xF5, 4, 1),
    "STATICCALL": (0xFA, 6, 1), "REVERT": (0xFD, 2, 0), "INVALID": (0xFE, 0, 0),
    "SELFDESTRUCT": (0xFF, 1, 0),
}
for _n in range(1, 33):
    OPS["PUSH%d" % _n] = (0x5F + _n, 0, 1)
for _n in range(1, 17):
    OPS["DUP%d" % _n] = (0x7F + _n, _n, _n + 1)
    OPS["SWAP%d" % _n] = (0x8F + _n, _n + 1, _n + 1)

VALID_BYTES = sorted(v[0] for v in OPS.values())
TERMINATORS = {0x00, 0xF3, 0xFD, 0xFE, 0xFF}
# Every defined opcode except PUSH1..32 (they need immediates), for
# substitution and raw generation.
PLAIN_BYTES = [b for b in VALID_BYTES if not 0x60 <= b <= 0x7F]

BIN_OPS = ["ADD", "MUL", "SUB", "DIV", "SDIV", "MOD", "SMOD", "EXP", "SIGNEXTEND", "LT", "GT",
           "SLT", "SGT", "EQ", "AND", "OR", "XOR", "BYTE", "SHL", "SHR", "SAR"]
UN_OPS = ["ISZERO", "NOT", "CLZ"]
ENV_OPS = ["ADDRESS", "ORIGIN", "CALLER", "CALLVALUE", "CALLDATASIZE", "CODESIZE", "GASPRICE",
           "RETURNDATASIZE", "COINBASE", "TIMESTAMP", "NUMBER", "PREVRANDAO", "GASLIMIT",
           "CHAINID", "SELFBALANCE", "BASEFEE", "BLOBBASEFEE", "PC", "MSIZE", "GAS"]

U256 = (1 << 256) - 1
INTERESTING = [
    0, 0, 0, 1, 1, 2, 3, 4, 5, 7, 8, 15, 16, 31, 32, 33, 63, 64, 65, 127, 128, 255, 256, 257,
    0x7FFF, 0x8000, 0xFFFF, 0x10000, (1 << 31) - 1, 1 << 31, (1 << 32) - 1, 1 << 32,
    (1 << 63) - 1, 1 << 63, (1 << 64) - 1, 1 << 64, (1 << 127), (1 << 128) - 1, 1 << 128,
    (1 << 160) - 1, 1 << 160, (1 << 255) - 1, 1 << 255, (1 << 255) + 1, U256 - 1, U256, U256,
    1 << 254, 1 << 248, 0x0101010101010101010101010101010101010101010101010101010101010101,
]

# Precompiles. The curve ones make evm-rattle answer UNSUPPORTED, so they are
# picked rarely, but they are picked.
PLAIN_PRECOMPILES = [2, 3, 4, 5, 9]
CURVE_PRECOMPILES = [1, 6, 7, 8, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x100]
CURVE_PICK = 0.0025  # chance that an address operand is a curve precompile


def addr(n):
    return n.to_bytes(20, "big")


SENDER = bytes.fromhex("a11ce0000000000000000000000000000000a11c")
EOA = bytes.fromhex("e0a0000000000000000000000000000000000e0a")
DELEGATED = bytes.fromhex("de1e6a7ed0000000000000000000000000de1e6a")
COINBASE = bytes.fromhex("c01bba5e0000000000000000000000000000ba5e")
NOBODY = bytes.fromhex("dead00000000000000000000000000000000beef")


def contract_address(i):
    return bytes.fromhex("c0de%036x" % (i + 1))


# ---------------------------------------------------------------- assembler


class Program:
    """Structured program generator. Tracks the stack height so that almost
    every instruction finds its operands; statements leave the stack as they
    found it, except for a few values kept as "variables" at the bottom."""

    def __init__(self, rng, addresses, n_blobs=0, number=1, wild=1.0):
        # wild in (0, 1]: scales how often the program does something that
        # is likely to end its frame (huge memory offsets, stray opcodes,
        # jumps to constants, out-of-bounds copies). The frame the
        # transaction enters is usually tame, so that execution gets deep;
        # the contracts it calls are usually wild.
        self.wild = wild
        self.rng = rng
        self.addresses = addresses  # contracts and accounts worth naming
        self.n_blobs = n_blobs
        self.number = number
        self.items = []  # bytes | ("label", id) | ("pushlabel", id)
        self.h = 0  # stack height
        self.nvars = 0  # values kept at the bottom of the stack
        self.labels = 0
        self.nested = 0

    # -- emission
    def op(self, name):
        byte, pops, pushes = OPS[name]
        self.items.append(bytes([byte]))
        self.h += pushes - pops

    def raw(self, data):
        self.items.append(bytes(data))

    def push(self, value, wide=False):
        rng = self.rng
        if value == 0 and rng.random() < 0.8:
            self.op("PUSH0")
            return
        data = value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big")
        if wide or rng.random() < 0.06:
            data = data.rjust(rng.randint(len(data), 32), b"\x00")
        self.items.append(bytes([0x5F + len(data)]) + data)
        self.h += 1

    def push_bytes(self, data):
        assert 1 <= len(data) <= 32
        self.items.append(bytes([0x5F + len(data)]) + bytes(data))
        self.h += 1

    def new_label(self):
        self.labels += 1
        return self.labels

    def push_label(self, label):
        self.items.append(("pushlabel", label))
        self.h += 1

    def place(self, label):
        self.items.append(("label", label))

    def assemble(self):
        pos = 0
        where = {}
        for it in self.items:
            if isinstance(it, bytes):
                pos += len(it)
            elif it[0] == "label":
                where[it[1]] = pos
                pos += 1
            else:
                pos += 3
        out = bytearray()
        for it in self.items:
            if isinstance(it, bytes):
                out += it
            elif it[0] == "label":
                out.append(0x5B)
            else:
                out.append(0x61)
                out += (where[it[1]] & 0xFFFF).to_bytes(2, "big")
        return bytes(out)

    # -- constants by role
    def c_any(self):
        rng = self.rng
        r = rng.random()
        if r < 0.55:
            return rng.choice(INTERESTING)
        if r < 0.70:
            return rng.randrange(0, 300)
        if r < 0.80:
            return int.from_bytes(self.c_addr_bytes(), "big")
        if r < 0.90:
            return rng.getrandbits(rng.choice([8, 16, 32, 64, 128, 160, 255, 256]))
        return U256 - rng.randrange(0, 300)

    def c_off(self):
        rng = self.rng
        r = rng.random()
        big = 0.03 * self.wild
        if r < big / 2:
            return rng.choice([(1 << 32) - 1, 1 << 32, (1 << 64) - 1, 1 << 64, U256 - 31, U256])
        if r < big:
            return rng.choice([0x8000, 0x10000, 0x20000, 0xFFFFE0, 1 << 20, 1 << 24])
        if r < 0.80:
            return rng.choice([0, 0, 0, 1, 4, 31, 32, 32, 33, 64, 96, 128]) if r < 0.6 else rng.randrange(0, 200)
        return rng.randrange(200, 3000)

    def c_size(self):
        rng = self.rng
        r = rng.random()
        big = 0.03 * self.wild
        if r < big / 2:
            return rng.choice([(1 << 32) - 1, (1 << 64) - 1, 1 << 64, U256])
        if r < big:
            return rng.choice([24576, 24577, 49152, 49153, 1 << 17, 1 << 20])
        if r < 0.84:
            return rng.choice([0, 0, 1, 4, 20, 31, 32, 32, 33, 64, 68, 96]) if r < 0.6 else rng.randrange(0, 160)
        return rng.randrange(160, 2500)

    def c_key(self):
        rng = self.rng
        return rng.randrange(0, 6) if rng.random() < 0.85 else self.c_any()

    def c_value(self):
        rng = self.rng
        r = rng.random()
        if r < 0.72:
            return 0
        if r < 0.90:
            return rng.choice([1, 1, 2, 100, 1000])
        if r < 0.97:
            return rng.randrange(1, 10**6)
        return rng.choice([10**18, 10**30, U256])

    def c_gas(self):
        rng = self.rng
        if rng.random() < 1 - 0.2 * self.wild:
            return rng.choice([0, 1, 100, 700, 2300, 2301, 5000, 9000, 25000, 50000, 50000,
                               100000, 200000])
        return rng.choice([10**7, (1 << 63) - 1, (1 << 64) - 1, 1 << 64, U256])

    def c_addr_bytes(self):
        rng = self.rng
        r = rng.random()
        if r < CURVE_PICK:
            return addr(rng.choice(CURVE_PRECOMPILES))
        if r < 0.62:
            return rng.choice(self.addresses)
        if r < 0.74:
            return addr(rng.choice(PLAIN_PRECOMPILES))
        if r < 0.80:
            return rng.choice([SENDER, EOA, COINBASE, DELEGATED])
        if r < 0.86:
            return NOBODY
        if r < 0.90:
            return addr(rng.choice([0, 0x12, 0x13, 0xFF, 0x101, 0x1FF]))
        if r < 0.95:
            return addr(rng.getrandbits(160))
        # dirty upper bits are handled by the caller when it wants them
        return rng.choice(self.addresses)

    # -- expressions: leave exactly one value on the stack
    def expr(self, role="any", depth=0):
        rng = self.rng
        r = rng.random()
        if role == "addr":
            if r < 0.80:
                a = int.from_bytes(self.c_addr_bytes(), "big")
                if rng.random() < 0.04:
                    a |= rng.getrandbits(96) << 160  # dirty upper bits
                    self.push(a)
                else:
                    self.push_bytes(a.to_bytes(20, "big")) if rng.random() < 0.5 else self.push(a)
                return
            if r < 0.92:
                self.op(rng.choice(["ADDRESS", "CALLER", "ORIGIN", "COINBASE"]))
                return
        elif role in ("off", "size"):
            if r < 0.88:
                self.push(self.c_off() if role == "off" else self.c_size())
                return
            if r < 0.95:
                self.op(rng.choice(["CALLDATASIZE", "RETURNDATASIZE", "MSIZE", "CODESIZE"]))
                return
            if rng.random() > self.wild:  # an arbitrary value as offset or size ends most frames
                self.push(self.c_off() if role == "off" else self.c_size())
                return
        elif role == "gas":
            # all the gas only sometimes: a callee that halts burns what it got
            if r < 0.04 + 0.26 * self.wild:
                self.op("GAS")
                return
            if r < 0.94:
                self.push(self.c_gas())
                return
        elif role == "key":
            if r < 0.85:
                self.push(self.c_key())
                return
        elif role == "value":
            if r < 0.90:
                self.push(self.c_value())
                return
            if r < 0.95:
                self.op(rng.choice(["CALLVALUE", "SELFBALANCE"]))
                return
        # the general case
        r = rng.random()
        if r < 0.45 or depth >= 3:
            self.push(self.c_any())
        elif r < 0.55 and self.nvars and self.h < 1000:
            j = rng.randrange(self.nvars)  # variable j counted from the bottom
            n = self.h - j
            if 1 <= n <= 16:
                self.op("DUP%d" % n)
            else:
                self.push(self.c_any())
        elif r < 0.67:
            self.op(rng.choice(ENV_OPS))
        elif r < 0.82:
            kind = rng.choice(["CALLDATALOAD", "MLOAD", "SLOAD", "TLOAD", "un", "un", "BALANCE",
                               "EXTCODESIZE", "EXTCODEHASH", "BLOCKHASH", "BLOBHASH"])
            if kind == "un":
                self.expr("any", depth + 1)
                self.op(rng.choice(UN_OPS))
            elif kind in ("CALLDATALOAD", "MLOAD"):
                self.expr("off", depth + 1)
                self.op(kind)
            elif kind in ("SLOAD", "TLOAD"):
                self.expr("key", depth + 1)
                self.op(kind)
            elif kind == "BLOCKHASH":
                if rng.random() < 0.7:
                    self.push(max(0, self.number - rng.choice([0, 1, 1, 2, 3, 100, 255, 256, 257, 258])))
                else:
                    self.expr("any", depth + 1)
                self.op(kind)
            elif kind == "BLOBHASH":
                self.push(rng.choice([0, 0, 1, 2, 5, 6, self.n_blobs, U256]))
                self.op(kind)
            else:
                self.expr("addr", depth + 1)
                self.op(kind)
        elif r < 0.96:
            name = rng.choice(BIN_OPS)
            self.expr("any", depth + 1)
            self.expr("any", depth + 1)
            self.op(name)
        elif r < 0.99:
            self.expr("any", depth + 1)
            self.expr("any", depth + 1)
            self.expr("any", depth + 1)
            self.op(rng.choice(["ADDMOD", "MULMOD"]))
        else:
            self.expr("size", depth + 1)
            self.expr("off", depth + 1)
            self.op("KECCAK256")

    # -- getting rid of a result
    def dispose(self):
        rng = self.rng
        r = rng.random()
        if r < 0.28:
            self.op("POP")
        elif r < 0.68:
            self.push(rng.choice([0, 32, 64, 96, 128, rng.randrange(0, 300)]))
            self.op("MSTORE")
        elif r < 0.84:
            self.push(self.c_key())
            self.op("SSTORE")
        elif r < 0.90:
            self.push(self.c_key())
            self.op("TSTORE")
        elif not self.nested and self.nvars < 10 and self.h == self.nvars + 1:
            self.nvars += 1  # keep it as a variable
        else:
            self.op("POP")

    # -- statements
    def s_store(self):
        rng = self.rng
        kind = rng.choice(["MSTORE", "MSTORE", "MSTORE8", "SSTORE", "SSTORE", "TSTORE"])
        r = rng.random()
        if kind == "SSTORE" and r < 0.6:
            # the values the SSTORE gas and refund rules tell apart
            self.push(0 if r < 0.3 else rng.choice([1, 1, 2, 3]))
        else:
            self.expr("any")
        self.expr("off" if kind.startswith("M") else "key")
        self.op(kind)

    def s_compute(self):
        self.expr("any")
        self.dispose()

    def s_copy(self):
        rng = self.rng
        kind = rng.choice(["CALLDATACOPY", "CODECOPY", "EXTCODECOPY", "RETURNDATACOPY", "MCOPY",
                           "MCOPY"])
        if kind == "RETURNDATACOPY" and rng.random() < 1 - 0.3 * self.wild:
            # in bounds: copy everything
            self.op("RETURNDATASIZE")
            self.op("PUSH0")
            self.expr("off")
            self.op(kind)
            return
        self.expr("size")
        self.expr("off")  # source offset
        self.expr("off")  # destination
        if kind == "EXTCODECOPY":
            self.expr("addr")
        self.op(kind)

    def s_zero_size(self):
        """Size zero with any offset: no memory expansion, no charge."""
        rng = self.rng
        far = rng.choice([1 << 32, 1 << 64, (1 << 64) - 1, 1 << 255, U256, 0x10000, 3000])
        kind = rng.choice(["MCOPY", "CALLDATACOPY", "CODECOPY", "EXTCODECOPY", "KECCAK256",
                           "LOG0", "LOG1", "CALL", "STATICCALL", "CREATE"])
        if kind == "MCOPY":
            self.op("PUSH0")
            self.push(rng.choice([0, far]))
            self.push(far)
            self.op(kind)
        elif kind in ("CALLDATACOPY", "CODECOPY", "EXTCODECOPY"):
            self.op("PUSH0")
            self.push(rng.choice([0, far]))
            self.push(far)
            if kind == "EXTCODECOPY":
                self.expr("addr")
            self.op(kind)
        elif kind == "KECCAK256":
            self.op("PUSH0")
            self.push(far)
            self.op(kind)
            self.dispose()
        elif kind in ("LOG0", "LOG1"):
            if kind == "LOG1":
                self.expr("any")
            self.op("PUSH0")
            self.push(far)
            self.op(kind)
        elif kind == "CREATE":
            self.op("PUSH0")
            self.push(far)
            self.op("PUSH0")
            self.op("CREATE")
            self.dispose()
        else:
            self.op("PUSH0")  # return size
            self.push(far)
            self.op("PUSH0")  # argument size
            self.push(far)
            if kind == "CALL":
                self.op("PUSH0")
            self.expr("addr")
            self.push(rng.choice([0, 5000, 50000]))
            self.op(kind)
            self.dispose()

    def s_dead_jumpi(self):
        """JUMPI with a zero condition: the destination is not checked."""
        self.op("PUSH0")
        self.push(self.rng.choice([0, 1, 0xFFFF, 1 << 64, U256, self.rng.randrange(0, 400)]))
        self.op("JUMPI")

    def s_precompile(self):
        """A call to a hash, identity, modexp or blake2f precompile with an
        input of the right shape, and the answer made visible."""
        rng = self.rng
        which = rng.choice([2, 3, 4, 5, 5, 5, 5, 9, 9])
        if which == 5:
            lens = [rng.choice([0, 1, 1, 2, 8, 31, 32, 32, 33, 64, 65, 96])
                    if rng.random() < 0.88 else
                    rng.choice([255, 256, 1024, 1025, 1 << 32, (1 << 64) - 1, 1 << 64, U256])
                    for _ in range(3)]
            data = b"".join(n.to_bytes(32, "big") for n in lens)
            for n in lens:
                if n > 96:
                    data += bytes(rng.getrandbits(8) for _ in range(rng.choice([0, 1, 32, 64])))
                    break
                k = rng.random()
                if k < 0.25:
                    data += bytes(n)
                elif k < 0.45:
                    data += (rng.choice([1, 2, 3, 255, 65537]) % (1 << (8 * n)) if n else 0) \
                        .to_bytes(n, "big")
                elif k < 0.6:
                    data += b"\xff" * n
                else:
                    data += bytes(rng.getrandbits(8) for _ in range(n))
            if rng.random() < 0.15:
                data = data[: rng.randrange(0, len(data) + 1)]
        elif which == 9:
            rounds = rng.choice([0, 1, 1, 12, 12, 100, 5000]) if rng.random() < 0.96 else 0xFFFFFFFF
            data = rounds.to_bytes(4, "big") + bytes(rng.getrandbits(8) for _ in range(208))
            data += bytes([rng.choice([0, 1, 1, 1]) if rng.random() < 0.93 else rng.choice([2, 255])])
            if rng.random() < 0.06:
                data = data[:-1] if rng.random() < 0.5 else data + b"\x00"
        else:
            data = bytes(rng.getrandbits(8) for _ in range(rng.choice([0, 1, 31, 32, 33, 64, 100])))
        base = rng.choice([0, 0, 32, 100])
        for i in range(0, len(data), 32):
            self.push_bytes(data[i:i + 32].ljust(32, b"\x00"))
            self.push(base + i)
            self.op("MSTORE")
        kind = rng.choice(["CALL", "STATICCALL", "STATICCALL", "DELEGATECALL", "CALLCODE"])
        self.push(rng.choice([0, 32, 32, 64]))  # return size
        self.push(rng.choice([0, 512]))  # return offset
        self.push(len(data))
        self.push(base)
        if kind in ("CALL", "CALLCODE"):
            self.push(0 if rng.random() < 0.9 else 1)
        self.push(which)
        r = rng.random()
        if r < 0.8:
            self.push(rng.choice([30000, 100000, 500000]))
        elif r < 0.9:
            self.push(rng.choice([0, 14, 15, 59, 60, 71, 72, 199, 200, 499, 500, 600, 1000]))
        else:
            self.op("GAS")
        self.op(kind)
        self.dispose()
        self.op("RETURNDATASIZE")
        self.dispose()
        self.op("RETURNDATASIZE")
        self.op("PUSH0")
        self.push(rng.choice([0, 64]))
        self.op("RETURNDATACOPY")
        self.push(rng.choice([0, 64]))
        self.op("MLOAD")
        self.dispose()

    def s_keccak(self):
        self.expr("size")
        self.expr("off")
        self.op("KECCAK256")
        self.dispose()

    def s_log(self):
        n = self.rng.randrange(0, 5)
        for _ in range(n):
            self.expr("any")
        self.expr("size")
        self.expr("off")
        self.op("LOG%d" % n)

    def s_call(self):
        rng = self.rng
        kind = rng.choice(["CALL", "CALL", "CALL", "STATICCALL", "STATICCALL", "DELEGATECALL",
                           "DELEGATECALL", "CALLCODE"])
        if rng.random() < 0.5:  # give the callee some input
            self.expr("any")
            self.push(rng.choice([0, 0, 32]))
            self.op("MSTORE")
        self.expr("size")  # return size
        self.expr("off")  # return offset
        self.expr("size")  # argument size
        self.expr("off")  # argument offset
        if kind in ("CALL", "CALLCODE"):
            self.expr("value")
        self.expr("addr")
        self.expr("gas")
        self.op(kind)
        self.dispose()
        r = rng.random()
        if r < 0.30:
            self.op("RETURNDATASIZE")
            self.dispose()
        elif r < 0.55:
            self.op("RETURNDATASIZE")
            self.op("PUSH0")
            self.push(rng.choice([0, 32, 64]))
            self.op("RETURNDATACOPY")
        elif r < 0.55 + 0.05 * self.wild:
            self.expr("size")
            self.expr("off")
            self.expr("off")
            self.op("RETURNDATACOPY")

    # Init code that ends well or reverts (the creator keeps its gas) ...
    INITCODES = [
        b"",
        bytes.fromhex("60006000f3"),  # empty runtime
        bytes.fromhex("600060005360016000f3"),  # runtime 00
        bytes.fromhex("60fe60005360016000f3"),  # runtime fe
        bytes.fromhex("60006000fd"),  # revert
        bytes.fromhex("60aa60005260206000fd"),  # revert with data
        bytes.fromhex("600160005560006000f3"),  # sstore, empty runtime
        bytes.fromhex("33ff"),  # selfdestruct to the creator
        bytes.fromhex("3460005260206000f3"),  # runtime = callvalue word
        bytes.fromhex("6000600060006000600033 5af1 00".replace(" ", "")),  # call back the creator
        bytes.fromhex("363d3d37363df3"),  # runtime = calldata (empty for a create)
        bytes.fromhex("6160005ff3"),  # runtime of exactly 0x6000 bytes (costs 4.9M gas)
        bytes.fromhex("6133ff5f526002601ef3"),  # runtime 33ff: selfdestruct to the caller
        bytes.fromhex("6133ff5f526002601ef3"),
        bytes.fromhex("68600160015560015ff35f5260096017f3"),  # runtime: sstore, return
        bytes.fromhex("6b5f355f5260205fa060205ff35f52600c6014f3"),  # runtime: log, return
        bytes.fromhex("5f5f5f5f5f335af1505f5ff3"),  # call back the creator, empty runtime
        bytes.fromhex("7f600160005560016000f300000000000000000000000000000000000000000000"
                      "5f5260205ff3")[:32],  # cut off inside a PUSH32: stops
    ]
    # ... and init code that halts, which costs the creator 63/64 of its gas.
    INITCODES_HALTING = [
        bytes.fromhex("60ef60005360016000f3"),  # runtime starting with ef: refused
        bytes.fromhex("fe"),  # invalid
        bytes.fromhex("6160015ff3"),  # runtime of 0x6001 bytes: above the code size limit
        bytes.fromhex("5b600056"),  # loop until out of gas
        bytes.fromhex("50"),  # stack underflow
    ]

    def s_create(self):
        rng = self.rng
        two = rng.random() < 0.5
        r = rng.random()
        if r < 0.84:
            init = rng.choice(self.INITCODES_HALTING if rng.random() < 0.12 else self.INITCODES)
            if init:
                self.push_bytes(init)
                self.op("PUSH0")
                self.op("MSTORE")
            size, off = len(init), 32 - len(init)
            if two:
                self.expr("any")  # salt
            self.push(size)
            self.push(off)
        elif r < 0.93:
            # the code of another account as init code
            a = rng.choice(self.addresses)
            self.push_bytes(a)
            self.op("EXTCODESIZE")
            self.op("PUSH0")
            self.op("PUSH0")
            self.push_bytes(a)
            self.op("EXTCODECOPY")
            if two:
                self.expr("any")
            self.push_bytes(a)
            self.op("EXTCODESIZE")
            self.op("PUSH0")
        else:
            if two:
                self.expr("any")
            self.expr("size")
            self.expr("off")
        self.expr("value")
        self.op("CREATE2" if two else "CREATE")
        if rng.random() < 0.4:
            # use the new address: call it, or ask about it
            self.op("DUP1")
            if rng.random() < 0.5:
                self.op(rng.choice(["EXTCODESIZE", "EXTCODEHASH", "BALANCE"]))
                self.op("POP")
            else:
                # CALL(gas, addr, 0, 0, 0, 0, 0) with addr below the six zeros
                for _ in range(5):
                    self.op("PUSH0")
                self.op("DUP6")
                self.op("GAS")
                self.op("CALL")
                self.op("POP")
                self.op("POP")
        self.dispose()

    def s_if(self):
        rng = self.rng
        end = self.new_label()
        self.expr("any")
        if rng.random() < 0.5:
            self.op("ISZERO")
        self.push_label(end)
        self.op("JUMPI")
        self.nested += 1
        for _ in range(rng.randrange(1, 4)):
            self.statement()
        if rng.random() < 0.08:
            self.s_end()
        self.nested -= 1
        self.place(end)

    def s_loop(self):
        rng = self.rng
        top = self.new_label()
        self.push(rng.choice([1, 2, 2, 3, 3, 5, 8, 20, 300 if rng.random() < self.wild else 4]))
        self.place(top)
        self.nested += 1
        for _ in range(rng.randrange(1, 3)):
            self.statement()
        self.nested -= 1
        self.push(1)
        self.op("SWAP1")
        self.op("SUB")
        self.op("DUP1")
        self.push_label(top)
        self.op("JUMPI")
        self.op("POP")

    def s_skip_junk(self):
        """Jump over bytes that are never executed: they shape the jump
        destination analysis (a 5b inside PUSH data is not a destination)."""
        rng = self.rng
        end = self.new_label()
        self.push_label(end)
        self.op("JUMP")
        junk = bytearray()
        for _ in range(rng.randrange(1, 12)):
            junk.append(rng.choice([0x5B, 0x60, 0x61, 0x7F, 0x5B, 0x00, 0xFE, rng.randrange(256)]))
        if rng.random() < 1 - 0.3 * self.wild:
            # complete the data of a PUSH left open at the end of the junk,
            # so that the label after it is a real jump destination
            i = 0
            while i < len(junk):
                b = junk[i]
                i += 1 + (b - 0x5F if 0x60 <= b <= 0x7F else 0)
            for _ in range(i - len(junk)):
                junk.append(rng.choice([0x5B, 0x5B, 0x00, rng.randrange(256)]))
        self.raw(junk)
        self.place(end)

    def s_wild_jump(self):
        """A jump to a constant: usually not a valid destination."""
        rng = self.rng
        if rng.random() < 0.5:
            self.expr("any")
            self.push(rng.randrange(0, 400))
            self.op("JUMPI")
        else:
            self.push(rng.randrange(0, 400))
            self.op("JUMP")

    def s_noise(self):
        rng = self.rng
        for _ in range(rng.randrange(1, 4)):
            self.raw(bytes([rng.choice(PLAIN_BYTES) if rng.random() < 0.9 else rng.randrange(256)]))

    def s_stack(self):
        """DUPs and SWAPs with enough beneath them."""
        rng = self.rng
        n = rng.randrange(2, 17)
        for _ in range(n):
            self.push(self.c_any())
        for _ in range(rng.randrange(1, 5)):
            k = rng.randrange(1, n)
            self.op("SWAP%d" % k)
        if rng.random() < 0.5 and n >= 1:
            self.op("DUP%d" % rng.randrange(1, n + 1))
            self.op("POP")
        for _ in range(n):
            self.op("POP")

    def s_selfdestruct(self):
        self.expr("addr")
        self.op("SELFDESTRUCT")

    def s_end(self):
        rng = self.rng
        r = rng.random()
        if r < 0.50:
            self.expr("size")
            self.expr("off")
            self.op("RETURN")
        elif r < 0.72:
            self.expr("size")
            self.expr("off")
            self.op("REVERT")
        elif r < 0.92:
            self.op("STOP")
        elif r < 0.92 + 0.04 * self.wild:
            self.op("INVALID")
        elif r < 0.975:
            self.op("STOP")
        else:
            self.s_selfdestruct()

    STATEMENTS = [
        ("s_store", 20), ("s_compute", 16), ("s_copy", 8), ("s_keccak", 3), ("s_log", 6),
        ("s_call", 16), ("s_create", 4), ("s_if", 9), ("s_loop", 3), ("s_skip_junk", 2),
        ("s_wild_jump", 0.6), ("s_noise", 0.8), ("s_stack", 3), ("s_selfdestruct", 0.3),
        ("s_zero_size", 1.5), ("s_dead_jumpi", 0.7), ("s_precompile", 4),
    ]

    def statement(self):
        names = [n for n, _ in self.STATEMENTS]
        weights = [w * (self.wild if n in ("s_wild_jump", "s_noise") else 1)
                   for n, w in self.STATEMENTS]
        if self.nested >= 3:
            name = self.rng.choice(["s_store", "s_compute", "s_log", "s_call"])
        else:
            name = self.rng.choices(names, weights)[0]
        h, nvars = self.h, self.nvars
        getattr(self, name)()
        # s_end, s_selfdestruct, s_wild_jump and s_noise leave the tracked
        # height off: restore the invariant for what follows (the code after
        # them either does not run or is noise anyway).
        if name in ("s_wild_jump", "s_noise", "s_selfdestruct"):
            self.h, self.nvars = h, nvars
        if self.h < self.nvars:
            self.h = self.nvars

    def build(self, n_statements):
        rng = self.rng
        if rng.random() < 0.3:
            # start with the calldata in memory
            self.op("CALLDATASIZE")
            self.op("PUSH0")
            self.op("PUSH0")
            self.op("CALLDATACOPY")
        for _ in range(n_statements):
            if len(self.items) > 1500:
                break
            self.statement()
        if rng.random() < 0.9:
            self.s_end()
        return self.assemble()


def raw_program(rng, addresses):
    """Weighted random opcodes with no regard for the stack beyond an
    optional cushion of pushes at the start."""
    out = bytearray()

    def push(v):
        data = v.to_bytes(max(1, (v.bit_length() + 7) // 8), "big")
        out.append(0x5F + len(data))
        out.extend(data)

    if rng.random() < 0.75:
        for _ in range(rng.randrange(2, 17)):
            if rng.random() < 0.25:
                push(int.from_bytes(rng.choice(addresses), "big"))
            else:
                push(rng.choice(INTERESTING) if rng.random() < 0.7 else rng.randrange(0, 200))
    weights = []
    for b in PLAIN_BYTES:
        if b in TERMINATORS:
            weights.append(0.15)
        elif b in (0x56, 0x57):  # jumps
            weights.append(0.5)
        elif b in (0xF0, 0xF5):
            weights.append(0.5)
        elif 0x80 <= b <= 0x9F:  # DUP, SWAP
            weights.append(1.5)
        else:
            weights.append(1.0)
    for _ in range(rng.randrange(1, 160)):
        r = rng.random()
        if r < 0.33:
            if rng.random() < 0.2:
                push(int.from_bytes(rng.choice(addresses), "big"))
            elif rng.random() < 0.6:
                push(rng.choice(INTERESTING))
            else:
                push(rng.randrange(0, 256))
        elif r < 0.37:
            out.append(0x5B)
        elif r < 0.39:
            out.append(rng.randrange(256))
        else:
            out.append(rng.choices(PLAIN_BYTES, weights)[0])
    if rng.random() < 0.15:
        # a PUSH whose data is cut off by the end of the code
        n = rng.randrange(1, 33)
        out.append(0x5F + n)
        out.extend(rng.getrandbits(8) for _ in range(rng.randrange(0, n)))
    return bytes(out)


# ------------------------------------------------------------ intrinsic gas


def intrinsic_gas(job):
    """max(intrinsic, calldata floor) of the Osaka specification
    (transactions.py, calculate_intrinsic_cost), to place tight gas limits."""
    data = job["data"]
    zeros = data.count(0)
    tokens = zeros + 4 * (len(data) - zeros)
    cost = 21000 + 4 * tokens
    if job["to"] is None:
        cost += 32000 + 2 * ((len(data) + 31) // 32)
    cost += 2400 * len(job["access_list"]) + 1900 * sum(len(k) for _, k in job["access_list"])
    cost += 25000 * len(job["authorizations"])
    return max(cost, 21000 + 10 * tokens)


N_SECP = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141

# ------------------------------------------------------------ random cases


def _calldata(rng):
    r = rng.random()
    if r < 0.2:
        return b""
    if r < 0.5:
        return bytes(rng.getrandbits(8) for _ in range(rng.randrange(1, 100)))
    out = bytearray()
    for _ in range(rng.randrange(1, 5)):
        v = rng.choice(INTERESTING) if rng.random() < 0.7 else rng.getrandbits(256)
        out += v.to_bytes(32, "big")
    if rng.random() < 0.3:
        out = out[: rng.randrange(0, len(out) + 1)]
    return bytes(out)


def gen_random(rng):
    n_contracts = rng.choice([1, 2, 2, 3, 3, 4])
    contracts = [contract_address(i) for i in range(n_contracts)]
    pool = contracts + ([DELEGATED] if rng.random() < 0.5 else []) + [EOA]

    job = {"repeat": 1}
    chain_id = 1 if rng.random() < 0.95 else rng.choice([2, 1337, (1 << 64) - 1])
    job["chain_id"] = chain_id
    coinbase = COINBASE if rng.random() < 0.9 else rng.choice(contracts + [SENDER, EOA])
    job["coinbase"] = coinbase
    r = rng.random()
    number = 1 if r < 0.25 else rng.randrange(2, 400) if r < 0.85 else rng.randrange(400, 10**7)
    job["number"] = number
    job["timestamp"] = rng.choice([1000, 1700000000, rng.randrange(1, 1 << 40)])
    job["block_gas_limit"] = rng.choice([30_000_000, 36_000_000, 120_000_000, 120_000_000])
    r = rng.random()
    job["base_fee"] = 7 if r < 0.5 else 0 if r < 0.6 else rng.randrange(1, 2000)
    job["prev_randao"] = rng.getrandbits(256).to_bytes(32, "big")
    job["excess_blob_gas"] = 0 if rng.random() < 0.7 else rng.randrange(0, 20_000_000)
    hashes = convert.block_hashes(number)
    if rng.random() < 0.3:
        hashes = hashes[rng.randrange(0, len(hashes) + 1):]  # a shorter window
    job["block_hashes"] = hashes

    # -- transaction
    tx_type = rng.choices([0, 1, 2, 3, 4], [38, 20, 30, 6, 6])[0]
    r = rng.random()
    create = r < 0.10 and tx_type not in (3, 4)
    if create:
        to = None
    elif tx_type == 4 and r < 0.45:
        to = rng.choice([EOA, EOA, SENDER, DELEGATED])  # likely an authority of this very tx
    elif r < 0.86:
        to = contracts[0]
    elif r < 0.92 and DELEGATED in pool:
        to = DELEGATED
    else:
        to = rng.choice([EOA, NOBODY, addr(rng.choice(PLAIN_PRECOMPILES)), contracts[-1]])
    job["tx_type"] = tx_type
    job["sender"] = SENDER
    job["to"] = to

    n_blobs = 0
    blob_hashes = []
    if tx_type == 3:
        n_blobs = rng.choice([1, 1, 2, 3, 6]) if rng.random() < 0.95 else rng.choice([0, 7, 10])
        for _ in range(n_blobs):
            version = 1 if rng.random() < 0.98 else rng.choice([0, 2])
            blob_hashes.append(bytes([version]) + rng.getrandbits(248).to_bytes(31, "big"))
    job["blob_hashes"] = blob_hashes

    # -- programs
    codes = {}
    for i, a in enumerate(contracts):
        entry = i == 0
        if rng.random() < (0.04 if entry else 0.22):
            codes[a] = raw_program(rng, pool)
        else:
            if entry:
                wild = 0.02 if rng.random() < 0.90 else 1.0
            else:
                wild = 0.25 if rng.random() < 0.4 else 1.0
            p = Program(rng, pool, n_blobs, number, wild)
            codes[a] = p.build(rng.randrange(4, 40) if entry else rng.randrange(1, 16))
    if create:
        if rng.random() < 0.15:
            data = raw_program(rng, pool)
        else:
            p = Program(rng, pool, n_blobs, number, 0.02 if rng.random() < 0.8 else 1.0)
            data = p.build(rng.randrange(1, 14))
            if rng.random() < 0.3:
                data = data + bytes.fromhex("60006000f3")
    else:
        data = _calldata(rng)
    job["data"] = data

    sender_nonce = rng.choice([0, 1, 5, 1000])
    job["nonce"] = sender_nonce
    if rng.random() < 0.008:
        job["nonce"] = sender_nonce + rng.choice([-1, 1]) if sender_nonce else 1
    r = rng.random()
    job["value"] = 0 if r < 0.7 else rng.choice([1, 100, 10**9]) if r < 0.995 else 10**30

    base_fee = job["base_fee"]
    job["gas_price"] = job["max_fee_per_gas"] = job["max_priority_fee_per_gas"] = 0
    job["max_fee_per_blob_gas"] = 0
    r = rng.random()
    if tx_type in (0, 1):
        job["gas_price"] = base_fee + rng.choice([0, 1, 3, 10]) if r < 0.993 else max(0, base_fee - 1)
    else:
        if r < 0.986:
            job["max_fee_per_gas"] = base_fee + rng.choice([0, 1, 10, 1000])
            job["max_priority_fee_per_gas"] = rng.choice([0, 1, 2, job["max_fee_per_gas"]])
            if job["max_priority_fee_per_gas"] > job["max_fee_per_gas"]:
                job["max_priority_fee_per_gas"] = job["max_fee_per_gas"]
        elif r < 0.993:
            job["max_fee_per_gas"] = max(0, base_fee - 1)
        else:
            job["max_fee_per_gas"] = base_fee + 5
            job["max_priority_fee_per_gas"] = base_fee + 6
    if tx_type == 3:
        job["max_fee_per_blob_gas"] = rng.choice([1, 100, 10**6, 10**9]) if rng.random() < 0.97 else 0

    access_list = []
    if tx_type >= 1 and rng.random() < 0.5:
        for _ in range(rng.randrange(1, 4)):
            a = rng.choice(pool + [SENDER, COINBASE, NOBODY, addr(rng.choice(PLAIN_PRECOMPILES))])
            keys = [rng.randrange(0, 6).to_bytes(32, "big") for _ in range(rng.randrange(0, 4))]
            access_list.append((a, keys))
    job["access_list"] = access_list

    auths = []
    if tx_type == 4:
        n = rng.choice([1, 1, 2, 3]) if rng.random() < 0.97 else 0
        for _ in range(n):
            signer = rng.choice([EOA, EOA, SENDER, NOBODY, DELEGATED, contracts[0]])
            r = rng.random()
            auths.append({
                "chain_id": rng.choice([0, chain_id, chain_id, chain_id + 1]),
                "address": rng.choice(contracts + [EOA, addr(0), addr(4), DELEGATED]),
                "nonce": rng.choice([0, 0, 1, 2, sender_nonce, sender_nonce + 1, (1 << 64) - 1]),
                "y_parity": rng.choice([0, 1]) if r < 0.97 else 2,
                "r": rng.randrange(1, N_SECP) if r < 0.96 else rng.choice([0, N_SECP]),
                "s": rng.randrange(1, N_SECP // 2 + 1) if r < 0.96 else rng.choice([0, N_SECP // 2 + 1]),
                "signer": signer,
            })
    job["authorizations"] = auths

    # -- signature: mostly "the job vouches for the sender"
    r = rng.random()
    job["has_signature"] = 0
    job["sig_v"] = job["sig_r"] = job["sig_s"] = 0
    if r < 0.12:
        job["has_signature"] = 1
        bad = rng.random() < 0.06
        if tx_type == 0:
            job["sig_v"] = rng.choice([27, 28, 35 + 2 * chain_id, 36 + 2 * chain_id])
            if bad and rng.random() < 0.5:
                job["sig_v"] = rng.choice([0, 1, 26, 29, 34, 35 + 2 * (chain_id + 1)])
                bad = False
        else:
            job["sig_v"] = rng.choice([0, 1])
            if bad and rng.random() < 0.5:
                job["sig_v"] = rng.choice([2, 27, 28])
                bad = False
        job["sig_r"] = rng.randrange(1, N_SECP)
        job["sig_s"] = rng.randrange(1, N_SECP // 2 + 1)
        if bad:
            if rng.random() < 0.5:
                job["sig_r"] = rng.choice([0, N_SECP, U256])
            else:
                job["sig_s"] = rng.choice([0, N_SECP // 2 + 1, N_SECP])
    job["tx_chain_id"] = 0
    if tx_type != 0:
        job["tx_chain_id"] = chain_id if rng.random() < 0.992 else chain_id + 1

    # -- gas limit
    need = intrinsic_gas(job)
    r = rng.random()
    if r < 0.40:
        gas = rng.randrange(200_000, 2_000_000)
    elif r < 0.78:
        gas = rng.randrange(2_000_000, (1 << 24) + 1)
    elif r < 0.86:
        gas = need + rng.randrange(0, 200_000)
    elif r < 0.935:
        gas = need + rng.randrange(0, 80_000)
    elif r < 0.955:
        gas = need + rng.randrange(0, 3000)
    elif r < 0.965:
        gas = need + rng.randrange(3000, 30_000)
    elif r < 0.985:
        gas = need
    elif r < 0.992:
        gas = max(0, need - rng.choice([1, 1, 100, need]))
    else:
        gas = rng.choice([(1 << 24) + 1, 30_000_001, 1 << 32, 1 << 64])
    job["gas_limit"] = gas

    # -- pre-state
    accounts = []
    balance = 10**21 if rng.random() < 0.99 else rng.choice([0, 21000 * 7, 10**9])
    sender_code = b"" if rng.random() < 0.995 else b"\x00"
    accounts.append({"address": SENDER, "nonce": sender_nonce, "balance": balance,
                     "code": sender_code, "storage": []})
    for a in contracts:
        storage = []
        for k in range(rng.randrange(0, 4)):
            v = rng.choice(INTERESTING[3:]) if rng.random() < 0.7 else rng.getrandbits(256)
            if v:
                storage.append((k.to_bytes(32, "big"), v.to_bytes(32, "big")))
        accounts.append({
            "address": a,
            "nonce": rng.choice([1, 1, 1, 0, 7, (1 << 64) - 1]) if rng.random() < 0.5 else 1,
            "balance": rng.choice([0, 0, 1, 1000, 10**18]),
            "code": codes[a],
            "storage": storage,
        })
    if DELEGATED in pool:
        target = rng.choice(contracts + [EOA, addr(4), DELEGATED, NOBODY])
        accounts.append({"address": DELEGATED, "nonce": rng.choice([0, 1]),
                         "balance": rng.choice([0, 10**18]),
                         "code": b"\xef\x01\x00" + target, "storage": []})
    if rng.random() < 0.8:
        # An account with nonce 0, balance 0 and no code cannot exist on
        # mainnet (EIP-7523) and revm treats it differently from the
        # specification (see KNOWN_REVM_DEVIATIONS in fuzz.py): keep it rare.
        if rng.random() < 0.03:
            eoa_nonce, eoa_balance = 0, 0
        else:
            eoa_nonce = rng.choice([0, 0, 1, 2])
            eoa_balance = rng.choice([1, 10**18]) if eoa_nonce == 0 else rng.choice([0, 1, 10**18])
        accounts.append({"address": EOA, "nonce": eoa_nonce, "balance": eoa_balance,
                         "code": b"", "storage": []})
    if coinbase == COINBASE and rng.random() < 0.3:
        accounts.append({"address": COINBASE, "nonce": 0, "balance": rng.choice([0, 1]),
                         "code": b"", "storage": []})
    job["accounts"] = accounts
    return job


# ----------------------------------------------------------------- mutation


def instructions(code):
    """Start offsets of the instructions of `code` (linear sweep)."""
    out = []
    i = 0
    n = len(code)
    while i < n:
        out.append(i)
        b = code[i]
        i += 1 + (b - 0x5F if 0x60 <= b <= 0x7F else 0)
    return out


# opcode bytes grouped by (items popped, items pushed), for substitutions that
# keep the stack in shape
_BY_SHAPE = {}
for _name, (_b, _pops, _pushes) in OPS.items():
    if not 0x60 <= _b <= 0x7F and not 0x80 <= _b <= 0x9F:
        _BY_SHAPE.setdefault((_pops, _pushes), []).append(_b)
_SHAPE_OF = {b: shape for shape, bs in _BY_SHAPE.items() for b in bs}


def _push(v):
    if v == 0:
        return b"\x5f"
    data = v.to_bytes((v.bit_length() + 7) // 8, "big")
    return bytes([0x5F + len(data)]) + data


def _balanced_snippet(rng):
    """A few instructions that leave the stack as they found it."""
    def const():
        return _push(rng.choice(INTERESTING) if rng.random() < 0.6 else rng.randrange(0, 300))

    def small():
        return _push(rng.choice([0, 0, 1, 2, 3, 32, 64, rng.randrange(0, 200)]))

    def one(name):
        return bytes([OPS[name][0]])

    k = rng.randrange(13)
    if k == 0:
        return const() + one("POP")
    if k == 1:
        return const() + const() + one(rng.choice(BIN_OPS)) + one("POP")
    if k == 2:
        return const() + one(rng.choice(UN_OPS)) + one("POP")
    if k == 3:
        return one(rng.choice(ENV_OPS)) + one("POP")
    if k == 4:
        return small() + one(rng.choice(["SLOAD", "TLOAD", "MLOAD", "CALLDATALOAD", "BLOCKHASH",
                                         "BLOBHASH", "BALANCE", "EXTCODESIZE", "EXTCODEHASH"])) \
            + one("POP")
    if k == 5:
        return const() + small() + one(rng.choice(["SSTORE", "TSTORE", "MSTORE", "MSTORE8"]))
    if k == 6:
        return one("JUMPDEST")
    if k == 7:
        n = rng.randrange(0, 5)
        return b"".join(const() for _ in range(n)) + small() + small() + one("LOG%d" % n)
    if k == 8:
        return small() + small() + small() + one(rng.choice(["MCOPY", "CALLDATACOPY", "CODECOPY"]))
    if k == 9:
        return small() + small() + one("KECCAK256") + one("POP")
    if k == 10:
        # a call to a small address (precompiles 2..5, 9 or nothing there)
        target = rng.choice([2, 3, 4, 5, 9, 0x12, 0xFF])
        kind = rng.choice(["CALL", "STATICCALL", "DELEGATECALL", "CALLCODE"])
        args = small() + small() + small() + small()
        if kind in ("CALL", "CALLCODE"):
            args += _push(rng.choice([0, 0, 1]))
        return args + _push(target) + one("GAS") + one(kind) + one("POP")
    if k == 11:
        return one("RETURNDATASIZE") + one("PUSH0") + small() + one("RETURNDATACOPY")
    return const() + const() + const() + one(rng.choice(["ADDMOD", "MULMOD"])) + one("POP")


def _random_instruction(rng):
    r = rng.random()
    if r < 0.35:
        v = rng.choice(INTERESTING) if rng.random() < 0.7 else rng.randrange(0, 256)
        data = v.to_bytes(max(1, (v.bit_length() + 7) // 8), "big")
        return bytes([0x5F + len(data)]) + data
    if r < 0.38:
        return bytes([rng.randrange(256)])
    return bytes([rng.choice(PLAIN_BYTES)])


def mutate_code(rng, code, other_codes):
    """One mutation of a code blob. `other_codes` supplies material to
    splice in."""
    code = bytearray(code)
    kind = rng.choices(
        ["bitflip", "byteset", "opsub", "insert", "delete", "splice", "dup", "truncpush",
         "pushconst"],
        [14, 10, 22, 14, 10, 10, 5, 8, 7],
    )[0]
    ins = instructions(code)
    if not code:
        kind = "insert"
    if kind == "bitflip":
        i = rng.randrange(len(code))
        code[i] ^= 1 << rng.randrange(8)
    elif kind == "byteset":
        i = rng.randrange(len(code))
        code[i] = rng.choice([0x00, 0xFF, 0x5B, 0xFE, 0x56, 0x57, 0xF3, 0xFD, rng.randrange(256)])
    elif kind == "opsub":
        i = rng.choice(ins)
        shape = _SHAPE_OF.get(code[i])
        r = rng.random()
        if shape is not None and len(_BY_SHAPE[shape]) > 1 and r < 0.6:
            code[i] = rng.choice(_BY_SHAPE[shape])  # same stack effect
        elif 0x60 <= code[i] <= 0x7F and r < 0.6:
            # another PUSH width: the data shifts into or out of the code
            code[i] = rng.randrange(0x5F, 0x80)
        elif 0x80 <= code[i] <= 0x9F and r < 0.6:
            code[i] = rng.randrange(0x80, 0xA0)  # another DUP or SWAP
        else:
            code[i] = rng.choice(VALID_BYTES) if rng.random() < 0.9 else rng.randrange(256)
    elif kind == "insert":
        i = rng.choice(ins + [len(code)]) if code else 0
        if rng.random() < 0.65:
            new = b"".join(_balanced_snippet(rng) for _ in range(rng.randrange(1, 4)))
        else:
            new = b"".join(_random_instruction(rng) for _ in range(rng.randrange(1, 7)))
        code[i:i] = new
    elif kind == "delete":
        if rng.random() < 0.7 and len(ins) > 1:
            a = rng.randrange(len(ins))
            b = min(len(ins), a + rng.randrange(1, 9))
            start = ins[a]
            end = ins[b] if b < len(ins) else len(code)
        else:
            start = rng.randrange(len(code))
            end = min(len(code), start + rng.randrange(1, 17))
        del code[start:end]
    elif kind == "splice":
        donor = rng.choice(other_codes) if other_codes else bytes(code)
        if donor:
            a = rng.randrange(len(donor))
            chunk = donor[a:a + rng.randrange(1, 65)]
            i = rng.randrange(len(code) + 1)
            if rng.random() < 0.5:
                code[i:i] = chunk
            else:
                code[i:i + len(chunk)] = chunk
    elif kind == "dup":
        a = rng.randrange(len(code))
        chunk = code[a:a + rng.randrange(1, 33)]
        i = rng.randrange(len(code) + 1)
        code[i:i] = chunk
    elif kind == "truncpush":
        pushes = [i for i in ins if 0x60 <= code[i] <= 0x7F]
        if pushes and rng.random() < 0.7:
            i = rng.choice(pushes)
            n = code[i] - 0x5F
            del code[i + 1 + rng.randrange(0, n):]
        else:
            n = rng.randrange(1, 33)
            code.append(0x5F + n)
            code.extend(rng.getrandbits(8) for _ in range(rng.randrange(0, n)))
    elif kind == "pushconst":
        pushes = [i for i in ins if 0x60 <= code[i] <= 0x7F and i + 1 + code[i] - 0x5F <= len(code)]
        if pushes:
            i = rng.choice(pushes)
            n = code[i] - 0x5F
            v = rng.choice(INTERESTING) & ((1 << (8 * n)) - 1)
            code[i + 1:i + 1 + n] = v.to_bytes(n, "big")
        else:
            code.append(rng.choice(PLAIN_BYTES))
    return bytes(code)


def gen_mutated(rng, corpus):
    """corpus: {"plain": [job bytes], "curve": [job bytes], "extra": [job
    bytes]}: fixture jobs, fixture jobs about the curve precompiles (picked
    rarely: evm-rattle answers UNSUPPORTED to most of them), and the job
    files of bench/jobs."""
    plain, curve, extra = corpus["plain"], corpus["curve"], corpus["extra"]
    r = rng.random()
    source = curve if curve and r < 0.02 else extra if extra and r < 0.045 else plain
    job = evmfmt.decode_job(rng.choice(source))
    job["repeat"] = 1
    # the job vouches for the sender; the fuzzer is after the bytecode
    job["has_signature"] = 0
    job["sig_v"] = job["sig_r"] = job["sig_s"] = 0

    with_code = [a for a in job["accounts"] if a["code"]]
    others = [a["code"] for a in with_code]
    if rng.random() < 0.5:
        donor = evmfmt.decode_job(rng.choice(plain))
        others = others + [a["code"] for a in donor["accounts"] if a["code"]]
    target = None
    if job["to"] is not None and rng.random() < 0.75:
        for a in with_code:
            if a["address"] == job["to"]:
                target = a
    if target is None and with_code:
        target = rng.choice(with_code)
    if target is not None:
        code = target["code"]
        for _ in range(rng.choice([1, 1, 1, 1, 2, 2, 3, 5])):
            code = mutate_code(rng, code, others)
        target["code"] = code
    elif job["to"] is None:
        data = job["data"]
        for _ in range(rng.choice([1, 1, 2, 3])):
            data = mutate_code(rng, data, others)
        job["data"] = data

    r = rng.random()
    if job["to"] is None and target is not None and r < 0.3:
        job["data"] = mutate_code(rng, job["data"], others)  # init code too
    elif r < 0.15 and job["to"] is not None:
        data = bytearray(job["data"])
        k = rng.random()
        if data and k < 0.4:
            data[rng.randrange(len(data))] ^= 1 << rng.randrange(8)
        elif data and k < 0.7:
            del data[rng.randrange(len(data)):]
        else:
            data += bytes(rng.getrandbits(8) for _ in range(rng.randrange(1, 40)))
        job["data"] = bytes(data)
    need = intrinsic_gas(job)
    r = rng.random()
    if r < 0.22 and job["gas_limit"] > need:
        job["gas_limit"] = rng.randrange(need, job["gas_limit"] + 1)
    elif r < 0.27:
        job["gas_limit"] = need + rng.randrange(0, 2000)
    elif r < 0.30:
        job["gas_limit"] = min(job["gas_limit"] * 2, 1 << 24)
    if rng.random() < 0.04:
        job["value"] = rng.choice([0, 1, 1000])
    return job


# ------------------------------------------------------------------- corpus

_CURVE_PATH = re.compile(
    r"bls|kzg|point_evaluation|p256|secp256r1|eip7951|ecrecover|ecadd|ecmul|ecpairing|bn128|"
    r"bn254|zeroknowledge|eip196|eip197|eip2537|precompile",
    re.IGNORECASE,
)
MAX_CORPUS_JOB = 16384  # bytes
MAX_PER_FILE = 12


def _corpus_file(arg):
    path, fork = arg
    out = []
    seen = set()
    try:
        entries = list(convert.iter_entries(path, fork))
    except Exception:
        return path, out
    for name, i, test, entry in entries:
        if "expectException" in entry:
            continue
        if len(out) >= MAX_PER_FILE:
            break
        try:
            job = convert.build_job(test, entry, vouched=True)
        except Exception:
            continue
        if not any(a["code"] for a in job["accounts"]) and job["to"] is not None:
            continue
        if any(a["signer"] is None for a in job["authorizations"]):
            continue
        raw = evmfmt.encode_job(job)
        if len(raw) > MAX_CORPUS_JOB or raw in seen:
            continue
        seen.add(raw)
        out.append(raw)
    return path, out


def load_corpus(fixtures, extra_jobs_dir, cache_dir, jobs=4, fork="Osaka"):
    """The corpus of real jobs for the mutation generator: up to MAX_PER_FILE
    post entries that execute (no expectException) per fixture file, at most
    MAX_CORPUS_JOB bytes each, plus every job file under extra_jobs_dir.
    Cached in cache_dir, keyed by the fixture file list with sizes and mtimes.
    Returns (corpus dict, path of the cache file)."""
    import hashlib
    from multiprocessing import Pool

    files = convert.fixture_files(fixtures) if os.path.exists(fixtures) else []
    extra = []
    if extra_jobs_dir and os.path.isdir(extra_jobs_dir):
        for dp, _, fns in os.walk(extra_jobs_dir):
            extra.extend(os.path.join(dp, fn) for fn in fns if fn.endswith(".job"))
        extra.sort()
    h = hashlib.sha1()
    h.update(("corpus-v2\0%s\0%s\0%d\0%d\0" % (os.path.abspath(fixtures), fork, MAX_CORPUS_JOB,
                                               MAX_PER_FILE)).encode())
    for p in files + extra:
        st = os.stat(p)
        h.update(("%s\0%d\0%d\0" % (p, st.st_size, st.st_mtime_ns)).encode())
    cache = os.path.join(cache_dir, "fuzz-corpus-%s.pkl" % h.hexdigest()[:16])
    if os.path.exists(cache):
        try:
            with open(cache, "rb") as f:
                return pickle.load(f), cache
        except Exception:
            pass
    plain, curve, more = [], [], []
    if files:
        with Pool(jobs) as pool:
            got = dict(pool.imap_unordered(_corpus_file, [(p, fork) for p in files], chunksize=8))
        for p in files:  # deterministic order
            rel = os.path.relpath(p, fixtures)
            (curve if _CURVE_PATH.search(rel) else plain).extend(got[p])
    for p in extra:
        try:
            with open(p, "rb") as f:
                raw = f.read()
            job = evmfmt.decode_job(raw)
        except Exception:
            continue
        if len(raw) <= MAX_CORPUS_JOB * 4 and any(a["code"] for a in job["accounts"]) \
                and not any(a["signer"] is None for a in job["authorizations"]) \
                and job["has_signature"] != 2:
            more.append(raw)
    corpus = {"plain": plain, "curve": curve, "extra": more}
    os.makedirs(cache_dir, exist_ok=True)
    tmp = cache + ".tmp%d" % os.getpid()
    with open(tmp, "wb") as f:
        pickle.dump(corpus, f, protocol=4)
    os.replace(tmp, cache)
    return corpus, cache
