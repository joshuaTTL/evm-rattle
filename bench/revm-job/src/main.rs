//! revm-job: the revm baseline behind the evm-rattle job/result format.
//!
//! Reads one job (docs/FORMAT.md, version 1) on stdin, executes the
//! transaction with revm configured for Osaka, writes one result on stdout.
//!
//! revm does not see signatures, so the checks that FORMAT.md lists under
//! "Signature fields", "tx_chain_id" and "Authorizations" are done here,
//! before revm runs. Where a job value does not fit revm's types the stub
//! either rejects (when the specification would reject for certain) or
//! answers UNSUPPORTED with a `revm-range-*` reason.
//!
//! has_signature 2 (a signature, but no sender is supplied): the stub
//! follows FORMAT.md's rule and does not recover the sender either. It
//! rejects when a check that needs no sender fails, and otherwise answers
//! UNSUPPORTED `sender-recovery`. To find out whether revm's own
//! sender-independent checks pass, it runs the transaction once from a
//! stand-in sender that cannot fail the sender-dependent ones (nonce equal
//! to the transaction's, balance 2^256 - 1, no code) and looks only at
//! whether revm rejected it.
//!
//! Options:
//!   --mutate balance|log|status|gas|output
//!                                 corrupt the result (to show that the harness
//!                                 and the fuzzer can fail)
//!   --batch                       serve many jobs from one process (see `batch`)
//!   --wrong-fork prague|cancun|shanghai
//!                                 run the job under an older fork: a deliberately
//!                                 wrong interpreter, for the fuzzer's self-test
//!   --check-signers               instead of executing, recover every
//!                                 authorization's authority and compare with
//!                                 the supplied signer; text on stdout

use revm::{
    bytecode::Bytecode,
    context::{block::BlockEnv, cfg::CfgEnv, tx::TxEnv},
    context_interface::{
        either::Either,
        result::{EVMError, ExecutionResult, InvalidTransaction, Output},
        transaction::{
            AccessList, AccessListItem, Authorization, RecoveredAuthority, RecoveredAuthorization,
            SignedAuthorization,
        },
    },
    database::{CacheState, State},
    primitives::{hardfork::SpecId, keccak256, Address, Bytes, TxKind, B256, KECCAK_EMPTY, U256},
    state::AccountInfo,
    Context, Database, ExecuteCommitEvm, ExecuteEvm, MainBuilder, MainContext,
};
use std::{
    collections::HashSet,
    convert::Infallible,
    io::{Read, Write},
    process::exit,
};

// ------------------------------------------------------------------ format

const STATUS_SUCCESS: u8 = 0;
const STATUS_REVERT: u8 = 1;
const STATUS_HALT: u8 = 2;
const STATUS_REJECTED: u8 = 3;
const STATUS_UNSUPPORTED: u8 = 4;
const STATUS_MALFORMED: u8 = 5;

struct Slot {
    key: B256,
    value: B256,
}

struct JobAccount {
    address: Address,
    nonce: U256,
    balance: U256,
    code: Vec<u8>,
    storage: Vec<Slot>,
}

struct JobAuth {
    chain_id: U256,
    address: Address,
    nonce: U256,
    y_parity: U256,
    r: U256,
    s: U256,
    has_signer: bool,
    signer: Address,
}

struct Job {
    repeat: u32,
    chain_id: U256,
    coinbase: Address,
    number: U256,
    timestamp: U256,
    block_gas_limit: U256,
    base_fee: U256,
    prev_randao: B256,
    excess_blob_gas: U256,
    block_hashes: Vec<B256>,
    tx_type: u8,
    sender: Address,
    has_to: bool,
    to: Address,
    nonce: U256,
    gas_limit: U256,
    value: U256,
    gas_price: U256,
    max_fee_per_gas: U256,
    max_priority_fee_per_gas: U256,
    max_fee_per_blob_gas: U256,
    data: Vec<u8>,
    access_list: Vec<(Address, Vec<B256>)>,
    blob_hashes: Vec<B256>,
    authorizations: Vec<JobAuth>,
    /// 0: no signature, the sender is vouched for. 1: signature and sender.
    /// 2: signature, no sender supplied.
    has_signature: u8,
    sig_v: U256,
    sig_r: U256,
    sig_s: U256,
    tx_chain_id: U256,
    accounts: Vec<JobAccount>,
}

struct Reader<'a> {
    data: &'a [u8],
    pos: usize,
}

type PResult<T> = Result<T, String>;

impl<'a> Reader<'a> {
    fn remaining(&self) -> usize {
        self.data.len() - self.pos
    }
    fn take(&mut self, n: usize, what: &str) -> PResult<&'a [u8]> {
        if n > self.remaining() {
            return Err(format!("ends early in {what}"));
        }
        let s = &self.data[self.pos..self.pos + n];
        self.pos += n;
        Ok(s)
    }
    fn u8(&mut self, what: &str) -> PResult<u8> {
        Ok(self.take(1, what)?[0])
    }
    fn flag(&mut self, what: &str) -> PResult<bool> {
        match self.u8(what)? {
            0 => Ok(false),
            1 => Ok(true),
            v => Err(format!("{what} is {v}, not 0 or 1")),
        }
    }
    fn u32(&mut self, what: &str) -> PResult<u32> {
        Ok(u32::from_le_bytes(self.take(4, what)?.try_into().unwrap()))
    }
    fn u256(&mut self, what: &str) -> PResult<U256> {
        Ok(U256::from_be_slice(self.take(32, what)?))
    }
    fn b256(&mut self, what: &str) -> PResult<B256> {
        Ok(B256::from_slice(self.take(32, what)?))
    }
    fn address(&mut self, what: &str) -> PResult<Address> {
        Ok(Address::from_slice(self.take(20, what)?))
    }
    fn bytes(&mut self, what: &str) -> PResult<Vec<u8>> {
        let n = self.u32(what)? as usize;
        Ok(self.take(n, what)?.to_vec())
    }
    /// A list count: it must fit in the remaining input.
    fn count(&mut self, min_item: usize, what: &str) -> PResult<usize> {
        let n = self.u32(what)? as usize;
        if n.checked_mul(min_item).map_or(true, |t| t > self.remaining()) {
            return Err(format!("{what} count {n} does not fit in the remaining input"));
        }
        Ok(n)
    }
}

fn parse_job(data: &[u8]) -> PResult<Job> {
    let mut r = Reader { data, pos: 0 };
    if r.take(4, "magic")? != b"EVMJ" {
        return Err("wrong magic".into());
    }
    if r.u32("version")? != 1 {
        return Err("wrong version".into());
    }
    let repeat = r.u32("repeat")?;
    if repeat == 0 {
        return Err("repeat is 0".into());
    }
    let chain_id = r.u256("chain_id")?;
    let coinbase = r.address("coinbase")?;
    let number = r.u256("number")?;
    if number > U256::from(u64::MAX) {
        return Err("block number is 2^64 or more".into());
    }
    let timestamp = r.u256("timestamp")?;
    let block_gas_limit = r.u256("block_gas_limit")?;
    let base_fee = r.u256("base_fee")?;
    let prev_randao = r.b256("prev_randao")?;
    let excess_blob_gas = r.u256("excess_blob_gas")?;
    let n = r.count(32, "block_hashes")?;
    if n > 256 {
        return Err("more than 256 block hashes".into());
    }
    let mut block_hashes = Vec::with_capacity(n);
    for _ in 0..n {
        block_hashes.push(r.b256("block hash")?);
    }
    let tx_type = r.u8("tx_type")?;
    if tx_type > 4 {
        return Err(format!("tx_type {tx_type}"));
    }
    let sender = r.address("sender")?;
    let has_to = r.flag("has_to")?;
    let to = r.address("to")?;
    let nonce = r.u256("nonce")?;
    let gas_limit = r.u256("gas_limit")?;
    let value = r.u256("value")?;
    let gas_price = r.u256("gas_price")?;
    let max_fee_per_gas = r.u256("max_fee_per_gas")?;
    let max_priority_fee_per_gas = r.u256("max_priority_fee_per_gas")?;
    let max_fee_per_blob_gas = r.u256("max_fee_per_blob_gas")?;
    let data_field = r.bytes("data")?;
    let n = r.count(24, "access_list")?;
    let mut access_list = Vec::with_capacity(n);
    for _ in 0..n {
        let address = r.address("access address")?;
        let nk = r.count(32, "access keys")?;
        let mut keys = Vec::with_capacity(nk);
        for _ in 0..nk {
            keys.push(r.b256("access key")?);
        }
        access_list.push((address, keys));
    }
    let n = r.count(32, "blob_hashes")?;
    let mut blob_hashes = Vec::with_capacity(n);
    for _ in 0..n {
        blob_hashes.push(r.b256("blob hash")?);
    }
    let n = r.count(32 + 20 + 32 * 4 + 1 + 20, "authorizations")?;
    let mut authorizations = Vec::with_capacity(n);
    for _ in 0..n {
        authorizations.push(JobAuth {
            chain_id: r.u256("auth chain_id")?,
            address: r.address("auth address")?,
            nonce: r.u256("auth nonce")?,
            y_parity: r.u256("auth y_parity")?,
            r: r.u256("auth r")?,
            s: r.u256("auth s")?,
            has_signer: r.flag("has_signer")?,
            signer: r.address("signer")?,
        });
    }
    let has_signature = r.u8("has_signature")?;
    if has_signature > 2 {
        return Err(format!("has_signature is {has_signature}, not 0, 1 or 2"));
    }
    let sig_v = r.u256("sig_v")?;
    let sig_r = r.u256("sig_r")?;
    let sig_s = r.u256("sig_s")?;
    let tx_chain_id = r.u256("tx_chain_id")?;
    let n = r.count(20 + 32 + 32 + 4 + 4, "accounts")?;
    let mut accounts = Vec::with_capacity(n);
    let mut seen: HashSet<Address> = HashSet::with_capacity(n);
    for _ in 0..n {
        let address = r.address("account address")?;
        if !seen.insert(address) {
            return Err(format!("account {address} listed twice"));
        }
        let nonce = r.u256("account nonce")?;
        if nonce > U256::from(u64::MAX) {
            return Err(format!("nonce of account {address} is 2^64 or more"));
        }
        let balance = r.u256("account balance")?;
        let code = r.bytes("account code")?;
        let ns = r.count(64, "storage")?;
        let mut storage = Vec::with_capacity(ns);
        let mut keys: HashSet<B256> = HashSet::with_capacity(ns);
        for _ in 0..ns {
            let key = r.b256("storage key")?;
            let value = r.b256("storage value")?;
            if !keys.insert(key) {
                return Err(format!("account {address} lists key {key} twice"));
            }
            storage.push(Slot { key, value });
        }
        accounts.push(JobAccount { address, nonce, balance, code, storage });
    }
    if r.remaining() != 0 {
        return Err(format!("{} trailing bytes", r.remaining()));
    }
    Ok(Job {
        repeat,
        chain_id,
        coinbase,
        number,
        timestamp,
        block_gas_limit,
        base_fee,
        prev_randao,
        excess_blob_gas,
        block_hashes,
        tx_type,
        sender,
        has_to,
        to,
        nonce,
        gas_limit,
        value,
        gas_price,
        max_fee_per_gas,
        max_priority_fee_per_gas,
        max_fee_per_blob_gas,
        data: data_field,
        access_list,
        blob_hashes,
        authorizations,
        has_signature,
        sig_v,
        sig_r,
        sig_s,
        tx_chain_id,
        accounts,
    })
}

struct OutLog {
    address: Address,
    topics: Vec<B256>,
    data: Vec<u8>,
}

struct OutAccount {
    address: Address,
    exists: bool,
    nonce: U256,
    balance: U256,
    code: Vec<u8>,
    storage: Vec<(B256, B256)>,
}

struct Outcome {
    status: u8,
    reason: String,
    gas_used: u64,
    output: Vec<u8>,
    logs: Vec<OutLog>,
    accounts: Vec<OutAccount>,
}

impl Outcome {
    fn bare(status: u8, reason: impl Into<String>) -> Self {
        Outcome {
            status,
            reason: reason.into(),
            gas_used: 0,
            output: Vec::new(),
            logs: Vec::new(),
            accounts: Vec::new(),
        }
    }
    fn rejected(reason: impl Into<String>) -> Self {
        Self::bare(STATUS_REJECTED, reason)
    }
    fn unsupported(reason: impl Into<String>) -> Self {
        Self::bare(STATUS_UNSUPPORTED, reason)
    }
}

fn put_bytes(out: &mut Vec<u8>, b: &[u8]) {
    out.extend_from_slice(&(b.len() as u32).to_le_bytes());
    out.extend_from_slice(b);
}

fn encode_result(o: &Outcome) -> Vec<u8> {
    let mut out = Vec::new();
    out.extend_from_slice(b"EVMR");
    out.extend_from_slice(&1u32.to_le_bytes());
    out.push(o.status);
    put_bytes(&mut out, o.reason.as_bytes());
    out.extend_from_slice(&o.gas_used.to_le_bytes());
    put_bytes(&mut out, &o.output);
    out.extend_from_slice(&(o.logs.len() as u32).to_le_bytes());
    for log in &o.logs {
        out.extend_from_slice(log.address.as_slice());
        out.extend_from_slice(&(log.topics.len() as u32).to_le_bytes());
        for t in &log.topics {
            out.extend_from_slice(t.as_slice());
        }
        put_bytes(&mut out, &log.data);
    }
    out.extend_from_slice(&(o.accounts.len() as u32).to_le_bytes());
    for a in &o.accounts {
        out.extend_from_slice(a.address.as_slice());
        out.push(a.exists as u8);
        out.extend_from_slice(&a.nonce.to_be_bytes::<32>());
        out.extend_from_slice(&a.balance.to_be_bytes::<32>());
        put_bytes(&mut out, &a.code);
        out.extend_from_slice(&(a.storage.len() as u32).to_le_bytes());
        for (k, v) in &a.storage {
            out.extend_from_slice(k.as_slice());
            out.extend_from_slice(v.as_slice());
        }
    }
    out
}

fn exit_code(status: u8) -> i32 {
    match status {
        STATUS_UNSUPPORTED => 2,
        STATUS_MALFORMED => 3,
        _ => 0,
    }
}

// -------------------------------------------------------------- pre-checks

/// secp256k1 group order N.
const SECP256K1N: U256 = U256::from_be_bytes([
    0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xfe,
    0xba, 0xae, 0xdc, 0xe6, 0xaf, 0x48, 0xa0, 0x3b, 0xbf, 0xd2, 0x5e, 0x8c, 0xd0, 0x36, 0x41, 0x41,
]);

/// `0 < r < N` and `0 < s <= N / 2`.
fn rs_in_range(r: U256, s: U256) -> bool {
    let half = SECP256K1N >> 1;
    !r.is_zero() && r < SECP256K1N && !s.is_zero() && s <= half
}

/// The checks of the specification's `chain_id` and `recover_sender` that
/// need no curve arithmetic, and the typed transaction's chain id check.
fn check_signature_and_chain_id(job: &Job) -> Result<(), &'static str> {
    let u64_max = U256::from(u64::MAX);
    let signed = job.has_signature != 0;
    if job.tx_type == 0 {
        if signed {
            let v = job.sig_v;
            if v != U256::from(27) && v != U256::from(28) {
                if v < U256::from(35) {
                    return Err("invalid-signature");
                }
                let tx_chain_id = (v - U256::from(35)) >> 1;
                if tx_chain_id > u64_max {
                    return Err("invalid-signature");
                }
                if tx_chain_id != job.chain_id {
                    return Err("wrong-chain-id");
                }
            }
        }
    } else {
        if job.tx_chain_id != job.chain_id {
            return Err("wrong-chain-id");
        }
        if signed && job.sig_v > U256::from(1) {
            return Err("invalid-signature");
        }
    }
    if signed && !rs_in_range(job.sig_r, job.sig_s) {
        return Err("invalid-signature");
    }
    Ok(())
}

/// Real recovery of an authorization's authority (the stub has curve code;
/// evm-rattle does not).
fn recover_authority(a: &JobAuth) -> RecoveredAuthority {
    let inner = Authorization {
        chain_id: a.chain_id,
        address: a.address,
        nonce: a.nonce.saturating_to::<u64>(),
    };
    let y: u8 = a.y_parity.saturating_to::<u8>();
    SignedAuthorization::new_unchecked(inner, y, a.r, a.s)
        .recover_authority()
        .map_or(RecoveredAuthority::Invalid, RecoveredAuthority::Valid)
}

fn auth_range_checks_pass(a: &JobAuth) -> bool {
    a.y_parity <= U256::from(1) && rs_in_range(a.r, a.s)
}

// --------------------------------------------------------------- execution

/// The database under revm's `State`: every account of the job is preloaded
/// into the cache, so the only thing left to answer is BLOCKHASH.
struct JobDb {
    number: U256,
    block_hashes: Vec<B256>,
}

impl Database for JobDb {
    type Error = Infallible;

    fn basic(&mut self, _address: Address) -> Result<Option<AccountInfo>, Self::Error> {
        Ok(None)
    }
    fn code_by_hash(&mut self, _code_hash: B256) -> Result<Bytecode, Self::Error> {
        Ok(Bytecode::default())
    }
    fn storage(&mut self, _address: Address, _index: U256) -> Result<U256, Self::Error> {
        Ok(U256::ZERO)
    }
    fn block_hash(&mut self, number: u64) -> Result<B256, Self::Error> {
        // Entry i is the hash of block `number - n + i`.
        let n = U256::from(self.block_hashes.len());
        let k = U256::from(number);
        if k < self.number && self.number - k <= n {
            let i = (n - (self.number - k)).to::<usize>();
            return Ok(self.block_hashes[i]);
        }
        Ok(B256::ZERO)
    }
}

fn reason_of(e: &InvalidTransaction) -> String {
    use InvalidTransaction::*;
    let s = match e {
        PriorityFeeGreaterThanMaxFee => "priority-fee-above-max-fee",
        GasPriceLessThanBasefee => "max-fee-below-base-fee",
        CallerGasLimitMoreThanBlock => "gas-limit-exceeds-block",
        CallGasCostMoreThanGasLimit { .. } => "intrinsic-gas-too-low",
        GasFloorMoreThanGasLimit { .. } => "intrinsic-gas-too-low",
        RejectCallerWithCode => "sender-not-eoa",
        LackOfFundForMaxFee { .. } => "insufficient-funds",
        OverflowPaymentInTransaction => "gas-price-product-overflow",
        NonceOverflowInTransaction => "nonce-is-max",
        NonceTooHigh { .. } => "nonce-too-high",
        NonceTooLow { .. } => "nonce-too-low",
        CreateInitCodeSizeLimit => "initcode-too-large",
        InvalidChainId => "wrong-chain-id",
        TxGasLimitGreaterThanCap { .. } => "gas-limit-exceeds-maximum",
        BlobGasPriceGreaterThanMax { .. } => "max-fee-per-blob-gas-too-low",
        EmptyBlobs => "blob-count-zero",
        BlobCreateTransaction => "blob-tx-creation",
        TooManyBlobs { .. } => "blob-count-exceeded",
        BlobVersionNotSupported => "blob-hash-version",
        EmptyAuthorizationList => "empty-authorization-list",
        other => return format!("revm:{other:?}").replace(' ', ""),
    };
    s.to_string()
}

fn run(job: &Job) -> Result<Outcome, String> {
    // ---- checks revm does not make, or cannot make with its integer widths
    if let Err(reason) = check_signature_and_chain_id(job) {
        return Ok(Outcome::rejected(reason));
    }
    if (job.tx_type == 3 || job.tx_type == 4) && !job.has_to {
        return Ok(Outcome::rejected(if job.tx_type == 3 {
            "blob-tx-creation"
        } else {
            "set-code-tx-creation"
        }));
    }
    let u64_max = U256::from(u64::MAX);
    let u128_max = U256::from(u128::MAX);
    if job.tx_type == 4 {
        for a in &job.authorizations {
            // Not decodable as a transaction at all: nonce is a U64 and
            // y_parity a U8 in the specification.
            if a.nonce > u64_max || a.y_parity > U256::from(u8::MAX) {
                return Ok(Outcome::rejected("authorization-undecodable"));
            }
        }
    }
    // nonce >= 2^64 - 1 is NonceOverflowError in the specification (and a
    // nonce above 2^64 - 1 does not decode).
    if job.nonce >= u64_max {
        return Ok(Outcome::rejected("nonce-is-max"));
    }
    // A gas limit above 2^64 - 1 exceeds Osaka's 2^24 cap for certain.
    if job.gas_limit > u64_max {
        return Ok(Outcome::rejected("gas-limit-exceeds-maximum"));
    }
    // Environment values beyond revm's widths cannot be run faithfully.
    if job.chain_id > u64_max {
        return Ok(Outcome::unsupported("revm-range-chain-id"));
    }
    if job.block_gas_limit > u64_max {
        return Ok(Outcome::unsupported("revm-range-block-gas-limit"));
    }
    if job.base_fee > u64_max {
        return Ok(Outcome::unsupported("revm-range-base-fee"));
    }
    if job.excess_blob_gas > u64_max {
        return Ok(Outcome::unsupported("revm-range-excess-blob-gas"));
    }
    // Fee fields are u128 in revm. If one is larger, the transaction is
    // rejected by the specification whenever the sender cannot pay
    // gas_limit * fee (+ value); only a sender with a balance that large
    // would make it run, and that the stub cannot do.
    let typed_fee = job.tx_type >= 2;
    let fee = if typed_fee { job.max_fee_per_gas } else { job.gas_price };
    let prio = if typed_fee { job.max_priority_fee_per_gas } else { U256::ZERO };
    let blob_fee = if job.tx_type == 3 { job.max_fee_per_blob_gas } else { U256::ZERO };
    if fee > u128_max || prio > u128_max || blob_fee > u128_max {
        if typed_fee && prio > fee {
            return Ok(Outcome::rejected("priority-fee-above-max-fee"));
        }
        if job.has_signature == 2 {
            // What is left to decide needs the sender's balance.
            return Ok(Outcome::unsupported("sender-recovery"));
        }
        let balance = job
            .accounts
            .iter()
            .find(|a| a.address == job.sender)
            .map_or(U256::ZERO, |a| a.balance);
        let blob_gas = U256::from(job.blob_hashes.len() as u64) * U256::from(131072u64);
        let cost = job
            .gas_limit
            .checked_mul(fee)
            .and_then(|c| blob_gas.checked_mul(blob_fee).and_then(|b| c.checked_add(b)))
            .and_then(|c| c.checked_add(job.value));
        match cost {
            Some(c) if c <= balance => return Ok(Outcome::unsupported("revm-range-fee")),
            _ => return Ok(Outcome::rejected("insufficient-funds")),
        }
    }

    // ---- configuration: Osaka
    let mut cfg = CfgEnv::default();
    cfg.chain_id = job.chain_id.to::<u64>();
    cfg.set_spec_and_mainnet_gas_params(*FORK.get().unwrap_or(&SpecId::OSAKA));
    cfg.set_max_blobs_per_tx(6);

    let mut block = BlockEnv {
        number: job.number,
        beneficiary: job.coinbase,
        timestamp: job.timestamp,
        gas_limit: job.block_gas_limit.to::<u64>(),
        basefee: job.base_fee.to::<u64>(),
        difficulty: U256::ZERO,
        prevrandao: Some(job.prev_randao),
        ..BlockEnv::default()
    };
    block.set_blob_excess_gas_and_price(
        job.excess_blob_gas.to::<u64>(),
        cfg.blob_base_fee_update_fraction(),
    );

    // ---- transaction
    let authorization_list = if job.tx_type == 4 {
        job.authorizations
            .iter()
            .map(|a| {
                let authority = if !auth_range_checks_pass(a) {
                    RecoveredAuthority::Invalid
                } else if a.has_signer {
                    RecoveredAuthority::Valid(a.signer)
                } else {
                    // evm-rattle answers UNSUPPORTED authority-recovery here.
                    // The stub can do the recovery.
                    recover_authority(a)
                };
                Either::Right(RecoveredAuthorization::new_unchecked(
                    Authorization {
                        chain_id: a.chain_id,
                        address: a.address,
                        nonce: a.nonce.to::<u64>(),
                    },
                    authority,
                ))
            })
            .collect()
    } else {
        Vec::new()
    };
    let tx = TxEnv {
        tx_type: job.tx_type,
        caller: job.sender,
        gas_limit: job.gas_limit.to::<u64>(),
        gas_price: fee.to::<u128>(),
        kind: if job.has_to { TxKind::Call(job.to) } else { TxKind::Create },
        value: job.value,
        data: Bytes::copy_from_slice(&job.data),
        nonce: job.nonce.to::<u64>(),
        // The chain id comparison was made above, in 256 bits.
        chain_id: Some(cfg.chain_id),
        access_list: if job.tx_type >= 1 {
            AccessList(
                job.access_list
                    .iter()
                    .map(|(address, keys)| AccessListItem {
                        address: *address,
                        storage_keys: keys.clone(),
                    })
                    .collect(),
            )
        } else {
            AccessList::default()
        },
        gas_priority_fee: if typed_fee { Some(prio.to::<u128>()) } else { None },
        blob_hashes: if job.tx_type == 3 { job.blob_hashes.clone() } else { Vec::new() },
        max_fee_per_blob_gas: blob_fee.to::<u128>(),
        authorization_list,
    };

    // ---- pre-state, laid out like revme's state test runner: accounts in
    // the cache, code in the contracts map keyed by hash.
    let mut cache = CacheState::new();
    for a in &job.accounts {
        let code = Bytes::copy_from_slice(&a.code);
        let code_hash = if code.is_empty() { KECCAK_EMPTY } else { keccak256(&code) };
        if !code.is_empty() {
            let bytecode = Bytecode::new_raw_checked(code.clone())
                .unwrap_or_else(|_| Bytecode::new_legacy(code.clone()));
            cache.contracts.insert(code_hash, bytecode);
        }
        let info = AccountInfo {
            balance: a.balance,
            nonce: a.nonce.to::<u64>(),
            code_hash,
            code: None,
            ..Default::default()
        };
        let storage = a
            .storage
            .iter()
            .filter(|s| !s.value.is_zero())
            .map(|s| (U256::from_be_bytes(s.key.0), U256::from_be_bytes(s.value.0)))
            .collect();
        cache.insert_account_with_storage(a.address, info, storage);
    }
    if job.has_signature == 2 {
        // No sender. Stand-in sender (the job's zero address) that passes
        // every sender-dependent check, whatever the pre-state says about
        // that address; only revm's verdict on the transaction is used.
        cache.insert_account_with_storage(
            job.sender,
            AccountInfo {
                balance: U256::MAX,
                nonce: job.nonce.to::<u64>(),
                code_hash: KECCAK_EMPTY,
                code: None,
                ..Default::default()
            },
            Default::default(),
        );
    }
    let mut state = State::builder()
        .with_database(JobDb { number: job.number, block_hashes: job.block_hashes.clone() })
        .with_cached_prestate(cache)
        .build();

    if job.has_signature == 2 {
        let mut evm = Context::mainnet()
            .with_db(&mut state)
            .with_block(&block)
            .with_tx(&tx)
            .with_cfg(cfg)
            .build_mainnet();
        return match evm.transact(&tx) {
            Err(EVMError::Transaction(e)) => Ok(Outcome::rejected(reason_of(&e))),
            Err(e) => Err(format!("revm error: {e}")),
            Ok(_) => Ok(Outcome::unsupported("sender-recovery")),
        };
    }

    // ---- execute. Every execution starts from the same pre-state: all but
    // the last are not committed, so the state they see is the job's.
    let exec_result = {
        let mut evm = Context::mainnet()
            .with_db(&mut state)
            .with_block(&block)
            .with_tx(&tx)
            .with_cfg(cfg)
            .build_mainnet();
        for _ in 1..job.repeat {
            let _ = std::hint::black_box(evm.transact(&tx));
        }
        evm.transact_commit(&tx)
    };

    let result = match exec_result {
        Ok(r) => r,
        Err(EVMError::Transaction(e)) => return Ok(Outcome::rejected(reason_of(&e))),
        Err(e) => return Err(format!("revm error: {e}")),
    };

    let gas_used = result.tx_gas_used();
    let (status, reason, output, logs) = match result {
        ExecutionResult::Success { output, logs, .. } => {
            let data = match output {
                Output::Call(b) => b,
                Output::Create(b, _) => b,
            };
            (STATUS_SUCCESS, String::new(), data.to_vec(), logs)
        }
        ExecutionResult::Revert { output, .. } => {
            (STATUS_REVERT, "revert".to_string(), output.to_vec(), Vec::new())
        }
        ExecutionResult::Halt { reason, .. } => {
            (STATUS_HALT, format!("{reason:?}").replace(' ', ""), Vec::new(), Vec::new())
        }
    };

    // ---- post-state: everything in the cache, which holds every account of
    // the job and every account the execution loaded.
    let mut accounts = Vec::with_capacity(state.cache.accounts.len());
    for (address, cached) in state.cache.accounts.iter() {
        match &cached.account {
            None => accounts.push(OutAccount {
                address: *address,
                exists: false,
                nonce: U256::ZERO,
                balance: U256::ZERO,
                code: Vec::new(),
                storage: Vec::new(),
            }),
            Some(plain) => {
                let info = &plain.info;
                let code = if info.code_hash == KECCAK_EMPTY {
                    Vec::new()
                } else if let Some(code) = &info.code {
                    code.original_bytes().to_vec()
                } else if let Some(code) = state.cache.contracts.get(&info.code_hash) {
                    code.original_bytes().to_vec()
                } else {
                    return Err(format!("no code for hash {} of {address}", info.code_hash));
                };
                let mut storage: Vec<(B256, B256)> = plain
                    .storage
                    .iter()
                    .filter(|(_, v)| !v.is_zero())
                    .map(|(k, v)| (B256::from(*k), B256::from(*v)))
                    .collect();
                storage.sort_unstable();
                accounts.push(OutAccount {
                    address: *address,
                    exists: true,
                    nonce: U256::from(info.nonce),
                    balance: info.balance,
                    code,
                    storage,
                });
            }
        }
    }
    accounts.sort_unstable_by_key(|a| a.address);

    Ok(Outcome {
        status,
        reason,
        gas_used,
        output,
        logs: logs
            .into_iter()
            .map(|l| OutLog {
                address: l.address,
                topics: l.data.topics().to_vec(),
                data: l.data.data.to_vec(),
            })
            .collect(),
        accounts,
    })
}

// ---------------------------------------------------------------- mutation

/// The fork revm runs. Always Osaka, unless `--wrong-fork` asks for an older
/// one: a deliberately wrong interpreter for the fuzzer's self-test.
static FORK: std::sync::OnceLock<SpecId> = std::sync::OnceLock::new();

/// Corrupt the outcome in one controlled way. Returns whether anything was
/// changed (a rejected transaction has no balance or log to touch).
fn mutate(o: &mut Outcome, how: &str) -> bool {
    match how {
        // Add 1 to the balance of the first account that exists.
        "balance" => {
            for a in o.accounts.iter_mut() {
                if a.exists {
                    a.balance = a.balance.wrapping_add(U256::from(1));
                    return true;
                }
            }
            false
        }
        // Flip one bit in the first log: in its data if it has any,
        // otherwise in its address.
        "log" => match o.logs.first_mut() {
            Some(l) => {
                if let Some(b) = l.data.first_mut() {
                    *b ^= 1;
                } else {
                    l.address.0[19] ^= 1;
                }
                true
            }
            None => false,
        },
        // Turn an executed transaction into a rejected one and a rejected
        // one into an (empty) success.
        "status" => {
            if o.status <= STATUS_HALT {
                *o = Outcome::rejected("mutated");
                true
            } else if o.status == STATUS_REJECTED {
                *o = Outcome::bare(STATUS_SUCCESS, "");
                true
            } else {
                false
            }
        }
        // Add 1 to the gas used by an included transaction.
        "gas" => {
            if o.status <= STATUS_HALT {
                o.gas_used = o.gas_used.wrapping_add(1);
                true
            } else {
                false
            }
        }
        // Flip one bit of the output of an included transaction, or give it
        // one byte of output when it has none.
        "output" => {
            if o.status <= STATUS_HALT {
                match o.output.first_mut() {
                    Some(b) => *b ^= 1,
                    None => o.output.push(0x01),
                }
                true
            } else {
                false
            }
        }
        _ => false,
    }
}

// ------------------------------------------------------------------- batch

/// Serve jobs from one process, for the differential fuzzer.
///
/// Request:  u32 little-endian length, then that many bytes (one job).
/// Response: u8 kind, u32 little-endian length, then that many bytes.
///           kind 0: a result (FORMAT.md). kind 1: the stub could not run
///           the job (what a single-job run reports as exit code 1); the
///           bytes are the message.
/// The response is flushed before the next request is read, so the caller
/// always knows which job a silence or a death belongs to. End of input at a
/// request boundary ends the process with exit code 0.
///
/// Nothing is carried from one job to the next: every job gets its own
/// parsed job, state and EVM. The build has `panic = "abort"` (as revme's),
/// so a panic inside revm ends the process; the caller then reports that job
/// as an error and starts a fresh process for the following ones.
fn batch(mutation: Option<&str>) -> ! {
    let stdin = std::io::stdin();
    let mut input = stdin.lock();
    let stdout = std::io::stdout();
    let mut output = stdout.lock();
    let mut job_bytes = Vec::new();
    loop {
        let mut len = [0u8; 4];
        match input.read(&mut len[..1]) {
            Ok(0) => exit(0),
            Ok(_) => {}
            Err(e) => {
                eprintln!("reading a request failed: {e}");
                exit(1);
            }
        }
        if let Err(e) = input.read_exact(&mut len[1..]) {
            eprintln!("reading a request failed: {e}");
            exit(1);
        }
        job_bytes.clear();
        job_bytes.resize(u32::from_le_bytes(len) as usize, 0);
        if let Err(e) = input.read_exact(&mut job_bytes) {
            eprintln!("reading a job failed: {e}");
            exit(1);
        }
        let (kind, payload) = match parse_job(&job_bytes) {
            Err(why) => (0u8, encode_result(&Outcome::bare(STATUS_MALFORMED, why))),
            Ok(job) => match run(&job) {
                Ok(mut o) => {
                    if let Some(m) = mutation {
                        mutate(&mut o, m);
                    }
                    (0u8, encode_result(&o))
                }
                Err(why) => (1u8, why.into_bytes()),
            },
        };
        let mut head = [0u8; 5];
        head[0] = kind;
        head[1..].copy_from_slice(&(payload.len() as u32).to_le_bytes());
        if let Err(e) = output
            .write_all(&head)
            .and_then(|_| output.write_all(&payload))
            .and_then(|_| output.flush())
        {
            eprintln!("writing a response failed: {e}");
            exit(1);
        }
    }
}

// -------------------------------------------------------------------- main

fn check_signers(job: &Job) {
    let mut out = String::new();
    for (i, a) in job.authorizations.iter().enumerate() {
        let range = auth_range_checks_pass(a);
        let undecodable = a.nonce > U256::from(u64::MAX) || a.y_parity > U256::from(u8::MAX);
        let recovered = if range && !undecodable { recover_authority(a) } else { RecoveredAuthority::Invalid };
        let rec = match &recovered {
            RecoveredAuthority::Valid(x) => format!("{x:#x}"),
            RecoveredAuthority::Invalid => "none".to_string(),
        };
        let verdict = if a.has_signer {
            match &recovered {
                RecoveredAuthority::Valid(x) if *x == a.signer => "match",
                _ => "MISMATCH",
            }
        } else {
            "no-signer"
        };
        out.push_str(&format!(
            "tuple {i} {verdict} range_checks={} supplied={} recovered={rec}\n",
            if range { "pass" } else { "fail" },
            if a.has_signer { format!("{:#x}", a.signer) } else { "none".to_string() },
        ));
    }
    print!("{out}");
}

fn main() {
    let mut mutation: Option<String> = None;
    let mut signers = false;
    let mut batch_mode = false;
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--mutate" => match args.next() {
                Some(m) if ["balance", "log", "status", "gas", "output"].contains(&m.as_str()) => {
                    mutation = Some(m)
                }
                _ => {
                    eprintln!("--mutate takes balance, log, status, gas or output");
                    exit(1);
                }
            },
            "--check-signers" => signers = true,
            "--batch" => batch_mode = true,
            "--wrong-fork" => {
                let spec = match args.next().as_deref() {
                    Some("prague") => SpecId::PRAGUE,
                    Some("cancun") => SpecId::CANCUN,
                    Some("shanghai") => SpecId::SHANGHAI,
                    _ => {
                        eprintln!("--wrong-fork takes prague, cancun or shanghai");
                        exit(1);
                    }
                };
                let _ = FORK.set(spec);
            }
            "--help" | "-h" => {
                println!(
                    "usage: revm-job [--mutate balance|log|status|gas|output] [--check-signers] < job > result\n       revm-job --batch [--mutate ...]   (length-prefixed jobs in, framed results out)\n       --wrong-fork prague|cancun|shanghai   a deliberately wrong interpreter (fuzzer self-test)"
                );
                exit(0);
            }
            other => {
                eprintln!("unknown argument {other}");
                exit(1);
            }
        }
    }

    if batch_mode {
        batch(mutation.as_deref());
    }

    let mut input = Vec::new();
    if let Err(e) = std::io::stdin().lock().read_to_end(&mut input) {
        eprintln!("reading the job failed: {e}");
        exit(1);
    }

    let outcome = match parse_job(&input) {
        Err(why) => Outcome::bare(STATUS_MALFORMED, why),
        Ok(job) => {
            if signers {
                check_signers(&job);
                exit(0);
            }
            match run(&job) {
                Ok(o) => o,
                Err(why) => {
                    eprintln!("{why}");
                    exit(1);
                }
            }
        }
    };
    let mut outcome = outcome;
    if let Some(m) = &mutation {
        mutate(&mut outcome, m);
    }

    let bytes = encode_result(&outcome);
    let mut stdout = std::io::stdout().lock();
    if let Err(e) = stdout.write_all(&bytes).and_then(|_| stdout.flush()) {
        eprintln!("writing the result failed: {e}");
        exit(1);
    }
    exit(exit_code(outcome.status));
}
