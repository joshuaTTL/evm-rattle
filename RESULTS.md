# evm-rattle results

Commit: 7cf9efb (this file is rewritten at each step; the final commit is named at the end of the run) · Rattle: 3237c1496bb7566637d2bacf51c67d8c984d4e56 · Fixtures: tests@v21.0.3 · Machine: Intel Xeon Platinum 8488C (AWS c7i.8xlarge), 16 cores / 32 threads, 61 GiB
Wall-clock used: 0.3 hours of 24 (in progress) · Level reached: reference L0, fast not reached

## Headline
- Conformance (proved fast | proved reference): fast not reached | reference 11,990/11,990 pass, 0 fail, 2,674 unsupported
- revme on the same fixtures: 14,636/14,664 (revme never executes the other 28 entries)
- Speed, fast vs revm, geometric mean over not reached workloads: not reached
- Speed, fast vs evmone advanced: not reached
- Proof: 0 open goals at L0, 0 axioms, 0 foreign functions, 0 unsafe blocks
- Planted bugs refused by the proved build: not reached

## What is proved
Level L0: `bazel build //cli:evm-rattle` (the proved O3 build of the `reference` variant) exits 0.

| Crate | Level | Lines of code | Lines of spec | Lines of proof | Open goals |
|---|---|---:|---:|---:|---:|
| u256 | L0 | 914 | 0 | 1 | 0 |
| keccak | L0 | 254 | 0 | 1 | 0 |
| common | L0 | 131 | 0 | 1 | 0 |
| host | L0 | 808 | 0 | 1 | 0 |
| precompiles | L0 | 884 | 0 | 1 | 0 |
| reference | L0 | 1,700 | 0 | 1 | 0 |
| tx | L0 | 546 | 0 | 1 | 0 |
| cli | L0 | 530 | 0 | 1 | 0 |
| interp (fast) | not reached | 1,984 | 0 | 1 | not reached |

The one line of proof in each crate names Rattle's automatic tactic as the default.

## What is not proved
- The reference interpreter is tested against Ethereum's fixtures, not proved against the official specification.
- L1 to L5 are not reached yet.
- At L0 nearly every goal is avoided by construction and not closed by a proof: indexes are looked
  up with `get`, sums of gas saturate, subtractions are checked. A branch that cannot be taken
  (an index this program made itself being out of range) gives the result UNSUPPORTED with the
  reason `internal-fault`, which the harness counts as a failure. No such result occurs in any
  run reported here. That such branches are unreachable is not proved.
- Trusted base: as in Rattle's threat model (the compiler, the AnTT checker, the x86 model and
  the operating system's interface).

## Conformance
| Variant | Build | Pass | Fail | Unsupported | Harness error |
|---|---|---:|---:|---:|---:|
| reference | proved O3 | 11,990 | 0 | 2,674 | 0 |
| fast | not reached | not reached | not reached | not reached | not reached |

Fixtures: `fixtures/state_tests/for_osaka`, 2,192 files, 14,664 post entries.

Unsupported by reason (reference): bls12-381 1,256; p256verify 406; ecrecover 302; bn254-pairing 252;
kzg-point-evaluation 196; bn254-mul 147; bn254-add 110; sender-recovery 3; authority-recovery 2.

Failing tests: none.

The harness can fail: with `VERY_LOW` gas changed from 3 to 4 in an **unproved** build, it reports
8,609 failures (3,381 pass, 2,674 unsupported, 0 harness errors).

Differential check: not reached.

## Speed
not reached

## Build
not reached

## Decisions and deviations
See NOTES.md. This section is completed at the end of the run.
