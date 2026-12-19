"""Tests of the differential fuzzer (fuzz.py, fuzzgen.py, specrun.py,
fuzzreduce.py).

    ~/work/venv/bin/python -m unittest discover -s harness/tests -v

The tests that need the revm stub (bench/revm-job/target/release/revm-job)
or the executable specification (~/work/execution-specs with its packages)
are skipped without them. The corpus of real bytecode is built from the
fixture copies in tests/data, so no test needs the full fixture tree.
"""

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)

import evmfmt  # noqa: E402
import fuzz  # noqa: E402
import fuzzgen  # noqa: E402
import fuzzreduce  # noqa: E402
import specrun  # noqa: E402
import stateroot  # noqa: E402

DATA = os.path.join(HERE, "data")
STUB = fuzz.DEFAULT_ORACLE

_corpus = {}


def corpus():
    if not _corpus:
        plain = []
        for name in sorted(os.listdir(DATA)):
            if name.endswith(".json"):
                plain.extend(fuzzgen._corpus_file((os.path.join(DATA, name), "Osaka"))[1])
        _corpus.update(plain=plain, curve=[], extra=[])
    return _corpus


def result(status=0, gas=21000, output=b"", logs=(), accounts=()):
    return {"status": status, "reason": "" if status == 0 else "x", "gas_used": gas,
            "output": output, "logs": list(logs), "accounts": list(accounts)}


def account(address, nonce=0, balance=0, code=b"", storage=(), exists=1):
    return {"address": address, "exists": exists, "nonce": nonce, "balance": balance,
            "code": code, "storage": list(storage)}


A1 = b"\x11" * 20
A2 = b"\x22" * 20


class Generators(unittest.TestCase):
    def test_cases_are_well_formed_and_deterministic(self):
        seen = set()
        for i in range(400):
            gen, job = fuzz.case_job(3, i, corpus())
            self.assertEqual(gen, "random" if i % 2 == 0 else "mutated")
            raw = evmfmt.encode_job(job)
            evmfmt.decode_job(raw)  # raises if malformed
            gen2, job2 = fuzz.case_job(3, i, corpus())
            self.assertEqual(raw, evmfmt.encode_job(job2))
            seen.add(raw)
        self.assertGreater(len(seen), 390)
        other = evmfmt.encode_job(fuzz.case_job(4, 0, corpus())[1])
        self.assertNotEqual(other, evmfmt.encode_job(fuzz.case_job(3, 0, corpus())[1]))

    def test_random_jobs_vouch_or_sign_and_never_need_recovery(self):
        for i in range(0, 600, 2):
            job = fuzz.case_job(9, i, corpus())[1]
            self.assertIn(job["has_signature"], (0, 1))
            for a in job["authorizations"]:
                self.assertIsNotNone(a["signer"])

    def test_labels_are_jump_destinations(self):
        rng = random.Random(1)
        for _ in range(200):
            p = fuzzgen.Program(rng, [A1, A2], wild=0.02)
            code = p.build(12)
            starts = set(fuzzgen.instructions(code))
            # every PUSH2 that the assembler wrote for a label points at a JUMPDEST
            pos = 0
            for it in p.items:
                if isinstance(it, bytes):
                    pos += len(it)
                elif it[0] == "label":
                    self.assertEqual(code[pos], 0x5B)
                    pos += 1
                else:
                    target = int.from_bytes(code[pos + 1:pos + 3], "big")
                    self.assertEqual(code[target], 0x5B)
                    pos += 3
            self.assertTrue(starts)

    def test_instructions_skip_push_data(self):
        self.assertEqual(fuzzgen.instructions(bytes.fromhex("60005b7f" + "5b" * 32 + "00")),
                         [0, 2, 3, 36])
        self.assertEqual(fuzzgen.instructions(bytes.fromhex("61ff")), [0])  # truncated PUSH2

    def test_mutations_change_the_code(self):
        rng = random.Random(2)
        code = bytes.fromhex("6001600201600055600160005260206000f3")
        changed = sum(fuzzgen.mutate_code(rng, code, [code]) != code for _ in range(300))
        self.assertGreater(changed, 250)

    def test_balanced_snippets_are_instruction_aligned(self):
        rng = random.Random(3)
        for _ in range(300):
            s = fuzzgen._balanced_snippet(rng)
            ins = fuzzgen.instructions(s)
            last = ins[-1]
            width = s[last] - 0x5F if 0x60 <= s[last] <= 0x7F else 0
            self.assertEqual(last + 1 + width, len(s))

    def test_intrinsic_gas(self):
        job = fuzz.case_job(3, 0, corpus())[1]
        job.update(to=A1, data=b"\x00\x01", access_list=[(A1, [b"\x00" * 32])], authorizations=[])
        self.assertEqual(fuzzgen.intrinsic_gas(job), 21000 + 4 * 5 + 2400 + 1900)
        job.update(data=b"\x01" * 100, access_list=[])
        self.assertEqual(fuzzgen.intrinsic_gas(job), 21000 + 10 * 400)  # the calldata floor


class Compare(unittest.TestCase):
    def test_equal(self):
        r = result(accounts=[account(A1, 1, 5)])
        self.assertEqual(fuzz.compare(r, dict(r)), ([], []))

    def test_primary(self):
        a = result()
        p, e = fuzz.compare(a, result(gas=21001))
        self.assertEqual((len(p), e), (1, []))
        p, e = fuzz.compare(a, result(output=b"\x00"))
        self.assertEqual((len(p), e), (1, []))
        p, e = fuzz.compare(a, result(status=2))
        self.assertTrue(p[0].startswith("status SUCCESS != HALT"))

    def test_rejected_on_both_sides_is_a_match(self):
        a = dict(result(status=3, gas=0), reason="nonce-too-low")
        b = dict(result(status=3, gas=0), reason="NonceMismatchError")
        self.assertEqual(fuzz.compare(a, b), ([], []))
        p, _ = fuzz.compare(a, result())
        self.assertTrue(p and p[0].startswith("status REJECTED != SUCCESS"))

    def test_extended(self):
        log = {"address": A1, "topics": [b"\x01" * 32], "data": b"\x02"}
        a = result(logs=[log], accounts=[account(A1, 1, 5, storage=[(b"\x00" * 32, b"\x01" * 32)])])
        b = result(logs=[dict(log, data=b"\x03")], accounts=a["accounts"])
        self.assertEqual(fuzz.compare(a, b), ([], ["logs (same count)"]))
        b = result(logs=[log], accounts=[account(A1, 1, 6, storage=[(b"\x00" * 32, b"\x01" * 32)])])
        p, e = fuzz.compare(a, b)
        self.assertEqual(p, [])
        self.assertIn("balance", e[0])

    def test_log_order_matters(self):
        l1 = {"address": A1, "topics": [], "data": b"\x01"}
        l2 = {"address": A1, "topics": [], "data": b"\x02"}
        self.assertEqual(fuzz.compare(result(logs=[l1, l2]), result(logs=[l2, l1])),
                         ([], ["logs (same count)"]))

    def test_absent_and_nonexistent_accounts_are_the_same(self):
        a = result(accounts=[account(A1, 1, 5), account(A2, exists=0)])
        b = result(accounts=[account(A1, 1, 5)])
        self.assertEqual(fuzz.compare(a, b), ([], []))
        c = result(accounts=[account(A1, 1, 5), account(A2)])  # exists and is empty
        p, e = fuzz.compare(c, b)
        self.assertEqual(p, [])
        self.assertIn("only in binary", e[0])

    def test_known_class_is_narrow(self):
        pred = fuzz._empty_account_left_alone
        job = {"accounts": [{"address": A1, "nonce": 1, "balance": 5, "code": b"", "storage": []},
                            {"address": A2, "nonce": 0, "balance": 0, "code": b"", "storage": []}]}
        rb = result(accounts=[account(A1, 2, 4), account(A2)])
        ro = result(accounts=[account(A1, 2, 4)])
        self.assertTrue(pred(job, rb, ro, *fuzz.compare(rb, ro)))
        # the other way round is not the class
        self.assertFalse(pred(job, ro, rb, *fuzz.compare(ro, rb)))
        # nor is an account that was not empty before
        job2 = {"accounts": [dict(job["accounts"][0]), dict(job["accounts"][1], balance=1)]}
        self.assertFalse(pred(job2, rb, ro, *fuzz.compare(rb, ro)))
        # nor anything with a second difference
        ro2 = result(accounts=[account(A1, 2, 3)])
        self.assertFalse(pred(job, rb, ro2, *fuzz.compare(rb, ro2)))
        ro3 = result(gas=1, accounts=[account(A1, 2, 4)])
        self.assertFalse(pred(job, rb, ro3, *fuzz.compare(rb, ro3)))


@unittest.skipUnless(os.path.exists(STUB), "revm stub not built")
class Stub(unittest.TestCase):
    def jobs(self, n=40):
        return [evmfmt.encode_job(fuzz.case_job(5, i, corpus())[1]) for i in range(n)]

    def test_batch_equals_one_process_per_job(self):
        oracle = fuzz.Oracle([STUB])
        try:
            for raw in self.jobs():
                single = subprocess.run([STUB], input=raw, stdout=subprocess.PIPE).stdout
                self.assertEqual(oracle.run(raw, 30), ("result", single))
        finally:
            oracle.close()

    def test_a_bad_job_does_not_disturb_its_neighbours(self):
        jobs = self.jobs(6)
        oracle = fuzz.Oracle([STUB])
        try:
            want = [oracle.run(raw, 30) for raw in jobs]
            got = []
            for raw in jobs:
                kind, body = oracle.run(raw[:-3], 30)  # truncated: malformed
                self.assertEqual(kind, "result")
                self.assertEqual(evmfmt.decode_result(body)["status"], fuzz.MALFORMED)
                kind, body = oracle.run(b"", 30)
                self.assertEqual(evmfmt.decode_result(body)["status"], fuzz.MALFORMED)
                got.append(oracle.run(raw, 30))
            self.assertEqual(got, want)
        finally:
            oracle.close()

    def test_a_dead_process_is_an_error_for_one_job_only(self):
        jobs = self.jobs(3)
        oracle = fuzz.Oracle([STUB])
        try:
            first = oracle.run(jobs[0], 30)
            oracle.p.kill()
            oracle.p.wait()
            kind, _ = oracle.run(jobs[1], 30)
            if kind == "error":  # the write or the read hit the dead process
                kind, _ = oracle.run(jobs[1], 30)
            self.assertEqual(kind, "result")
            self.assertEqual(oracle.run(jobs[0], 30), first)
        finally:
            oracle.close()

    def test_a_stalled_oracle_times_out(self):
        sleeper = shutil.which("sleep")
        if not sleeper:
            self.skipTest("no sleep")
        oracle = fuzz.Oracle([sleeper, "30"])
        oracle.cmd = [sleeper, "30"]  # no --batch argument
        kind, text = oracle.run(self.jobs(1)[0], 0.3)
        self.assertEqual(kind, "error")
        self.assertIn("timeout", text)
        self.assertIsNone(oracle.p)

    def judge(self, binary, raw, also=None):
        oracle = fuzz.Oracle([STUB])
        try:
            return fuzz.judge(evmfmt.decode_job(raw), raw, binary, also, oracle, 30, False)
        finally:
            oracle.close()

    def test_verdicts(self):
        for raw in self.jobs(30):
            v = self.judge([STUB], raw)
            self.assertEqual(v["verdict"], "match", v["detail"])
            included = v["ro"]["status"] <= fuzz.HALT
            v = self.judge([STUB, "--mutate", "gas"], raw)
            self.assertEqual(v["verdict"], "mismatch" if included else "match")
            v = self.judge([STUB, "--mutate", "balance"], raw)
            self.assertEqual(v["verdict"], "extended" if included else "match")
            v = self.judge([STUB], raw, [STUB, "--mutate", "output"])
            self.assertEqual(bool(v["variant"]), included)
            self.assertEqual(v["verdict"], "match")
        for wrong in ("false", "cat", "true"):
            path = shutil.which(wrong)
            if path:
                v = self.judge([path], self.jobs(1)[0])
                self.assertEqual(v["verdict"], "error", wrong)

    def test_internal_fault_is_a_mismatch(self):
        # UNSUPPORTED internal-fault from the binary is a wrong answer, not an
        # excluded case; any other UNSUPPORTED reason is excluded as before.
        with tempfile.TemporaryDirectory() as d:
            for reason, verdict in (("internal-fault", "mismatch"),
                                    ("precompile-ecrecover", "unsupported")):
                res = os.path.join(d, reason + ".bin")
                with open(res, "wb") as f:
                    f.write(evmfmt.encode_result({"status": 4, "reason": reason, "gas_used": 0,
                                                  "output": b"", "logs": [], "accounts": []}))
                script = os.path.join(d, reason + ".sh")
                with open(script, "w") as f:
                    f.write("#!/bin/sh\ncat > /dev/null\ncat %s\nexit 2\n" % res)
                os.chmod(script, 0o755)
                for raw in self.jobs(8):
                    v = self.judge([script], raw)
                    self.assertEqual(v["verdict"], verdict)
                    if verdict == "mismatch":
                        self.assertEqual(v["signature"], "internal-fault")
                        self.assertIn("internal-fault", v["detail"][0])
                    else:
                        self.assertEqual(v["unsupported"], [("binary", reason)])

    def test_wrong_fork_is_caught(self):
        # CLZ (0x1e) exists in Osaka only
        job = fuzz.case_job(5, 0, corpus())[1]
        target = {"address": A1, "nonce": 1, "balance": 0, "code": bytes.fromhex("60011e5f5260205ff3"),
                  "storage": []}
        sender = [a for a in job["accounts"] if a["address"] == job["sender"]][0]
        job.update(to=A1, tx_type=0, data=b"", value=0, gas_limit=100000, gas_price=job["base_fee"],
                   access_list=[], authorizations=[], blob_hashes=[], has_signature=0,
                   nonce=sender["nonce"], accounts=[dict(sender, balance=10**20, code=b""), target])
        raw = evmfmt.encode_job(job)
        v = self.judge([STUB, "--wrong-fork", "prague"], raw)
        self.assertEqual(v["verdict"], "mismatch")
        self.assertEqual(v["signature"].split(",")[0], "status HALT/SUCCESS")
        self.assertEqual(int.from_bytes(v["ro"]["output"], "big"), 255)

    def test_reducer(self):
        job = fuzz.case_job(5, 0, corpus())[1]
        junk = bytes.fromhex("600160020160035560005460015500")
        target = {"address": A1, "nonce": 1, "balance": 0,
                  "code": junk[:-1] + bytes.fromhex("60011e5f5260205ff3"),
                  "storage": [(b"\x00" * 32, b"\x07" * 32)]}
        other = {"address": A2, "nonce": 1, "balance": 3, "code": junk, "storage": []}
        sender = [a for a in job["accounts"] if a["address"] == job["sender"]][0]
        job.update(to=A1, tx_type=0, data=b"\x01\x02\x03", value=0, gas_limit=200000,
                   gas_price=job["base_fee"], access_list=[], authorizations=[], blob_hashes=[],
                   has_signature=0, nonce=sender["nonce"],
                   accounts=[dict(sender, balance=10**20, code=b""), target, other])
        r = fuzzreduce.Reducer([STUB, "--wrong-fork", "prague"], None, [STUB], 30)
        try:
            small = fuzzreduce.reduce_job(r, job, lambda s: None)
        finally:
            r.oracle.close()
        self.assertEqual(len(small["accounts"]), 2)
        code = [a for a in small["accounts"] if a["address"] == A1][0]["code"]
        self.assertIn(0x1E, code)
        self.assertLessEqual(len(code), 9)
        self.assertEqual(small["data"], b"")


class Spec(unittest.TestCase):
    def setUp(self):
        try:
            specrun._load()
        except specrun.SpecUnavailable as e:
            self.skipTest(str(e))

    def test_fixture_post_states(self):
        import convert

        checked = rejected = 0
        for name in sorted(os.listdir(DATA)):
            if not name.endswith(".json"):
                continue
            for _tname, _i, test, entry in convert.iter_entries(os.path.join(DATA, name)):
                job = convert.build_job(test, entry)
                try:
                    res = specrun.run_spec(job)
                except specrun.SpecUnavailable:
                    continue
                if "expectException" in entry:
                    self.assertEqual(res["status"], 3, name)
                    rejected += 1
                    continue
                self.assertLessEqual(res["status"], 2, name)
                root = stateroot.state_root(a for a in res["accounts"] if a["exists"])
                self.assertEqual("0x" + root.hex(), entry["hash"], name)
                self.assertEqual("0x" + stateroot.logs_hash(res["logs"]).hex(), entry["logs"], name)
                checked += 1
        self.assertGreaterEqual(checked, 3)
        self.assertGreaterEqual(rejected, 1)

    @unittest.skipUnless(os.path.exists(STUB), "revm stub not built")
    def test_known_deviation_minimal_job(self):
        """The hand-made job of the one known revm deviation: a zero-value
        transaction to an empty account of the pre-state."""
        with open(os.path.join(DATA, "fuzz", "empty-account-left-alone.job"), "rb") as f:
            raw = f.read()
        job = evmfmt.decode_job(raw)
        spec = specrun.run_spec(job)
        revm = evmfmt.decode_result(subprocess.run([STUB], input=raw, stdout=subprocess.PIPE).stdout)
        empty = [a["address"] for a in job["accounts"] if not (a["nonce"] or a["balance"] or a["code"])]
        self.assertEqual(len(empty), 1)
        self.assertIn(empty[0], fuzz.live_accounts(spec))  # the specification keeps it
        self.assertNotIn(empty[0], fuzz.live_accounts(revm))  # revm deletes it
        primary, extended = fuzz.compare(spec, revm)
        self.assertEqual(primary, [])
        self.assertTrue(fuzz._empty_account_left_alone(job, spec, revm, primary, extended))


if __name__ == "__main__":
    unittest.main()
