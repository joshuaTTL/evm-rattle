// evmone-bench: times the execution of one evm-rattle job with evmone (Osaka).
//
// Usage: evmone-bench JOB --iters N --runs R [--warmup W] [--warmup-iters M]
//                     [--vm baseline|advanced]
//
// The job (docs/FORMAT.md, version 1) is parsed and the pre-state, block and
// transaction are built once. The WHOLE transaction is executed with evmone's own
// state-transition library (test/state in the evmone checkout, the code behind
// evmone-statetest): state::validate_transaction() followed by state::transition(),
// revision EVMC_OSAKA. That covers intrinsic gas, the EIP-7623 calldata floor,
// warm-up of sender/recipient/coinbase/access list, the top-level call, refunds, fee
// payment and building the state diff. gas_used is the receipt's.
//
// The transaction is executed once, untimed, to obtain status / gas used / output /
// logs. Then M untimed executions (default 0), W untimed warm-up runs (default 0) and R
// timed runs follow; a run is N executions, each from
// the same pre-state. Only the N executions (validate_transaction + transition, and
// dropping the receipt) are inside the timed region (std::chrono::steady_clock).
//
// Every execution starts from the same pre-state because state::transition() takes
// the pre-state as a read-only StateView and returns the changes as a diff, which the
// driver drops. No per-iteration preparation is needed, so a run is timed as one
// region around the N executions.
//
// The receipt has no return data. For the untimed execution only, the VM is wrapped
// in a pass-through evmc_vm that copies the output of the depth-0 frame. The timed
// executions use the evmone VM directly.
//
// --vm advanced sets evmone's EVMC option "advanced" (the advanced interpreter);
// baseline (the default) sets nothing.
//
// The job's `repeat` field is ignored (the iteration count is --iters).
//
// Diagnostics, never used for timing:
//   --evmc-option NAME[=VALUE]   set an EVMC option on the evmone VM, e.g. `trace`
//                                (EIP-3155 instruction trace on stderr) or `histogram`.
//                                bench/workloads/make_workloads.py uses `trace` to
//                                reconstruct the snailtracer scene.
//
// Output: one JSON object on stdout,
//   {"engine":"evmone-baseline"|"evmone-advanced","status":S,"gas_used":G,
//    "output":"<hex>","logs_hash":"<hex>","iters":N,"warmup":W,"runs_ns":[...]}
// status: 0 success, 1 revert, 2 halt, 3 rejected (then no timing is done).
// logs_hash: keccak256 of the log list encoded as in FORMAT.md's result.
//
// Benchmark jobs are transaction types 0, 1, 2 with has_signature 0. Exit code 2: the
// job is outside that subset. Exit code 1: any other error.

#include <evmc/evmc.hpp>
#include <evmone/evmone.h>
#include <intx/intx.hpp>
#include <test/state/hash_utils.hpp>
#include <test/state/state.hpp>
#include <test/state/state_view.hpp>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iterator>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <variant>
#include <vector>

using evmc::address;
using evmc::bytes;
using evmc::bytes32;
using evmc::bytes_view;
using intx::uint256;
namespace state = evmone::state;

namespace
{
[[noreturn]] void fail(const std::string& why)
{
    std::fprintf(stderr, "evmone-bench: %s\n", why.c_str());
    std::exit(1);
}

[[noreturn]] void unsupported(const std::string& why)
{
    std::fprintf(stderr, "evmone-bench: job outside the benchmark subset: %s\n", why.c_str());
    std::exit(2);
}

// ------------------------------------------------------------------ format

struct JobAccount
{
    uint64_t nonce = 0;
    uint256 balance;
    bytes code;
    bytes32 code_hash;
    std::unordered_map<bytes32, bytes32> storage;
};

struct Job
{
    uint256 chain_id;
    address coinbase;
    uint256 number;
    uint256 timestamp;
    uint256 block_gas_limit;
    uint256 base_fee;
    bytes32 prev_randao;
    uint256 excess_blob_gas;
    std::vector<bytes32> block_hashes;
    uint8_t tx_type = 0;
    address sender;
    bool has_to = false;
    address to;
    uint256 nonce;
    uint256 gas_limit;
    uint256 value;
    uint256 gas_price;
    uint256 max_fee_per_gas;
    uint256 max_priority_fee_per_gas;
    bytes data;
    state::AccessList access_list;
    size_t n_blob_hashes = 0;
    size_t n_authorizations = 0;
    uint8_t has_signature = 0;
    uint256 tx_chain_id;
    std::unordered_map<address, JobAccount> accounts;
};

class Reader
{
    const uint8_t* m_data;
    size_t m_size;
    size_t m_pos = 0;

public:
    Reader(const uint8_t* data, size_t size) : m_data{data}, m_size{size} {}

    [[nodiscard]] size_t remaining() const { return m_size - m_pos; }

    const uint8_t* take(size_t n, const char* what)
    {
        if (n > remaining())
            fail(std::string{"malformed job: ends early in "} + what);
        const auto* p = m_data + m_pos;
        m_pos += n;
        return p;
    }
    uint8_t u8(const char* what) { return *take(1, what); }
    bool flag(const char* what)
    {
        const auto v = u8(what);
        if (v > 1)
            fail(std::string{"malformed job: "} + what + " is not 0 or 1");
        return v == 1;
    }
    uint32_t u32(const char* what)
    {
        const auto* p = take(4, what);
        return uint32_t{p[0]} | (uint32_t{p[1]} << 8) | (uint32_t{p[2]} << 16) |
               (uint32_t{p[3]} << 24);
    }
    uint256 u256(const char* what) { return intx::be::unsafe::load<uint256>(take(32, what)); }
    bytes32 b256(const char* what)
    {
        bytes32 h;
        std::memcpy(h.bytes, take(32, what), 32);
        return h;
    }
    address addr(const char* what)
    {
        address a;
        std::memcpy(a.bytes, take(20, what), 20);
        return a;
    }
    bytes blob(const char* what)
    {
        const auto n = u32(what);
        const auto* p = take(n, what);
        return bytes{p, n};
    }
    size_t count(size_t min_item, const char* what)
    {
        const size_t n = u32(what);
        if (n * min_item > remaining())
            fail(std::string{"malformed job: count of "} + what + " does not fit");
        return n;
    }
};

Job parse_job(const std::vector<uint8_t>& input)
{
    Reader r{input.data(), input.size()};
    Job j;
    if (std::memcmp(r.take(4, "magic"), "EVMJ", 4) != 0)
        fail("malformed job: wrong magic");
    if (r.u32("version") != 1)
        fail("malformed job: wrong version");
    if (r.u32("repeat") == 0)
        fail("malformed job: repeat is 0");
    j.chain_id = r.u256("chain_id");
    j.coinbase = r.addr("coinbase");
    j.number = r.u256("number");
    j.timestamp = r.u256("timestamp");
    j.block_gas_limit = r.u256("block_gas_limit");
    j.base_fee = r.u256("base_fee");
    j.prev_randao = r.b256("prev_randao");
    j.excess_blob_gas = r.u256("excess_blob_gas");
    auto n = r.count(32, "block_hashes");
    if (n > 256)
        fail("malformed job: more than 256 block hashes");
    for (size_t i = 0; i < n; ++i)
        j.block_hashes.push_back(r.b256("block hash"));
    j.tx_type = r.u8("tx_type");
    if (j.tx_type > 4)
        fail("malformed job: tx_type");
    j.sender = r.addr("sender");
    j.has_to = r.flag("has_to");
    j.to = r.addr("to");
    j.nonce = r.u256("nonce");
    j.gas_limit = r.u256("gas_limit");
    j.value = r.u256("value");
    j.gas_price = r.u256("gas_price");
    j.max_fee_per_gas = r.u256("max_fee_per_gas");
    j.max_priority_fee_per_gas = r.u256("max_priority_fee_per_gas");
    (void)r.u256("max_fee_per_blob_gas");
    j.data = r.blob("data");
    n = r.count(24, "access_list");
    for (size_t i = 0; i < n; ++i)
    {
        const auto a = r.addr("access address");
        const auto nk = r.count(32, "access keys");
        std::vector<bytes32> keys;
        for (size_t k = 0; k < nk; ++k)
            keys.push_back(r.b256("access key"));
        j.access_list.emplace_back(a, std::move(keys));
    }
    j.n_blob_hashes = r.count(32, "blob_hashes");
    for (size_t i = 0; i < j.n_blob_hashes; ++i)
        (void)r.b256("blob hash");
    j.n_authorizations = r.count(32 + 20 + 32 * 4 + 1 + 20, "authorizations");
    for (size_t i = 0; i < j.n_authorizations; ++i)
    {
        (void)r.take(32 + 20 + 32 * 4, "authorization");
        (void)r.flag("has_signer");
        (void)r.addr("signer");
    }
    j.has_signature = r.u8("has_signature");
    if (j.has_signature > 2)
        fail("malformed job: has_signature");
    (void)r.u256("sig_v");
    (void)r.u256("sig_r");
    (void)r.u256("sig_s");
    j.tx_chain_id = r.u256("tx_chain_id");
    n = r.count(20 + 32 + 32 + 4 + 4, "accounts");
    for (size_t i = 0; i < n; ++i)
    {
        const auto a = r.addr("account address");
        JobAccount acc;
        const auto nonce = r.u256("account nonce");
        if (nonce > uint256{UINT64_MAX})
            fail("malformed job: account nonce is 2^64 or more");
        acc.nonce = static_cast<uint64_t>(nonce);
        acc.balance = r.u256("account balance");
        acc.code = r.blob("account code");
        acc.code_hash =
            acc.code.empty() ? state::Account::EMPTY_CODE_HASH : evmone::keccak256(acc.code);
        const auto ns = r.count(64, "storage");
        for (size_t s = 0; s < ns; ++s)
        {
            const auto key = r.b256("storage key");
            const auto value = r.b256("storage value");
            if (!acc.storage.emplace(key, value).second)
                fail("malformed job: a storage key is listed twice");
        }
        // FORMAT.md: storage lists only non-zero values. Drop zero ones if present.
        std::erase_if(acc.storage, [](const auto& kv) { return kv.second == bytes32{}; });
        if (!j.accounts.emplace(a, std::move(acc)).second)
            fail("malformed job: an account is listed twice");
    }
    if (r.remaining() != 0)
        fail("malformed job: trailing bytes");
    return j;
}

// ------------------------------------------------------------- state views

/// The job's pre-state as evmone's read-only StateView.
class JobState final : public state::StateView
{
    const std::unordered_map<address, JobAccount>& m_accounts;

public:
    explicit JobState(const std::unordered_map<address, JobAccount>& accounts)
      : m_accounts{accounts}
    {}

    std::optional<Account> get_account(const address& addr) const noexcept override
    {
        const auto it = m_accounts.find(addr);
        if (it == m_accounts.end())
            return std::nullopt;
        const auto& a = it->second;
        return Account{a.nonce, a.balance, a.code_hash, !a.storage.empty()};
    }

    bytes get_account_code(const address& addr) const noexcept override
    {
        const auto it = m_accounts.find(addr);
        return it == m_accounts.end() ? bytes{} : it->second.code;
    }

    bytes32 get_storage(const address& addr, const bytes32& key) const noexcept override
    {
        const auto it = m_accounts.find(addr);
        if (it == m_accounts.end())
            return {};
        const auto sit = it->second.storage.find(key);
        return sit == it->second.storage.end() ? bytes32{} : sit->second;
    }
};

/// FORMAT.md: with n entries, entry i is the hash of block `number - n + i`; any other
/// block has hash zero.
class JobBlockHashes final : public state::BlockHashes
{
    int64_t m_number;
    const std::vector<bytes32>& m_hashes;

public:
    JobBlockHashes(int64_t number, const std::vector<bytes32>& hashes)
      : m_number{number}, m_hashes{hashes}
    {}

    bytes32 get_block_hash(int64_t block_number) const noexcept override
    {
        const auto n = static_cast<int64_t>(m_hashes.size());
        if (block_number < m_number && block_number >= m_number - n)
            return m_hashes[static_cast<size_t>(block_number - (m_number - n))];
        return {};
    }
};

// ---------------------------------------------------- output-capturing VM

/// A pass-through evmc_vm that copies the output of the depth-0 frame.
/// Used for the untimed execution only.
struct CaptureVM
{
    evmc_vm base;
    evmc_vm* inner;
    bytes output;
};

void capture_destroy(evmc_vm* vm) noexcept
{
    delete reinterpret_cast<CaptureVM*>(vm);  // The inner VM is owned elsewhere.
}

evmc_result capture_execute(evmc_vm* vm, const evmc_host_interface* host,
    evmc_host_context* context, evmc_revision rev, const evmc_message* msg, const uint8_t* code,
    size_t code_size) noexcept
{
    auto& self = *reinterpret_cast<CaptureVM*>(vm);
    const auto depth = msg->depth;
    const auto result = self.inner->execute(self.inner, host, context, rev, msg, code, code_size);
    if (depth == 0)
        self.output.assign(result.output_data, result.output_size);
    return result;
}

// ------------------------------------------------------------------ answer

struct Answer
{
    int status = 3;
    int64_t gas_used = 0;
    bytes output;
    bytes32 logs_hash;

    bool operator==(const Answer&) const = default;
};

void put_u32(bytes& out, size_t v)
{
    for (int i = 0; i < 4; ++i)
        out.push_back(static_cast<uint8_t>(v >> (8 * i)));
}

bytes32 hash_logs(const std::vector<state::Log>& logs)
{
    bytes enc;
    put_u32(enc, logs.size());
    for (const auto& l : logs)
    {
        enc.append(l.addr.bytes, 20);
        put_u32(enc, l.topics.size());
        for (const auto& t : l.topics)
            enc.append(t.bytes, 32);
        put_u32(enc, l.data.size());
        enc.append(l.data);
    }
    return evmone::keccak256(enc);
}

int status_of(evmc_status_code s)
{
    return s == EVMC_SUCCESS ? 0 : s == EVMC_REVERT ? 1 : 2;
}

std::string to_hex(bytes_view b)
{
    static const char digits[] = "0123456789abcdef";
    std::string s;
    s.reserve(b.size() * 2);
    for (const auto x : b)
    {
        s.push_back(digits[x >> 4]);
        s.push_back(digits[x & 15]);
    }
    return s;
}

void print_report(const char* engine, const Answer& a, uint64_t iters, uint64_t warmup,
    const std::vector<int64_t>& runs_ns)
{
    std::string runs;
    for (size_t i = 0; i < runs_ns.size(); ++i)
    {
        if (i != 0)
            runs += ',';
        runs += std::to_string(runs_ns[i]);
    }
    std::printf(
        "{\"engine\":\"%s\",\"status\":%d,\"gas_used\":%lld,\"output\":\"%s\",\"logs_hash\":\"%s\","
        "\"iters\":%llu,\"warmup\":%llu,\"runs_ns\":[%s]}\n",
        engine, a.status, static_cast<long long>(a.gas_used), to_hex(a.output).c_str(),
        to_hex(bytes_view{a.logs_hash.bytes, 32}).c_str(), static_cast<unsigned long long>(iters),
        static_cast<unsigned long long>(warmup), runs.c_str());
}

uint64_t parse_number(const char* s, const char* name)
{
    char* end = nullptr;
    const auto v = std::strtoull(s, &end, 10);
    if (end == s || *end != '\0')
        fail(std::string{name} + " takes a non-negative integer");
    return v;
}
}  // namespace

int main(int argc, char** argv)
{
    const char* usage =
        "usage: evmone-bench JOB --iters N --runs R [--warmup W] [--warmup-iters M]"
        " [--vm baseline|advanced]"
        " [--evmc-option NAME[=VALUE]]";
    std::string path;
    uint64_t iters = 1;
    uint64_t runs = 0;
    uint64_t warmup = 0;
    uint64_t warmup_iters = 0;
    std::string vm_kind = "baseline";
    std::vector<std::string> evmc_options;
    for (int i = 1; i < argc; ++i)
    {
        const std::string_view a{argv[i]};
        const auto next = [&]() -> const char* {
            if (i + 1 >= argc)
                fail(std::string{a} + " takes a value");
            return argv[++i];
        };
        if (a == "--iters")
            iters = parse_number(next(), "--iters");
        else if (a == "--runs")
            runs = parse_number(next(), "--runs");
        else if (a == "--warmup")
            warmup = parse_number(next(), "--warmup");
        else if (a == "--warmup-iters")
            warmup_iters = parse_number(next(), "--warmup-iters");
        else if (a == "--vm")
            vm_kind = next();
        else if (a == "--evmc-option")
            evmc_options.emplace_back(next());
        else if (a == "--help" || a == "-h")
        {
            std::puts(usage);
            return 0;
        }
        else if (a.starts_with("--"))
            fail("unknown argument " + std::string{a});
        else if (!path.empty())
            fail("more than one job file");
        else
            path = a;
    }
    if (path.empty())
        fail(usage);
    if (iters == 0)
        fail("--iters must be at least 1");
    if (vm_kind != "baseline" && vm_kind != "advanced")
        fail("--vm takes baseline or advanced");
    const auto* engine = vm_kind == "advanced" ? "evmone-advanced" : "evmone-baseline";

    std::ifstream file{path, std::ios::binary};
    if (!file)
        fail("reading " + path + " failed");
    const std::vector<uint8_t> input{
        std::istreambuf_iterator<char>{file}, std::istreambuf_iterator<char>{}};
    const auto job = parse_job(input);

    // ---- the benchmark subset, and evmone's integer widths
    if (job.tx_type > 2)
        unsupported("transaction type 3 or 4");
    if (job.has_signature != 0)
        unsupported("has_signature is not 0");
    if (job.n_blob_hashes != 0 || job.n_authorizations != 0)
        unsupported("blob hashes or authorizations");
    const uint256 i64_max{static_cast<uint64_t>(INT64_MAX)};
    const uint256 u64_max{UINT64_MAX};
    if (job.number > i64_max || job.timestamp > i64_max || job.block_gas_limit > i64_max ||
        job.gas_limit > i64_max || job.base_fee > u64_max || job.chain_id > u64_max ||
        job.excess_blob_gas > u64_max || job.nonce > u64_max)
        unsupported("a value beyond evmone's integer widths");

    // ---- block (Osaka; blob schedule of FORMAT.md: target 6, max 9, fraction 5007716)
    const auto rev = EVMC_OSAKA;
    const state::BlobParams blob_params{6, 9, 5007716};
    state::BlockInfo block;
    block.number = static_cast<int64_t>(job.number);
    block.timestamp = static_cast<int64_t>(job.timestamp);
    block.gas_limit = static_cast<int64_t>(job.block_gas_limit);
    block.coinbase = job.coinbase;
    block.difficulty = 0;
    block.prev_randao = job.prev_randao;
    block.base_fee = static_cast<uint64_t>(job.base_fee);
    block.chain_id = static_cast<uint64_t>(job.chain_id);
    block.blob_gas_used = 0;
    block.excess_blob_gas = static_cast<uint64_t>(job.excess_blob_gas);
    block.blob_base_fee = state::compute_blob_gas_price(blob_params, *block.excess_blob_gas);

    // ---- transaction
    state::Transaction tx;
    tx.type = static_cast<state::Transaction::Type>(job.tx_type);
    tx.data = job.data;
    tx.gas_limit = static_cast<int64_t>(job.gas_limit);
    if (job.tx_type >= 2)
    {
        tx.max_gas_price = job.max_fee_per_gas;
        tx.max_priority_gas_price = job.max_priority_fee_per_gas;
    }
    else
    {
        // Legacy and access-list transactions: both prices are the gas price.
        tx.max_gas_price = job.gas_price;
        tx.max_priority_gas_price = job.gas_price;
    }
    tx.sender = job.sender;
    if (job.has_to)
        tx.to = job.to;
    tx.value = job.value;
    if (job.tx_type >= 1)
        tx.access_list = job.access_list;
    tx.nonce = static_cast<uint64_t>(job.nonce);
    // Typed transactions carry their own chain id, compared with the block's by
    // validate_transaction(). A legacy job transaction has none: v = 27 makes
    // chain_id_protected() false, so the check is skipped (FORMAT.md: unused).
    if (job.tx_type == 0)
    {
        tx.chain_id = 0;
        tx.v = 27;
    }
    else
    {
        if (job.tx_chain_id > u64_max)
            unsupported("tx_chain_id beyond 64 bits");
        tx.chain_id = static_cast<uint64_t>(job.tx_chain_id);
        tx.v = 0;
    }

    const JobState pre_state{job.accounts};
    const JobBlockHashes block_hashes{block.number, job.block_hashes};
    const auto block_gas_left = block.gas_limit;
    const auto blob_gas_left = static_cast<int64_t>(state::max_blob_gas_per_block(blob_params));

    evmc::VM vm{evmc_create_evmone()};
    if (vm_kind == "advanced")
    {
        if (vm.set_option("advanced", "") != EVMC_SET_OPTION_SUCCESS)
            fail("evmone refused the option \"advanced\"");
    }

    for (const auto& option : evmc_options)
    {
        const auto eq = option.find('=');
        const auto name = option.substr(0, eq);
        const auto value = eq == std::string::npos ? std::string{} : option.substr(eq + 1);
        if (vm.set_option(name.c_str(), value.c_str()) != EVMC_SET_OPTION_SUCCESS)
            fail("evmone refused the option \"" + option + "\"");
    }

    // ---- the untimed execution that provides the answer
    const auto execute_once = [&]() -> Answer {
        auto* capture = new CaptureVM{
            {EVMC_ABI_VERSION, "capture", "0", capture_destroy, capture_execute, nullptr},
            vm.get_raw_pointer(), {}};
        evmc::VM capture_vm{&capture->base};
        const auto props = state::validate_transaction(
            pre_state, block, tx, rev, block_gas_left, block_gas_left, blob_gas_left);
        if (std::holds_alternative<std::error_code>(props))
        {
            std::fprintf(stderr, "evmone-bench: transaction rejected: %s\n",
                std::get<std::error_code>(props).message().c_str());
            return Answer{3, 0, {}, hash_logs({})};
        }
        const auto receipt = state::transition(pre_state, block, block_hashes, tx, rev,
            capture_vm, std::get<state::TransactionProperties>(props));
        Answer a;
        a.status = status_of(receipt.status);
        a.gas_used = receipt.gas_used;
        // FORMAT.md: output is empty after an exceptional halt; logs only on success.
        if (a.status != 2)
            a.output = capture->output;
        a.logs_hash = a.status == 0 ? hash_logs(receipt.logs) : hash_logs({});
        return a;
    };

    const auto answer = execute_once();
    if (answer.status == 3)
    {
        print_report(engine, answer, iters, warmup, {});
        return 0;
    }

    // ---- warm-up executions
    for (uint64_t i = 0; i < warmup_iters; ++i)
    {
        const auto props = state::validate_transaction(
            pre_state, block, tx, rev, block_gas_left, block_gas_left, blob_gas_left);
        const auto* p = std::get_if<state::TransactionProperties>(&props);
        if (p == nullptr ||
            state::transition(pre_state, block, block_hashes, tx, rev, vm, *p).gas_used !=
                answer.gas_used)
            fail("a warm-up execution differs from the first one");
    }

    // ---- warm-up and timed runs
    std::vector<int64_t> runs_ns;
    for (uint64_t run_index = 0; run_index < warmup + runs; ++run_index)
    {
        int64_t gas_sum = 0;
        uint64_t errors = 0;
        const auto start = std::chrono::steady_clock::now();
        for (uint64_t i = 0; i < iters; ++i)
        {
            const auto props = state::validate_transaction(
                pre_state, block, tx, rev, block_gas_left, block_gas_left, blob_gas_left);
            if (const auto* p = std::get_if<state::TransactionProperties>(&props)) [[likely]]
            {
                const auto receipt =
                    state::transition(pre_state, block, block_hashes, tx, rev, vm, *p);
                gas_sum += receipt.gas_used;
            }
            else
                ++errors;
        }
        const auto elapsed = std::chrono::steady_clock::now() - start;
        // Every execution must have been the same transaction from the same pre-state.
        if (errors != 0 || gas_sum != answer.gas_used * static_cast<int64_t>(iters))
            fail("run " + std::to_string(run_index) + ": executions differ from the first one");
        if (run_index >= warmup)
            runs_ns.push_back(
                std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count());
    }

    // ---- one more untimed execution: the answer must not have drifted
    if (warmup + runs + warmup_iters != 0 && !(execute_once() == answer))
        fail("the last execution answered differently from the first one");

    print_report(engine, answer, iters, warmup, runs_ns);
    return 0;
}
