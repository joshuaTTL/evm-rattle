"""A tiny EVM assembler for the hand-written benchmark loops.

Source is text, one or more instructions per line:

    ; comment to the end of the line
    name:            defines a label at the current offset AND emits a JUMPDEST there
    ADD              any mnemonic of the table below
    PUSH 0x2a        smallest PUSH that holds the value (PUSH0 for zero)
    PUSH32 5         explicit width (PUSH1 .. PUSH32), value left-padded with zeros
    PUSH @name       PUSH2 with the code offset of the label `name`

Numbers are decimal or 0x-hex. `assemble(text)` returns the bytecode; `disassemble`
is its inverse for checking (it prints PUSH immediates in hex).
"""

OPCODES = {
    "STOP": 0x00, "ADD": 0x01, "MUL": 0x02, "SUB": 0x03, "DIV": 0x04, "SDIV": 0x05,
    "MOD": 0x06, "SMOD": 0x07, "ADDMOD": 0x08, "MULMOD": 0x09, "EXP": 0x0A,
    "SIGNEXTEND": 0x0B,
    "LT": 0x10, "GT": 0x11, "SLT": 0x12, "SGT": 0x13, "EQ": 0x14, "ISZERO": 0x15,
    "AND": 0x16, "OR": 0x17, "XOR": 0x18, "NOT": 0x19, "BYTE": 0x1A, "SHL": 0x1B,
    "SHR": 0x1C, "SAR": 0x1D, "CLZ": 0x1E,
    "KECCAK256": 0x20,
    "ADDRESS": 0x30, "BALANCE": 0x31, "ORIGIN": 0x32, "CALLER": 0x33, "CALLVALUE": 0x34,
    "CALLDATALOAD": 0x35, "CALLDATASIZE": 0x36, "CALLDATACOPY": 0x37, "CODESIZE": 0x38,
    "CODECOPY": 0x39, "GASPRICE": 0x3A, "RETURNDATASIZE": 0x3D, "RETURNDATACOPY": 0x3E,
    "POP": 0x50, "MLOAD": 0x51, "MSTORE": 0x52, "MSTORE8": 0x53, "SLOAD": 0x54,
    "SSTORE": 0x55, "JUMP": 0x56, "JUMPI": 0x57, "PC": 0x58, "MSIZE": 0x59, "GAS": 0x5A,
    "JUMPDEST": 0x5B, "TLOAD": 0x5C, "TSTORE": 0x5D, "MCOPY": 0x5E, "PUSH0": 0x5F,
    "RETURN": 0xF3, "REVERT": 0xFD, "INVALID": 0xFE,
}
for _n in range(1, 33):
    OPCODES["PUSH%d" % _n] = 0x5F + _n
for _n in range(1, 17):
    OPCODES["DUP%d" % _n] = 0x7F + _n
    OPCODES["SWAP%d" % _n] = 0x8F + _n

MNEMONICS = {v: k for k, v in OPCODES.items()}


class AsmError(Exception):
    pass


def _number(tok):
    try:
        return int(tok, 0)
    except ValueError:
        raise AsmError("not a number: %r" % tok)


def _tokens(text):
    """Yield (line_number, token) with comments removed."""
    for lineno, line in enumerate(text.splitlines(), 1):
        line = line.split(";", 1)[0]
        for tok in line.split():
            yield lineno, tok


def assemble(text):
    """Assemble `text` and return the bytecode (bytes)."""
    # Pass 1: build a list of items with known sizes; label references are PUSH2.
    items = []   # ("op", byte) | ("push", width, value) | ("ref", name, lineno)
    labels = {}
    offset = 0
    toks = list(_tokens(text))
    i = 0
    while i < len(toks):
        lineno, tok = toks[i]
        i += 1
        if tok.endswith(":"):
            name = tok[:-1]
            if not name or name in labels:
                raise AsmError("line %d: bad or repeated label %r" % (lineno, name))
            labels[name] = offset
            items.append(("op", OPCODES["JUMPDEST"]))
            offset += 1
            continue
        up = tok.upper()
        if up == "PUSH" or (up.startswith("PUSH") and up != "PUSH0"):
            if i >= len(toks):
                raise AsmError("line %d: %s needs an operand" % (lineno, tok))
            _, operand = toks[i]
            i += 1
            if up == "PUSH" and operand.startswith("@"):
                items.append(("ref", operand[1:], lineno))
                offset += 3
                continue
            value = _number(operand)
            if value < 0 or value >= 1 << 256:
                raise AsmError("line %d: value out of range" % lineno)
            if up == "PUSH":
                if value == 0:
                    items.append(("op", OPCODES["PUSH0"]))
                    offset += 1
                    continue
                width = (value.bit_length() + 7) // 8
            else:
                if up not in OPCODES:
                    raise AsmError("line %d: unknown instruction %r" % (lineno, tok))
                width = OPCODES[up] - 0x5F
                if value >= 1 << (8 * width):
                    raise AsmError("line %d: value does not fit %s" % (lineno, up))
            items.append(("push", width, value))
            offset += 1 + width
            continue
        if up not in OPCODES:
            raise AsmError("line %d: unknown instruction %r" % (lineno, tok))
        items.append(("op", OPCODES[up]))
        offset += 1
    # Pass 2: emit.
    out = bytearray()
    for it in items:
        if it[0] == "op":
            out.append(it[1])
        elif it[0] == "push":
            out.append(0x5F + it[1])
            out += it[2].to_bytes(it[1], "big")
        else:
            name, lineno = it[1], it[2]
            if name not in labels:
                raise AsmError("line %d: unknown label %r" % (lineno, name))
            if labels[name] > 0xFFFF:
                raise AsmError("label %r beyond 64 KiB" % name)
            out.append(0x61)
            out += labels[name].to_bytes(2, "big")
    return bytes(out)


def disassemble(code):
    """Return a list of (offset, text) for `code`."""
    out = []
    i = 0
    while i < len(code):
        op = code[i]
        name = MNEMONICS.get(op, "UNKNOWN_%02x" % op)
        if 0x60 <= op <= 0x7F:
            width = op - 0x5F
            imm = code[i + 1:i + 1 + width]
            out.append((i, "%s 0x%s" % (name, imm.hex())))
            i += 1 + width
        else:
            out.append((i, name))
            i += 1
    return out


if __name__ == "__main__":
    import sys
    data = bytes.fromhex(sys.stdin.read().strip().removeprefix("0x"))
    for off, text in disassemble(data):
        print("%5d  %s" % (off, text))
