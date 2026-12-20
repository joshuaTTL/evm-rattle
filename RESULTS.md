# evm-rattle results

Commit: a1a0efd (the commit that was built and measured, named e663f2e in the measurement outputs: see Decisions; later commits add only this report, the notes and the measurement outputs) · Rattle: 3237c1496bb7566637d2bacf51c67d8c984d4e56 · Fixtures: tests@v21.0.3 · Machine: Intel Xeon Platinum 8488C (AWS c7i.8xlarge), 16 cores / 32 threads, 61 GiB
Wall-clock used: 7.0 hours of 24 (compiler built 2026-12-19 16:06:37 UTC, final measurements committed 23:07 UTC) · Level reached: reference L5, fast L5

## Headline
- Conformance (proved fast | proved reference): fast 11,990/11,990 pass, 0 fail, 2,674 unsupported | reference 11,990/11,990 pass, 0 fail, 2,674 unsupported
- revme on the same fixtures: 14,636/14,664 (revme never executes the other 28 entries)
- Speed, fast vs revm, geometric mean over 11 workloads: 0.76x (below 1 is faster)
- Speed, fast vs evmone advanced: 0.89x
- Proof: 0 open goals, 0 axioms, 0 foreign functions, 0 unsafe blocks
- Planted bugs refused by the proved build: 21/21

## What is proved
Level L5, both variants: `bazel build //cli:evm-rattle` (the proved O3 build of the `reference`
variant) and `bazel build //cli:evm-rattle --define=variant=fast` each exit 0 with the contracts
below in place, in a fresh clone of the commit (`bench/results/final/build.txt`).

| Crate | Level | Lines of code | Lines of spec | Lines of proof | Open goals |
|---|---|---:|---:|---:|---:|
| u256 | L2 | 999 | 347 | 1,738 | 0 |
| keccak | L5 | 218 | 163 | 408 | 0 |
| common | L1 | 119 | 0 | 1 | 0 |
| host | L4 (every function equals a specification function) | 828 | 714 | 2,278 | 0 |
| precompiles | L5 (SHA-256), L4 (the whole result of each of the five) | 1,099 | 1,127 | 2,651 | 0 |
| reference | L4 | 1,797 | 2,066 | 3,982 | 0 |
| tx | L4 | 698 | 773 | 676 | 0 |
| cli | L0 | 480 | 3 | 1 | 0 |
| interp (fast), its own lines only | L4 | 1,560 | 33 | 2,405 | 0 |

Lines are counted by `tools/count_lines.py`: code is the non-blank lines of `src/`, without
contract clauses and the brace that follows them; spec is the contract clauses and `specs/`; proof is `proofs/` and `lemmas/`.
The fast variant (`interp`) is the reference's crate with another loop inside the frame. Its
build takes every shared file from `//reference` (no copy is stored; `tools/check_shared.py`
prints the list) and adds six files of its own under `interp/fast/`: the loop, its invariants,
and the proofs of the loop. Its row counts those files, without the lines that the reference's
file at the same path has.

- **L0**: every crate. No undefined behaviour, and no index, overflow or cast goal is open.
- **L1**: `u256`, `keccak`, `common`, `host`, `precompiles`, `reference`, `interp` and `tx` are
  `#![total]`: every function returns and none panics. `cli` reads and writes, and Rattle's
  total code does no IO, so `cli` stays at L0.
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
- **L3**: for one call frame, the fast variant returns what the reference returns. The two
  variants differ in one function, `local::run`, the loop that runs a frame up to its next
  instruction that asks the host. In both, `local::run` has the same contract, word for word:
  the frame it leaves (stack, memory, program counter, gas left, return data, output) and how
  it stopped (finished, reverted, failed and why, or at which host instruction) are
  `specs.run_frame env message frame`, a function defined in `reference/specs/Run.antt` from
  the specification of each instruction. The reference proves it for its plain loop; the fast
  variant proves it for its loop with the program counter and the gas in local variables and
  about 100 instructions done in place, each arm separately. Everything else a frame does is
  the same text in both variants, and is proved equal to specification functions too: each
  instruction that asks the host (BALANCE, EXTCODE*, SELFBALANCE, SLOAD, SSTORE, TLOAD, TSTORE,
  LOG, CREATE*, CALL*, SELFDESTRUCT) as a function of the frame and the host before, giving
  the frame and the host after, in every case including failures; and the outer loop
  (`specs.turns`). The host is abstract in this sense: the `host` crate's functions each equal
  a specification function of the host's value (`host/specs/`), and the frame's contracts are
  stated over those functions, so the sequence of host calls with their arguments is part of
  what is proved equal.
- **L4**: for one whole transaction, the fast variant returns what the reference returns.
  `tx::prepare` and `tx::run` are what the binary calls for a transaction. In both variants'
  builds they are proved equal to the same specification functions:
  - `tx::prepare block tx` is `checks.prepared_of block tx` (`tx/specs/Check.antt`): which
    rejection in which order of tests, when the answer is "unsupported: the sender would have
    to be recovered", and every field of what is prepared.
  - `tx::run host prepared tx`: the receipt (status, gas used, output) or the rejection, and
    the host left (accounts, balances, nonces, code, storage, logs, the refund counter), are
    `phases.run (message_call) host prepared tx` (`tx/specs/Run.antt`), for every host,
    prepared transaction and transaction, with no hypothesis (clause `unconditional`).
  - Under it, `engine::process_message_call` is `specs.message_call env host message`
    (`reference/specs/Messages.antt`) for every input: the processing of a message, with its
    nested calls and creates, reverts with rollback, SELFDESTRUCT, the EIP-7702 delegations
    and the precompiles, defined by recursion on a fuel (one unit a turn of the frame loop or
    a level of depth) and taken at a fuel that is proved always to be enough
    (`call_fuel gas = gas + 2356226`: the gas goes down at every turn, the depth stops at 1024).
  - Under that, each of `process_message`, `process_create_message`, `execute`, the outer
    loop, the calls, the creates, every instruction, and every function of `host` and of
    `precompiles::run` equals a specification function (see L3 and the rules listed below).
  The rules inside are functions with plain definitions (`reference/specs/Rules.antt`,
  `specs/Calls.antt`, `tx/specs/{Lib,Fees}.antt`, `precompiles/specs/Gas.antt`): the 63/64 rule
  and the stipend, SSTORE gas and refunds, the costs of LOG, SELFDESTRUCT, CREATE and the
  calls, code deposit, the CREATE and CREATE2 addresses, intrinsic gas, the floor, the refund
  cap, the fees, the blob gas price, precompile gas.
- **L5**: `keccak::keccak256` equals a plain specification of Keccak-256 (FIPS 202, with Ethereum's
  0x01 .. 0x80 padding) and `precompiles::sha256::sha256` equals one of SHA-256 (FIPS 180-4), for
  every input. Each specification is itself tested: the checker evaluates it on known messages
  (`keccak/specs/Tests.antt`, `precompiles/specs/Sha256Tests.antt`) and gets the digests that
  pycryptodome and hashlib give. Beyond what L5 asks: RIPEMD-160 equals a plain specification
  written from its paper, and the BLAKE2 precompile equals RFC 7693's function F in EIP-152's
  wire format, both tested the same way; and MODEXP's output is `base ^ exponent % modulus`
  written big-endian in the modulus's length, for every input.

## What is not proved
- The reference interpreter is tested against Ethereum's fixtures, not proved against the official specification.
  The specification functions named above are this project's own, written to be read against
  the Python specification, and checked against it only by the conformance tests.
- What L3 and L4 compare is the two variants with each other, through specification functions
  that both are proved equal to. That those functions are Ethereum's rules is tested, not proved.
- `u256` functions without an L2 contract: `saturating_u64`, `new`, and the guess of a quotient
  digit in the division (`knuth::digit` and its three helpers). Each guessed digit is used by a
  step that is proved (it takes the digit's multiple of the divisor from the running remainder
  and says whether that came out right); when a step says no, or the remainder is not below the
  divisor, the code falls to the bit-by-bit division, which is proved too. So `div`, `rem`,
  `addmod` and `mulmod` are proved whatever the guess returns. What is not proved is that the
  fall never happens: that is speed, not the result (in an **unproved** build whose slow path
  returns a wrong value on purpose, never shipped, the suite still passed 11,990, by the
  helper's run).
- At L0 nearly every goal is avoided by construction and not closed by a proof: indexes are looked
  up with `get`, sums of gas saturate, subtractions are checked. A branch that cannot be taken
  (an index this program made itself being out of range) gives the result UNSUPPORTED with the
  reason `internal-fault`, which the harness counts as a failure. No such result occurs in any
  run reported here. That such branches are unreachable is not proved, except where noted.
- At L1 the interpreter loops end because the gas that is left goes down, and the code checks
  this at run time after each instruction (an instruction that charged nothing would end the run
  with `internal-fault`). These checks are proved never to fire, for the instructions inside a
  frame and for those that ask the host (a call gives back no more gas than it was sent), and
  the specification has no such outcome. Other `internal-fault` branches (next point) are not
  all proved unreachable.
- `host::revert` is proved to be the function the code computes (`specs.reverted`); that this
  function gives back the accounts as they were at the checkpoint is not proved.
- `cli` (reading the job, loading the state, writing the result) is at L0: what it passes to
  `tx` and what it prints are covered by tests only.
- Trusted base: as in Rattle's threat model (`rattle/docs/THREAT_MODEL.md` in
  anthropics/rattle at the commit above): the AnTT checker, the statement of each contract and
  specification, and the model of x86 and Linux that the proofs end at, whose match with the
  real ones is tested, not proved.
- Open goals: none.

## Conformance
| Variant | Build | Pass | Fail | Unsupported | Harness error |
|---|---|---:|---:|---:|---:|
| fast | proved O3 | 11,990 | 0 | 2,674 | 0 |
| reference | proved O3 | 11,990 | 0 | 2,674 | 0 |

Binaries: `dist/evm-rattle-fast` (sha256 `6f56ad967b6db123…`) and `dist/evm-rattle-reference`
(`c9e56f26b62df036…`), both built from a fresh clone of commit a1a0efd. Fixtures:
`fixtures/state_tests/for_osaka`, 2,192 files, 14,664 post entries; each entry is exactly one of
pass, fail, unsupported, harness error. Reports: `bench/results/final/conformance-*.json`.

Unsupported by reason (the same for both variants): bls12-381 1,256; p256verify 406; ecrecover 302;
bn254-pairing 252; kzg-point-evaluation 196; bn254-mul 147; bn254-add 110; sender-recovery 3;
authority-recovery 2.

Failing tests: none.

The two binaries on all 14,664 entries, every byte of the result compared: 0 differ.

revme (`revme statetest`, revm v120) on the same folder: 14,636 pass of the 14,636 entries it
executes; it never runs 28 entries (`bench/results/revme-statetest-summary.txt`).

The harness can fail: with `VERY_LOW` gas changed from 3 to 4 in an **unproved** build, it reports
8,609 failures (3,381 pass, 2,674 unsupported, 0 harness errors).

Differential check against revm (status, gas used, return data; logs and post-state as an
extended check), the proved fast binary with the proved reference binary required to return the
same bytes on every case, seed 20261220: 120,000 cases (60,000 random, 60,000 mutated),
118,512 match, 0 mismatch, 0 extended mismatch, 0 variant mismatch, 177 known revm deviation
(`empty-account-left-alone`, see Decisions), 1,311 unsupported, 0 error
(`bench/results/final/fuzz/report.json`).

## Speed
Both evm-rattle binaries are the proved O3 builds named above. Execution only; before timing,
status, gas used, return data and the logs hash were byte-identical across the five engines on
every workload (11 of 11, and 2 of 2 held out). Machine and compilers: `bench/machine.txt`.
Full output: `bench/results/final/bench/table.md`.

Label `final-e663f2e`; 15 timed runs per engine and workload after a warm-up, one process pinned to core 12; started 2026-12-19T22:13:53Z, finished 2026-12-19T22:33:19Z; load average 2.0 before, 1.0 after.

Median, ms per execution:

| Workload | Gas | fast (ms) | reference (ms) | revm (ms) | evmone baseline (ms) | evmone advanced (ms) | fast / revm |
|---|---:|---:|---:|---:|---:|---:|---:|
| snailtracer_pixel | 16,624,385 | 7.787 | 21.751 | 8.264 | 4.611 | 6.850 | 0.94 |
| erc20_transfer | 34,217 | 0.00384 | 0.00613 | 0.00356 | 0.00370 | 0.00707 | 1.08 |
| erc20_mint_loop | 9,819,038 | 2.788 | 6.547 | 3.842 | 5.319 | 6.152 | 0.73 |
| loop_arith | 9,997,825 | 7.900 | 14.834 | 8.694 | 4.764 | 6.192 | 0.91 |
| loop_divmod | 9,997,994 | 27.771 | 30.726 | 29.490 | 17.383 | 18.818 | 0.94 |
| loop_exp | 9,996,627 | 13.064 | 13.097 | 12.929 | 13.880 | 15.319 | 1.01 |
| loop_keccak32 | 9,997,019 | 83.109 | 92.757 | 132.3 | 50.070 | 50.757 | 0.63 |
| loop_keccak1k | 9,995,130 | 130.3 | 132.6 | 219.3 | 79.751 | 79.816 | 0.59 |
| loop_memory | 9,997,843 | 5.843 | 43.653 | 6.982 | 4.449 | 5.633 | 0.84 |
| loop_jumpi | 10,001,947 | 5.367 | 23.441 | 7.128 | 3.497 | 6.605 | 0.75 |
| storage_warm | 10,002,998 | 1.295 | 2.714 | 4.168 | 4.379 | 4.762 | 0.31 |

Minimum, ms per execution, and spread ((max − min) / median) of the timed runs:

| Workload | fast | reference | revm | evmone baseline | evmone advanced |
|---|---:|---:|---:|---:|---:|
| snailtracer_pixel | 7.756, 2.7% | 21.688, 0.8% | 8.224, 18.1% | 4.597, 0.9% | 6.828, 0.8% |
| erc20_transfer | 0.00382, 4.1% | 0.00609, 1.2% | 0.00355, 0.8% | 0.00369, 1.5% | 0.00704, 1.1% |
| erc20_mint_loop | 2.780, 1.0% | 6.497, 1.5% | 3.836, 1.2% | 5.303, 0.7% | 6.135, 0.5% |
| loop_arith | 7.864, 3.0% | 14.781, 2.1% | 8.676, 4.1% | 4.757, 0.2% | 6.135, 1.5% |
| loop_divmod | 27.711, 3.4% | 29.379, 7.4% | 29.433, 0.7% | 17.365, 2.9% | 18.763, 1.2% |
| loop_exp | 13.032, 0.5% | 13.080, 0.5% | 12.888, 1.1% | 13.854, 0.3% | 15.275, 0.5% |
| loop_keccak32 | 83.019, 0.3% | 92.579, 0.6% | 131.9, 3.1% | 50.027, 0.3% | 50.713, 1.2% |
| loop_keccak1k | 130.1, 0.5% | 132.1, 0.6% | 219.1, 0.2% | 79.613, 0.5% | 79.739, 0.5% |
| loop_memory | 5.672, 17.1% | 43.320, 4.6% | 6.965, 1.3% | 4.446, 0.2% | 5.616, 0.8% |
| loop_jumpi | 5.292, 1.9% | 23.358, 1.1% | 7.110, 84.5% | 3.472, 2.5% | 6.581, 5.0% |
| storage_warm | 1.287, 3.1% | 2.674, 8.3% | 4.140, 9.9% | 4.359, 0.7% | 4.751, 1.1% |

Mgas/s (gas used / median time):

| Workload | fast | reference | revm | evmone baseline | evmone advanced |
|---|---:|---:|---:|---:|---:|
| snailtracer_pixel | 2135 | 764 | 2012 | 3606 | 2427 |
| erc20_transfer | 8916 | 5584 | 9604 | 9259 | 4842 |
| erc20_mint_loop | 3522 | 1500 | 2556 | 1846 | 1596 |
| loop_arith | 1266 | 674 | 1150 | 2099 | 1615 |
| loop_divmod | 360 | 325 | 339 | 575 | 531 |
| loop_exp | 765 | 763 | 773 | 720 | 653 |
| loop_keccak32 | 120 | 108 | 76 | 200 | 197 |
| loop_keccak1k | 77 | 75 | 46 | 125 | 125 |
| loop_memory | 1711 | 229 | 1432 | 2247 | 1775 |
| loop_jumpi | 1864 | 427 | 1403 | 2860 | 1514 |
| storage_warm | 7726 | 3685 | 2400 | 2284 | 2101 |

Geometric mean of the time ratios over these 11 workloads:

| Engine | time / revm | time / evmone advanced |
|---|---:|---:|
| fast | 0.76 | 0.89 |
| reference | 1.49 | 1.75 |
| revm | 1.00 | 1.18 |
| evmone baseline | 0.67 | 0.79 |
| evmone advanced | 0.85 | 1.00 |

`snailtracer_pixel` is revme's Snailtracer bytecode tracing one pixel, because revme's own call
needs more gas than Osaka allows a transaction (see Decisions). revm is built as `revme bench`
builds it, without its assembly Keccak, which matters on the two Keccak rows. A ratio within
about 4 % of 1 is inside the method's noise. Three cells have a wide spread from single outlier
runs (revm on loop_jumpi and snailtracer_pixel, fast on loop_memory); the medians are reported.
A second run of the same eleven workloads right after the planted bugs, as a check on those
outliers (`bench/results/final/bench-repeat/table.md`; decided before it ran that the first run
stays the headline): the same geometric means, fast 0.76 of revm's time and 0.89 of evmone
advanced's, reference 1.49 of revm's, and the same fast / revm ratio to two decimals on every
workload.

**Held-out workloads**, written before any optimisation, never run or looked at until the last
optimisation was merged, timed once (`bench/results/final/bench-heldout/table.md`):

Label `final-heldout-e663f2e`; 15 timed runs per engine and workload after a warm-up, one process pinned to core 12; started 2026-12-19T22:33:19Z, finished 2026-12-19T22:36:44Z; load average 0.9 before, 1.1 after.

Median, ms per execution:

| Workload | Gas | fast (ms) | reference (ms) | revm (ms) | evmone baseline (ms) | evmone advanced (ms) | fast / revm |
|---|---:|---:|---:|---:|---:|---:|---:|
| blake2b_shifts | 12,098,401 | 7.522 | 28.017 | 7.978 | 4.404 | 7.697 | 0.94 |
| sha1_shifts | 2,941,073 | 2.225 | 7.584 | 2.568 | 1.360 | 2.353 | 0.87 |

Minimum, ms per execution, and spread ((max − min) / median) of the timed runs:

| Workload | fast | reference | revm | evmone baseline | evmone advanced |
|---|---:|---:|---:|---:|---:|
| blake2b_shifts | 7.496, 0.5% | 27.960, 2.0% | 7.965, 1.5% | 4.397, 1.7% | 7.669, 1.4% |
| sha1_shifts | 2.207, 1.1% | 7.556, 0.6% | 2.559, 1.0% | 1.358, 0.2% | 2.348, 1.1% |

Mgas/s (gas used / median time):

| Workload | fast | reference | revm | evmone baseline | evmone advanced |
|---|---:|---:|---:|---:|---:|
| blake2b_shifts | 1608 | 432 | 1517 | 2747 | 1572 |
| sha1_shifts | 1322 | 388 | 1145 | 2163 | 1250 |

Geometric mean of the time ratios over these 2 workloads:

| Engine | time / revm | time / evmone advanced |
|---|---:|---:|
| fast | 0.90 | 0.96 |
| reference | 3.22 | 3.43 |
| revm | 1.00 | 1.06 |
| evmone baseline | 0.54 | 0.58 |
| evmone advanced | 0.94 | 1.00 |

## Build
Proved build from clean (`tools/final.sh build`: `git clone` of commit a1a0efd into a new folder
with a new Bazel output base, the Rattle compiler already built; 32 threads):

| Variant | Command | Exit | Time | Binary size | sha256 |
|---|---|---:|---:|---:|---|
| reference | `bazel build //cli:evm-rattle` | 0 | 149 s | 302,080 bytes | `c9e56f26b62df0367d31955d3bf7f62a20c0140e1db21a093a15aff641ff92a9` |
| fast | `bazel build //cli:evm-rattle --define=variant=fast` (after `bazel clean`) | 0 | 145 s | 326,864 bytes | `6f56ad967b6db1232f9db5f57a20f9c3db1c9199378c5d2b5729a81e3de2d25e` |

Both builds are reproducible: the main work tree builds the same bytes. The compiler bootstrap
before the budget started took 2 h 12 min of machine time (13:54 to 16:06 UTC).

Audit of the tree (`tools/audit.sh`, output in `bench/results/final/audit.txt`): the only target
with `proved = False` is `//cli:evm_rattle.unproved`, which is never shipped; 0 axioms; 0
`unsafe` blocks; 0 `extern` functions. 26 functions have a `requires`; all are helpers that no
other crate can call, and every caller proves the condition.

Planted bugs (`tools/plant_bugs.py`, output in `bench/results/final/planted/`): each is planted
alone in a fresh copy of commit a1a0efd and the proved build of each variant is run. Refused
means `bazel build //cli:evm-rattle` exits non-zero.

| Bug | Where | reference | fast |
|---|---|---|---|
| a wrong carry in `add` | `u256` | refused | refused |
| `MULMOD` reducing early | `u256` | refused | refused |
| a signed comparison swapped | `u256` | refused | refused |
| an off-by-one in memory expansion gas | `reference/src/frame.rt` | refused | refused |
| a stack limit of 1025 | `reference/src/frame.rt` | refused | refused |
| a missed jump-destination check | `reference/src/ops.rt` | refused | refused |
| a pop in the wrong order (SUB) | `reference/src/ops.rt` | refused | refused |
| a wrong `SAR` fill bit | `u256` | refused | refused |
| a refund not rolled back on revert | `host` | refused | refused |
| a cold access charged as warm | `reference/src/ops.rt` | refused | refused |
| fast loop: ADD charging 2 | `interp/fast/src/local.rt` | not in this variant | refused |
| fast loop: SUB's operands swapped | same | not in this variant | refused |
| fast loop: LT computing GT | same | not in this variant | refused |
| fast loop: DUP1 copying the item one deeper | same | not in this variant | refused |
| fast loop: SWAP1 swapping one deeper | same | not in this variant | refused |
| fast loop: PUSH2 advancing one short | same | not in this variant | refused |
| fast loop: MSTORE writing at offset + 1 | same | not in this variant | refused |
| fast loop: MSTORE growing memory without paying | same | not in this variant | refused |
| fast loop: MLOAD not checking the memory covers the word | same | not in this variant | refused |
| fast loop: locals not written back before the plain path | same | not in this variant | refused |
| fast loop: an arm for SLOAD pushing zero | same | not in this variant | refused |

The first ten are the spec's list; the files of `reference/` are the fast variant's too, so
both builds see them. While proving, the helpers planted more than 290 further bugs, by their
reports (counts in NOTES.md); each was refused but one in `u256` (a branch that only sends a
division to the proved slow path; the contract still holds, see NOTES.md, 21:08).

Unproved numbers: none in this file except the two sentences labelled **unproved** above.

## Decisions and deviations
The full log, with times, is `NOTES.md`. Every place where the spec was read one way, or not
followed:

**Levels**
- "A returns what B returns" (L3, L4) is stated as: both are proved equal to one specification
  function. A Rattle contract cannot call another Rattle function, so the two variants cannot be
  named in one clause; they carry the same clause, word for word, over the same specification
  files (the fast variant's build takes those files from the reference's folder).
- "Against an abstract host" (L3) is read as: every function of `host` equals a specification
  function of the host's value, and the frame's contracts are stated over those functions, so
  the same host calls with the same arguments in the same order are part of what is equal.
- L3 is proved for more than the fast loop: the reference's own loop and every instruction have
  the contract too, since the equality goes through the specification.
- The contracts of L5 (Keccak-256, SHA-256) were proved on the first afternoon, before L3 and
  L4, by a helper working in parallel. The level was claimed only after L3 and L4 were reached.
- `precompiles`, `common` and the fast variant's crate are `#![total]` too, beyond the five
  crates the spec lists for L1. `cli` is L0 only: it does IO, which total Rattle code cannot.
- RIPEMD-160, BLAKE2 F and MODEXP have functional contracts as well, which no level asks for.
- The ladder was done 4.4 hours into the 24. By the spec's order ("at 3 hours left or when the
  ladder is done") the final measurements came next. The following hour and a half went to
  merging work that was already running (the proof that the gas check never fires, the build
  that shares the files, two speed changes, each proved) and to one bounded speed pass on the
  fast loop; step 10 started at 6.0 hours. The rest of the budget was not used.

**Scope**
- A transaction whose sender does not recover from its signature (3 fixture entries) and an
  EIP-7702 tuple whose authority does not recover (2 entries) are UNSUPPORTED
  (`sender-recovery`, `authority-recovery`), after every check that needs no recovery has
  passed. The harness, outside the binary, does the recovery to supply senders and authorities.
- `internal-fault` (a branch this program believes impossible) is reported as UNSUPPORTED by the
  binary and counted as a **failure** by the harness, never as unsupported.
- When a transaction has two faults, the binary may name another of them than the specification
  names first (checks that need no state come first). The fixtures say only that it is rejected.
- A memory range starting or sized above 2^32 is out of gas without the cost being computed;
  the cost would exceed any transaction's gas (capped at 2^24 by EIP-7825).
- Corners where the code's bounded numbers differ from the specification's unbounded ones, each
  stated in the contract as the code is, and none reachable under the gas cap: the gas of a call
  saturates at 2^64 − 1 (`message_call_gas`), RIPEMD-160's gas saturates above about 2^62 bytes
  of input, `taylor_exponential` saturates at 2^256 − 1 and stops after 4,096 terms.
- EXTCODEHASH pushes zero for an account with no nonce, balance or code whether or not it is
  in the state; the specification function says what the code does and the fixtures agree.

**Fixtures and baselines**
- Fixtures: `tests@v21.0.3` of ethereum/execution-specs, the newest release that is not a
  pre-release; only `state_tests/for_osaka`. revm `v120`, evmone `v0.26.0`
  (`bench/sources.txt`).
- `revme statetest` never runs 28 of the 14,664 entries (26 expect an exception and carry no
  secret key, 2 are blob or set-code transactions without `to`); its count is given out of what
  it ran and out of all.
- Snailtracer as `revme bench` ships it needs 161 million gas, above Osaka's transaction cap;
  revme lifts the cap to run it. The suite times `snailtracer_pixel`: the same bytecode tracing
  one of the four pixels at the same 8 samples (16.6 million gas).
- revm is built with revme's default features, as `revme bench` is. That leaves its assembly
  Keccak off, which matters on the two Keccak loops.
- evmone analyses the code inside the timed region on every call and revm once outside it:
  that is how each engine's interface works.
- The optional workloads (the other `revme bench` cases, ipsilon/evm-benchmarks) were not run.

**Differential check**
- revm v120 deletes an empty account that is called with value 0; the specification and this
  interpreter leave it. A case is counted as `known revm deviation` only when the executable
  specification, run on that very job, agrees with this interpreter in every compared field;
  these are reported apart from the matches.

**Build**
- A crate's name must be an identifier, so the proved program is `//cli:evm_rattle` and
  `//cli:evm-rattle` copies it to `bazel-bin/cli/bin/evm-rattle`; building the copy builds the
  verdict. `--define=variant=fast` selects the fast engine.
- `//cli:evm_rattle.unproved` is a second target with `proved = False`, for the builds the spec
  asks to be unproved (step 4, the demonstration that the harness can fail). It is never
  shipped and no number here comes from it unless labelled. The shipped target has no such
  attribute.
- The binaries of this report are in `dist/`, built by `tools/final.sh build` from a fresh
  clone of the commit.

**How the work was done**
- Helper agents, each in its own copy of the repository on the server, wrote the harness, the
  benchmarks and many of the proofs. Every piece was merged into the main repository only after
  both proved builds exited 0 there and the suite and the comparison of the variants were rerun;
  the numbers in this file are from those runs, not from the helpers' reports, except where a
  sentence says "by the helper's run".
- Source files were edited in a staging folder and copied to the build server; every build,
  proof, test and commit happened on the server. Nothing was pushed anywhere during the run.
- The repository was published after the run. Before that its history was rewritten once: the
  entries of NOTES.md about the build server's account were removed from every commit, and
  nothing else. That changed every commit id. This file and the notes use the new ids; the
  measurement outputs under `bench/results/` are untouched and name the old ones (the measured
  commit a1a0efd is `e663f2e` there, as in the labels `final-e663f2e`). `docs/commit-map.txt`
  lists old and new ids.
- Mistakes found on the way and fixed (all in NOTES.md): the server's disk filled once with
  helpers' build caches; an audit found two `u256` helpers with a `requires` re-exported for a
  test driver (export removed); a merge once dropped a brace in a proof file (the build refused
  it). `tools/rustcheck.py`, a development aid from before the compiler was built, no longer
  handles the final sources; nothing reported depends on it.
