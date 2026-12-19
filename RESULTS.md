# evm-rattle results

Commit: 80aa444 (this file is rewritten at each step; the final commit is named at the end of the run) · Rattle: 3237c1496bb7566637d2bacf51c67d8c984d4e56 · Fixtures: tests@v21.0.3 · Machine: Intel Xeon Platinum 8488C (AWS c7i.8xlarge), 16 cores / 32 threads, 61 GiB
Wall-clock used: 3.0 hours of 24 (in progress) · Level reached: reference L2, fast L2 (L3 in progress; L5's contracts are proved too)

## Headline
- Conformance (proved fast | proved reference): fast 11,990/11,990 pass, 0 fail, 2,674 unsupported | reference 11,990/11,990 pass, 0 fail, 2,674 unsupported
- revme on the same fixtures: 14,636/14,664 (revme never executes the other 28 entries)
- Speed, fast vs revm, geometric mean over not reached workloads: not reached (final timings not taken yet; an early figure is under Speed)
- Speed, fast vs evmone advanced: not reached
- Proof: 0 open goals at L2, 0 axioms, 0 foreign functions, 0 unsafe blocks
- Planted bugs refused by the proved build: not reached

## What is proved
Level L2, both variants: `bazel build //cli:evm-rattle` (the proved O3 build of the `reference`
variant) and `bazel build //cli:evm-rattle --define=variant=fast` each exit 0 with the contracts
below in place.

| Crate | Level | Lines of code | Lines of spec | Lines of proof | Open goals |
|---|---|---:|---:|---:|---:|
| u256 | L2 | 878 | 341 | 1,641 | 0 |
| keccak | L1, and L5's contract | 218 | 163 | 408 | 0 |
| common | L1 | 119 | 0 | 1 | 0 |
| host | L1, and every function equals a specification function (toward L4) | 742 | 671 | 1,625 | 0 |
| precompiles | L1, L5's contract for SHA-256, and the gas of all five (toward L4) | 878 | 356 | 592 | 0 |
| reference | L1, and its half of L3 (see below) | 1,751 | 1,251 | 1,845 | 0 |
| tx | L1, and the gas and fee rules (toward L4) | 596 | 234 | 235 | 0 |
| cli | L0 | 480 | 3 | 1 | 0 |
| interp (fast), its own lines only | L1; no contract on its loop yet | 1,376 | 0 | 8 | 0 |

Lines are counted by `tools/count_lines.py`: code is the non-blank lines of `src/`, without
contract clauses and the brace that follows them; spec is the contract clauses and `specs/`; proof is `proofs/` and `lemmas/`.
The fast variant (`interp`) is the reference's text with one file of its own, `src/local.rt`;
its other files are copies (`tools/sync_interp.sh --check` exits 0 when they are the same), and
its row counts only the lines that the reference's file of the same name does not have.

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
- **Toward L3** (not a level yet: the fast variant's loop is not proved): in `reference`, each
  frame primitive and each instruction that does not ask the host equals a function of the
  frame's value (and, where it reads them, of the message and the block): the next frame, or the
  reason the instruction stopped. On top of them, `local::run`, the loop that runs a frame up
  to its next host instruction, equals `specs.run_frame`: the frame it leaves (stack, memory,
  program counter, gas, output) and whether it finished, reverted, failed, or stopped at a
  host instruction and which. The fast variant's `local::run` has no contract yet; when it has
  the same two clauses, L3 is reached.
- **Toward L4** (not a level): contracts that say a function equals a specification function of
  its inputs, proved in both variants' builds.
  - `host`: every function. The host left is a function of the host before (`host/specs/`),
    for reads, writes, warming, the journal, `checkpoint` and `revert`.
  - `reference` (and the same text in `interp`): the gas rule of calls (the 63/64 rule and the
    stipend); the rules of SSTORE (gas and refunds), LOG, SELFDESTRUCT, CREATE and CREATE2, the
    calls' extra cost, the code-deposit rule, and the CREATE and CREATE2 address formulas
    (`reference/specs/Rules.antt`); SLOAD, TLOAD, TSTORE, SELFBALANCE and the account-access
    cost as functions of the frame and the host (`reference/specs/World.antt`).
  - `precompiles`: the gas left and the halt condition of each of the five; the whole result of
    SHA-256 and identity.
  - `tx`: intrinsic gas, the floor, the refund rule, the blob gas price, the effective gas
    price and the fees that `check` and `prepare` compute.
  Not yet: SSTORE, LOG, BALANCE, EXTCODE*, SELFDESTRUCT, the calls and creates as whole
  instructions, the outer loop, the processing of a message, the outputs of RIPEMD-160, BLAKE2 F
  and MODEXP, and `tx::run`.

## What is not proved
- The reference interpreter is tested against Ethereum's fixtures, not proved against the official specification.
- L3 to L5 are not reached yet. L3 and L4 are in progress: see above for what is proved of each.
- L2 covers `u256`. That an opcode calls the right `u256` function, with its operands in the
  right order, is proved for the reference's instructions (their contracts name the function of
  words that each computes), and for the fast variant's instructions that go through the shared
  code; for the instructions that the fast loop does in place it is tested and not yet proved.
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
  with `internal-fault`). For the instructions inside a frame it is proved that the check never
  fires (reference variant); for the instructions that ask the host it is not.
- MODEXP's long division is Knuth's algorithm without a check. Only tests cover it.
- Trusted base: as in Rattle's threat model (the compiler, the AnTT checker, the x86 model and
  the operating system's interface).

## Conformance
| Variant | Build | Pass | Fail | Unsupported | Harness error |
|---|---|---:|---:|---:|---:|
| reference | proved O3 | 11,990 | 0 | 2,674 | 0 |
| fast | proved O3 | 11,990 | 0 | 2,674 | 0 |

Fixtures: `fixtures/state_tests/for_osaka`, 2,192 files, 14,664 post entries.

Unsupported by reason (both variants): bls12-381 1,256; p256verify 406; ecrecover 302; bn254-pairing 252;
kzg-point-evaluation 196; bn254-mul 147; bn254-add 110; sender-recovery 3; authority-recovery 2.

Failing tests: none.

The harness can fail: with `VERY_LOW` gas changed from 3 to 4 in an **unproved** build, it reports
8,609 failures (3,381 pass, 2,674 unsupported, 0 harness errors).

Differential check against revm (status, gas used, return data), proved reference binary
(sha256 `00a0b135e560639f…`, the build before the hash contracts), seed 20261219: 100,000 cases (50,000 random, 50,000 mutated),
98,764 match, 0 mismatch, 112 known revm deviation (`empty-account-left-alone`, see NOTES.md),
1,124 unsupported, 0 error.
The proved fast binary (sha256 `8b3b718cc9bd6afc…`, commit 2b99c09), seed 1912, with every case
also run on the proved reference binary (`e6a2bbaaa8dc8ec8…`): 30,000 cases, 29,660 match,
0 mismatch, 0 variant mismatch, 37 known revm deviation, 303 unsupported, 0 error.
The two proved binaries of commit 80aa444 on all 14,664 fixture entries: 0 differ.
The run of at least 100,000 cases on the final binaries: not reached.

## Speed
Final timings: not reached.

Early timings, **not headline numbers**: both proved O3 binaries of an earlier commit (fast
sha256 `84bbd89ce85d…`, reference `ecf64832e63a…`), taken while proof builds were running on the
machine (load average 4 to 10). Median ms of 10 runs, one pinned core, execution only; all
engines return byte-identical results on each workload. Full table with minimum and spread:
`bench/results/early-fast-v6/table.md`.

| Workload | fast | reference | revm | evmone baseline | evmone advanced | fast / revm |
|---|---:|---:|---:|---:|---:|---:|
| snailtracer_pixel | 12.348 | 25.407 | 9.114 | 5.021 | 7.626 | 1.35 |
| erc20_transfer | 0.00456 | 0.00674 | 0.00396 | 0.00409 | 0.00787 | 1.15 |
| erc20_mint_loop | 3.181 | 7.082 | 4.128 | 5.801 | 6.692 | 0.77 |
| loop_arith | 9.369 | 15.686 | 9.318 | 5.019 | 6.641 | 1.01 |
| loop_divmod | 44.129 | 49.857 | 31.241 | 18.427 | 19.837 | 1.41 |
| loop_exp | 13.447 | 13.698 | 13.752 | 14.716 | 16.294 | 0.98 |
| loop_keccak32 | 89.419 | 99.182 | 140.9 | 53.992 | 54.406 | 0.63 |
| loop_keccak1k | 142.7 | 141.2 | 232.8 | 82.640 | 82.359 | 0.61 |
| loop_memory | 6.521 | 46.715 | 7.623 | 4.663 | 6.081 | 0.86 |
| loop_jumpi | 5.702 | 22.450 | 7.130 | 3.497 | 6.572 | 0.80 |
| storage_warm | 1.908 | 3.408 | 3.993 | 4.393 | 4.793 | 0.48 |

Early geometric means over these 11 workloads (machine not quiet): fast / revm 0.87, fast /
evmone advanced 1.02, reference / revm 1.58. The two held-out workloads have not been run.

## Build
not reached

## Decisions and deviations
See NOTES.md. This section is completed at the end of the run.
