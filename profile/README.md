# Servil Software Factory

**We build software that serves its users reliably and loyally.**

That is easy to say and hard to do. This page explains how we do it, which projects are ready to depend on today, and which are still experiments.

*New here? Start with the **Servil Software Factory Manual**: **[Chapter 1: Philosophy, Strategy, Style](../manual/01-philosophy.md)**, **[Chapter 2: Causal Testing](../manual/02-causal-testing.md)**, **[Chapter 3: Supply-Chain Defenses](../manual/03-supply-chain.md)**, **[Chapter 4: Compiler Checks and Lints](../manual/04-compiler-checks-and-lints.md)**, and **[Chapter 5: Pre-Registered & Published Pre-Release Audits](../manual/05-preregistered-audits.md)**.*

### Which project should I look at?

- **Fast, verified BLAKE3 hashing in Rust** → [`BLAKE3-Servil`](https://github.com/servil-software-factory/BLAKE3) (library crates) or [`b3sum`](https://github.com/servil-software-factory/b3sum) (CLI).
- **BLAKE3 integrity for Git and Jujutsu history** → [`git-bolt`](https://github.com/servil-software-factory/git-bolt) (Official `1.x`) and [`jj-bolt`](https://github.com/servil-software-factory/jj-bolt) (Pre-1.0 Candidate).
- **Stateless post-quantum signatures on BLAKE3** → [`BLINCS`](https://github.com/servil-software-factory/blincs) (Pre-1.0 Candidate).
- **Benchmark methodology and raw numbers** → [`bench-hashes`](https://github.com/servil-software-factory/bench-hashes).
- **Causal Testing as a Cargo plugin** → [`cargo-causal`](https://github.com/servil-software-factory/cargo-causal) (experimental).
- **Research prototypes and bindings** → see **Experimental Projects** below.

See **Project Status** below for which projects are Official (`1.x`) and which are pre-1.0 or experimental.

---

## Our Values and Principles

Software called *servil* exists for one purpose: to serve the person running it — never an advertiser, never an unverified dependency chain, never its authors' convenience at the user's expense. Five principles govern every Official project we ship:

1. **Loyalty to the user.** Minimize what the user has to rely on. Keep dependency trees tiny, prefer small owned code over sprawling third-party stacks, verify every build input by cryptographic hash rather than HTTPS alone, and ship reproducible artifacts anyone can rebuild and check byte-for-byte.
2. **Reliability by construction, not by hope.** Make invalid states unrepresentable in the type system; keep critical invariant checks active in release builds; fail closed rather than return a wrong answer; prove critical kernels mechanically; verify causality between code and tests with **Causal Testing** (tests that provably fail on the exact change they claim to cover) and handcrafted planted-fault controls; and produce machine-checked proofs (Lean 4, Z3) wherever we can. A proof links code to a *spec*, so we write the spec first, keep it standalone, state its assumptions, and check it against a second implementation (see the Manual, [Chapter 1: Formal verification](../manual/01-philosophy.md#formal-verification-prove-what-we-can--and-get-the-spec-right)).
3. **Radical honesty.** Say plainly what our checks cover *and* what remains outside them. Disclose openly that our code is written primarily by AI agents under human direction and release approval, and never imply an independent human security audit where none has been done. Never hide a slowdown. When a serious bug gets past us, publish a frank after-action report explaining what broke and what structural check stops it from happening again.
4. **Evidence over claims.** Gate every commit mechanically on its exact SHA, never by memory. Measure performance on quiet, dedicated native hardware, with fresh link layouts and every cell judged at once; a virtual machine's timing is best-effort and never decides a landing or a release. Calibrate our AI security auditors by measuring their actual recall on real bugs of ours before relying on them for a release.
5. **Clear boundaries.** Classify every supported platform as **Tier 1 (Proved & Native-Tuned)** or **Tier 2 (Proved & CI/Emulated-Tested, Best-Effort Speed)** — holding both tiers to the exact same formal-proof, testing, and audit bar, while stating plainly where native hardware tuning applies — and refuse unlisted targets clearly at build time. Tell users plainly which software we are fully committed to supporting (**Official**, starting at `1.0`), which repositories exist to verify it (**Infrastructure**), and which are unfinished experiments (**Experimental**).

### Platform Support Tiers

| Tier | Correctness & Assurance Bar | Performance Plan | Honest Boundary |
|---|---|---|---|
| **Tier 1 — Proved & Native-Tuned** | Machine-checked formal proofs of assembly kernels, native hardware test suites, Causal Testing, cross-family reviews and audits, reproducible releases (including reproducible CLI binaries for every Tier 1 OS — using hash-pinned open-source Linux containers and `x86_64-pc-windows-gnu` for prebuilt Windows `.exe` artifacts per [Manual Chapter 1](../manual/01-philosophy.md#reproducible-release-binaries-across-tier-1-platforms-including-windows-x86-64)). | Tuned and A/B regression-gated on quiet, dedicated native hardware (`bench-hashes`, `cells` gate). | Covers the native CPUs in our fleet (x86-64 Linux, Windows x86-64, and AArch64 Linux/macOS, plus bare-metal `*-unknown-none` sharing those exact kernels). |
| **Tier 2 — Proved & CI/Emulated-Tested, Best-Effort Speed** | **Identical to Tier 1:** machine-checked formal proofs of every assembly kernel, instruction-model cross-checks against the official ISA reference simulator (e.g., Sail) and QEMU where emulated, full CI/emulated test suites, Causal Testing, and independent cross-family audits. | **Best-effort speed:** clean, simple, register-resident assembly (or our existing proved kernels bridged cleanly across OS ABIs); no native timing claims and no `cells` gate. | Currently covers **Windows/x86-64** (`x86_64-pc-windows-msvc`, `x86_64-pc-windows-gnu`, plus build-verified Windows/AArch64 `aarch64-pc-windows-msvc`/`gnu`), **64-bit RISC-V** (`riscv64gc-unknown-linux-gnu`, `riscv64gc-unknown-none-elf`), and **Arm Cortex-M** (`thumbv8m.main-none-eabi`, `thumbv8m.main-none-eabihf`). Without dedicated native tuning hardware, silicon-specific errata, microarchitectural stalls, and board/OS-specific quirks rely on hardware reports from users. |

---

## Project Status

### Official (Supported) Projects

We reserve Official status — our full commitment to long-term bug and security support — for projects that have reached **`1.0`** and satisfy every standard in this document.

| Project | Repository | Ships | Current release | Notes |
|---|---|---|---|---|
| **git-bolt** | [`servil-software-factory/git-bolt`](https://github.com/servil-software-factory/git-bolt) | `git-bolt` (`git bolt` CLI) | `2.0.0` | **Our first Official project.** Zero-mutation 256-bit BLAKE3 integrity for Git: read-only local Notebook, signed `Bolt-Tree`/`Bolt-Commit` anchor tags, and Dependabot-safe `.bolt/policy` + `.bolt/pins.lock` workflow pin verification, with optional `--stamp-commits` per-commit headers (`unsafe_code = "forbid"`, single runtime dependency `blake3-servil-core`). The `git-bolt-blake3-v1` format and `1.x` Rust library API remain 100% compatible; the canonical core is Lean-proved with Rust↔Lean differential conformance, parsers are fuzz-tested with 20 planted-fault controls, and two pre-registered three-family AI security audits are published with unedited raw transcripts. Released under digest-bound tag [`v2.0.0+blake3-929b0f75...`](https://github.com/servil-software-factory/git-bolt/releases/tag/v2.0.0%2Bblake3-929b0f7553d6b4df867bf0203964b54a742fc7328d7d06317cd391e39277bab0) (with reproducible `.crate` on crates.io and pre-built Linux x86-64/aarch64, macOS arm64, and Windows x86-64 binaries, plus drop-in reusable CI verification and `/bolt-merge` GitHub Actions workflows). |

### Pre-1.0 Candidates (Path to Official)

Projects actively running our Factory practices, gates, security reporting, and reproducible releases while APIs and supply-chain hardening finish ahead of `1.0`:

*This page is kept honest mechanically: [`tools/check_status_page.py`](../tools/check_status_page.py) runs weekly (`.github/workflows/check-status-page.yml`) and fails if a stated release below disagrees with crates.io, or if a linked repository is missing, private, or undescribed. Fix the page (or the release) when it fails — do not silence it.*

| Project | Repository | Ships | Current release | Notes |
|---|---|---|---|---|
| **BLAKE3-Servil** | [`servil-software-factory/BLAKE3`](https://github.com/servil-software-factory/BLAKE3) | `blake3-servil-core`, `blake3-servil`, `blake3-servil-version` | `0.20.0` (pre-1.0) | First candidate for Official status at `1.0`. It is where the practices below come from, and it runs most of them today: `SECURITY.md`, `QUALITY.md`, mechanical landing gates, **Causal Testing** (fast red→green split checks plus cross-family semantic fault planting), machine-checked kernel proofs, reproducible releases, public after-action reports, hash-pinned CI inputs, **zero third-party runtime dependencies in shipped library crates**, **zero C compiler build dependency (`global_asm!`, `#487`)**, `cargo-deny`/`cargo-vet` gating with explicit `agent-safe-to-deploy`/`agent-safe-to-run` criteria (`#479`), cross-family landing review on shipped code (Rule 2), and the `#499` stateful-type & defense-in-depth rollout (validated by a 12-run blinded before/after GPT Astra audit that cut findings **82.7%**, `168 → 29`, with `0` memory-safety findings and `76 → 0` across Tree, Batch, and concurrent `Pipeline`). Pre-1.0 APIs may still change between minor versions. |
| **b3sum** | [`servil-software-factory/b3sum`](https://github.com/servil-software-factory/b3sum) | `b3sums` (`b3sum` CLI) and reproducible Linux & Windows binaries | [`0.17.0`](https://github.com/servil-software-factory/b3sum/releases/tag/v0.17.0%2Bblake3-7e52ee29f7c7cc6ccd218cda33640a2c93c5a82d91e66e4c922f98a13f6c4eaa) (pre-1.0) | Split out of `BLAKE3` into its own repository so the CLI and libraries evolve and release cleanly; depends on `blake3-servil 0.20.0`, supports Tier 1 Linux, macOS, and Windows x86-64 (parallel Win32 I/O, no file-mapping locks), and ships reproducible static Linux and Windows `.exe` binaries alongside crates.io releases. |
| **BLINCS** | [`servil-software-factory/blincs`](https://github.com/servil-software-factory/blincs) | `blincs`, `blincs-verify` (`#![no_std]` verifier) | `pre-1.0` (unreleased) | Stateless post-quantum signature scheme on BLAKE3 (`BLINCS`, `PID = 0x63`: `[7,8,16]` hypertree + FORS `16×2^10`, 6,520 B signatures, `#![forbid(unsafe_code)]` standalone `#![no_std]` verifier, deterministic signing with fault-injection hardening). Active pre-1.0 candidate on the path to `1.0` (`SECURITY.md`, `QUALITY.md`, cross-family simplicity & security audits); pre-1.0 APIs and parameters may still change before `1.0`. *(Repository was named `signet` until December 7, 2026.)* |
| **jj-bolt** | [`servil-software-factory/jj-bolt`](https://github.com/servil-software-factory/jj-bolt) | `jj-bolt`, `jj-bolt-git` CLI | `0.1.0` (pre-1.0) | Transparent, zero-friction 256-bit BLAKE3 integrity for Jujutsu (`jj`), 100% wire-compatible with Official `git-bolt`'s frozen `git-bolt-blake3-v1` format (`#![forbid(unsafe_code)]`, single runtime dependency `git-bolt 1.3.0`, reproducible Linux/macOS/Windows binaries). Released under digest-bound tag [`v0.1.0+blake3-fd80a65f...`](https://github.com/servil-software-factory/jj-bolt/releases/tag/v0.1.0%2Bblake3-fd80a65fa2671f835e27166fffa66f9b0f54319e34937f1156b0adbda5ac25f6); active pre-1.0 candidate on the path to `1.0`. |
| **git-bolt-app** | [`servil-software-factory/git-bolt-app`](https://github.com/servil-software-factory/git-bolt-app) | `git-bolt-app` binary and Docker image | `0.1.0` (pre-1.0) | Standalone `#![forbid(unsafe_code)]` Rust GitHub App enforcing Official `git-bolt` BLAKE3 commitments on every PR commit (and optional `/bolt-merge` stamping), linking `git-bolt 1.3.0` directly as a library. Released under digest-bound tag [`v0.1.0+blake3-2d55721b...`](https://github.com/servil-software-factory/git-bolt-app/releases/tag/v0.1.0%2Bblake3-2d55721bbab2591f1ac34972852beab524d7aff300c5b17ce8c950d4773b9dd4); active pre-1.0 candidate on the path to `1.0`. |

### Infrastructure

Public repositories that exist to test, benchmark, and verify our projects. They are public so skeptical users can audit our methodology and raw results. They are not supported end-user products (best-effort fixes, no security support commitment):

- **[`servil-software-factory/bench-hashes`](https://github.com/servil-software-factory/bench-hashes)** — Cross-machine hash benchmarking suite and published performance maps used to verify BLAKE3-Servil's speed claims and run A/B regression checks.

- **[`servil-software-factory/bench-sigs`](https://github.com/servil-software-factory/bench-sigs)** — Cross-machine post-quantum signature benchmarking suite and interactive Pareto trade-off maps ([live page](https://servil-software-factory.github.io/bench-sigs/)) comparing BLINCS against ML-DSA, SLH-DSA, Falcon, FAEST, Ed25519, and ECDSA on native hardware.

- **[`servil-software-factory/hash-function-survey`](https://github.com/servil-software-factory/hash-function-survey)** — Interactive web page and Typst PDF of *Lessons from the History of Attacks on Secure Hash Functions* ([live page](https://servil-software-factory.github.io/hash-function-survey/)).

### Experimental Projects (Not Supported)

Research prototypes, libraries, and tools under exploration. **We do not commit to bug fixes, security response, API stability, or continued maintenance for experimental projects.** They may change incompatibly or be abandoned without notice. Do not rely on them to protect anything of value until they are promoted to Official.

| Project | Repository | What it is | Notes |
|---|---|---|---|
| **BLINCS-48-X reference** | [`servil-software-factory/blincs-48x-reference`](https://github.com/servil-software-factory/blincs-48x-reference) | The earlier `BLINCS-48-X` specification, teaching Rust reference, Lean 4 proofs, and security reductions paper; the repository was named `blincs` until December 7, 2026 | Experimental specification and proofs. |
| **terraform-provider-gitbolt** | [`servil-software-factory/terraform-provider-gitbolt`](https://github.com/servil-software-factory/terraform-provider-gitbolt) | Terraform and OpenTofu Protocol v6 provider implementing `git-bolt-blake3-v1` verification and digest-bound identifiers (`<ref>+blake3-<64-hex>`) | Pre-1.0 experimental; pure-Go `blake3` + `git-bolt-blake3-v1` verified against `vectors/v1.json` and real OpenTofu E2E tests. |
| **git-signet** | [`servil-software-factory/git-signet`](https://github.com/servil-software-factory/git-signet) | Invisible BLAKE3 tree/history binding and optional self-authenticating BLINCS signet IDs for Git | Pre-1.0 experimental. |
| **hashset** | [`servil-software-factory/hashset`](https://github.com/servil-software-factory/hashset) | Compact, canonical, permissionlessly extensible multi-hash string format (English and Lean 4 specs with Python reference) | Experimental format and reference. |
| **blake3-servil-c** | [`servil-software-factory/blake3-servil-c`](https://github.com/servil-software-factory/blake3-servil-c) | C API (`b3.h`) wrapper over `blake3-servil` | Split out of `BLAKE3` as an unsupported experimental/deprecated binding so the core Rust repository carries no unused C FFI surface. |
| **Sigil** | [`johnservil/sigil`](https://github.com/johnservil/sigil) | Compact multi-script glyph encoding (`sigilcode`) for hashes and bytes | `0.2.0` (hex-prefixed) is released on trial to fix 0.1's Unicode 15.1 Cham line-break flaw. Experimental standalone format/CLI (no longer shipped in `b3sums`). |
| **Ode** | [`samshackleton-tech/ode`](https://github.com/samshackleton-tech/ode) | Research prototype for proof-carrying native code (binary + short contract + machine-checkable proof) | Early research prototype. |
| **cargo-causal** | [`servil-software-factory/cargo-causal`](https://github.com/servil-software-factory/cargo-causal) | Standalone zero-dependency Cargo plugin for **Causal Testing** (Rust-aware `#[cfg(test)]`/doctest diff splitting, multi-manifest sub-crate targeting, fast red→green verification, `--json` and `--github-step-summary`) | Pre-1.0 experimental (dogfooded across SSF repos); `#![forbid(unsafe_code)]`; design in [Chapter 2: Causal Testing](../manual/02-causal-testing.md). |

*(Internal workflow forks such as `johnservil/pi`, plus writings and talks, are not Servil Software Factory products.)*

---

## How We Build Official Projects

Our engineering standards — stateful types, simplicity and deletion, dedicated cross-family **Simplicity Audits** alongside pre-registered and published security audits, Causal Testing, empirical compiler checks, mechanical SHA-pinned landing gates, cross-family AI reviews, zero-dependency supply-chain hardening, formal kernel proofs, and reproducible releases — live in one place: the **Servil Software Factory Manual** ([Chapter 1: Philosophy, Strategy, Style](../manual/01-philosophy.md), [Chapter 2: Causal Testing](../manual/02-causal-testing.md), [Chapter 3: Supply-Chain Defenses](../manual/03-supply-chain.md), [Chapter 4: Compiler Checks and Lints](../manual/04-compiler-checks-and-lints.md), [Chapter 5: Pre-Registered & Published Pre-Release Audits](../manual/05-preregistered-audits.md)), alongside `BLAKE3-Servil`'s [`QUALITY.md`](https://github.com/servil-software-factory/BLAKE3/blob/main/QUALITY.md), [`CONTRIBUTING.md`](https://github.com/servil-software-factory/BLAKE3/blob/main/CONTRIBUTING.md), and [`docs/quality-manual.md`](https://github.com/servil-software-factory/BLAKE3/blob/main/docs/quality-manual.md).

---

## What We Promise Users — and What We Do Not

### How we announce every Servil Software Factory release

These three standards apply to every public release announcement (GitHub Release, X, and Bluesky) across Servil Software Factory repositories:

1. **Include a benchmark chart image — when performance is interesting and important for the release.** For projects and releases where speed matters to users (such as `BLAKE3-Servil` or `b3sum`), ship native-hardware results measured with reproducible methodology (median of interleaved rounds), linked to the benchmark script, the raw results, and the published `bench-hashes` maps. Every chart linked from the README or release notes must be fresh for the version being announced: regenerate it from current-version measurements (or explicitly re-verify it against them) and check its provenance (version, machine, date) before posting — a chart produced from an older version's data is stale and must not ship. *Scope notes:* do **not** bolt a meaningless overhead chart onto releases where performance is not the story (such as `git-bolt`, specifications, or format docs) — keep those announcements focused on what matters to users. An urgent security fix or yank is announced immediately, and any chart follows later; a performance-relevant project releasing a no-perf-change update may reuse its current chart with date and versions named.
2. **Include the digest-bound-tag URL.** Link the full GitHub URL containing the release's digest-bound tag itself (for example `https://github.com/servil-software-factory/b3sum/releases/tag/v0.12.0%2Bblake3-<64-hex>`), never just the bare version number, so the link a reader clicks carries the 256-bit BLAKE3 commit identity.
3. **Run an independent language-editing pass — and ask it the real question without poisoning the prompt.** We draft announcement copy, then have a fresh-context editor (a different model family than the drafter, given no insider context) answer, in so many words: **"Does this tell the important story, in a way that is meaningful to the target audience, in a way that is interesting and memorable?"** Run separate passes for short social posts (X/Bluesky) versus long-form GitHub Release leads, and never put technical implementation details under "strict requirements" (provide only audience, mechanical URL/character caps, the draft, and optional plain-English facts explicitly marked *"cut everything that does not serve the one main story"*). If the answer is no, the editor rewrites rather than polishes, and the drafter does not quietly re-edit the result afterward (any author change after the pass goes back through it; if the output still reads like jargon soup, fix the prompt and re-run the editor, recording the prompt path in the editorial receipt). Ambiguous phrasing, unexplained jargon, and platform character limits are checked at the same time. *Scope note:* an urgent safety advisory goes out immediately in plain factual form, with the editing pass applied to its follow-up summary.

### For Official (`1.0+`) projects, we promise:
1. **Active bug and security response for the latest release:** private vulnerability reporting via GitHub Security Advisories (`SECURITY.md`), fixes for confirmed vulnerabilities, public advisories, crate yanks where unsafe, and frank public after-action reports for serious released defects.
2. **Verifiable commits and digest-bound tags:** every commit across all Servil Software Factory repositories carries verified 256-bit BLAKE3 integrity headers (`git-bolt`, mandatory for all users via org ruleset `git-bolt-pr-enforcement`), and every Git tag — when possible — carries the target commit's canonical `git-bolt` 256-bit BLAKE3 hash (`<prefix>+blake3-<64-hex>`, enforced organization-wide with zero bypasses by `git-bolt-digest-bound-tags` and cryptographically verified in CI via `verify-bolt-tag.yml`) so every release artifact and tagged snapshot can be rebuilt and verified byte-for-byte.
3. **Honest boundaries:** `QUALITY.md` states what our checks cover *and* what they do not, including supported platforms, whether any human security audit has occurred, and any known slowdowns in `CHANGELOG.md`.
4. **Semver discipline:** no breaking API changes within a `1.x` major version; every user-visible change documented in `CHANGELOG.md`.
5. **No silent abandonment:** if an Official project is ever retired or demoted, we will mark it plainly in its README, release notes, and package registry.

### We explicitly do NOT promise:
- **No bug-free guarantee, and no implied independent human security audit** (unless a project's `QUALITY.md` explicitly names one).
- **No backports to older releases** (support covers the latest release only).
- **No support commitment for Experimental projects, Infrastructure repos, or pre-1.0 candidates** (pre-1.0 candidates like `BLAKE3-Servil 0.20.0`, `b3sum`, `BLINCS`, and `jj-bolt` still receive active security fixes and advisories as we work toward `1.0`, while APIs may still change).
- **No support for unlisted platforms** (we refuse unsupported builds rather than shipping untested targets).
- **No contractual clock-time SLA:** we respond promptly on a best-effort basis.

---

## Promotion Checklist: Experimental / Pre-1.0 → Official (`1.0`)

A project is promoted to Official only by explicit decision of the organization owner (Zooko) at `1.0`, once all of the following are in place:

1. Stable `1.0` API surface (no experimental dependencies or unstable flags exposed without clear separation).
2. `README.md` states scope, supported platforms, and AI authorship under human direction, and links to this standard.
3. `CONTRIBUTING.md` leads with these values and practices and documents the project's gates.
4. `QUALITY.md` documents every verification layer, what remains outside it, and reproduction commands.
5. `SECURITY.md` enables private vulnerability reporting and states scope and supported versions.
6. Mechanical landing gate (`land.py` or equivalent) enforces CI, native tests, Causal Testing / planted-fault controls, and Rule 2 cross-family landing review on shipped code.
7. Dependencies are minimized and locked; CI actions, containers, and downloads are pinned by commit SHA or cryptographic hash.
8. Reproducible release tooling plus `--published` verification work end-to-end, with immutable release tags enabled.
9. All conditional practices matching the project's risk surface are in place.
10. Pre-release multi-family AI security audits (using recall-calibrated models) are complete with credible findings resolved and dispositions archived.
