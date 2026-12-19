# evm-rattle results

Commit: ad147c5 (this file is rewritten at each step; the final commit is named at the end of the run) · Rattle: 3237c1496bb7566637d2bacf51c67d8c984d4e56 · Fixtures: tests@v21.0.3 · Machine: Intel Xeon Platinum 8488C (AWS c7i.8xlarge), 16 cores / 32 threads, 61 GiB
Wall-clock used: 1.7 hours of 24 (in progress) · Level reached: reference L2 (L5's contracts are proved too; L3 in progress), fast not reached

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
| u256 | L2 | 895 | 341 | 1,641 | 0 |
| keccak | L1, and L5's contract | 218 | 163 | 408 | 0 |
| common | L1 | 119 | 0 | 1 | 0 |
| host | L1 | 742 | 0 | 1 | 0 |
| precompiles | L1, and L5's contract for SHA-256 | 807 | 187 | 449 | 0 |
| reference | L1, and part of L3 (see below) | 1,552 | 706 | 813 | 0 |
| tx | L1 | 514 | 0 | 1 | 0 |
| cli | L0 | 480 | 3 | 1 | 0 |
| interp (fast) | not reached | not reached | not reached | not reached | not reached |

Lines are counted by `tools/count_lines.py`: code is the non-blank lines of `src/`, without
contract clauses and the brace that follows them; spec is the contract clauses and `specs/`; proof is `proofs/` and `lemmas/`.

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
  `from_u64`, `from_bool`, `fits_u64`, `to_be_bytes`, `to_address_bytes`, `from_be_bytes`,
  `from_be_slice`, `low_160`.
  The signed opcodes are stated over ℕ by cases on the signs (a word of 2^255 or more stands for
  itself minus 2^256), which is the definition over the integers written without them.

- **L5's contracts** (proved, but the level is not claimed while L3 and L4 are open):
  `keccak::keccak256` equals a plain specification of Keccak-256 (FIPS 202, with Ethereum's
  0x01 .. 0x80 padding) and `precompiles::sha256::sha256` equals one of SHA-256 (FIPS 180-4), for
  every input. Each specification is itself tested: the checker evaluates it on known messages
  (`keccak/specs/Tests.antt`, `precompiles/specs/Sha256Tests.antt`) and gets the digests that
  pycryptodome and hashlib give.
- **Toward L3** (not a level yet): in `reference`, each frame primitive (`charge`, `pop`, `push`,
  `peek`, `poke`, `advance`, memory cost, growth, read and write, the valid jump destinations)
  and each instruction that does not ask the host equals a function of the frame's value (and,
  where it reads them, of the message and the block): the next frame, or the reason the
  instruction stopped. That is 0x00 to 0x1e, the frame-local part of 0x30 to 0x4a, POP, MLOAD,
  MSTORE, MSTORE8, JUMP, JUMPI, PC, MSIZE, GAS, JUMPDEST, MCOPY, PUSH0 to PUSH32, DUP, SWAP,
  RETURN and REVERT, with the pushed word given by the operation's definition over ℕ.
  KECCAK256, the dispatcher `step` and the loop are in progress. The instructions that ask the
  host have no contract.

## What is not proved
- The reference interpreter is tested against Ethereum's fixtures, not proved against the official specification.
- L3 to L5 are not reached yet. L3 is in progress: see above for what is proved of it.
- L2 covers `u256` only. That an opcode of the interpreter calls the right `u256` function, with
  its operands in the right order, is tested and not proved.
- `u256` functions without an L2 contract: `saturating_u64`, `new`, and Knuth's division
  (`knuth.rt`). Knuth's quotient is used only after a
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
| reference | L1, and part of L3 (see below) | 1,552 | 706 | 813 | 0 |
| fast | not reached | not reached | not reached | not reached | not reached |

Fixtures: `fixtures/state_tests/for_osaka`, 2,192 files, 14,664 post entries.

Unsupported by reason (reference): bls12-381 1,256; p256verify 406; ecrecover 302; bn254-pairing 252;
kzg-point-evaluation 196; bn254-mul 147; bn254-add 110; sender-recovery 3; authority-recovery 2.

Failing tests: none.

The harness can fail: with `VERY_LOW` gas changed from 3 to 4 in an **unproved** build, it reports
8,609 failures (3,381 pass, 2,674 unsupported, 0 harness errors).

Differential check against revm (status, gas used, return data), proved reference binary
(sha256 `00a0b135e560639f…`, the build before the hash contracts), seed 20261219: 100,000 cases (50,000 random, 50,000 mutated),
98,764 match, 0 mismatch, 112 known revm deviation (`empty-account-left-alone`, see NOTES.md),
1,124 unsupported, 0 error. The fast variant: not reached.

## Speed
Final timings: not reached.

Early timings, **not headline numbers**: the proved O3 `reference` binary (sha256
`00a0b135e560639f…`), taken while proof builds were running on the machine. Median of at least
10 runs, one pinned core, execution only. Full table with minimum and spread:
`bench/results/early-reference-l2/table.md`.

| Workload | Gas | reference (ms) | revm (ms) | evmone baseline (ms) | evmone advanced (ms) | reference / revm |
|---|---:|---:|---:|---:|---:|---:|
| snailtracer_pixel | 16,624,385 | 31.429 | 11.409 | 5.424 | 9.215 | 2.75 |
| erc20_transfer | 34,217 | 0.00789 | 0.00415 | 0.00455 | 0.00868 | 1.90 |
| erc20_mint_loop | 9,819,038 | 6.088 | 3.949 | 5.477 | 6.315 | 1.54 |
| loop_arith | 9,997,825 | 14.471 | 8.727 | 4.768 | 6.308 | 1.66 |
| loop_divmod | 9,997,994 | 61.490 | 29.565 | 17.450 | 18.820 | 2.08 |
| loop_exp | 9,996,627 | 12.986 | 13.051 | 14.216 | 15.393 | 0.99 |
| loop_keccak32 | 9,997,019 | 88.715 | 133.4 | 51.360 | 51.477 | 0.67 |
| loop_keccak1k | 9,995,130 | 124.8 | 219.9 | 79.982 | 80.019 | 0.57 |
| loop_memory | 9,997,843 | 40.903 | 7.128 | 4.460 | 5.722 | 5.74 |
| loop_jumpi | 10,001,947 | 19.968 | 7.117 | 3.558 | 6.595 | 2.81 |
| storage_warm | 10,002,998 | 3.497 | 4.210 | 4.392 | 4.783 | 0.83 |

Geometric mean of reference / revm over these 11 workloads: 1.57 (early, machine not quiet).

## Build
not reached

## Decisions and deviations
See NOTES.md. This section is completed at the end of the run.
