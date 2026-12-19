# L5 Hashes: notes (working copy ~/work/evm-rattle-hash)

Kept up to date as the work goes, so that it survives an interruption.

## Tools outside the repository
- `~/lem-hash.sh [File] [flags]`: copies `keccak/` and `precompiles/` `specs/*.antt` and `lemmas/*.antt` into the
  scratch AnTT project `~/work/lemmas-hash` (library `dev`) and runs `antt check`. Seconds.
- `~/work/hash-tools/gen_round_proof.py`, `gen_sponge_proof.py`: write `keccak/proofs/Rounds.antt` and
  `keccak/proofs/Sponge.antt` (the long lists of facts are generated; run from `keccak/`).
- Logs: `~/logs/hash-*.log`.

## Keccak-256: done
- Spec: `keccak/specs/Keccak.antt` (from FIPS 202: lanes as a list of 25, theta, rho, pi, chi, iota, OFFSETS,
  CONSTANTS, round, keccak_f, absorb, padding 0x01 .. 0x80, absorbed, squeezed, keccak256).
- Spec tests: `keccak/specs/Tests.antt`: five digests by `refl` (empty, abc, 135 bytes, 136 bytes, 300 bytes),
  compared with pycryptodome. A wrong digest is refused (tried).
- Code: `round` reads the 25 lanes into locals and writes one array; `absorb` likewise with `lane_at`;
  `last_block` builds the padded block; `squeeze` gives the 32 bytes. Public signatures unchanged.
- Contracts: round, keccak_f, lane_at (requires i < 17, inner), absorb, last_block (requires length < 136, inner),
  squeeze, keccak256 (`ensures digest { result ≡ specs.keccak256 data.now }`).
- Proofs: `proofs/Invariants.antt` (keccak_f, keccak256), `proofs/Rounds.antt` (round), `proofs/Sponge.antt`
  (absorb, last_block, keccak256); lemmas in `lemmas/Rounds.antt`, `lemmas/Sponge.antt`.
- `bazel build //keccak` exits 0. Planted bugs (a rotation offset, the 0x80 mark, a lane index) each fail the build.

## SHA-256: done
- Spec: `precompiles/specs/Sha256.antt` (from FIPS 180-4: add32, rotr32, shr, ch, maj, the four sigmas, K, H0,
  block_word, next_word, extended, schedule, step, rounds, compress, marks, padding, hashed, be_words, sha256).
- Spec tests: `precompiles/specs/Sha256Tests.antt`: six digests by `refl` (empty, abc, 55, 56, 64 and 200 bytes),
  compared with Python hashlib. A wrong digest fails the build (tried).
- Code: `word_at`, `next_word`, `schedule`, `step`, `compress`, `hash_blocks`, `digest_of` are new or rewritten
  inner functions; `padded` has its old body; `sha256` hashes the whole blocks, pads what is left, hashes that.
  Public signatures unchanged. The old helpers `at`, `put`, `word_of` are gone.
- Contracts: every function above; `padded` is public and used by ripemd160, so it has no `requires`: its
  contract is `length rest.now < 64 -> result = rest ++ marks ++ bits`. `sha256`:
  `ensures digest { result ≡ specs.sha256 data.now }`.
- Proofs: `proofs/Invariants.antt` (schedule, compress, hash_blocks, digest_of), `proofs/Sha256.antt` (11 goals);
  lemmas in `lemmas/Sha256Blocks.antt`, `lemmas/Sha256Message.antt`.
- `bazel build //precompiles` exits 0. Planted bugs (a rotation in the schedule, the 56-byte limit of the padding,
  a word of H0, a word of the final addition) each fail the build.

## Checks on the final tree
- `bazel build //cli:evm_rattle.unproved` and the harness: `entries 14664: pass 11990, fail 0, unsupported 2674,
  harness-error 0`.
- `bazel build //cli:evm-rattle --jobs 8` exits 0.

## Speed (unproved binaries, old hash sources against new, same tree otherwise)
- Keccak: `bench/run_bench.py` on loop_keccak32 and loop_keccak1k, quiet core: 88.3 -> 92.2 ms and
  124.4 -> 133.7 ms (medians of 10), so 4 to 7 % slower on these two Keccak-only jobs. The old round with the new
  sponge is as slow as the new code, so the cost is in the sponge part (absorb, last_block), not in the round.
  The new `absorb` compiles to 32-byte vector xors; not looked into further. `#[inline(always)]` on `round`,
  `lane_at` or `absorb` changes nothing.
- SHA-256: a loop of calls to precompile 2 over 1024 bytes and over 32 bytes (jobs made in /tmp, same answers
  as Python hashlib): 0.27 -> 0.26 s and 0.10 -> 0.10 s. Not slower.
