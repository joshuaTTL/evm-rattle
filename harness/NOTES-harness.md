# Harness notes

Decisions, readings of `docs/FORMAT.md`, and the runs behind every number.
All runs were made on the build server on 2026-12-19, with at most 8 workers
and `nice -n 10` (the compiler bootstrap was running). Fixtures:
`~/work/fixtures/fixtures/state_tests/for_osaka` (tests@v21.0.3): 2,192 files,
14,664 post entries, all under `Osaka`, 815 of them with `expectException`.

## 1. Recorded runs

| What | Command | Result |
| --- | --- | --- |
| revme, as shipped | `taskset -c 0-7 revme statetest --keep-going --omit-progress <dir>` | prints `All tests passed!` and no count; exit 0; 2.89 s wall. Output: `bench/results/revme-statetest.txt` |
| revme, per entry | `revme statetest -o --keep-going --omit-progress <dir>` (single thread) | 14,636 outcome lines, 14,636 with `"pass":true`, 0 false. 28 entries never executed. `bench/results/revme-statetest-summary.txt`, lines in `revme-statetest-outcomes.jsonl.gz` |
| stateroot.py against the fixtures | `stateroot.py <dir> --jobs 8` | 14,664/14,664 post `state` → `hash`; 13,849/13,849 `receipt.logs` → `logs`; 815/815 `pre` → `hash` for entries expecting an exception; 0 mismatches |
| converter over the suite | `convert.py --check <dir> --jobs 8` | 14,664 jobs built, 0 convert errors, 0 entries where `txbytes` disagree with the fixture's transaction fields; `has_signature` 1: 14,640, 2: 24 |
| signature conventions | `sigcheck.py --jobs 8 --list` | see section 4 |
| stub, full suite | `run.py bench/revm-job/target/release/revm-job --jobs 8` | **pass 14,661, fail 0, unsupported 3 (`sender-recovery`), harness-error 0**; 59.5 s (plus about 7 s once to build the index cache); 0 gas warnings |
| stub `--mutate balance` | `run.py "…/revm-job --mutate balance" --jobs 8` | pass 812, fail 13,849 (`state-root-mismatch`), unsupported 3, harness-error 0 |
| stub `--mutate log` | `run.py "…/revm-job --mutate log" --jobs 8` | pass 14,438, fail 223 (`logs-hash-mismatch`), unsupported 3, harness-error 0 |
| stub `--mutate status` | `run.py "…/revm-job --mutate status" --jobs 8` | pass 0, fail 14,661 (13,849 `rejected-where-execution-expected`, 812 `accepted-where-rejection-expected`), unsupported 3, harness-error 0 |
| stub, repeat 1 vs repeat 3 | 1,466 entries (a tenth of the suite), raw stdout compared | 1,466 byte-identical, 0 different |
| unit tests | `python -m unittest discover -s harness/tests` | 34 tests, OK (the trie test against the specification's own implementation ran, not skipped) |

The mutation counts are the ones to expect: 13,849 is the number of entries
without `expectException` (each has at least one existing account to bump);
223 is the number of entries whose fixture receipt has at least one log
(counted separately from the fixtures); with `status`, every answered entry
is wrong. The 812 that still pass under `balance` and `log` are rejections
(815 minus the 3 unsupported), which carry nothing to corrupt.

The lead's development copy of the interpreter
(`~/work/rustcheck/target/release/evm-rattle-rustcheck`, not the shipped
binary; number not recorded in `bench/results`) was used once to test the
harness after the `has_signature` 2 change: pass 11,990, fail 0, unsupported
2,674, harness-error 0, in 8.5 s.

### revme's count, and its unit

revme reports per **file** and only when something fails ("Encountered N
errors out of M total tests", where M is the number of JSON files). On a clean
run it prints only `All tests passed!`. So the number it prints is: nothing;
2,192 files processed, 0 errors.

Per post entry (from `-o`): 14,636 executed and passed, 0 failed, **28 not
executed at all**. revme skips, without counting, any entry that expects an
exception and whose transaction it cannot build (`runner.rs`:
`Err(_) if test.expect_exception.is_some() => continue`):

* 26 entries whose fixture has no `secretKey` (revme's stand-in for "the
  signature is valid"): 20 `test_bad_v_r_s`, 3 `test_unrecoverable_signature`,
  3 `test_legacy_chain_id_over_64_bits`;
* 2 entries where it cannot derive a transaction type: a blob transaction and
  a set-code transaction without `to` (`test_create_blobhash_tx`,
  `test_contract_create`).

None of revme's hard-coded skip names (`skip_test`) occurs in `for_osaka`.
The stub runs all 28 (25 pass as rejections, 3 are the `sender-recovery`
unsupported entries).

## 2. Readings of FORMAT.md that I had to choose

1. **Which fixture field feeds which job field.** As instructed: data, gas
   and value by `indexes`; `sender` from the fixture; `v/r/s` and a typed
   transaction's chain id from RLP-decoding `txbytes`; everything else from
   the fixture's `transaction` object. `tx_type` is the first byte of
   `txbytes` (≥ 0xc0: legacy). The access list is `accessLists[indexes.data]`.
   `convert.py --check` compares the job with the decoded `txbytes` for every
   entry: no entry differs in any field (nonce, gas, to, value, data, fees,
   access list, blob hashes, authorizations).
2. **Environment.** `chain_id` is the fixture's `config.chainid` (always 1).
   `prev_randao` is `currentRandom`. `currentDifficulty` (always 0) has no job
   field and is dropped. The fixture's `config.blobSchedule` is not sent: the
   format fixes Osaka's schedule; all 14,664 fixtures state
   `baseFeeUpdateFraction 0x4c6964` (5007716), `max 9`, `target 6`, which
   agrees.
3. **block_hashes.** `min(number, 256)` entries, entry `i` is
   `keccak256(str(number - n + i))`. So block 0 is included when
   `number <= 256`, and nothing older than 256 blocks is ever supplied.
4. **Authorization `y_parity`.** Fixture tuples carry both `v` and `yParity`
   (always equal); the converter takes `yParity` and falls back to `v`.
5. **Pre-state storage.** Zero-valued slots in a fixture's `pre` are left out
   of the job (126 such slots across the suite), since the job lists only
   non-zero values. Keys and values are numbers in the fixtures (`"0x00"`)
   and are written as 32-byte words.
6. **Result strictness.** `evmfmt.decode_result` rejects, as a
   `harness-error` ("malformed output"), a result that breaks a stated
   invariant: unknown status, non-empty reason with status 0, logs with a
   status other than 0, accounts or non-zero `gas_used` with status 3/4/5,
   output with status 4, an address listed twice, a storage key listed twice,
   a zero storage value, an `exists` 0 account with non-empty fields, a log
   with more than 4 topics, a flag other than 0/1, trailing bytes. The exit
   code must match the status (0 for 0 to 3, 2 for 4, 3 for 5).
7. **gas_used is not part of pass/fail.** As specified, only the state root
   and the logs hash decide. The harness additionally compares `gas_used`
   with the fixture receipt's `cumulativeGasUsed` and lists differences under
   `warnings` in the report. The stub has none.
8. **A job field that does not apply to the transaction type** (an access
   list on a legacy transaction, blob hashes outside type 3, authorizations
   outside type 4): the converter refuses to build such a job
   (`field-does-not-fit` → `harness-error`). No fixture needs it. The stub
   ignores such fields if a job has them. FORMAT.md does not say whether that
   is malformed.
9. **`tx_type` above 4.** FORMAT.md does not say. The stub answers
   MALFORMED; the converter cannot emit it (it raises `txbytes-undecodable`).
10. **New malformed cases (FORMAT.md as changed on 2026-12-19).** Block
    number or pre-state nonce of 2^64 or more: the converter raises
    `field-does-not-fit` instead of emitting a malformed job, so such an entry
    would be a `harness-error`. No fixture hits it (largest block number is
    10,894,542). `repeat` 0, a bad flag byte and more than 256 block hashes
    cannot be emitted by the converter. The stub answers MALFORMED (exit 3)
    for all of them (checked by hand, including `has_signature` 3).

## 3. has_signature 2 (FORMAT.md change, applied)

* `convert.py` recovers the sender of each entry from its `txbytes` with
  `secp256k1.py` (pure Python; the range checks of the specification's
  `recover_sender`, then public key recovery). Recovered address equals the
  fixture's `sender` → `has_signature` 1 and that sender. Recovery fails (a
  range check fails, or no public key exists) or gives another address →
  `has_signature` 2 and a zero `sender`.
* Recovery costs about 3.5 ms per entry (51 s of CPU for the suite), so
  `run.py` computes it once while building its index and caches the answer
  per entry in `harness/out/index-*.json` (keyed by the fixture file list
  with sizes and mtimes). A full run does not repeat it.
* 24 of 14,664 entries get `has_signature` 2. All 24 expect an exception.
  With the stub, 21 are rejected by a check that needs no sender (pass) and 3
  end as `UNSUPPORTED sender-recovery` (the three
  `test_unrecoverable_signature` entries: `r = 5`, `s = 1`, in range, but 5
  is not the x-coordinate of a curve point). Before the change those 3 were
  `fail` (accepted where a rejection is expected), which is how the gap was
  found.
* **Stub.** For `has_signature` 2 the stub follows the rule of FORMAT.md and
  does not recover the sender, although it could. It applies the range
  checks as for 1 and its other own checks, then, to learn whether revm's
  sender-independent checks pass, runs the transaction once from a stand-in
  sender that cannot fail the sender-dependent checks (the job's zero
  address, given nonce = the transaction's nonce, balance 2^256 − 1, no
  code) and uses only revm's verdict: revm rejects → `REJECTED` with revm's
  reason; revm executes → `UNSUPPORTED sender-recovery`. The execution's
  result is discarded and `repeat` is ignored. One approximation: a fee field
  above 2^128 − 1 with `has_signature` 2 goes straight to
  `UNSUPPORTED sender-recovery` (after the priority-fee check), because the
  remaining decision needs the sender's balance.

## 4. What sigcheck.py found

Transactions (14,664 entries), fixture `sender` against real recovery from
`txbytes`:

| Outcome | Entries |
| --- | --- |
| recovered = fixture sender, entry expects execution | 13,849 |
| recovered = fixture sender, entry expects an exception | 791 |
| a range check on v/r/s fails (all expect an exception) | 20 |
| range checks pass, no public key exists (all expect an exception) | 3 |
| recovers to a different address (expects an exception) | 1 |

So 24 entries have a fixture `sender` that the signature does not recover
to. The one "different address" entry is
`test_legacy_chain_id_over_64_bits[…case_chain_id_plus_2_64]`, rejected by
the chain id rule anyway.

Authorization tuples (10,409 in total), fixture `signer` against real
recovery:

| Outcome | Tuples |
| --- | --- |
| `signer` supplied, recovered = signer | 10,387 |
| `signer` supplied, recovers to a different address | 0 |
| `signer` supplied, but `s > N/2` (range check fails) | 3 |
| no `signer`, a range check fails | 17 |
| no `signer`, range checks pass, no public key exists | 2 |

The 3 tuples with a `signer` and a high `s` are worth knowing about: the
fixture's `signer` there is what the high-`s` signature recovers to if the
low-`s` rule is ignored. The specification skips these tuples. A binary that
took `signer` without the `s <= N/2` check would get them wrong
(`test_signature_s_out_of_range`,
`test_valid_tx_invalid_auth_signature[…s=SECP256K1N-1]`,
`[…s=SECP256K1N_OVER_2+1]`).

The 2 tuples without a signer whose range checks pass
(`test_valid_tx_invalid_auth_signature[…r=5_not_on_curve]` and
`[…r=SECP256K1N-1]`) are both unrecoverable. By FORMAT.md they are
`UNSUPPORTED authority-recovery` for evm-rattle. The stub does the recovery
itself in that case (it has the curve code) and passes both.

## 5. Format gaps and things the lead should know

1. **Unrecoverable sender** (3 entries): closed by `has_signature` 2; they
   are now `unsupported: sender-recovery` instead of `fail`.
2. **Unrecoverable authority** (2 entries): the format has no way to say
   "the harness tried and there is no authority", so evm-rattle must answer
   `UNSUPPORTED authority-recovery` although the right behaviour (skip the
   tuple) needs no curve code once the fact is known. A `has_signer` value 2
   meaning "recovery failed, skip the tuple" would let both pass. Not done:
   FORMAT.md is not mine to change.
3. **No fixture needs anything the format cannot hold.** All 14,664 entries
   convert; no `txbytes` is undecodable; no value exceeds 256 bits; no
   authorization has `nonce >= 2^64` or `y_parity >= 2^8` (that rejection
   rule of FORMAT.md is therefore not exercised by the state tests).
4. **Reverted and halted transactions**: revm reports logs for them; the
   stub drops them, as FORMAT.md says logs are empty unless the status is 0.
   The fixtures agree (all pass).

## 6. The stub (`bench/revm-job`)

* **Dependencies and flags.** revm by path
  (`../../../baselines/revm/crates/revm`), `default-features = false`,
  features `std`, `c-kzg`, `blst`, `map-foldhash`: revme's set without
  `serde`, `tracer`, `parse`, `test-types`. `Cargo.lock` was started from the
  revm checkout's lock file, and the only package it adds is `revm-job`, so
  every dependency is at revme's version. Release profile: revm's own
  (opt-level 3, panic abort, line tables) with fat LTO, 1 codegen unit,
  strip false; `RUSTFLAGS="-C target-cpu=native"` (`build.sh`).
* **State.** `revm::database::State` over a `CacheState` filled exactly as
  revme's state test runner fills it (accounts in the cache, code in the
  `contracts` map by hash, no bundle). Under it a small database that answers
  only `BLOCKHASH`, from the job's list (zero outside it). revme's `EmptyDB`
  would invent `keccak256(number)` for any block; the stub does not.
* **Configuration.** `SpecId::OSAKA` with mainnet gas parameters,
  `max_blobs_per_tx` 6, the job's chain id; block env from the job, blob
  price from `excess_blob_gas` with the configuration's Osaka fraction.
* **Checks done by the stub because revm does not see them**: the signature
  range checks and the legacy `v` chain id; `tx_chain_id != chain_id` for
  typed transactions, compared in 256 bits (revm is then given the block's
  chain id); a blob or set-code transaction without `to`; an authorization
  with `nonce >= 2^64` or `y_parity >= 2^8`; per tuple the `y_parity`, `r`,
  `s` ranges (failure → the tuple is passed to revm as invalid, i.e.
  skipped). revm does the tuple's chain id and nonce checks itself.
* **Authorities.** `has_signer` 1 and the range checks pass → the supplied
  signer is passed as revm's recovered authority (no recovery). `has_signer`
  0 and the checks pass → the stub recovers (k256, through
  `SignedAuthorization::recover_authority`). This is the one place where the
  stub knowingly does more than evm-rattle would.
* **Values wider than revm's types.** Transaction nonce ≥ 2^64 − 1 →
  `REJECTED nonce-is-max`; gas limit ≥ 2^64 → `REJECTED
  gas-limit-exceeds-maximum` (certain under Osaka's 2^24 cap); a fee field
  above 2^128 − 1 → `REJECTED` when priority > max fee or when the sender
  cannot pay `gas_limit × fee (+ blob fee) + value`, otherwise `UNSUPPORTED
  revm-range-fee`; chain id, block gas limit, base fee or excess blob gas
  above 2^64 − 1 → `UNSUPPORTED revm-range-*`. None of the `revm-range-*`
  cases occurs in the suite (0 unsupported besides `sender-recovery`).
* **Result.** `gas_used` is revm's `tx_gas_used()`. `output` is the call
  return data, the revert data, or the deployed code; empty after a halt.
  Reason strings: FORMAT.md's names for rejections where revm's error maps to
  one (see `reason_of`), `revm:<Debug>` otherwise; `revert` for status 1; the
  `Debug` form of revm's `HaltReason` for status 2. Post-state: every account
  in the cache after the commit (all of the job's accounts and everything
  the execution loaded), `exists` 0 for those that do not exist; storage
  without zero values, sorted.
* **repeat.** One `State`, built once. The first `repeat − 1` executions use
  `transact` (not committed, so each starts from the job's pre-state); the
  last uses `transact_commit` and gives the result. Checked on 1,466 entries
  that repeat 3 gives byte-identical output to repeat 1.
* **KZG start-up cost.** revm's point evaluation precompile calls
  `c_kzg::ethereum_kzg_settings(8)` on first use, which takes about 2.6 s in
  each process. The suite has roughly 200 such entries and that is where the
  stub's 59.5 s goes (7.9 minutes of CPU). It is a per-process constant, so
  it cancels in a repeat-count difference, but it must be kept in mind when
  timing KZG jobs. A binary without that cost runs the suite in under 10 s.
* **`--mutate`** `balance` (first existing account + 1), `log` (one bit of
  the first log's data, or of its address when it has no data), `status`
  (executed → REJECTED, REJECTED → empty SUCCESS).
* **`--check-signers`** prints, per authorization tuple, the recovered
  authority against the supplied signer (text; a debugging aid).

## 7. The runner

* Entry name: `<fixture test name>#<index in post["Osaka"]>`. `--filter`
  matches a substring of `"<relative file path> <entry name>"`, so both a
  directory (`prague/eip7702`) and an exact entry select.
* Work is split into tasks of 12 entries of one file, largest files first,
  over a process pool; each worker keeps the last JSON file it loaded. Small
  tasks matter because a few entries take seconds (KZG).
* Default per-entry timeout: 60 s. The slowest stub entry takes 2.9 s.
* The index (test names, entries per test, sender flags) is cached in
  `harness/out/` and rebuilt when any fixture file's size or mtime changes.
  First build: about 7 s with 8 workers.
* A harness exception while handling an entry is caught and reported as a
  `harness-error` for that entry rather than killing the run.
* Exit code 0 only when there is no `fail` and no `harness-error`.

## 8. Other decisions

* `stateroot.py` implements the trie directly (sorted keys, recursive
  construction, nodes under 32 bytes embedded) rather than importing the
  specification, so that the harness has no dependency beyond pycryptodome.
  It is checked three ways: fixed vectors, 300 random tries against
  `ethereum.merkle_patricia_trie` from the execution-specs checkout, and all
  14,664 fixtures.
* `ethereum-types` and `ethereum-rlp` were pip-installed into the venv only
  for that differential unit test.
* Five small fixtures are copied into `harness/tests/data` so the unit tests
  run without the 254 MB fixture tree.
* `bench/results/` holds only revme's own output. Harness reports go to
  `harness/out/` (ignored by git); their numbers are recorded in section 1.
* `bench/revme_summary.py` produces the per-entry revme summary from the
  `-o` outcome lines.
* Nothing outside `harness/` and `bench/` was edited, and inside `bench/`
  only `revm-job/`, `results/`, `sources.txt` and `revme_summary.py` are
  mine: `bench/drivers/` and `bench/workloads/` appeared while I worked and
  belong to someone else, so I commit my paths by name rather than
  `git add bench`.
* Nothing was sent off the server. Downloads: the pip packages listed in
  `bench/sources.txt`. The stub's build logs show no crate download (it
  built from the cargo cache with revm's lock file).

## 9. The differential fuzzer (`fuzz.py`, second task)

All runs in this section: build server, 2026-12-19, 8 workers, `nice -n 10`,
compiler bootstrap running beside them. BINARY was the lead's development
stand-in `~/work/rustcheck/target/release/evm-rattle-rustcheck` (sha256
4e099b78…) with `--also ~/work/rustcheck-fast/target/release/evm-rattle-rustcheck`
(2f0f74fa…); oracle `bench/revm-job/target/release/revm-job` (ff16d0c9…). The
binaries had the same hashes before and after the runs. **These are
development numbers, not results; nothing of them is in `bench/results`.**
The log of the runs is `~/logs/fuzz-final.log`, the script `/tmp/fuzz-final.sh`.

### Recorded runs

| What | Command | Result |
| --- | --- | --- |
| dev run | `fuzz.py DEV --also FAST --count 200000 --seed 1 --jobs 8 --out ~/work/scratch/fuzz-dev` | 200,000 cases (100,000 random, 100,000 mutated): **197,511 match, 0 mismatch, 0 extended mismatch, 0 variant mismatch, 0 error**, 268 known revm deviation (`empty-account-left-alone`; the specification agreed with the binary in all 268), 2,221 unsupported (1.1 %); 117.8 s; exit 0 |
| the same run made earlier, before the lead rebuilt the stand-ins | same | the same counts; 133.3 s |
| 100,000 cases with `--also` | `… --count 100000 --seed 2 …` | 98,752 match, 0 mismatch, 0 extended, 0 variant, 0 error, 126 known, 1,122 unsupported; **67.1 s** |
| 100,000 cases without `--also` | same without `--also` | the same counts; **47.2 s** |
| determinism | `--count 6000 --seed 77` with `--jobs 8` and with `--jobs 3` | the two reports are equal apart from `jobs` and the wall time; `--emit` of cases 0, 1, 4321, 4322 twice: same bytes |
| self-test | `fuzz.py --self-test --count 4000 --seed 11 --jobs 8` | passed, see below; about 2 minutes |
| coverage | `fuzzcov.py --count 4000 --seed 1 --jobs 8 --limit 5` | random: 149 of the 149 opcodes of `ethereum.forks.osaka` executed, 10.1 million opcodes, deepest call 457, 7 of 2,000 cases cut off; mutated: 149 of 149, 8.6 million, deepest call 241, 6 cut off |
| stub, full suite, after adding `--batch`, `--wrong-fork`, `--mutate gas/output` | `run.py bench/revm-job/target/release/revm-job --jobs 8` | pass 14,661, fail 0, unsupported 3, harness-error 0 (70.4 s on the busier machine): unchanged |
| unit tests | `python -m unittest discover -s harness/tests` | 59 tests, OK |

Unsupported in the dev run, all from the binary: `precompile-bls12-381` 824,
`precompile-ecrecover` 786, `precompile-bn254-mul` 167, `precompile-p256verify`
167, `precompile-bn254-pairing` 147, `precompile-bn254-add` 72,
`precompile-kzg-point-evaluation` 58. Status pairs (binary/oracle) of the
compared cases: random SUCCESS 49,341, REVERT 8,897, HALT 33,147, REJECTED
7,257; mutated SUCCESS 57,774, REVERT 1,516, HALT 39,312, REJECTED 535. 26,399
cases emitted logs; mean gas used 2.36 million.

Self-test (4,000 cases; 3,835 of them included by revm, 165 rejected, 531
with logs): stub unchanged 0/0/0, exit 0; `--mutate gas` 3,835 mismatches;
`--mutate output` 3,835; `--mutate status` 4,000; `--mutate balance` 3,835
extended; `--mutate log` 531 extended; `--also` with `--mutate gas` 3,835
variant mismatches; `--wrong-fork prague` 371 mismatches; `--wrong-fork
cancun` 875 mismatches and 15 extended; `false` and `cat` as the binary 200
errors of 200 each; the specification as arbiter of 200 `--mutate gas` cases
sided with revm in all 192 mismatches. Every count is the one the self-test
predicts from the clean run, and it fails if one is off.

### The one disagreement found, and who is right

There was exactly one cause of disagreement between the development
interpreter and revm, and in it **revm departs from the Osaka executable
specification; the interpreter follows it**. It is recorded as the known revm
deviation class `empty-account-left-alone` and counted separately (268 of
200,000 cases; the generator was not changed to avoid it, only made to
produce such pre-states in about 3 % of random jobs instead of 13 %).

* Minimal job: `harness/tests/data/fuzz/empty-account-left-alone.job` (made by
  hand; `fuzzreduce.py` reduces a fuzz case to the same shape). Pre-state: a
  funded sender and an account `0xe0a0…0e0a` with nonce 0, balance 0, no
  code, no storage. Transaction: legacy, to that account, value 0, no data,
  gas 21,000.
* All three agree on status SUCCESS, gas 21,000, no output, no logs, the
  sender's balance and nonce.
* The specification and the interpreter: `0xe0a0…0e0a` still exists (empty)
  after the transaction. revm: it does not exist.
* Specification (`~/work/execution-specs`, tests@v21.0.3,
  `src/ethereum/forks/osaka`): a message moves ether only
  `if message.should_transfer_value and message.value != 0:`
  (`vm/interpreter.py` line 264); an empty account is destroyed only by
  `modify_state` after a write to it (`state_tracker.py` lines 484 to 496:
  "If, after modification, the account exists and has zero nonce, empty code,
  and zero balance, it is destroyed"); there is no set of touched accounts
  anywhere in the fork (`grep -rn touched forks/osaka` finds nothing), and
  the end of `process_transaction` (`fork.py` lines 951 to 958) writes only
  to the sender and the coinbase and deletes `accounts_to_delete`. A
  zero-value call therefore does not write to the callee, and it stays.
* revm v120: `crates/handler/src/frame.rs` line 186, "Target will get touched
  even if balance transferred is zero", and
  `crates/database/src/states/cache.rs` lines 247 to 254, "when empty account
  is touched it needs to be removed from database. EIP-161 state clear".
* Such an account cannot exist on mainnet (EIP-7523), so this never shows on
  a real chain, and no fixture of the suite depends on it (revme passes all
  of them). The fuzzer can build it because a job's pre-state is arbitrary.
* The class is narrow on purpose (`_empty_account_left_alone` in `fuzz.py`):
  status, gas, output and logs agree; every differing account is empty in the
  job's pre-state, unchanged in the binary's result and absent from revm's;
  **and** the specification, run on that very job, gives the binary's answer
  in every compared field. Without that confirmation (`--no-spec`, or the
  specification could not run or took more than 180 s) the case is an
  ordinary extended mismatch. So a binary that kept an empty account where
  the specification deletes it (for example a zero-fee coinbase, which
  `create_ether` writes) would still be reported.

No other mismatch, extended mismatch, variant mismatch or error occurred in
any run against the development interpreter (the runs above, and about
120,000 cases in the runs made while tuning the generators, where the same
cause was the only one). I did not expect that and looked for a reason on
the fuzzer's side: the self-test (the Prague and Cancun runs in particular,
which are wrong interpreters rather than corrupted results: 9 % and 22 % of
cases caught), the coverage figures above, and a check of the arbiter (720
fixture jobs, specification against revm: all equal) say the fuzzer does
see differences when they are there.

### Decisions

* **Case = f(seed, number, corpus).** `random.Random("evm-rattle-fuzz/<seed>/<i>")`
  per case; even numbers random programs, odd numbers mutated ones, so the
  split is exactly half. Work is cut into fixed chunks of 100 case numbers,
  so `--jobs` changes nothing but the wall time.
* **The corpus is part of the input.** Real jobs for the mutation generator:
  up to 12 post entries without `expectException` per fixture file, each at
  most 16 KiB as a job (4,755 jobs), fixture jobs about the curve
  precompiles kept apart and picked for 2 % of mutated cases (971), and
  every `bench/jobs/*.job` (12 today, picked for 2.5 %). Entries with an
  authorization without signer are left out; `has_signature` is set to 0 and
  `repeat` to 1. The report has the corpus's SHA-256; when `bench/jobs` or
  the fixtures change, the same seed gives other mutated cases. Cached in
  `harness/out/fuzz-corpus-*.pkl`, keyed by the file list with sizes and
  mtimes.
* **Oracle in batch mode.** One stub process per worker
  (`revm-job --batch`), because a KZG job costs 2.6 s of setup per process
  and 200,000 spawns cost more than the work. Isolation: nothing is shared
  between jobs inside the stub; each response is flushed before the next
  request is read; a stub that dies or stalls is an error for the job it was
  given and a new process serves the next one (unit tests: a malformed job
  between good ones, a killed process, a stalled one). The build has
  `panic = "abort"`, so a panic in revm is such a death. Batch output equals
  the single-process output byte for byte (unit test, and the self-test's
  clean run).
* **What is compared.** Status, `gas_used`, `output` exactly. Reasons never.
  Logs in order (stricter than "as sets": a different order is a different
  receipt). Accounts as the map of existing accounts to (nonce, balance,
  code, storage); `exists` 0 and "not listed" are equal, because the stub
  lists every account revm loaded and an interpreter need not. An extended
  mismatch is counted only when status, gas and output agree; when they do
  not, the case is a mismatch and its diff file lists the log and account
  differences too.
* **Unsupported share** 1.1 %: an address operand of a random program is a
  curve precompile with probability 0.25 %; curve fixtures are 2 % of the
  mutated cases. They are not excluded.
* **`internal-fault`** (lead's change): UNSUPPORTED with that reason from the
  binary is a mismatch with signature `internal-fault` in `fuzz.py` (and
  `internal_faults_among_mismatches` in the report), and a `fail` of kind
  `internal-fault` in `run.py`, with or without `expectException`. The exit
  code still has to be 2. Any other reason is unsupported as before. Unit
  tests in both files. FORMAT.md not touched.
* **Errors**: timeout (30 s per job and side by default), death by signal,
  an exit code other than 0, 2, 3, an exit code that does not match the
  status, output that does not decode, MALFORMED from either side, a stub
  failure, and a generator exception. All counted, listed, saved.
* **The arbiter** (`specrun.py`) runs the specification as it is; it replaces
  three module attributes while it runs: `fork.recover_sender` and
  `eoa_delegation.recover_authority` (the specification's own range checks,
  then the job's sender or signer: FORMAT.md's convention), and
  `fork.process_message_call` (wrapped, to read `return_data` and `error`,
  which `process_transaction` does not return). Block hashes the job does
  not list are zero. Not run: `has_signature` 2, an authorization without
  signer whose range checks pass, values that do not fit the specification's
  types. It is asked only about disagreements (about one second each).
  Checked against revm on 720 fixture jobs (600 plain, 120 curve): all equal
  in status, gas, output, logs and accounts; and against the fixtures' own
  roots in a unit test.
* **Packages** for the arbiter were pip-installed into `~/work/venv`
  (`spec256k1`, `py-ecc`, `cryptography`, `platformdirs`; list in
  `bench/sources.txt`). pip first moved `typing_extensions` to 4.16; I put it
  back to 4.15.0, which `ethereum-types` pins. pip now reports that pydantic
  (pulled in by py-ecc's dependencies) wants 4.16; everything imports and
  all tests pass.
* **Random programs** are built from statements that keep the stack balanced
  (stores, expressions, copies, logs, calls, creates, ifs, loops, precompile
  calls with well-shaped input, zero-size operations with huge offsets,
  jumps over junk that contains JUMPDEST bytes inside PUSH data). The
  contract the transaction enters is "tame" in 90 % of jobs (huge offsets,
  stray opcodes and jumps to constants are rare) and the contracts it calls
  are mostly "wild", because a frame that halts takes all its gas with it and
  a transaction that halts at the top compares almost nothing. Tuning went
  from 14 % of random cases ending in SUCCESS to 49 % (plus 9 % REVERT);
  the causes found on the way: junk that swallowed the next JUMPDEST, init
  code that halts (63/64 of the creator's gas), calls that forward all gas
  to a callee that halts, gas limits too small for 20 statements.
  About a fifth of the gas limits are within 200,000 of the intrinsic cost
  on purpose, 2 % exactly at it.
* **Mutations**: bit flip, byte set, opcode substitution (same stack effect
  60 % of the time), insertion (a balanced snippet 65 % of the time), deletion
  of instruction runs, splice from another contract, duplication, a PUSH cut
  off at the end of the code, PUSH constant replaced; 1 to 5 mutations per
  case; sometimes the calldata, the gas limit or the value as well.
* **`--wrong-fork`** in the stub is there only as a wrong interpreter for the
  self-test; `FORK` is Osaka unless the flag is given.
* **Not done**: the fuzzer does not use `repeat` above 1, transactions of
  `has_signature` 2, or authorizations without signer (both sides would
  answer differently by design). It does not generate MALFORMED jobs.
* The date in the log lines is the server's (2026-12-19).
