# evm-rattle results

Commit: a2d805f (this file is rewritten at each step; the final commit is named at the end of the run) · Rattle: 3237c1496bb7566637d2bacf51c67d8c984d4e56 · Fixtures: tests@v21.0.3 · Machine: Intel Xeon Platinum 8488C (AWS c7i.8xlarge), 16 cores / 32 threads, 61 GiB
Wall-clock used: 0.7 hours of 24 (in progress) · Level reached: reference L2, fast not reached

## Headline
- Conformance (proved fast | proved reference): fast not reached | reference 11,990/11,990 pass, 0 fail, 2,674 unsupported
- revme on the same fixtures: 14,636/14,664 (revme never executes the other 28 entries)
- Speed, fast vs revm, geometric mean over not reached workloads: not reached
- Speed, fast vs evmone advanced: not reached
- Proof: 0 open goals at L2, 0 axioms, 0 foreign functions, 0 unsafe blocks
- Planted bugs refused by the proved build: not reached

## What is proved
Level L2: `bazel build //cli:evm-rattle` (the proved O3 build of the `reference` variant) exits 0
with the contracts below in place.

| Crate | Level | Lines of code | Lines of spec | Lines of proof | Open goals |
|---|---|---:|---:|---:|---:|
| u256 | L2 | 954 | 208 | 1,081 | 0 |
| keccak | L1 | 242 | 0 | 1 | 0 |
| common | L1 | 119 | 0 | 1 | 0 |
| host | L1 | 742 | 0 | 1 | 0 |
| precompiles | L1 | 813 | 0 | 1 | 0 |
| reference | L1 | 1,553 | 0 | 40 | 0 |
| tx | L1 | 514 | 0 | 1 | 0 |
| cli | L0 | 483 | 3 | 1 | 0 |
| interp (fast) | not reached | not reached | not reached | not reached | not reached |

Lines are counted by `tools/count_lines.py`: code is the non-blank lines of `src/`, without
contract clauses; spec is the contract clauses and `specs/`; proof is `proofs/` and `lemmas/`.

- **L0**: every crate. No undefined behaviour, and no index, overflow or cast goal is open.
- **L1**: `u256`, `keccak`, `common`, `host`, `precompiles`, `reference` and `tx` are `#![total]`:
  every function returns and none panics. `cli` reads and writes, and Rattle's total code does
  no IO, so `cli` stays at L0.
- **L2**: each of these `u256` functions equals its definition over the natural numbers, modulo
  2^256, with `word x` the number of the four limbs: `add`, `sub`, `mul`, `div`, `rem`, `addmod`,
  `mulmod`, `exp`, `sdiv`, `smod`, `signextend`, `lt`, `gt`, `le`, `ge`, `slt`, `sgt`, `eq`,
  `is_zero`, `and`, `or`, `xor`, `not`, `byte`, `shl`, `shr`, `sar`, `clz`, and the helpers
  `overflowing_add`, `carrying_add`, `overflowing_sub`, `checked_add`, `checked_sub`,
  `checked_mul`, `mul_wide`, `div_rem`, `U512::rem`, `neg`, `abs`, `is_negative`, `bit_length`,
  `from_u64`, `from_bool`, `fits_u64`, `to_be_bytes`, `to_address_bytes`.
  The signed opcodes are stated over ℕ by cases on the signs (a word of 2^255 or more stands for
  itself minus 2^256), which is the definition over the integers written without them.

## What is not proved
- The reference interpreter is tested against Ethereum's fixtures, not proved against the official specification.
- L3 to L5 are not reached yet.
- L2 covers `u256` only. That an opcode of the interpreter calls the right `u256` function, with
  its operands in the right order, is tested and not proved.
- `u256` functions without an L2 contract: `from_be_bytes`, `from_be_slice`, `low_160`,
  `saturating_u64`, and Knuth's division (`knuth.rt`). Knuth's quotient is used only after a
  check that multiplies it back, so `div`, `rem`, `addmod` and `mulmod` are proved whatever it
  returns.
- At L0 nearly every goal is avoided by construction and not closed by a proof: indexes are looked
  up with `get`, sums of gas saturate, subtractions are checked. A branch that cannot be taken
  (an index this program made itself being out of range) gives the result UNSUPPORTED with the
  reason `internal-fault`, which the harness counts as a failure. No such result occurs in any
  run reported here. That such branches are unreachable is not proved.
- At L1 the interpreter loop ends because the gas that is left goes down, and the loop checks
  this at run time after each instruction (an instruction that charged nothing would end the run
  with `internal-fault`). That every instruction charges gas is not proved.
- MODEXP's long division is Knuth's algorithm without a check. Only tests cover it.
- Trusted base: as in Rattle's threat model (the compiler, the AnTT checker, the x86 model and
  the operating system's interface).

## Conformance
| Variant | Build | Pass | Fail | Unsupported | Harness error |
|---|---|---:|---:|---:|---:|
| reference | proved O3 | 11,990 | 0 | 2,674 | 0 |
| fast | not reached | not reached | not reached | not reached | not reached |

Fixtures: `fixtures/state_tests/for_osaka`, 2,192 files, 14,664 post entries.

Unsupported by reason (reference): bls12-381 1,256; p256verify 406; ecrecover 302; bn254-pairing 252;
kzg-point-evaluation 196; bn254-mul 147; bn254-add 110; sender-recovery 3; authority-recovery 2.

Failing tests: none.

The harness can fail: with `VERY_LOW` gas changed from 3 to 4 in an **unproved** build, it reports
8,609 failures (3,381 pass, 2,674 unsupported, 0 harness errors).

Differential check: not reached.

## Speed
not reached

## Build
not reached

## Decisions and deviations
See NOTES.md. This section is completed at the end of the run.
