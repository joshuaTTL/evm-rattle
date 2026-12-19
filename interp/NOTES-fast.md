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
- `src/local.rt`: the one file of its own. `local::run` has the two clauses of the reference loop,
  word for word, and they are proved: see "The two clauses of the fast loop" below.
- `proofs/FastNumbers.antt`, `proofs/FastLemmas.antt`, `proofs/FastRun.antt` and their three
  `pub mod` lines in `proofs/Lib.antt`: the proof of the fast loop. `tools/sync_interp.sh --check`
  reports exactly these four and exits 1, since the script knows no file of interp's own but
  `local.rt`; the branch `l3fast-sync-exempt` of the copy has the script with them left out.
- `tools/sync_interp.sh` copies the shared files from `reference/` and writes the capacity line;
  `--check` reports any difference, and for the two proof files any difference outside the
  paragraphs that name `local-run` or `local-plain`.

**Later (20 December, after the loop was proved): the layout above is replaced.** `interp/`
no longer stores a copy of any file of the reference; its build takes them from `//reference`,
its own files are under `interp/fast/`, and the two sync tools are gone. See `SHARED.md`. Where
these notes say `src/local.rt` or `proofs/Fast*.antt`, the files are now
`fast/src/local.rt` and `fast/proofs/Fast*.antt`.

`src/local.rt` is written by `~/work/scratch/l3fast/gen2.py` (the arms are uniform text) and
`proofs/FastRun.antt` and `proofs/FastNumbers.antt` by scripts next to it (see below); the files
are the source, the scripts are a convenience and are not in the repository.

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
- `plain` (A) is the reference's `local::run` word for word, with its contract and its `prove!`. It is there for point 7 of L3-LOOP.md: the arms do not look at `frame.running`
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
  the PUSH arms use `pc + (count + 1)`, which cannot overflow since `pc < 2^63` (the `prove!` at
  the head of the loop), and move to it only when the code holds that many bytes.
- An arm that does not take its fast case **has changed nothing**: every arm tests first and
  writes after. So the frame at (W) is the frame that the loop stands for, whichever arm was
  looked at. In the proved text this needs no fact: the tests only read, and the code that
  takes `&mut` is called only on the path that ends in `continue`.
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

The table is of the design before the proof. The tests and the effects are the same in the proved
text; how they are written is in the next section.

## The two clauses of the fast loop (proved 2026-12-19, 19:00 to 20:15, copy `~/work/evm-rattle-l3fast`)

```rattle
pub fn run(frame: &mut Frame, env: &Env, message: &Message) -> Result<Stop, Exit>
    ensures meaning { (fuel : ℕ) (outcome : specs.Outcome) → specs.run fuel env.now message.now frame.old ≡ Some outcome → specs.Ends outcome result frame.new }
    ensures whole { specs.Ends (specs.run_frame env.now message.now frame.old) result frame.new }
```

`bazel build //cli:evm-rattle --define=variant=fast` exits 0 with them. Every arm of the table
above is proved (109 goals; JUMPI has two); no instruction was moved to the plain path, and
nothing is open.

**Invariant** (record `local-run` of `proofs/Invariants.antt`; measure `now.gas`):

```antt
steps = λ now.
  ((fuel : ℕ) (outcome : Outcome)
    → run fuel now.env.now now.message.now now.args.frame.old ≡ Some outcome
    → run fuel now.env.now now.message.now (with_gas (with_pc now.frame.old now.pc) now.gas) ≡ Some outcome)
  × (now.frame.old.running ≡ true)
```

Whatever the specification says of the frame at the start, with whatever fuel, it says of the
frame that the loop stands for; and that frame runs. `plain` has the reference's invariant
(record `local-plain`) and the reference's answers under the names `local-plain-...` in
`proofs/Run.antt`.

**The code, as the proof wants it.**

- Every arm tests with code that only reads (`gas >= COST`, the bounds of `len`, `small`,
  `size_with`, `holds_word`, `word_at`, `immediate`, `is_jump_destination`), and touches `frame`
  only on the path that ends in `continue`. No helper takes `&mut` and gives a `bool` or an
  `Option`. So the `match` joins no changed frame: after it the frame is the one of the turn's
  start, and the plain path's facts speak of it. (With the earlier helpers the checker made one
  joined frame with a case for each of the 108 arms.)
- At the head of the loop: `prove! { (pc < length message.now.code) × (op ≡ get_or message.now.code
  pc 0) × (pc < 9223372036854775808) }`. In each arm that computes a word:
  `prove! { value ≡ ... }` with the specification's word; the default tactic proves these from
  the contracts of `u256` (the PUSH1 one has an answer).
- Helpers, private, `#[inline(always)]` but `early`:

  | Helper | Contract |
  |---|---|
  | `item(stack, at)` | `requires { at < length stack.now }`, `ensures { result ≡ get_or stack.now at specs.zero }` |
  | `put_1/2/3(stack, len, value)` | `requires { (len ≡ length stack.old) × (N ≤ len) }`, `ensures { stack.new ≡ set stack.old (len - 1) value }`, `take (len - 1) (set stack.old (len - 2) value)`, `take (len - 2) (set stack.old (len - 3) value)` |
  | `swap_items(stack, len, depth)` | `requires { (len ≡ length stack.old) × (depth < len) }`, `ensures`: the two `set`s |
  | `limbs(word)`, `length(len)` | `result ≡ word.now`, `result ≡ u256specs.of_word len` |
  | `word_at(bytes, start)` | `ensures some { (value : U256) → result ≡ Some value → (start + 32 ≤ length bytes.now) × (value ≡ of_word (of_big_endian (take 32 (drop start bytes.now)))) }` |
  | `holds_word(bytes, start)` | `ensures { result ≡ true → start + 32 ≤ length bytes.now }` |
  | `write_word(memory, start, value)` | `requires { start + 32 ≤ length memory.old }`, `ensures { memory.new ≡ specs.overwritten memory.old start (big_endian 32 (word value)) }` |
  | `write_byte(memory, start, byte)` | `requires { start < length memory.old }`, `ensures { memory.new ≡ set memory.old start byte }` |
  | `copy_cost(size)` | `ensures { size ≤ 4294967296 → result ≡ 3 * specs.words size + 3 }` |
  | `copy_bytes(memory, source, destination, size)` | `requires { (source + size ≤ length memory.old) × (destination + size ≤ length memory.old) }`, `ensures { memory.new ≡ specs.overwritten memory.old destination (take size (drop source memory.old)) }` |
  | `low_bytes(limb, count)` | `ensures { result ≡ limb % 2 ^ (8 * min count 8) }` |
  | `immediate(code, end, count)` | `requires { (1 ≤ count) × (count ≤ 32) × (count ≤ end) }`, `ensures some { (value : U256) → result ≡ Some value → (end ≤ length code.now) × (value ≡ of_word (of_big_endian (take count (drop (end - count) code.now)) % M)) }` |
  | `early(code, end, count)` | `requires { count ≤ end }`, the same `ensures` |

- Three bodies differ from the text before the proof. `low_bytes` is `limb % (1u64 << (8 *
  count))` for a count under 8 (the same mask). `write_word` takes the 32 bytes with
  `rest.get_mut(..32)` and writes them with `copy_from_slice`: the contract of `first_chunk_mut`
  does not say what the slice gets back. `copy_bytes` is `core::slice::copy_run`, the library's
  `copy_within` for a caller that proves that both ranges fit; the arm tests `source + size <=
  have` and `destination + size <= have`, as `copy` did.

**The proof files.**

- `proofs/FastNumbers.antt` (cites no goal): `of_word_mod` (the word of `n % M` is the word of
  `n`), `number_append`, `number_tail` (the number of the last bytes of a list is the number of
  the list modulo a power of 256), `mask_1` to `mask_32` and `masked` (the four limbs masked as
  `immediate` masks them are the word modulo `256 ^ count`; `omega` for each count),
  `immediate_is`, `early_is`.
- `proofs/FastLemmas.antt` (cites no goal): `held`, `made`, `stored` (the frames), `At` (the
  invariant for a frame), `next` (one instruction that settles to a running frame keeps `At`: by
  `by_group` and `at_next` of `RunLemmas.antt`), and one lemma for each kind of arm, `KIND_goes`:
  from the facts that the arm's code gives, `INSTRUCTION (held b pc gas) ≡ inl (made b stack pc'
  gas')`. They are `binary_goes`, `unary_goes`, `ternary_goes`, `fresh_goes`, `gas_goes`,
  `push0_goes`, `pop_goes`, `jumpdest_goes`, `jump_goes`, `jumpi_stays`, `jumpi_goes`, `dup_goes`,
  `swap_goes`, `push1_goes`, `push_goes`, `calldata_value` (with `unary_goes`), `mload_goes`,
  `mstore_goes`, `mstore8_goes`, `mcopy_goes`; `reached_same` says that touching memory that the
  frame has costs nothing and leaves it; `word_written` and `bytes_copied` are the bodies of
  `write_word` and `copy_bytes`.
- `proofs/FastRun.antt`: the answers. For each arm, `steps-preserved-K` is `next ... (KIND_goes
  ... the arm's facts ...)`; `refl` shows that `specs.local env message OPCODE f` computes to the
  instruction. The exits of the plain path are the reference's lemmas on the frame `held
  steps.frame steps.pc steps.gas`: `at_host`, `at_error`, `at_done`, `spends` (absurd), `at_next`,
  `at_end`, with `whole_run` for the clause `whole`.
- The default tactic proves by itself: the value `prove!`s, `put_1/2/3`, `limbs`, `length`,
  `word_at`, `holds_word`, `write_byte`, `copy_cost`, `low_bytes`, every `requires` of a helper at
  its call, the overflow checks, the measure, the clause `meaning` at the host exit and at the
  end of the code, and all of `plain` but the reference's answers.

**Scripts** (`~/work/scratch/l3fast/`, not in the repository): `gen2.py OUT arms.json` writes
`src/local.rt` from `head.rt`, `tail.rt` and the arms, and for each arm the line of its
`continue` and its kind; `gen_numbers.py OUT` writes `FastNumbers.antt`; `ans.py DEVLOG arms.json
fixed.antt OUT` writes `FastRun.antt` from `fixed.antt` (the answers that are not an arm's) and
the names of each arm's facts as the `.dev` tool prints them. After a change to the arms: write
`FastRun.antt` with `bare.py` (no arm answered), run `bazel run //interp:engine.dev
--define=variant=fast -- --only local-`, run `ans.py` on its output, build.

**Checks**, on the proved O3 binary `~/work/scratch/l3fast/bin/fast-s3` (sha256 56cef10f7895...,
commit 11907ba):

- Conformance: `entries 14664: pass 11990, fail 0, unsupported 2674, harness-error 0`.
- Fuzz against revm and against the proved reference binary (`~/work/bin/ref-now`, to which the
  reference built in this copy is byte-identical): `seed 4242, 20000 cases (10000 random, 10000
  mutated): 19754 match, 0 mismatch, 0 extended mismatch, 0 variant mismatch, 28 known revm
  deviation, 218 unsupported, 0 error`.
- Time against the binary before the proof (`~/work/bin/fast-now`), least user time of seven
  runs of the job repeated 400 times, 19:52 to 19:57: loop_arith 3.55 -> 3.61 s, loop_jumpi 2.61
  -> 2.42, loop_memory 2.61 -> 2.36, snailtracer_pixel 4.59 -> 4.62, erc20_mint_loop 1.25 ->
  1.27; geometric mean 0.973 of the time before. Again at 20:14 to 20:17 (load average 6.1 to
  4.4): 3.46 -> 3.60, 2.53 -> 2.45, 2.49 -> 2.28, 4.57 -> 4.60, 1.25 -> 1.26; geometric mean
  0.987. Instructions executed (`perf stat`, the job repeated 40 times): loop_arith 0.1% fewer,
  loop_jumpi 2.2% fewer, loop_memory 4.1% fewer, snailtracer_pixel 0.3% fewer, erc20_mint_loop
  0.5% fewer. So loop_arith runs as many instructions and takes 2% to 4% more time; the other
  four take the same time or less.
- Planted bugs, each refused by the build (exit 1) and put back: ADD charging 2; SUB and LT with
  the operands swapped (the arm's `prove!`); DUP1 and SWAP1 one deeper; PUSH2 moving by 2; JUMP
  without the test of the destination; JUMPI jumping on zero; MSTORE at offset + 1; MLOAD with
  `size_with(..) >= size`; PUSH1 with room for 1025 items; the locals not written back before the
  plain path; an arm for SLOAD (its goal has no answer: `asks_host 84` is `true`).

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
- 19:00 to 20:15 **The two clauses of `local::run` proved for the fast loop** (commits 174a6ca,
  e3c4eaa, 11907ba of the copy `~/work/evm-rattle-l3fast`): the section "The two clauses of the
  fast loop" above. Geometric mean of the time on five workloads 0.973 and 0.987 of the time
  before, in two passes.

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

## Speed pass after L5 (19 December, 21:25 to 22:05 UTC; main at a1c922c)

Profile of the proved fast binary of main on `snailtracer_pixel` (`perf record -e cpu-clock`):
`local::run` 53%, `ops::storage` 10%, `process_message` 10%, `ops::touch` 6%, `keccak_f` 6%,
`div_rem` 5%, `Vec::resize` 5%, `sdiv` 2%.

- `ops::storage` + `ops::touch` were MSTOREs that grow the memory: the arm took only an MSTORE
  into memory that was already there, and Solidity's allocations grow the memory a word at a time.
  **The MSTORE arm now also does the growing one** (`size_with`, `extension_cost`, `extend`,
  `write_word`, when the memory is at most 2^36 bytes and the frame can pay; otherwise the plain
  path as before). Lemmas `reached_grown`, `mstore_grows`, `grown_runs` in `FastLemmas.antt`;
  the kind `mstore_grows` in `tools/fastgen/ans.py`.
- In `loop_arith`, 18% of the time was at one instruction of the DUP arms: the second 16-byte
  load of the item, which the processor can't take from the 8-byte stores that an arithmetic
  instruction has just made. **DUP now reads through `limbs`** (`item_apart`), as SWAP reads its
  top. With the 256-bit addition that `limbs` was, this cost snailtracer 3% and the memory loop
  7% (the carry chain, where nothing was waiting), so **`limbs` is now four additions of its
  own** (`w0 + z`, `w1 - z`, `w2 + z`, `w3 - z` with an opaque zero; the alternation keeps the
  compiler from making one 32-byte load of them again).

User seconds, least of 15 runs, proved O3, one core, quiet machine (`~/work/scratch/prof/loop-time.sh`,
jobs repeated 120, 120, 400,000, 160 and 160 times):

| workload | main (01dcec82) | now (6f56ad96) |
|---|---:|---:|
| snailtracer_pixel | 1.14 | 0.93 |
| loop_arith | 1.05 | 0.94 |
| erc20_transfer | 1.54 | 1.53 |
| loop_jumpi | 0.87 | 0.85 |
| loop_memory | 0.91 | 0.93 |

Seen and left:

- `process_message`, 9 to 11% of snailtracer and 33% of the ERC-20 transfer: the host's SLOAD,
  a search through the entries of the storage, 104 bytes each (`host/`, not this crate).
- `keccak_f` (6% of snailtracer, 30% of the transfer), `div_rem` and `sdiv` (8% of snailtracer):
  `keccak/` and `u256/`.
- `Vec::resize`, 5% of snailtracer: half of it is one store, the first touch of new memory.
- The dispatch (`movslq`, `add`, `jmp *`), 15% of `local::run` on snailtracer: one indirect jump
  for all arms. A `match` gives nothing else.
- The ERC-20 transfer spends 19% in `local::run`; nothing in it stands out.
- `u256::to_be_bytes`, 1.3% of snailtracer: a call from `write_word` that is not inlined.

After a change to an arm: `gen2.py` writes `local.rt`; `bare.py` writes `FastRun.antt` without
the arms' answers; `bazel run //interp:engine.dev --define=variant=fast -- --only local- > LOG`;
`ans.py LOG arms.json fixed.antt FastRun.antt`. The generators now read `head.rt`, `tail.rt` and
`fixed.antt` from their own folder.
