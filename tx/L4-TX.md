# L4 for the crate `tx`: one whole transaction

State: `check`, `prepare` and every phase of `run` have a contract that says what they return and
what host they leave as a specification function of their inputs, and `bazel build //tx` proves
them, for both variants of the engine. `run` itself is stated as far as it can be without a
contract of the engine (clause `wraps`); the clause that makes it a function of the host, the
prepared transaction, the transaction and the meaning of the engine (clause `whole`) is one line,
needs no answer, and is proved on the branch `tx-with-engine` against the contract that the
engine is getting. See "Waiting for the engine".

No `requires`, no `unproved`, no `axioms`, no hole. No clause that was there was removed or
changed: `git diff 80aa444 -- tx/src/lib.rt | grep "^-.*ensures"` is empty, and the files
`specs/Fees.antt`, `proofs/Fees.antt`, `proofs/Intrinsic.antt`, `proofs/Taylor.antt` are as they
were; `specs/Lib.antt`, `proofs/Lib.antt` and `proofs/Invariants.antt` only have added lines.

## Files

| File | Holds |
|---|---|
| `tx/specs/Check.antt` | `check` and `prepare` as functions: the reasons in the order of the tests, the signature, the prepared transaction field by field. A clause names it `checks.NAME` (`ghost { use Rattle.tx.specs.Check as checks };`) |
| `tx/specs/Run.antt` | `run` by phases, each a composition of the functions of `Rattle.host.specs` (written `hostspecs.NAME` there) in the order of the calls. A clause names it `phases.NAME` |
| `tx/src/lib.rt` | The code. `check` is split into `check_v`, `check_signature`, `undecodable`, `versioned`, `copy_words`, `copy_authorizations`; `run` into `admit`, `charge` (with `warm_keys`, `warm_access_list`, `warm_precompiles`), `message_of` (with `create_message`, `call_message`), `begin`, `finish` (with `destroy_doomed`) |
| `tx/proofs/Invariants.antt` | The invariants of the eight new loops (added at the end) |
| `tx/proofs/Run.antt` | The answers that the default tactic leaves (six goals), and the lemmas that join `begin`, the engine and `finish` |
| `tx/proofs/Charge.antt` | Lemmas: the host after `admit`, the nonce and the balance after `charge`, the gas of the receipt |
| `tx/proofs/Sender.antt` | Lemma `sender_charged`: the sender of a transaction that `check` accepts and `admit` admits |

The two new spec files import `Rattle.tx.specs` (the definitions of `specs/Lib.antt`), so
`specs/Lib.antt` cannot export them again; it only declares them (`pub mod Check`, `pub mod Run`).

## `check` (checklist 1)

```rattle
fn check(block: &Block, tx: &Transaction) -> Result<Option<Prepared>, u32>
    ensures fees  { ...as before... }
    ensures rule  { checks.Checks (checks.check block.now tx.now) block.now tx.now result }
    ensures exact { result ≡ checks.checked block.now tx.now }
```

`checks.check : Block → Transaction → Verdict` is the tests in the order of the code
(`unless bad reason rest = cond bad (Invalid reason) rest`); a reason is the constant of the code
(`types.NAME` of `tx`):

```antt
pub data Verdict : Type 0 where
  Invalid : ℕ → Verdict     -- the transaction is invalid, for this reason
  Faulty : Verdict          -- the blob gas price has no value after TAYLOR_TERMS terms (cannot be)
  Accepted : Verdict

check block tx =
  unless (ltb 4 tx.tx_type) UNKNOWN_TYPE (
  unless (undecodable tx.authorizations) AUTHORIZATION_UNDECODABLE (
  unless (gas_limit_too_low (word tx.gas_limit) (min (regular_of tx) LIMIT) (min (floor_of tx) LIMIT)) INTRINSIC_GAS_TOO_LOW (
  unless (is_creation tx.to && ltb 49152 (length tx.«data»)) INITCODE_TOO_LARGE (
  unless (ltb 16777216 (word tx.gas_limit)) GAS_LIMIT_EXCEEDS_MAXIMUM (
  unless (leb 18446744073709551615 (word tx.nonce)) NONCE_IS_MAX (
  unless (is_fee_market tx.tx_type && ltb (word tx.max_fee_per_gas) (word tx.max_priority_fee_per_gas)) PRIORITY_FEE_ABOVE_MAX_FEE (
  unless (ltb (word block.gas_limit) (word tx.gas_limit)) GAS_LIMIT_EXCEEDS_BLOCK (
  unless (ltb 1179648 (total_blob_gas tx.tx_type (length tx.blob_hashes))) BLOB_GAS_EXCEEDED (
  unless (not (eqb tx.tx_type 0) && not (eqb (word tx.chain_id) (word block.chain_id))) WRONG_CHAIN_ID
  (fee_tests block tx))))))))))

fee_tests block tx =
  elim (cond tx.has_signature (signature_fault block tx) None) [
    Some reason ↦ Invalid reason
  | None ↦ elim (effective_gas_price (is_fee_market tx.tx_type) (word tx.gas_price) (word tx.max_fee_per_gas)
                  (word tx.max_priority_fee_per_gas) (word block.base_fee)) [
        None ↦ Invalid MAX_FEE_BELOW_BASE_FEE
      | Some price ↦ elim (blob_gas_price (word block.excess_blob_gas)) [
            None ↦ Faulty
          | Some blob_price ↦ blob_tests tx blob_price ] ] ]

blob_tests tx blob_price =
  unless (eqb tx.tx_type 3 && eqb (length tx.blob_hashes) 0) BLOB_COUNT_ZERO (
  unless (eqb tx.tx_type 3 && ltb 6 (length tx.blob_hashes)) BLOB_COUNT_EXCEEDED (
  unless (eqb tx.tx_type 3 && not (versioned tx.blob_hashes)) BLOB_HASH_VERSION (
  unless (eqb tx.tx_type 3 && ltb (word tx.max_fee_per_blob_gas) blob_price) MAX_FEE_PER_BLOB_GAS_TOO_LOW (
  unless (is_creation tx.to && eqb tx.tx_type 3) BLOB_TX_CREATION (
  unless (is_creation tx.to && eqb tx.tx_type 4) SET_CODE_TX_CREATION (
  unless (eqb tx.tx_type 4 && eqb (length tx.authorizations) 0) EMPTY_AUTHORIZATION_LIST
  Accepted))))))
```

The signature (`check_signature`, which `check` calls when `tx.has_signature`; `check` never
answers "unsupported": that is `prepare`, below):

```antt
legacy_v_fault chain v =
  cond (eqb v 27 || eqb v 28) None
    (cond (ltb v 35) (Some INVALID_SIGNATURE)
      (cond (leb W ((v - 35) / 2)) (Some INVALID_SIGNATURE)
        (cond (eqb ((v - 35) / 2) chain) None (Some WRONG_CHAIN_ID))))
v_fault tx_type chain v =
  cond (eqb tx_type 0) (legacy_v_fault chain v) (cond (eqb v 0 || eqb v 1) None (Some INVALID_SIGNATURE))
signature_fault block tx =
  elim (v_fault tx.tx_type (word block.chain_id) (word tx.sig_v)) [
    Some reason ↦ Some reason
  | None ↦ cond (eqb (word tx.sig_r) 0 || leb SECP256K1N (word tx.sig_r)) (Some INVALID_SIGNATURE)
             (cond (eqb (word tx.sig_s) 0 || ltb SECP256K1N_HALF (word tx.sig_s)) (Some INVALID_SIGNATURE) None) ]
```

```rattle
fn check_v(block: &Block, tx: &Transaction) -> Result<(), u32>
    ensures rule { result ≡ checks.v_checked block.now tx.now }
fn check_signature(block: &Block, tx: &Transaction) -> Result<(), u32>
    ensures rule { result ≡ checks.signature_checked block.now tx.now }
fn undecodable(list: &[Authorization]) -> bool        ensures rule { result ≡ checks.undecodable list.now }
fn versioned(hashes: &[U256]) -> bool                 ensures rule { result ≡ checks.versioned hashes.now }
fn copy_words(list: &[U256]) -> Vec<U256>             ensures same { result ≡ list.now }
fn copy_authorizations(list: &[Authorization]) -> Vec<Authorization>   ensures same { result ≡ list.now }
```

What an accepted transaction gives, in two forms. As a predicate, `checks.prepared block tx it`
(clause `rule`, through `Checks`): `prepared_fees block tx it` (as before), and

```antt
  × (it.intrinsic_regular ≡ regular_of tx) × (it.calldata_floor ≡ floor_of tx)     -- no `min`: they are at most the gas limit
  × (blob_gas_price (word block.excess_blob_gas) ≡ Some (word it.env.blob_gas_price))
  × (it.env.chain_id ≡ block.chain_id) × (it.env.coinbase ≡ block.coinbase) × (it.env.number ≡ block.number)
  × (it.env.timestamp ≡ block.timestamp) × (it.env.block_gas_limit ≡ block.gas_limit) × (it.env.base_fee ≡ block.base_fee)
  × (it.env.prev_randao ≡ block.prev_randao) × (it.env.excess_blob_gas ≡ block.excess_blob_gas)
  × (it.env.block_hashes ≡ block.block_hashes) × (it.env.origin ≡ tx.sender)
  × (it.env.blob_hashes ≡ tx.blob_hashes) × (it.env.authorizations ≡ tx.authorizations)
```

As a value (clause `exact`): `checked block tx = elim (check block tx) [ Invalid reason ↦ Err reason
| Faulty ↦ Ok None | Accepted ↦ Ok (Some (built block tx)) ]`, where `built block tx` is the record
with every field written out: the environment as above with
`gas_price = of_word (held (effective_gas_price ..))` and
`blob_gas_price = of_word (held (blob_gas_price ..))`, `gas = word tx.gas_limit`,
`max_gas_fee = as_word (max_gas_fee ..)` (`Some (of_word n)` if `n < M`, else `None`) and
`blob_gas_fee = of_word (blob_gas_fee .. % M)`.

## `prepare` (checklist 2)

```rattle
pub fn prepare(block: &Block, tx: &Transaction) -> Result<Prepared, Failure>
    ensures fees  { ...as before... }
    ensures rule  { checks.Prepares (checks.prepare block.now tx.now) block.now tx.now result }
    ensures exact { result ≡ checks.prepared_of block.now tx.now }
```

```antt
prepare block tx =                 -- why it fails, if it does
  elim (check block tx) [
    Invalid reason ↦ Some (Rejected reason)
  | Faulty ↦ Some (Unsupported UNSUPPORTED_INTERNAL_FAULT)
  | Accepted ↦ cond tx.sender_known None (Some (Unsupported UNSUPPORTED_SENDER_RECOVERY)) ]
prepared_of block tx = elim (prepare block tx) [ Some failure ↦ Err failure | None ↦ Ok (built block tx) ]
```

So "unsupported: the sender would have to be recovered from a signature" is exactly: `check`
accepts and `tx.sender_known` is false.

## `run` by phases (checklist 3)

The host calls, in order (`h` is the host before; every name below is in `specs/Run.antt`):

1. **`admit`** (the rest of `check_transaction`). `index_of` the sender (leaves
   `found h tx = with_account h tx.sender`, gives `sender_of h tx`); `nonce` (leaves `read_once`);
   too low → `Refused NONCE_TOO_LOW`, too high → `Refused NONCE_TOO_HIGH`; `balance` (leaves
   `read_twice`); not `pays` → `Refused INSUFFICIENT_FUNDS`; `code` (leaves `read_thrice`); not
   empty and no delegation → `Refused SENDER_NOT_EOA`; else `Admitted sender host`. Each
   `read_*` is `hostspecs.checked` of the one before; all three are `found h tx` (lemmas
   `read_once_is`, `read_twice_is`, `read_thrice_is`).
2. `checkpoint` (reads only).
3. **`charge`**: `increment_nonce sender`; `balance sender`; `set_balance sender
   (balance_charged ..)` (these three are `fees_taken`); `index_of` the coinbase, `warm_account`;
   for each entry of the access list `index_of`, `warm_account`, then `warm_slot` for each key
   (`warm_access_list`, `warm_keys`); `warm_account sender`; for 1 to 17 `index_of`,
   `warm_account` (`warm_precompiles = warm_range h 1 17`); `index_of 0x100`, `warm_account`.
4. **`message_of`**, with `prepared.gas - prepared.intrinsic_regular` to run on. A call:
   `index_of to`, `code` (the code of the message), `index_of to`, `warm_account`. A creation: the
   target is `created tx = of_word (create_address (word tx.sender) tx.nonce.w0)` (the engine
   function, on the nonce of the transaction); `index_of`, `warm_account`.
5. **the engine**: `process_message_call` on that host, `prepared.env` and the message.
6. **`finish`**. No answer (`Err`): `revert` to the checkpoint, `Unsupport reason`. An answer:
   `refund` (read); `add_balance sender (sender_refund ..)`; `add_balance coinbase (coinbase_fee ..)`;
   `destroy_account` for each doomed index in order (`destroy_doomed`); the receipt.

```rattle
fn admit(host: &mut Host, prepared: &Prepared, tx: &Transaction) -> Result<usize, u32>
    ensures rule { phases.Admits (phases.admit host.old prepared.now tx.now) result host.new }
fn warm_keys(host: &mut Host, index: usize, keys: &[U256])
    ensures host { host.new ≡ phases.warm_keys host.old index keys.now }
fn warm_access_list(host: &mut Host, list: &[Access])
    ensures host { host.new ≡ phases.warm_access_list host.old list.now }
fn warm_precompiles(host: &mut Host)
    ensures host { host.new ≡ phases.warm_precompiles host.old }
fn charge(host: &mut Host, prepared: &Prepared, tx: &Transaction, sender: usize) -> usize
    ensures index { result ≡ phases.coinbase_index host.old prepared.now sender }
    ensures host { host.new ≡ phases.charge host.old prepared.now tx.now sender }
fn create_message(host: &mut Host, tx: &Transaction, gas: u64) -> Message
    ensures message { result ≡ phases.create_message tx.now gas }
    ensures host { host.new ≡ phases.warm_address host.old (phases.created tx.now) }
fn call_message(host: &mut Host, tx: &Transaction, to: U256, gas: u64) -> Message
    ensures message { result ≡ phases.call_message host.old tx.now to gas }
    ensures host { host.new ≡ phases.warm_address (hostspecs.checked (hostspecs.with_account host.old to) (hostspecs.index_of host.old to)) to }
fn message_of(host: &mut Host, tx: &Transaction, gas: u64) -> Message
    ensures message { result ≡ phases.message_of host.old tx.now gas }
    ensures host { host.new ≡ phases.message_host host.old tx.now }
fn begin(host: &mut Host, prepared: &Prepared, tx: &Transaction) -> Result<(usize, usize, Checkpoint, Message), u32>
    ensures rule { phases.Begins (phases.begin host.old prepared.now tx.now) result host.new }
fn destroy_doomed(host: &mut Host)
    ensures host { host.new ≡ phases.destroy_doomed host.old }
fn finish(host: &mut Host, prepared: &Prepared, sender: usize, coinbase: usize, start: Checkpoint,
          outcome: Result<FrameResult, Unsupported>) -> Result<Receipt, Failure>
    ensures rule { phases.Runs (phases.finish host.old prepared.now sender coinbase start outcome) result host.new }
pub fn run(host: &mut Host, prepared: &Prepared, tx: &Transaction) -> Result<Receipt, Failure>
    ensures wraps { phases.Wraps (phases.begin host.old prepared.now tx.now) prepared.now result host.new }
```

Helpers with exact results (a word as a record, `of_word n`, not only its number):
`is_delegation` (`result ≡ phases.is_delegation code.now`), `address_of` (`result ≡ of_word x`),
`created_address` (`result ≡ of_word (enginespecs.create_address (word sender) nonce)`), and the
added clauses `exact` of `can_pay`, `gas_fee`, `balance_after_fees`, `exact_refund` and
`exact_fee` of `final_fees`.

The specification of the whole, with the meaning of the engine as the parameter `call`:

```antt
Engine = Env → Host → Message → Option (Result FrameResult Fault × Host)   -- Fault is common::Unsupported

begin h prepared tx =
  elim (admit h prepared tx) [
    Refused reason left ↦ Turned reason left
  | Admitted sender ready ↦
      Started sender (coinbase_index ready prepared sender) (hostspecs.checkpoint ready)
        (message_of (charge ready prepared tx sender) tx (prepared.gas - prepared.intrinsic_regular))
        (message_host (charge ready prepared tx sender) tx) ]

finish h prepared sender coinbase start outcome =
  elim outcome [
    Ok output ↦ Inclusion (receipt h prepared output) (settled_host h prepared sender coinbase output)
  | Err fault ↦ Unsupport fault.reason (hostspecs.reverted h start) ]

after call start prepared =
  elim start [
    Turned reason left ↦ Some (Rejection reason left)
  | Started sender coinbase checkpoint message ready ↦
      elim (call prepared.env ready message) [
        None ↦ None
      | Some answer ↦ Some (finish answer.1 prepared sender coinbase checkpoint answer.0) ] ]

run call h prepared tx = after call (begin h prepared tx) prepared         -- : Option Ran

pub data Ran : Type 0 where
  Rejection : ℕ → Host → Ran         -- Err (Rejected reason), and the host left
  Unsupport : ℕ → Host → Ran         -- Err (Unsupported reason), and the host left
  Inclusion : Receipt → Host → Ran   -- Ok receipt, and the host left
```

What `run` has today, `Wraps`: a transaction that `begin` refuses is rejected with that reason
and that host; for any other there are an `outcome` and a `world` such that `run` ended as
`finish world prepared sender coinbase checkpoint outcome` says, with the sender, the coinbase
and the checkpoint of `begin`. It does not say that `outcome` and `world` are what the engine
made of the message of `begin` on the host of `begin`: that needs the contract of the engine.

## Waiting for the engine

**Needed:** on `engine::process_message_call(host: &mut Host, env: &Env, message: Message) ->
Result<FrameResult, Unsupported>` the clause (this is the text that `evm-rattle-calls` has at
15ce902, in `reference/src/lib.rt`):

```rattle
    ensures meaning { (fuel : ℕ) (answer : specs.Answer) → specs.process_message_call fuel env.now host.old message ≡ Some answer → (result ≡ answer.0) × (host.new ≡ answer.1) }
```

with `specs.process_message_call : ℕ → Env → Host → Message → Option Answer` and
`Answer = Result FrameResult Unsupported × Host` exported by `Rattle.engine.specs` in **both**
variants (`reference/` and `interp/`; at 15ce902 `interp/src/lib.rt` does not have the clause
yet). Nothing else: `set_delegation` is inside `process_message_call`, `create_address` has its
contract already, and `tx` no longer calls `engine::is_valid_delegation` (see Decisions).

**Then, in `tx/src/lib.rt`, one line under the clause `wraps` of `run`:**

```rattle
    ensures whole { (fuel : ℕ) → phases.Whole (phases.run (enginespecs.process_message_call fuel) host.old prepared.now tx.now) result host.new }
```

(`Whole ran result left = elim ran [ Some it ↦ Runs it result left | None ↦ ⊤ ]`.) The default
tactic proves it with no answer. Done and built on the branch `tx-with-engine` of this copy
(master merged with `evm-rattle-calls` 15ce902): `bazel build //tx` exits 0. There the clause
refuses `host.increment_nonce(sender)` put between `begin` and the engine (which `wraps` lets
through), and `finish` called with the sender and the coinbase swapped. Should the tactic ever
leave the goal, `proofs/Run.antt` has the lemmas to answer it by hand: `called` (the contract of
the engine for one fuel gives `Calls`), `whole_from` and `whole_refused`.

The branch `tx-run-whole-standin` is the same experiment without the engine: `run` with the
clause `whole` against an opaque stand-in specification; its only open goal is the contract of
the call of the engine.

## Lemmas (checklist 4)

- `proofs/Charge.antt`: `read_once_is`, `read_twice_is`, `read_thrice_is` (the host that `admit`
  leaves is `with_account h tx.sender`); `ledger_after_fees` (after `fees_taken`: the nonce is
  one more modulo 2^64, the balance is `balance_charged`); `charged_is` (`balance_charged` is
  `balance_after_fees` when the balance covers the fees); `ledger_after_warm_account`,
  `_warm_slot`, `_with_account`, `_warm_address`, `_warm_keys`, `_warm_access_list`, `_warm_range`,
  `ledger_after_warming` (warming changes no nonce and no balance of any account);
  `sender_after_charge`; `receipt_gas` (the gas of the receipt is `gas_used prepared.gas
  output.gas_left (hostspecs.refund h) prepared.calldata_floor`, the first result of `settle`).
- `proofs/Sender.antt`: `price_within_limit`, `pays_gives`, `fees_within_max`, `admitted_is`, and

```antt
pub sender_charged : (block : Block) (tx : Transaction) (it : Prepared) (h : Host) →
  check block tx ≡ Accepted → prepared block tx it →
  admit h it tx ≡ Admitted (sender_of h tx) (read_thrice h tx) →
  word (balance (found h tx) (sender_of h tx)) < M →
  (nonce (charge (found h tx) it tx (sender_of h tx)) (sender_of h tx) ≡ nonce (found h tx) (sender_of h tx) + 1)
  × (word (balance (charge (found h tx) it tx (sender_of h tx)) (sender_of h tx))
     ≡ balance_after_fees (word (balance (found h tx) (sender_of h tx))) it.gas (word it.env.gas_price) (word it.blob_gas_fee))
  × (gas_fee it.gas (word it.env.gas_price) + word it.blob_gas_fee ≤ word (balance (found h tx) (sender_of h tx)))
```

  The hypothesis `word (balance ..) < M` is the range of the type: every balance that the
  program holds has `u64` limbs. `balance_after_fees b gas price blob = b - gas * price - blob`,
  and the third part says that neither difference stops at 0.

## How the goals are proved

The default tactic (`auto`) proves every goal of every function above except six, answered in
`proofs/Run.antt`: the two goals of each copying loop (`grind (auto, append_assoc)`,
`grind (auto, append-nil)`), the step of the loop over the doomed accounts
(`destroy_doomed-loop-i-preserved-2`: the fact of `get`, `drop_next`, and `doomed_kept`:
`destroy_account` leaves the list of the doomed accounts as it is), and `run-returns-clause-wraps`
(`wraps_of`, by cases on the `Start`, with the result of the engine and the host that it left as
the two witnesses). The loops are stated on what is left (`Invariants.antt`).

## Decisions

- **`is_delegation` in `tx`.** `engine::is_valid_delegation` had no contract, so `run` now calls
  a private function of `tx` with the same body in plainer words (length 23, bytes ef 01 00) and
  the contract `result ≡ phases.is_delegation code.now`. `evm-rattle-calls` gives the one of the
  engine `result ≡ specs.is_valid_delegation code.now` with the same definition; after the merge
  `admit` can call it again (replace `phases.is_delegation` by `enginespecs.is_valid_delegation`
  in `specs/Run.antt`).
- **`run` is `begin`, the engine, `finish`**, so that the call of the engine is the only step
  without a contract. `finish` takes the `Result` of the engine and also does the `revert` when
  there is no answer.
- **The specification follows the calls of the host literally**, readers included
  (`hostspecs.checked`), so that every phase holds for every host and every index, with no
  condition; the lemmas say what that is for an index in range.
- **Reasons are the constants of the code** (`types.NONCE_TOO_LOW`, ...), not new names.
- **`tx.nonce.w0` in `admit` and `created`**, as the code reads it: `run` has no `requires`, so
  it is not known there that the nonce is below 2^64. For a transaction that `check` accepts it
  is `word tx.nonce` (`check` tests `NONCE_IS_MAX`).
- **Logs of a failed transaction.** The receipt has no logs: they are `host.logs`. A message that
  halts or reverts is rolled back inside the engine (`process_message`), so that is the contract
  of the engine. What `tx` does itself is the `revert` to the checkpoint when the engine has no
  answer (`hostspecs.reverted`, whose logs are `take start.logs`), and that is in `finish`.
- The order of the two copies in `check` (block hashes, then blob hashes) is the order of the
  fields of `Env`; nothing observes it.

## Planted bugs (checklist 5)

Each was put in alone, `bazel build //tx` refused it (exit 1) at the goal named, and the file
was put back from a copy. The twelve of the checklist:

| Bug | Refused at |
|---|---|
| nonce check off by one (`nonce >= tx.nonce.w0`) | `admit`, clause `rule` |
| nonce not incremented | `charge`, clauses `index` and `host` |
| sender charged `gas_limit * base_fee` | `charge`, clauses `index` and `host` |
| coinbase not warmed | `charge`, clause `host` |
| access-list slots not warmed | `warm_access_list`, `loop-access-preserved` |
| created address from the nonce after the increment | `create_message`, clause `message` |
| value transferred twice (`move_ether` after `message_of`) | `begin`, clause `rule` |
| refund paid to the coinbase | `finish`, clause `rule` |
| doomed accounts not destroyed | `finish`, clause `rule` |
| no answer of the engine, host not reverted (so its logs are kept) | `finish`, `returns-in-Err-clause-rule` |
| receipt reports the gas limit as used | `finish`, clause `rule` |
| type-3 transaction without blobs accepted | `check`, clause `rule` |

Twenty more, all refused: the origin of the environment is the coinbase; its gas price is the
price limit; the intrinsic cost and the floor swapped; a copied authorization loses its signer;
`s` equal to half the order refused; legacy `v` 35 refused; gas limit 2^24 refused; nonce
2^64 - 1 accepted; `prepare` accepts an unknown sender; blob hash version 2; the blob gas fee at
the maximum fee per blob gas; the maximum gas fee at the effective price; the balance not
checked; a delegated sender refused; a creation with no code; the message runs on the whole gas
limit; precompile 17 not warmed; the coinbase fee paid to the sender; the chain id test
dropped; two tests of `check` in the other order.

## Checks

```sh
bazel build //tx --jobs 6
bazel build //cli:evm_rattle.unproved --jobs 6 && ~/work/venv/bin/python harness/run.py bazel-bin/cli/evm_rattle.unproved --jobs 6 --quiet
#   entries 14664: pass 11990, fail 0, unsupported 2674, harness-error 0
bazel build //cli:evm-rattle --jobs 6
bazel build //cli:evm-rattle --define=variant=fast --jobs 6
```
