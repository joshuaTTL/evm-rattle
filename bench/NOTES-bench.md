# Benchmark tooling notes

Written by the benchmark-tooling agent, 2026-12-19 (UTC). Scope: `bench/drivers/`,
`bench/workloads/`, `bench/jobs/`, `bench/jobs-heldout/`, `bench/run_bench.py`,
`bench/machine.txt`, this file, and the sections appended to `bench/sources.txt`.
Nothing was pushed or uploaded. Downloads: the solc binary and the evm-benchmarks clone.

## Commands

```sh
# (1) rebuild the drivers
bench/drivers/revm-bench/build.sh            # -> bench/drivers/revm-bench/target/release/revm-bench
bench/drivers/evmone-bench/build.sh          # -> bench/drivers/evmone-bench/build/evmone-bench
#   evmone-bench/build.sh [EVMONE_BUILD_DIR] [OUT_DIR] builds against another evmone build tree

# (2) regenerate the jobs (deterministic; needs revm-bench for the expected answers)
~/work/venv/bin/python bench/workloads/make_workloads.py
#   --rebuild-snailtracer-scene   also recompute bench/workloads/snailtracer/scene-storage.json
#   bench/workloads/erc20/compile.sh   recompile the ERC-20 (needs the pinned solc)

# (3) benchmark an evm-rattle binary
~/work/venv/bin/python bench/run_bench.py --label LABEL --evm-rattle "NAME=/path/to/evm-rattle"
#   -> bench/results/LABEL/timings.json and table.md
#   equality check only:   add --check-only   (writes check.json/check.md only with --out)
#   held-out set:          add --heldout      (-> bench/results/LABEL-heldout/)
```

## Decisions

### Drivers

- **revm-bench** is its own crate (`bench/drivers/revm-bench`), revm v120 by path, same
  features, profile and lock-file procedure as `bench/revm-job` (fat LTO, 1 codegen unit,
  `-C target-cpu=native`, lock file started from revm's own). The job parser and the mapping
  of a job onto revm's API are copied from `bench/revm-job/src/main.rs` and cut down to what
  a benchmark job is: transaction types 0, 1, 2 with `has_signature` 0. Anything else exits
  with code 2.
- The pre-state is laid out as in revm-job and in revme's state-test runner: `State` over a
  `CacheState` holding every account, code in the contracts map. I kept this over revme
  bench's `BenchmarkDB` because it is the layout that the conformance run validated.
- **No per-iteration clone.** `evm.transact(&tx)` does not commit: it returns the result and
  the state diff, which the driver drops. So every execution starts from the same pre-state
  with no preparation, and a run is one timed region around N executions
  (`std::time::Instant`). The timed region therefore contains, per execution: validation,
  intrinsic gas, the execution, refunds, fee payment, building the state diff, and dropping
  the result. Each run checks that the N executions used N times the gas of the first one,
  and the driver executes once more after the runs and requires the same answer.
- **evmone-bench uses evmone's own state-transition library** (`test/state`, the code behind
  evmone-statetest): `state::validate_transaction()` then `state::transition()` with
  `EVMC_OSAKA`. The fallback (hand-written host) was not needed. gas_used is the receipt's.
  The pre-state is a read-only `StateView` (hash maps) written in the driver; `transition()`
  returns a diff and does not modify it, so here too no per-iteration preparation exists.
  The timed region per execution: `validate_transaction` + `transition` (which includes
  building the diff and the logs bloom) + dropping the receipt.
- evmone's receipt has no return data. For the single untimed execution the VM is wrapped
  in a pass-through `evmc_vm` that copies the output of the depth-0 frame; the timed
  executions use the evmone VM directly.
- `--vm advanced` sets the EVMC option `advanced`; `--vm baseline` sets nothing.
- The driver links the libraries already in `~/work/baselines/evmone/build`
  (`libevmone.so`, `libevmone-state.a`, precompiles, blst) and recompiles nothing of evmone,
  so what is timed is the baseline build. Compiler and flags are read from that tree's
  `CMakeCache.txt`. evmone was built with `BUILD_SHARED_LIBS=ON`, so the interpreter is in a
  shared library; evmone's own `evmone-bench` links it the same way.
- Both drivers print one extra key, `logs_hash`: keccak256 of the log list in FORMAT.md's
  result encoding. `run_bench.py` computes the same hash from evm-rattle's result, so the
  equality check covers logs as well as status, gas and return data.
- Extra flags beyond the requested CLI: `--warmup-iters M` (M untimed executions before the
  runs; `--warmup W` is W whole untimed runs). Diagnostics that are never used for timing:
  revm-bench `--lift-tx-gas-cap`, `--dump-storage`; evmone-bench `--evmc-option NAME[=VALUE]`
  (for example `trace`, `histogram`).
- A rejected transaction prints status 3 and no runs.

### What is inside the timed region, per engine

| engine | timed | not timed |
| --- | --- | --- |
| revm | N x `transact` (validate, execute, refund, state diff), drop of result | job parsing, pre-state, EVM construction, 1 execution for the answer, warm-up executions |
| evmone | N x (`validate_transaction` + `transition`), drop of receipt | job parsing, pre-state, VM creation, 1 execution for the answer, warm-up executions |
| evm-rattle | N x whatever one `repeat` iteration does (execution plus the roll-back to the pre-state) | everything that is the same for `repeat` N1 and N2: process start, reading and parsing the job, state set-up, encoding and writing the result |

### Workloads

- Every job: type-2 transaction, `has_signature` 0, `repeat` 1, chain 1, block 24,000,000,
  base fee 1 gwei, max fee 2 gwei, priority fee 1 gwei, block gas limit 60,000,000, sender
  with 1000 ether and nonce 0, the coinbase present in the pre-state (so the fee payment
  does not create an account). Gas limit 16,777,216 (200,000 for `erc20_transfer`).
- **Assembler**: `bench/workloads/evmasm.py`, text in, bytecode out. The eight hand-written
  programs are in `make_workloads.py`, each with a Python model of its arithmetic.
  `make_workloads.py` refuses to write a job whose revm output differs from the model's, so
  the outputs are checked four ways (model, revm, evmone, stand-in).
- Loop frame: counter below the state words, body unrolled 4 to 32 times, loop overhead
  32 gas per iteration (26 for `storage_warm`). All loops return one 32-byte word.
- Iteration counts are fixed in the script, chosen for 9.995 to 10.003 million gas.
- `loop_divmod`: dividend about 256 bits, divisor exactly 150 bits (3 limbs), quotient
  about 106 bits; all three change every time. The metadata holds the measured bit sizes.
- `loop_exp`: 32-byte exponent with the top bit set (1610 gas per EXP); the base stays odd
  so it never collapses to 0.
- `storage_warm`: 4 slots that are non-zero in the pre-state; per iteration 8 SLOAD and
  4 SSTORE. First touch of a slot: 2100 (cold SLOAD) and 2900 (first SSTORE); afterwards
  100 and 100. The values are full-width and never return to the original, so no refund.
- **ERC-20**: `bench/workloads/erc20/BenchToken.sol`, compiled with solc 0.8.39 static
  Linux binary (sha256 in `bench/sources.txt`; it equals the hash that
  binaries.soliditylang.org lists for the same build), `--optimize --optimize-runs 200
  --evm-version osaka --no-cbor-metadata`. I chose 0.8.39, the last release of the 0.8
  series, over 0.9.0 (the newest release, a new breaking series). The compiler output is committed
  (`BenchToken.bin-runtime`); `make_workloads.py` reads it and never runs solc.
- `erc20_transfer`: sender and recipient both hold a balance before, so both writes are
  non-zero to non-zero (34,217 gas). `erc20_mint_loop`: `mintLoop(3000)`, 64 rotating
  recipients that start at zero, so 64 fresh-slot writes and 2936 warm ones (9,819,038 gas).
- `mintLoop` has no access control. The token only exists inside benchmark jobs.

### Snailtracer and the gas cap (deviation)

- `revme bench snailtracer` (revm v120) calls `Benchmark()` (calldata `0x30627b7c`) on
  `snailtracer.hex` with gas limit 1,000,000,000 and **disables the transaction gas cap**
  (`tx_gas_limit_cap = Some(u64::MAX)`) and the nonce check. `Benchmark()` uses
  **161,088,532 gas** under Osaka rules (measured with revm, cap lifted). The cap is
  16,777,216. It cannot complete in a valid Osaka transaction, and it takes no argument.
  The bytecode is byte-identical to `benchmarks/main/snailtracer.json` of evm-benchmarks.
- No job is called plain `snailtracer`, so that no table row can be mistaken for revme's
  benchmark. Two valid variants exist:
  - **`snailtracer_pixel`** (default suite): same bytecode, calldata
    `TracePixel(600, 600, 8)`: the third of the four pixels `Benchmark()` traces, with the
    same 8 samples. 16,624,385 gas, succeeds, returns the colour (0x55, 0x54, 0xfe). Of the
    four pixels it is the only one that fits under the cap at 8 samples (the others need
    17.7, 17.9 and 19.2 million).
  - **`snailtracer_oog`** (generated, not in the default suite; name it in `--workloads`):
    exactly revme's bytecode and calldata, gas limit 16,777,216. It runs the first
    16.8 million gas and halts out of gas. About 5.4 million of that is the 246 fresh
    SSTOREs of the scene set-up, so its gas rate is not comparable with a tracing-only run,
    and a HALT gives the equality check nothing but the gas to compare.
- `TracePixel` needs the scene in storage. `Benchmark()` starts from empty storage, writes
  the scene, traces, and **deletes the scene again** (336 slots touched, only the seed slot
  0x13 non-zero afterwards). So the scene is reconstructed from an instruction trace:
  evmone runs `snailtracer_oog` with the EVMC option `trace`, and the scene is every SSTORE
  before the first write to slot 0x13 (246 non-zero slots). It is committed as
  `bench/workloads/snailtracer/scene-storage.json`.
- Check of the reconstruction (in `make_workloads.py --rebuild-snailtracer-scene`):
  with the cap lifted, revm's `Benchmark()` output equals the average of
  `TracePixel(x, y, 8)` over the four pixels, each run from the reconstructed scene.
- Why one pixel is 16.6 million and four are 161 million: Solidity never frees memory, so
  in `Benchmark()` the four traces share one growing memory and the quadratic memory cost
  dominates.

### Held-out set

- `sha1_shifts` (input `5311`) and `blake2b_shifts` (input `8415nulls`) from
  ipsilon/evm-benchmarks, cloned to `~/work/baselines/evm-benchmarks` at commit
  d8b88f40 (the same commit as evmone's `test/evm-benchmarks` submodule). Only the contract
  code and the calldata come from the fixture; the transaction frame is the common one,
  because the fixtures are London state tests with gas limit 1,000,000,000.
- Both complete (status 0) under the cap. I ran them only through
  `run_bench.py --heldout --check-only`, which prints the verdict and nothing else. I did
  not time or profile them and looked at nothing about their speed.

### run_bench.py

- One process per timed run for every engine, and the engines are interleaved: in each
  round every engine is measured once, in an order that rotates. Reason: a slow drift of
  the machine then hits all engines alike, and evm-rattle (which can only be measured per
  process) is treated like the baselines. Round 0 is a discarded warm-up round.
- N is calibrated per engine and workload for about `--target-ms` (default 1000 ms) per
  run. Drivers get `--warmup-iters N/10`.
- evm-rattle: `repeat` N1 = max(1, N/4) and N2 = N1 + N; time = t(N2) - t(N1); the order of
  the two alternates by round. Every result is decoded and compared with the agreed answer.
- Reported times are for one execution. "time / revm" is median time over revm's median
  time (above 1 means slower than revm). The geometric means are over the workloads that
  were timed; a MISMATCH workload is listed and excluded.
- The check also compares the engines' common answer with the job's metadata (revm's
  recorded answer), so a stale job file or metadata shows up as a mismatch.
- `--runs` below 10 is refused unless `--allow-fewer-runs` is given (tooling tests only).
- A workload on which the engines agree but which cannot be timed is a TIMING ERROR row,
  not a mismatch: an engine failing or timing out during the runs, an evm-rattle binary
  whose run time does not grow with `repeat` (tested with a wrapper that forces `repeat`
  to 1: reported after 1.5 s, exit code 1), or a non-positive median difference.
- Exit code: 0 if every workload agreed (and, unless `--check-only`, was timed), else 1.
- `--revm-bench PATH` and `--evmone-bench PATH` select other driver binaries;
  `--engines` takes a subset of `revm,evmone-baseline,evmone-advanced` or `none`;
  `--core auto` picks the least busy physical core. `timings.json` records the path and
  sha256 of every binary, the raw `runs_ns`, N, and for evm-rattle each (t(N1), t(N2)) pair.
- `--check-only` writes files only when `--out` is given, so that an equality check never
  leaves anything under `bench/results/` by accident.
- Pinning: `taskset -c 12` by default (sibling cpu28). The script moves itself off both.
  The core is not isolated. See "Machine load" below.

## Findings

### evmone is effectively built for x86-64-v2, and that is the faster build

`CMAKE_CXX_FLAGS` is `-O3 -march=native`, but evmone's CMakeLists.txt appends
`-march=x86-64-v2` (`EVMONE_X86_64_ARCH_LEVEL`, default 2) after it, and with GCC the last
`-march` wins. Verified three ways: `build.ninja` shows both flags in that order;
`gcc -march=native -march=x86-64-v2 -Q --help=target` reports x86-64-v2 with BMI2 and AVX2
disabled; the disassembly of `libevmone.so.0.26.0` has no `mulx`, `adcx`, `ymm` or `zmm`.
So "-march=native" in `bench/sources.txt` describes the command line, not the code.

I measured whether this handicaps evmone. A trial tree with
`-DEVMONE_X86_64_ARCH_LEVEL=1` (so that `-march=native` takes effect; 2184 such
instructions in its `libevmone.so`) is in `~/work/scratch/evmone-build-native`, with the
driver built against it in `~/work/scratch/evmone-bench-native`. Best of 9 runs with an
idle hyperthread sibling, ms per execution:

| workload | evmone baseline, x86-64-v2 (the baseline build) | evmone baseline, native |
| --- | ---: | ---: |
| loop_arith | 5.16 | 8.86 |
| loop_divmod | 17.83 | 17.57 |
| loop_exp | 14.22 | 13.85 |
| loop_keccak32 | 49.99 | 50.34 |
| loop_keccak1k | 88.03 | 89.75 |
| snailtracer_pixel | 5.09 | 5.06 |
| erc20_mint_loop | 5.90 | 5.84 |

(advanced, loop_arith: 6.54 against 8.87.) The native build is much slower on `loop_arith`
and within 3% elsewhere. evmone's default is the better baseline; I left it alone. The
compiler is GCC 13.3; clang 18.1.3 is installed and unused, and was not tried.

### revm's keccak256 is the portable one (`asm-keccak` is off)

The driver has revme's feature set, which does not include revm's `asm-keccak` feature.
A trial build with it (`bench/drivers/revm-bench/build.sh 8 --features asm-keccak
--target-dir ~/work/scratch/revm-bench-asm-keccak`; it adds no package to the lock file) gives, same method, ms per execution:

| workload | revm (as the driver is built) | revm + asm-keccak | evmone baseline |
| --- | ---: | ---: | ---: |
| loop_keccak32 | 132.27 | 57.96 | 49.99 |
| loop_keccak1k | 219.73 | 97.54 | 88.03 |
| snailtracer_pixel | 9.11 | 8.55 | 5.09 |
| erc20_mint_loop | 4.26 | 3.25 | 5.90 |

So on the keccak loops the default revm is 2.3 times slower than revm can be. A ratio to
revm on `loop_keccak32`, `loop_keccak1k` and anything mapping-heavy depends on this choice.
The default driver keeps revme's feature set, because that is the baseline `sources.txt`
describes; `run_bench.py --revm-bench ~/work/scratch/revm-bench-asm-keccak/release/revm-bench`
times the other build. Which one the comparison should use is for the owner of the
results to decide and state.

### Code analysis is inside the timed region for evmone, outside for revm

revm stores bytecode analysed (`Bytecode::new_raw_checked` builds the jump table when the
pre-state is built), so its timed region has no analysis. evmone's EVMC entry point
analyses the code on every call (`baseline::execute` calls `analyze`, and so does
`advanced::execute`, whose analysis is much heavier), so evmone's timed region has one
analysis per call frame. This is how each engine's public interface works, not a choice of
the drivers. It matters most on `erc20_transfer` (a 4-microsecond transaction on 1699
bytes of code): in the second pipeline test evmone advanced took 7.1 microseconds there
against 3.7 for evmone baseline. I did not profile it, so the analysis as the cause of that
gap is my reading, not a measurement. For evm-rattle the same rule applies as for revm: whatever it does once per job (while reading the job)
cancels in the difference of two repeat counts; whatever it does once per execution counts.

### Machine load

While this was written the compiler bootstrap ran 14 processes that float over all cores.
Measured on revm, `loop_arith`, pinned to core 12: 9.6 to 9.8 ms per execution when cpu28
(the hyperthread sibling) was idle, 12.7 to 13.6 ms when it was busy. Later, with the
bootstrap down to one process (load average 2), the same measurement gave 8.7 ms. So a
busy machine cost about 10% even with an idle sibling (I did not establish why; the
clock frequency that /proc/cpuinfo shows varies with load). `run_bench.py`
records how busy the sibling was during each workload ("sibling busy" in `table.md`) and
warns above 5%. Final numbers need a quiet machine.

### Engine agreement

All 12 jobs in `bench/jobs` and both held-out jobs: identical status, gas used, return
data and logs hash on revm, evmone baseline, evmone advanced and the stand-in
`evm-rattle-rustcheck`. No mismatch was found at any point.

## Verification done

- **Equality**: `run_bench.py --check-only` over all 12 jobs of `bench/jobs` (including
  `snailtracer_oog`) and, with `--heldout`, over both held-out jobs: 4 engines agree on
  every one, and with the metadata.
- **Assembler and loop bodies**: for the eight hand-written loops, revm's output equals the
  Python model's.
- **Determinism**: `make_workloads.py` run twice gives byte-identical `.job` and `.json`
  files; rebuilding revm-bench gives a byte-identical binary.
- **Timing method, revm-bench** (one timed run of N executions, median of 5 runs taken
  while the hyperthread sibling was idle):

  | workload | N | run, ms | per execution, ms |
  | --- | ---: | ---: | ---: |
  | loop_arith | 25 | 242.634 | 9.705 |
  | loop_arith | 50 | 480.610 | 9.612 |
  | loop_arith | 100 | 962.822 | 9.628 |
  | loop_arith | 200 | 1926.363 | 9.632 |
  | loop_arith | 400 | 3832.755 | 9.582 |
  | erc20_transfer | 25,000 | 98.908 | 0.00396 |
  | erc20_transfer | 50,000 | 186.746 | 0.00373 |
  | erc20_transfer | 100,000 | 386.223 | 0.00386 |
  | erc20_transfer | 200,000 | 772.110 | 0.00386 |

  Each doubling of N multiplies the time by 1.981, 2.003, 2.001, 1.990 on `loop_arith`
  and by 1.888, 2.068, 1.999 on `erc20_transfer`.
- **The two timing methods agree on the same engine.** `bench/revm-job` (the other agent's
  stub: job on stdin, result on stdout, honours `repeat`) was passed to `run_bench.py` as if
  it were an evm-rattle binary, next to revm-bench. Both are revm v120, one timed by the
  clock inside the process, the other by the difference of two repeat counts. 10 runs,
  quiet machine, median ms per execution:

  | workload | revm-bench (in-process clock) | revm-job (repeat difference) | ratio |
  | --- | ---: | ---: | ---: |
  | snailtracer_pixel | 8.370 | 8.145 | 0.97 |
  | erc20_transfer | 0.00358 | 0.00361 | 1.01 |
  | erc20_mint_loop | 3.861 | 3.789 | 0.98 |
  | loop_arith | 8.722 | 8.704 | 1.00 |
  | loop_keccak32 | 132.6 | 132.7 | 1.00 |
  | storage_warm | 4.165 | 4.011 | 0.96 |

  So a ratio between evm-rattle and revm closer to 1 than about 4% is inside what the
  difference of method (and of binary layout) alone can produce.
- **MISMATCH path**: with `revm-job --mutate log` as an engine, `erc20_transfer` was marked
  MISMATCH, the differing `logs_hash` values were printed per engine, nothing was timed for
  it, it was left out of the means, and the exit code was 1.
- **Timing method, repeat difference** (stand-in binary, `loop_arith`, tooling test only;
  median of 5 pairs, N1 = N/4): t(N1 + N) - t(N1) per execution was 36.4, 34.9, 35.6 and
  35.2 ms for N = 4, 8, 16, 32. The difference does not depend on N beyond 4%.
- **Pipeline**: the full script ran twice with the stand-in as `dev-rustc`, both times with
  `--out` outside the repo. No stand-in timing is under `bench/results/`.
  1. Label `dev-rustc-standin-PIPELINE-TEST`, `--out ~/work/scratch/bench-dev`, while the
     compiler bootstrap ran 14 processes: 11 of 11 workloads agreed and were timed, 10 runs
     per engine, 10.5 minutes. The sibling was 6% to 63% busy on ten of the eleven
     workloads and the script warned on each; spreads were 4% to 115%. Those numbers show
     that the pipeline and the warning work, and nothing else.
  2. Label `dev-rustc-standin-PIPELINE-TEST-2`, `--out ~/work/scratch/bench-dev-quiet`,
     after the bootstrap had dropped to one process (load average 1.9 at the start, 3.6 at
     the end): 11 of 11 agreed and were timed, 10.2 minutes, sibling 0% busy on every
     workload, no warning. Spread ((max - min) / median over the 10 runs) per engine and
     workload: median 2.9%, 38 of the 44 below 7%, the six others 7.7%, 7.8%, 7.8%, 7.9%,
     14.3% and 55.8% (the last is a single slow pair for the stand-in on `erc20_mint_loop`;
     its minimum and median differ by 2%). The spread column is set by the worst single
     run; medians and minima moved far less.

## Not done, and limits

- No timing or profiling of the held-out jobs.
- The machine was never fully quiet: the bootstrap ran throughout, with 14 processes for
  the first part and one process later. The second pipeline run is the best evidence of
  the noise to expect; a machine with no other load at all was not available to measure.
- The pinned core is not isolated (no `isolcpus`, no cpuset). `sudo` works without a
  password on this machine, so taking the sibling offline for the duration of a run is
  possible; I did not do it because it changes the machine under the bootstrap.
- `run_bench.py` has no retry for a workload whose sibling was busy; it warns and reports.
- The drivers refuse transaction types 3 and 4 and `has_signature` other than 0.
- evmone was not tried with clang.
