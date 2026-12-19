# Notes on the fast interpreter (interp/)

Times are UTC from `date` on the server (2026-12-19). The work was done in the copy
`~/work/evm-rattle-fast`. Timings named "quick" are from `~/work/scratch/fast/t.py` (one process per
run, `repeat` 200 minus `repeat` 20, minimum of 3 to 5 interleaved runs, pinned to core 13, machine
shared with other proof builds). They rank variants; they are not results.

## What the crate is now ("v4")

- `src/lib.rt`, `address.rt`, `ops.rt`, `system.rt`, `specs/*`, `proofs/*` but `Invariants.antt`:
  byte-identical to `reference/`. `#![total]` is kept, and the crate has every contract of the
  reference's frame primitives and instructions.
- `src/frame.rt`: the reference's, but `stack: Vec::with_capacity(1024)` in `Frame::new` (and one
  line of comment). Its contract `result ≡ specs.fresh code.now gas target` is proved by the same
  tactic, with no answer written.
- `proofs/Invariants.antt`: the reference's, but the record of `run`'s loop:
  `run-run = record { steps = λ _. Unit {0}; steps-measure = λ now. now.gas }`.
- `tools/sync_interp.sh` (extended) copies all of those from `reference/` and writes the two
  one-line differences; `--check` reports any other difference.
- `src/run.rt`: the only file of its own. One function `run` with one loop `'steps`:
  - the program counter and the gas that is left are in locals `pc` and `gas`;
  - an arm for each common instruction. An arm first looks whether the instruction completes
    (operands on the stack, gas, room for the result, a valid destination, memory that already
    covers the range, PUSH data inside the code). If so it does the whole instruction and
    `continue`s. If not it has changed nothing and falls out of the `match`;
  - after the `match`: `frame.pc = pc; frame.gas_left = gas; ops::step(frame, host, env, message,
    op)?;` then the reference loop's two tests (`running`, and the run-time check that the gas went
    down), then `pc = frame.pc; gas = frame.gas_left`. That is the path of every instruction
    without an arm and of every case that an arm leaves out, errors included. So no arm reports
    an error, and every error is found by the reference handler on the reference's frame;
  - when the code ends, the locals are written back and `run` gives `Ok(())`.
  The loop's measure is the local `gas`: the tactic proves that every arm lowers it (the test
  `gas >= cost` is in the arm), so the arms have no run-time gas-went-down check.

  For the split into `local::run` (no host) and the outer loop: the change is in the six lines
  after the `match` (`ops::local` in place of `ops::step`, and before it
  `if ops::asks_host(op) { write back; return Ok(Stop::Host(op)) }`). Entering the loop costs two
  loads (`pc`, `gas`) and the slice of the code.

### Instructions with an arm (and the case that the arm takes)

Every arm also needs the gas of the instruction.

- two operands, one result (2 <= stack length <= 1025): ADD 01, MUL 02, SUB 03, DIV 04, SDIV 05,
  MOD 06, SMOD 07, SIGNEXTEND 0b, LT 10, GT 11, SLT 12, SGT 13, EQ 14, AND 16, OR 17, XOR 18,
  BYTE 1a, SHL 1b, SHR 1c, SAR 1d.
- three operands (3 <= length <= 1026): ADDMOD 08, MULMOD 09.
- one operand (1 <= length <= 1024): ISZERO 15, NOT 19, CLZ 1e.
- no operand (length < 1024): ADDRESS 30, CALLER 33, CALLVALUE 34, CALLDATASIZE 36, CODESIZE 38,
  RETURNDATASIZE 3d, PC 58, MSIZE 59, GAS 5a, PUSH0 5f.
- CALLDATALOAD 35: the whole word is inside the data.
- POP 50, JUMPDEST 5b.
- MLOAD 51, MSTORE 52, MSTORE8 53: `frame.size_with(len, start, size) == len`, that is, the memory
  does not grow, so the reference's extension cost is 0 (`extension_cost`'s contract `none`).
- MCOPY 5e: size not 0, both ranges inside the memory. `copy_within` in place of the reference's
  read into a buffer and write.
- JUMP 56: the destination is valid. JUMPI 57: the condition is zero, or the destination is valid.
- PUSH1 60, PUSH2..PUSH32 61..7f (one arm each): the code holds all of the data.
- DUP1..DUP16 80..8f (one arm each): depth < length < 1024.
- SWAP1..SWAP16 90..9f (one arm each): depth < length.

The bounds on the stack length are the cases in which the reference's `push` after its pops
succeeds; with them "the reference handler succeeds" needs no invariant about the stack's length.

### Where an arm's text is not the reference handler's text

- Operands are read where they lie and the result is written over the deepest one, then the
  others are popped; the reference pops all and pushes.
- `pc += 1` (the tactic proves no overflow from `code.get(pc)` being `Some`) for `advance(1)`.
- MLOAD, CALLDATALOAD: `first_chunk::<32>()` and `U256::from_be_bytes`, for a `Vec` and
  `from_be_slice`. MSTORE: `to_be_bytes()` into `first_chunk_mut::<32>()`. MSTORE8:
  `(value.w0 % 256) as u8`.
- PUSH1: `U256::from_u64(byte)`. PUSH2..32 (`immediate`): where the code has 32 bytes that end at
  the end of the data, they are read with `from_be_bytes` and the low `count` bytes kept
  (`low_bytes` on each limb); in the first 32 bytes of the code, `early` calls `from_be_slice` on
  the data, as the reference does. To state: `immediate code end count ≡ from_be_slice
  (code[end - count .. end])`.
- SWAP reads the top word through `limbs`: `word.add(U256::from_u64(black_box(0)))`, which is the
  word (`black_box` has `ensures { result ≡ value }`). See the log for why.
- MCOPY: `copy` gives the gas that is left, and the arm has a run-time check
  `if left >= gas { return Err(fault()) }` (it can't be: the cost is at least 3). This is the one
  defensive branch in `run.rt` that the reference does not have.

## Log

- 16:32 **L0 and L1 for the fast variant** (commit b4c0ba7, "v1"). `frame.rt` and `run.rt` in
  checked style; `auto` closes every goal. Planted bug (an unchecked `frame.stack[at]`): the
  proved build fails with 1 open goal, so the verdict is real. Conformance, variant comparison
  and a 100,000-case fuzz run passed on that proved binary.
- 16:50 "v2": one function `burst` with `pc` and `gas` in locals, arms that reported their own
  errors. Proved, all checks passed. Not kept at the time (the main session then asked for the
  reference's frame at every instruction boundary). Saved as `~/work/scratch/fast/run.v2-burst.rt`.
- 17:00 to 17:50 "v3" (tag `fast-v3-fallback`, commit c66471a): `frame.pc` and `frame.gas_left`
  updated by every instruction; small functions that either do the whole instruction or change
  nothing; everything else to `ops::step`. Proved, all three checks passed (proved binary
  `p3j`). run_bench of its predecessor `p3h` (no MCOPY arm, no SWAP limb read), geometric mean
  of time against evmone-advanced: fast 1.23, reference 1.81, revm 1.17.
  Quick timings then, ms per execution (v1 / v2 / v3): loop_jumpi 7.7 / 6.2 / 8.3;
  snailtracer_pixel 11.5 / 10.2 / 11.8; erc20_mint_loop 3.35 / 2.95 / 3.5; loop_arith 9.9 / 11.1 /
  10.8; loop_memory 13.2 / 10.8 / 8.8 (MCOPY arm).
  - Jump destinations as a bitmap (`Vec<u64>`) against the reference's `Vec<bool>`, same `run.rt`:
    no gain (erc20_transfer 0.0043 against 0.0042, the rest within noise). `Vec<bool>` kept.
- 17:52 The main session withdrew "the reference's frame at every instruction boundary" and
  asked for the fastest design, rebased on the main repository. Copy rebased with
  `rsync -a --exclude "bazel-*" --exclude .git --exclude interp` from `~/work/evm-rattle` at
  42a0510; `interp` given the reference's specs, proofs and sources.
- 17:55 "v4": v3's rule (an arm does all or nothing; errors to `ops::step`) with v2's locals.
  First proved build passed with no change to a proof file but the loop record. Quick timings
  (v3 `p3j` / v4 first `p4a`; `p3j` has the older `u256`): loop_arith 10.8 / 9.6; loop_jumpi 8.5 /
  6.3; snailtracer_pixel 11.9 / 10.7; erc20_mint_loop 3.5 / 3.2; loop_memory 8.8 / 8.3.
- 18:06 One arm for each PUSH, DUP and SWAP instead of arms for ranges: the compiler then makes one
  jump table for 00..9f (ranges gave a chain of up to six compares before DUP and SWAP), and the
  count or depth is a constant in the arm. `early` (the byte-wise PUSH reading) kept out of line
  with `#[inline(never)]`: `run` is 24 KB with it and 40 KB without. Quick timings (`p4a` / `p4h`,
  quiet machine): loop_arith 9.5 / 8.7; loop_jumpi 6.3 / 5.5; loop_memory 8.0 / 6.1;
  erc20_mint_loop 3.17 / 2.92; snailtracer_pixel 10.7 / 11.0. Kept (`p4h`, commit f002137).
- Copies of a word and the processor's store forwarding. An arithmetic arm writes its result as
  four 8-byte stores; the compiler copies a `U256` with 16- or 32-byte loads, which can't be
  forwarded from those stores. Samples pile up on such loads (DUP after arithmetic, AND after
  PUSH). Measured:
  - SWAP's top word read through a carry chain (`limbs`): loop_arith 11.2 -> 9.0 with the split
    arms (11.9 -> 10.7 in v3), nothing else moves. Kept.
  - The same for DUP1 and for the top operand of AND/OR/XOR: no change anywhere (within 2%).
    Not kept.
  - The same for every DUP, or for every DUP and both words of SWAP: loop_jumpi 6.3 -> 7.0 and
    8.8, snailtracer_pixel 10.7 -> 11.4 and 13.6. Not kept.
- Helpers that give the operands as an `Option` (`two`, `one`) against the tests written in the
  arm: 1% (the `Option` goes through the stack frame). The tests are in the arm.
- 18:16 The BUILD question: see "One text for the shared files" below.

## One text for the shared files

Tried in the copy and then put back (the files are still copies, checked by
`tools/sync_interp.sh --check`):

- Labels of `//reference` files in `srcs`/`specs`/`proofs`/`root` of `//interp:engine`: no. The
  compiler looks for a module next to the root file (`can't read reference/src/frame.rt`).
- Generated copies under another folder (`g/src`, `g/specs`, `g/proofs`): the sources compile, but
  the specs are not found (`module Rattle.engine.specs has no destinations`): a spec file's module
  name comes from its path under the package.
- Generated copies at the package's own `src/`, `specs/`, `proofs/` paths: **works**. `interp/`
  then holds only `BUILD.bazel`, `fast/run.rt` and `fast/Invariants.antt`; one `genrule` for each
  shared file (`cp`), one with `sed` that makes `src/frame.rt` from `//reference:src/frame.rt`,
  and `reference/BUILD.bazel` needs `exports_files(glob(["src/**", "specs/**", "proofs/**"]))`.
  The proved build exits 0, the binary is byte-identical (same sha256) to the one from the
  copies, and `bazel run //interp:engine.dev --define=variant=fast -- --only run` works. Error
  messages then name `bazel-out/.../interp/src/...` paths. The names of the shared files are
  listed in `interp/BUILD.bazel` (a package can't glob another one), so a new spec or proof file
  in `reference/` must be added there; forgetting it fails the build. This layout is on the
  branch `fast-shared-build`.

## Decisions

- Errors are never produced in an arm; they are left to the reference handler.
- No `requires`, no hand-written proof, no weakened contract. Run-time checks in `run.rt`: the
  reference loop's gas check after `ops::step`, and the one in the MCOPY arm.
- Not done, would change shared text: see the report (host slot lookup, division, keccak,
  jump-destination analysis once per code, `Frame::write`/`read` with `copy_from_slice`).

## Checks of the committed v4 (proved O3 binary `~/work/scratch/fast/p4h`, sha256 cbc52b02f35a...)

- `bazel build //cli:evm-rattle --define=variant=fast`: exit 0 (`errors: 0 goals: 0`).
- Planted bugs, each restored afterwards: `frame.stack[len] = x.add(y)` in the ADD arm fails the
  build with `goal in_bounds-value-3`; `gas -= 0` in the JUMPDEST arm fails it with
  `goal steps-smaller-43` (the loop measure). So the verdict covers both.
- Conformance: entries 14664: pass 11990, fail 0, unsupported 2674, harness-error 0.
- `tools/compare_variants.py` against the proved reference binary of the same tree
  (`~/work/scratch/fast/ref2`): compared 14664 jobs: 0 differ.
- Fuzz, seed 1, 100000 cases: 98788 match, 0 mismatch, 0 extended mismatch, no variant mismatch,
  117 known revm deviation, 1095 unsupported, 0 error.
- `bench/run_bench.py --target-ms 300 --runs 10`, 18:21 to 18:26, load average 5.0 at the start
  and 4.2 at the end, results in `~/work/scratch/fast/bench-v4/`: geometric mean of time against
  evmone-advanced: fast 1.03, reference 1.85, revm 1.18, evmone-baseline 0.79.
