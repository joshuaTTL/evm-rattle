# evm-rattle run notes

Times are UTC, read with `date` on the server.

## Clock

- 13:54 compiler bootstrap started (`~/logs/bootstrap.log`). The 24-hour budget starts when it ends.

## Decisions made without asking

### Baselines and fixtures
- Fixtures: `tests@v21.0.3` of ethereum/execution-specs, the latest release that is not a
  pre-release on the fixture release page. revm v120's `scripts/run-tests.sh` still pins the older
  `v5.4.0` of ethereum/execution-spec-tests; the spec asks for the latest stable set, so the newer
  one is used and `revme statetest` is run on it directly.
- The executable spec is read at the same tag (commit 391d8a05), fork `osaka`.
- revm: tag `v120`. evmone: tag `v0.26.0`. Details in `bench/sources.txt`.
- Only the `state_tests/for_osaka` folder is used. Its 2,192 files hold 14,664 post entries, all
  under the fork key `Osaka`.

### Format
- `docs/FORMAT.md`, version 1. The job carries the signature's `v`, `r`, `s` and a typed
  transaction's chain id, so that the range checks the specification makes before recovering a
  sender are applied in Rattle. The sender itself is supplied, never recovered.
- `BLOCKHASH`: the job carries the list of recent hashes. The harness fills it with the state test
  convention `keccak256(decimal string of the number)`.
- The blob schedule is fixed to Osaka's constants. Every Osaka fixture's `config.blobSchedule`
  agrees with them (checked: 14,664 of 14,664).

### Design of the interpreter (written while the compiler bootstraps; not yet compiled)
- Crates: `u256` (word arithmetic, plain Rattle), `keccak`, `host` (accounts, storage, journal),
  `precompiles` (identity, SHA-256, RIPEMD-160, BLAKE2 F, MODEXP; the curve ones answer
  UNSUPPORTED), `common` (shared types), `reference` (the plain interpreter; its crate is named
  `engine`), `tx` (transaction checks, fees, refunds), `cli` (the program). `//:engine` is an alias
  that `--define=variant=NAME` points at `//reference:engine` or `//interp:engine`.
- State rollback is a journal with checkpoints, where the specification copies the state. Account
  and slot indices never move, so a frame keeps the index of its own account.
- Accounts and slots are kept in vectors and found by linear search. Simple first; the fast variant
  may change it.
- The interpreter crates start in `#![dialect(Rust)]`: arithmetic, indexing and casts are checked
  at run time there. This is the "write the plain version first" advice of the large-program
  guide. Where a crate stays in that dialect, RESULTS.md says that its safety is by run-time checks.
- A memory range is refused as out of gas when its start or size is above 2^32. That is the
  specification's answer too: such a range costs more than 2^45 gas, and a transaction has at most
  2^24 (`TX_MAX_GAS_LIMIT`).
- `taylor_exponential` saturates at 2^256 - 1 where the specification's unbounded integers would
  grow past a word. No block has such a blob gas price: the header could not hold what follows.
- A transaction with two faults may be rejected for a different one of them than the specification
  names first, because the checks that need no state are made before those that read the sender.
  The harness compares only whether a transaction is rejected.
- `repeat`: the journal is rolled back to a checkpoint taken before the first execution.
- FORMAT.md v1 gained three malformed cases (number or pre-state nonce of 2^64 or more, more than
  256 block hashes). No layout change.

### Tooling
- A helper agent writes `harness/` and `bench/` (Python and Rust, not shipped in `evm-rattle`),
  working from `docs/FORMAT.md`. Its notes are in `harness/NOTES-harness.md`.

## Settled contracts

(none yet)

## Open goals

(none yet)

## Lemmas

(none yet)
