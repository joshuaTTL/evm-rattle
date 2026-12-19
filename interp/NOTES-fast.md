# Notes on the fast interpreter (interp/)

For whoever proves the two clauses of `local::run` for the fast loop: read "The loop" and "The arms
in the specification's words" here, after `reference/L3-LOOP.md`. The log of how the design came
about is at the end. Times are UTC of 2026-12-19, from `date` on the server.

## What the crate is

- Shared with `reference/`, byte for byte: `src/{lib,address,ops,system,run}.rt`, `specs/*`,
  `proofs/*` but the two files below. `#![total]` is kept.
- `src/frame.rt`: the reference's, but `stack: Vec::with_capacity(1024)` in `Frame::new` (and one
  line of comment). Its contract `result ≡ specs.fresh code.now gas target` is proved by the
  default tactic, with no answer written.
- `proofs/Invariants.antt`: the reference's, but the paragraph of `local-run` (and one more record,
  `local-plain`, and their two names in the `use` line).
- `proofs/Run.antt`: the reference's without the answers named `local-run-...` (those goals are
  the reference loop's). The answers for `ops::keccak` and `ops::local` are there, so the crate
  has every contract of `ops.rt` and `frame.rt`.
- `src/local.rt`: the one file of its own. **It has no contract yet** (L0 and L1 only).
- `tools/sync_interp.sh` copies the shared files from `reference/` and writes the capacity line;
  `--check` reports any difference, and for the two proof files any difference outside the
  paragraphs that name `local-run` or `local-plain`.

`src/local.rt` is written by `~/work/scratch/fast/gen5.py local.rt swap_limbs` (the arms are
uniform text); the file is the source, the script is a convenience and is not in the repository.

## The loop (`src/local.rt`)

```rattle
pub fn run(frame: &mut Frame, env: &Env, message: &Message) -> Result<Stop, Exit> {
    if !frame.running {
        return plain(frame, env, message);          // (A)
    }
    let code: &[u8] = &message.code;
    let mut pc = frame.pc;
    let mut gas = frame.gas_left;
    'steps: loop {
        let op = match code.get(pc) {
            Some(op) => *op,
            None => break,                           // (E) past the end of the code
        };
        match op {
            0x01 => { /* an arm: test; if it holds, do the instruction, `continue` */ }
            ...
            _ => {}
        }
        frame.pc = pc;                               // (W) the locals are written back
        frame.gas_left = gas;
        if ops::asks_host(op) {
            return Ok(Stop::Host(op));               // (H)
        }
        ops::local(frame, env, message, op)?;        // (X) the `?`
        if !frame.running {
            return Ok(Stop::Done);                   // (D)
        }
        if frame.gas_left >= gas {
            return Err(fault());                     // (G) proved `absurd` in the reference
        }
        pc = frame.pc;                               // (R) the locals are read again
        gas = frame.gas_left;
    }
    frame.pc = pc;                                   // (W) again, for (E)
    frame.gas_left = gas;
    Ok(Stop::Done)
}
```

- The frame that the loop stands for is `specs.with_gas (specs.with_pc now.frame.old now.pc)
  now.gas` (point 1 of L3-LOOP.md). Between (W) and (R) it is `frame` itself.
- There are exactly two places where the locals are written back, both marked (W), and every
  `return` and the end of the function come after one of them. No arm returns.
- `plain` (A) is the reference's `local::run` word for word, without the contract and without
  the `prove!`. It is there for point 7 of L3-LOOP.md: the arms do not look at `frame.running`
  and none of their instructions changes it, so the invariant can carry `running ≡ true` of the
  frame from the test at the start. For the proof, `plain` takes the reference's contract,
  invariant and answers with `local-plain-` for `local-run-`.
- After the `match`, the text is the reference loop's turn; its exits (H), (X), (D), (G) and the
  way round (R) are the lemmas `at_host`, `at_error`, `at_done`, `spends` and `at_next` of the
  table in L3-LOOP.md, on the frame after (W). (E) is `at_end`.
- Measure: `now.gas`. The default tactic proves that every arm lowers it (each arm has the test
  `gas >= COST` and then `gas -= COST`, with a `COST` of at least 1), and (G) gives it for (R). So
  the fast crate proves L1 with `steps = λ _. Unit {0}; steps-measure = λ now. now.gas` today.
- `pc += 1` (and `pc += 2` for PUSH1) is proved not to overflow from `code.get(pc)` being `Some`;
  the PUSH arms use `pc.saturating_add(count + 1)` and move to it only when the code holds that
  many bytes, so it is `pc + count + 1` there.
- An arm that does not take its fast case **has changed nothing**: every arm tests first and
  writes after. So the frame at (W) is the frame that the loop stands for, whichever arm was
  looked at. (That is the fact to state for each helper that takes `&mut`: `store_word`,
  `store_byte`, `copy`, `push`, `dup`, `swap` say `false` only with the frame as it was.)
- A test in an arm that is stronger than needed costs nothing in the proof: the instruction then
  takes the plain path, which is right for every instruction. Only "the test holds, so the
  specification's instruction succeeds with this frame" has to be shown.

## The arms in the specification's words

`f` is the frame that the loop stands for, `N` the opcode. `specs.local env message N f` computes
to `settled (GROUP …)`; the arm has to show `GROUP … ≡ inl left` under its test, with `left` the
frame that it leaves (locals written back), and `left.running ≡ f.running`, `left.gas_left <
f.gas_left`. In every arm the stack bound is the one under which the final `pushed` succeeds,
so no invariant about the stack's length is needed.

| Opcodes | Group and instruction | The arm's test | What the arm does |
|---|---|---|---|
| 01 ADD, 02 MUL, 03 SUB, 04 DIV, 05 SDIV, 06 MOD, 07 SMOD, 0b SIGNEXTEND | `arithmetic N f` = `binary COST op f` (3 for ADD and SUB, 5 for the rest) | `gas >= COST`, `2 <= len <= 1025` | `x = stack[len-1]`, `y = stack[len-2]`; `stack[len-2] = u256 call (x, y)`; pop; `gas -= COST`; `pc += 1`. The `u256` call is the one of the reference handler, so its contract gives `op x y`. |
| 08 ADDMOD, 09 MULMOD | `arithmetic N f` = `ternary 8 op f` | `gas >= 8`, `3 <= len <= 1026` | `x, y, z` from the top; `stack[len-3] = U256::addmod(x, y, z)`; `truncate(len - 2)` |
| 10 LT, 11 GT, 12 SLT, 13 SGT, 14 EQ, 16 AND, 17 OR, 18 XOR, 1a BYTE, 1b SHL, 1c SHR, 1d SAR | `comparison N f` = `binary 3 op f` | `gas >= 3`, `2 <= len <= 1025` | as ADD |
| 15 ISZERO, 19 NOT, 1e CLZ | `comparison N f` = `unary COST op f` (3, 3, 5) | `gas >= COST`, `1 <= len <= 1024` | `stack[len-1] = op(stack[len-1])` |
| 30 ADDRESS, 33 CALLER, 34 CALLVALUE, 36 CALLDATASIZE, 38 CODESIZE, 3d RETURNDATASIZE | `environment env message N f` = `constant f 2 value` | `gas >= 2`, `len < 1024` | push `value`; `gas -= 2`; `pc += 1` |
| 35 CALLDATALOAD | `environment … 53 f` = `calldataload message.data f` | `gas >= 3`, `1 <= len <= 1024`, `position(top) + 32 <= data.len()` | `stack[len-1] = from_be_bytes(data[at..at+32])`. The reference reads `buffer_read data at 32`, which is those bytes when they are all inside. |
| 50 POP | `storage code 80 f` = `pop f` | `gas >= 2`, `len >= 1` | pop |
| 51 MLOAD | `storage … 81 f` = `mload f` | `gas >= 3`, `1 <= len <= 1024`, `small(top) = Some start`, `size_with(mlen, start, 32) == mlen`, `start + 32 <= mlen` | `stack[len-1] = from_be_bytes(memory[start..start+32])`. No growth: `extension_cost`'s clause `none` gives cost 0 and `extended f mlen` is `f`. |
| 52 MSTORE | `mstore f` | `gas >= 3`, `len >= 2`, same memory tests | `memory[start..start+32] = value.to_be_bytes()`; pop twice |
| 53 MSTORE8 | `mstore8 f` | `gas >= 3`, `len >= 2`, `size_with(mlen, start, 1) == mlen`, `start < mlen` | `memory[start] = (value.w0 % 256) as u8`; pop twice |
| 56 JUMP | `jump f` (`landed`) | `gas >= 8`, `len >= 1`, `frame.is_jump_destination(position(top))` | pop; `pc = target` |
| 57 JUMPI | `jumpi f` | `gas >= 10`, `len >= 2`, and the condition is zero or the destination is valid | `truncate(len - 2)`; `pc += 1` or `pc = target` |
| 58 PC, 59 MSIZE, 5f PUSH0 | `pc f`, `msize f`, `push_n code 0 f`: all `constant f 2 value` in effect | `gas >= 2`, `len < 1024` | push `from_u64(pc)`, `from_u64(mlen)`, `U256::ZERO` |
| 5a GAS | `gas f` | `gas >= 2`, `len < 1024` | `gas -= 2` first, then push `from_u64(gas)` |
| 5b JUMPDEST | `jumpdest f` | `gas >= 1` | `gas -= 1`; `pc += 1` |
| 5e MCOPY | `mcopy f` | `copy_cost(frame) = Some cost` (`len >= 3`, the three words `small`, size not 0, `size_with(mlen, source, size) == mlen` and the same for the destination; `cost = words_of(size) * 3 + 3`, saturating), `cost >= 3`, `gas >= cost`, and `copy(frame)` | `memory.copy_within(source..source+size, destination)`; `truncate(len - 3)`; `gas -= cost`. The reference reads the source into a buffer and writes it. |
| 60 PUSH1 | `push_n code 1 f` | `gas >= 3`, `len < 1024`, `code.get(pc + 1)` is `Some` | push `from_u64(byte)`; `pc += 2` |
| 61..7f PUSH2..32, one arm each with the literal count | `push_n code COUNT f` | `gas >= 3`, `len < 1024`, `immediate(code, pc + COUNT + 1, COUNT)` is `Some` (the code holds the data) | push it; `pc = end`. To state of `immediate code end count`: it is `of_word (of_big_endian (code[end - count .. end]))`, which is `buffer_read code (pc + 1) count` read as a number, when `end <= length code`. Its first branch reads the 32 bytes that end at `end` and keeps the low `count` bytes (`low_bytes` on each limb); `early` is the reference's `from_be_slice` on the data. |
| 80..8f DUP1..16, one arm each with the literal depth | `dup_n DEPTH f` | `gas >= 3`, `DEPTH < len < 1024` | push `stack[len-1-DEPTH]` |
| 90..9f SWAP1..16, one arm each | `swap_n DEPTH f` | `gas >= 3`, `DEPTH < len` | exchange `stack[len-1]` and `stack[len-1-DEPTH]`. The top is read through `limbs`, which is `word.add(U256::from_u64(black_box(0)))`: the word itself (`black_box` has `ensures { result ≡ value }`, and adding the zero word changes nothing). |

Every other opcode, STOP, EXP, KECCAK256, the copies, the block instructions, RETURN, REVERT,
INVALID and the opcodes that are no instruction among them, has no arm and goes to `ops::local`.

Order of the specification against the order of an arm: the specification pops, then charges,
then pushes, and gives the first failure. An arm's test is the conjunction "none of them fails",
so under the test each `and_then` is its `inl` and the order does not matter.

Suggested helpers with contracts, if the proof wants them (none costs speed, all are
`#[inline(always)]` already or can be): `immediate`, `low_bytes`, `early`, `word_at`, `limbs`,
`memory_word`, `data_word`, `store_word`, `store_byte`, `copy_cost`, `copy`, `push`, `dup`,
`swap`, `length`. The arithmetic arms have their tests in the arm (an `Option` of the operands
from a helper cost 1%); if a helper with a contract is wanted there, `one`/`two`/`three` as in
commit 023d336 give the operands under the same tests.

## Run-time checks

- (G) above, shared with the reference loop.
- None of its own. A `false` or `None` from a helper sends the instruction to the plain path.

## Checks ("v5", copy based on the main repository at 4ac09a5)

All on the proved O3 binary `~/work/scratch/fast/p5b` (sha256 945b8e06cbe5...), which is what
`bazel build //cli:evm-rattle --define=variant=fast` gives for this text; the reference binary
`~/work/scratch/fast/ref3` is `bazel build //cli:evm-rattle` of the same tree.

- Proved build: exit 0 (`errors: 0 goals: 0`).
- Planted bugs, each put back afterwards: `frame.stack[len] = x.add(y)` in the ADD arm fails the
  build (`goal in_bounds-value-3`); `gas -= 0` in the JUMPDEST arm fails it
  (`goal steps-smaller-43`, the measure of the loop).
- Conformance: entries 14664: pass 11990, fail 0, unsupported 2674, harness-error 0.
- `tools/compare_variants.py p5b ref3`: compared 14664 jobs: 0 differ.
- Fuzz, seed 1, 100000 cases: 98788 match, 0 mismatch, 0 extended mismatch, no variant mismatch,
  117 known revm deviation, 1095 unsupported, 0 error.
- `bench/run_bench.py --target-ms 300 --runs 10`, geometric mean of time against revm and
  against evmone-advanced:
  - `p5a` (this loop with the earlier MCOPY arm), 18:37 to 18:42, load average 17.4 at the start
    and 3.1 at the end, `~/work/scratch/fast/bench-v5/`: fast 0.88 and 1.03, reference 1.57 and
    1.85, evmone-baseline 0.67 and 0.79.
  - `p5b`, 18:43 to 18:48, load average 8.3 to 8.6 (a busy machine: spreads up to 85%),
    `~/work/scratch/fast/bench-v5b/`: fast 1.03 against evmone-advanced, reference 1.86.

## Checks after the second rebase (copy based on the main repository at 3657b90, 18:50)

`interp/` brought up with `tools/sync_interp.sh` (`system.rt`, `Lib.antt` twice, `Calls.antt`
twice); `local.rt` unchanged. Proved O3 binaries `~/work/scratch/fast/p6` (fast, sha256
84bbd89ce85d...) and `~/work/scratch/fast/ref4` (reference, ecf64832e63a...), both built in
this tree.

- `bazel build //cli:evm-rattle --define=variant=fast`: exit 0. `bazel build //cli:evm-rattle`:
  exit 0.
- Conformance on `p6`: entries 14664: pass 11990, fail 0, unsupported 2674, harness-error 0.
- `tools/compare_variants.py p6 ref4`: compared 14664 jobs: 0 differ.
- Fuzz on `p6`, seed 1, 100000 cases: 98788 match, 0 mismatch, 0 extended mismatch, no variant
  mismatch, 117 known revm deviation, 1095 unsupported, 0 error.
- `bench/run_bench.py --target-ms 300 --runs 10`, 18:51 to 18:56, load average 10.3 at the start
  and 4.1 at the end, `~/work/scratch/fast/bench-v6/`: geometric mean of time against
  evmone-advanced: fast 1.02, reference 1.85, revm 1.17, evmone-baseline 0.79.

## Log

- 16:32 **L0 and L1 for the fast variant** (commit b4c0ba7, "v1"): checked style, `auto` closes
  every goal. Planted bug caught. Conformance, variant comparison, 100,000-case fuzz passed.
- 16:50 "v2": one function with `pc` and `gas` in locals, arms that reported their own errors.
  Proved, checks passed. Saved as `~/work/scratch/fast/run.v2-burst.rt`.
- 17:00 to 17:50 "v3" (tag `fast-v3-fallback`, commit c66471a): `frame.pc` and `frame.gas_left`
  updated by every instruction, small functions that do the whole instruction or nothing.
  Proved, all checks passed. Geometric mean of time against evmone-advanced (run_bench of its
  predecessor, proved): fast 1.23, reference 1.81.
  - Jump destinations as a bitmap (`Vec<u64>`) against `Vec<bool>`: no gain. `Vec<bool>` kept.
- 17:55 "v4" (tag `fast-v4`, commit 78ba2eb): v3's rule (an arm does all or nothing) with the
  locals of v2, on the main repository at 42a0510. run_bench (proved, 18:21 to 18:26, load 5.0 to
  4.2): fast 1.03, reference 1.85, revm 1.18, evmone-baseline 0.79 against evmone-advanced.
  - One arm for each PUSH, DUP and SWAP in place of arms for ranges (one jump table for 00..9f;
    ranges gave up to six compares before DUP and SWAP): loop_arith 9.5 -> 8.7 ms, loop_jumpi
    6.3 -> 5.5, loop_memory 8.0 -> 6.1 (quick timings). `early` out of line: `run` is 24 KB with
    it, 40 KB without.
  - Store forwarding. An arithmetic arm writes its result as four 8-byte stores; a `U256` copy
    is a 16- or 32-byte load, which the processor can't take from them. SWAP's top word read
    through a carry chain (`limbs`): loop_arith 11.2 -> 9.0, nothing else moves; kept. The same
    for DUP1 and for the top operand of AND/OR/XOR: no change (within 2%); not kept. For every
    DUP, or every DUP and both words of SWAP: loop_jumpi 6.3 -> 7.0 and 8.8; not kept.
  - Helpers that give the operands as an `Option` against tests written in the arm: 1%.
- 18:16 One text for the shared files: see below.
- 18:28 "v5": rebased on the main repository at 4ac09a5 (`local.rt`, `ops::local`,
  `ops::asks_host`, `Stop`). The fast loop is now `local::run`. Stopping at a host instruction
  costs a return and a new entry (the test of `running`, two loads): storage_warm, erc20_transfer
  and erc20_mint_loop about 5% slower than v4 in quick timings on a busy machine. Arms that
  return `Stop::Host` straight from the `match` (without `asks_host`): no measurable gain; not kept.
- 18:45 MCOPY: `copy_cost` (pure) and `copy` in place of one helper whose result needed a
  run-time check in the arm. No defensive branch of its own is left in `local.rt`.

## One text for the shared files

Tried in the copy at v4 (branch `fast-shared-build`, commit 46963aa, layout of that time):

- Labels of `//reference` files in `srcs`/`specs`/`proofs`/`root` of `//interp:engine`: no. The
  compiler looks for a module next to the root file (`can't read reference/src/frame.rt`).
- Generated copies under another folder (`g/src`, `g/specs`, `g/proofs`): the sources compile, but
  the specs are not found: a spec file's module name comes from its path under the package.
- Generated copies at the package's own `src/`, `specs/`, `proofs/` paths: **works**. `interp/`
  then holds `BUILD.bazel` and its own files in another folder (`fast/`); one `genrule` (`cp`)
  for each shared file, one with `sed` that makes `src/frame.rt` from `//reference:src/frame.rt`,
  and `reference/BUILD.bazel` gets `exports_files(glob(["src/**", "specs/**", "proofs/**"]))`.
  The proved build exits 0, the binary is byte-identical to the one from the copies, and
  `bazel run //interp:engine.dev --define=variant=fast -- --only run` works. Messages then name
  `bazel-out/.../interp/src/...`. The names of the shared files are listed in `interp/BUILD.bazel`
  (a package can't glob another one); a file added to `reference/` and not there fails the build.
  With the split of today, the own files would be `fast/local.rt`, `fast/Invariants.antt` and
  `fast/Run.antt`; the two proof files stop being copies with edits if the reference moves the
  record `local-run` and the answers `local-run-...` into files of their own.
