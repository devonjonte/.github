# Servil Software Factory Manual — Chapter 4: Compiler Checks and Lints

Static checks should protect real users from real risks, not perform quality theatre.

A build-breaking lint has a real cost: false positives train authors to add dead branches, silence warnings, or invent ugly Goodhart workarounds that disguise the original pattern without making it safer. Conversely, a few language-level compiler boundaries eliminate entire classes of catastrophic bugs at near-zero false-positive cost.

Servil applies one rule borrowed from Google's ten-year empirical static-analysis study: **break the build only on near-zero-false-positive correctness and memory-safety checks; never gate CI on style opinions, raw source-count ratchets, or high-false-positive heuristic lints.**

---

## 1. The Standard Policy (`Cargo.toml`)

Every Rust repository in Servil Software Factory keeps its compiler and Clippy policy in one manifest table:

```toml
# For safe crates (no unsafe code):
[lints.rust]
unsafe_code = "forbid"
unused_must_use = "deny"
unreachable_patterns = "deny"

[lints.clippy]
all = { level = "allow", priority = -1 }
correctness = "deny"
```

Crates that legitimately contain audited `unsafe` FFI or hardware intrinsics (such as `blake3-servil-core`, `blake3-servil`, and `b3sum`) replace `unsafe_code = "forbid"` with `unsafe_op_in_unsafe_fn = "deny"` and pair it with `tools/unsafe_reasons.py` (requiring a proximal `// Sound:` comment on every shipped `unsafe` block and `// Debug-only:` on every shipped `debug_assert!`). Crates with a single narrow syscall wrapper (root `blincs`) use `unsafe_code = "deny"` in the root crate and `#![forbid(unsafe_code)]` in the standalone verifier (`blincs-verify`).

Because `all = { level = "allow", priority = -1 }` sits at lower priority than `correctness = "deny"`, running `cargo clippy --all-targets --locked -- -D warnings` in CI enforces every `rustc` warning and every `clippy::correctness` check while preventing Rust toolchain upgrades from breaking CI over `clippy::style`, `clippy::complexity`, or `clippy::perf` opinions (such as `needless_range_loop`, `needless_bool`, or `too_many_arguments`).

### What we explicitly do **not** gate on

- **No `clippy::style`, `clippy::complexity`, `clippy::perf`, or `clippy::suspicious` build-breakers.**
- **No global `clippy::cast_possible_truncation`, `cast_sign_loss`, or `cast_possible_wrap` gates.** Narrowing casts at external input or wire-protocol boundaries are checked by explicit boundary types, checked conversions, and tests — not by forcing `.unwrap()` or `.to_le_bytes()[0]` disguises on compile-time constants and already-bounded lengths.
- **No `clippy::print_stdout` / `clippy::print_stderr` gates.** CLI output and broken-pipe behavior are verified directly by behavioral tests and planted-fault controls (such as `b3sum`'s `tools/b3sum_controls.py`).
- **No `counts.py` raw source-count ratchets.** Raw caps on `debug_assert!`, `Drop`, lines, or `cfg` conditions invite Goodhart's Law and conflict with RAII guards ([`BLAKE3#682`](https://github.com/servil-software-factory/BLAKE3/pull/682)).

---

## 2. Empirical Evidence Behind This Policy

We reviewed three primary sources: (1) all **1,621** advisories in [`rustsec/advisory-db`](https://github.com/rustsec/advisory-db) (**1,320** security and unsoundness advisories after excluding `unmaintained` and `notice`), (2) peer-reviewed empirical software-engineering studies, and (3) the complete git history of our own eight Rust repositories.

### A. Why `#![forbid(unsafe_code)]` and `clippy::correctness` stay hard errors

| Mechanism | Empirical Evidence |
|---|---|
| `#![forbid(unsafe_code)]` (`rustc`) | **504 / 1,320 (38.2%)** of [`rustsec/advisory-db`](https://github.com/rustsec/advisory-db) security and unsoundness advisories are memory corruption (`316`), memory exposure (`114`), thread-safety (`69`), or soundness (`245`) defects. Manual analysis of **186** Rust memory-safety CVEs and bug reports in Xu et al. (ACM TOSEM 2021, *Memory-Safety Challenge Considered Solved? An In-Depth Study with All Rust CVEs*, [`arXiv:2003.03296`](https://arxiv.org/abs/2003.03296), DOI `10.1145/3466642`) proved **185 / 186 (99.5%) required `unsafe` code** (the sole exception was one `rustc` compiler lifetime bug). Because Evans et al. (ICSE 2020, *Is Rust Used Safely by Software Developers?*, [`arXiv:2007.00752`](https://arxiv.org/abs/2007.00752), DOI `10.1145/3377811.3380413`) showed `>50%` of crates still inherit `unsafe` transitively, we pair `#![forbid(unsafe_code)]` with zero or minimal dependencies ([Chapter 3](03-supply-chain.md)). |
| `rustc` correctness checks + `clippy::correctness` | Google's ten-year production study across FindBugs, Clang, Error Prone, and Tricorder — Sadowski et al. (CACM 2018, *Lessons from Building Static Analysis Tools at Google*, [Google Research](https://research.google/pubs/lessons-from-building-static-analysis-tools-at-google/) / [PDF](https://storage.googleapis.com/gweb-research2023-media/pubtools/4365.pdf), DOI `10.1145/3188720`) — found that FindBugs failed in practice (during Google's 2009 Fixit, engineers reviewed `3,954` warnings and fixed only **16%**) and established Google's empirical rule: **build-breaking checks must have ~0% false positives and report real correctness bugs only, never style or best practices** (with even non-blocking code-review hints retired above **10% effective false positives**). Real Rust example: [`RUSTSEC-2024-0018`](https://rustsec.org/advisories/RUSTSEC-2024-0018.html) (`crayon` instant UB via `std::mem::uninitialized`), where Clippy warned and the author silenced the warning. |

### B. Why global `cast_possible_truncation` was retired despite rare real CVEs

- **Real bugs exist, but are narrow (~0.2% of RustSec):** Across all `1,320` security and unsoundness advisories in [`rustsec/advisory-db`](https://github.com/rustsec/advisory-db), **3** clear vulnerabilities stemmed from truncating integer casts — [`RUSTSEC-2024-0363`](https://rustsec.org/advisories/RUSTSEC-2024-0363.html) (`sqlx`) and [`RUSTSEC-2024-0365`](https://rustsec.org/advisories/RUSTSEC-2024-0365.html) (`diesel`, DEF CON 32 binary-protocol SQL injection from >4 GiB `as u32` length-prefix truncation) plus [`RUSTSEC-2026-0069`](https://rustsec.org/advisories/RUSTSEC-2026-0069.html) (`hpke-rs`, RFC 9180 `as u16` KDF length truncation). All three lived at external wire-protocol length-encoding boundaries.
- **In our own repositories, global gating had a ~99% false-positive rate and caused Goodhart workarounds:**
  - Enabling `cast_possible_truncation = "forbid"` in [`git-bolt-app#26`](https://github.com/servil-software-factory/git-bolt-app/pull/26) flagged 3 casts in `src/github/http.rs`. Primary-source inspection showed **0 / 3 were reachable bugs** (two were already guarded right above by `len > MAX_RESPONSE_BYTES` where `MAX_RESPONSE_BYTES = 16 MiB`, and one was a DNS address list length); we reverted all three dead error branches in [`git-bolt-app#27`](https://github.com/servil-software-factory/git-bolt-app/pull/27).
  - Enabling `cast_possible_truncation = "deny"` across five crates in [`BLAKE3` `69dfdccc`](https://github.com/servil-software-factory/BLAKE3/commit/69dfdccc0e0e371631345d09048d4c1ee515776d) caused **95 lines of cast churn**, almost all false positives on compile-time constants (`u8::try_from(BLOCK_LEN).unwrap()` for `64`), bounded lengths, or 64-bit-only code — and immediately triggered Goodhart's Law, pushing authors to disguise silent truncation as `.to_le_bytes()[0]` wrappers (later removed in [`BLAKE3#683`](https://github.com/servil-software-factory/BLAKE3/pull/683)).

### C. Why Clippy style/complexity/perf `-D warnings` and `print_*` gates were retired

- **Our own bug ledger:** Across **43 `fix*` commits** in our repositories (`BLAKE3`, `git-bolt`, `b3sum`, `jj-bolt`, `blincs`, `git-bolt-app`, Nov–Dec 2026), **0 / 43** real bugs were caught by Clippy. Every standalone Clippy-fix commit in our history was style or toolchain-upgrade churn: [`git-bolt` `2b5a4c6`](https://github.com/servil-software-factory/git-bolt/commit/2b5a4c64f08d4850c51c912f8b920e6a1e656305) (`needless_bool` on Windows), [`blincs` `d5d3bd6`](https://github.com/servil-software-factory/blincs/commit/d5d3bd678ec7ac2030ae3063b88ae8169d6c95eb) (Rust 1.100 breaking CI on `needless_range_loop`), and `git-bolt-app` `too_many_arguments` churn.
- **Ecosystem scale:** An empirical study of **94,715 crates on crates.io (374M LOC)** (ICSE-Companion 2024, *Unleashing the Power of Clippy in Real-World Rust Projects*, [`arXiv:2310.11738`](https://arxiv.org/abs/2310.11738), DOI `10.1145/3639478.3643096`) measured `8,095,259` Clippy warnings where **`>50%` came from one pedantic style lint** (`default_numeric_fallback`) and **`>80%` from the top 5**; in their developer survey, **58%** used Clippy primarily for idiomatic style, **68%** kept it at `warn` (only **16%** `deny`), and developer agreement on `clippy::complexity` was **18%**.
- **Static detectors miss most real bugs:** Habib & Pradel (ASE 2018, *How Many of All Bugs Do We Find? A Study of Static Bug Detectors*, [PDF](https://software-lab.org/publications/ase2018_static_bug_detectors_study.pdf), DOI `10.1145/3238147.3238213`) ran Error Prone, Infer, and SpotBugs across **594 real-world bugs in 15 projects** and found that all three combined caught only **27 unique bugs (4.5%)**, missing **95.5%** because real bugs are overwhelmingly domain-specific logic errors.
- **`print_stdout` / `print_stderr`:** **0 / 1,320** advisories in `rustsec/advisory-db`.

---

## 3. Where Real Assurance Effort Goes Instead

Since linters catch at most a narrow syntactic slice of bugs, we invest engineering and CI budget in mechanisms that empirically caught our real defects:

1. **Stateful types, checked constructors, and RAII guards** ([Chapter 1](01-philosophy.md)) — validated by our 12-run blinded before/after `BLAKE3` audit experiment (`168 -> 29` findings, `0` memory-safety findings).
2. **Machine-checked formal proofs** (Lean 4 specs and Z3 machine-code proofs over assembled kernels).
3. **Differential tests, Shuttle concurrency model checking, and `PROT_NONE` guard-page allocators.**
4. **Causal Testing (`cargo-causal`) and handcrafted planted-fault controls (`controls.py`)** ([Chapter 2](02-causal-testing.md)).
5. **Independent cross-family AI reviews and high-reasoning pre-release audits** calibrated on real defect trees.

---

*Related chapters:* [Chapter 1: Philosophy, Strategy, Style](01-philosophy.md) · [Chapter 2: Causal Testing](02-causal-testing.md) · [Chapter 3: Supply-Chain Defenses](03-supply-chain.md) · [Chapter 5: Pre-Registered & Published Pre-Release Audits](05-preregistered-audits.md) · [Organization Profile & Official Standards](../profile/README.md)
