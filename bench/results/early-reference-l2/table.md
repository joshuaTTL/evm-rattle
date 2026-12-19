# evm-rattle benchmark: `reference-l2-early`

- Label: **reference-l2-early**
- Suite: main (bench/jobs) (11 workloads)
- Run: 2026-12-19T16:57:22Z to 2026-12-19T17:07:34Z on ip-172-31-52-153 (Intel(R) Xeon(R) Platinum 8488C, kernel 7.0.0-1021-aws)
- Core: every process pinned with `taskset -c 27`; busy fraction of the core and its hyperthread sibling before the run {11: 0.28, 27: 0.816}, after {11: 0.0, 27: 0.0}; load average at start 3.21, at end 2.04
- Engines:
  - `revm`: `/home/ubuntu/work/evm-rattle/bench/drivers/revm-bench/target/release/revm-bench`  (sha256 0f3853111f221775)
  - `evmone-baseline`: `/home/ubuntu/work/evm-rattle/bench/drivers/evmone-bench/build/evmone-bench` --vm baseline (sha256 f0e48e63722b0713)
  - `evmone-advanced`: `/home/ubuntu/work/evm-rattle/bench/drivers/evmone-bench/build/evmone-bench` --vm advanced (sha256 f0e48e63722b0713)
  - `evm-rattle:reference`: `/home/ubuntu/work/bin/reference-l2`  (sha256 00a0b135e560639f)

Equality check (status, gas used, return data, logs hash identical across all engines and equal to the job's metadata): 11 of 11 workloads agree.

Times are for ONE execution of the transaction: median and minimum over 10 runs, spread = (max - min) / median. Mgas/s = gas used / median time. "time / revm" = this engine's median time divided by revm's (above 1: slower than revm); likewise "time / evmone-advanced".

N is the number of executions in one timed run. "sibling busy" is how busy the hyperthread sibling of the pinned core was while the workload was timed (work there shares the physical core; it should be near 0%).

| workload | gas used | engine | N | median ms | min ms | spread | Mgas/s | time / revm | time / evmone-advanced | sibling busy |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| snailtracer_pixel | 16,624,385 | revm | 109 | 11.409 | 9.106 | 38.0% | 1457.1 | 1.00 | 1.24 | 44% |
|  |  | evmone-baseline | 197 | 5.424 | 5.072 | 60.6% | 3065.2 | 0.48 | 0.59 |  |
|  |  | evmone-advanced | 128 | 9.215 | 7.573 | 40.0% | 1804.1 | 0.81 | 1.00 |  |
|  |  | evm-rattle:reference | 33 | 31.429 | 24.974 | 64.0% | 528.9 | 2.75 | 3.41 |  |
| erc20_transfer | 34,217 | revm | 225120 | 0.00415 | 0.00395 | 31.5% | 8245.2 | 1.00 | 0.48 | 48% |
|  |  | evmone-baseline | 136690 | 0.00455 | 0.00408 | 81.2% | 7519.4 | 1.10 | 0.52 |  |
|  |  | evmone-advanced | 73911 | 0.00868 | 0.00779 | 62.7% | 3941.7 | 2.09 | 1.00 |  |
|  |  | evm-rattle:reference | 142038 | 0.00789 | 0.00655 | 75.4% | 4337.5 | 1.90 | 0.91 |  |
| erc20_mint_loop | 9,819,038 | revm | 234 | 3.949 | 3.864 | 8.8% | 2486.3 | 1.00 | 0.63 | 0% |
|  |  | evmone-baseline | 169 | 5.477 | 5.349 | 10.1% | 1792.6 | 1.39 | 0.87 |  |
|  |  | evmone-advanced | 146 | 6.315 | 6.169 | 11.0% | 1555.0 | 1.60 | 1.00 |  |
|  |  | evm-rattle:reference | 137 | 6.088 | 5.901 | 11.6% | 1612.8 | 1.54 | 0.96 |  |
| loop_arith | 9,997,825 | revm | 112 | 8.727 | 8.706 | 2.0% | 1145.6 | 1.00 | 1.38 | 0% |
|  |  | evmone-baseline | 205 | 4.768 | 4.752 | 6.0% | 2097.0 | 0.55 | 0.76 |  |
|  |  | evmone-advanced | 153 | 6.308 | 6.252 | 6.8% | 1585.0 | 0.72 | 1.00 |  |
|  |  | evm-rattle:reference | 66 | 14.471 | 14.361 | 6.1% | 690.9 | 1.66 | 2.29 |  |
| loop_divmod | 9,997,994 | revm | 34 | 29.565 | 29.443 | 17.4% | 338.2 | 1.00 | 1.57 | 1% |
|  |  | evmone-baseline | 57 | 17.450 | 17.375 | 7.1% | 572.9 | 0.59 | 0.93 |  |
|  |  | evmone-advanced | 53 | 18.820 | 18.748 | 7.2% | 531.3 | 0.64 | 1.00 |  |
|  |  | evm-rattle:reference | 16 | 61.490 | 61.227 | 10.0% | 162.6 | 2.08 | 3.27 |  |
| loop_exp | 9,996,627 | revm | 76 | 13.051 | 12.939 | 3.8% | 766.0 | 1.00 | 0.85 | 0% |
|  |  | evmone-baseline | 72 | 14.216 | 13.897 | 5.1% | 703.2 | 1.09 | 0.92 |  |
|  |  | evmone-advanced | 65 | 15.393 | 15.330 | 2.9% | 649.4 | 1.18 | 1.00 |  |
|  |  | evm-rattle:reference | 74 | 12.986 | 12.898 | 5.6% | 769.8 | 0.99 | 0.84 |  |
| loop_keccak32 | 9,997,019 | revm | 7 | 133.4 | 132.3 | 11.8% | 75.0 | 1.00 | 2.59 | 2% |
|  |  | evmone-baseline | 19 | 51.360 | 50.254 | 36.4% | 194.6 | 0.39 | 1.00 |  |
|  |  | evmone-advanced | 19 | 51.477 | 50.894 | 9.6% | 194.2 | 0.39 | 1.00 |  |
|  |  | evm-rattle:reference | 11 | 88.715 | 88.421 | 2.7% | 112.7 | 0.67 | 1.72 |  |
| loop_keccak1k | 9,995,130 | revm | 4 | 219.9 | 219.5 | 1.6% | 45.4 | 1.00 | 2.75 | 0% |
|  |  | evmone-baseline | 11 | 79.982 | 79.782 | 1.5% | 125.0 | 0.36 | 1.00 |  |
|  |  | evmone-advanced | 11 | 80.019 | 79.815 | 1.5% | 124.9 | 0.36 | 1.00 |  |
|  |  | evm-rattle:reference | 8 | 124.8 | 124.5 | 3.1% | 80.1 | 0.57 | 1.56 |  |
| loop_memory | 9,997,843 | revm | 138 | 7.128 | 7.025 | 19.1% | 1402.5 | 1.00 | 1.25 | 5% |
|  |  | evmone-baseline | 222 | 4.460 | 4.449 | 10.3% | 2241.5 | 0.63 | 0.78 |  |
|  |  | evmone-advanced | 170 | 5.722 | 5.683 | 20.0% | 1747.3 | 0.80 | 1.00 |  |
|  |  | evm-rattle:reference | 24 | 40.903 | 40.638 | 48.4% | 244.4 | 5.74 | 7.15 |  |
| loop_jumpi | 10,001,947 | revm | 140 | 7.117 | 7.091 | 4.0% | 1405.4 | 1.00 | 1.08 | 0% |
|  |  | evmone-baseline | 280 | 3.558 | 3.509 | 6.9% | 2811.3 | 0.50 | 0.54 |  |
|  |  | evmone-advanced | 151 | 6.595 | 6.590 | 4.0% | 1516.5 | 0.93 | 1.00 |  |
|  |  | evm-rattle:reference | 50 | 19.968 | 19.912 | 5.0% | 500.9 | 2.81 | 3.03 |  |
| storage_warm | 10,002,998 | revm | 235 | 4.210 | 4.147 | 7.3% | 2375.8 | 1.00 | 0.88 | 0% |
|  |  | evmone-baseline | 228 | 4.392 | 4.371 | 2.9% | 2277.7 | 1.04 | 0.92 |  |
|  |  | evmone-advanced | 210 | 4.783 | 4.766 | 0.9% | 2091.2 | 1.14 | 1.00 |  |
|  |  | evm-rattle:reference | 286 | 3.497 | 3.476 | 1.1% | 2860.8 | 0.83 | 0.73 |  |

## Geometric mean over the 11 timed workloads (label `reference-l2-early`)

| engine | time / revm | time / evmone-advanced | workloads |
| --- | ---: | ---: | ---: |
| revm | 1.00 | 1.17 | 11 |
| evmone-baseline | 0.67 | 0.78 | 11 |
| evmone-advanced | 0.85 | 1.00 | 11 |
| evm-rattle:reference | 1.57 | 1.84 | 11 |

