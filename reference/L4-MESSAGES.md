# L4, part 1: calls, creates and one whole message

State: `bazel build //reference:engine` proves that every function on the path from
`process_message` down (the loop of a frame, the dispatch of the host instructions, the four calls,
the two creates, SELFDESTRUCT, `process_create_message`) returns exactly what a specification
function of the old frame and the old host returns, and leaves exactly the host that it names, for
every input for which the specification has an answer. The specification is in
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
| `call`, `callcode`, `delegatecall`, `staticcall child message f h : Option Act` | the four instructions | operands, account access, delegation, `saturated_message_call_gas`, the charge, (CALL: static with value halts 6), memory grown, (CALL, CALLCODE: balance read, `call_refused` if too low), `generic_call`, counter + 1 |
| `created child h m : Option Answer`, `deposited mark target answer` | `process_create_message` | find the target, clear storage, mark created, nonce + 1; the child; then `code_deposit`, `set_code` or `reverted` |
| `create_message`, `create_returned address f answer` | the child of `generic_create`, and its end | every field; address or 0 pushed, return data |
| `generic_create child message endowment address init_code f h` | `system::generic_create` | init code size, the 63/64 rule, static, the three refusals (gas back, push 0), find and warm the address, nonce + 1, collision (push 0), the create message |
| `create_operands salted f`, `create child message salted f h` | `system::create_operands`, `system::create` | pops, `saturated_create_gas`, memory, init code; the address; `generic_create`; counter + 1 |
| `host_step child message op f h : Option Act` | `ops::host_step` | the 21 opcodes that ask the host; any other is `Aborts (Unsupported 10) h` |
| `after_host rest start before it`, `turns fuel child env message f h` | `run::run` | `run_frame`, then the host instruction, and again; the check on the gas is mirrored: a frame that goes on with no less gas than before the instruction, or than at the start of the turn, is `Aborts (Unsupported 10)` |
| `is_precompile address`, `execute fuel child env message f h` | `lib.rt` | a precompile whose message has precompiles disabled does nothing; **a precompile that runs is `None` (waiting, see below)**; else `turns` |
| `entered h m`, `ended mark act : Option Answer` | the start and the end of `process_message` | target found, value moved; success, revert (host rolled back), halt (rolled back, gas 0), out of scope (host as left). `Aborts Revert` is `None`: it never happens |
| `process_message fuel env h m`, `process_create_message fuel env h m` | the same | above; `process_create_message fuel env h m = created (process_message fuel env) h m` |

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
fn is_precompile(address: U256) -> bool                     // the text of `precompiles::is_precompile`, which has no contract
    ensures rule { result ≡ specs.is_precompile address }
fn execute(frame, host, env, message) -> Result<(), Exit>
    ensures meaning { (fuel depth : ℕ) (act : specs.Act) → specs.execute fuel (specs.process_message depth env.now) env.now message.now frame.old host.old ≡ Some act → specs.Acts act result frame.new host.new }
pub fn process_message(host: &mut Host, env: &Env, message: &Message) -> Result<FrameResult, Unsupported>
    ensures meaning { (fuel : ℕ) (answer : specs.Answer) → specs.process_message fuel env.now host.old message.now ≡ Some answer → (result ≡ answer.0) × (host.new ≡ answer.1) }
pub fn process_create_message(host: &mut Host, env: &Env, message: &Message) -> Result<FrameResult, Unsupported>
    ensures meaning { (fuel : ℕ) (answer : specs.Answer) → specs.process_create_message fuel env.now host.old message.now ≡ Some answer → (result ≡ answer.0) × (host.new ≡ answer.1) }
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

## Changes to the code (same behaviour)

- `system::address_of`, `plain_address`, `salted_address`, `succeeded`, `lib::is_precompile`: small
  `#[inline]` functions with a contract around a call whose own contract is about the word only, or
  that has none (`Status::is_success` in `common`, `precompiles::is_precompile`).
- `generic_call` pushes `flag` after one `if` (it pushed in both branches).
- `create` is `create_operands` (the part that touches only the frame, `#[inline]`) and the rest.

## The lemmas (`proofs/Messages.antt`)

| Lemma | Says |
|---|---|
| `moved_some`, `moved_err`, `moved_ok`, `called_err`, `called_ok` | what an instruction that ends with `advance(1)` makes of the `Acts` of the call inside it, when the call returned `Err` and when it returned `Ok` |
| `beneath_inl`, `create_with` | a first part that gave a value; the same create under other names for the address and the host |
| `round rest f h outcome step` | one turn of the loop with `run_frame` and `host_step` left open; `turns (suc k) …` is this by computing |
| `after_more`, `round_more`, **`more_turns`** | `turns fuel child env m f h ≡ Some act → turns (suc fuel) child env m f h ≡ Some act` |
| `turns_failed`, `turns_done`, `turns_at_host` | the exits of the loop after `local::run` |
| `after_some`, `after_err`, `after_done`, `after_stuck`, `after_next` | the exits after the host instruction: it failed, it stopped the frame, it left no less gas (the fault), the loop goes round |
| `bound_some`, `message_some` | a message that has an answer had fuel `suc k`, its code ran to an `act`, and `ended (checkpoint h) act` is the answer |
| `ended_ok`, `ended_halt`, `ended_revert`, `ended_unsupported` | the answer for each way that `execute` returned |
