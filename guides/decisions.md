# Engineering Decision Log

This log records why Servil Software Factory retired specific tools, gates, or build approaches, alongside the empirical numbers behind those choices. Current practices live in the [Manual](../manual/01-philosophy.md).

## 1. Replacing blind automated mutation testing with Causal Testing (Nov 2026)

From Sep 10 to Nov 28, 2026 (`2,016` commits on `BLAKE3-Servil`), we ran diff-scoped `cargo-mutants` with checked-in survivor lists (`known-*.txt` and `timeouts-*.txt` across three architectures).

- **Cost:** `5,225` lines of custom Python sharding/caching wrappers, `12` survivor-list files (`1,335` lines), `238` commits spent maintaining `known-*.txt`, `81` Mac gate failures from survivor-list drift (e.g., renaming `== 0` to `!= 0` breaking a checked-in row), and `~20–30%` extra landing cycles.
- **Serious bugs caught** (wrong digests, UB, hangs, crashes, security issues): effectively zero. Real bugs were caught instead by cross-family AI reviews/audits, stateful type refactoring (`BLAKE3#499`, dropping blinded audit findings from `168` to `29`), differential tests, Shuttle concurrency models, and Z3 proofs.
- **Outcome:** Replaced blind mutant generation with [Causal Testing](../manual/02-causal-testing.md) (`cargo-causal` deterministic red→green commit checks, median `7.8 s` across a 24-commit back-test, paired with cross-family semantic fault planting during landing review) and deleted `5,225` lines of mutation-list wrappers.

## 2. Prebuilt Windows x86-64 release `.exe` binaries via `x86_64-pc-windows-gnu` containers

Building from source with `cargo install` on `x86_64-pc-windows-msvc` is Tier 1 — tested natively on dedicated Windows 11 hardware and MSVC + GNU CI, with Microsoft x64 `.pdata`/`.xdata` SEH unwind tables emitted for all stack-adjusting assembly frames.

For **prebuilt GitHub Release `.exe` binaries** (`git-bolt`, `b3sum`, `jj-bolt`), we cross-compile `x86_64-pc-windows-gnu` inside a hash-pinned open-source Linux container (`--remap-path-prefix`, `SOURCE_DATE_EPOCH=0`, `-C link-arg=-Wl,--no-insert-timestamp`):

1. **Cross-host byte reproducibility:** Hash-pinned open-source Linux containers (pinned base digest, pinned `mingw-w64`, pinned `rustc`) produce bit-for-bit identical `.exe` binaries across Linux, macOS, and Windows rebuilds — verified automatically by two independent CI builders on every release tag. Proprietary Visual Studio Build Tools (`cl.exe`, `link.exe`, UCRT/VCRuntime `.lib`s) cannot be redistributed in a public container and drift across hosted runner updates.
2. **Minimal auditable build path:** Because SSF crates have zero C build dependencies (`core::arch::global_asm!`), `mingw-w64` contributes only tiny open-source CRT startup objects (`crt2.o`) and Windows OS import stubs; shipped `.exe` binaries link statically against GCC support libs and depend solely on built-in Windows OS DLLs (`KERNEL32.dll`, `ntdll.dll`, `msvcrt.dll`, `bcrypt.dll`, `ADVAPI32.dll`) with no VC++ Redistributable or MinGW DLLs required.
3. **Straightforward forensic inspection:** Anyone on Linux, macOS, or Windows can rebuild and verify a release `.exe` from its digest-bound tag with one container command and inspect it with standard open-source PE/COFF tools (`llvm-readobj`, `objdump`, `diffoscope`).

## 3. Empirical compiler and Clippy lint policy

Our [Chapter 4 lint policy](../manual/04-compiler-checks-and-lints.md) rests on three primary sources:

- **RustSec advisory corpus:** Out of `1,621` advisories in [`rustsec/advisory-db`](https://github.com/rustsec/advisory-db) (`1,320` security and unsoundness advisories excluding `unmaintained` and `notice`), `504` (`38.2%`) involve memory safety or soundness (overlapping categories: `316` memory corruption, `114` memory exposure, `69` thread-safety, `245` soundness). Only `3 / 1,320` (`~0.2%`) stemmed from truncating integer casts — `RUSTSEC-2024-0363` (`sqlx`), `RUSTSEC-2024-0365` (`diesel`), and `RUSTSEC-2026-0069` (`hpke-rs`) — all at external wire-protocol length-encoding boundaries. `0 / 1,320` involved `print_stdout`/`print_stderr`.
- **Published empirical studies:**
  - Xu et al. (ACM TOSEM 2021, [`arXiv:2003.03296`](https://arxiv.org/abs/2003.03296)): `185 / 186` (`99.5%`) Rust memory-safety bugs required `unsafe` code.
  - Evans et al. (ICSE 2020, [`arXiv:2007.00752`](https://arxiv.org/abs/2007.00752)): `>50%` of crates inherit `unsafe` transitively through dependencies.
  - Sadowski et al. (CACM 2018, [Google static-analysis study](https://research.google/pubs/lessons-from-building-static-analysis-tools-at-google/)): engineers fixed only `16%` of `3,954` FindBugs warnings; Google restricts build-breaking checks to ~0% false-positive correctness bugs and retires non-blocking hints above `10%` effective false positives.
  - ICSE-Companion 2024 ([`arXiv:2310.11738`](https://arxiv.org/abs/2310.11738)): across `94,715` crates (`374M` LOC), `>50%` of `8.1M` Clippy warnings came from one pedantic style lint and developer agreement on `clippy::complexity` was `18%`.
  - Habib & Pradel (ASE 2018, DOI `10.1145/3238147.3238213`): three static bug detectors combined caught `27 / 594` (`4.5%`) real-world bugs across `15` projects.
- **Internal observations:**
  - Global `cast_possible_truncation` flagged `3` already-guarded casts in `git-bolt-app#26` (all `3` dead error branches reverted in `#27`) and caused `95` lines of cast churn in `BLAKE3` `69dfdccc` (introducing `.to_le_bytes()[0]` truncation disguises, reverted in `BLAKE3#683`).
  - Standalone Clippy style/complexity/perf CI breakages (`git-bolt` `2b5a4c6`, `blincs` `d5d3bd6`) created toolchain-upgrade churn without catching defects.
  - Raw source-count ratchets (`counts.py` caps on `debug_assert!`, `Drop`, lines, `cfg`) triggered Goodhart workarounds and conflicted with RAII guards (`BLAKE3#682`).

## 4. Lean CI: CodeQL and heavy release containers

- **Rust CodeQL disabled on Rust crates:** Produced zero real catches across six Rust repositories while flagging test-vector code; superseded by `#![forbid(unsafe_code)]`, `rustc`/`clippy::correctness`, `cargo-deny`/`cargo-vet`, and high-reasoning pre-registered audits.
- **External-mirror containers off per-PR CI:** Hash-pinned external-mirror containers (such as `snapshot.ubuntu.com`) run on release tags, weekly schedules, and manual dispatch rather than coupling routine PR CI to third-party mirror uptime.
