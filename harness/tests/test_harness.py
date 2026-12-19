"""Unit tests of the harness. Run from the repository root:

    ~/work/venv/bin/python -m unittest discover -s harness/tests -v

The tests use the five small fixtures copied into harness/tests/data (from
the tests@v21.0.3 release). The differential trie test also needs the
execution-specs checkout (EXECUTION_SPECS, default ~/work/execution-specs)
and is skipped without it.
"""

import json
import os
import random
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
sys.path.insert(0, HARNESS)

import convert  # noqa: E402
import evmfmt  # noqa: E402
import run  # noqa: E402
import secp256k1  # noqa: E402
import stateroot  # noqa: E402
from stateroot import keccak256, rlp_decode, rlp_encode  # noqa: E402


def load(name):
    with open(os.path.join(DATA, name)) as f:
        return json.load(f)


def entries(name):
    return list(convert.iter_entries(os.path.join(DATA, name)))


def result_from_fixture(entry, status=0, gas=None):
    """A result that carries exactly the fixture's expected post-state."""
    accounts = []
    for a in stateroot.fixture_accounts(entry["state"]):
        accounts.append(
            {
                "address": a["address"],
                "exists": 1,
                "nonce": a["nonce"],
                "balance": a["balance"],
                "code": a["code"],
                "storage": [
                    (k.to_bytes(32, "big"), v.to_bytes(32, "big"))
                    for k, v in a["storage"].items()
                    if v
                ],
            }
        )
    receipt = entry.get("receipt", {})
    return {
        "status": status,
        "reason": "",
        "gas_used": int(receipt.get("cumulativeGasUsed", "0x0"), 16) if gas is None else gas,
        "output": b"",
        "logs": stateroot.fixture_logs(receipt.get("logs", [])) if status == 0 else [],
        "accounts": accounts,
    }


class Keccak(unittest.TestCase):
    def test_known(self):
        self.assertEqual(
            keccak256(b"").hex(),
            "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470",
        )
        self.assertEqual(
            keccak256(b"abc").hex(),
            "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45",
        )


class Rlp(unittest.TestCase):
    VECTORS = [
        (b"dog", "83646f67"),
        ([b"cat", b"dog"], "c88363617483646f67"),
        (b"", "80"),
        ([], "c0"),
        (0, "80"),
        (15, "0f"),
        (1024, "820400"),
        ([[], [[]], [[], [[]]]], "c7c0c1c0c3c0c1c0"),
        (
            b"Lorem ipsum dolor sit amet, consectetur adipisicing elit",
            "b838" + b"Lorem ipsum dolor sit amet, consectetur adipisicing elit".hex(),
        ),
    ]

    def test_encode(self):
        for item, want in self.VECTORS:
            self.assertEqual(rlp_encode(item).hex(), want)

    def test_decode_roundtrip(self):
        for item, want in self.VECTORS:
            if isinstance(item, int):
                continue
            self.assertEqual(rlp_decode(bytes.fromhex(want)), item)

    def test_decode_is_strict(self):
        for bad in ("8100", "b800", "83646f", "c883636174", "83646f6700", "f800", "b90000"):
            with self.assertRaises(stateroot.RLPError):
                rlp_decode(bytes.fromhex(bad))


class Trie(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(
            stateroot.EMPTY_TRIE_ROOT.hex(),
            "56e81f171bcc55a6ff8345e692c0f86e5b48e01b996cadc001622fb5e363b421",
        )
        self.assertEqual(stateroot.trie_root({}), stateroot.EMPTY_TRIE_ROOT)
        self.assertEqual(stateroot.state_root([]), stateroot.EMPTY_TRIE_ROOT)
        self.assertEqual(stateroot.storage_root({}), stateroot.EMPTY_TRIE_ROOT)
        self.assertEqual(stateroot.storage_root({1: 0}), stateroot.EMPTY_TRIE_ROOT)

    def test_empty_logs_hash(self):
        self.assertEqual(
            stateroot.EMPTY_LOGS_HASH.hex(),
            "1dcc4de8dec75d7aab85b567b6ccd41ad312451b948a7413f0a142fd40d49347",
        )

    def test_known_small_trie(self):
        # The example of the Ethereum wiki's Patricia trie page.
        items = {b"do": b"verb", b"dog": b"puppy", b"doge": b"coin", b"horse": b"stallion"}
        self.assertEqual(
            stateroot.trie_root(items).hex(),
            "5991bb8c6514148a29db676a14ac506cd2cd5775ace63c30a4fe457715e9ac84",
        )

    def test_order_does_not_matter(self):
        items = [(bytes([i, i * 7 % 256]), bytes([i + 1]) * (i % 40 + 1)) for i in range(200)]
        a = stateroot.trie_root(items)
        random.Random(1).shuffle(items)
        self.assertEqual(stateroot.trie_root(items), a)

    def test_against_the_specification(self):
        specs = os.environ.get("EXECUTION_SPECS", os.path.expanduser("~/work/execution-specs"))
        sys.path.insert(0, os.path.join(specs, "src"))
        try:
            from ethereum import merkle_patricia_trie as mpt
        except Exception as e:  # not installed here
            self.skipTest("execution-specs not importable: %r" % (e,))
        finally:
            sys.path.pop(0)
        rng = random.Random(20261219)
        for case in range(300):
            n = rng.choice([1, 2, 3, 5, 17, 60, 300])
            secured = case % 2 == 0
            items = {}
            for _ in range(n):
                klen = rng.choice([1, 2, 3, 4, 32]) if not secured else rng.choice([1, 20, 32])
                key = bytes(rng.randrange(256 if rng.random() < 0.7 else 4) for _ in range(klen))
                vlen = rng.choice([1, 2, 5, 31, 32, 33, 100])
                items[key] = bytes(rng.randrange(1, 256) for _ in range(vlen))
            trie = mpt.Trie(secured=secured, default=b"")
            for k, v in items.items():
                mpt.trie_set(trie, k, v)
            want = bytes(mpt.root(trie))
            if secured:
                got = stateroot.trie_root({keccak256(k): v for k, v in items.items()})
            else:
                got = stateroot.trie_root(items)
            self.assertEqual(got, want, "case %d" % case)


class Fixtures(unittest.TestCase):
    FILES = [
        "eip1559_tx_validity.json",
        "log3_max_topic.json",
        "tx_gas_limit_cap_exceeded.json",
        "address_from_set_code.json",
        "unrecoverable_signature.json",
    ]

    def test_post_state_roots_logs_and_pre_roots(self):
        checked = {"state": 0, "logs": 0, "pre": 0}
        for fn in self.FILES:
            for name, i, test, entry in entries(fn):
                root = stateroot.state_root(stateroot.fixture_accounts(entry["state"]))
                self.assertEqual("0x" + root.hex(), entry["hash"], name)
                checked["state"] += 1
                if "receipt" in entry:
                    h = stateroot.logs_hash(stateroot.fixture_logs(entry["receipt"]["logs"]))
                    self.assertEqual("0x" + h.hex(), entry["logs"], name)
                    checked["logs"] += 1
                if "expectException" in entry:
                    pre = stateroot.state_root(stateroot.fixture_accounts(test["pre"]))
                    self.assertEqual("0x" + pre.hex(), entry["hash"], name)
                    checked["pre"] += 1
        self.assertEqual(checked["state"], 7)
        self.assertGreaterEqual(checked["logs"], 3)
        self.assertGreaterEqual(checked["pre"], 4)

    def test_a_log_fixture_has_logs(self):
        name, i, test, entry = entries("log3_max_topic.json")[0]
        self.assertTrue(entry["receipt"]["logs"])
        self.assertNotEqual(entry["logs"], "0x" + stateroot.EMPTY_LOGS_HASH.hex())


class Format(unittest.TestCase):
    def job(self):
        name, i, test, entry = entries("address_from_set_code.json")[0]
        return convert.build_job(test, entry)

    def test_job_roundtrip(self):
        for fn in Fixtures.FILES:
            for name, i, test, entry in entries(fn):
                job = convert.build_job(test, entry)
                raw = evmfmt.encode_job(job)
                self.assertEqual(raw[:4], b"EVMJ")
                self.assertEqual(evmfmt.decode_job(raw), job)
                self.assertTrue(evmfmt.format_job(job))

    def test_job_malformed(self):
        raw = evmfmt.encode_job(self.job())
        for bad in (raw[:-1], raw + b"\x00", b"EVMX" + raw[4:], raw[:4] + b"\x02" + raw[5:]):
            with self.assertRaises(evmfmt.FormatError):
                evmfmt.decode_job(bad)
        with self.assertRaises(evmfmt.FormatError):  # repeat 0
            evmfmt.decode_job(raw[:8] + b"\x00\x00\x00\x00" + raw[12:])

    def test_result_roundtrip_and_strictness(self):
        name, i, test, entry = entries("log3_max_topic.json")[0]
        res = result_from_fixture(entry)
        raw = evmfmt.encode_result(res)
        self.assertEqual(evmfmt.decode_result(raw), res)
        self.assertTrue(evmfmt.format_result(res))
        for bad in (raw[:-1], raw + b"\x00", b"EVMJ" + raw[4:], b""):
            with self.assertRaises(evmfmt.FormatError):
                evmfmt.decode_result(bad)

        def broken(**changes):
            r = dict(res)
            r.update(changes)
            return evmfmt.encode_result(r)

        acc = res["accounts"][0]
        cases = {
            "duplicate account": broken(accounts=res["accounts"] + [acc]),
            "logs with status 1": broken(status=1),
            "accounts with status 3": broken(status=3, logs=[], gas_used=0),
            "gas with status 4": broken(status=4, logs=[], accounts=[], gas_used=5),
            "reason with status 0": broken(reason="x"),
            "unknown status": broken(status=9),
            "zero storage value": broken(
                accounts=[dict(acc, storage=[(b"\x00" * 32, b"\x00" * 32)])]
            ),
            "exists 0 with a balance": broken(accounts=[dict(acc, exists=0)]),
            "five topics": broken(
                logs=[{"address": b"\x01" * 20, "topics": [b"\x02" * 32] * 5, "data": b""}]
            ),
        }
        for what, raw_bad in cases.items():
            with self.assertRaises(evmfmt.FormatError, msg=what):
                evmfmt.decode_result(raw_bad)


class Convert(unittest.TestCase):
    def test_block_hashes(self):
        self.assertEqual(convert.block_hashes(0), [])
        # keccak256("0"): the constant KECCAK_OF_BLOCK_0 of the execution-specs test
        # tests/frontier/opcodes/test_blockhash_state_test_recency.py
        self.assertEqual(
            [h.hex() for h in convert.block_hashes(1)],
            ["044852b2a670ade5407e78fb2863c51de9fcb96542a07186fe3aeda6bb8a116d"],
        )
        hs = convert.block_hashes(300)
        self.assertEqual(len(hs), 256)
        self.assertEqual(hs[0], keccak256(b"44"))
        self.assertEqual(hs[-1], keccak256(b"299"))

    def test_type_2_job(self):
        got = {name: (test, entry) for name, i, test, entry in entries("eip1559_tx_validity.json")}
        name = [n for n in got if "-valid-" in n][0]
        test, entry = got[name]
        job = convert.build_job(test, entry)
        self.assertEqual(job["tx_type"], 2)
        self.assertEqual(job["chain_id"], 1)
        self.assertEqual(job["tx_chain_id"], 1)
        self.assertEqual(job["sender"].hex(), "f6c3a9edc1afa0ad5b720e4d42e1437c43d3b3ff")
        self.assertEqual(job["to"].hex(), "67eb8fcbef83a0662b030f8bc89a10070c167a66")
        self.assertEqual(job["gas_limit"], 0x0186A0)
        self.assertEqual(job["max_fee_per_gas"], 7)
        self.assertEqual(job["max_priority_fee_per_gas"], 1)
        self.assertEqual(job["gas_price"], 0)
        self.assertEqual(job["has_signature"], 1)
        self.assertEqual(job["sig_v"], 0)
        self.assertEqual(
            job["sig_r"], 0x1EF3FC8724E6FDF14F3F47702DB5FBB0F1321B6AAAFBD5A8D81254DAB045D96D
        )
        self.assertEqual(
            job["sig_s"], 0x638C3B2014FD18306DB4035664959D2C19AF6D9CED79F52392C62744F1E63D3F
        )
        self.assertEqual(len(job["block_hashes"]), 1)
        self.assertEqual(job["number"], 1)
        self.assertEqual(convert.crosscheck(job, entry), [])

    def test_type_4_job_has_signers(self):
        name, i, test, entry = entries("address_from_set_code.json")[0]
        job = convert.build_job(test, entry)
        self.assertEqual(job["tx_type"], 4)
        self.assertTrue(job["authorizations"])
        for a, f in zip(job["authorizations"], test["transaction"]["authorizationList"]):
            self.assertEqual(a["signer"].hex(), f["signer"][2:])
            h = secp256k1.auth_signing_hash(a["chain_id"], a["address"], a["nonce"])
            self.assertEqual(secp256k1.recover_address(h, a["r"], a["s"], a["y_parity"]), a["signer"])
        self.assertEqual(convert.crosscheck(job, entry), [])

    def test_unrecoverable_signature_gets_has_signature_2(self):
        got = entries("unrecoverable_signature.json")
        self.assertEqual(len(got), 3)
        for name, i, test, entry in got:
            self.assertFalse(convert.sender_vouched(test, entry))
            job = convert.build_job(test, entry)
            self.assertEqual(job["has_signature"], 2)
            self.assertEqual(job["sender"], b"\x00" * 20)
            self.assertEqual(job["sig_r"], 5)
            self.assertEqual(job["sig_s"], 1)
            # the cached flag gives the same job
            self.assertEqual(convert.build_job(test, entry, vouched=False), job)

    def test_recovery_matches_fixture_senders(self):
        n = 0
        for fn in Fixtures.FILES[:4]:
            for name, i, test, entry in entries(fn):
                raw = bytes.fromhex(entry["txbytes"][2:])
                self.assertEqual(
                    secp256k1.recover_tx_sender(raw).hex(), test["transaction"]["sender"][2:], name
                )
                self.assertTrue(convert.sender_vouched(test, entry))
                n += 1
        self.assertEqual(n, 4)

    def test_undecodable_txbytes(self):
        name, i, test, entry = entries("eip1559_tx_validity.json")[0]
        for bad in ("0x", "0x05c0", "0x02c0", "0x02f863", "0xc0"):
            e = dict(entry, txbytes=bad)
            with self.assertRaises(convert.ConvertError) as cm:
                convert.build_job(test, e)
            self.assertEqual(cm.exception.kind, "txbytes-undecodable")

    def test_values_the_format_cannot_hold(self):
        name, i, test, entry = entries("eip1559_tx_validity.json")[0]
        t = json.loads(json.dumps(test))
        t["env"]["currentNumber"] = hex(1 << 64)
        with self.assertRaises(convert.ConvertError):
            convert.build_job(t, entry)
        t = json.loads(json.dumps(test))
        first = next(iter(t["pre"]))
        t["pre"][first]["nonce"] = hex(1 << 64)
        with self.assertRaises(convert.ConvertError):
            convert.build_job(t, entry)
        t = json.loads(json.dumps(test))
        t["transaction"]["value"] = [hex(1 << 256)]
        with self.assertRaises(convert.ConvertError):
            convert.build_job(t, entry)


class Classify(unittest.TestCase):
    def setUp(self):
        self.ok = entries("log3_max_topic.json")[0][3]
        self.exc = [e for _, _, _, e in entries("tx_gas_limit_cap_exceeded.json") if "expectException" in e][0]

    def cls(self, entry, res, code=None, stderr=b""):
        raw = evmfmt.encode_result(res)
        if code is None:
            code = evmfmt.STATUS_EXIT_CODE[res["status"]]
        return run.classify(entry, code, raw, stderr)

    def test_pass(self):
        c, info, _ = self.cls(self.ok, result_from_fixture(self.ok))
        self.assertEqual(c, "pass")
        self.assertNotIn("gas_mismatch", info)

    def test_nonexistent_accounts_are_left_out(self):
        res = result_from_fixture(self.ok)
        res["accounts"].append({"address": b"\x77" * 20, "exists": 0})
        self.assertEqual(self.cls(self.ok, res)[0], "pass")

    def test_gas_difference_is_only_a_warning(self):
        res = result_from_fixture(self.ok)
        res["gas_used"] += 1
        c, info, _ = self.cls(self.ok, res)
        self.assertEqual(c, "pass")
        self.assertIn("gas_mismatch", info)

    def test_balance_plus_one_fails(self):
        res = result_from_fixture(self.ok)
        res["accounts"][0]["balance"] += 1
        c, info, _ = self.cls(self.ok, res)
        self.assertEqual((c, info["kind"]), ("fail", "state-root-mismatch"))
        lines = run.diff_state(self.ok["state"], res["accounts"])
        self.assertTrue(any("got - expected = +1" in l for l in lines), lines)

    def test_missing_account_fails(self):
        res = result_from_fixture(self.ok)
        res["accounts"].pop()
        self.assertEqual(self.cls(self.ok, res)[0], "fail")
        lines = run.diff_state(self.ok["state"], res["accounts"])
        self.assertTrue(any("does not list it" in l for l in lines), lines)

    def test_log_byte_flip_fails(self):
        res = result_from_fixture(self.ok)
        t = res["logs"][0]["topics"][0]
        res["logs"][0]["topics"][0] = bytes([t[0] ^ 1]) + t[1:]
        c, info, _ = self.cls(self.ok, res)
        self.assertEqual((c, info["kind"]), ("fail", "logs-hash-mismatch"))
        self.assertTrue(run.diff_logs(self.ok["receipt"]["logs"], res["logs"]))

    def test_rejected_where_execution_expected(self):
        c, info, _ = self.cls(self.ok, {"status": 3, "reason": "nonce-too-low"})
        self.assertEqual((c, info["kind"]), ("fail", "rejected-where-execution-expected"))

    def test_expected_exception(self):
        self.assertEqual(self.cls(self.exc, {"status": 3, "reason": "x"})[0], "pass")
        c, info, _ = self.cls(self.exc, result_from_fixture(self.exc))
        self.assertEqual((c, info["kind"]), ("fail", "accepted-where-rejection-expected"))
        self.assertEqual(self.cls(self.exc, {"status": 1, "reason": "revert"})[0], "fail")

    def test_unsupported(self):
        for entry in (self.ok, self.exc):
            c, info, _ = self.cls(entry, {"status": 4, "reason": "precompile-ecrecover"})
            self.assertEqual((c, info["reason"]), ("unsupported", "precompile-ecrecover"))

    def test_internal_fault_is_a_failure(self):
        # UNSUPPORTED with this one reason is not "out of scope"
        for entry in (self.ok, self.exc):
            c, info, res = self.cls(entry, {"status": 4, "reason": "internal-fault"})
            self.assertEqual(c, "fail")
            self.assertEqual((info["kind"], info["cause"], info["reason"]),
                             ("internal-fault", "internal-fault", "internal-fault"))
            self.assertEqual(res["status"], 4)
        # the exit code still has to be the one of UNSUPPORTED
        c, info, _ = self.cls(self.ok, {"status": 4, "reason": "internal-fault"}, code=0)
        self.assertEqual(c, "harness-error")
        # and a reason that merely contains the words stays unsupported
        c, _, _ = self.cls(self.ok, {"status": 4, "reason": "internal-fault-2"})
        self.assertEqual(c, "unsupported")

    def test_harness_errors(self):
        good = result_from_fixture(self.ok)
        self.assertEqual(self.cls(self.ok, {"status": 5, "reason": "bad"})[0], "harness-error")
        self.assertEqual(self.cls(self.ok, good, code=1)[0], "harness-error")
        self.assertEqual(self.cls(self.ok, {"status": 4, "reason": "x"}, code=0)[0], "harness-error")
        self.assertEqual(self.cls(self.ok, {"status": 3, "reason": "x"}, code=2)[0], "harness-error")
        self.assertEqual(run.classify(self.ok, 0, b"", b"")[0], "harness-error")
        self.assertEqual(run.classify(self.ok, 0, b"garbage", b"")[0], "harness-error")
        self.assertEqual(run.classify(self.ok, 1, b"", b"read failed")[0], "harness-error")
        c, info, _ = run.classify(self.ok, -11, b"", b"")
        self.assertEqual(c, "harness-error")
        self.assertIn("SIGSEGV", info["cause"])


class EndToEnd(unittest.TestCase):
    """run.py against fake binaries (shell scripts)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def fake(self, name, body):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        return path

    def run_py(self, binary, *extra):
        report = os.path.join(self.tmp.name, "report.json")
        p = subprocess.run(
            [sys.executable, os.path.join(HARNESS, "run.py"), binary, "--fixtures", DATA,
             "--report", report, "--no-index-cache", "--jobs", "2", "--quiet", *extra],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        with open(report) as f:
            return p, json.load(f)

    def test_always_rejected(self):
        res = os.path.join(self.tmp.name, "rejected.bin")
        with open(res, "wb") as f:
            f.write(evmfmt.encode_result({"status": 3, "reason": "nonce-too-low"}))
        binary = self.fake("reject", "cat > /dev/null\ncat %s\n" % res)
        p, rep = self.run_py(binary)
        total = rep["counts"]["total"]
        n_exc = sum(1 for fn in Fixtures.FILES for _, _, _, e in entries(fn) if "expectException" in e)
        self.assertEqual(total, sum(len(entries(fn)) for fn in Fixtures.FILES))
        self.assertEqual(rep["counts"]["pass"], n_exc)
        self.assertEqual(rep["counts"]["fail"], total - n_exc)
        self.assertEqual(rep["counts"]["harness-error"], 0)
        self.assertEqual(rep["fail_by_kind"], {"rejected-where-execution-expected": total - n_exc})
        self.assertEqual(len(rep["failures"]), total - n_exc)
        self.assertEqual(len(rep["has_signature_2"]), 3)
        self.assertEqual(p.returncode, 1)

    def test_unsupported_crash_garbage_timeout(self):
        res = os.path.join(self.tmp.name, "unsupported.bin")
        with open(res, "wb") as f:
            f.write(evmfmt.encode_result({"status": 4, "reason": "precompile-ecrecover"}))
        p, rep = self.run_py(self.fake("unsup", "cat > /dev/null\ncat %s\nexit 2\n" % res), "--limit", "3")
        self.assertEqual(rep["counts"]["unsupported"], 3)
        self.assertEqual(rep["unsupported_by_reason"], {"precompile-ecrecover": 3})
        self.assertEqual(p.returncode, 0)

        with open(res, "wb") as f:
            f.write(evmfmt.encode_result({"status": 4, "reason": "internal-fault"}))
        p, rep = self.run_py(self.fake("fault", "cat > /dev/null\ncat %s\nexit 2\n" % res), "--limit", "3")
        self.assertEqual((rep["counts"]["fail"], rep["counts"]["unsupported"]), (3, 0))
        self.assertEqual(rep["fail_by_kind"], {"internal-fault": 3})
        self.assertEqual(rep["unsupported_by_reason"], {})
        self.assertEqual(p.returncode, 1)

        p, rep = self.run_py(self.fake("crash", "cat > /dev/null\nkill -SEGV $$\n"), "--limit", "2")
        self.assertEqual(rep["counts"]["harness-error"], 2)
        self.assertIn("crash", rep["harness_errors"][0]["cause"])

        p, rep = self.run_py(self.fake("garbage", "cat > /dev/null\necho hello\n"), "--limit", "2")
        self.assertEqual(rep["counts"]["harness-error"], 2)
        self.assertIn("malformed output", rep["harness_errors"][0]["cause"])

        p, rep = self.run_py(self.fake("slow", "cat > /dev/null\nsleep 5\n"), "--limit", "1", "--timeout", "0.5")
        self.assertEqual(rep["counts"]["harness-error"], 1)
        self.assertIn("timeout", rep["harness_errors"][0]["cause"])
        self.assertEqual(p.returncode, 1)

    def test_filter_limit_list_and_dump(self):
        out = os.path.join(self.tmp.name, "job.bin")
        p = subprocess.run(
            [sys.executable, os.path.join(HARNESS, "run.py"), "--fixtures", DATA, "--no-index-cache",
             "--filter", "unrecoverable_signature", "--list"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        self.assertEqual(len(p.stdout.decode().strip().splitlines()), 3)
        p = subprocess.run(
            [sys.executable, os.path.join(HARNESS, "run.py"), "--fixtures", DATA, "--no-index-cache",
             "--filter", "state_test-legacy]#0", "--dump-job", out],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(out, "rb") as f:
            job = evmfmt.decode_job(f.read())
        self.assertEqual((job["tx_type"], job["has_signature"]), (0, 2))


if __name__ == "__main__":
    unittest.main()
