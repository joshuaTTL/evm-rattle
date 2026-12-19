# L3 recipe: a complete contract for an instruction of the reference interpreter

State: every frame primitive of `reference/src/frame.rt`, the helpers of `reference/src/ops.rt` and
the instructions ADD, SUB, LT and ISZERO have a contract that gives their whole effect, and
`bazel build //reference:engine` proves them. Follow this page to do another instruction.

Stage 3, the dispatcher of the instructions and the loop, is in `reference/L3-LOOP.md`. Since then
`specs.environment`, `specs.block` and `specs.storage` are plain functions (no `Option`): the
instructions that ask the host are no case of them, and `ops::host_step` runs those.

## The principle

A contract is an equation with a specification function of `reference/specs/Machine.antt`. It gives
every field of the new frame, and exactly which `Exit` when the code fails, with the checks in the
order in which the code makes them. When the code returns `Err`, nothing is said of the frame that it
leaves, since the caller throws it away.

A part of an instruction is a function from the frame to `A ⊎ frame-Exit`: `inl` of what it made
(the next frame, or a value with the next frame), or `inr` of the reason that it stopped.
`and_then` chains parts.

## Files

| File | Holds |
|---|---|
| `reference/specs/Machine.antt` | The vocabulary below. `specs/Lib.antt` exports all of it, so a clause writes `specs.NAME`. |
| `reference/src/frame.rt`, `ops.rt` | The code with its contracts |
| `reference/proofs/Lib.antt` | The default tactic (`auto`) and a `pub mod` line for each proof file |
| `reference/proofs/Invariants.antt` | Loop invariants (`frame-valid_jump_destinations`, `frame-impl-Frame-write`) and the sizes of the recursive functions |
| `reference/proofs/Lists.antt` | Lemmas on lists and numbers that cite no goal |
| `reference/proofs/Frame.antt` | The answers for the goals of `frame.rt` that `auto` leaves |
| `reference/proofs/Ops.antt` | SUB answered by hand, as the example to copy |
| `u256/specs/OfWord.antt` | `of_word : ℕ → U256`, exported as `specs.of_word` of `u256` |
| `u256/lemmas/Limbs.antt` | `of_word_is`, `word_of_word` (module `Rattle.u256.specs.Lemmas.Limbs`) |

## Vocabulary (`specs.NAME`)

Numbers and lists:

| Name | Means |
|---|---|
| `LIMIT : ℕ` | 2^64 - 1, where `u64` and `usize` sums saturate |
| `zero : U256` | The word 0 |
| `words size` | `(size + 31) / 32` |
| `memory_cost size` | `3 * words size + words size * words size / 512` |
| `saturated_memory_cost size` | What the code of `memory_cost` computes, with each step held at `LIMIT`. Equal to `memory_cost size` when `size + 31 < 2 ^ 37`. |
| `size_with current start size` | `current` if `size` is 0, else the larger of `current` and `(start + size + 31) / 32 * 32` |
| `small x : Option ℕ` | `Some (word x)` if `word x ≤ 2^32`, else `None` |
| `position x : ℕ` | `min (word x) 2^32` |
| `range start size : (ℕ × ℕ) ⊎ frame-Exit` | `inl (0, 0)` if `word size` is 0; `inl (word start, word size)` if both are at most 2^32; else `inr (Halt 1)` |
| `buffer_read buffer start size` | `take size (drop start buffer)`, then zeros up to `size` bytes |
| `destinations_from skip code`, `destinations code` | For each byte of the code, whether it is a JUMPDEST (0x5b) outside the data of PUSH1..PUSH32; `skip` counts the data bytes still to pass |
| `overwritten memory start bytes` | `take start memory ++ bytes ++ drop (start + length bytes) memory` |

The frame (`frame-Frame` is a record of `pc`, `stack` with the top last, `memory`, `gas_left`,
`running`, `output`, `return_data`, `jump_destinations`, `target`):

| Name | Means |
|---|---|
| `with_pc f pc`, `with_stack f stack`, `with_memory f memory`, `with_gas f gas` | `f` with that one field replaced |
| `fresh code gas target` | The frame of `Frame::new`: counter 0, empty stack, memory, output and return data, `running = true`, `jump_destinations = destinations code` |
| `charged f amount : frame-Frame ⊎ frame-Exit` | `inl` of `f` with `amount` less gas, or `inr (Halt 1)` if `amount > f.gas_left` |
| `gave_back f amount` | `f` with `min (f.gas_left + amount) LIMIT` gas |
| `popped f : (U256 × frame-Frame) ⊎ frame-Exit` | The last item and `f` without it, or `inr (Halt 2)` on an empty stack |
| `pushed f value : frame-Frame ⊎ frame-Exit` | `f` with `value` appended, or `inr (Halt 3)` if the stack has 1024 items |
| `peeked f depth : U256 ⊎ frame-Exit` | The item `depth` below the top (`get_or f.stack (length f.stack - 1 - depth) zero`), or `inr (Halt 2)` if `length f.stack ≤ depth` |
| `poked f depth value : frame-Frame ⊎ frame-Exit` | `f` with that item replaced (`set`), or `inr (Halt 2)` |
| `advanced f count` | `f` with `pc = min (f.pc + count) LIMIT` |
| `is_destination f target : Bool` | `get_or f.jump_destinations target false` |
| `extension_cost f size` | `memory_cost size - memory_cost (length f.memory)` |
| `extended f size` | `f` with zeros appended to its memory up to `size` bytes; unchanged if it is that long |
| `sliced f start size` | `take size (drop start f.memory)` |
| `written f start bytes` | `f` with memory `overwritten f.memory start bytes` |

Parts of an instruction, and whole instructions:

| Name | Means |
|---|---|
| `and_then first rest` | `rest value` if `first` is `inl value`; else the same `inr exit` |
| `finished f value` | `done`: `pushed f value`, then `advanced _ 1` |
| `one f cost` | `one`: pop `a`, then charge `cost`; gives `(a, frame)` |
| `two f cost` | `two`: pop `a` (the top), pop `b`, then charge; gives `(a, b, frame)` |
| `three f cost` | `three`: pop `a`, `b`, `c`, then charge; gives `(a, b, c, frame)` |
| `constant f cost value` | `constant`: charge, then `finished` |
| `touched f start size : ops-Touch ⊎ frame-Exit` | `touch`: the `range`, then the record `{ start; size; grown = size_with (length f.memory) start size; cost = extension_cost f grown }` |
| `unary cost op f` | `one`, then `finished _ (op a)` |
| `binary cost op f` | `two`, then `finished _ (op a b)`: `a` is the top of the stack |
| `ternary cost op f` | `three`, then `finished _ (op a b c)` |

Of `u256` (in a clause after `ghost { use Rattle.u256.specs as u256specs };`, which `ops.rt` has):
`u256specs.word x` is the number of a word, `u256specs.M` is 2^256, and `u256specs.of_word n` is the
word of a number below 2^256. A spec file imports them with
`from Rattle.u256.specs.Words use M, word` and `from Rattle.u256.specs.OfWord use of_word`.

## Contract templates

A function that changes the frame and returns `Result<(), Exit>` (every instruction):

```rattle
fn add(frame: &mut Frame) -> Result<(), Exit>
    ensures step { elim (specs.binary 3 (λ x y. u256specs.of_word ((u256specs.word x + u256specs.word y) % u256specs.M)) frame.old) [ inl next ↦ (result ≡ Ok tt) × (frame.new ≡ next) | inr exit ↦ result ≡ Err exit ] }
```

The same for one that also returns a value, and for one with `&Frame`:

```rattle
    ensures step { elim (specs.popped self.old) [ inl it ↦ (result ≡ Ok it.0) × (self.new ≡ it.1) | inr exit ↦ result ≡ Err exit ] }
    ensures step { elim (specs.two frame.old cost) [ inl it ↦ (result ≡ Ok (it.0, it.1)) × (frame.new ≡ it.2) | inr exit ↦ result ≡ Err exit ] }
    ensures step { elim (specs.peeked self.now depth) [ inl value ↦ result ≡ Ok value | inr exit ↦ result ≡ Err exit ] }
```

The other three instructions that are done:

```rattle
sub:    specs.binary 3 (λ x y. u256specs.of_word ((u256specs.word x + u256specs.M - u256specs.word y) % u256specs.M)) frame.old
lt:     specs.binary 3 (λ x y. u256specs.of_word (cond (ltb (u256specs.word x) (u256specs.word y)) 1 0)) frame.old
iszero: specs.unary 3 (λ x. u256specs.of_word (cond (eqb (u256specs.word x) 0) 1 0)) frame.old
```

Steps for an instruction of this kind:

1. Read the contract of the `u256` function that it calls (`u256/src/*.rt`). If it is one clause
   `specs.word result ≡ E`, the pushed word is `u256specs.of_word E`, with `self` as `x` and `other`
   as `y`. If it is a pair of clauses on a `bool` (`when_true`, `when_false`), add one more clause
   `ensures value { result ≡ ... }` to that function in `u256` and prove it there (`lt` and
   `is_zero` have one now: `result ≡ ltb (specs.word self) (specs.word other)` and
   `result ≡ eqb (specs.word self) 0`). `auto` proved both. Never change a clause that is there.
2. Write the clause with `specs.unary`, `specs.binary` or `specs.ternary`, the cost as a numeral
   (`VERY_LOW` is 3, `LOW` 5, `MID` 8, `HIGH` 10, `BASE` 2), and the operation as a `λ`.
3. Build. `auto` proved all four of these with no answer.
4. Break the body (other operation, operands swapped, other cost) and see the build refuse it.

An instruction of another kind gets a spec function of its own in `specs/` (a new file, with
`pub mod NAME` and `pub from Rattle.engine.specs.NAME use *` in `specs/Lib.antt`), written with
`and_then` over the parts above in the order of the code, and the same `elim` clause.

## Conditions inside an `ensures`

The code is defensive: it saturates sums and returns `fault()` (`Unsupported(10)`) for an index
that cannot be out of range. Where that can only happen if a precondition fails, the contract has
the condition as a hypothesis, never as a `requires`:

| Function | Clause |
|---|---|
| `memory_cost` | `size_in_bytes + 31 < 2 ^ 37 → result ≡ specs.memory_cost size_in_bytes`, and without condition `result ≡ specs.saturated_memory_cost size_in_bytes` |
| `words_of` | `size + 31 < 2 ^ 64 → result ≡ specs.words size` |
| `size_with` | `start + size + 31 < 2 ^ 64 → result ≡ specs.size_with current start size` |
| `extension_cost` | `size + 31 < 2 ^ 37 → length self.now.memory + 31 < 2 ^ 37 → result ≡ specs.extension_cost self.now size`, and `size ≡ length self.now.memory → result ≡ 0` |
| `slice` | `start + size ≤ length self.now.memory → result ≡ Ok (record { now = specs.sliced self.now start size })` |
| `read` | `start + size ≤ length self.now.memory → result ≡ Ok (specs.sliced self.now start size)` |
| `write` | `start + length bytes.now ≤ length self.old.memory → (result ≡ Ok tt) × (self.new ≡ specs.written self.old start bytes.now)` |

`touch` has no condition: its range is at most 2^32 + 2^32, and where the memory is already
larger the cost is 0 by the second clause of `extension_cost`. An instruction that reads or
writes memory has to show the condition of `read` or `write` itself: after
`frame.extend(touch.grown)` the memory is `specs.extended f grown`, whose length is at least
`start + size` because `specs.size_with` is.

`peek` and `poke` have no condition either: their `fault()` branch is proved unreachable.

## How goals are named and answered

- A function `f` of `ops.rt` has the goals `ops-f-returns-clause-step` (for the clause named
  `step`) and one more for each `?`: `ops-f-returns-in_err-x-clause-step`, where `x` is the first
  name that the `let` binds. A method of `Frame` is `frame-impl-Frame-NAME-...`, a free function of
  `frame.rt` is `frame-NAME-...`. A clause with no name gives `-returns`. A loop gives
  `-loop-VAR-init` and `-loop-VAR-preserved`. Never guess: the build prints each open goal with
  its name, its facts and the text to paste.
- An answer is `pub NAME : goal.NAME-goal`, then `NAME known = ...`, in a file of `proofs/` with
  the header of `proofs/Ops.antt` (copy its first lines; the module name is the name of the file)
  and a line `pub mod FILE` in `proofs/Lib.antt`. Put the answers of a group of instructions in a
  file of their own, so that helpers do not edit the same file.
- Facts are fields of `known`, as printed: `known.two-x.ensures.step` (the clause `step` of the
  call `two` bound to `x`), `known.in_ok-x.is`, `known.in_ok-x.field-0.0` (the first operand),
  `known.sub.result`, `known.sub.ensures.difference`, `known.sub.range-w0`, `known.done.ensures.step`,
  `known.end-frame`. To list them, write `known.zzz` in an answer: the error names every field.
- `grind` with no `only` reads all of `known`; `grind only (a, b)` uses just those facts and is
  faster and steadier. `grind (auto, lemma)` adds lemmas to what the default tactic has.

SUB by hand, from `proofs/Ops.antt` (it builds; `auto` also proves SUB with no answer):

```antt
-- The operands did not come: the reason is the one that `two` gave.
pub ops-sub-returns-in_err-x-clause-step : goal.ops-sub-returns-in_err-x-clause-step-goal
ops-sub-returns-in_err-x-clause-step known = grind only (known.two-x.ensures.step, known.in_err-x.is, known.end-frame)

-- The operands came. The word that `sub` returns is the word of its number, and `done` pushes it.
pub ops-sub-returns-clause-step : goal.ops-sub-returns-clause-step-goal
ops-sub-returns-clause-step known =
  let x = known.in_ok-x.field-0.0 in
  let y = known.in_ok-x.field-0.1 in
  let it = known.sub in
  let pushed : it.result ≡ of_word ((word x + M - word y) % M) =
    of_word_is it.result ((word x + M - word y) % M) it.range-w0 it.range-w1 it.range-w2 it.range-w3 it.ensures.difference in
  grind only (pushed, known.two-x.ensures.step, known.in_ok-x.is, known.done.ensures.step)
```

`of_word_is : (x : U256) (n : ℕ) → x.w0 < W → x.w1 < W → x.w2 < W → x.w3 < W → word x ≡ n → x ≡ of_word n`
turns a contract of `u256` (`word result ≡ n`) into the word itself. The ranges of a returned word
are `known.CALL.range-w0` to `range-w3`.

A `match` on a library call, from `proofs/Frame.antt`. Split on the branch, and turn the fact of
`get` into its two parts with `rw`:

```antt
pub frame-impl-Frame-peek-returns-clause-step : goal.frame-impl-Frame-peek-returns-clause-step-goal
frame-impl-Frame-peek-returns-clause-step known =
  elim known.match-get.branch [
    inl way ↦
      let got = rw way.in-Some.is at known.get.ensures.value in
      grind (with_elements, got.0, got.1)
  | inr way ↦
      let none = rw way.in-None.is at known.get.ensures.value in
      let fits : known.wrapping_sub-2.result < length known.deref.result.now = grind in
      absurd (none fits)
  ]
```

## What `auto` does alone, and what it does not

Alone (no answer): `charge`, `give_back`, `push`, `poke`, `advance`, `size_with`,
`extension_cost`, `read`, `words_of`, `small`, `position`, `range`, `Frame::new`, the clause
`saturated` of `memory_cost`, `done`, `one`, `two`, `three`, `constant`, `length`, `touch`, `add`,
`sub`, `lt`, `iszero`, the goals of each `?`, and the new clauses of `lt` and `is_zero` in `u256`.
It unfolds the spec functions, splits on their `cond`s, and does linear arithmetic, also with `/`
and `%` by a numeral. So straight-line code whose callees all have complete contracts needs
nothing.

It needs an answer for:

- A `match` or `if` that joins before the result (`pop`, `peek`, `is_jump_destination`, `slice`,
  `extend`, `buffer_read`): split with `elim known.match-NAME.branch [ inl way ↦ .. | inr way ↦ .. ]`.
- The result of `xs.get(i)` or `get_mut`: its fact is `Gets fits picks result`, which is usable
  only after `rw way.in-Some.is at known.get.ensures.value` (then `.0` is `fits` and `.1` is `picks`)
  or `rw way.in-None.is at ..` (then it is `fits → ⊥`).
- `get_or` from `get_elem?`, `take`, `drop`, `set`, `++`: add `with_elements`, `at_bound`,
  `append_assoc`, `append-nil` or a lemma of `native.List` to the call of `grind`, with its
  arguments given where it does not match by itself.
- `resize` and `extend_from_slice`: their fact is `Appends ..`, an existential. `filled` (in
  `proofs/Lists.antt`) and `equal_appends` (the library) turn it into `new ≡ old ++ added`.
- A product of two variables (`words * words`): prove the bound as a lemma (`small_square`) and
  pass it.
- A loop: an invariant in `proofs/Invariants.antt`, stated on what is left
  (`now.valid ++ destinations_from now.«data» now.op-iterator ≡ destinations now.code.now`), so
  that it holds at the start by computing and gives the contract when nothing is left.

## Pitfalls

- A callee with no contract gives the caller nothing, even a private one in the same file. Give
  each helper a complete contract first.
- The contract of a call is all that a caller knows of it. Two calls of `memory_cost` with the
  same argument were not known to be equal while its only clause had a condition; hence the clause
  `saturated`. Give a function whose main clause has a condition a second, unconditional one if a
  caller compares two of its results.
- `memory_cost` is exact for `size + 31 < 2 ^ 37`, not for `size < 2 ^ 37`: at 2^37 - 1 bytes the
  square of the word count saturates.
- AnTT reserves `data`, `record`, `open`, `elim`, `module` and more (REFERENCE.md lists them). A
  spec cannot name an argument so, and an invariant writes the variable `data` of the code as
  `now.«data»`. A parameter of a function with a clause must not be named `result` or `length`.
- In a clause, an enum variant of this crate is `types.Halt 1`; in a spec file it is `Halt 1`
  after `from Rattle.engine.types use Halt`. The reasons are numerals there (`common/src/lib.rt`
  has the constants).
- A tuple is flat: `it.0`, `it.1`, `it.2`. `result ≡ Ok (it.0, it.1)` matches a returned pair, and
  `result ≡ Ok it` works when `it` is the whole pair. A returned `&[u8]` is
  `record { now = LIST }`.
- `a ++ b ++ c` is `(a ++ b) ++ c`.
- A numeral whose type nothing fixes is an error (`replicate count 0` in a lemma): bind it as an
  argument of type `ℕ`.
- `fault()` has the contract `result ≡ types.Unsupported 10` (since stage 3). The branches that
  return it in `frame.rt` are still proved unreachable (`absurd`), or put under a condition.
- An answer replaces the default tactic for that goal only. Its name must be the goal name
  without `-goal`, and it must be `pub`.
- The crate of `reference/` is named `engine`: modules are `Rattle.engine.specs.Machine`,
  `Rattle.engine.crate.needs`, `Rattle.engine.crate.proofs.Lists`.
- Run one `bazel` at a time in a working copy. Read a log with
  `grep -n "^error\|^    goal" LOG | cut -c1-300`, then one context with `sed -n A,Bp LOG | cut -c1-900`.
- Finish by planting bugs. Each of these was refused by the build: stack limit 1025; memory cost
  with 4 a word or `/ 256`; `pop` returning the second item or halting with reason 3; PUSH data
  one byte short or not skipped for PUSH1; `peek` one item too deep; `write` one byte late;
  `buffer_read` padding with 1; `extend` shrinking; `charge` keeping the gas; `two` charging
  before it pops or swapping its operands; `done` advancing by 2; ADD subtracting or costing 5;
  SUB and LT with operands swapped; ISZERO negated; `touch` ignoring the present size; `small`
  allowing 2^32 + 1; a false `of_word_is`; `lt` of `u256` as `<=`.

## Checks

```sh
bazel build //reference:engine --jobs 8          # proves the crate (30 to 60 s)
bazel build //u256 --jobs 8
bazel build //cli:evm_rattle.unproved --jobs 8 && ~/work/venv/bin/python harness/run.py bazel-bin/cli/evm_rattle.unproved --jobs 8 --quiet
#   entries 14664: pass 11990, fail 0, unsupported 2674, harness-error 0
bazel build //cli:evm-rattle --jobs 8            # the whole proved program
```
