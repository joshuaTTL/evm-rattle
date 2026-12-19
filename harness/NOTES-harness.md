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
