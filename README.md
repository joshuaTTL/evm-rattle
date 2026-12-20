# evm-rattle

An EVM interpreter for Ethereum's Osaka fork, written in
[Rattle](https://github.com/anthropics/rattle) and proved with its checker. Everything the
binary runs is Rattle; there is no foreign code, no `unsafe` and no axiom.

There are two variants of the same program. `reference` is the plain interpreter. `fast` has
another loop inside a call frame and is proved to return what `reference` returns, for one frame
and for one whole transaction.

**Start with [RESULTS.md](RESULTS.md)**: what is proved and what is not, conformance, speed
against revm and evmone, and how each number was measured. [NOTES.md](NOTES.md) is the log of
the run that produced it, with every decision.

## What is here

| Path | What |
|---|---|
| `u256/`, `keccak/`, `host/`, `precompiles/`, `tx/`, `common/`, `cli/` | the crates of the program: code in `src/`, specifications in `specs/`, proofs in `proofs/` and `lemmas/` |
| `reference/` | the plain interpreter, and the specifications and proofs both variants share |
| `interp/` | the fast variant: its own loop and that loop's proofs; its build takes every other file from `reference/` |
| `harness/` | the conformance runner for Ethereum's state tests and the differential fuzzer against revm (Python) |
| `bench/` | the benchmark drivers, workloads and results; `bench/results/final/` holds the outputs behind RESULTS.md |
| `tools/` | line counts, the audit, the planted bugs, the script of the final measurements |
| `docs/FORMAT.md` | the job and result format the binary speaks |
| `dist/` | the two proved binaries that were measured (Linux x86-64), with their SHA-256 sums |

## Building

The build needs a checkout of Rattle beside this folder (`../rattle`, at the commit named in
RESULTS.md) with its compiler bootstrapped as Rattle's README describes. Then:

    bazel build //cli:evm-rattle                          # the reference variant, proved
    bazel build //cli:evm-rattle --define=variant=fast    # the fast variant, proved

Each build succeeds only if every proof goes through. The binary is
`bazel-bin/cli/bin/evm-rattle`; it reads a job on stdin and writes a result on stdout.
`harness/README.md` and `bench/NOTES-bench.md` say how to run the tests and the timings.

## Scope

In scope: every Osaka opcode with exact gas, calls and creates, one transaction end to end, and
the precompiles identity, SHA-256, RIPEMD-160, BLAKE2 F and MODEXP. Precompiles that need
elliptic curves or pairings, and recovering a sender from a signature, are out of scope: the
binary answers `UNSUPPORTED` with a reason and never guesses. Blocks, the state trie and
earlier forks are not part of it.

What the proofs do not say: that the specification the two variants are proved against is
Ethereum's own. That rests on the tests. RESULTS.md has the full list.
