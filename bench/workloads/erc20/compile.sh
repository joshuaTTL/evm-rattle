#!/bin/bash
# Compile BenchToken.sol with the pinned solc and write the outputs that are
# committed next to the source:
#   BenchToken.bin-runtime   runtime bytecode, hex (what the jobs put in the pre-state)
#   BenchToken.signatures    function selectors
#   BenchToken.storage.json  storage layout
#   solc-version.txt         the compiler's --version output and the options used
#
# make_workloads.py reads BenchToken.bin-runtime; it does not run this script, so
# the jobs can be regenerated without the compiler and without the network.
#
# solc: v0.8.39 static Linux binary from the official GitHub release
#   https://github.com/ethereum/solidity/releases/download/v0.8.39/solc-static-linux
#   sha256 b8b0642d46838575d3177628b685564b52f51f2aee546cb4dce781951d23c666
# Usage: compile.sh [path to solc]   (default ~/work/baselines/solc-0.8.39/solc-static-linux)
set -e
cd "$(dirname "$0")"
SOLC="${1:-$HOME/work/baselines/solc-0.8.39/solc-static-linux}"
WANT=b8b0642d46838575d3177628b685564b52f51f2aee546cb4dce781951d23c666
GOT=$(sha256sum "$SOLC" | cut -d' ' -f1)
if [ "$GOT" != "$WANT" ]; then
    echo "solc sha256 is $GOT, expected $WANT" >&2
    exit 1
fi
# Optimizer on, 200 runs, EVM version osaka. No CBOR metadata, so the bytecode does
# not depend on paths or on the metadata hash.
OPTS="--optimize --optimize-runs 200 --evm-version osaka --no-cbor-metadata"
TMP=$(mktemp -d)
"$SOLC" $OPTS --bin-runtime --hashes --storage-layout -o "$TMP" BenchToken.sol
cp "$TMP/BenchToken.bin-runtime" BenchToken.bin-runtime
cp "$TMP/BenchToken.signatures" BenchToken.signatures
cp "$TMP/BenchToken_storage.json" BenchToken.storage.json
rm -rf "$TMP"
{
    "$SOLC" --version
    echo "options: $OPTS"
    echo "solc sha256: $GOT"
} > solc-version.txt
echo "runtime bytes: $(( $(wc -c < BenchToken.bin-runtime) / 2 ))"
cat BenchToken.signatures
