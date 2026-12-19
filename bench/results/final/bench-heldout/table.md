# evm-rattle benchmark: `final-heldout-e663f2e`

- Label: **final-heldout-e663f2e**
- Suite: held-out (bench/jobs-heldout) (2 workloads)
- Run: 2026-12-19T22:33:19Z to 2026-12-19T22:36:44Z on ip-172-31-52-153 (Intel(R) Xeon(R) Platinum 8488C, kernel 7.0.0-1021-aws)
- Core: every process pinned with `taskset -c 12`; busy fraction of the core and its hyperthread sibling before the run {12: 0.0, 28: 0.0}, after {12: 0.0, 28: 0.0}; load average at start 0.92, at end 1.06
- Engines:
  - `revm`: `/home/ubuntu/work/evm-rattle/bench/drivers/revm-bench/target/release/revm-bench`  (sha256 0f3853111f221775)
  - `evmone-baseline`: `/home/ubuntu/work/evm-rattle/bench/drivers/evmone-bench/build/evmone-bench` --vm baseline (sha256 f0e48e63722b0713)
  - `evmone-advanced`: `/home/ubuntu/work/evm-rattle/bench/drivers/evmone-bench/build/evmone-bench` --vm advanced (sha256 f0e48e63722b0713)
  - `evm-rattle:fast`: `/home/ubuntu/work/evm-rattle/dist/evm-rattle-fast`  (sha256 6f56ad967b6db123)
  - `evm-rattle:reference`: `/home/ubuntu/work/evm-rattle/dist/evm-rattle-reference`  (sha256 c9e56f26b62df036)

Equality check (status, gas used, return data, logs hash identical across all engines and equal to the job's metadata): 2 of 2 workloads agree.

Times are for ONE execution of the transaction: median and minimum over 15 runs, spread = (max - min) / median. Mgas/s = gas used / median time. "time / revm" = this engine's median time divided by revm's (above 1: slower than revm); likewise "time / evmone-advanced".

N is the number of executions in one timed run. "sibling busy" is how busy the hyperthread sibling of the pinned core was while the workload was timed (work there shares the physical core; it should be near 0%).

| workload | gas used | engine | N | median ms | min ms | spread | Mgas/s | time / revm | time / evmone-advanced | sibling busy |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| blake2b_shifts | 12,098,401 | revm | 125 | 7.978 | 7.965 | 1.5% | 1516.6 | 1.00 | 1.04 | 0% |
|  |  | evmone-baseline | 223 | 4.404 | 4.397 | 1.7% | 2746.9 | 0.55 | 0.57 |  |
|  |  | evmone-advanced | 130 | 7.697 | 7.669 | 1.4% | 1571.8 | 0.96 | 1.00 |  |
|  |  | evm-rattle:fast | 130 | 7.522 | 7.496 | 0.5% | 1608.4 | 0.94 | 0.98 |  |
|  |  | evm-rattle:reference | 36 | 28.017 | 27.960 | 2.0% | 431.8 | 3.51 | 3.64 |  |
| sha1_shifts | 2,941,073 | revm | 389 | 2.568 | 2.559 | 1.0% | 1145.2 | 1.00 | 1.09 | 0% |
|  |  | evmone-baseline | 734 | 1.360 | 1.358 | 0.2% | 2162.6 | 0.53 | 0.58 |  |
|  |  | evmone-advanced | 388 | 2.353 | 2.348 | 1.1% | 1249.9 | 0.92 | 1.00 |  |
|  |  | evm-rattle:fast | 449 | 2.225 | 2.207 | 1.1% | 1321.8 | 0.87 | 0.95 |  |
|  |  | evm-rattle:reference | 132 | 7.584 | 7.556 | 0.6% | 387.8 | 2.95 | 3.22 |  |

## Geometric mean over the 2 timed workloads (label `final-heldout-e663f2e`)

(Held-out suite: these means are not part of the main result.)

| engine | time / revm | time / evmone-advanced | workloads |
| --- | ---: | ---: | ---: |
| revm | 1.00 | 1.06 | 2 |
| evmone-baseline | 0.54 | 0.58 | 2 |
| evmone-advanced | 0.94 | 1.00 | 2 |
| evm-rattle:fast | 0.90 | 0.96 | 2 |
| evm-rattle:reference | 3.22 | 3.43 | 2 |

