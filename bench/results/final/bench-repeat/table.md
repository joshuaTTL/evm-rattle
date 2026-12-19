# evm-rattle benchmark: `final-repeat-e663f2e`

- Label: **final-repeat-e663f2e**
- Suite: main (bench/jobs) (11 workloads)
- Run: 2026-12-19T22:46:27Z to 2026-12-19T23:05:53Z on ip-172-31-52-153 (Intel(R) Xeon(R) Platinum 8488C, kernel 7.0.0-1021-aws)
- Core: every process pinned with `taskset -c 12`; busy fraction of the core and its hyperthread sibling before the run {12: 0.0, 28: 0.0}, after {12: 0.0, 28: 0.0}; load average at start 2.42, at end 1.00
- Engines:
  - `revm`: `/home/ubuntu/work/evm-rattle/bench/drivers/revm-bench/target/release/revm-bench`  (sha256 0f3853111f221775)
  - `evmone-baseline`: `/home/ubuntu/work/evm-rattle/bench/drivers/evmone-bench/build/evmone-bench` --vm baseline (sha256 f0e48e63722b0713)
  - `evmone-advanced`: `/home/ubuntu/work/evm-rattle/bench/drivers/evmone-bench/build/evmone-bench` --vm advanced (sha256 f0e48e63722b0713)
  - `evm-rattle:fast`: `/home/ubuntu/work/evm-rattle/dist/evm-rattle-fast`  (sha256 6f56ad967b6db123)
  - `evm-rattle:reference`: `/home/ubuntu/work/evm-rattle/dist/evm-rattle-reference`  (sha256 c9e56f26b62df036)

Equality check (status, gas used, return data, logs hash identical across all engines and equal to the job's metadata): 11 of 11 workloads agree.

Times are for ONE execution of the transaction: median and minimum over 15 runs, spread = (max - min) / median. Mgas/s = gas used / median time. "time / revm" = this engine's median time divided by revm's (above 1: slower than revm); likewise "time / evmone-advanced".

N is the number of executions in one timed run. "sibling busy" is how busy the hyperthread sibling of the pinned core was while the workload was timed (work there shares the physical core; it should be near 0%).

| workload | gas used | engine | N | median ms | min ms | spread | Mgas/s | time / revm | time / evmone-advanced | sibling busy |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| snailtracer_pixel | 16,624,385 | revm | 121 | 8.284 | 8.251 | 1.2% | 2006.8 | 1.00 | 1.21 | 0% |
|  |  | evmone-baseline | 216 | 4.618 | 4.596 | 1.7% | 3599.8 | 0.56 | 0.67 |  |
|  |  | evmone-advanced | 146 | 6.848 | 6.829 | 0.6% | 2427.5 | 0.83 | 1.00 |  |
|  |  | evm-rattle:fast | 128 | 7.771 | 7.755 | 3.8% | 2139.2 | 0.94 | 1.13 |  |
|  |  | evm-rattle:reference | 46 | 21.768 | 21.712 | 0.7% | 763.7 | 2.63 | 3.18 |  |
| erc20_transfer | 34,217 | revm | 280611 | 0.00357 | 0.00355 | 2.8% | 9594.4 | 1.00 | 0.50 | 0% |
|  |  | evmone-baseline | 269419 | 0.00369 | 0.00368 | 1.9% | 9272.3 | 1.03 | 0.52 |  |
|  |  | evmone-advanced | 141204 | 0.00707 | 0.00705 | 1.1% | 4838.1 | 1.98 | 1.00 |  |
|  |  | evm-rattle:fast | 260313 | 0.00384 | 0.00381 | 1.1% | 8919.1 | 1.08 | 0.54 |  |
|  |  | evm-rattle:reference | 163186 | 0.00612 | 0.00609 | 2.6% | 5586.8 | 1.72 | 0.87 |  |
| erc20_mint_loop | 9,819,038 | revm | 259 | 3.844 | 3.832 | 1.3% | 2554.5 | 1.00 | 0.62 | 0% |
|  |  | evmone-baseline | 189 | 5.311 | 5.290 | 0.7% | 1848.9 | 1.38 | 0.86 |  |
|  |  | evmone-advanced | 162 | 6.156 | 6.137 | 1.9% | 1595.0 | 1.60 | 1.00 |  |
|  |  | evm-rattle:fast | 357 | 2.792 | 2.784 | 0.8% | 3517.3 | 0.73 | 0.45 |  |
|  |  | evm-rattle:reference | 152 | 6.545 | 6.520 | 2.1% | 1500.3 | 1.70 | 1.06 |  |
| loop_arith | 9,997,825 | revm | 115 | 8.695 | 8.672 | 6.3% | 1149.8 | 1.00 | 1.40 | 0% |
|  |  | evmone-baseline | 210 | 4.758 | 4.743 | 0.5% | 2101.2 | 0.55 | 0.77 |  |
|  |  | evmone-advanced | 160 | 6.204 | 6.159 | 1.8% | 1611.6 | 0.71 | 1.00 |  |
|  |  | evm-rattle:fast | 127 | 7.877 | 7.669 | 3.5% | 1269.3 | 0.91 | 1.27 |  |
|  |  | evm-rattle:reference | 67 | 14.799 | 14.646 | 2.5% | 675.6 | 1.70 | 2.39 |  |
| loop_divmod | 9,997,994 | revm | 34 | 29.534 | 29.438 | 18.8% | 338.5 | 1.00 | 1.57 | 0% |
|  |  | evmone-baseline | 57 | 17.386 | 17.371 | 5.5% | 575.1 | 0.59 | 0.93 |  |
|  |  | evmone-advanced | 53 | 18.785 | 18.747 | 1.1% | 532.2 | 0.64 | 1.00 |  |
|  |  | evm-rattle:fast | 36 | 27.760 | 27.701 | 0.5% | 360.2 | 0.94 | 1.48 |  |
|  |  | evm-rattle:reference | 33 | 30.730 | 30.690 | 0.8% | 325.3 | 1.04 | 1.64 |  |
| loop_exp | 9,996,627 | revm | 77 | 12.940 | 12.767 | 2.0% | 772.6 | 1.00 | 0.84 | 0% |
|  |  | evmone-baseline | 72 | 13.873 | 13.860 | 0.2% | 720.6 | 1.07 | 0.91 |  |
|  |  | evmone-advanced | 65 | 15.325 | 15.270 | 0.7% | 652.3 | 1.18 | 1.00 |  |
|  |  | evm-rattle:fast | 76 | 13.051 | 13.036 | 0.4% | 766.0 | 1.01 | 0.85 |  |
|  |  | evm-rattle:reference | 76 | 13.093 | 13.082 | 0.5% | 763.5 | 1.01 | 0.85 |  |
| loop_keccak32 | 9,997,019 | revm | 8 | 132.3 | 132.2 | 0.7% | 75.6 | 1.00 | 2.60 | 0% |
|  |  | evmone-baseline | 20 | 50.135 | 50.087 | 0.7% | 199.4 | 0.38 | 0.99 |  |
|  |  | evmone-advanced | 20 | 50.783 | 50.725 | 1.4% | 196.9 | 0.38 | 1.00 |  |
|  |  | evm-rattle:fast | 12 | 83.152 | 82.926 | 0.4% | 120.2 | 0.63 | 1.64 |  |
|  |  | evm-rattle:reference | 11 | 92.762 | 92.678 | 0.3% | 107.8 | 0.70 | 1.83 |  |
| loop_keccak1k | 9,995,130 | revm | 5 | 219.5 | 219.2 | 0.3% | 45.5 | 1.00 | 2.75 | 0% |
|  |  | evmone-baseline | 13 | 79.754 | 79.676 | 0.3% | 125.3 | 0.36 | 1.00 |  |
|  |  | evmone-advanced | 12 | 79.876 | 79.789 | 0.2% | 125.1 | 0.36 | 1.00 |  |
|  |  | evm-rattle:fast | 8 | 130.4 | 130.1 | 0.3% | 76.6 | 0.59 | 1.63 |  |
|  |  | evm-rattle:reference | 8 | 132.6 | 132.3 | 0.6% | 75.4 | 0.60 | 1.66 |  |
| loop_memory | 9,997,843 | revm | 144 | 6.971 | 6.955 | 0.7% | 1434.2 | 1.00 | 1.23 | 0% |
|  |  | evmone-baseline | 225 | 4.450 | 4.445 | 0.2% | 2246.8 | 0.64 | 0.79 |  |
|  |  | evmone-advanced | 176 | 5.657 | 5.609 | 20.7% | 1767.3 | 0.81 | 1.00 |  |
|  |  | evm-rattle:fast | 171 | 5.848 | 5.686 | 17.3% | 1709.6 | 0.84 | 1.03 |  |
|  |  | evm-rattle:reference | 23 | 43.629 | 43.517 | 0.8% | 229.2 | 6.26 | 7.71 |  |
| loop_jumpi | 10,001,947 | revm | 138 | 7.127 | 7.096 | 2.8% | 1403.3 | 1.00 | 1.08 | 0% |
|  |  | evmone-baseline | 282 | 3.543 | 3.489 | 2.2% | 2822.9 | 0.50 | 0.54 |  |
|  |  | evmone-advanced | 152 | 6.608 | 6.591 | 1.3% | 1513.7 | 0.93 | 1.00 |  |
|  |  | evm-rattle:fast | 186 | 5.368 | 5.360 | 5.8% | 1863.3 | 0.75 | 0.81 |  |
|  |  | evm-rattle:reference | 43 | 23.439 | 23.380 | 0.6% | 426.7 | 3.29 | 3.55 |  |
| storage_warm | 10,002,998 | revm | 240 | 4.163 | 4.139 | 4.0% | 2402.9 | 1.00 | 0.87 | 0% |
|  |  | evmone-baseline | 228 | 4.372 | 4.363 | 0.7% | 2287.9 | 1.05 | 0.92 |  |
|  |  | evmone-advanced | 209 | 4.771 | 4.753 | 0.7% | 2096.8 | 1.15 | 1.00 |  |
|  |  | evm-rattle:fast | 770 | 1.296 | 1.291 | 3.3% | 7719.5 | 0.31 | 0.27 |  |
|  |  | evm-rattle:reference | 365 | 2.719 | 2.672 | 9.4% | 3679.3 | 0.65 | 0.57 |  |

## Geometric mean over the 11 timed workloads (label `final-repeat-e663f2e`)

| engine | time / revm | time / evmone-advanced | workloads |
| --- | ---: | ---: | ---: |
| revm | 1.00 | 1.17 | 11 |
| evmone-baseline | 0.67 | 0.79 | 11 |
| evmone-advanced | 0.85 | 1.00 | 11 |
| evm-rattle:fast | 0.76 | 0.89 | 11 |
| evm-rattle:reference | 1.49 | 1.75 | 11 |

