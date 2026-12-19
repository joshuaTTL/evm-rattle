#!/usr/bin/env python3
"""Summarise `revme statetest -o` per-entry outcome lines against the
fixtures: how many post entries revme executed, how many passed, and which
entries it never executed (revme skips, without counting them, entries whose
transaction it cannot build when the fixture expects an exception).

    revme_summary.py OUTCOMES.jsonl FIXTURES_DIR
"""
import collections
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "harness"))
import convert  # noqa: E402

outcomes, root = sys.argv[1], sys.argv[2]
seen = collections.Counter()
npass = nfail = 0
failed = []
with open(outcomes) as f:
    for line in f:
        line = line.strip()
        if not line.startswith("{"):
            continue
        o = json.loads(line)
        seen[(o["test"], o["d"], o["g"], o["v"])] += 1
        if o["pass"]:
            npass += 1
        else:
            nfail += 1
            failed.append(o)
total = 0
missing = []
for path in convert.fixture_files(root):
    for name, i, test, entry in convert.iter_entries(path):
        total += 1
        ix = entry["indexes"]
        key = (name, ix["data"], ix["gas"], ix["value"])
        if seen[key] > 0:
            seen[key] -= 1
        else:
            missing.append((convert.entry_id(name, i), entry.get("expectException"),
                            "secretKey" in test["transaction"]))
print("fixture post entries (Osaka):        %d" % total)
print("entries revme executed (JSON lines): %d" % (npass + nfail))
print("  pass: %d" % npass)
print("  fail: %d" % nfail)
print("entries revme did not execute:       %d" % len(missing))
left = sum(seen.values())
if left:
    print("outcome lines that match no fixture entry: %d" % left)
for o in failed:
    print("FAIL %s d=%d g=%d v=%d: %s" % (o["test"], o["d"], o["g"], o["v"], o["errorMsg"]))
for eid, exc, has_key in sorted(missing):
    print("NOT-EXECUTED %s  expectException=%s  secretKey=%s"
          % (eid, exc, "present" if has_key else "absent"))
