#!/usr/bin/env python3
"""Writes interp/fast/proofs/FastNumbers.antt: the numbers that the bytes of a PUSH spell."""
import sys
out = sys.argv[1]
W = 2 ** 64
head = '''-- Facts about the numbers that bytes spell, for the arms of the fast loop of `src/local.rt` that
-- read the data of a PUSH or a word of the memory. They cite no goal. The 32 facts `mask_N` and
-- their summary `masked` are written by a script: one for each number of bytes of a PUSH.
from Prim.Native.Nat use suc, zero
from RattleGenerated.Prelude use
    Bool, Err, List, None, Ok, Option, Result, Some, [], cond, drop, eqb, false,
    inl, inr, leb, length, ltb, max, min, not, refl, take, true, ℕ, ⊤, ◌%◌, ◌&&◌, ◌*◌, ◌++◌,
    ◌+◌, ◌-◌, ◌/◌, ◌<◌, ◌>◌, ◌^◌, ◌||◌, ◌↔◌, ◌∷◌, ◌≡◌, ◌≢◌, ◌≤◌, ◌≥◌, ◌⊎◌
from native.List use
    drop-drop, drop-take, elements, get_elem?, get_or, lengths, replicate, set, take-add, take-take
from native.Nat use mod-eq_of_lt, mul-add-mod_self_right, add-mul, mul_assoc, pow-add, pow-le-pow_right
from std.List use append-nil, append_assoc
from std.Path use ap, subst, sym, ◌∙◌
from Rattle.core.specs.Numbers.Bits use big_endian, of_big_endian
from Rattle.engine.crate.proofs.FlowLists use number_small
from Rattle.u256.types use U256
from Rattle.u256.specs.OfWord use of_word
from Rattle.u256.specs.Words use M, W, value, word
from Rattle.u256.specs.Lemmas.Limbs use of_word_is

-- ---- Words

-- The word of a number is the word of what the number leaves modulo 2^256.
pub of_word_mod : (n : ℕ) → of_word (n % M) ≡ of_word n
of_word_mod n =
  let e0 : n % M % 18446744073709551616 ≡ n % 18446744073709551616 = omega in
  let e1 : n % M / 18446744073709551616 % 18446744073709551616 ≡ n / 18446744073709551616 % 18446744073709551616 = omega in
  let e2 : n % M / 340282366920938463463374607431768211456 % 18446744073709551616
      ≡ n / 340282366920938463463374607431768211456 % 18446744073709551616 = omega in
  let e3 : n % M / 6277101735386680763835789423207666416102355444464034512896 % 18446744073709551616
      ≡ n / 6277101735386680763835789423207666416102355444464034512896 % 18446744073709551616 = omega in
  grind only (e0, e1, e2, e3)

-- ---- Lists of bytes

-- Each item of the list is a byte.
abbrev pub Bytes : List ℕ → Type 0
Bytes bytes = (index item : ℕ) → get_elem? bytes index ≡ Some item → item < 2 ^ 8

-- The back of a list of bytes is a list of bytes.
pub bytes_back : (front back : List ℕ) → Bytes (front ++ back) → Bytes back
bytes_back [] back each = each
bytes_back (byte ∷ front) back each = bytes_back front back (λ index item is. each (suc index) item is)

-- The number of two lists of bytes, one after the other.
pub number_append : (front back : List ℕ)
  → of_big_endian (front ++ back) ≡ of_big_endian front * 256 ^ length back + of_big_endian back
number_append [] back = grind
number_append (byte ∷ front) back =
  let rest = number_append front back in
  let many : length (front ++ back) ≡ length front + length back = grind (lengths) in
  let power : 256 ^ (length front + length back) ≡ 256 ^ length front * 256 ^ length back =
    pow-add 256 (length front) (length back) in
  let split : (byte * 256 ^ length front + of_big_endian front) * 256 ^ length back
      ≡ byte * 256 ^ length front * 256 ^ length back + of_big_endian front * 256 ^ length back =
    add-mul (byte * 256 ^ length front) (of_big_endian front) (256 ^ length back) in
  let assoc : byte * 256 ^ length front * 256 ^ length back ≡ byte * (256 ^ length front * 256 ^ length back) =
    mul_assoc byte (256 ^ length front) (256 ^ length back) in
  grind only (rest, many, power, split, assoc)

-- The number of the back of a list of bytes is what the number of the list leaves modulo 256 to
-- the power of the length of the back.
pub number_tail : (front back : List ℕ) → Bytes (front ++ back)
  → of_big_endian (front ++ back) % 256 ^ length back ≡ of_big_endian back
number_tail front back each =
  let whole = number_append front back in
  let cut = mul-add-mod_self_right (of_big_endian front) (256 ^ length back) (of_big_endian back) in
  let small = number_small back (bytes_back front back each) in
  let same : of_big_endian back % 256 ^ length back ≡ of_big_endian back = mod-eq_of_lt small in
  ap (λ n. n % 256 ^ length back) whole ∙ cut ∙ same

-- ---- The limbs of a word with the bytes before its last `count` masked off

'''
body = []
for c in range(1, 33):
    masks = [2 ** (8 * min(max(c - 8 * i, 0), 8)) for i in range(4)]
    body.append(
        f"pub mask_{c} : (w0 w1 w2 w3 : ℕ) → w0 < W → w1 < W → w2 < W → w3 < W\n"
        f"  → value (w0 % {masks[0]}) (w1 % {masks[1]}) (w2 % {masks[2]}) (w3 % {masks[3]})\n"
        f"    ≡ value w0 w1 w2 w3 % {256 ** c}\n"
        f"mask_{c} w0 w1 w2 w3 h0 h1 h2 h3 = omega\n")
def numeral(c, last='zero'):
    return '(' + 'suc (' * (c - 1) + 'suc ' + last + ')' * (c - 1) + ')' if c else last
body.append(
    "-- The same for any count from 1 to 32, as the code of `immediate` computes the masks.\n"
    "pub masked : (count w0 w1 w2 w3 : ℕ) → 1 ≤ count → count ≤ 32 → w0 < W → w1 < W → w2 < W → w3 < W\n"
    "  → value (w0 % 2 ^ (8 * min count 8)) (w1 % 2 ^ (8 * min (count - 8) 8))\n"
    "      (w2 % 2 ^ (8 * min (count - 16) 8)) (w3 % 2 ^ (8 * min (count - 24) 8))\n"
    "    ≡ value w0 w1 w2 w3 % 256 ^ count\n"
    "masked zero w0 w1 w2 w3 low high h0 h1 h2 h3 = absurd (omega only low)\n"
    + ''.join(f"masked {numeral(c)} w0 w1 w2 w3 low high h0 h1 h2 h3 = mask_{c} w0 w1 w2 w3 h0 h1 h2 h3\n" for c in range(1, 33))
    + f"masked {numeral(33, 'more')} w0 w1 w2 w3 low high h0 h1 h2 h3 = absurd (omega only high)\n")
tail = '''
-- ---- The data of a PUSH

-- What `immediate` computes from the 32 bytes of the code that end at `end`: the word of the
-- number of the last `count` of them.
pub immediate_is : (code : List ℕ) (end count from : ℕ) (part chunk : List ℕ) (w r : U256)
  → Bytes chunk → 1 ≤ count → count ≤ 32 → 32 ≤ end → end ≤ length code
  → from ≡ end - 32 → part ≡ drop from (take end code) → chunk ≡ take 32 part
  → word w ≡ of_big_endian chunk
  → w.w0 < W → w.w1 < W → w.w2 < W → w.w3 < W
  → r.w0 < W → r.w1 < W → r.w2 < W → r.w3 < W
  → r.w0 ≡ w.w0 % 2 ^ (8 * min count 8) → r.w1 ≡ w.w1 % 2 ^ (8 * min (count - 8) 8)
  → r.w2 ≡ w.w2 % 2 ^ (8 * min (count - 16) 8) → r.w3 ≡ w.w3 % 2 ^ (8 * min (count - 24) 8)
  → r ≡ of_word (of_big_endian (take count (drop (end - count) code)) % M)
immediate_is code end count from part chunk w r each low high far inside starts parts cuts number
    h0 h1 h2 h3 r0 r1 r2 r3 m0 m1 m2 m3 =
  let whole = drop (end - 32) code in
  let front = take (32 - count) whole in
  let back = take count (drop (end - count) code) in
  let e1 : drop (end - 32) (take end code) ≡ take (end - (end - 32)) whole = drop-take (end - 32) end code in
  let n1 : end - (end - 32) ≡ 32 = omega only far in
  let e2 : take (32 - count + count) whole ≡ front ++ take count (drop (32 - count) whole) =
    take-add (32 - count) count whole in
  let n2 : 32 - count + count ≡ 32 = omega only high in
  let e3 : drop (32 - count) whole ≡ drop (end - 32 + (32 - count)) code = drop-drop (32 - count) (end - 32) code in
  let n3 : end - 32 + (32 - count) ≡ end - count = omega only (far, high) in
  let e4 : take 32 (take 32 whole) ≡ take (min 32 32) whole = take-take 32 32 whole in
  let split : chunk ≡ front ++ back = grind only (e1, n1, e2, n2, e3, n3, e4, starts, parts, cuts) in
  let many : length back ≡ count = grind (lengths, inside, far, high) in
  let each' : Bytes (front ++ back) = subst Bytes split each in
  let cut = number_tail front back each' in
  let small = number_small back (bytes_back front back each') in
  let positive : 0 < 256 = omega in
  let le : 256 ^ count ≤ 256 ^ 32 = pow-le-pow_right positive high in
  let top : 256 ^ 32 ≡ M = refl in
  let below : of_big_endian back < M = grind only (small, many, le, top) in
  let fits : of_big_endian back % M ≡ of_big_endian back = mod-eq_of_lt below in
  let mask = masked count w.w0 w.w1 w.w2 w.w3 low high h0 h1 h2 h3 in
  let value : word r ≡ of_big_endian back % M = grind only (mask, m0, m1, m2, m3, number, split, cut, many, fits) in
  of_word_is r (of_big_endian back % M) r0 r1 r2 r3 value

-- What `early` computes from the `count` bytes of the code that end at `end`.
pub early_is : (code : List ℕ) (end count : ℕ) (bytes : List ℕ) (r : U256)
  → count ≤ end → end ≤ length code → bytes ≡ drop (end - count) (take end code)
  → r.w0 < W → r.w1 < W → r.w2 < W → r.w3 < W
  → word r ≡ of_big_endian bytes % M
  → r ≡ of_word (of_big_endian (take count (drop (end - count) code)) % M)
early_is code end count bytes r low inside parts r0 r1 r2 r3 number =
  let e1 : drop (end - count) (take end code) ≡ take (end - (end - count)) (drop (end - count) code) =
    drop-take (end - count) end code in
  let n1 : end - (end - count) ≡ count = omega only low in
  let value : word r ≡ of_big_endian (take count (drop (end - count) code)) % M =
    grind only (e1, n1, parts, number) in
  of_word_is r (of_big_endian (take count (drop (end - count) code)) % M) r0 r1 r2 r3 value
'''
open(out, 'w').write(head + '\n'.join(body) + tail)
