# evm-rattle results

Commit: 21d83f4 (this file is rewritten at each step; the final commit is named at the end of the run) · Rattle: 3237c1496bb7566637d2bacf51c67d8c984d4e56 · Fixtures: tests@v21.0.3 · Machine: Intel Xeon Platinum 8488C (AWS c7i.8xlarge), 16 cores / 32 threads, 61 GiB
Wall-clock used: 4.4 hours of 24 (in progress) · Level reached: reference L5, fast L5

## Headline
- Conformance (proved fast | proved reference): fast 11,990/11,990 pass, 0 fail, 2,674 unsupported | reference 11,990/11,990 pass, 0 fail, 2,674 unsupported
- revme on the same fixtures: 14,636/14,664 (revme never executes the other 28 entries)
- Speed, fast vs revm, geometric mean over not reached workloads: not reached (final timings not taken yet; an early figure is under Speed)
- Speed, fast vs evmone advanced: not reached
- Proof: 0 open goals at L5, 0 axioms, 0 foreign functions, 0 unsafe blocks
- Planted bugs refused by the proved build: not reached

## What is proved
Level L5, both variants: `bazel build //cli:evm-rattle` (the proved O3 build of the `reference`
variant) and `bazel build //cli:evm-rattle --define=variant=fast` each exit 0 with the contracts
below in place.

| Crate | Level | Lines of code | Lines of spec | Lines of proof | Open goals |
|---|---|---:|---:|---:|---:|
| u256 | L2 | 999 | 347 | 1,738 | 0 |
| keccak | L5 | 218 | 163 | 408 | 0 |
| common | L1 | 119 | 0 | 1 | 0 |
| host | L4 (every function equals a specification function) | 828 | 714 | 2,278 | 0 |
| precompiles | L5 (SHA-256), L4 (the whole result of each of the five) | 1,099 | 1,127 | 2,651 | 0 |
| reference | L4 | 1,796 | 2,048 | 3,653 | 0 |
| tx | L4 | 698 | 773 | 676 | 0 |
| cli | L0 | 480 | 3 | 1 | 0 |
| interp (fast), its own lines only | L4 | 1,533 | 31 | 2,340 | 0 |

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
  fall never happens: that is speed, not the result (in a build whose slow path returns a wrong
  value on purpose, never shipped, the suite still passes 11,990, by the helper's run).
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
The proved fast binary (sha256 `5c0afc3f8e7b2bf3…`, commit 580b8f5), seed 2009, with every case
also run on the proved reference binary (`7d6ab39aa4afce84…`): 30,000 cases, 29,612 match,
0 mismatch, 0 variant mismatch, 46 known revm deviation, 342 unsupported, 0 error.
The two proved binaries of commit 580b8f5 on all 14,664 fixture entries: 0 differ.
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
- The ladder was done 5.4 hours into the 24. By the spec's order ("at 3 hours left or when the
  ladder is done") the final measurements came next; one more hour went to merging work that
  was already running (the proof that the gas check never fires, the build that shares the
  files, two speed changes, each proved) and one bounded speed pass. The rest of the budget
  was not used.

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
- Source files were edited in a staging folder on the user's computer and copied to the server;
  every build, proof, test and commit happened on the server. Nothing was pushed anywhere.
- Mistakes found on the way and fixed (all in NOTES.md): the server's disk filled once with
  helpers' build caches; an audit found two `u256` helpers with a `requires` re-exported for a
  test driver (export removed); a merge once dropped a brace in a proof file (the build refused
  it). `tools/rustcheck.py`, a development aid from before the compiler was built, no longer
  handles the final sources; nothing reported depends on it.
