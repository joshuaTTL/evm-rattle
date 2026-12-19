#!/usr/bin/env python3
"""Development aid, never shipped: copies the Rattle crates that are also valid Rust into a Cargo
workspace, so that their logic can be run under rustc while the Rattle compiler is unavailable
or slow. No number in RESULTS.md comes from a binary built this way.

usage: rustcheck.py REPO OUT [ENGINE_DIR]
"""
import os
import re
import sys

CRATES = {
    "u256": [],
    "keccak": [],
    "common": ["u256"],
    "host": ["keccak", "u256"],
    "precompiles": ["u256"],
    "engine": ["common", "host", "keccak", "precompiles", "u256"],
    "tx": ["engine", "common", "host", "u256"],
    "cli": ["engine", "common", "host", "precompiles", "tx", "u256"],
}

IO_SHIM = """mod io {
    use std::io::{Read, Write};
    pub fn read(_file: u32, buffer: &mut [u8]) -> Result<usize, ()> {
        std::io::stdin().read(buffer).map_err(|_| ())
    }
    pub fn write(_file: u32, bytes: &[u8]) -> Result<usize, ()> {
        std::io::stdout().write(bytes).map_err(|_| ())
    }
}
"""


def convert(text, is_main):
    text = re.sub(r"(?m)^#!\[(dialect|targets|total|never_panics|partial)[^\n]*\]\n", "", text)
    text = re.sub(r"(?m)^#\[derive\(Drop\)\]\n", "", text)
    # Contract clauses between a signature and its body.
    text = re.sub(r"(?m)^\s+(requires|ensures|always|panics_only_if|total_if)\b[^\n]*\{[^\n]*\}\n", "", text)
    if is_main:
        text = text.replace("use std::io;\n", IO_SHIM)
        text = re.sub(r"fn main\(\) -> u8\s*\{", "fn rattle_main() -> u8 {", text)
        text += "\nfn main() {\n    std::process::exit(rattle_main() as i32)\n}\n"
    return text


def main():
    repo, out = sys.argv[1], sys.argv[2]
    engine_dir = sys.argv[3] if len(sys.argv) > 3 else "reference"
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "Cargo.toml"), "w") as f:
        f.write('[workspace]\nresolver = "2"\nmembers = [%s]\n\n' % ", ".join('"%s"' % c for c in list(CRATES) + ["u256test"]))
        f.write("[profile.release]\noverflow-checks = true\ndebug-assertions = true\nopt-level = 2\n")
    for crate, deps in CRATES.items():
        source = os.path.join(repo, engine_dir if crate == "engine" else crate, "src")
        target = os.path.join(out, crate, "src")
        os.makedirs(target, exist_ok=True)
        for name in os.listdir(target):
            os.remove(os.path.join(target, name))
        is_binary = False
        for name in sorted(os.listdir(source)):
            if not name.endswith(".rt"):
                continue
            is_binary = is_binary or name == "main.rt"
            with open(os.path.join(source, name)) as f:
                text = convert(f.read(), name == "main.rt")
            with open(os.path.join(target, name[:-3] + ".rs"), "w") as f:
                f.write(text)
        with open(os.path.join(out, crate, "Cargo.toml"), "w") as f:
            f.write('[package]\nname = "%s"\nversion = "0.0.0"\nedition = "2021"\n\n' % ("evm-rattle-rustcheck" if is_binary else crate))
            if is_binary:
                f.write('[[bin]]\nname = "evm-rattle-rustcheck"\npath = "src/main.rs"\n\n')
            f.write("[dependencies]\n")
            for dep in deps:
                f.write('%s = { path = "../%s" }\n' % (dep, dep))


    # The vector test of u256.
    os.makedirs(os.path.join(out, "u256test", "src"), exist_ok=True)
    with open(os.path.join(repo, "tools", "u256test", "main.rs")) as f:
        text = f.read()
    with open(os.path.join(out, "u256test", "src", "main.rs"), "w") as f:
        f.write(text)
    with open(os.path.join(out, "u256test", "Cargo.toml"), "w") as f:
        f.write('[package]\nname = "u256test"\nversion = "0.0.0"\nedition = "2021"\n\n[dependencies]\nu256 = { path = "../u256" }\n')


main()
