//! revm-bench: times the execution of one evm-rattle job with revm (Osaka).
//!
//! Usage: revm-bench JOB --iters N --runs R [--warmup W] [--warmup-iters M]
//!
//! The job (docs/FORMAT.md, version 1) is parsed and the pre-state, block and
//! transaction are built once. The transaction is executed once, untimed, to
//! obtain status / gas used / output. Then M untimed executions (default 0), W
//! untimed warm-up runs (default 0) and R timed runs follow; a run is N executions of the whole transaction (validation,
//! intrinsic gas, execution, refunds, building the state diff), each from the
//! same pre-state. Only the N executions are inside the timed region
//! (`std::time::Instant`, CLOCK_MONOTONIC).
//!
//! Every execution starts from the same pre-state because nothing is ever
//! committed: `transact` returns the result and the state diff, the driver
//! drops both. No per-iteration preparation is needed, so a run is timed as
//! one region around the N executions.
//!
//! The job's `repeat` field is ignored (the iteration count is --iters).
//!
//! Output: one JSON object on stdout,
//!   {"engine":"revm","status":S,"gas_used":G,"output":"<hex>","logs_hash":"<hex>",
//!    "iters":N,"warmup":W,"runs_ns":[...R values...]}
//! status: 0 success, 1 revert, 2 halt, 3 rejected (then no timing is done).
//! logs_hash: keccak256 of the log list encoded as in FORMAT.md's result
//! (u32 count, then per log: address, u32 topic count, topics, u32 length, data).
//!
//! Diagnostics, never used for timing (bench/workloads/make_workloads.py uses
//! them to build the pre-state of the snailtracer variant):
//!   --lift-tx-gas-cap   disable the EIP-7825 transaction gas cap, as
//!                       `revme bench snailtracer` does (not a valid Osaka rule)
//!   --dump-storage      add "post_storage": {"<slot hex>": "<value hex>", ...},
//!                       the storage slots of the recipient that the untimed
//!                       execution touched, with their values after it
//!
//! The job parser and the mapping of a job onto revm's API follow
//! bench/revm-job/src/main.rs (the conformance stub), restricted to what a
//! benchmark job is: transaction types 0, 1, 2 with has_signature 0.
//! Exit code 2: the job is outside that subset. Exit code 1: any other error.

use revm::{
    bytecode::Bytecode,
    context::{block::BlockEnv, cfg::CfgEnv, tx::TxEnv},
    context_interface::{
        result::{EVMError, ExecutionResult, Output},
        transaction::{AccessList, AccessListItem},
    },
    database::{CacheState, State},
    primitives::{hardfork::SpecId, keccak256, Address, Bytes, TxKind, B256, KECCAK_EMPTY, U256},
    state::AccountInfo,
    Context, Database, ExecuteEvm, MainBuilder, MainContext,
};
use std::{collections::HashSet, convert::Infallible, hint::black_box, process::exit, time::Instant};

// ------------------------------------------------------------------ format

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

struct Job {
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
    data: Vec<u8>,
    access_list: Vec<(Address, Vec<B256>)>,
    n_blob_hashes: usize,
    n_authorizations: usize,
    has_signature: u8,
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
    let _max_fee_per_blob_gas = r.u256("max_fee_per_blob_gas")?;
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
    let n_blob_hashes = r.count(32, "blob_hashes")?;
    for _ in 0..n_blob_hashes {
        r.b256("blob hash")?;
    }
    let n_authorizations = r.count(32 + 20 + 32 * 4 + 1 + 20, "authorizations")?;
    for _ in 0..n_authorizations {
        r.take(32 + 20 + 32 * 4, "authorization")?;
        r.flag("has_signer")?;
        r.address("signer")?;
    }
    let has_signature = r.u8("has_signature")?;
    if has_signature > 2 {
        return Err(format!("has_signature is {has_signature}, not 0, 1 or 2"));
    }
    let _sig_v = r.u256("sig_v")?;
    let _sig_r = r.u256("sig_r")?;
    let _sig_s = r.u256("sig_s")?;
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
        data: data_field,
        access_list,
        n_blob_hashes,
        n_authorizations,
        has_signature,
        tx_chain_id,
        accounts,
    })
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

/// What one execution answered.
#[derive(PartialEq, Eq)]
struct Answer {
    status: u8,
    gas_used: u64,
    output: Vec<u8>,
    logs_hash: B256,
}

fn answer_of(result: ExecutionResult) -> Answer {
    let gas_used = result.tx_gas_used();
    let (status, output, logs) = match result {
        ExecutionResult::Success { output, logs, .. } => {
            let data = match output {
                Output::Call(b) => b,
                Output::Create(b, _) => b,
            };
            (0u8, data.to_vec(), logs)
        }
        ExecutionResult::Revert { output, .. } => (1u8, output.to_vec(), Vec::new()),
        ExecutionResult::Halt { .. } => (2u8, Vec::new(), Vec::new()),
    };
    // The log list as FORMAT.md's result encodes it.
    let mut enc = Vec::new();
    enc.extend_from_slice(&(logs.len() as u32).to_le_bytes());
    for l in &logs {
        enc.extend_from_slice(l.address.as_slice());
        let topics = l.data.topics();
        enc.extend_from_slice(&(topics.len() as u32).to_le_bytes());
        for t in topics {
            enc.extend_from_slice(t.as_slice());
        }
        enc.extend_from_slice(&(l.data.data.len() as u32).to_le_bytes());
        enc.extend_from_slice(&l.data.data);
    }
    Answer { status, gas_used, output, logs_hash: keccak256(&enc) }
}

fn hex(b: &[u8]) -> String {
    const D: &[u8; 16] = b"0123456789abcdef";
    let mut s = String::with_capacity(b.len() * 2);
    for &x in b {
        s.push(D[(x >> 4) as usize] as char);
        s.push(D[(x & 15) as usize] as char);
    }
    s
}

fn print_report(a: &Answer, iters: u64, warmup: u64, runs_ns: &[u128], extra: &str) {
    let runs: Vec<String> = runs_ns.iter().map(|v| v.to_string()).collect();
    println!(
        "{{\"engine\":\"revm\",\"status\":{},\"gas_used\":{},\"output\":\"{}\",\"logs_hash\":\"{}\",\"iters\":{},\"warmup\":{},\"runs_ns\":[{}]{}}}",
        a.status,
        a.gas_used,
        hex(&a.output),
        hex(a.logs_hash.as_slice()),
        iters,
        warmup,
        runs.join(","),
        extra
    );
}

fn unsupported(why: &str) -> ! {
    eprintln!("revm-bench: job outside the benchmark subset: {why}");
    exit(2);
}

fn fail(why: &str) -> ! {
    eprintln!("revm-bench: {why}");
    exit(1);
}

fn run(job: &Job, iters: u64, runs: u64, warmup: u64, warmup_iters: u64, lift_cap: bool, dump: bool) {
    let u64_max = U256::from(u64::MAX);
    let u128_max = U256::from(u128::MAX);
    if job.tx_type > 2 {
        unsupported("transaction type 3 or 4");
    }
    if job.has_signature != 0 {
        unsupported("has_signature is not 0");
    }
    if job.n_blob_hashes != 0 || job.n_authorizations != 0 {
        unsupported("blob hashes or authorizations");
    }
    if job.nonce >= u64_max
        || job.gas_limit > u64_max
        || job.chain_id > u64_max
        || job.block_gas_limit > u64_max
        || job.base_fee > u64_max
        || job.excess_blob_gas > u64_max
    {
        unsupported("a value beyond revm's integer widths");
    }
    let typed_fee = job.tx_type >= 2;
    let fee = if typed_fee { job.max_fee_per_gas } else { job.gas_price };
    let prio = if typed_fee { job.max_priority_fee_per_gas } else { U256::ZERO };
    if fee > u128_max || prio > u128_max {
        unsupported("a fee beyond revm's integer widths");
    }
    // The typed transaction's own chain id is compared here, in 256 bits
    // (FORMAT.md, tx_chain_id); revm then gets the block's.
    let chain_id_ok = job.tx_type == 0 || job.tx_chain_id == job.chain_id;

    // ---- configuration: Osaka
    let mut cfg = CfgEnv::default();
    cfg.chain_id = job.chain_id.to::<u64>();
    cfg.set_spec_and_mainnet_gas_params(SpecId::OSAKA);
    cfg.set_max_blobs_per_tx(6);
    if lift_cap {
        cfg.tx_gas_limit_cap = Some(u64::MAX);
    }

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
    let tx = TxEnv {
        tx_type: job.tx_type,
        caller: job.sender,
        gas_limit: job.gas_limit.to::<u64>(),
        gas_price: fee.to::<u128>(),
        kind: if job.has_to { TxKind::Call(job.to) } else { TxKind::Create },
        value: job.value,
        data: Bytes::copy_from_slice(&job.data),
        nonce: job.nonce.to::<u64>(),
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
        blob_hashes: Vec::new(),
        max_fee_per_blob_gas: 0,
        authorization_list: Vec::new(),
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
    let mut state = State::builder()
        .with_database(JobDb { number: job.number, block_hashes: job.block_hashes.clone() })
        .with_cached_prestate(cache)
        .build();

    let mut evm = Context::mainnet()
        .with_db(&mut state)
        .with_block(&block)
        .with_tx(&tx)
        .with_cfg(cfg)
        .build_mainnet();

    // ---- the untimed execution that provides the answer
    let rejected = Answer { status: 3, gas_used: 0, output: Vec::new(), logs_hash: keccak256([0u8; 4]) };
    if !chain_id_ok {
        eprintln!("revm-bench: transaction rejected: wrong-chain-id");
        print_report(&rejected, iters, warmup, &[], "");
        return;
    }
    let mut extra = String::new();
    let answer = match evm.transact(&tx) {
        Ok(r) => {
            if dump {
                let mut slots: Vec<(U256, U256)> = r
                    .state
                    .get(&job.to)
                    .map(|a| a.storage.iter().map(|(k, v)| (*k, v.present_value)).collect())
                    .unwrap_or_default();
                slots.sort_unstable();
                let items: Vec<String> = slots
                    .iter()
                    .map(|(k, v)| {
                        format!(
                            "\"{}\":\"{}\"",
                            hex(&k.to_be_bytes::<32>()),
                            hex(&v.to_be_bytes::<32>())
                        )
                    })
                    .collect();
                extra = format!(",\"post_storage\":{{{}}}", items.join(","));
            }
            answer_of(r.result)
        }
        Err(EVMError::Transaction(e)) => {
            eprintln!("revm-bench: transaction rejected: {e:?}");
            print_report(&rejected, iters, warmup, &[], "");
            return;
        }
        Err(e) => fail(&format!("revm error: {e}")),
    };

    // ---- warm-up executions
    for _ in 0..warmup_iters {
        match evm.transact(black_box(&tx)) {
            Ok(r) if r.result.tx_gas_used() == answer.gas_used => {}
            _ => fail("a warm-up execution differs from the first one"),
        }
    }

    // ---- warm-up and timed runs
    let mut runs_ns: Vec<u128> = Vec::with_capacity(runs as usize);
    for run_index in 0..(warmup + runs) {
        let mut gas_sum: u64 = 0;
        let mut errors: u64 = 0;
        let start = Instant::now();
        for _ in 0..iters {
            match evm.transact(black_box(&tx)) {
                Ok(r) => {
                    gas_sum = gas_sum.wrapping_add(r.result.tx_gas_used());
                    black_box(&r);
                }
                Err(_) => errors += 1,
            }
        }
        let elapsed = start.elapsed().as_nanos();
        // Every execution must have been the same transaction from the same
        // pre-state: same gas as the untimed one.
        if errors != 0 || gas_sum != answer.gas_used.wrapping_mul(iters) {
            fail(&format!(
                "run {run_index}: executions differ from the first one (errors {errors}, gas sum {gas_sum}, expected {} x {iters})",
                answer.gas_used
            ));
        }
        if run_index >= warmup {
            runs_ns.push(elapsed);
        }
    }

    // ---- one more untimed execution: the answer must not have drifted
    match evm.transact(&tx) {
        Ok(r) => {
            if answer_of(r.result) != answer {
                fail("the last execution answered differently from the first one");
            }
        }
        Err(e) => fail(&format!("revm error after the runs: {e}")),
    }

    print_report(&answer, iters, warmup, &runs_ns, &extra);
}

fn main() {
    let mut path: Option<String> = None;
    let mut iters: u64 = 1;
    let mut runs: u64 = 0;
    let mut warmup: u64 = 0;
    let mut warmup_iters: u64 = 0;
    let mut lift_cap = false;
    let mut dump = false;
    let mut args = std::env::args().skip(1);
    let number = |v: Option<String>, name: &str| -> u64 {
        match v.and_then(|s| s.parse::<u64>().ok()) {
            Some(n) => n,
            None => fail(&format!("{name} takes a non-negative integer")),
        }
    };
    while let Some(a) = args.next() {
        match a.as_str() {
            "--iters" => iters = number(args.next(), "--iters"),
            "--runs" => runs = number(args.next(), "--runs"),
            "--warmup" => warmup = number(args.next(), "--warmup"),
            "--warmup-iters" => warmup_iters = number(args.next(), "--warmup-iters"),
            "--lift-tx-gas-cap" => lift_cap = true,
            "--dump-storage" => dump = true,
            "--help" | "-h" => {
                println!("usage: revm-bench JOB --iters N --runs R [--warmup W] [--warmup-iters M]");
                exit(0);
            }
            other if other.starts_with("--") => fail(&format!("unknown argument {other}")),
            other => {
                if path.is_some() {
                    fail("more than one job file");
                }
                path = Some(other.to_string());
            }
        }
    }
    let path = match path {
        Some(p) => p,
        None => fail("usage: revm-bench JOB --iters N --runs R [--warmup W] [--warmup-iters M]"),
    };
    if iters == 0 {
        fail("--iters must be at least 1");
    }
    let input = match std::fs::read(&path) {
        Ok(b) => b,
        Err(e) => fail(&format!("reading {path} failed: {e}")),
    };
    let job = match parse_job(&input) {
        Ok(j) => j,
        Err(why) => fail(&format!("malformed job: {why}")),
    };
    run(&job, iters, runs, warmup, warmup_iters, lift_cap, dump);
}
