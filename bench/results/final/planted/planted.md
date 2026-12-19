# Planted bugs (tree at commit e663f2e)

Each bug is planted alone in a fresh copy of the tree and `bazel build //cli:evm-rattle` is run for each variant.

| Bug | Level | File | reference build | fast build | Open goals (first variant) |
|---|---|---|---|---|---|
| a wrong carry in `add` | L2 | `u256/src/lib.rt` | refused (exit 1) | refused (exit 1) | `returns-clause-sum,` |
| `MULMOD` reducing early (the product taken modulo 2^256 first) | L2 | `u256/src/modular.rt` | refused (exit 1) | refused (exit 1) | `returns,`, `returns-clause-direct,` |
| a signed comparison swapped | L2 | `u256/src/signed.rt` | refused (exit 1) | refused (exit 1) | `returns-then-negative-is_negative,`, `returns-then-negative-is_negative-clause-when_false,`, `returns-then-negative-is_negative-clause-when_true,` |
| an off-by-one in memory expansion gas | L3 | `reference/src/frame.rt` | refused (exit 1) | refused (exit 1) | `returns-clause-saturated,` |
| a stack limit of 1025 | L3 | `reference/src/frame.rt` | refused (exit 1) | refused (exit 1) | `returns-clause-step,` |
| a missed jump-destination check | L3 | `reference/src/ops.rt` | refused (exit 1) | refused (exit 1) | `returns-clause-step,` |
| a pop in the wrong order (SUB's operands) | L3 | `reference/src/ops.rt` | refused (exit 1) | refused (exit 1) | none listed; first error: error: computed as far as they go, the two types differ only where one has `known.in_ok-x.field-0.0.w0 + 184467440737095 |
| a wrong `SAR` fill bit | L2 | `u256/src/signed.rt` | refused (exit 1) | refused (exit 1) | `returns-then-is_negative-clause-negative,` |
| a refund not rolled back on revert | L4 | `host/src/lib.rt` | refused (exit 1) | refused (exit 1) | `returns-clause-refund_added,` |
| a cold access charged as warm | L4 | `reference/src/ops.rt` | refused (exit 1) | refused (exit 1) | `returns-clause-rule,` |
| fast loop: the ADD arm charging 2 | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | none listed; first error: error: expected type `known.gas.result ≡ known.steps.gas - 3`, but this has type `Equal ℕ known.gas.result (known.steps. |
| fast loop: the SUB arm with its operands swapped | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | `prove-then-len-3,` |
| fast loop: the LT arm computing GT | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | `prove-then-len-11,` |
| fast loop: the DUP1 arm copying the item one deeper | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | `overflow_sub-value-then-len-lt1024-2,` |
| fast loop: the SWAP1 arm swapping with the item one deeper | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | `swap_items-requires,` |
| fast loop: the PUSH2 arm advancing the counter one short | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | none listed; first error: error: computed as far as they go, the two types differ only where one has `known.pc.result` (expected) and the other ha |
| fast loop: the MSTORE arm writing at offset + 1 | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | none listed; first error: error: computed as far as they go, the two types differ only where one has `known.in-Some-small-2.field-0` (expected) an |
| fast loop: the MSTORE arm growing the memory without paying for it | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | none listed; first error: error: computed as far as they go, the two types differ only where one has `3 - known.extension_cost-cost.result` (expec |
| fast loop: the MLOAD arm not checking that the memory covers the word | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | none listed; first error: error: expected type `known.size_with.result ≡ known.len-size.result`, but this has type `known.len-size.result ≤ known. |
| fast loop: the locals not written back before the plain path | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | `returns-then-asks_host-clause-meaning,` |
| fast loop: an arm for SLOAD, which asks the host, pushing zero | L3 | `interp/fast/src/local.rt` | not in this variant | refused (exit 1) | `steps-preserved-112,` |

Refused in every variant built: 21 of 21 planted.
