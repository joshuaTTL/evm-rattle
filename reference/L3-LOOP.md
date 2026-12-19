# L3 stage 3: one instruction by its opcode, and the loop inside the frame

State: `bazel build //reference:engine` proves that the loop over the instructions that stay inside
a frame returns exactly what a specification function of the frame returns, for every frame. This
page is for whoever gives the fast interpreter the same contract.

## The shape of the code

An instruction is of one of two kinds.

| Kind | Which | Run by | Contract |
|---|---|---|---|
| Asks the host | BALANCE 0x31, EXTCODESIZE 0x3b, EXTCODECOPY 0x3c, EXTCODEHASH 0x3f, SELFBALANCE 0x47, SLOAD 0x54, SSTORE 0x55, TLOAD 0x5c, TSTORE 0x5d, LOG0 to LOG4 0xa0 to 0xa4, CREATE 0xf0, CALL 0xf1, CALLCODE 0xf2, DELEGATECALL 0xf4, CREATE2 0xf5, STATICCALL 0xfa, SELFDESTRUCT 0xff | `ops::host_step(frame, host, env, message, op)` | none (it is total) |
| Stays in the frame | every other opcode, also those that are no instruction | `ops::local(frame, env, message, op)`, which has no host parameter | complete |

`ops::asks_host(op)` tells them apart. Three files hold the loop:

| File | Holds | Same in both interpreters |
|---|---|---|
| `src/ops.rt` | `asks_host`, `local`, `host_step`, `enum Stop { Done, Host(u8) }`, every instruction | yes |
| `src/run.rt` | `run(frame, host, env, message)`: calls `local::run`; on `Stop::Host(op)` calls `ops::host_step` and goes round. No contract. Total by a run-time check that the gas went down. | yes |
| `src/local.rt` | `run(frame, env, message) -> Result<Stop, Exit>`: the loop over the instructions that stay in the frame. It stops before an instruction that asks the host and names its opcode. | **no: this is the one file that differs** |

So between two instructions that ask the host, both interpreters take the frame from the same
value to the same value and stop at the same place, and everything else is the same text.

## The specification (`specs/Run.antt`)

What one instruction does, and how a run ends:

```antt
pub data Step : Type 0 where
  Goes : frame-Frame → Step       -- `Ok`, leaving this frame (which may have stopped running)
  Reverts : frame-Frame → Step    -- `Err Revert`, leaving this frame
  Fails : frame-Exit → Step       -- `Err` with this reason; nothing is said of the frame

abbrev pub Does : Step → Result ⊤ frame-Exit → frame-Frame → Type 0
Does step result left =
  elim step [
    Goes next ↦ (result ≡ Ok tt) × (left ≡ next)
  | Reverts kept ↦ (result ≡ Err Revert) × (left ≡ kept)
  | Fails exit ↦ result ≡ Err exit
  ]

pub data Outcome : Type 0 where
  Stopped : frame-Frame → ops-Stop → Outcome   -- `Ok(stop)`, leaving this frame: done, or at a host instruction
  Reverted : frame-Frame → Outcome             -- `Err Revert`, leaving this frame
  Failed : frame-Exit → Outcome                -- `Err` with this reason; nothing is said of the frame

abbrev pub Ends : Outcome → Result ops-Stop frame-Exit → frame-Frame → Type 0
Ends outcome result left =
  elim outcome [
    Stopped last stop ↦ (result ≡ Ok stop) × (left ≡ last)
  | Reverted kept ↦ (result ≡ Err Revert) × (left ≡ kept)
  | Failed exit ↦ result ≡ Err exit
  ]
```

`settled` turns the `frame-Frame ⊎ frame-Exit` of a group of instructions into a `Step` (`inl next`
is `Goes next`, `inr exit` is `Fails exit`), and `unwound` does the same for `specs.reverted`
(`inl kept` is `Reverts kept`). A failure is never `Revert`: `RunReverts.local_never_fails_reverted`
and `run_never_fails_reverted`. So wherever the code returns `Err(Exit::Revert)`, the specification
names the frame that is left.

One instruction, by cases on the opcode as the code has them:

```antt
abbrev pub asks_host : ℕ → Bool
asks_host op =
  eqb op 49 || eqb op 59 || eqb op 60 || eqb op 63 || eqb op 71
  || eqb op 84 || eqb op 85 || eqb op 92 || eqb op 93
  || (leb 160 op && leb op 164)
  || eqb op 240 || eqb op 241 || eqb op 242 || eqb op 244 || eqb op 245 || eqb op 250 || eqb op 255

abbrev pub frames : ℕ → frame-Frame → Step
frames op f =
  cond (eqb op 243) (settled (return_ f)) (                                          -- RETURN
  cond (eqb op 253) (unwound (reverted f)) (                                         -- REVERT
  no_instruction))

abbrev pub local : Env → Message → ℕ → frame-Frame → Step
local env message op f =
  cond (asks_host op) (Fails (Unsupported 10)) (
  cond (ltb op 16) (settled (arithmetic op f)) (                                     -- 0x00 to 0x0f
  cond (ltb op 32) (settled (comparison op f)) (                                     -- 0x10 to 0x1f
  cond (eqb op 32) (settled (keccak f)) (                                            -- KECCAK256
  cond (ltb op 48) no_instruction (                                                  -- 0x21 to 0x2f
  cond (ltb op 64) (settled (environment env message op f)) (                        -- 0x30 to 0x3f
  cond (ltb op 80) (settled (block env op f)) (                                      -- 0x40 to 0x4f
  cond (ltb op 96) (settled (storage message.code op f)) (                           -- 0x50 to 0x5f
  cond (ltb op 128) (settled (push_n message.code (op - 95) f)) (                    -- PUSH1 to PUSH32
  cond (ltb op 144) (settled (dup_n (op - 128) f)) (                                 -- DUP1 to DUP16
  cond (ltb op 160) (settled (swap_n (op - 143) f)) (                                -- SWAP1 to SWAP16
  cond (ltb op 240) no_instruction (                                                 -- 0xa0 to 0xef
  frames op f))))))))))))                                                            -- 0xf0 to 0xff
```

`no_instruction` is `Fails (Halt 4)`. `specs.environment`, `specs.block` and `specs.storage` are
now plain functions to `frame-Frame ⊎ frame-Exit` (they were `Option`s with `None` for the host
instructions): the host instructions are no case of them, and `local` never reaches them with one.
`ops::local` is never called with an opcode that asks the host; it would return `Err(fault())`, and
the first line of `specs.local` says exactly that.

The loop, by recursion on a fuel number:

```antt
abbrev pub opcode : List ℕ → frame-Frame → ℕ
opcode code f = get_or code f.pc 0

abbrev pub continued : (frame-Frame → Option Outcome) → Step → Option Outcome
continued rest step =
  elim step [
    Goes next ↦ cond next.running (rest next) (Some (Stopped next Done))
  | Reverts kept ↦ Some (Reverted kept)
  | Fails exit ↦ Some (Failed exit)
  ]

abbrev pub run : ℕ → Env → Message → frame-Frame → Option Outcome
run zero env message f = None
run (suc fuel) env message f =
  cond (ltb f.pc (length message.code))
    (cond (asks_host (opcode message.code f))
      (Some (Stopped f (Host (opcode message.code f))))
      (continued (λ next. run fuel env message next) (local env message (opcode message.code f) f)))
    (Some (Stopped f Done))

abbrev pub run_frame : Env → Message → frame-Frame → Outcome
run_frame env message f =
  elim (run (suc f.gas_left) env message f) [ None ↦ Failed (Unsupported 10) | Some outcome ↦ outcome ]
```

`run` is `None` only when the fuel is used up. `RunGas.enough` proves that
`run (suc f.gas_left) env message f` is a `Some` for every frame, so the `None` arm of `run_frame`
never comes and the statements below are never empty.

**The check on the gas is not mirrored; it is proved never to fire.** The code of the loop returns
`Err(fault())` when an instruction left the frame running with no less gas. `RunGas.local_spends`
proves that every instruction of `specs.local` that leaves the frame running lowers the gas, so
`specs.run` has no such case, and in the proof that branch of the code is shown unreachable.

## The contracts, verbatim

```rattle
// src/ops.rt
fn keccak(frame: &mut Frame) -> Result<(), Exit>
    ensures step { elim (specs.keccak frame.old) [ inl next ↦ (result ≡ Ok tt) × (frame.new ≡ next) | inr exit ↦ result ≡ Err exit ] }

fn environment(frame: &mut Frame, env: &Env, message: &Message, op: u8) -> Result<(), Exit>
    ensures step { elim (specs.environment env.now message.now op frame.old) [ inl next ↦ (result ≡ Ok tt) × (frame.new ≡ next) | inr exit ↦ result ≡ Err exit ] }

fn block(frame: &mut Frame, env: &Env, op: u8) -> Result<(), Exit>
    ensures step { elim (specs.block env.now op frame.old) [ inl next ↦ (result ≡ Ok tt) × (frame.new ≡ next) | inr exit ↦ result ≡ Err exit ] }

fn storage(frame: &mut Frame, message: &Message, op: u8) -> Result<(), Exit>
    ensures step { elim (specs.storage message.now.code op frame.old) [ inl next ↦ (result ≡ Ok tt) × (frame.new ≡ next) | inr exit ↦ result ≡ Err exit ] }

fn frames(frame: &mut Frame, op: u8) -> Result<(), Exit>
    ensures step { specs.Does (specs.frames op frame.old) result frame.new }

pub fn asks_host(op: u8) -> bool
    ensures { result ≡ specs.asks_host op }

pub fn local(frame: &mut Frame, env: &Env, message: &Message, op: u8) -> Result<(), Exit>
    ensures step { specs.Does (specs.local env.now message.now op frame.old) result frame.new }

pub fn host_step(frame: &mut Frame, host: &mut Host, env: &Env, message: &Message, op: u8) -> Result<(), Exit>
    // no contract

// src/frame.rt (added, so that a caller knows what the fault is)
pub fn fault() -> Exit
    ensures { result ≡ types.Unsupported 10 }

// src/local.rt
pub fn run(frame: &mut Frame, env: &Env, message: &Message) -> Result<Stop, Exit>
    ensures meaning { (fuel : ℕ) (outcome : specs.Outcome) → specs.run fuel env.now message.now frame.old ≡ Some outcome → specs.Ends outcome result frame.new }
    ensures whole { specs.Ends (specs.run_frame env.now message.now frame.old) result frame.new }
```

`specs.keccak` (KECCAK256 has no memory hypothesis left, and its gas sum is exact, not saturated:
the range is at most 2^32 bytes and growing the memory costs less than 2^48):

```antt
keccak f =
  and_then (popped f) (λ a.
  and_then (popped a.1) (λ b.
  and_then (touched b.1 a.0 b.0) (λ area.
  and_then (charged b.1 (30 + 6 * words area.size + area.cost)) (λ paid.
  finished (extended paid area.grown)
    (of_word (of_big_endian (keccak256 (sliced (extended paid area.grown) area.start area.size))))))))
```

`keccak256` there is `Rattle.keccak.specs.Keccak.keccak256`, the specification of the `keccak` crate.

`meaning` and `whole` say the same thing. `whole` follows from `meaning` at the fuel
`suc frame.old.gas_left` (`RunGas.whole_run`), and `meaning` is what a loop invariant proves.

## The invariant (`proofs/Invariants.antt`)

```antt
abbrev pub local-run {𝓁} : local-run-given {𝓁, _}
local-run = record {
  loop-frame = λ now.
    (fuel : ℕ) (outcome : Outcome)
      → run fuel now.env.now now.message.now now.args.frame.old ≡ Some outcome
      → run fuel now.env.now now.message.now now.frame.old ≡ Some outcome;
  loop-frame-measure = λ now. now.frame.gas_left }
```

Whatever the specification says of the frame at the start, with whatever fuel, it says of the
frame now with the same fuel. One turn uses one instruction of the fuel (`run (suc k) f` becomes
`run k next`), and `more_fuel` gives the fuel back. It holds at the start by `λ fuel outcome is. is`
(the default tactic finds that).

The outer loop of `src/run.rt` has `turns = λ _. Unit {0}; turns-measure = λ now. now.frame.gas_left`.
The recursive functions are now `run::run` (size `8 * (1025 - depth) + 4`) and `ops::host_step`
(`+ 3`), in place of `ops::step` and `ops::frames`.

## The lemmas

`proofs/RunLemmas.antt` (no goal cited). The first group is about one turn of the loop with the
instruction left open, so that no proof looks into an instruction:

| Lemma | Says |
|---|---|
| `turn rest code f asks op step` | One turn of `specs.run`, with `asks_host`, `opcode` and `local` as parameters. `run (suc k) env message f` is `turn (λ next. run k env message next) message.code f (asks_host op) op (local env message op f)` by computing. |
| `more_fuel` | `run fuel env message f ≡ Some o → run (suc fuel) env message f ≡ Some o` |
| `run_at_end`, `run_at_host`, `run_inside` | What an answer of `run` is past the end of the code, at a host instruction, and at any other instruction |
| `continued_ok`, `continued_err` | What `continued` makes of a step, given that the code returned `Ok` or `Err` |

The second group is what a loop cites at its exits. In each, `f` is the frame before the
instruction, `op` its opcode with `op ≡ opcode message.code f`, and `is` is what the invariant gives:

| Exit of the loop | Lemma | Gives |
|---|---|---|
| past the end of the code, `Ok(Stop::Done)` | `at_end fuel env message f o is past` | `Ends o (Ok Done) f` |
| a host instruction, `Ok(Stop::Host(op))`, frame untouched | `at_host … is inside at host same kept` | `Ends o stop left` |
| the instruction returned `Err(exit)` | `at_error … is inside at not_host does failed` | `Ends o (Err exit) left` |
| the instruction left the frame not running, `Ok(Stop::Done)` | `at_done … does fine ended` | `Ends o (Ok Done) left` |
| the loop goes round | `at_next … does fine runs` | `run fuel env message left ≡ Some o`, the invariant again |
| the gas did not go down | `RunGas.spends … does fine runs` | `left.gas_left < f.gas_left`, so that exit is `absurd` |

`does` is `Does (local env message op f) result left`: for `ops::local` it is the clause `step` of
the call.

The third group is for `ops::local` itself: `Gives`, `settled_does`, `by_group`, and `dispatch` with
`dispatched`, which says to which group an opcode goes by its high four bits.

`proofs/RunGas.antt`: `NAME_spends` for each group (by `grind`), `local_spends`
(`local env message op f ≡ Goes next → next.running ≡ true → next.gas_left < f.gas_left`), `spends`
(the same from the facts of the code), `answers` and `enough` (the run has an answer with more
fuel than gas), `whole` (`run (suc f.gas_left) env message f ≡ Some (run_frame env message f)`) and
`whole_run` (`meaning` gives `whole`).

`proofs/RunReverts.antt`: `NAME_quiet` for each group, `local_never_fails_reverted`,
`run_never_fails_reverted`.

`proofs/Run.antt` has the answers: `ops-keccak-returns-clause-step`, `ops-local-returns-clause-step`,
`local-run-prove` (the opcode that the loop read is `specs.opcode`), and one answer for each exit of
the loop and each of the two clauses. The default tactic proves `asks_host`, `frames`,
`environment`, `block`, `storage`, `host_step`, the outer `run`, and the exits of the loop that
cannot happen.

## What the fast interpreter has to prove

Its `src/local.rt` gets the same signature and the same two clauses, word for word:

```rattle
pub fn run(frame: &mut Frame, env: &Env, message: &Message) -> Result<Stop, Exit>
    ensures meaning { (fuel : ℕ) (outcome : specs.Outcome) → specs.run fuel env.now message.now frame.old ≡ Some outcome → specs.Ends outcome result frame.new }
    ensures whole { specs.Ends (specs.run_frame env.now message.now frame.old) result frame.new }
```

Then `run.rt`, `ops.rt`, `system.rt` and `lib.rt` are the same text over either, and "for one call
frame the fast interpreter returns what the reference returns" is these two contracts side by side.
`specs/Run.antt`, `proofs/RunLemmas.antt`, `proofs/RunGas.antt` and `proofs/RunReverts.antt` cite no
goal and can be copied as they are.

1. **The invariant** is the one above, about the frame that the loop stands for. With the counter
   and the gas in local variables that frame is
   `specs.with_gas (specs.with_pc now.frame.old now.pc) now.gas`; state the invariant with it, and
   add what else the loop relies on (for example `now.pc` and `now.gas` in range). Measure: the gas.
2. **The opcode.** After reading the byte, state once
   `prove! { op ≡ specs.opcode message.now.code FRAME };` and answer it as `local-run-prove` does
   (`rw known.in-Some.is at known.get.ensures.value`, then `grind (with_elements, …)`).
3. **Each exit** is one lemma of the table. `left` is the frame as the loop leaves it in
   `frame.new`, so the locals have to be written back before every `return`, also before
   `return Ok(Stop::Host(op))`, where `left ≡ f`.
4. **An arm that calls `ops::local`** has `does` from the clause `step` of the call, as in the
   reference loop.
5. **An inline arm** for the opcode `N` has to give `Does (local env message N f) result left`
   itself. For a numeral `N`, `specs.local env message N f` computes to the instruction: for
   example `specs.local env message 1 f` is `settled (binary 3 (λ x y. …) f)`. So show from the
   facts of the arm that the specification of the instruction at `f` is `inl left` where the arm
   returned `Ok`, and `inr exit` where it returned `Err(exit)`; then `Does` holds by computing
   (`(refl, refl)`, or the equation of the results). `RunLemmas.by_group` does this step for an
   equation `step ≡ settled it`. The opcode of the arm comes as `op ≡ N` from the `match`; pass `N`
   for `op` and `N ≡ opcode …` for `at`.
6. **The gas.** The specification has no check on the gas. An inline arm that goes round has to
   show the measure anyway (its instruction charges at least 1). After `ops::local`,
   `RunGas.spends` gives `left.gas_left < f.gas_left`, so the fast loop may drop the run-time check
   or keep it and prove its branch `absurd` as the reference does.
7. **`running`.** After every instruction `specs.run` looks at `next.running` and stops with
   `Stopped next Done` if it is false, also after an instruction that does not change it. The
   reference loop tests it after each instruction. A loop that tests it only after `ops::local`
   needs `running ≡ true` of its frame in the invariant, which the contract does not give at entry
   (there is no `requires`). So test `frame.running` once before the loop and take the plain path
   (the text of the reference loop) if it is false, or carry the flag as a local.
8. **Plant bugs** when it proves: the list at the end of this page.

## Planted bugs that the build refuses

In the reference crate each of these makes `bazel build //reference:engine` fail: the loop not
stopping when `running` is false (or stopping when it is true); the loop reading the instruction at
`pc + 1`; `local` sending 0x80 to 0x8f to `swap_n`; `local` passing `low` instead of `low + 1` to
`push_n`; KECCAK256 charging 3 gas a word; `frames` treating 0xfd as RETURN; `asks_host` forgetting
0x54; the loop not stopping at an instruction that asks the host (or answering `Stop::Done` there).

## Checks

```sh
bazel build //reference:engine --jobs 8
bazel build //cli:evm_rattle.unproved --jobs 8 && ~/work/venv/bin/python harness/run.py bazel-bin/cli/evm_rattle.unproved --jobs 8 --quiet
#   entries 14664: pass 11990, fail 0, unsupported 2674, harness-error 0
bazel build //cli:evm-rattle --jobs 8
```

`interp/` does not build until its `local.rt` exists and its copies of the shared files are
brought up to these.
