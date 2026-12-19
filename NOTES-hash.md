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

## SHA-256: in progress
