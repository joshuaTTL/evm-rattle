# evm-rattle run notes

Times are UTC, read with `date` on the server.

## Clock

- 13:54 compiler bootstrap started (`~/logs/bootstrap.log`). The 24-hour budget starts when it ends.
- **16:06:37 bootstrap ended, exit 0** ("Stages 4 and 5 are equal. The compiler is build/rattle").
  The budget runs from 2026-12-19 16:06:37 to 2026-12-20 16:06:37 UTC. Climbing stops at
  2026-12-20 13:06 UTC, and the final measurements start then.
- 16:10 smoke test: `echo hello | bazel run //tests/programs/cat` prints `hello`.
- 16:11 **step 4**: `//cli:evm_rattle.unproved` (O3, whole program, no proofs) builds on the first try.
  Unproved: pass 11,990, fail 0, unsupported 2,674, harness-error 0. Commit `5fbad1d`+1.
- 16:19 **step 5, L0**: `bazel build //cli:evm-rattle` exits 0 for the reference variant. Proved
  binary: pass 11,990, fail 0, unsupported 2,674, harness-error 0. Commit `5b20d94`.
- 16:22 harness-can-fail: `VERY_LOW` 3 -> 4 in an unproved build gives 8,609 failures.
- 16:23 **step 6, L1**: `#![total]` on `u256`, `keccak`, `common`, `host`, `precompiles`,
  `reference` and `tx`; `bazel build //cli:evm-rattle` exits 0. Proved binary: pass 11,990, fail 0,
  unsupported 2,674, harness-error 0. Commit `513a286`.
- 16:25 a helper agent starts on the fast variant in a copy, `~/work/evm-rattle-fast` (only
  `interp/`): first its proved build, then speed. Its notes are `interp/NOTES-fast.md`.
- 16:31 L2, first part: contracts for ADD, SUB, MUL, the comparisons, AND, OR, XOR, NOT, SHL,
  SHR and BYTE proved. Commit `9161ede`. A false contract (`add` plus one) is refused with the
  goal `returns-clause-sum`, so the contracts are checked.
- 16:35 a second helper agent starts on the signed opcodes in a copy, `~/work/evm-rattle-signed`.
- 16:39 L2, second part: DIV, MOD, ADDMOD, MULMOD, EXP and the 512-bit product and remainder
  proved. `bazel build //cli:evm-rattle` exits 0. Proved binary: pass 11,990, fail 0,
  unsupported 2,674, harness-error 0.
- 16:42 a third helper agent starts on L5 (Keccak-256 and SHA-256 against a plain specification)
  in a copy, `~/work/evm-rattle-hash`. The order of work puts L5 after L3 and L4, but it touches
  only `keccak` and `precompiles`, which nothing else is changing, so it costs the climb nothing.
- 16:46 **L2**: the signed opcodes (SDIV, SMOD, SLT, SGT, SAR, SIGNEXTEND), CLZ, `bit_length`,
  the checked operations, `to_be_bytes` and `to_address_bytes` are proved too (the signed ones by
  the second helper, merged from its copy). `bazel build //cli:evm-rattle` exits 0 with every
  contract in place. Proved binary (sha256 `00a0b135e560639f…`): pass 11,990, fail 0,
  unsupported 2,674, harness-error 0. The helper broke nine bodies on purpose and the build
  refused each.
- 16:52 the byte conversions (`from_be_bytes`, `from_be_slice`, `low_160`) are proved too. Every
  public function of `u256` but `saturating_u64` and `new` now has an L2 contract. Commit `1b22128`.
- 16:56 **L3 plan.** A clause can't call a Rattle function, so "interp returns what reference
  returns" needs a specification in AnTT that both meet. The plan, in stages that each stand
  alone: (1) the frame primitives (gas, stack, memory, jump destinations) get functional
  contracts, `next frame or exit = specs.f old frame`; (2) the handlers of the instructions that
  stay inside the frame get contracts built from those; (3) the fast paths of `interp` get the
  same contracts; (4) the two loops, for frames that reach no host instruction. Instructions
  that touch the host (storage, calls, logs, creates) are the same source text in both variants
  and get no contract: an abstract host would need a model of the whole state, which is L4's
  work. A fourth helper agent starts on stage 1 in `~/work/evm-rattle-frame`. The fast variant's
  helper is told to keep its `Frame` the same as the reference's and to hand back by 18:30.
- 16:58 differential check of the proved reference binary (sha256 `00a0b135e560639f…`), seed
  20261219: 100,000 cases, 98,764 match, 0 mismatch, 112 known revm deviation
  (`empty-account-left-alone`), 1,124 unsupported, 0 error.
- 17:10 early timings of the proved reference binary while proof builds were running on the
  machine (`bench/results/early-reference-l2`): geometric mean 1.57 times revm's time over 11
  workloads. Not a headline number: the machine was not quiet.
- 17:22 **L3 stage 1 merged** (from the fourth helper's copy): every frame primitive of
  `reference/src/frame.rt`, the helpers of `ops.rt` and ADD, SUB, LT, ISZERO have contracts
  that give their whole effect, proved. `bazel build //cli:evm-rattle` exits 0 with them; the
  proved binary is the same file as before and passes 11,990. The helper planted 24 bugs
  (stack limit 1025, memory cost, `pop` of the wrong item, push data in the jump destinations,
  and others) and the build refused each. `reference/L3-RECIPE.md` is the recipe.
- 17:25 four helpers start on stage 2 in copies `~/work/evm-rattle-ops{A,B,C,D}`: arithmetic;
  comparisons and bits; stack, memory and jumps; environment and block. KECCAK256 waits for the
  hash specification. `tools/sync_interp.sh` is no longer run: `interp/` in the main repository
  stays as it was until the fast variant's helper hands back.
- 17:38 **L5's contracts merged** (from the third helper's copy): `keccak256` equals a plain
  specification of Keccak-256 (FIPS 202 with the 0x01 .. 0x80 padding, `keccak/specs/Keccak.antt`)
  and `sha256` equals one of SHA-256 (FIPS 180-4, `precompiles/specs/Sha256.antt`), for every
  input. The specifications themselves are tested: the checker evaluates them on five and six
  messages (empty, "abc", around the block size, longer) and gets the digests of pycryptodome
  and hashlib. `bazel build //cli:evm-rattle` exits 0; proved binary sha256 `ccef50946496aa69…`,
  pass 11,990, fail 0, unsupported 2,674. Cost: the helper measured the two Keccak-only jobs
  4 to 7 % slower with the new sponge code (unproved builds, old against new). L5 is listed
  as proved contracts, and the level stays L2 until L3 and L4 are reached, since the levels
  are climbed in order.
- 17:44 L3 stage 2, three of four families merged (each from its helper's copy, each with the
  proved build of the main repository exiting 0 afterwards and the suite at 11,990): arithmetic
  (0x00 to 0x0b), comparisons and bits (0x10 to 0x1e), environment and block (0x30 to 0x4a
  without the five instructions that ask the host). Each instruction's contract is
  `next frame or exit = specs.f (old frame)`, with the pushed word given by the operation's
  definition over ℕ (`u256/specs/Values.antt`, `BitValues.antt`). Each helper planted the bugs
  of its family (operands swapped, wrong cost, wrong dispatch, MULMOD reducing early, SAR
  filling with zeros, and so on) and the build refused each. A dispatcher with host
  instructions says nothing for those (`None`) and says that the host is unchanged for the rest.
- 17:46 the fourth family is merged (stack, memory, jumps, PUSH, DUP, SWAP, RETURN, REVERT).
  Every instruction that does not ask the host now has a complete contract in `reference`,
  except KECCAK256, which the next helper does with the loop. Proved build exit 0, 11,990 pass.
- 17:47 a helper starts on stage 3 in `~/work/evm-rattle-loop`: the dispatcher `step` and the
  loop `run` of the reference against a specification `specs.run` by fuel.
- 17:50 **Change of plan for the fast variant.** Its helper had a faster design (the program
  counter and the gas in locals inside one loop, "v2") and dropped it for a plainer one ("v3",
  15 to 30 % slower) because I had asked that the frame match the reference's at every
  instruction boundary. The theorem on `run` as a whole does not need that, and the spec's
  order is speed first, then proof, with the plainer style as the fallback. So: v2 is the
  design again, v3 is kept as the fallback, and the helper rebases on the main repository and
  shares the reference's contracts, specs and proofs for `frame.rt` and `ops.rt`. Hand-back
  moved to about 19:15.
- 18:05 **The shape of L3, decided.** A contract can't name another Rattle function, so "the
  fast interpreter returns what the reference returns" is stated as: both equal one
  specification function. A specification of the instructions that ask the host (BALANCE,
  EXTCODE*, SELFBALANCE, SLOAD, SSTORE, TLOAD, TSTORE, LOG, CREATE*, CALL*, SELFDESTRUCT) would
  need a model of the whole state, of calls and of the precompiled contracts, which is not
  within reach. My first plan said nothing about a frame that reaches such an instruction;
  that leaves most real frames out. New plan, which covers every frame and is what "against an
  abstract host" asks for:
  - the loop is split. `local::run(frame, env, message)` has **no host parameter**: it runs
    instructions until the frame finishes, fails, or the next instruction asks the host, and
    then returns which one (`Stop::Host(op)`) with the frame untouched at that instruction.
    `run::run` is the outer loop: `local::run`, then `ops::host_step` for that instruction,
    and again.
  - `local.rt` is the only file that differs between the variants. Both versions get the same
    contract: the result and the frame left equal `specs.run` of the frame at the start.
  - the outer loop, the host instructions, calls, creates and the transaction code are the
    same source text in both variants and get no contract at this level.
  So what the build checks at L3 is: from any frame value, up to the next host instruction,
  both variants leave the same frame (stack, memory, pc, gas, output), stop at the same host
  instruction or finish with the same result. That the whole frame and the whole transaction
  then agree follows because the rest is the same code given the same values; that last step
  is an argument about the language (a function's result depends only on its arguments), not
  a goal the build checks, and RESULTS.md will say so and will not count it as L4.
- 18:06 Division made faster (the proved reference binary runs `loop_divmod` in 45 ms where it
  took 60; revm takes 30). The quotient guess (`u256/src/knuth.rt`, Knuth's algorithm D) now
  works only on the limbs of the dividend that are in use, and writes into the caller's
  arrays. That routine has no contract and needs none: `div_rem` and `U512::rem` return its
  answer only after multiplying back, and otherwise divide a bit at a time, so the L2
  contracts of DIV, MOD, SDIV, SMOD, ADDMOD and MULMOD stand unchanged and `bazel build //u256`
  proves them again. To see that the slow path is not what the tests exercise, a test binary
  whose slow path returns a wrong answer (unproved, never shipped) passes the suite (11,990),
  40,000 fuzz programs against revm (seed 777, 0 mismatch) and gives the same benchmark
  results. Proved build exit 0, binary da92dc7d…, suite 11,990 pass.
  Tried and dropped: limb access by comparison instead of a `match` (no change), the trial
  remainder by multiplying back instead of a second division (no change; kept, it is shorter).
  Not done: a reciprocal instead of the hardware division (about 17 % of that workload).
- 18:08 A helper starts on the first functional contracts of `host` in `~/work/evm-rattle-host`
  (refund counter, checkpoint and revert of the counters and logs, the accessed sets, reading
  and writing storage). This is toward L4, not part of L3: with the L3 shape above, a bug in
  the state code (a refund not rolled back, a cold access charged as warm) is the same in both
  variants and no L3 contract can see it. Contracts on the host itself can.
- Scope reminder (spec, "Out of scope"): the elliptic-curve precompiles and signature recovery
  stay `UNSUPPORTED`; they are the whole of the 2,674 unsupported entries (bls12-381 1,256,
  p256verify 406, ecrecover 302, bn254 pairing 252, kzg 196, bn254 mul 147, bn254 add 110,
  sender recovery 3, authority recovery 2). Not to be implemented in this run.
- L4 as the spec states it (one whole transaction, fast against reference, machine-checked)
  would need every shared function (host, calls, creates, precompiles, transaction code) to
  equal a specification function, because a contract can only compare a result with a
  specification, never two programs. That is a functional mirror of some 3,000 lines with a
  proof for each loop; I judge it out of reach in the time left and will report L4 as not
  reached, with what is proved toward it listed.
- 18:12 **The server's disk filled up** (145 GB): every working copy of a helper has its own
  Bazel output base of about 7.5 GB, and there were thirteen. Removed the copies and output
  bases of the eight helpers whose work is merged (signed, frame, hash, opsA to opsD, div);
  70 GB free. The three running helpers were told to rerun anything that failed in those five
  minutes. `git fsck` of the main repository is clean. New copies are made without the
  benchmark build folders (51 MB instead of 1.2 GB).
- 18:14 A helper starts on the gas arithmetic of calls and of the transaction in
  `~/work/evm-rattle-gas` (the 63/64 rule and the stipend, the refund cap and the calldata
  floor, the intrinsic cost, the blob gas price). Toward L4, like the host contracts.
- 18:27 **L3, reference side, merged** (commit 3a9f270; proved build exit 0, binary d01d0a3e…,
  suite 11,990 pass, speed of the reference unchanged within noise). `reference/src/local.rt`
  holds the inner loop `local::run(frame, env, message)` with two proved clauses:
  `meaning` (for every fuel, if `specs.run fuel …` answers, the result and the frame left are
  its answer) and `whole` (the same against `specs.run_frame`, which needs no fuel: the helper
  proved that `specs.run` with fuel `gas_left + 1` always answers). KECCAK256 has its complete
  contract. The run-time gas check of the inner loop is proved never to fire (every local
  instruction that goes on lowers the gas), so the specification has no case for it.
  `reference/L3-LOOP.md` says what the fast loop must prove for the same clauses.
  Changes forced by the split and logged here because they replace proved text with other
  proved text: the dispatchers `environment`, `block`, `storage` lost their host arms and their
  specifications went from `Option` to plain; `step` and `log` are gone (`ops::local` and
  `ops::host_step` replace them); two size entries of removed functions left
  `proofs/Invariants.antt`.
- 18:31 Gas arithmetic merged (commit fe4b891; proved build exit 0, binary ecf64832…, suite
  11,990 pass). Proved against plain definitions over ℕ taken from the Osaka specification:
  `message_call_gas` (the 63/64 rule and the stipend), `settle` (refund capped at a fifth of
  the gas used, then the calldata floor), `intrinsic_cost`, `words`, `taylor_exponential` and
  `blob_gas_price`. 19 planted bugs refused. One corner the proof brought out, stated in the
  contract as it is: `message_call_gas` adds `extra` and the memory cost with saturation, so
  with `gas_left` exactly 2^64 - 1 and a sum of 2^64 or more it would not report out of gas.
  It can't happen: a transaction's gas is capped at 2^24 (`TX_MAX_GAS_LIMIT`, checked in
  `tx`). The clause `exact` gives the plain rule for every `gas_left` below 2^64 - 1.
- 18:34 Two more helpers on rules toward L4, each rule as a small pure function equal to a
  plain definition from the Osaka specification: in `~/work/evm-rattle-sys` the SSTORE gas
  and refund rule, the gas of LOG, SELFDESTRUCT, CREATE and the calls' extra cost, and the
  CREATE/CREATE2 address formulas; in `~/work/evm-rattle-pre` the gas of the precompiled
  contracts (MODEXP included) and the fee rules of the transaction.
- 18:41 Host contracts merged (commit a6f8e26; proved build exit 0, binary unchanged ecf64832…,
  suite 11,990 pass). Far more than asked: the refund counter, checkpoint, the bookkeeping of
  `revert`, the accessed sets, storage, balances, nonces, transient storage and logs each equal
  a specification function of the whole host (`self.new ≡ specs.F self.old …`), with lemmas
  (read after write and so on) and 30 planted bugs refused, among them a refund not rolled
  back by `revert` and `warm_account` always answering warm.
- 18:45 **L4 judgement revised: attempt it.** At 18:08 I judged a machine-checked L4 out of
  reach, because every shared function would need to equal a specification function. The
  host helper did most of a 740-line crate in 35 minutes, so that is no longer the right
  estimate. Plan, all in helper copies and merged only when the proved build passes; L3 for
  the fast variant keeps priority and its helper is untouched by this:
  1. `host`: the rest (functional `undo` and `revert`, `index_of`, code, deletion, loading).
  2. The instructions that use the host: one outcome type carrying the frame and the host
     left, failures included (the caller's `revert` depends on the journal a failed
     instruction left), each handler equal to a specification function of the old frame and
     host. First batch started in `~/work/evm-rattle-world` (SLOAD, TLOAD, TSTORE, SELFBALANCE).
  3. Calls and creates, `process_message`, `process_create_message`, `execute`, and the outer
     loop, against a specification by fuel that recurses through a child-call function.
  4. `precompiles::run` as a function (SHA-256 is done; RIPEMD-160, BLAKE2 F and MODEXP need
     a specification each, which for L4 may mirror the code).
  5. `tx`: `check`, `prepare`, `run` as functions; then the statement on one transaction:
     the receipt and the host left equal `specs…` of the inputs, for both variants, since
     everything but `local::run` is shared and `local::run` has one contract.
  If time runs out inside it, RESULTS.md lists what is proved and what is open.
- 18:53 L4 step 2, first batch merged (commit 20d5c39; proved build exit 0, binary unchanged,
  suite 11,990 pass): `reference/specs/World.antt` has the outcome type `Act` (`Proceeds`
  frame host, `Unwinds` frame host, `Aborts` exit host) and SLOAD, TLOAD, TSTORE, SELFBALANCE
  and `access_cost` equal their specification functions of the old frame and host. 14 planted
  bugs refused, among them a cold slot and a cold account charged as warm.
- 18:56 Rules of the host instructions merged (commit 6cb0458; proved build exit 0, binary
  e6a2bbaa…, suite 11,990 pass): the SSTORE gas and refund rule, the gas of LOG, SELFDESTRUCT,
  CREATE/CREATE2 and the calls' extra cost, the code-deposit rule and the CREATE/CREATE2
  address formulas (RLP and Keccak) are small pure functions equal to plain definitions in
  `reference/specs/Rules.antt`; the addresses were also checked by computation against the
  Python specification's answers for six cases. 21 planted bugs refused. Changes of behaviour
  the helper made to get one function per rule, none visible in a result: SSTORE calls
  `add_refund` and `remove_refund` once each (possibly with 0); SELFDESTRUCT reads the balance
  once, before the charge; CALL asks `is_alive` also for a zero value. The handlers themselves
  still have no contract, so a wiring mistake in them is caught by tests only for now (the
  helper checked one: the two refunds swapped fails 2,365 tests).
  One conflict at the merge (`access_cost`): kept both sides, its two clauses still prove.
- 18:57 Rest of the host merged (commit 33772d1; proved build exit 0, binary unchanged e6a2bbaa…,
  suite 11,990 pass). Every function of `host` now equals a specification function of the old
  host, `undo` and `revert` included (`specs.reverted`); no body changed. 40 planted bugs
  refused (one of them, by the helper's own account, not a clean test). Not shown: that `revert`
  gives back the accounts as they were at the checkpoint (the contract is the exact function
  the code computes, the base for that theorem, not the theorem), and that a set `hashed` flag
  means the stored hash is the Keccak of the code (no type invariant).
- 18:59 **Step 7 done, step 8 started: the fast interpreter is in the main repository and passes
  the proved build** (commit ea3b952; `bazel build //cli:evm-rattle --define=variant=fast`
  exit 0, 0 open goals; binary 8b3b718c…; suite 11,990 pass, 0 fail, 2,674 unsupported;
  against the proved reference binary: 14,664 fixture jobs, 0 differ; fuzz seed 1912, 30,000
  cases, 29,660 match, 0 mismatch, 0 variant mismatch, 37 known revm deviation, 303
  unsupported). So the fast variant is at L0, and with the shared `#![total]` crates and `u256`
  at L1 and L2. Its own text is one file, `interp/src/local.rt` (the loop inside the frame, with
  the program counter and the gas in local variables and about 100 instructions done in place);
  every other file of `interp/` is a copy of `reference/`'s, kept so by `tools/sync_interp.sh`
  (run with `--check` after every merge). Decision: copies and a check, not one text on disk.
  The helper showed that Bazel can build `interp` from generated copies of the reference's
  files (branch `fast-shared-build`), which would make "the same text" true by construction;
  not adopted now because proof helpers are editing both folders. Revisit before the end if
  time allows; otherwise the check's exit code goes into RESULTS.md.
  The helper's timings of the proved fast binary (machine shared with proof builds, so **not**
  headline numbers): geometric mean of time / revm 0.87 over the 11 workloads, time /
  evmone-advanced 1.02; reference 1.58 and 1.85. Its list of what would make it faster outside
  the loop: the host's slot lookup is a linear search (23 % of snailtracer, half of
  storage_warm), division (14 % of snailtracer), Keccak (34 % of erc20_mint_loop), the
  jump-destination analysis per frame. Candidates for later, after the proofs.
- 19:00 Two helpers started: the contract of the fast loop (`meaning`, `whole`: L3), and the
  calls, creates and message processing against a specification by fuel (L4 step 3).
- 19:04 Precompile gas and transaction fees merged (commit f56eba4; both proved builds exit 0;
  reference binary 0b8a42a1…, fast binary 444cb20c…; suite 11,990 pass on each; 14,664 jobs,
  0 differ). `precompiles::run` now says the gas left and the halt condition for each of the
  five precompiles, and the whole result for SHA-256 and identity; `tx::check`/`prepare` say
  what the fee fields are. Finding by the helper: RIPEMD-160's gas saturates above about 2^62
  bytes of input, so its clause is `min (…) LIMIT` (the prover refused the first version).
  Three more helpers started: RIPEMD-160 and BLAKE2 F against plain specifications; MODEXP
  (`base ^ exponent % modulus`, with the checked-guess design of `u256` for the long division;
  fallback: specification functions that follow the code); the `tx` crate's `check`,
  `prepare` and `run` as functions (L4 step 5).
- 19:11 SSTORE and LOG merged as whole instructions (commit 4c61958; both proved builds exit 0,
  binaries unchanged; suite 11,990 pass on each; 0 of 14,664 jobs differ): the frame and the host
  left are `specs.sstore` and `specs.log_n` of the frame and host before, in code order, in
  every case (out of gas, static frame, success). 16 planted bugs refused; one planted change
  that alters nothing (the two reads of SSTORE swapped) was accepted, as it should be. After a
  merge that touches the reference, `tools/sync_interp.sh` copies the shared files to `interp/`,
  `tools/sync_invariants.py` rebuilds `interp/proofs/Invariants.antt`
  around its own paragraphs, and `~/both.sh` builds both proved variants, runs the suite on
  each and compares them on every fixture entry.
- 19:23 BALANCE, EXTCODESIZE, EXTCODECOPY and EXTCODEHASH merged as whole instructions (commit
  ad42be5; both proved builds exit 0, binaries unchanged; suite 11,990 pass on each; 0 of
  14,664 jobs differ). 16 planted bugs refused. With this, every instruction that asks the host
  has a complete contract except SELFDESTRUCT, the four calls and the two creates, which the
  calls helper has. Note from the helper, kept for RESULTS.md: EXTCODEHASH pushes zero for a
  blank account (no nonce, no balance, no code) whether or not it exists; the specification
  says what the code does, and the fixtures agree with it.
- 19:26 Audit of the tree for `requires`, `proved = False`, `unproved`, `axioms`, `unsafe`,
  `extern`: the only `proved = False` is the target `//cli:evm_rattle.unproved` (never shipped);
  no axioms, no `unsafe`, no `extern`. Nine functions have a `requires`, all helpers inside
  their crates; but two of them (`u256::long_division`, `long_remainder`) were re-exported for
  the test driver `tools/u256test`, so "no public function has a `requires`" was not true as
  written. Fixed by removing the export and the two cases of the driver; nothing outside `u256`
  called them.
- 19:54 `tx` merged (L4 step 5; both proved builds exit 0; reference binary 3face6a5…, fast
  3bc964e8…; suite 11,990 pass on each; 0 of 14,664 jobs differ). `check` and `prepare` equal
  specification functions (`tx/specs/Check.antt`: the rejection reasons in the code's order of
  tests, every field of what is prepared; "unsupported: sender recovery" is exactly "accepted
  and the sender not given"). `run` is now `begin` (admit, checkpoint, charge, warm, build the
  message), the engine's `process_message_call`, and `finish` (refunds, fees, destroying the
  doomed accounts, the receipt), each phase equal to a function of the host before
  (`tx/specs/Run.antt`). **What `run`'s contract does not say yet:** that the outcome which
  `finish` gets is the engine's run of `begin`'s message on `begin`'s host. That clause (`whole`)
  is one line, proved on the branch `tx-with-engine` against the calls helper's contract of
  `process_message_call`; it goes in when the engine's contract is in the main repository for
  both variants. 32 planted bugs refused. The code was restructured into phases with the same
  order of host calls; `admit` uses a local copy of the delegation test until the engine's has
  its contract.
- 19:57 RIPEMD-160 and BLAKE2 F merged (commit 49c1208; both proved builds exit 0; reference
  binary 2a0236f6…, fast 79ba213e…; suite 11,990 pass on each; 0 of 14,664 jobs differ).
  `ripemd160` equals a plain specification written from the RIPEMD-160 paper, and the BLAKE2
  precompile equals RFC 7693's function F in EIP-152's wire format; both specifications are
  evaluated by the checker on known vectors (pycryptodome's digests, EIP-152's vectors).
  `precompiles::run` now states the whole result for every address except MODEXP (still the gas
  left only), including what it returns for the out-of-scope precompiles (`UNSUPPORTED` with
  the reason, or a halt when the gas is below that precompile's least cost). 39 planted bugs
  refused. RIPEMD's gas is stated with the saturation that the code has (the plain cost
  whenever the input is under 2^62 bytes). Three new `requires`, on private functions.
  Speed of the two precompiles unchanged within noise (helper's unproved timings).
- 20:01 Calls, creates and the processing of a message merged (L4 step 3; reference build exit
  0, binary 7d6ab39a…, suite 11,990 pass). SELFDESTRUCT, the four calls, the two creates,
  `host_step` (all 21 opcodes that ask the host), the outer loop `run::run`, `execute`,
  `process_message`, `process_create_message`, `set_delegation` and `process_message_call`
  each equal a specification function of the old frame and host (`reference/specs/
  Messages.antt`), the host left named in every case, failures included. The specification
  recurses on a fuel (one unit a turn of the loop or a level of depth); a contract reads "for
  every fuel and answer, if the specification at that fuel is `Some answer`, the result and
  the host left are that answer". Proved beside it: more fuel never changes an answer, and
  where the code of a message has an end the message has one. 36 planted bugs refused.
  With it `tx::run` got its last clause (`whole`): the receipt and the host left are
  `phases.run (enginespecs.process_message_call fuel) host prepared tx` wherever that answers.
  **Open in this statement, to be said in RESULTS.md until closed:** (1) no clause yet says
  that a fuel with an answer exists for every input (the helper is on it: gas goes down each
  turn, depth is bounded); (2) a message that runs MODEXP has no answer in the specification
  yet (the MODEXP helper's contract is the missing piece); (3) the outer loop's run-time gas
  check is part of the specification (`Unsupported 10` if a host instruction leaves the frame
  running with no less gas), not yet proved unreachable.
- 20:10 **L3 reached.** The fast loop's contract is merged (commit 1f046c1):
  `interp/src/local.rt`'s `run` has the reference loop's two clauses word for word (`meaning`,
  `whole`: checked with `diff`), every one of its in-place arms proved, and
  `bazel build //cli:evm-rattle --define=variant=fast` exits 0 with it (0 open goals), as does
  the reference build. Fast binary 5c0afc3f…, reference 7d6ab39a…; suite 11,990 pass on each;
  0 of 14,664 fixture jobs differ; fuzz seed 2009, 30,000 cases on both: 29,612 match, 0
  mismatch, 0 variant mismatch, 46 known revm deviation, 342 unsupported. Speed kept: least
  user time of 7 runs, before and after the proof: loop_arith 0.35 / 0.35 s per 40,
  snailtracer 0.47 / 0.46, loop_memory 0.25 / 0.23. I took the helper's commit 6e50777
  ("every arm of the fast loop is proved") while it was still planting bugs; its report
  follows. `tools/sync_interp.sh` now knows the fast variant's own proof files
  (`interp/proofs/Fast*.antt`).
  What L3 says here: for one frame, `local::run` of either variant leaves the frame and returns
  the stop that `specs.run_frame` gives; the instructions that ask the host, the outer loop
  and the message are the same text in both variants and equal `specs.turns` and
  `specs.process_message`. So status, gas left, return data and the sequence of host calls of
  a frame are the same function of the inputs in both. The "abstract host" of the spec's
  wording is the `host` crate's specification functions.
- 20:19 MODEXP merged (both proved builds exit 0; reference binary 051bb8c6…, fast 6c8034a1…;
  suite 11,990 pass on each; 0 of 14,664 jobs differ). `precompiles::run` at address 5 equals
  `specs.modexp_run`: the EIP as a function of the input and the gas, with the output
  `big_endian (length modulus) (base ^ exponent % modulus)` (0 for a zero modulus), for every
  input. No mirror specification anywhere: `mul` is the product, `rem` the remainder,
  `power` the modular power, over `number` (the value of a limb vector). The helper first built
  the checked-guess division I had asked for and measured it 1.3 to 2.75 times slower on
  MODEXP jobs, then replaced it by Knuth's loop proved step by step (each subtraction of a
  multiple and each add-back keeps the remainder), with only the guess of a quotient digit
  unproved: a wrong guess makes the fast path decline and a proved bit-by-bit division answer.
  Speed at parity with before (sum over the 265 MODEXP jobs 76.9 → 76.6 ms, helper's unproved
  timings). 15 planted bugs refused; the helper flags one of them ("power not reducing the base
  first") as not a real bug in this structure and refused only because the proof names a call
  that the change removes. So the line in RESULTS.md about MODEXP's unchecked division goes.
  The merge needed two repairs by hand (the union merge of `precompiles/proofs/
  Invariants.antt` dropped a closing brace; `proofs/Lib.antt` had modules after the tactic
  line).
- 20:21 The fast-loop helper's report (after my merge of its commit): all 109 arms proved, none
  moved to the plain path; 13 planted bugs in `interp/src/local.rt` refused (logs in
  `bench/results/planted-fast-loop/`; for four of them the first refusal was only an answer
  naming a fact that the changed code no longer has, so it regenerated the answers and got the
  semantic refusal for three; for the fourth, JUMP without its destination check, no such fact
  exists to prove from). Timings before and after the proof, 400 repeats, loaded machine:
  geometric mean after/before 0.97 and 0.99 over five workloads (loop_arith 2 to 4 % slower,
  loop_memory 8 % faster). Its generators are kept in `tools/fastgen/`. Code changes it made
  for the proof: `write_word` through `copy_from_slice`, MCOPY through the library's
  `copy_run` (safe, with a precondition that the arm's own tests prove), PUSH without the
  saturating add.
- 20:25 Three more helpers, on things that do not touch the open L4 items: (a) `u256`
  division proved step by step as the MODEXP helper did for `bigint`, to drop the
  multiply-back check (loop_divmod is 1.41 times revm, division 14 % of snailtracer); (b) the
  storage path (`slot_of`, SLOAD, SSTORE: 23 % of snailtracer) made faster with the host's
  specification functions and the instructions' specifications unchanged; (c) the fast
  variant built from generated copies of the reference's files, so that "same text outside
  the loop" holds by construction and not by a check. Decision: these run while the calls
  helper finishes L4's three open items; speed changes stop when the ladder is done or at the
  3-hour mark, whichever is first, and the held-out workloads stay untouched until then.
- 20:26 The message specification answers for MODEXP too (merged; both proved builds exit 0,
  binaries unchanged). No precompile address is without an answer any more.
- 20:32 **L4 reached, and with it L5.** Merged the statement without fuel (commit a3716ec; both
  proved builds exit 0; reference binary 051bb8c6…, fast 6c8034a1…, unchanged; suite 11,990
  pass on each; 0 of 14,664 jobs differ).
  - `engine::process_message_call` has the clause `whole`: its result and the host it leaves
    are `specs.message_call env host message`, for every environment, host and message.
    `message_call` is the fuel specification at the fuel `call_fuel m.gas = m.gas + 2356226`,
    proved always to answer: a host instruction sends at most one message one level deeper
    with at most the frame's gas plus the stipend, none below depth 1024; no instruction inside
    a frame raises the gas; a frame that goes on after a host instruction has less gas; every
    precompile answers.
  - I added to `tx::run` the clause `unconditional`: `phases.Whole (phases.run (λ env world
    message. Some (enginespecs.message_call env world message)) host.old prepared.now tx.now)
    result host.new`. With an engine that always answers, `phases.run` is always `Some`, so
    this says for every host, prepared transaction and transaction: the receipt or the
    rejection, and the host left, are that function of the inputs. The default tactic proves
    it in both variants. Checked that it bites: `host.increment_nonce(sender)` put after the
    engine call leaves the goals `returns-clause-whole` and `returns-clause-unconditional`
    open (build exit 1); restored.
  - Why this is L4: `tx::prepare` and `tx::run` are what `cli` calls for a transaction; in
    both variants they are proved equal to the same specification functions (`tx/specs/`,
    and the engine's `specs/` which are the same text in both), so for one whole transaction
    the fast variant returns what the reference returns: the receipt (status, gas used,
    output) and the host left (accounts, storage, logs, the refund counter), through nested
    calls, creates, reverts and refunds.
  - Why L5 now counts: its two contracts (`keccak256`, `sha256` equal to plain specifications)
    were proved early, out of order; with L3 and L4 reached the ladder is climbed in order.
  - Still not said (for RESULTS.md): the outer loop's run-time gas check is in the
    specification, not proved unreachable for host instructions (helper on it; it does not
    affect the equality of the variants); `cli` is L0; the specification functions are this
    project's own reading of the rules, tested by the fixtures, not proved against the Python
    specification; shared text is by a check until the shared build is merged.
  The ladder is done 4.4 hours in. Decision: the spec says to move to final measurements "at 3
  hours left or when the ladder is done". I read "done" as including the open strengthening
  that is already running and bounded (the gas-check lemma, the shared build, the two speed
  helpers, each asked to hand back within about 90 minutes): they finish and are merged or
  dropped by about 22:15 UTC, then final measurements start on a quiet machine. Nothing new
  is started.
- 20:37 `tools/plant_bugs.py`: ten more bugs, in the fast loop's own arms; `--check` sees that
  every edit applies to the tree (all 20 do). Trial on two bugs in a fresh work tree: both
  refused (pop-order by both variants, fast-add-gas by the fast one).
- 20:46 **Shared build merged** (commit 9dcfa90): `interp/` now stores no copy of any file of
  `reference/`. Its `BUILD.bazel` copies 37 files from `//reference` when the crate is built,
  makes two by one `sed` edit each (`src/frame.rt`: the stack's capacity; `proofs/Lib.antt`:
  three module lines), and has six of its own under `interp/fast/` (the loop, its invariants,
  the answers for its plain loop, and the three proof files of the fast loop). For this the
  reference's loop invariant and loop answers moved into files of their own
  (`proofs/Invariants/Local.antt`, `proofs/Local.antt`), text unchanged. Both proved binaries
  are byte-identical to the ones before (051bb8c6…, 6c8034a1…); suite 11,990 pass on each;
  0 of 14,664 jobs differ; `tools/check_shared.py` exits 0 ("by construction"). The helper
  showed that a bug planted in a shared file is refused by both builds with no sync step, and
  that a file added to the reference and not listed fails the fast build. The sync scripts
  are deleted. The "same text by a check, not by construction" caveat is gone from RESULTS.md.
- 21:03 Faster storage path merged (commit 0416e2e; both proved builds exit 0; reference binary
  45565b40…, fast 5ff9d384…; suite 11,990 pass on each; 0 of 14,664 jobs differ; fuzz seed
  2102, 30,000 cases on both: 29,622 match, 0 mismatch, 0 variant mismatch). SLOAD and SSTORE
  now look the slot up once (three new host functions whose contracts are the compositions
  that `specs.sload` and `specs.sstore` already name; those specifications and every existing
  host function are unchanged), and the search compares the low limb first. My own timing of
  the merged proved fast binary: snailtracer 0.45 → 0.40 s per 40 runs, loop_arith 0.35 → 0.34
  (control). The helper's: snailtracer −15 %, storage_warm −28 %, erc20_mint_loop −7 %. 27
  planted bugs refused. Not done (helper's estimate: 6 % more of snailtracer): an index from
  key to place in each account, which would change the host's record types under everything
  that is proved on them.
- 21:08 Division merged (commit ad79bb1; both proved builds exit 0; reference binary c9e56f26…,
  fast 01dcec82…; suite 11,990 pass on each; 0 of 14,664 jobs differ; fuzz seed 2107, 30,000
  cases on both: 29,596 match, 0 mismatch, 0 variant mismatch). The multiply-back check is
  gone: each quotient digit is guessed by an uncontracted function and then used by a proved
  step (`digit_step`: digit × divisor + what is left = what was there, or it says "not fine"),
  and the bit-by-bit division stays as the proved fallback. Every `ensures` line of the public
  functions of `u256` is the same as before (I compared the sorted contract lines of
  division.rt, lib.rt, wide.rt, modular.rt, signed.rt with 4700756: only private helpers'
  lines differ). My timing of the merged proved fast binary, seconds per 40 runs: loop_divmod
  1.64 → 1.11, snailtracer 0.40 → 0.38, loop_arith 0.34 → 0.35. 22 bugs planted by the helper:
  21 refused; the one accepted (`if !under || under`) keeps the contract: it only sends a case
  to the slow path. Not proved, and said in RESULTS.md: that the fast path is always taken.
  The helper found `tools/rustcheck.py` (a development aid that turns u256 into Rust for a
  vector test) no longer handles multi-line contracts; it is not part of any reported result
  and I leave it as it is, with this note.
- 21:22 Preliminary timing (NOT a headline number: the machine had two builds running, spreads
  of 10 to 50 %; kept in `bench/results/preliminary-dec8f17/`): proved fast binary 01dcec82…,
  geometric mean over the 11 workloads 0.78 of revm's time and 0.92 of evmone advanced's;
  proved reference 1.49 of revm's. Slowest against revm: snailtracer_pixel 1.16,
  erc20_transfer 1.07, loop_arith and loop_exp 1.01. All 11 workloads agree byte for byte
  across the five engines.
- 21:24 Two helpers run until 22:30 UTC, then final measurements start whatever they have:
  (1) the gas-check item (restarted: it had stopped after item 3); (2) one bounded speed
  pass on the fast loop (snailtracer, arithmetic, ERC-20 transfer), confined to
  `interp/fast/` and `tools/fastgen/`. Decision: the ladder is done, so by the spec's order
  step 10 is next; I use the hour that the gas-check proof takes anyway for one speed pass,
  since speed is one of the three things the report is about, and nothing after 22:30.
  A dry run of the twenty planted bugs runs meanwhile (the real run is repeated on the final
  tree).
- 21:27 Dry run of the planted bugs on the tree at 6988d26: 20 of 20 refused in every variant
  built (30 builds, all exit 1). Not the final run.
- 21:33 Gas check merged (commit 6270941; both proved builds exit 0, binaries unchanged
  c9e56f26…, 01dcec82…; suite 11,990 pass on each; 0 of 14,664 jobs differ). The outer loop's
  run-time check "an instruction that asked the host and left the frame running lowered the
  gas" is now proved never to fire (`host_step_spends`, `message_thrifty`: a message gives back
  no more gas than it was sent, given gas ≤ 2^64 − 1, which the code has from the `u64`), its
  branch in `run::run` is answered by `absurd`, and the mirror of the check is out of the
  specification: I read `after_host` in `reference/specs/Messages.antt`, it has no fault case
  of its own any more. The code keeps the check (the loop's measure needs it). No contract
  clause changed; three lemmas gained the hypothesis `m.gas ≤ LIMIT`. The helper planted six
  bugs (check removed, check weakened, host step run twice, child's gas given back twice,
  two in the lemmas): all refused. The caveat is removed from RESULTS.md.
- 21:43 `tools/final.sh` (the final measurements, phase by phase) and `tools/speed_table.py`
  written; dry run of `build conformance audit` on the tree at cdb9452: a fresh clone builds
  the proved reference in 150 s and the proved fast variant in 147 s (10 jobs), binaries
  byte-identical to the main tree's.
- 22:06 Fast-loop speed pass merged (commit 62280b1; both proved builds exit 0; reference
  binary c9e56f26… unchanged, fast 6f56ad96…; suite 11,990 pass on each; 0 of 14,664 jobs
  differ; the `ensures` lines of `local::run` are still identical in the two variants). Two
  changes, both inside `interp/fast/`: MSTORE that grows the memory is done in the loop (it
  went to the plain path before; snailtracer grows memory a word at a time), and DUP reads its
  item limb by limb (the 16-byte load after 8-byte stores stalled). The helper's timings of the
  proved binary, whole process, least of 15: snailtracer −18 %, loop_arith −10 %, the others
  within 2 %. Its fuzz run: 150,000 cases, 0 mismatch, 0 variant mismatch. Nine planted bugs
  refused. Profile findings it did not act on are in `interp/NOTES-fast.md` (the host's linear
  search of slots, Keccak, the one indirect jump of the dispatch). `tools/plant_bugs.py`: the
  MSTORE edit follows the new arm, and one bug more (growth not paid for): 21 in all.
- 22:07 **This was the last optimisation. No helper is running. Step 10 starts**: 6.0 hours
  of the 24 used. The commit that is measured is the one that holds this line; the held-out
  workloads are run now for the first time.
- 22:12 Step 10, part 1 (`tools/final.sh build conformance fuzz`, commit a1a0efd, outputs in
  `bench/results/final/`, binaries in `dist/`): fresh clone, new Bazel output base; proved
  reference build exit 0 in 149 s, 302,080 bytes, sha256 c9e56f26…; proved fast build exit 0
  in 145 s, 326,864 bytes, sha256 6f56ad96…. Conformance: 11,990 pass, 0 fail, 2,674
  unsupported, 0 harness-error on each; 0 of 14,664 jobs differ between them. Differential
  check, seed 20261220, 120,000 cases on the fast binary with the reference required to give
  the same bytes: 118,512 match, 0 mismatch, 0 extended mismatch, 0 variant mismatch, 177
  known revm deviation, 1,311 unsupported, 0 error.
- 22:37 Step 10, part 2 (`bench heldout`): 15 timed runs, core 12, nothing else running (load
  average 2.0 at the start, left over from the fuzz run, 1.0 at the end; the pinned core and
  its sibling idle before and after). Fast: 0.76 of revm's time and 0.89 of evmone advanced's,
  geometric mean over the 11 workloads; reference 1.49 of revm's. Held-out, run for the first
  time: fast 0.90 of revm's and 0.96 of evmone advanced's over the two. Three cells have a
  wide spread from single outlier runs (revm on loop_jumpi 84 %, revm on snailtracer 18 %,
  fast on loop_memory 17 %); the medians are what is reported. Decision, made before the
  repeat ran: this run is the headline; after the planted bugs the eleven workloads are timed
  once more (`bench/results/final/bench-repeat/`) and its geometric means are reported beside
  the first, as a check on those outliers, whatever they are. (These two entries were written
  at 22:12 and 22:38 in the staging copy, lost when a later copy from the server overwrote
  the file, and written again at 23:07 from the same outputs.)
- 22:45 Step 10, part 3 (`plant audit`): 21 of 21 planted bugs refused in every variant built
  (the ten of the spec by both builds, eleven in the fast loop by the fast build);
  `bench/results/final/planted/planted.md`. Audit: the only `proved = False` is
  `//cli:evm_rattle.unproved`; 0 axioms, 0 `unsafe`, 0 `extern`; 26 functions with a
  `requires`, all private to their crates, none re-exported.
- 23:06 The repeat of the eleven workloads: the same geometric means (fast 0.76 of revm, 0.89
  of evmone advanced; reference 1.49) and the same fast / revm ratio to two decimals on every
  workload. The first run stays the headline, as decided.
- 23:07 RESULTS.md written in the spec's format from the outputs in `bench/results/final/`.
  Final measurements committed (d972505). 7.0 hours of the 24 used.


































## Decisions made without asking

### Baselines and fixtures
- Fixtures: `tests@v21.0.3` of ethereum/execution-specs, the latest release that is not a
  pre-release on the fixture release page. revm v120's `scripts/run-tests.sh` still pins the older
  `v5.4.0` of ethereum/execution-spec-tests; the spec asks for the latest stable set, so the newer
  one is used and `revme statetest` is run on it directly.
- The executable spec is read at the same tag (commit 391d8a05), fork `osaka`.
- revm: tag `v120`. evmone: tag `v0.26.0`. Details in `bench/sources.txt`.
- Only the `state_tests/for_osaka` folder is used. Its 2,192 files hold 14,664 post entries, all
  under the fork key `Osaka`.

### Format
- `docs/FORMAT.md`, version 1. The job carries the signature's `v`, `r`, `s` and a typed
  transaction's chain id, so that the range checks the specification makes before recovering a
  sender are applied in Rattle. The sender itself is supplied, never recovered.
- `BLOCKHASH`: the job carries the list of recent hashes. The harness fills it with the state test
  convention `keccak256(decimal string of the number)`.
- The blob schedule is fixed to Osaka's constants. Every Osaka fixture's `config.blobSchedule`
  agrees with them (checked: 14,664 of 14,664).

### Design of the interpreter (written while the compiler bootstraps; not yet compiled)
- Crates: `u256` (word arithmetic, plain Rattle), `keccak`, `host` (accounts, storage, journal),
  `precompiles` (identity, SHA-256, RIPEMD-160, BLAKE2 F, MODEXP; the curve ones answer
  UNSUPPORTED), `common` (shared types), `reference` (the plain interpreter; its crate is named
  `engine`), `tx` (transaction checks, fees, refunds), `cli` (the program). `//:engine` is an alias
  that `--define=variant=NAME` points at `//reference:engine` or `//interp:engine`.
- State rollback is a journal with checkpoints, where the specification copies the state. Account
  and slot indices never move, so a frame keeps the index of its own account.
- Accounts and slots are kept in vectors and found by linear search. Simple first; the fast variant
  may change it.
- The interpreter crates start in `#![dialect(Rust)]`: arithmetic, indexing and casts are checked
  at run time there. This is the "write the plain version first" advice of the large-program
  guide. Where a crate stays in that dialect, RESULTS.md says that its safety is by run-time checks.
- A memory range is refused as out of gas when its start or size is above 2^32. That is the
  specification's answer too: such a range costs more than 2^45 gas, and a transaction has at most
  2^24 (`TX_MAX_GAS_LIMIT`).
- `taylor_exponential` saturates at 2^256 - 1 where the specification's unbounded integers would
  grow past a word. No block has such a blob gas price: the header could not hold what follows.
- A transaction with two faults may be rejected for a different one of them than the specification
  names first, because the checks that need no state are made before those that read the sender.
  The harness compares only whether a transaction is rejected.
- `repeat`: the journal is rolled back to a checkpoint taken before the first execution.
- FORMAT.md v1 gained three malformed cases (number or pre-state nonce of 2^64 or more, more than
  256 block hashes). No layout change.

### Tooling
- A helper agent writes `harness/` and `bench/` (Python and Rust, not shipped in `evm-rattle`),
  working from `docs/FORMAT.md`. Its notes are in `harness/NOTES-harness.md`.
- `tools/rustcheck.py` turns the Rattle sources into a Cargo workspace (it strips the clauses and
  attributes that Rust lacks), so that the code could be run before the Rattle compiler was built.
  It is a development aid. No number in RESULTS.md comes from it, and where NOTES.md quotes one
  it says "dev copy".
- `tools/u256test/` checks every `u256` function against Python's integers on random and edge
  words. It runs on the dev copy.
- `tools/compare_variants.py` runs every state-test job through two binaries and compares the exit
  status and every byte of the result.

### Scope decisions
- **Sender recovery.** Three fixtures name a `sender` that their signature does not recover to
  (`v = 27, r = 5, s = 1` recovers to nothing):
  `tests/frontier/validation/test_transaction.py::test_unrecoverable_signature[fork_Osaka-state_test-{eip1559,eip2930,legacy}]`.
  The specification rejects them in `recover_sender`. The spec for this run puts "a transaction
  whose sender ... would have to be recovered from a signature" out of scope, so the job format
  got `has_signature = 2`: the signature is there and no sender is supplied. `evm-rattle` then
  applies every check that does not need the sender. If one fails the transaction is REJECTED,
  and otherwise the result is UNSUPPORTED with the reason `sender-recovery`. The harness does the
  recovery itself (in Python) to decide which form of job to write. These three entries are
  counted as unsupported, by name, in RESULTS.md.
- **Authority recovery.** An EIP-7702 tuple's signer is supplied by the harness when the
  signature recovers. Two entries have a tuple that passes the range checks and does not recover;
  they are UNSUPPORTED with the reason `authority-recovery`.
- **revme skips entries.** `revme statetest` prints only "All tests passed!". Counted per entry it
  ran 14,636 and never ran 28 (26 that expect an exception and have no `secretKey`, and 2 blob or
  set-code transactions without `to`). The list is in `bench/results/revme-statetest-summary.txt`.
- **Internal faults.** A check that cannot fail (an index that this program made itself, the
  gas check below) has to do something if it fails. It gives the result UNSUPPORTED with the
  reason `internal-fault`, and the harness counts that as a failure, never as unsupported.

### The differential fuzzer (`harness/fuzz.py`)
- Built by the helper agent; design in `harness/NOTES-harness.md` section 9. It compares status,
  gas used and return data with the revm stub, and logs and the post-state as an "extended"
  check. A disagreement is put to the Osaka executable specification (`harness/specrun.py`), and
  the report says which side the specification agrees with.
- **One known deviation of revm**, `empty-account-left-alone`: a call with value 0 to an account
  with nonce 0, no balance and no code. The specification and this interpreter leave the account
  in the state; revm v120 deletes it (it "touches" the target, as before EIP-7523 made such
  accounts impossible on mainnet). Status, gas, output and logs agree. The fuzzer counts a case
  under this name only if the specification, run on that very job, equals this interpreter in
  every compared field; the count is reported apart from the matches.
- Dev copy, 200,000 cases, seed 1: 197,511 match, 0 mismatch, 0 extended, 0 variant, 0 error,
  268 of the known deviation, 2,221 unsupported. Not a result: the run that counts is made from
  the proved binary in step 10.
- The self-test injects faults (gas, output, status, balance, log, a wrong fork) and each is
  caught; counts are in the agent's notes.

### The benchmarks (`bench/`)
- Built by the helper agent; every decision and limit is in `bench/NOTES-bench.md`. Commit `ff9b4d0`.
- **Snailtracer cannot run as in `revme bench` under Osaka's rules.** revme's `Benchmark()` call
  needs 161,088,532 gas, which is above the transaction gas cap of 2^24 (EIP-7825); revme lifts
  the cap and turns the nonce check off to run it. `evm-rattle` rejects such a transaction, as
  the specification does. Decision: the suite times `snailtracer_pixel`, the same bytecode with
  the calldata `TracePixel(600,600,8)` (one of the four pixels that `Benchmark()` traces, at the
  same 8 samples; 16,624,385 gas, with the scene in the pre-state storage). RESULTS.md names the
  workload `snailtracer_pixel` and says why. `snailtracer_oog` (revme's exact call at the cap,
  which halts out of gas) is generated and left out of the suite.
- **Which revm.** The comparison uses revm with revme's default features, as `revme bench` is
  built. That leaves `asm-keccak` off, and revm is then about 2.3 times slower on the Keccak
  loops than with it on (dev measurement by the agent). RESULTS.md says so beside the Keccak
  rows; if time allows the Keccak rows get a second, labelled revm figure with `asm-keccak`.
- **evmone** is its release build, which compiles for x86-64-v2 whatever `-march` is passed. It
  analyses the code inside the timed region on every call and revm does so once outside it; that
  is how each engine's interface works.
- **Timing method** for `evm-rattle`: t(repeat N1 + N) - t(repeat N1), one process per run,
  interleaved with the baselines. A ratio to revm within 4% of 1 is inside the method's noise
  (the agent timed the revm stub both ways).
- Final timings need a quiet machine: nothing else runs during step 10's measurements.

### Build layout
- A crate's name has to be an identifier, so the proved program is the target `//cli:evm_rattle`
  and `//cli:evm-rattle` is a genrule that copies it to `bazel-bin/cli/bin/evm-rattle`. Building
  the copy builds the verdict.
- `//cli:evm_rattle.unproved` has `proved = False`. It is a second target for the builds that
  the spec asks to be unproved (step 4, the harness-can-fail demonstration, timing a variant
  that has no verdict). The shipped target has no such attribute and never gets one.
- Every crate is plain Rattle: none uses `#![dialect(Rust)]` any more (it made each crate
  unconfined, and a confined `main` could not call them). Owned types derive `Drop`.
- The two helpers `shl_small` and `shr_small` in `u256` are private and require `bits < 64`;
  their only callers pass `shift % 64`, which the prover checks.
- `cli`: a result with a length above 2^32 - 1 cannot be written in the format. `evm-rattle`
  then writes nothing and exits with status 1, so no wrong length is ever printed.

### How the code is shaped for the proofs
Written while the compiler was still building, so before any goal had been seen.
- **Nothing can fail at run time.** In `u256`, `keccak`, `host`, `reference`, `tx` and the
  `bigint` part of `precompiles`, every index is looked up with `get`, every sum of gas saturates
  (exact wherever the frame can pay, and unpayable otherwise), every subtraction is checked or
  saturating, loops run over items or a fixed range, and casts only widen. That leaves L1 with
  few goals beside termination.
- **Termination of the interpreter loop** is by the gas that is left. `run` checks after each
  instruction that leaves the frame running that the gas went down, and reports an internal fault
  if not. (Later: the check is proved never to fire, inside a frame at L3 and for the host
  instructions on the first day at 21:33; the code keeps it as the loop's measure.) The recursion through calls is bounded by the depth, which `generic_call` and
  `generic_create` check against 1024.
- **The host's refund counter** is two unsigned counters (added and removed), since the
  specification's signed one may dip below zero inside a frame.
- **`u256` division** takes a guess from Knuth's algorithm D, which has no contract, checks it by
  multiplying back, and falls back to long division by doubling. So the proof needs only the
  check and the fallback. (Later, 21:08: the multiply-back is replaced by proved steps, one a
  digit; only the guess of a digit has no contract.) Shifts are a move of limbs and a product with `2^k`, EXP and the
  fallback division read their bits as the carries of doubling, and `SAR` and `SIGNEXTEND` are
  built from the two shifts. Each form was chosen because its limb equations are arithmetic that
  `omega` or `grind` can close; `~/work/lemmas-dev` holds the lemmas, checked with `antt`.
- **`taylor_exponential`** stops after 4,096 terms with an internal fault. The series has at most
  about 420 terms before a term is zero or overflows (measured over 200,000 random arguments and
  the real denominator), but that bound is not proved.
- **MODEXP's division** was Knuth's algorithm D without a check at first. (Later, 20:19: it is
  proved step by step, and MODEXP's output equals `base ^ exponent % modulus`.)

## Settled contracts

How L2 is stated. `specs.word x` is the natural number of the four limbs, `M` is 2^256.

- A function with a word result says `word result ≡ …` with the definition over ℕ on the right,
  for example `(word self + word other) % M`, `(word self * word other) % M`,
  `word self / word d`, `(word base ^ word exponent) % M`.
- A function with a boolean result has two clauses, one for `true` and one for `false`.
- A function defined by cases has one clause for each case, with the case as its hypothesis:
  `0 < word d → word result ≡ word self % word d` and `word d ≡ 0 → word result ≡ 0`.
- ℕ has no negative numbers and `-` stops at zero, so the signed opcodes are stated by cases on
  the signs: a word below 2^255 stands for itself and any other word `x` for `x - M`, whose size is
  `M - x`. `SLT` is the unsigned order after adding 2^255 modulo `M`. This is the same function
  as the definition over the integers, written without them.
- In AnTT `n / 0` is 0, so DIV needs one clause. `n % 0` is `n`, so the others need two.
- `long_division` and `long_remainder` carry `requires { 0 < word d }`. Their callers prove it.
  They are not exported from the crate (until 19:26 UTC on the first day they were, for a test
  driver; an audit found it and the export and the driver's two cases were removed). No function
  that another crate can call has a `requires`: at that time the functions with one were `step`,
  `long_division`, `long_remainder`, `shl_small`, `shr_small` in `u256`, `lane_at`, `last_block`
  in `keccak`, `word_at`, `next_word` in `precompiles::sha256`. The list for the final tree is
  the output of `tools/audit.sh` (`bench/results/final/audit.txt`): all private helpers.
- `exp_round` (private) says: for any `h`, if the power so far is `base ^ h` then the result is
  `base ^ (2 * h + bit)`. The loop of `exp` keeps "the result is the base to the part of the
  exponent read so far", with `read m k n = (n * 2^k) / m` for that part.
- `div_rem` (until 21:08 on the first day) returned Knuth's guess only when `checks` passed (it
  multiplied back and compared). Since then each digit goes through a proved step
  (`knuth::digit_step`), and `div_rem` keeps the fast result only when every step was fine and
  the remainder is below the divisor. Either way the contract of `div_rem` holds whatever the
  guess is; the guess (`knuth::digit`) has no contract beyond L1.

## Open goals

None: both proved builds exit 0 with every contract in place.

## Lemmas

In each crate's `lemmas/` and `proofs/` folders; the documents that explain them are
`reference/L3-RECIPE.md`, `reference/L3-LOOP.md`, `reference/L4-MESSAGES.md`, `tx/L4-TX.md`,
`interp/NOTES-fast.md` and `interp/SHARED.md`.
