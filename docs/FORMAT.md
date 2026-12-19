# evm-rattle job and result format, version 1

`evm-rattle` reads one **job** from standard input and writes one **result** to standard output.
Both are flat binary records. Nothing in them is RLP, JSON or a trie: the harness does those.

## Conventions

| Name | Encoding |
| --- | --- |
| `u8` | one byte |
| `u32` | 4 bytes, little-endian |
| `u64` | 8 bytes, little-endian |
| `u256` | 32 bytes, big-endian (the EVM's word order) |
| `bytes32` | 32 raw bytes |
| `address` | 20 raw bytes |
| `bytes` | a `u32` length, then that many bytes |
| `list<T>` | a `u32` count, then that many `T` |

A job that ends early, has trailing bytes, a wrong magic or version, or a count that does not fit in
the remaining input is **malformed** (result status 5). So is one with `repeat` 0, a flag byte
other than 0 or 1, a block `number` or a pre-state account `nonce` of 2^64 or more (Ethereum has
neither), or more than 256 block hashes.

## Job

```
magic            4 bytes   "EVMJ"
version          u32       1
repeat           u32       how many times to execute the transaction, at least 1

-- environment
chain_id         u256
coinbase         address
number           u256
timestamp        u256
block_gas_limit  u256
base_fee         u256
prev_randao      bytes32
excess_blob_gas  u256
block_hashes     list<bytes32>   at most 256 entries

-- transaction
tx_type          u8        0 legacy, 1 access list, 2 fee market, 3 blob, 4 set code
sender           address
has_to           u8        0 for contract creation, 1 otherwise
to               address   all zero when has_to is 0
nonce            u256
gas_limit        u256
value            u256
gas_price        u256      types 0 and 1; zero otherwise
max_fee_per_gas            u256   types 2, 3, 4; zero otherwise
max_priority_fee_per_gas   u256   types 2, 3, 4; zero otherwise
max_fee_per_blob_gas       u256   type 3; zero otherwise
data             bytes
access_list      list<access>            empty for type 0
blob_hashes      list<bytes32>           empty unless type 3
authorizations   list<authorization>     empty unless type 4
has_signature    u8        0, 1 or 2 (see Signature fields)
sig_v            u256      legacy: v. Typed: y_parity. Zero when has_signature is 0
sig_r            u256
sig_s            u256
tx_chain_id      u256      types 1 to 4: the transaction's own chain id. Type 0: zero, unused

-- pre-state
accounts         list<account>
```

```
access:
  address        address
  keys           list<bytes32>

authorization:
  chain_id       u256
  address        address
  nonce          u256
  y_parity       u256
  r              u256
  s              u256
  has_signer     u8        0 or 1
  signer         address   all zero when has_signer is 0

account:
  address        address
  nonce          u256
  balance        u256
  code           bytes
  storage        list<slot>

slot:
  key            bytes32
  value          bytes32
```

### Meaning

- **repeat.** Each execution starts from the same pre-state. The result is that of the last
  execution. Conformance jobs use 1. Benchmarks use larger counts and time the difference between
  two counts, so that process start, parsing and state setup cancel out.
- **block_hashes.** With `n` entries, entry `i` is the hash of block `number - n + i`. `BLOCKHASH`
  of a block outside that window, or of `number` or later, is zero, as in the specification. The
  specification takes the list from the chain; a state test has no chain, so the harness fills the
  list with the convention of the state test runners: the hash of block `k` is
  `keccak256(decimal string of k)`.
- **sender.** The sender is supplied, never recovered. `evm-rattle` contains no elliptic curve
  code. When `has_signature` is 2 the sender is not supplied, and `sender` is all zero.
- **Signature fields.** When `has_signature` is 1, `evm-rattle` applies the range checks that the
  specification's `chain_id` and `recover_sender` apply before recovery: for a legacy transaction
  `v` is 27, 28, or encodes a chain id (which must equal `chain_id`); for a typed transaction
  `y_parity` is 0 or 1; `0 < r < N`; `0 < s <= N / 2`. A failure rejects the transaction. When they
  pass, the supplied `sender` is taken as the recovered one. When `has_signature` is 0 these checks
  are skipped: the job states that the signature is valid for `sender`.
  `has_signature` 2 says that there is a signature and that nobody vouches for a sender: recovery
  failed, or was not tried. The range checks are applied as for 1. If the transaction fails any
  check that needs no sender, it is rejected. Otherwise the result is `UNSUPPORTED` with reason
  `sender-recovery`, because every check that is left reads the sender's account.
  The harness recovers the sender of each entry itself, and writes 2 when that fails or gives an
  address other than the fixture's `sender`.
- **tx_chain_id.** A typed transaction carries its own chain id, which the specification compares
  with the block's. A typed transaction with `tx_chain_id != chain_id` is rejected, whether or not
  `has_signature` is set.
- **Authorizations.** For each tuple the specification's checks that need no curve arithmetic are
  applied (chain id, nonce range, `y_parity`, `r`, `s`). If they pass and `has_signer` is 1, `signer`
  is taken as the recovered authority. If they pass and `has_signer` is 0, the result is
  `UNSUPPORTED` with reason `authority-recovery`. A tuple with `nonce >= 2^64` or
  `y_parity >= 2^8` cannot be decoded as a transaction at all, so the transaction is rejected.
- **Pre-state.** Every account that exists before the transaction. An account that is not listed
  does not exist. Storage lists only non-zero values. Addresses are unique, and keys are unique
  within an account; a job that repeats one is malformed.
- **Fork.** The rules are Osaka's. The blob schedule is Osaka's (`BLOB_BASE_FEE_UPDATE_FRACTION`
  5007716, at most 9 blobs of gas per block, at most 6 blobs per transaction). The block's gas used
  and blob gas used before this transaction are zero, as in a state test.

## Result

```
magic            4 bytes   "EVMR"
version          u32       1
status           u8
reason           bytes     ASCII; empty for status 0
gas_used         u64       gas used after refunds and the calldata floor; 0 for status 3, 4, 5
output           bytes
logs             list<log>
accounts         list<post_account>
```

```
log:
  address        address
  topics         list<bytes32>   at most 4
  data           bytes

post_account:
  address        address
  exists         u8        0 or 1
  nonce          u256      zero when exists is 0
  balance        u256      zero when exists is 0
  code           bytes     empty when exists is 0
  storage        list<slot>   non-zero values only; empty when exists is 0
```

| Status | Name | Meaning | Process exit code |
| --- | --- | --- | --- |
| 0 | `SUCCESS` | The transaction was included and its top-level frame succeeded | 0 |
| 1 | `REVERT` | Included; the top-level frame executed `REVERT` | 0 |
| 2 | `HALT` | Included; the top-level frame halted exceptionally (reason names the error) | 0 |
| 3 | `REJECTED` | The transaction is invalid and changes nothing (reason names the check) | 0 |
| 4 | `UNSUPPORTED` | Execution reached something out of scope (reason says what) | 2 |
| 5 | `MALFORMED` | The job could not be parsed | 3 |

Exit code 1 means that reading the job or writing the result failed. It is also the exit code
when a result has a field longer than 2^32 - 1 bytes, which the format can't hold: nothing is
written then. A harness counts exit code 1 as a harness error.

- **output.** The specification's `MessageCallOutput.return_data`: for a call, the data returned or
  reverted with; for a successful creation, the deployed code; empty after an exceptional halt.
- **logs.** In emission order. Empty unless the status is 0.
- **accounts.** For status 0, 1 and 2: every account that the job listed and every account that
  the transaction created or touched, each once, in no particular order, with its full state after
  the transaction (fees and refunds paid, self-destructed accounts removed). An account that does
  not exist afterwards has `exists` 0. The harness builds the post-state from this list alone.
  For status 3, 4 and 5 the list is empty.
- **UNSUPPORTED reasons.** `precompile-ecrecover`, `precompile-bn254-add`, `precompile-bn254-mul`,
  `precompile-bn254-pairing`, `precompile-kzg-point-evaluation`, `precompile-bls12-381`,
  `precompile-p256verify`, `authority-recovery`, `sender-recovery`. The result carries no gas, output, logs or
  accounts: an unsupported run has no answer.
- **`internal-fault`.** One more reason travels with status 4 and is not out of scope: a check
  inside `evm-rattle` that cannot fail did. The run has no answer. A harness counts it as a
  failure, never as unsupported.
- **REJECTED reasons.** One name per check of the specification, for example
  `intrinsic-gas-too-low`, `insufficient-funds`, `nonce-too-low`, `nonce-too-high`,
  `gas-limit-exceeds-block`, `gas-limit-exceeds-maximum`, `max-fee-below-base-fee`,
  `priority-fee-above-max-fee`, `initcode-too-large`, `nonce-is-max`, `sender-not-eoa`,
  `invalid-signature`, `wrong-chain-id`, `blob-count-zero`, `blob-count-exceeded`,
  `blob-gas-exceeded`, `blob-hash-version`, `max-fee-per-blob-gas-too-low`,
  `blob-tx-creation`, `set-code-tx-creation`, `empty-authorization-list`,
  `authorization-undecodable`, `gas-price-product-overflow`. The harness checks only that a
  rejection happened where the fixture expects one, and not which reason.
