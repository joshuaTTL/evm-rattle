# evm-rattle benchmark: `preliminary-dec8f17`

- Label: **preliminary-dec8f17**
- Suite: main (bench/jobs) (11 workloads)
- Run: 2026-12-19T21:08:26Z to 2026-12-19T21:21:53Z on ip-172-31-52-153 (Intel(R) Xeon(R) Platinum 8488C, kernel 7.0.0-1021-aws)
- Core: every process pinned with `taskset -c 28`; busy fraction of the core and its hyperthread sibling before the run {12: 0.0, 28: 0.0}, after {12: 0.0, 28: 0.0}; load average at start 1.25, at end 6.20
- Engines:
  - `revm`: `/home/ubuntu/work/evm-rattle/bench/drivers/revm-bench/target/release/revm-bench`  (sha256 0f3853111f221775)
  - `evmone-baseline`: `/home/ubuntu/work/evm-rattle/bench/drivers/evmone-bench/build/evmone-bench` --vm baseline (sha256 f0e48e63722b0713)
  - `evmone-advanced`: `/home/ubuntu/work/evm-rattle/bench/drivers/evmone-bench/build/evmone-bench` --vm advanced (sha256 f0e48e63722b0713)
  - `evm-rattle:fast`: `/home/ubuntu/work/bin/fast-main`  (sha256 01dcec827c5dc28d)
  - `evm-rattle:reference`: `/home/ubuntu/work/bin/ref-main`  (sha256 c9e56f26b62df036)

Equality check (status, gas used, return data, logs hash identical across all engines and equal to the job's metadata): 11 of 11 workloads agree.

Times are for ONE execution of the transaction: median and minimum over 10 runs, spread = (max - min) / median. Mgas/s = gas used / median time. "time / revm" = this engine's median time divided by revm's (above 1: slower than revm); likewise "time / evmone-advanced".

N is the number of executions in one timed run. "sibling busy" is how busy the hyperthread sibling of the pinned core was while the workload was timed (work there shares the physical core; it should be near 0%).

| workload | gas used | engine | N | median ms | min ms | spread | Mgas/s | time / revm | time / evmone-advanced | sibling busy |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| snailtracer_pixel | 16,624,385 | revm | 121 | 8.277 | 8.245 | 8.8% | 2008.5 | 1.00 | 1.21 | 3% |
|  |  | evmone-baseline | 215 | 4.617 | 4.599 | 14.9% | 3600.9 | 0.56 | 0.67 |  |
|  |  | evmone-advanced | 144 | 6.869 | 6.844 | 26.4% | 2420.3 | 0.83 | 1.00 |  |
|  |  | evm-rattle:fast | 104 | 9.641 | 9.566 | 14.8% | 1724.3 | 1.16 | 1.40 |  |
|  |  | evm-rattle:reference | 46 | 21.792 | 21.745 | 42.0% | 762.9 | 2.63 | 3.17 |  |
| erc20_transfer | 34,217 | revm | 277749 | 0.00361 | 0.00355 | 11.5% | 9490.6 | 1.00 | 0.51 | 0% |
|  |  | evmone-baseline | 269886 | 0.00370 | 0.00369 | 12.6% | 9245.0 | 1.03 | 0.52 |  |
|  |  | evmone-advanced | 141428 | 0.00707 | 0.00704 | 9.5% | 4836.7 | 1.96 | 1.00 |  |
|  |  | evm-rattle:fast | 258398 | 0.00387 | 0.00386 | 7.7% | 8834.7 | 1.07 | 0.55 |  |
|  |  | evm-rattle:reference | 162308 | 0.00615 | 0.00612 | 10.7% | 5564.5 | 1.71 | 0.87 |  |
| erc20_mint_loop | 9,819,038 | revm | 260 | 3.851 | 3.837 | 10.9% | 2549.5 | 1.00 | 0.61 | 0% |
|  |  | evmone-baseline | 188 | 5.320 | 5.302 | 11.0% | 1845.5 | 1.38 | 0.85 |  |
|  |  | evmone-advanced | 162 | 6.288 | 6.136 | 11.0% | 1561.6 | 1.63 | 1.00 |  |
|  |  | evm-rattle:fast | 354 | 2.879 | 2.814 | 10.4% | 3410.6 | 0.75 | 0.46 |  |
|  |  | evm-rattle:reference | 152 | 6.595 | 6.539 | 10.4% | 1488.8 | 1.71 | 1.05 |  |
| loop_arith | 9,997,825 | revm | 115 | 8.725 | 8.672 | 10.9% | 1145.9 | 1.00 | 1.41 | 0% |
|  |  | evmone-baseline | 210 | 4.756 | 4.748 | 3.4% | 2102.3 | 0.55 | 0.77 |  |
|  |  | evmone-advanced | 160 | 6.203 | 6.166 | 11.1% | 1611.7 | 0.71 | 1.00 |  |
|  |  | evm-rattle:fast | 114 | 8.790 | 4.839 | 53.6% | 1137.5 | 1.01 | 1.42 |  |
|  |  | evm-rattle:reference | 67 | 14.835 | 14.746 | 11.7% | 674.0 | 1.70 | 2.39 |  |
| loop_divmod | 9,997,994 | revm | 34 | 29.520 | 28.824 | 13.3% | 338.7 | 1.00 | 1.57 | 0% |
|  |  | evmone-baseline | 57 | 17.395 | 17.377 | 6.9% | 574.8 | 0.59 | 0.92 |  |
|  |  | evmone-advanced | 53 | 18.819 | 18.735 | 10.9% | 531.3 | 0.64 | 1.00 |  |
|  |  | evm-rattle:fast | 36 | 28.078 | 27.977 | 10.6% | 356.1 | 0.95 | 1.49 |  |
|  |  | evm-rattle:reference | 33 | 30.815 | 30.651 | 11.1% | 324.5 | 1.04 | 1.64 |  |
| loop_exp | 9,996,627 | revm | 69 | 12.949 | 12.805 | 12.4% | 772.0 | 1.00 | 0.84 | 0% |
|  |  | evmone-baseline | 65 | 13.920 | 13.885 | 10.6% | 718.1 | 1.07 | 0.91 |  |
|  |  | evmone-advanced | 59 | 15.347 | 15.260 | 11.5% | 651.4 | 1.19 | 1.00 |  |
|  |  | evm-rattle:fast | 69 | 13.085 | 13.058 | 10.3% | 764.0 | 1.01 | 0.85 |  |
|  |  | evm-rattle:reference | 69 | 13.111 | 13.095 | 10.0% | 762.5 | 1.01 | 0.85 |  |
| loop_keccak32 | 9,997,019 | revm | 8 | 132.2 | 132.0 | 0.4% | 75.6 | 1.00 | 2.60 | 0% |
|  |  | evmone-baseline | 20 | 50.119 | 50.063 | 0.2% | 199.5 | 0.38 | 0.99 |  |
|  |  | evmone-advanced | 19 | 50.764 | 50.721 | 1.1% | 196.9 | 0.38 | 1.00 |  |
|  |  | evm-rattle:fast | 12 | 83.322 | 83.289 | 0.7% | 120.0 | 0.63 | 1.64 |  |
|  |  | evm-rattle:reference | 11 | 92.856 | 92.710 | 0.6% | 107.7 | 0.70 | 1.83 |  |
| loop_keccak1k | 9,995,130 | revm | 5 | 219.4 | 219.1 | 0.2% | 45.6 | 1.00 | 2.75 | 0% |
|  |  | evmone-baseline | 13 | 79.725 | 79.642 | 0.3% | 125.4 | 0.36 | 1.00 |  |
|  |  | evmone-advanced | 13 | 79.810 | 79.746 | 0.2% | 125.2 | 0.36 | 1.00 |  |
|  |  | evm-rattle:fast | 8 | 130.3 | 130.2 | 0.4% | 76.7 | 0.59 | 1.63 |  |
|  |  | evm-rattle:reference | 8 | 132.7 | 132.4 | 0.3% | 75.3 | 0.61 | 1.66 |  |
| loop_memory | 9,997,843 | revm | 144 | 7.071 | 6.980 | 12.3% | 1414.0 | 1.00 | 1.24 | 0% |
|  |  | evmone-baseline | 225 | 4.471 | 4.451 | 8.7% | 2236.4 | 0.63 | 0.79 |  |
|  |  | evmone-advanced | 177 | 5.686 | 5.636 | 19.1% | 1758.4 | 0.80 | 1.00 |  |
|  |  | evm-rattle:fast | 175 | 5.784 | 5.522 | 26.5% | 1728.5 | 0.82 | 1.02 |  |
|  |  | evm-rattle:reference | 23 | 44.207 | 43.619 | 11.0% | 226.2 | 6.25 | 7.78 |  |
| loop_jumpi | 10,001,947 | revm | 130 | 7.605 | 7.099 | 16.4% | 1315.1 | 1.00 | 1.12 | 2% |
|  |  | evmone-baseline | 254 | 3.683 | 3.495 | 9.8% | 2715.8 | 0.48 | 0.54 |  |
|  |  | evmone-advanced | 137 | 6.807 | 6.595 | 13.4% | 1469.3 | 0.90 | 1.00 |  |
|  |  | evm-rattle:fast | 165 | 5.636 | 5.470 | 15.2% | 1774.6 | 0.74 | 0.83 |  |
|  |  | evm-rattle:reference | 39 | 23.799 | 23.407 | 9.2% | 420.3 | 3.13 | 3.50 |  |
| storage_warm | 10,002,998 | revm | 220 | 4.324 | 4.163 | 12.1% | 2313.4 | 1.00 | 0.87 | 0% |
|  |  | evmone-baseline | 206 | 4.607 | 4.368 | 10.3% | 2171.3 | 1.07 | 0.93 |  |
|  |  | evmone-advanced | 191 | 4.959 | 4.765 | 10.2% | 2017.0 | 1.15 | 1.00 |  |
|  |  | evm-rattle:fast | 709 | 1.366 | 1.292 | 9.5% | 7325.3 | 0.32 | 0.28 |  |
|  |  | evm-rattle:reference | 335 | 2.976 | 2.725 | 14.1% | 3361.2 | 0.69 | 0.60 |  |

## Geometric mean over the 11 timed workloads (label `preliminary-dec8f17`)

| engine | time / revm | time / evmone-advanced | workloads |
| --- | ---: | ---: | ---: |
| revm | 1.00 | 1.18 | 11 |
| evmone-baseline | 0.67 | 0.79 | 11 |
| evmone-advanced | 0.85 | 1.00 | 11 |
| evm-rattle:fast | 0.78 | 0.92 | 11 |
| evm-rattle:reference | 1.49 | 1.75 | 11 |

