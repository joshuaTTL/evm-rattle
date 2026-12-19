# How the fast variant is assembled

The fast interpreter (`//interp:engine`, chosen with `--define=variant=fast`) is the plain one
(`//reference:engine`) with another loop inside the frame. That the two are the same text outside
the loop holds by construction: `interp/` stores no copy of a file of `reference/`. Its build
takes them from there.

## The crate's files

`interp/BUILD.bazel` gives `rattle_library` the 48 files of the crate as outputs of `genrule`s
at the paths `interp/src/`, `interp/specs/`, `interp/proofs/` (Rattle finds a crate's modules by
their paths in the package, so the files have to appear there; they appear in `bazel-bin`, not in
the source tree):

| Files | From | How |
|---|---|---|
| 37: 5 of `src/`, all 11 of `specs/`, 21 of `proofs/` | `//reference`, the file of the same path | `cp` (one genrule each, named `shared_…`) |
| `src/frame.rt` | `//reference:src/frame.rt` | `sed`, one line: the stack is made with `Vec::with_capacity(1024)` in place of `Vec::new()` (and a comment line above it). The rule fails unless exactly that changed. |
| `proofs/Lib.antt` | `//reference:proofs/Lib.antt` | `sed`: three lines `pub mod FastNumbers`, `FastLemmas`, `FastRun` after `pub mod Local`. The rule fails unless exactly that changed. |
| 6 of its own | `interp/fast/`, the file of the same path | `cp` (named `own_…`) |

The files of its own, which are everything under `interp/fast/`:

| File | Lines | What |
|---|---:|---|
| `fast/src/local.rt` | 1,633 | The fast loop `local::run` and its helpers, and `local::plain`, the plain loop, for a frame that comes in not running. `tools/fastgen/gen2.py` writes it from `head.rt` and `tail.rt`. |
| `fast/proofs/Invariants/Local.antt` | 32 | The invariants of the two loops (the records `local-run`, `local-plain`). |
| `fast/proofs/Local.antt` | 138 | The answers for the goals of `local::plain`. It is `reference/proofs/Local.antt` with `local-run` renamed to `local-plain`, but for the comment at the top. |
| `fast/proofs/FastNumbers.antt` | 326 | The numbers that the bytes of a PUSH spell. |
| `fast/proofs/FastLemmas.antt` | 478 | Lemmas for the fast loop. |
| `fast/proofs/FastRun.antt` | 1,700 | The answers for the goals of `local::run` and its helpers. |

The plain crate has a file of its own at the first three paths (`reference/src/local.rt`, 38
lines; `reference/proofs/Invariants/Local.antt`, 19; `reference/proofs/Local.antt`, 136): its
loop, the loop's invariant and the loop's answers. For this, the loop's record was moved out of
`reference/proofs/Invariants.antt` (which now has `pub mod Local` and `pub from Local use *`:
Rattle wants a crate's invariants in the module `invariants`, and takes them from a child of it)
and the loop's answers out of `reference/proofs/Run.antt`, so that both of those files are shared
whole.

So a change to any shared file of `reference/` is a change to both variants, with no step in
between: a bug planted in `reference/src/ops.rt` (SUB's operands swapped) is refused by the
proved build of each.

## How to check it

- `tools/check_shared.py` reads the tree: `interp/` holds only `BUILD.bazel`, notes and
  `fast/`; every file of `reference/{src,specs,proofs}` is in a list of `interp/BUILD.bazel`,
  or is one of the two edited ones, or one of the three of the loop. It prints `by construction: …`
  and exits 0, or lists what is wrong and exits 1.
- `tools/check_shared.py --built` also runs `bazel build //interp:crate_files` (the crate's files
  put together, nothing proved) and compares each file in `bazel-bin/interp/` with the one it is
  made from: 37 the same as `reference/`'s, 6 the same as `interp/fast/`'s, and the `diff` of the
  two edited ones (five lines in all).
- `git ls-files interp` lists what is stored: `BUILD.bazel`, two notes and the six files.
- `bazel query 'kind(genrule, //interp:*)'` lists the 45 rules, and
  `bazel query 'filter("^//reference:", deps(//interp:engine))'` the 39 files taken from the
  plain crate (the 37 copied and the two edited).
- A file added to `reference/` and not to the lists of `interp/BUILD.bazel` fails the fast build
  (its `mod` line is in the shared `lib.rt` or `Lib.antt`: "there is no such module"), and
  `tools/check_shared.py` names it.

## Working on the fast variant

- Edit the files under `interp/fast/`. `bazel run //interp:engine.dev --define=variant=fast --
  --only local-` works as before; messages name the assembled files
  (`bazel-out/…/bin/interp/proofs/FastRun.antt` is `interp/fast/proofs/FastRun.antt`).
- A message about a shared file (`bazel-out/…/bin/interp/src/ops.rt`) is about
  `reference/src/ops.rt`.
- The binaries did not change with this layout: the proved builds of both variants are
  byte-identical to those of the commit before it (09b93d4).
