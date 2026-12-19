# L4, part 1: calls, creates and one whole message

State: `bazel build //reference:engine` proves that every function on the path from
`process_message_call` down (`set_delegation`, `process_message`, `process_create_message`, the
loop of a frame, the dispatch of the host instructions, the four calls, the two creates,
SELFDESTRUCT) returns exactly what a specification function of the old frame and the old host
returns, and leaves exactly the host that it names, for every input for which the specification
has an answer. Where it has none is listed under "What is not said". The specification is in
`specs/Messages.antt`; the lemmas are in `proofs/Messages.antt` (they cite no goal); the answers
are in `proofs/System.antt` (`system.rt`) and `proofs/Turns.antt` (`run.rt`, `process_message`).

Read `L3-RECIPE.md` and `L3-LOOP.md` first: this page uses their vocabulary (`Act`, `Acts`,
`under`, `within`, `run_frame`, `Outcome`).

## The shape

- **Everything carries the host that is left, failures included.** An instruction is an `Act`
  (`Proceeds frame host`, `Unwinds frame host`, `Aborts exit host`), a message is an `Answer`:

  ```antt
  abbrev pub Answer : Type 0
  Answer = Result FrameResult Refusal × Host        -- what `process_message` returns, and the host left
  abbrev pub Child : Type 0
  Child = Host → Message → Option Answer            -- the meaning of the messages that an instruction starts
  ```

  (`Refusal` is the struct `common::Unsupported`; in this file `Halted`, `Undone` and `Success`
  are the variants of `common::Status`, and `Halt`, `Revert`, `Unsupported` those of `frame::Exit`.)
- **Recursion by fuel through a child function.** The specification of an instruction that starts
  a message takes the meaning of that message as the parameter `child`, so no specification of an
  instruction is recursive. `None` means "not known": the fuel ran out below. Only
  `process_message` and `turns` are recursive, both on the fuel:

  ```antt
  turns : ℕ → Child → Env → Message → frame-Frame → Host → Option Act      -- `run::run`
  process_message : ℕ → Env → Host → Message → Option Answer
  process_message zero env h m = None
  process_message (suc fuel) env h m =
    elim (execute fuel (process_message fuel env) env m
           (fresh m.code m.gas (index_of h m.current_target)) (entered h m)) [
      None ↦ None
    | Some act ↦ ended (checkpoint h) act ]
  ```

  One fuel counts the turns of the loop of each frame and the depth of the messages below.
- **Contracts by fuel.** Each contract says: for every fuel and every answer, if the specification
  with that fuel is `Some answer`, then the result, the frame left and the host left are that
  answer. The child of every instruction is `specs.process_message fuel env.now`, with the fuel
  bound by the contract, so a caller uses the contract of the function that it calls at the very
  fuel of its own hypothesis. No proof of a contract needs "more fuel never changes an answer" for
  messages; the loop needs it for its turns only (`more_turns`).

## The specification functions (`specs/Messages.antt`)

| Name | Code | Says |
|---|---|---|
| `selfdestruct is_static f h : Act` | `system::selfdestruct` | pop the beneficiary; find and warm its account; read alive and the balance of `f.target`; charge `selfdestruct_gas`; static halts (6); move the balance; an account created in this transaction gets balance 0 and is doomed; `running = false` |
| `delegation h index address`, `delegation_host h index address` | `system::access_delegation` | the tuple `(delegates, code address, code, access gas)` and the host left |
| `ranges f` | `system::pop_ranges` | the four pops, the two `range`s, the grown size and its gas, as `(system-Ranges × frame) ⊎ Exit` |
| `is_valid_delegation bytes`, `delegated_address bytes` | `lib.rt` | 23 bytes starting 0xef0100; the address in bytes 3 to 22 |
| `call_message message call input` | the child `Message` of `generic_call` | every field |
| `call_returned call f answer : Act` | the end of `generic_call` | out of scope ends the caller; else gas back, push 1 or 0, copy `min output_size (length output)` bytes, set the return data |
| `generic_call child message call f h : Option Act` | `system::generic_call` | return data cleared; at depth 1024 gas back and push 0; else the child and `call_returned` |
| `call`, `callcode`, `delegatecall`, `staticcall child message f h : Option Act` (each is its shape, `call_given sends message f h` and so on, with `sends = generic_call child message`) | the four instructions | operands, account access, delegation, `saturated_message_call_gas`, the charge, (CALL: static with value halts 6), memory grown, (CALL, CALLCODE: balance read, `call_refused` if too low), `generic_call`, counter + 1 |
| `created child h m : Option Answer`, `deposited mark target answer` | `process_create_message` | find the target, clear storage, mark created, nonce + 1; the child; then `code_deposit`, `set_code` or `reverted` |
| `create_message`, `create_returned address f answer` | the child of `generic_create`, and its end | every field; address or 0 pushed, return data |
| `generic_create child message endowment address init_code f h` | `system::generic_create` | init code size, the 63/64 rule, static, the three refusals (gas back, push 0), find and warm the address, nonce + 1, collision (push 0), the create message |
| `create_operands salted f`, `create child message salted f h` (the shape `create_given makes message salted f h` with `makes = generic_create child message`) | `system::create_operands`, `system::create` | pops, `saturated_create_gas`, memory, init code; the address; `generic_create`; counter + 1 |
| `host_step child message op f h : Option Act` | `ops::host_step` | the 21 opcodes that ask the host; any other is `Aborts (Unsupported 10) h` |
| `after_host rest it`, `turns fuel child env message f h` | `run::run` | `run_frame`, then the host instruction, and again while the frame runs. The check of the code on the gas is no case: it never fails (`host_spent`) |
| `is_precompile address`, `precompiled address input f h`, `precompile_ended`, `execute fuel child env message f h` | `lib.rt` | a precompile whose message has precompiles disabled does nothing; SHA-256 (2), RIPEMD-160 (3), the identity (4), MODEXP (5) and BLAKE2 F (9) leave their gas and output, or halt (10); the ones out of scope halt or end with their reason (`unsupported_run`); else `turns` |
| `entered h m`, `ended mark act : Option Answer` | the start and the end of `process_message` | target found, value moved; success, revert (host rolled back), halt (rolled back, gas 0), out of scope (host as left). `Aborts Revert` is `None`: it never happens |
| `process_message fuel env h m`, `process_create_message fuel env h m` | the same | above; `process_create_message fuel env h m = created (process_message fuel env) h m` |
| `delegation_code address` | `lib::delegation_code` | 0xef0100 and the 20 bytes, or nothing for the zero address |
| `authorized chain_id auth h : Bool × Host`, `authority_set` | `lib::apply_authorization` | one authorization: the five checks that leave the host alone; no signer is out of scope (`true`); the authority found and made warm; code that is no delegation or another nonce ends it; else refund 12500 if the account exists, the code set, the nonce + 1 |
| `delegated chain_id auths h : Bool × Host` | the loop of `set_delegation` | the authorizations in order, stopping at one that is out of scope |
| `set_delegation env m h : Bool × Host × Message` | `lib::set_delegation` | `delegated`, then the code of the message read again from the account of its code address |
| `message_called fuel env h m`, `process_message_call fuel env h m` | `lib::process_message_call` | a create whose address is taken halts (9), another is `process_create_message`; a call applies the authorizations if there are any (out of scope: `Err` 8), then a target whose code is a delegation runs the code of its delegate (found, made warm, precompiles disabled), then `process_message` |

Where the code saturates a sum, the specification has the same `min … LIMIT`
(`min (call_extra_gas …) LIMIT`, `saturated_message_call_gas`, `min (g.0 + r.cost) LIMIT`,
`saturated_create_gas`): it says what the code computes for every input. The lemmas of
`proofs/Calls.antt` and `proofs/Rules.antt` turn these into the exact rules where the gas is in
range.

## The contracts, verbatim

```rattle
// src/system.rt
fn address_of(word: U256) -> U256
    ensures value { result ≡ specs.address_of word }
pub fn succeeded(status: Status) -> bool                    // replaces `Status::is_success`, which has no contract
    ensures value { result ≡ specs.is_success status }
fn access_delegation(host: &mut Host, index: usize, address: U256) -> (bool, U256, Vec<u8>, u64)
    ensures value { result ≡ specs.delegation host.old index address }
    ensures left { host.new ≡ specs.delegation_host host.old index address }
fn generic_call(frame: &mut Frame, host: &mut Host, env: &Env, message: &Message, call: Call) -> Result<(), Exit>
    ensures meaning { call.input_start + call.input_size ≤ length frame.old.memory → call.output_start + call.output_size ≤ length frame.old.memory → (fuel : ℕ) (act : specs.Act) → specs.generic_call (specs.process_message fuel env.now) message.now call frame.old host.old ≡ Some act → specs.Acts act result frame.new host.new }
fn pop_ranges(frame: &mut Frame) -> Result<Ranges, Exit>
    ensures step { elim (specs.ranges frame.old) [ inl it ↦ (result ≡ Ok it.0) × (frame.new ≡ it.1) | inr exit ↦ result ≡ Err exit ] }
    ensures covers { elim result [ Ok it ↦ (it.input_start + it.input_size ≤ it.grown) × (it.output_start + it.output_size ≤ it.grown) | Err exit ↦ ⊤ ] }
pub fn call(frame: &mut Frame, host: &mut Host, env: &Env, message: &Message) -> Result<(), Exit>
    ensures meaning { (fuel : ℕ) (act : specs.Act) → specs.call (specs.process_message fuel env.now) message.now frame.old host.old ≡ Some act → specs.Acts act result frame.new host.new }
// callcode, delegatecall, staticcall: the same with specs.callcode, specs.delegatecall, specs.staticcall
fn plain_address(creator: U256, nonce: u64) -> U256
    ensures value { result ≡ u256specs.of_word (specs.create_address (u256specs.word creator) nonce) }
fn salted_address(creator: U256, salt: U256, init_code: &[u8]) -> U256
    ensures value { result ≡ u256specs.of_word (specs.create2_address (u256specs.word creator) (u256specs.word salt) init_code.now) }
fn generic_create(frame, host, env, message, endowment: U256, contract_address: U256, init_code: Vec<u8>) -> Result<(), Exit>
    ensures meaning { (fuel : ℕ) (act : specs.Act) → specs.generic_create (specs.process_message fuel env.now) message.now endowment contract_address init_code frame.old host.old ≡ Some act → specs.Acts act result frame.new host.new }
fn create_operands(frame: &mut Frame, salted: bool) -> Result<(U256, U256, Vec<u8>), Exit>
    ensures step { elim (specs.create_operands salted frame.old) [ inl it ↦ (result ≡ Ok (it.0, it.1, it.2)) × (frame.new ≡ it.3) | inr exit ↦ result ≡ Err exit ] }
pub fn create(frame, host, env, message, salted: bool) -> Result<(), Exit>
    ensures meaning { (fuel : ℕ) (act : specs.Act) → specs.create (specs.process_message fuel env.now) message.now salted frame.old host.old ≡ Some act → specs.Acts act result frame.new host.new }
pub fn selfdestruct(frame: &mut Frame, host: &mut Host, message: &Message) -> Result<(), Exit>
    ensures step { specs.Acts (specs.selfdestruct message.now.is_static frame.old host.old) result frame.new host.new }

// src/ops.rt
pub fn host_step(frame, host, env, message, op: u8) -> Result<(), Exit>
    ensures meaning { (fuel : ℕ) (act : specs.Act) → specs.host_step (specs.process_message fuel env.now) message.now op frame.old host.old ≡ Some act → specs.Acts act result frame.new host.new }

// src/run.rt
pub fn run(frame, host, env, message) -> Result<(), Exit>
    ensures meaning { (fuel depth : ℕ) (act : specs.Act) → specs.turns fuel (specs.process_message depth env.now) env.now message.now frame.old host.old ≡ Some act → specs.Acts act result frame.new host.new }

// src/lib.rt
pub fn is_valid_delegation(code: &[u8]) -> bool
    ensures rule { result ≡ specs.is_valid_delegation code.now }
pub fn delegated_address(code: &[u8]) -> Option<U256>
    ensures rule { result ≡ specs.delegated_address code.now }
fn execute(frame, host, env, message) -> Result<(), Exit>
    ensures meaning { (fuel depth : ℕ) (act : specs.Act) → specs.execute fuel (specs.process_message depth env.now) env.now message.now frame.old host.old ≡ Some act → specs.Acts act result frame.new host.new }
pub fn process_message(host: &mut Host, env: &Env, message: &Message) -> Result<FrameResult, Unsupported>
    ensures meaning { (fuel : ℕ) (answer : specs.Answer) → specs.process_message fuel env.now host.old message.now ≡ Some answer → (result ≡ answer.0) × (host.new ≡ answer.1) }
pub fn process_create_message(host: &mut Host, env: &Env, message: &Message) -> Result<FrameResult, Unsupported>
    ensures meaning { (fuel : ℕ) (answer : specs.Answer) → specs.process_create_message fuel env.now host.old message.now ≡ Some answer → (result ≡ answer.0) × (host.new ≡ answer.1) }
fn delegation_code(address: U256) -> Vec<u8>
    ensures rule { result ≡ specs.delegation_code address }
fn apply_authorization(host: &mut Host, chain_id: U256, auth: &Authorization) -> Result<(), Unsupported>
    ensures refused { elim result [ Ok unit ↦ (specs.authorized chain_id auth.now host.old).0 ≡ false | Err refusal ↦ ((specs.authorized chain_id auth.now host.old).0 ≡ true) × (refusal.reason ≡ 8) ] }
    ensures left { host.new ≡ (specs.authorized chain_id auth.now host.old).1 }
fn set_delegation(host: &mut Host, env: &Env, message: &mut Message) -> Result<(), Unsupported>
    ensures refused { elim result [ Ok unit ↦ (specs.set_delegation env.now message.old host.old).0 ≡ false | Err refusal ↦ ((specs.set_delegation env.now message.old host.old).0 ≡ true) × (refusal.reason ≡ 8) ] }
    ensures left { host.new ≡ (specs.set_delegation env.now message.old host.old).1 }
    ensures reloaded { elim result [ Ok unit ↦ message.new ≡ (specs.set_delegation env.now message.old host.old).2 | Err refusal ↦ ⊤ ] }
pub fn process_message_call(host: &mut Host, env: &Env, message: Message) -> Result<FrameResult, Unsupported>
    ensures meaning { (fuel : ℕ) (answer : specs.Answer) → specs.process_message_call fuel env.now host.old message ≡ Some answer → (result ≡ answer.0) × (host.new ≡ answer.1) }
```

The hypotheses of `generic_call` on the memory are those of `Frame::read` and `Frame::write`
(their contracts have them): the four instructions grow the memory first and show them
(`covers` of `pop_ranges`, `extended_length`).

The invariant of the loop of `run::run` (`proofs/Invariants.antt`):

```antt
turns = λ now.
  (fuel depth : ℕ) (act : Act)
    → turns fuel (process_message depth now.env.now) now.env.now now.message.now now.args.frame.old now.args.host.old ≡ Some act
    → turns fuel (process_message depth now.env.now) now.env.now now.message.now now.frame.old now.host.old ≡ Some act
```

The invariant of the loop of `set_delegation` (`proofs/Invariants.antt`): the authorizations that
are left, applied to the host now, come to what all of them come to from the host at the start.

```antt
loop-auth = λ now.
  delegated now.env.now.chain_id now.auth-iterator now.host.old
    ≡ delegated now.env.now.chain_id now.env.now.authorizations now.args.host.old
```

## Changes to the code (same behaviour)

- `system::address_of`, `plain_address`, `salted_address`, `succeeded`: small
  `#[inline]` functions with a contract around a call whose own contract is about the word only, or
  that has none (`Status::is_success` in `common`).
- `generic_call` pushes `flag` after one `if` (it pushed in both branches).
- `create` is `create_operands` (the part that touches only the frame, `#[inline]`) and the rest.
- The body of the loop of `set_delegation` is `apply_authorization` (`continue` became
  `return Ok(())`), and the code that it sets is made by `delegation_code`; both `#[inline]`.

## The lemmas (`proofs/Messages.antt`)

| Lemma | Says |
|---|---|
| `moved_some`, `moved_err`, `moved_ok`, `called_err`, `called_ok` | what an instruction that ends with `advance(1)` makes of the `Acts` of the call inside it, when the call returned `Err` and when it returned `Ok` |
| `beneath_inl`, `create_with` | a first part that gave a value; the same create under other names for the address and the host |
| `round rest f h outcome step` | one turn of the loop with `run_frame` and `host_step` left open; `turns (suc k) …` is this by computing |
| `after_more`, `round_more`, **`more_turns`** | `turns fuel child env m f h ≡ Some act → turns (suc fuel) child env m f h ≡ Some act` |
| `turns_failed`, `turns_done`, `turns_at_host` | the exits of the loop after `local::run` |
| `after_some`, `after_err`, `after_done`, `after_next`, `acts_ok` | the exits after the host instruction: it failed, it stopped the frame, the loop goes round; an instruction that returned `Ok` went on |
| `bound_some`, `message_some` | a message that has an answer had fuel `suc k`, its code ran to an `act`, and `ended (checkpoint h) act` is the answer |
| `ended_ok`, `ended_halt`, `ended_revert`, `ended_unsupported` | the answer for each way that `execute` returned |
| `Below child more` | `more` answers wherever `child` does, with the same answer |
| `generic_call_more`, `call_more`, `callcode_more`, `delegatecall_more`, `staticcall_more`, `generic_create_more`, `create_more`, `created_more`, `host_step_more`, `turns_more` | `Below child more → F child … ≡ Some act → F more … ≡ Some act` |
| `execute_more` | `Below child more → execute fuel child … ≡ Some act → execute (suc fuel) more … ≡ Some act` |
| **`more_fuel`** | `Below (process_message fuel env) (process_message (suc fuel) env)`: more fuel never changes the answer of a message |
| `later_fuel`, **`fuel_agrees`** | `process_message fuel … ≡ Some answer → process_message (extra + fuel) … ≡ Some answer`; two fuels that both answer give the same answer |
| `more_create_fuel`, `more_called_fuel`, `more_call_fuel`, `later_call_fuel`, **`call_fuel_agrees`** | the same for `process_create_message`, `message_called` and `process_message_call` |

| `…_named` (`balance_named` … `host_step_named`, `turns_named`, `precompiled_named`, **`execute_named`**) | no instruction, loop or message code ends in `Aborts Revert`: a revert leaves its frame (`Unwinds`); built on `RunReverts.run_never_fails_reverted` |
| `ended_answers`, **`message_ends`** | `ended` has an answer for every other end; `execute k (process_message k env) … ≡ Some act → (answer : Answer) × (process_message (suc k) env h m ≡ Some answer)` |

No contract needs these: a contract is used at the fuel of the hypothesis. They say that the
fuel is no part of the meaning: `process_message_call fuel env h m`, where it is `Some`, is one
answer for all fuels.

## What a caller can conclude (the `tx` crate)

From `process_message_call(host, env, message)`:

```
(fuel : ℕ) (answer : specs.Answer)
  → specs.process_message_call fuel env.now host.old message ≡ Some answer
  → (result ≡ answer.0) × (host.new ≡ answer.1)
```

- The result (`Ok` of status, gas left and output, or `Err` of the reason out of scope) and the
  whole host that is left (accounts, storage, transient storage, logs, refund counter, access
  sets, journal) are functions of `env`, the old host and the message alone, wherever the
  specification answers at some fuel; by `call_fuel_agrees` the fuel does not matter.
- A second implementation with the same contract (the fast interpreter, once `interp/` has it)
  returns the same result and leaves the same host on every such input: both are equal to
  `answer`.
- A contract of `tx` can be written the same way: "for every fuel and answer, if
  `specs.transaction fuel … ≡ Some answer` then …", with `process_message_call fuel` inside its
  specification.

## The statement without fuel

```antt
-- specs/Messages.antt
abbrev pub call_fuel : ℕ → ℕ
call_fuel gas = gas + 2356226

abbrev pub message_call : Env → Host → Message → Answer
message_call env h m =
  elim (process_message_call (call_fuel m.gas) env h m) [
    None ↦ (Err (record { reason = 10 }), h)
  | Some answer ↦ answer ]
```

```rattle
pub fn process_message_call(host: &mut Host, env: &Env, message: Message) -> Result<FrameResult, Unsupported>
    ensures meaning { … as above … }
    ensures whole { (result ≡ (specs.message_call env.now host.old message).0) × (host.new ≡ (specs.message_call env.now host.old message).1) }
```

For every environment, host and message, `process_message_call` returns `message_call` and leaves
its host: no fuel, no hypothesis. The `None` case of `message_call` never comes for a message
whose gas fits in a `u64` (`message_call_answers`; the gas of the message of the code is a `u64`,
and the goal takes that from the range fact `known.ranges.message-gas`), and for such a message
`message_call` is the answer at every fuel that has one (`message_call_is`). The body of `process_message_call` is now the private
`#[inline] fn run_message_call` with the `meaning` contract; `process_message_call` calls it,
its `meaning` goal is proved by the default tactic and its `whole` goal by `whole_call`
(`proofs/Turns.antt`).

Why `call_fuel` is enough (`proofs/Messages.antt`, no goal cited):

| Lemma | Says |
|---|---|
| `Answered child m gas` | the messages one deeper than `m` with at most `gas + 2300` gas, and gas that fits in a `u64`, have an answer, if `m` is above the depth limit |
| `call_answers`, `callcode_answers`, `delegatecall_answers`, `staticcall_answers`, `create_answers`, `host_step_answers` | `f.gas_left ≤ LIMIT → Answered child m f.gas_left → F child m f h ≢ None`: an instruction sends at most one message, one deeper, with at most the gas of the frame and the stipend; at depth 1024 it sends none |
| `local_keeps`, `run_kept`, `frame_kept`, `frame_keeps` | no instruction inside the frame raises the gas, so the frame at an instruction of the host has at most the gas of the start of the turn |
| `turns_answers` | `Thrifty child → bound ≤ LIMIT → Answered child m bound → f.gas_left < n → f.gas_left ≤ bound → turns n child env m f h ≢ None`: a frame that goes on after an instruction of the host has less gas than before it (`host_step_spends`) |
| `precompiled_is`, `precompiled_answers`, `shape_holds`, `execute_answers`, `message_step` | a precompiled contract always has an answer; so has `execute`, and with `message_ends` and `message_thrifty` a message with one more fuel |
| `deep_fuel`, `deep_answers` | by induction on the levels `r` above the depth limit: a message at depth `1024 - r` with gas at most `gas + 2300 * depth` (and at most `LIMIT`) has an answer at the fuel `gas + 2355202 + r` |
| `message_answers`, `whole_answers` | `m.gas ≤ LIMIT → process_message (call_fuel m.gas) env h m ≢ None` at every depth, and the same for `process_message_call` |
| **`message_call_answers`** | `m.gas ≤ LIMIT → process_message_call (call_fuel m.gas) env h m ≡ Some (message_call env h m)` |
| **`message_call_is`** | `m.gas ≤ LIMIT → process_message_call fuel env h m ≡ Some answer → message_call env h m ≡ answer` |
| `whole_call` | a result and a host with the contract by fuel are `message_call`, for a message with `m.gas ≤ LIMIT` |

For `tx`: the engine without fuel is `λ env h m. Some (message_call env h m)`; the clause `whole`
gives what it needs with no lemma.

## The check of the loop on the gas

`run::run` checks, after an instruction that asked the host and left the frame running, that the
frame has less gas than before the instruction and than at the start of the turn; if not it
returns `Err(fault())`. The measure of the loop (`frame.gas_left`) needs that check. The
specification no longer has a case for it:

```antt
abbrev pub after_host : (frame-Frame → Host → Option Act) → Option Act → Option Act
after_host rest it =
  elim it [
    None ↦ None
  | Some act ↦
      elim act [
        Proceeds next world ↦ cond next.running (rest next world) (Some (Proceeds next world))
      | Unwinds kept world ↦ Some (Unwinds kept world)
      | Aborts exit world ↦ Some (Aborts exit world) ] ]
```

and the goal of the branch (`run-run-returns-then-gas_left-start-clause-meaning`,
`proofs/Turns.antt`) is answered by `absurd`: the branch is never taken. What that rests on
(`proofs/Messages.antt`, the sections on the gas):

| Lemma | Says |
|---|---|
| `gas_of answer`, `Thrifty child` | the gas that an answer gives back (0 for a refusal); `m.gas ≤ LIMIT → child h m ≡ Some answer → gas_of answer ≤ m.gas` |
| `selfdestruct_spends` (in `WorldLemmas`), `call_with_spends`, `call_spends`, `callcode_given_spends`, `delegatecall_given_spends`, `staticcall_given_spends`, `create_given_spends` | each instruction that goes on (`≡ Some (Proceeds next world)`) has `next.gas_left < f.gas_left`, when `f.gas_left ≤ LIMIT` and the inner call or create gives back at most what it was sent (`Sent sends`, `Made makes`) |
| `generic_call_keeps`, `generic_create_keeps`, `created_thrifty` | `generic_call` and `generic_create` are such inner parts for a thrifty child; `created child` is thrifty if `child` is |
| **`host_step_spends`** | `Thrifty child → f.gas_left ≤ LIMIT → host_step child message op f h ≡ Some (Proceeds next world) → next.gas_left < f.gas_left` |
| `host_step_quiet` | `host_step child message op f h ≢ Some (Unwinds kept world)`: a revert is an instruction inside the frame |
| `Fine act gas`, `after_kept`, `round_kept`, `turns_kept` | the loop of a frame ends with at most the gas that it began with |
| `charged_less`, `sha256_less`, `ripemd160_less`, `identity_less`, `modexp_less`, `blake2f_less`, `unsupported_less`, `one_run`, `precompiled_kept` | a precompiled contract leaves at most the gas that it had |
| `execute_kept`, `ended_kept` | so does `execute`, and the answer of `ended` |
| **`message_thrifty`** | `(fuel : ℕ) (env : Env) → Thrifty (process_message fuel env)` |
| **`host_spends`** | `f.gas_left ≤ LIMIT → host_step (process_message depth env) message op f h ≡ Some (Proceeds next world) → next.gas_left < f.gas_left` |
| `host_spent` | the form for the goal: the instruction returned `Ok`, so the frame has less gas than before it, and that was at most the gas at the start of the turn (`frame_kept`) |

The bound `f.gas_left ≤ LIMIT` (`LIMIT = 2^64 - 1`) is needed, because a charge that saturates
at `LIMIT` is less than the true cost for a frame with more gas, in the unbounded ℕ of the
specification. The code has it for free: `frame.gas_left` is a `u64`, and the goal takes it from
the range fact `known.ranges-returned-frame.frame-gas_left`. No function got a `requires`.

The proof that `call_fuel` is enough fuel no longer uses a case of the specification: it uses
`host_step_spends` and `message_thrifty`, and so the bound `m.gas ≤ LIMIT` on the message.

Still there: `ended` is `None` for a failure with the reason `Revert` and no frame, which never
happens (`execute_named`, `message_ends`). `host_step` is `Aborts (Unsupported 10) h` for an
opcode that is none of the 21, as the code is.

## Planted bugs (each refused by `bazel build //reference:engine`, then restored)

| Bug | Refused at |
|---|---|
| the 63/64 rule not applied in CREATE (`kept = 0`) | `system-generic_create` |
| the 63/64 rule not applied in the calls (`most = available`) | `system-message_call_gas` (its contract was there before) |
| the gas of the call, stipend included, not given back when the balance is too low (`frame.give_back(sub_call)` removed in `call`) | `system-call` |
| the gas that the child left not given back; the gas not given back at depth 1024 | `system-generic_call` |
| a failed call pushes 1 | `system-generic_call` |
| the return data not cleared at depth 1024 | `system-generic_call` |
| the depth limit at 1025 | `system-generic_call` |
| the output copied one byte short | `system-generic_call` |
| value transferred on DELEGATECALL | `system-delegatecall` |
| STATICCALL not static | `system-staticcall` |
| CALLCODE with the callee as the target | `system-callcode` |
| CREATE not incrementing the nonce of the sender | `system-generic_create` |
| CREATE allowed in a static frame | `system-generic_create` |
| the deposit that can not be paid not reverting the host | `process_create_message` |
| a halted frame not rolled back | `process_message` |
| a reverted frame not rolled back | `process_message` |
| the loop running a host instruction twice | `run-run` |
| SELFDESTRUCT not dooming the account | `system-selfdestruct` |
| the delegated address read from bytes 2 to 21 | `delegated_address` |
| `pop_ranges` growing by the input twice | `system-pop_ranges` |
| an authorization not incrementing the nonce; `s` equal to half the order allowed; the refund for an account that does not exist; another chain allowed | `apply_authorization` |
| the delegation code with a wrong byte | `delegation_code` |
| the loop of authorizations stopping after the first; the code not read again | `set_delegation` |
| the precompiles not disabled for a delegate; a create over a taken address | `process_message_call` |
| a precompile: gas not set, halt returned as `Ok`, the code as its input, run though disabled | `execute` |
| the check of the loop on the gas removed, or only its first half kept (`run.rt`) | `run-run` (the measure) |
| the host instruction run twice in a turn (`run.rt`) | `run-run` |
| the gas that the child left given back twice (`system.rt`) | `system-generic_call` |
| lemma: `Thrifty` asked to give back less than was sent (`gas_of answer + 1 ≤ m.gas`) | `proofs/Messages.antt` |
| lemma: `call_with_spends` for a frame with up to `2 * LIMIT` gas | `proofs/Messages.antt` (`call_with_spends`) |
