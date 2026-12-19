# evm-rattle benchmark: `fast-v6-p6-proved`

- Label: **fast-v6-p6-proved**
- Suite: main (bench/jobs) (11 workloads)
- Run: 2026-12-19T18:51:42Z to 2026-12-19T18:56:18Z on ip-172-31-52-153 (Intel(R) Xeon(R) Platinum 8488C, kernel 7.0.0-1021-aws)
- Core: every process pinned with `taskset -c 29`; busy fraction of the core and its hyperthread sibling before the run {13: 0.184, 29: 0.34}, after {13: 0.0, 29: 0.0}; load average at start 10.28, at end 4.10
- Engines:
  - `revm`: `/home/ubuntu/work/evm-rattle-fast/bench/drivers/revm-bench/target/release/revm-bench`  (sha256 0f3853111f221775)
  - `evmone-baseline`: `/home/ubuntu/work/evm-rattle-fast/bench/drivers/evmone-bench/build/evmone-bench` --vm baseline (sha256 f0e48e63722b0713)
  - `evmone-advanced`: `/home/ubuntu/work/evm-rattle-fast/bench/drivers/evmone-bench/build/evmone-bench` --vm advanced (sha256 f0e48e63722b0713)
  - `evm-rattle:fast`: `/home/ubuntu/work/scratch/fast/p6`  (sha256 84bbd89ce85d8085)
  - `evm-rattle:reference`: `/home/ubuntu/work/scratch/fast/ref4`  (sha256 ecf64832e63a3aae)

Equality check (status, gas used, return data, logs hash identical across all engines and equal to the job's metadata): 11 of 11 workloads agree.

Times are for ONE execution of the transaction: median and minimum over 10 runs, spread = (max - min) / median. Mgas/s = gas used / median time. "time / revm" = this engine's median time divided by revm's (above 1: slower than revm); likewise "time / evmone-advanced".

N is the number of executions in one timed run. "sibling busy" is how busy the hyperthread sibling of the pinned core was while the workload was timed (work there shares the physical core; it should be near 0%).

| workload | gas used | engine | N | median ms | min ms | spread | Mgas/s | time / revm | time / evmone-advanced | sibling busy |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| snailtracer_pixel | 16,624,385 | revm | 22 | 9.114 | 8.359 | 54.0% | 1824.0 | 1.00 | 1.20 | 13% |
|  |  | evmone-baseline | 34 | 5.021 | 4.846 | 15.9% | 3311.0 | 0.55 | 0.66 |  |
|  |  | evmone-advanced | 39 | 7.626 | 7.316 | 26.0% | 2180.0 | 0.84 | 1.00 |  |
|  |  | evm-rattle:fast | 23 | 12.348 | 11.941 | 29.9% | 1346.3 | 1.35 | 1.62 |  |
|  |  | evm-rattle:reference | 12 | 25.407 | 24.493 | 24.4% | 654.3 | 2.79 | 3.33 |  |
| erc20_transfer | 34,217 | revm | 57492 | 0.00396 | 0.00371 | 22.0% | 8646.6 | 1.00 | 0.50 | 14% |
|  |  | evmone-baseline | 40644 | 0.00409 | 0.00390 | 40.8% | 8370.0 | 1.03 | 0.52 |  |
|  |  | evmone-advanced | 22164 | 0.00787 | 0.00737 | 31.6% | 4350.1 | 1.99 | 1.00 |  |
|  |  | evm-rattle:fast | 59775 | 0.00456 | 0.00428 | 61.6% | 7501.8 | 1.15 | 0.58 |  |
|  |  | evm-rattle:reference | 38619 | 0.00674 | 0.00650 | 22.9% | 5073.1 | 1.70 | 0.86 |  |
| erc20_mint_loop | 9,819,038 | revm | 73 | 4.128 | 3.902 | 43.6% | 2378.4 | 1.00 | 0.62 | 11% |
|  |  | evmone-baseline | 52 | 5.801 | 5.507 | 58.9% | 1692.8 | 1.41 | 0.87 |  |
|  |  | evmone-advanced | 47 | 6.692 | 6.242 | 39.5% | 1467.3 | 1.62 | 1.00 |  |
|  |  | evm-rattle:fast | 94 | 3.181 | 3.012 | 35.5% | 3086.3 | 0.77 | 0.48 |  |
|  |  | evm-rattle:reference | 44 | 7.082 | 6.558 | 18.1% | 1386.4 | 1.72 | 1.06 |  |
| loop_arith | 9,997,825 | revm | 31 | 9.318 | 8.882 | 46.9% | 1073.0 | 1.00 | 1.40 | 10% |
|  |  | evmone-baseline | 57 | 5.019 | 4.828 | 13.0% | 1992.1 | 0.54 | 0.76 |  |
|  |  | evmone-advanced | 44 | 6.641 | 6.296 | 49.7% | 1505.5 | 0.71 | 1.00 |  |
|  |  | evm-rattle:fast | 31 | 9.369 | 8.735 | 15.2% | 1067.1 | 1.01 | 1.41 |  |
|  |  | evm-rattle:reference | 15 | 15.686 | 15.077 | 66.9% | 637.4 | 1.68 | 2.36 |  |
| loop_divmod | 9,997,994 | revm | 9 | 31.241 | 29.817 | 50.8% | 320.0 | 1.00 | 1.57 | 10% |
|  |  | evmone-baseline | 16 | 18.427 | 17.547 | 32.7% | 542.6 | 0.59 | 0.93 |  |
|  |  | evmone-advanced | 16 | 19.837 | 19.060 | 29.1% | 504.0 | 0.63 | 1.00 |  |
|  |  | evm-rattle:fast | 7 | 44.129 | 42.633 | 16.5% | 226.6 | 1.41 | 2.22 |  |
|  |  | evm-rattle:reference | 6 | 49.857 | 45.189 | 68.9% | 200.5 | 1.60 | 2.51 |  |
| loop_exp | 9,996,627 | revm | 22 | 13.752 | 13.202 | 7.3% | 726.9 | 1.00 | 0.84 | 1% |
|  |  | evmone-baseline | 21 | 14.716 | 14.308 | 15.0% | 679.3 | 1.07 | 0.90 |  |
|  |  | evmone-advanced | 19 | 16.294 | 15.377 | 11.5% | 613.5 | 1.18 | 1.00 |  |
|  |  | evm-rattle:fast | 22 | 13.447 | 12.909 | 14.1% | 743.4 | 0.98 | 0.83 |  |
|  |  | evm-rattle:reference | 22 | 13.698 | 13.152 | 11.1% | 729.8 | 1.00 | 0.84 |  |
| loop_keccak32 | 9,997,019 | revm | 2 | 140.9 | 137.3 | 5.9% | 71.0 | 1.00 | 2.59 | 2% |
|  |  | evmone-baseline | 5 | 53.992 | 51.635 | 29.5% | 185.2 | 0.38 | 0.99 |  |
|  |  | evmone-advanced | 5 | 54.406 | 52.155 | 14.4% | 183.7 | 0.39 | 1.00 |  |
|  |  | evm-rattle:fast | 3 | 89.419 | 87.926 | 6.3% | 111.8 | 0.63 | 1.64 |  |
|  |  | evm-rattle:reference | 3 | 99.182 | 97.735 | 14.7% | 100.8 | 0.70 | 1.82 |  |
| loop_keccak1k | 9,995,130 | revm | 1 | 232.8 | 225.2 | 9.7% | 42.9 | 1.00 | 2.83 | 7% |
|  |  | evmone-baseline | 4 | 82.640 | 80.112 | 110.0% | 120.9 | 0.35 | 1.00 |  |
|  |  | evmone-advanced | 4 | 82.359 | 80.070 | 29.9% | 121.4 | 0.35 | 1.00 |  |
|  |  | evm-rattle:fast | 2 | 142.7 | 132.5 | 32.1% | 70.1 | 0.61 | 1.73 |  |
|  |  | evm-rattle:reference | 2 | 141.2 | 133.7 | 28.3% | 70.8 | 0.61 | 1.72 |  |
| loop_memory | 9,997,843 | revm | 40 | 7.623 | 7.299 | 65.4% | 1311.6 | 1.00 | 1.25 | 11% |
|  |  | evmone-baseline | 67 | 4.663 | 4.474 | 40.6% | 2143.9 | 0.61 | 0.77 |  |
|  |  | evmone-advanced | 52 | 6.081 | 5.703 | 16.9% | 1644.0 | 0.80 | 1.00 |  |
|  |  | evm-rattle:fast | 46 | 6.521 | 6.364 | 35.4% | 1533.2 | 0.86 | 1.07 |  |
|  |  | evm-rattle:reference | 7 | 46.715 | 42.681 | 31.4% | 214.0 | 6.13 | 7.68 |  |
| loop_jumpi | 10,001,947 | revm | 41 | 7.130 | 7.081 | 6.5% | 1402.8 | 1.00 | 1.08 | 0% |
|  |  | evmone-baseline | 84 | 3.497 | 3.462 | 2.5% | 2860.3 | 0.49 | 0.53 |  |
|  |  | evmone-advanced | 44 | 6.572 | 6.544 | 1.3% | 1521.9 | 0.92 | 1.00 |  |
|  |  | evm-rattle:fast | 51 | 5.702 | 5.666 | 3.9% | 1754.1 | 0.80 | 0.87 |  |
|  |  | evm-rattle:reference | 13 | 22.450 | 22.312 | 1.3% | 445.5 | 3.15 | 3.42 |  |
| storage_warm | 10,002,998 | revm | 76 | 3.993 | 3.959 | 2.3% | 2505.0 | 1.00 | 0.83 | 0% |
|  |  | evmone-baseline | 68 | 4.393 | 4.375 | 2.0% | 2277.1 | 1.10 | 0.92 |  |
|  |  | evmone-advanced | 62 | 4.793 | 4.766 | 1.3% | 2087.1 | 1.20 | 1.00 |  |
|  |  | evm-rattle:fast | 159 | 1.908 | 1.877 | 2.8% | 5242.1 | 0.48 | 0.40 |  |
|  |  | evm-rattle:reference | 89 | 3.408 | 3.372 | 2.2% | 2935.0 | 0.85 | 0.71 |  |

## Geometric mean over the 11 timed workloads (label `fast-v6-p6-proved`)

| engine | time / revm | time / evmone-advanced | workloads |
| --- | ---: | ---: | ---: |
| revm | 1.00 | 1.17 | 11 |
| evmone-baseline | 0.67 | 0.79 | 11 |
| evmone-advanced | 0.85 | 1.00 | 11 |
| evm-rattle:fast | 0.87 | 1.02 | 11 |
| evm-rattle:reference | 1.58 | 1.85 | 11 |

