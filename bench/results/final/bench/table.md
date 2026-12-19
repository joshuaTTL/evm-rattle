# evm-rattle benchmark: `final-e663f2e`

- Label: **final-e663f2e**
- Suite: main (bench/jobs) (11 workloads)
- Run: 2026-12-19T22:13:53Z to 2026-12-19T22:33:19Z on ip-172-31-52-153 (Intel(R) Xeon(R) Platinum 8488C, kernel 7.0.0-1021-aws)
- Core: every process pinned with `taskset -c 12`; busy fraction of the core and its hyperthread sibling before the run {12: 0.0, 28: 0.0}, after {12: 0.0, 28: 0.0}; load average at start 2.03, at end 1.00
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
| snailtracer_pixel | 16,624,385 | revm | 120 | 8.264 | 8.224 | 18.1% | 2011.6 | 1.00 | 1.21 | 0% |
|  |  | evmone-baseline | 216 | 4.611 | 4.597 | 0.9% | 3605.6 | 0.56 | 0.67 |  |
|  |  | evmone-advanced | 145 | 6.850 | 6.828 | 0.8% | 2427.1 | 0.83 | 1.00 |  |
|  |  | evm-rattle:fast | 128 | 7.787 | 7.756 | 2.7% | 2135.0 | 0.94 | 1.14 |  |
|  |  | evm-rattle:reference | 46 | 21.751 | 21.688 | 0.8% | 764.3 | 2.63 | 3.18 |  |
| erc20_transfer | 34,217 | revm | 280999 | 0.00356 | 0.00355 | 0.8% | 9604.5 | 1.00 | 0.50 | 0% |
|  |  | evmone-baseline | 270505 | 0.00370 | 0.00369 | 1.5% | 9259.4 | 1.04 | 0.52 |  |
|  |  | evmone-advanced | 141724 | 0.00707 | 0.00704 | 1.1% | 4841.8 | 1.98 | 1.00 |  |
|  |  | evm-rattle:fast | 259924 | 0.00384 | 0.00382 | 4.1% | 8915.8 | 1.08 | 0.54 |  |
|  |  | evm-rattle:reference | 162187 | 0.00613 | 0.00609 | 1.2% | 5584.2 | 1.72 | 0.87 |  |
| erc20_mint_loop | 9,819,038 | revm | 261 | 3.842 | 3.836 | 1.2% | 2555.6 | 1.00 | 0.62 | 0% |
|  |  | evmone-baseline | 188 | 5.319 | 5.303 | 0.7% | 1846.2 | 1.38 | 0.86 |  |
|  |  | evmone-advanced | 163 | 6.152 | 6.135 | 0.5% | 1596.2 | 1.60 | 1.00 |  |
|  |  | evm-rattle:fast | 357 | 2.788 | 2.780 | 1.0% | 3521.8 | 0.73 | 0.45 |  |
|  |  | evm-rattle:reference | 152 | 6.547 | 6.497 | 1.5% | 1499.9 | 1.70 | 1.06 |  |
| loop_arith | 9,997,825 | revm | 115 | 8.694 | 8.676 | 4.1% | 1149.9 | 1.00 | 1.40 | 0% |
|  |  | evmone-baseline | 210 | 4.764 | 4.757 | 0.2% | 2098.8 | 0.55 | 0.77 |  |
|  |  | evmone-advanced | 160 | 6.192 | 6.135 | 1.5% | 1614.6 | 0.71 | 1.00 |  |
|  |  | evm-rattle:fast | 126 | 7.900 | 7.864 | 3.0% | 1265.5 | 0.91 | 1.28 |  |
|  |  | evm-rattle:reference | 67 | 14.834 | 14.781 | 2.1% | 674.0 | 1.71 | 2.40 |  |
| loop_divmod | 9,997,994 | revm | 34 | 29.490 | 29.433 | 0.7% | 339.0 | 1.00 | 1.57 | 0% |
|  |  | evmone-baseline | 58 | 17.383 | 17.365 | 2.9% | 575.1 | 0.59 | 0.92 |  |
|  |  | evmone-advanced | 53 | 18.818 | 18.763 | 1.2% | 531.3 | 0.64 | 1.00 |  |
|  |  | evm-rattle:fast | 36 | 27.771 | 27.711 | 3.4% | 360.0 | 0.94 | 1.48 |  |
|  |  | evm-rattle:reference | 32 | 30.726 | 29.379 | 7.4% | 325.4 | 1.04 | 1.63 |  |
| loop_exp | 9,996,627 | revm | 77 | 12.929 | 12.888 | 1.1% | 773.2 | 1.00 | 0.84 | 0% |
|  |  | evmone-baseline | 72 | 13.880 | 13.854 | 0.3% | 720.2 | 1.07 | 0.91 |  |
|  |  | evmone-advanced | 65 | 15.319 | 15.275 | 0.5% | 652.6 | 1.18 | 1.00 |  |
|  |  | evm-rattle:fast | 77 | 13.064 | 13.032 | 0.5% | 765.2 | 1.01 | 0.85 |  |
|  |  | evm-rattle:reference | 76 | 13.097 | 13.080 | 0.5% | 763.3 | 1.01 | 0.85 |  |
| loop_keccak32 | 9,997,019 | revm | 8 | 132.3 | 131.9 | 3.1% | 75.6 | 1.00 | 2.61 | 0% |
|  |  | evmone-baseline | 20 | 50.070 | 50.027 | 0.3% | 199.7 | 0.38 | 0.99 |  |
|  |  | evmone-advanced | 20 | 50.757 | 50.713 | 1.2% | 197.0 | 0.38 | 1.00 |  |
|  |  | evm-rattle:fast | 12 | 83.109 | 83.019 | 0.3% | 120.3 | 0.63 | 1.64 |  |
|  |  | evm-rattle:reference | 11 | 92.757 | 92.579 | 0.6% | 107.8 | 0.70 | 1.83 |  |
| loop_keccak1k | 9,995,130 | revm | 5 | 219.3 | 219.1 | 0.2% | 45.6 | 1.00 | 2.75 | 0% |
|  |  | evmone-baseline | 13 | 79.751 | 79.613 | 0.5% | 125.3 | 0.36 | 1.00 |  |
|  |  | evmone-advanced | 13 | 79.816 | 79.739 | 0.5% | 125.2 | 0.36 | 1.00 |  |
|  |  | evm-rattle:fast | 8 | 130.3 | 130.1 | 0.5% | 76.7 | 0.59 | 1.63 |  |
|  |  | evm-rattle:reference | 8 | 132.6 | 132.1 | 0.6% | 75.4 | 0.60 | 1.66 |  |
| loop_memory | 9,997,843 | revm | 143 | 6.982 | 6.965 | 1.3% | 1432.0 | 1.00 | 1.24 | 0% |
|  |  | evmone-baseline | 225 | 4.449 | 4.446 | 0.2% | 2247.4 | 0.64 | 0.79 |  |
|  |  | evmone-advanced | 155 | 5.633 | 5.616 | 0.8% | 1775.0 | 0.81 | 1.00 |  |
|  |  | evm-rattle:fast | 171 | 5.843 | 5.672 | 17.1% | 1711.1 | 0.84 | 1.04 |  |
|  |  | evm-rattle:reference | 23 | 43.653 | 43.320 | 4.6% | 229.0 | 6.25 | 7.75 |  |
| loop_jumpi | 10,001,947 | revm | 140 | 7.128 | 7.110 | 84.5% | 1403.2 | 1.00 | 1.08 | 0% |
|  |  | evmone-baseline | 287 | 3.497 | 3.472 | 2.5% | 2860.4 | 0.49 | 0.53 |  |
|  |  | evmone-advanced | 152 | 6.605 | 6.581 | 5.0% | 1514.2 | 0.93 | 1.00 |  |
|  |  | evm-rattle:fast | 187 | 5.367 | 5.292 | 1.9% | 1863.5 | 0.75 | 0.81 |  |
|  |  | evm-rattle:reference | 42 | 23.441 | 23.358 | 1.1% | 426.7 | 3.29 | 3.55 |  |
| storage_warm | 10,002,998 | revm | 235 | 4.168 | 4.140 | 9.9% | 2400.1 | 1.00 | 0.88 | 0% |
|  |  | evmone-baseline | 228 | 4.379 | 4.359 | 0.7% | 2284.3 | 1.05 | 0.92 |  |
|  |  | evmone-advanced | 209 | 4.762 | 4.751 | 1.1% | 2100.6 | 1.14 | 1.00 |  |
|  |  | evm-rattle:fast | 766 | 1.295 | 1.287 | 3.1% | 7726.3 | 0.31 | 0.27 |  |
|  |  | evm-rattle:reference | 369 | 2.714 | 2.674 | 8.3% | 3685.2 | 0.65 | 0.57 |  |

## Geometric mean over the 11 timed workloads (label `final-e663f2e`)

| engine | time / revm | time / evmone-advanced | workloads |
| --- | ---: | ---: | ---: |
| revm | 1.00 | 1.18 | 11 |
| evmone-baseline | 0.67 | 0.79 | 11 |
| evmone-advanced | 0.85 | 1.00 | 11 |
| evm-rattle:fast | 0.76 | 0.89 | 11 |
| evm-rattle:reference | 1.49 | 1.75 | 11 |

