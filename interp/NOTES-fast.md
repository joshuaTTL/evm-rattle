# Notes on the fast interpreter (interp/)

Times are UTC from `date` on the server (2026-12-19). The work was done in the copy
`~/work/evm-rattle-fast`. Timings named "quick" are from `~/work/scratch/fast/t.py` (one process per
run, `repeat` 200 minus `repeat` 20, minimum of 3 to 5 interleaved runs, pinned to core 13, machine
shared with other proof builds). They rank variants; they are not results.

## What the crate is now

- `src/lib.rt`, `address.rt`, `ops.rt`, `system.rt`: byte-identical to `reference/src/`
  (`tools/sync_interp.sh --check` passes). `#![total]` is kept.
- `src/frame.rt`: `reference/src/frame.rt` with one difference, `Vec::with_capacity(1024)` for the
  stack in `Frame::new` (and four lines of header comment). Same struct, same fields, same
  functions.
- `proofs/Invariants.antt`: byte-identical to `reference/proofs/Invariants.antt`. `proofs/Lib.antt`
  is the one line that names `auto`. No goal is answered by hand anywhere in the crate.
- `src/run.rt`: the reference loop with one step before `ops::step`:

      if !quick(frame, message, op) { ops::step(..)?; if !frame.running { return Ok(()) } }
      if frame.gas_left >= before { return Err(fault()) }

  `quick` and everything it calls keep one rule: **do the whole instruction exactly as `ops::step`
  would have done it with success and say `true`, or change nothing and say `false`.** No function
  in `run.rt` except `run` returns an error. Too few operands, too little gas, a full stack, a
  bad jump, a memory that has to grow, PUSH data past the end of the code: all are left to
  `ops::step`, which stops (or completes) the instruction as the reference does, with the same
  error and the same frame. So the order of errors is the reference's by construction.

### Fast paths (opcode: helper, condition for `true`)

Every one also needs the gas for the instruction.

- `two` + `put` (2 <= stack length <= 1025): ADD 01, MUL 02, SUB 03, DIV 04, SDIV 05, MOD 06,
  SMOD 07, SIGNEXTEND 0b, LT 10, GT 11, SLT 12, SGT 13, EQ 14, AND 16, OR 17, XOR 18, BYTE 1a,
  SHL 1b, SHR 1c, SAR 1d.
- `one` + `put` (1 <= length <= 1024): ISZERO 15, NOT 19, CLZ 1e.
- `fresh` (length < 1024): ADDRESS 30, CALLER 33, CALLVALUE 34, CALLDATASIZE 36, CODESIZE 38,
  RETURNDATASIZE 3d, PC 58, MSIZE 59, PUSH0 5f. `gas`: GAS 5a.
- `calldataload` 35: the whole word is inside the data.
- `pop` 50. `jumpdest` 5b.
- `mload` 51, `mstore` 52, `mstore8` 53: `frame.size_with(len, start, size) == len`, that is, the
  memory does not grow, so the reference's extension cost is 0 without any fact about the
  memory's length.
- `jump` 56: the destination is valid. `jumpi` 57: the condition is zero or the destination is
  valid.
- `push_1` 60; `push_n` 61 to 7f: the code holds all of the data.
- `dup_n` 80 to 8f (depth < length < 1024); `swap_n` 90 to 9f (depth < length).

The bounds on the stack length (`<= 1025`, `<= 1024`, `< 1024`) are the cases in which the
reference's `push` after its pops succeeds. They are there so that "the reference succeeds" needs no
invariant about the stack's length.

### Things in run.rt that are not the reference's text

- `next(frame)` is `if frame.pc < usize::MAX { frame.pc += 1 }`, equal to `advance(1)` for every
  value (a branch in place of a conditional move).
- `two` leaves the second operand on the stack and `put` overwrites it, where the reference pops
  both and pushes. The final stack is the same.
- `mload`, `calldataload` read the word with `first_chunk::<32>()` and `U256::from_be_bytes`, where
  the reference makes a `Vec` and calls `U256::from_be_slice`. `mstore` writes
  `value.to_be_bytes()` into `first_chunk_mut::<32>()`.
- `mstore8` writes `(value.w0 % 256) as u8`, the last of the 32 big-endian bytes.
- `push_1` gives `U256::from_u64(byte)`.
- `immediate` (PUSH2 to PUSH32): where the code has 32 bytes that end at the end of the data, it
  reads them with `from_be_bytes` and keeps the low `count` bytes (`low_bytes` per limb); otherwise
  (the first 32 bytes of the code) it calls `from_be_slice` on the data. To state: it equals
  `U256::from_be_slice(code[end - count .. end])`. If that lemma is not wanted, the body can be
  replaced by its last four lines (the `match code.get(..)`), which is the plain reading. The
  dispatch has four arms for PUSH2 to PUSH32 so that the compiler knows which limbs are whole.

## Log

- 16:32 **L0 and L1 for the fast variant** (commit b4c0ba7). `frame.rt` and `run.rt` rewritten in
  checked style (`pop()`, `last_mut()`, `get()`, `first_chunk::<32>()`, `checked_sub`); `auto` closes
  every goal; `Invariants.antt` copied from reference. Planted bug (an unchecked `frame.stack[at]`):
  the proved build fails with 1 open goal, so the verdict is real. Conformance, variant comparison
  and a 100,000-case fuzz run passed on that proved binary ("v1").
- 16:50 "v2": one function `burst` with the program counter and the gas in local variables and all
  arms inline; its loop measure is the local `gas` and `auto` proves that it goes down in every arm,
  so no run-time gas check for the fast instructions. Proved build exit 0, all three checks passed.
  **Not kept**, because the main session asked (16:55) that the frame's `pc`, `gas_left` and `stack`
  be the reference's at every instruction boundary and that fast paths be small functions. The file
  is saved as `~/work/scratch/fast/run.v2-burst.rt` (with `frame.v2-bitmap.rt`).
- 17:00 to 17:40 "v3", the present design, after the main session's constraints. Experiments, quick
  timings in ms per execution (v1 proved / v2 proved / v3 final shape):
  - loop_jumpi 7.7 / 6.2 / 8.3 to 8.7; loop_memory 13.2 / 10.8 / 13.5 to 14.0;
    snailtracer_pixel 11.5 / 10.2 / 12.0 to 12.4; erc20_mint_loop 3.35 / 2.95 / 3.55;
    loop_arith 9.9 / 11.1 / 11.7 to 12.0.
  - So v2 (locals, no gas check, the PUSH word read) is 15 to 30% faster than v3 on the
    interpretive workloads, and it loses on loop_arith only because its DUP/SWAP copies became
    32-byte reads (see below).
  - Jump destinations as a bitmap (`Vec<u64>`) against the reference's `Vec<bool>`, same `run.rt`:
    erc20_transfer 0.0043 against 0.0042, the others within noise. No gain, so `Vec<bool>` and the
    reference's function are kept, as asked.
  - PUSH: reading the data a byte at a time (`from_be_slice`) costs about 13 instructions a byte.
    `push_1` and `immediate` replace it.
  - A DUP or SWAP just after an arithmetic instruction reads a word that was written as four
    8-byte stores. The compiler copies a `U256` with 16- or 32-byte loads, which the processor
    can't forward from those stores (12 to 30% of the samples of loop_arith sit on that load).
    Copies that keep the loads apart were tried: `black_box` on each limb (through the stack, no
    gain), adding an opaque zero to each limb (the compiler vectorises the additions), and
    `word.add(U256::from_u64(black_box(0)))`, a carry chain (8% faster on loop_arith in one build,
    2% in another, 3% slower on three other workloads). Not kept: plain copies.
  - Updating `pc` and `gas_left` before writing into the stack: no gain, and `auto` then loses
    the stack's length. Not kept.
  - Timings move by 5 to 8% between builds that differ only in such details: all fast paths are
    inlined into `run`, and the register allocation of that one function changes.

## Decisions

- Errors are never produced in a fast path; they are left to `ops::step`. That costs nothing on
  the fast path and makes every fast path's contract "true: the reference's success; false:
  nothing changed".
- The run-time gas check of the reference loop is kept for every instruction (one compare).
- No `requires`, no hand-written proof, no defensive `fault()` beyond the two that
  `reference/src/run.rt` has (the `None` of `code.get(frame.pc)` and the gas check). `put` does
  nothing to the stack if it is empty, which can't be after `two` or `one` gave operands.
