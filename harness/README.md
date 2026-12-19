# evm-rattle test harness

Runs the Ethereum state tests (Osaka) through any binary that speaks
`docs/FORMAT.md`: a job on stdin, a result on stdout.

Everything is Python 3 in the venv `~/work/venv` (`pycryptodome` for
Keccak-256; `ethereum-types` and `ethereum-rlp` are installed only so that
one unit test can import the specification's trie). All commands below are
run from the repository root, `~/work/evm-rattle`.

    PY=~/work/venv/bin/python
    FIX=~/work/fixtures/fixtures/state_tests/for_osaka      # the default of every tool

## Files

| File | What it is |
| --- | --- |
| `run.py` | the runner: every post entry through a binary, classified, JSON report |
| `convert.py` | fixture post entry → job (`build_job`), plus a whole-suite check |
| `evmfmt.py` | the binary codec of FORMAT.md (job and result), and a pretty-printer |
| `stateroot.py` | Keccak-256, RLP, Merkle Patricia trie root, state root, logs hash |
| `secp256k1.py` | pure-Python public key recovery and the signing hashes (harness side only) |
| `sigcheck.py` | checks the "sender supplied" and "signer supplied" conventions against real recovery |
| `tests/` | unit tests, with five small fixtures copied into `tests/data` |
| `NOTES-harness.md` | every decision, every reading of FORMAT.md, and the recorded runs |

## Run the suite against a binary

    $PY harness/run.py PATH/TO/BINARY --jobs 8
    # the revm stub:
    $PY harness/run.py bench/revm-job/target/release/revm-job --jobs 8 --report harness/out/report-revm-job.json

It prints one summary line and writes a JSON report (default
`harness/out/report.json`; `harness/out/` is not committed). Exit code 0 means
no `fail` and no `harness-error`.

Quote the binary to give it arguments:

    $PY harness/run.py "bench/revm-job/target/release/revm-job --mutate balance"

Options:

| Option | Meaning |
| --- | --- |
| `--jobs N` | parallel workers (default 8) |
| `--timeout S` | seconds allowed per entry (default 60); exceeding it is a `harness-error` |
| `--filter SUBSTRING` | keep entries whose `"<file relative to the fixtures dir> <test name>#<index>"` contains SUBSTRING |
| `--limit N` | keep the first N selected entries |
| `--fixtures PATH` | another fixture directory, or one `.json` file |
| `--report FILE` | where the JSON report goes |
| `--all-entries` | also put every entry's class in the report (`entries`) |
| `--diff` | for each entry that does not pass, print expected vs actual post-state |
| `--diff-max N` | at most N diffs (default 20, 0 = all) |
| `--dump-job FILE` | write the job of the first selected entry to FILE (no binary needed) |
| `--dump-result FILE` | write the binary's raw stdout for the first selected entry to FILE |
| `--list` | print the selected entry names and stop |
| `--no-index-cache` | do not read or write `harness/out/index-*.json` |

An entry is named `<full fixture test name>#<index in post["Osaka"]>`, for
example
`tests/london/eip1559_fee_market_change/test_tx_type.py::test_eip1559_tx_validity[fork_Osaka-valid-state_test]#0`.

### Classes

* `pass`: without `expectException`, status 0, 1 or 2 and both the state root
  built from the result's `accounts` (those with `exists` 1) and the logs hash
  equal the fixture's `hash` and `logs`. With `expectException`, status 3.
* `fail`: the binary answered and the answer is wrong. Kinds:
  `state-root-mismatch`, `logs-hash-mismatch`, `state-root-and-logs-mismatch`,
  `rejected-where-execution-expected`, `accepted-where-rejection-expected`.
* `unsupported`: status 4, counted per reason.
* `harness-error`: crash (signal), timeout, output that is not a well-formed
  result, an exit code that does not match the status (0 for status 0 to 3, 2
  for status 4, 3 for status 5), status 5, or the converter could not build a
  job. The cause is in the report.

A passing entry whose `gas_used` differs from the fixture receipt's
`cumulativeGasUsed` is listed in the report under `warnings` (it stays a pass:
only the root and the logs hash decide).

### Debugging one entry

    # what would be sent
    $PY harness/run.py --filter 'test_eip1559_tx_validity[fork_Osaka-valid-state_test]#0' --dump-job /tmp/job.bin
    $PY harness/evmfmt.py /tmp/job.bin              # readable job (add --full for unclipped bytes)

    # run it by hand
    BINARY < /tmp/job.bin > /tmp/result.bin; echo "exit $?"
    $PY harness/evmfmt.py /tmp/result.bin           # readable result

    # or let the harness run it and show expected vs actual
    $PY harness/run.py BINARY --filter 'test_eip1559_tx_validity[fork_Osaka-valid-state_test]#0' --diff

    # compare with the revm stub on the same job
    bench/revm-job/target/release/revm-job < /tmp/job.bin | $PY harness/evmfmt.py -

`--diff` prints, per entry: the kind of failure, status and reason, gas used
against the fixture receipt, expected and actual state root and logs hash,
then per account the fields that differ (nonce, balance with the signed
difference, code, each storage slot), accounts that are missing or
unexpected, and the logs that differ from the fixture receipt's.

The report: `counts`, `unsupported_by_reason`, `fail_by_kind`, `failures`
(each with id, file, kind, status, reason, expected and actual roots),
`harness_errors` (id, file, cause, stderr tail), `unsupported` (id, file,
reason), `warnings`, `has_signature_2` (entries whose job carries no sender,
see below), `slowest`.

## Convert

    $PY harness/convert.py FIXTURE.json --name SUBSTRING [--index N] [--repeat R] --out job.bin
    $PY harness/convert.py FIXTURE.json --name SUBSTRING          # print the job instead
    $PY harness/convert.py --check $FIX --jobs 8                  # convert every entry, report oddities

In Python: `convert.build_job(test, entry, repeat=1)` gives the job dict,
`evmfmt.encode_job(job)` the bytes. An entry that cannot be expressed raises
`ConvertError` with a `kind` (`txbytes-undecodable`, `field-does-not-fit`,
`bad-fixture-value`, `fixture-txbytes-mismatch`); `run.py` turns that into a
`harness-error`.

The sender: the harness recovers the sender from the entry's `txbytes`
itself (`secp256k1.py`). When that gives the fixture's `sender`, the job has
`has_signature` 1 and that sender. When recovery fails or gives another
address, the job has `has_signature` 2 and a zero sender. `run.py` caches the
answer per entry in its index file.

## State root and logs hash

    $PY harness/stateroot.py $FIX --jobs 8

recomputes, for every post entry, the state root from the entry's `state` and
the logs hash from its `receipt.logs` and compares them with `hash` and
`logs`; for entries that expect an exception it also checks that `hash` is the
root of `pre`. In Python: `stateroot.state_root(accounts)`,
`stateroot.logs_hash(logs)`, `stateroot.trie_root(items)`.

## Signature conventions

    $PY harness/sigcheck.py --jobs 8 --list

recovers the sender of every entry and the authority of every authorization
tuple and compares them with the fixture's `sender` and `signer`.

## Unit tests

    $PY -m unittest discover -s harness/tests -v

## The revm stub (`bench/revm-job`)

    bench/revm-job/build.sh            # release build, same flags as revme
    bench/revm-job/target/release/revm-job < job.bin > result.bin
    bench/revm-job/target/release/revm-job --mutate balance|log|status < job.bin > result.bin
    bench/revm-job/target/release/revm-job --check-signers < job.bin     # text: recovered authority per tuple

`--mutate` corrupts the result on purpose: `balance` adds 1 to the balance of
the first existing account, `log` flips one bit of the first log, `status`
turns an executed transaction into a rejection and a rejection into an empty
success.
