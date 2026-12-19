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
| `fuzz.py` | the differential fuzzer: random and mutated programs, a binary against revm |
| `fuzzgen.py` | the fuzzer's two case generators and its corpus of real bytecode |
| `specrun.py` | a job through the Osaka executable specification (the fuzzer's arbiter) |
| `fuzzreduce.py` | shrinks a job on which a binary and revm disagree |
| `fuzzcov.py` | what a sample of fuzz cases executes (opcodes, precompiles, call depth) |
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
  `rejected-where-execution-expected`, `accepted-where-rejection-expected`,
  and `internal-fault`: status 4 with the reason `internal-fault` means that a
  check inside the interpreter that cannot fail did fail. That is a failure,
  never "unsupported", whatever the fixture expects.
* `unsupported`: status 4 with any other reason, counted per reason.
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
    bench/revm-job/target/release/revm-job --mutate balance|log|status|gas|output < job.bin > result.bin
    bench/revm-job/target/release/revm-job --wrong-fork prague|cancun|shanghai < job.bin > result.bin
    bench/revm-job/target/release/revm-job --batch        # many jobs, one process (the fuzzer's oracle)
    bench/revm-job/target/release/revm-job --check-signers < job.bin     # text: recovered authority per tuple

`--mutate` corrupts the result on purpose: `balance` adds 1 to the balance of
the first existing account, `log` flips one bit of the first log, `status`
turns an executed transaction into a rejection and a rejection into an empty
success, `gas` adds 1 to the gas used by an included transaction, `output`
flips one bit of its output (or gives it one byte when it has none).
`--wrong-fork` runs the job under an older fork: an interpreter that is wrong
on purpose, for the fuzzer's self-test.

`--batch` serves many jobs from one process. Request: u32 little-endian
length, then the job. Response: u8 kind, u32 little-endian length, then the
bytes; kind 0 is a result, kind 1 the message of a job the stub could not run.
Every job gets its own parsed job, state and EVM, and each response is
flushed before the next request is read, so a failure belongs to exactly one
job. `--mutate` and `--wrong-fork` also apply in batch mode.

## The differential fuzzer (`fuzz.py`)

    $PY harness/fuzz.py BINARY [--also BINARY2] --count N --seed S --jobs J --out DIR

    # what was run against the development stand-ins:
    $PY harness/fuzz.py ~/work/rustcheck/target/release/evm-rattle-rustcheck \
        --also ~/work/rustcheck-fast/target/release/evm-rattle-rustcheck \
        --count 200000 --seed 1 --jobs 8 --out ~/work/scratch/fuzz-dev

Every case is a job whose transaction calls or creates generated code. Even
case numbers come from the random-program generator, odd ones from the
mutation generator (real jobs from the state-test fixtures and from
`bench/jobs/*.job`, with the code of one contract mutated). BINARY gets one
process per job; the oracle is revm through `bench/revm-job --batch`
(`--oracle` names another stub). `DIR` must be empty or absent.

A run is a pure function of the seed, the case numbers and the corpus of real
jobs: the same seed and count give the same jobs whatever `--jobs` is. The
report records the SHA-256 of the corpus; it changes when the fixtures or
`bench/jobs` change (`--extra-jobs DIR` names another directory, an empty or
missing one leaves the fixtures alone).

### Verdicts

In this order, one per case:

* `error`: a side crashed, timed out, exited with a code that does not belong
  to its status, wrote something that is not a result, or answered MALFORMED.
  Never dropped: counted, listed, and the job saved under `DIR/errors/`.
* internal fault: BINARY answered UNSUPPORTED with reason `internal-fault`.
  Counted as a **mismatch** (signature `internal-fault`), not as unsupported.
* `unsupported`: a side answered UNSUPPORTED with another reason. Counted per
  side and reason, not compared.
* `mismatch`: status, `gas_used` or `output` differ. REJECTED on both sides
  is a match whatever the reasons (reason strings are never compared).
* `extended mismatch`: those three agree, but the logs (compared in order) or
  the post-state accounts differ. Accounts are compared as the set of
  existing accounts with nonce, balance, code and storage; an account
  reported with `exists` 0 and an account not reported are the same thing.
* `known revm deviation`: a mismatch or extended mismatch where the
  executable specification, run on that very job, gives exactly BINARY's
  answer **and** the case fits a named class (`KNOWN_REVM_DEVIATIONS` in
  `fuzz.py`; one class so far, `empty-account-left-alone`). Counted per class
  and reported separately; without the specification's confirmation the case
  stays a mismatch.
* `match`.

With `--also BINARY2`, every case additionally requires BINARY2's exit code
and output bytes to equal BINARY's: a `variant mismatch`, independent of the
verdict.

Exit code 0 only when mismatches, extended mismatches, variant mismatches and
errors are all zero (known revm deviations and unsupported cases do not make
a run fail); 1 otherwise; 2 for a usage problem.

### Output

`DIR/report.json`: seed, count, the binaries and their SHA-256, the corpus,
per-generator counts, matches, mismatches, extended and variant mismatches,
known deviations per class, what the specification said about each
disagreement, unsupported cases per side and reason, errors per kind, status
pairs, the oracle's halt and rejection reasons, mismatch signatures, wall
time, and one line per saved case.

For every mismatch `DIR/mismatches/<case>.job` (the job), `<case>.binary.txt`
and `<case>.oracle.txt` (both results decoded in full), `<case>.spec.txt`
(the specification's result, when it ran) and `<case>.diff.txt` (what
differs and which side the specification agrees with). Extended mismatches go
to `DIR/extended/`, variant mismatches to `DIR/variant/` (with
`<case>.also.txt`), errors to `DIR/errors/`, examples of known deviations to
`DIR/known/<class>/`. A case is named `r0000042` (random) or `m0000043`
(mutated) after its number.

### Looking at a case

    $PY harness/fuzz.py BINARY --replay DIR/mismatches/r0000042.job --verbose   # verdict, both results, the specification's
    $PY harness/fuzz.py --emit 42 --seed 1 --out /tmp/case.job                  # the job of a case, without running it
    $PY harness/evmfmt.py /tmp/case.job --full
    $PY harness/specrun.py /tmp/case.job --full                                 # what the specification answers
    $PY harness/fuzzreduce.py BINARY DIR/mismatches/r0000042.job                # shrink it; writes r0000042.min.job

`specrun.py` runs `ethereum.forks.osaka` from `~/work/execution-specs/src`
unmodified, except that it substitutes the job's sender and signers for
signature recovery (FORMAT.md's convention), keeping the specification's
range checks. It needs the packages `spec256k1`, `py-ecc`, `cryptography` and
`platformdirs` in the venv. `--no-spec` runs the fuzzer without it.

`fuzzreduce.py` keeps the verdict and its signature while it drops accounts,
storage, calldata and access-list entries, cuts and deletes instructions,
replaces instructions by JUMPDESTs and zeroes PUSH constants.

### Self-test

    $PY harness/fuzz.py --self-test --count 4000 --seed 11 --jobs 8

Runs the fuzzer against binaries that are wrong on purpose and checks that
each is caught, with the exact count where one is known: the stub unchanged
(nothing reported), `--mutate gas`, `output`, `status` (mismatches),
`balance`, `log` (extended mismatches), `--also` with a mutated second binary
(variant mismatches), revm under Prague and under Cancun (`--wrong-fork`: a
wrong interpreter rather than a corrupted result), `false` and `cat` as the
binary (errors), and the specification as arbiter of a corrupted run (it must
side with revm every time). About two minutes.

### Coverage

    $PY harness/fuzzcov.py --count 4000 --seed 1 --jobs 8

Runs a sample of cases through the specification with its tracer on and
prints, per generator, which opcodes were executed (and which never), the
precompiles entered, the exceptions raised inside frames and the call depth
reached.
