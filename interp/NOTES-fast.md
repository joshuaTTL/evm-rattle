# Notes on the fast interpreter (interp/)

Times are UTC from `date` on the server. Work is done in `~/work/evm-rattle-fast`.

## Log

- 2026-12-19 16:32 **L0 and L1 for the fast variant.** `bazel build //cli:evm-rattle --define=variant=fast`
  exits 0, with `#![total]` kept (lib.rt is unchanged).
  - `frame.rt` is now `reference/src/frame.rt` (checked style) with two differences: the jump
    destinations are a bitmap (`Vec<u64>`, built with a `for` loop and a moving one-bit mask, read
    with `get(target / 64)`), and the stack is made with `Vec::with_capacity(1024)`. The old
    `code_len` field is gone: a position past the code has no bit set or no word.
  - `run.rt` is rewritten in checked style: `pop()`, `last_mut()`, `get()`, `get_mut()`,
    `first_chunk::<32>()`, `checked_sub`, `wrapping_add` on the counter. No index, cast or
    overflow goal is left for a tactic.
  - `proofs/Invariants.antt` is a copy of `reference/proofs/Invariants.antt` (same function names,
    same sizes, the loop measure is `gas_left`).
  - Termination of the loop is by the same run-time check as in `reference/src/run.rt`
    (`if frame.gas_left >= before { return Err(fault()) }` after every instruction).
  - Planted bug (an unchecked `frame.stack[at]`): the proved build fails with 1 open goal, so the
    verdict is real.
