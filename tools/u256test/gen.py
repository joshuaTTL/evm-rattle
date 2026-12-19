#!/usr/bin/env python3
"""Writes test vectors for the u256 crate: `op a b c expected...` in hex, one per line.
The expected values come from Python's integers."""
import random
import sys

M = 1 << 256
rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
count = int(sys.argv[1]) if len(sys.argv) > 1 else 2000

SPECIAL = [0, 1, 2, 3, 255, 256, 2**64 - 1, 2**64, 2**64 + 1, 2**128 - 1, 2**128, 2**192, 2**255 - 1, 2**255, 2**255 + 1, M - 2, M - 1]


def word():
    kind = rng.randrange(8)
    if kind == 0:
        return rng.choice(SPECIAL)
    if kind == 1:
        return rng.randrange(0, 300)
    if kind == 2:
        return (1 << rng.randrange(0, 256)) + rng.choice([-1, 0, 1]) & (M - 1)
    if kind == 3:
        return M - rng.randrange(1, 1 << rng.randrange(1, 200))
    bits = rng.randrange(1, 257)
    x = rng.getrandbits(bits)
    if kind == 4:  # limbs of all ones or zeros
        x = 0
        for i in range(4):
            x |= rng.choice([0, 2**64 - 1, rng.getrandbits(64)]) << (64 * i)
    return x


def signed(x):
    return x - M if x >> 255 else x


def tdiv(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def out(op, args, results):
    print(op, " ".join("%x" % a for a in args), "=", " ".join("%x" % r for r in results))


for _ in range(count):
    a, b, c = word(), word(), word()
    if rng.randrange(4) == 0:
        b = a + rng.choice([-1, 0, 1]) & (M - 1)
    out("add", [a, b], [(a + b) % M])
    out("sub", [a, b], [(a - b) % M])
    out("mul", [a, b], [(a * b) % M])
    out("mulwide", [a, b], [(a * b) % M, (a * b) >> 256])
    out("div", [a, b], [a // b if b else 0])
    out("rem", [a, b], [a % b if b else 0])
    if b:
        out("longdiv", [a, b], [a // b, a % b])
        n = a | (c << 256)
        out("longrem", [a, c, b], [n % b])
    sa, sb = signed(a), signed(b)
    out("sdiv", [a, b], [tdiv(sa, sb) % M if b else 0])
    out("smod", [a, b], [(sa - sb * tdiv(sa, sb)) % M if b else 0])
    out("addmod", [a, b, c], [(a + b) % c if c else 0])
    out("mulmod", [a, b, c], [(a * b) % c if c else 0])
    e = b if rng.randrange(3) else rng.randrange(0, 70)
    out("exp", [a, e], [pow(a, e, M)])
    k = rng.choice([b, rng.randrange(0, 40)])
    if k < 31:
        bits = 8 * (k + 1)
        low = a % (1 << bits)
        ext = low | (M - (1 << bits)) if low >> (bits - 1) else low
    else:
        ext = a
    out("signextend", [k, a], [ext])
    out("lt", [a, b], [int(a < b)])
    out("gt", [a, b], [int(a > b)])
    out("slt", [a, b], [int(sa < sb)])
    out("sgt", [a, b], [int(sa > sb)])
    out("eq", [a, b], [int(a == b)])
    out("iszero", [a], [int(a == 0)])
    out("and", [a, b], [a & b])
    out("or", [a, b], [a | b])
    out("xor", [a, b], [a ^ b])
    out("not", [a], [M - 1 - a])
    i = rng.choice([b, rng.randrange(0, 40)])
    out("byte", [i, a], [(a >> (8 * (31 - i))) & 0xFF if i < 32 else 0])
    s = rng.choice([b, rng.randrange(0, 300)])
    out("shl", [s, a], [(a << s) % M if s < 256 else 0])
    out("shr", [s, a], [a >> s if s < 256 else 0])
    out("sar", [s, a], [(sa >> min(s, 300)) % M])
    out("clz", [a], [256 - a.bit_length()])
    out("bitlen", [a], [a.bit_length()])
