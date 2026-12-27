# Servil Software Factory

**We build software that serves its users reliably and loyally.**

That is easy to say and hard to do. This page explains how we do it, which projects are ready to depend on today, and which are still experiments.

*New here? Start with the **Servil Software Factory Manual**: **[Chapter 1: Philosophy](../manual/01-philosophy.md)**, **[Chapter 2: Causal testing](../manual/02-causal-testing.md)**, **[Chapter 3: Supply chain](../manual/03-supply-chain.md)**, **[Chapter 4: Compiler checks and lints](../manual/04-compiler-checks-and-lints.md)**, **[Chapter 5: Pre-registered audits](../manual/05-preregistered-audits.md)**, and **[Chapter 6: Formal verification](../manual/06-formal-verification.md)** (operational instructions for AI coding agents live in [`AGENTS.md`](../AGENTS.md)).*

### Which project should I look at?

- **Fast, verified BLAKE3 hashing in Rust** → [`BLAKE3-Servil`](https://github.com/servil-software-factory/BLAKE3) (library crates) or [`b3sum`](https://github.com/servil-software-factory/b3sum) (CLI).
- **BLAKE3 integrity & SHA-1 ↔ SHA-256 Git migration** → [`git-bolt`](https://github.com/servil-software-factory/git-bolt) (Official), [`bolt-bridge`](https://github.com/servil-software-factory/bolt-bridge) (Pre-1.0 Candidate; zero-client bidirectional SHA-1 ↔ native SHA-256 Git bridge), and [`jj-bolt`](https://github.com/servil-software-factory/jj-bolt) (Pre-1.0 Candidate).
- **Stateless post-quantum signatures on BLAKE3** → [`BLINCS`](https://github.com/servil-software-factory/blincs) (Pre-1.0 Candidate).
- **Benchmark methodology and raw numbers** → [`bench-hashes`](https://github.com/servil-software-factory/bench-hashes).
- **Causal Testing as a Cargo plugin** → [`cargo-causal`](https://github.com/servil-software-factory/cargo-causal) (experimental).
- **Research prototypes and bindings** → see **Experimental Projects** below.

See **Project Status** below for which projects are Official (`1.x`) and which are pre-1.0 or experimental.

---

## Our Values and Principles

Software called *servil* exists for one purpose: to serve the person running it — never an advertiser, never an unverified dependency chain, never its authors' convenience at the user's expense. Five principles govern every Official project we ship:

1. **Loyalty to the user.** Minimize what the user has to rely on. Keep dependency trees tiny, prefer small owned code over sprawling third-party stacks, verify every build input by cryptographic hash rather than HTTPS alone, and ship reproducible artifacts anyone can rebuild and check byte-for-byte.
2. **Reliability by construction, not by hope.** Make invalid states unrepresentable in the type system; keep critical invariant checks active in release builds; fail closed rather than return a wrong answer; prove critical kernels mechanically; verify causality between code and tests with **Causal Testing** (tests that provably catch the bug on the old code) and handcrafted planted-fault controls; and produce machine-checked proofs (Lean 4, Z3) wherever we can. A proof links code to a *spec*, so we write the spec first, keep it standalone, state its assumptions, and check it against a second implementation (see [Chapter 6: Formal verification](../manual/06-formal-verification.md)).
3. **Transparency and verifiable review.** Say plainly what our checks cover *and* where they stop. Every change goes through independent cross-family AI review before landing, and every stable release undergoes pre-registered multi-family AI security and correctness audits whose prompts are published upfront and whose raw transcripts are published unedited alongside primary-source fixes. Never hide a slowdown. When a serious bug gets past us, publish a frank after-action report explaining what broke and what structural check stops it from happening again.
4. **Evidence over claims.** Gate every commit mechanically on its exact SHA, never by memory. Measure performance on quiet, dedicated native hardware, with fresh link layouts and every cell judged at once; a virtual machine's timing is best-effort and never decides a landing or a release. Calibrate our AI security auditors by measuring their actual recall on real bugs of ours before relying on them for a release.
5. **Clear boundaries.** Classify every supported platform as **Tier 1 (Proved & Native-Tuned)** or **Tier 2 (Proved & CI/Emulated-Tested, Best-Effort Speed)** — holding both tiers to the exact same formal-proof, testing, and audit bar, while stating plainly where native hardware tuning applies — and refuse unlisted targets clearly at build time. Tell users plainly which software we are fully committed to supporting (**Official**, starting at `1.0`), which repositories exist to verify it (**Infrastructure**), and which are unfinished experiments (**Experimental**).

### Platform Support Tiers

| Tier | Correctness & Assurance Bar | Performance Plan | Honest Boundary |
|---|---|---|---|
| **Tier 1 — Proved & Native-Tuned** | Machine-checked formal proofs of assembly kernels, native hardware test suites, Causal Testing, cross-family reviews and audits, reproducible releases (including reproducible CLI binaries for every Tier 1 OS — using hash-pinned open-source Linux containers and `x86_64-pc-windows-gnu` for prebuilt Windows `.exe` artifacts per the [Decision Log](../guides/decisions.md#2-prebuilt-windows-x86-64-release-exe-binaries-via-x86_64-pc-windows-gnu-containers)). | Tuned and A/B regression-gated on quiet, dedicated native hardware (`bench-hashes`, `cells` gate). | Covers the native CPUs in our fleet (x86-64 Linux, Windows x86-64, and AArch64 Linux/macOS, plus bare-metal `*-unknown-none` sharing those exact kernels). |
| **Tier 2 — Proved & CI/Emulated-Tested, Best-Effort Speed** | **Identical to Tier 1:** machine-checked formal proofs of every assembly kernel, instruction-model cross-checks against the official ISA reference simulator (e.g., Sail) and QEMU where emulated, full CI/emulated test suites, Causal Testing, and independent cross-family audits. | **Best-effort speed:** clean, simple, register-resident assembly (or our existing proved kernels bridged cleanly across OS ABIs); no native timing claims and no `cells` gate. | Currently covers **64-bit RISC-V** (`riscv64gc-unknown-linux-gnu`, `riscv64gc-unknown-none-elf`), **Arm Cortex-M** (`thumbv8m.main-none-eabi`, `thumbv8m.main-none-eabihf`), and build-verified **Windows/AArch64** (`aarch64-pc-windows-msvc`/`gnu`). Without dedicated native tuning hardware, silicon-specific errata, microarchitectural stalls, and board/OS-specific quirks rely on hardware reports from users. |

---

## Project Status

### Official (Supported) Projects

We reserve Official status — our full commitment to long-term bug and security support — for projects that have reached **`1.0`** and satisfy every standard in this document.

| Project | Repository | Ships | Releases | Notes |
|---|---|---|---|---|
| **git-bolt** | [`servil-software-factory/git-bolt`](https://github.com/servil-software-factory/git-bolt) | `git-bolt` (`git bolt` CLI) | [GitHub Releases](https://github.com/servil-software-factory/git-bolt/releases/latest) · [crates.io](https://crates.io/crates/git-bolt) | **Our first Official project.** A complement to Git's native SHA-256 (not an alternative) — zero-mutation 256-bit BLAKE3 integrity across both SHA-1 and native SHA-256 Git repositories (`b3:<52-crockford>` canonical commit IDs): copy-safe `bolt-links` commit headers, read-only local Notebook with local Frontier cache, shareable `refs/bolt/index` commit lookup index for SHA-1 ↔ SHA-256 cross-lookup, signed `Bolt-Tree`/`Bolt-Commit` anchor tags, working-tree verification (`git bolt verify checkout`), and Dependabot-safe `.bolt/policy` + `.bolt/pins.lock` workflow pin verification (`#![forbid(unsafe_code)]`, single direct runtime dependency `blake3-servil-core`). The canonical core and frontier logic are proved in Lean 4 with Rust↔Lean differential conformance, parsers are fuzz-tested with planted-fault controls, and pre-registered three-family AI security audits are published with unedited raw transcripts. Ships reproducible `.crate` releases, pre-built Linux/macOS/Windows binaries, and reusable CI verification and `/bolt-merge` GitHub Actions workflows. |

### Pre-1.0 Candidates (Path to Official)

Projects actively running our Factory practices, gates, security reporting, and reproducible releases while APIs and supply-chain hardening finish ahead of `1.0`:

*This page is kept honest mechanically: [`tools/check_status_page.py`](../tools/check_status_page.py) runs weekly (`.github/workflows/check-status-page.yml`) and fails if any linked repository is missing, private, or undescribed, or if a linked crates.io package does not exist. Live version numbers live on each repository's Releases page and crates.io rather than being duplicated here.*

| Project | Repository | Ships | Releases | Notes |
|---|---|---|---|---|
| **BLAKE3-Servil** | [`servil-software-factory/BLAKE3`](https://github.com/servil-software-factory/BLAKE3) | `blake3-servil-core`, `blake3-servil`, `blake3-servil-version` | [GitHub Releases](https://github.com/servil-software-factory/BLAKE3/releases/latest) · [crates.io](https://crates.io/crates/blake3-servil) | First candidate for Official status at `1.0`. It is where our Factory practices come from: `SECURITY.md`, `QUALITY.md`, mechanical landing gates, **Causal Testing**, machine-checked Z3 assembly kernel proofs and Lean 4 Rust-to-C2SP API proofs, published pre-registered two-family security audits, reproducible releases, hash-pinned CI inputs, **zero third-party runtime or C-compiler build dependencies in shipped library crates**, `cargo-deny`/`cargo-vet` gating, cross-family landing reviews, and stateful-type defense in depth. Pre-1.0 APIs may still change between minor versions. |
| **b3sum** | [`servil-software-factory/b3sum`](https://github.com/servil-software-factory/b3sum) | `b3sums` (`b3sum` CLI) and reproducible Linux & Windows binaries | [GitHub Releases](https://github.com/servil-software-factory/b3sum/releases/latest) · [crates.io](https://crates.io/crates/b3sums) | Split out of `BLAKE3` into its own repository so the CLI and libraries evolve and release cleanly; built on `blake3-servil`, supporting Tier 1 Linux, macOS, and Windows x86-64 (parallel Win32 I/O, no file-mapping locks), shipping reproducible static Linux and Windows `.exe` binaries alongside crates.io releases. |
| **BLINCS** | [`servil-software-factory/blincs`](https://github.com/servil-software-factory/blincs) | `blincs`, `blincs-verify` (`#![no_std]` verifier) | Pre-1.0 (unreleased) | Stateless post-quantum signature scheme on BLAKE3 (normative parameters and specification in [`SPEC.md`](https://github.com/servil-software-factory/blincs/blob/main/SPEC.md) and [`blincs-paper`](https://github.com/servil-software-factory/blincs-paper)); standalone `#![no_std]`, `#![forbid(unsafe_code)]` verifier, hedged-only signing with optional fault-injection hardening. Active pre-1.0 candidate on the path to `1.0` (`SECURITY.md`, `QUALITY.md`, cross-family simplicity & security audits); pre-1.0 APIs may still change before `1.0`. *(Repository was named `signet` until December 7, 2026.)* |
| **jj-bolt** | [`servil-software-factory/jj-bolt`](https://github.com/servil-software-factory/jj-bolt) | `jj-bolt`, `jj-bolt-git` CLI | [GitHub Releases](https://github.com/servil-software-factory/jj-bolt/releases/latest) | Transparent, zero-friction 256-bit BLAKE3 integrity for Jujutsu (`jj`), wire-compatible with Official `git-bolt` (`#![forbid(unsafe_code)]`, single runtime dependency `git-bolt`, reproducible Linux/macOS/Windows binaries). Active pre-1.0 candidate on the path to `1.0`. |
| **bolt-bridge** | [`servil-software-factory/bolt-bridge`](https://github.com/servil-software-factory/bolt-bridge) | `bolt-bridge` server-side CLI | [GitHub Releases](https://github.com/servil-software-factory/bolt-bridge/releases/latest) · [crates.io](https://crates.io/crates/bolt-bridge) | Bidirectional server-side SHA-1 ↔ native SHA-256 Git bridge anchored by `git-bolt` canonical 256-bit BLAKE3 identities (`#![forbid(unsafe_code)]`, zero client-side software required on developer laptops, single-transaction atomic peer ref + `refs/bolt/index` publication, live multi-repo fleet dashboard at [servil-software-factory.github.io/bolt-bridge](https://servil-software-factory.github.io/bolt-bridge/)). Pre-registered three-family audit and reproducible release pipeline verified; active pre-1.0 candidate on the path to `1.0`. |
| **git-bolt-app** | [`servil-software-factory/git-bolt-app`](https://github.com/servil-software-factory/git-bolt-app) | `git-bolt-app` binary and Docker image | [GitHub Releases](https://github.com/servil-software-factory/git-bolt-app/releases/latest) | Standalone `#![forbid(unsafe_code)]` Rust GitHub App enforcing Official `git-bolt` BLAKE3 commitments on every PR commit (and optional `/bolt-merge` stamping), linking `git-bolt` directly as a library. Active pre-1.0 candidate on the path to `1.0`. |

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

Our engineering standards — stateful types, simplicity and deletion, dedicated cross-family **Simplicity Audits** alongside pre-registered and published security audits, Causal Testing, empirical compiler checks, mechanical SHA-pinned landing gates, cross-family AI reviews, zero-dependency supply-chain hardening, formal kernel proofs, and reproducible releases — live in the **Servil Software Factory Manual** ([Chapter 1: Philosophy](../manual/01-philosophy.md), [Chapter 2: Causal testing](../manual/02-causal-testing.md), [Chapter 3: Supply chain](../manual/03-supply-chain.md), [Chapter 4: Compiler checks and lints](../manual/04-compiler-checks-and-lints.md), [Chapter 5: Pre-registered audits](../manual/05-preregistered-audits.md), and [Chapter 6: Formal verification](../manual/06-formal-verification.md)), with operational references in [`AGENTS.md`](../AGENTS.md), [`guides/git-bolt-contributors.md`](../guides/git-bolt-contributors.md), and [`guides/decisions.md`](../guides/decisions.md), alongside `BLAKE3-Servil`'s [`QUALITY.md`](https://github.com/servil-software-factory/BLAKE3/blob/main/QUALITY.md), [`CONTRIBUTING.md`](https://github.com/servil-software-factory/BLAKE3/blob/main/CONTRIBUTING.md), and [`docs/quality-manual.md`](https://github.com/servil-software-factory/BLAKE3/blob/main/docs/quality-manual.md).

---

## What We Promise Users — and What We Do Not

### How we announce every Servil Software Factory release

These three standards apply to every public release announcement (GitHub Release, X, and Bluesky) across Servil Software Factory repositories:

1. **Include a benchmark chart image — when performance is interesting and important for the release.** For projects and releases where speed matters to users (such as `BLAKE3-Servil` or `b3sum`), ship native-hardware results measured with reproducible methodology (median of interleaved rounds), linked to the benchmark script, the raw results, and the published `bench-hashes` maps. Every chart linked from the README or release notes must be fresh for the version being announced: regenerate it from current-version measurements (or explicitly re-verify it against them) and check its provenance (version, machine, date) before posting — a chart produced from an older version's data is stale and must not ship. *Scope notes:* do **not** bolt a meaningless overhead chart onto releases where performance is not the story (such as `git-bolt`, specifications, or format docs) — keep those announcements focused on what matters to users. An urgent security fix or yank is announced immediately, and any chart follows later; a performance-relevant project releasing a no-perf-change update may reuse its current chart with date and versions named.
2. **Include the digest-bound-tag URL.** Link the full GitHub URL containing the release's digest-bound tag itself (for example `https://github.com/servil-software-factory/git-bolt/releases/tag/v6.1.0%2Bb3-<52-crockford>`), never just the bare version number, so the link a reader clicks carries the 256-bit BLAKE3 commit identity.
3. **Run an independent language-editing pass — and ask it the real question without poisoning the prompt.** Use the canonical templates in [`manual/announcement-editor-prompt.md`](../manual/announcement-editor-prompt.md): draft announcement copy, then have a fresh-context editor (a different model family than the drafter, given no insider context) answer, in so many words: **"Does this tell the important story, in a way that is meaningful to the target audience, in a way that is interesting and memorable?"** Run separate passes for short social posts (X/Bluesky) versus long-form GitHub Release leads, and never put technical implementation details under "strict requirements" (provide only audience, mechanical URL/character caps, the draft, and optional plain-English facts explicitly marked *"cut everything that does not serve the one main story"*). If the answer is no, the editor rewrites rather than polishes, and the drafter does not quietly re-edit the result afterward (any author change after the pass goes back through it; if the output still reads like jargon soup, fix the prompt and re-run the editor, recording the prompt path in the editorial receipt). Ambiguous phrasing, unexplained jargon, and platform character limits are checked at the same time. *Scope note:* an urgent safety advisory goes out immediately in plain factual form, with the editing pass applied to its follow-up summary.

### For Official (`1.0+`) projects, we promise:
1. **Active bug and security response for the latest release:** private vulnerability reporting via GitHub Security Advisories (`SECURITY.md`), fixes for confirmed vulnerabilities, public advisories, crate yanks where unsafe, and frank public after-action reports for serious released defects.
2. **Verifiable commits and digest-bound tags:** every commit across all Servil Software Factory repositories carries verified 256-bit BLAKE3 integrity headers (`git-bolt`, mandatory for all users via org ruleset `git-bolt-pr-enforcement`), and every Git tag — when possible — carries the target commit's canonical `git-bolt` 256-bit BLAKE3 hash (`<prefix>+b3-<52-crockford>`, with legacy `<prefix>+blake3-<64-hex>` tags remaining supported; enforced organization-wide with zero bypasses by `git-bolt-digest-bound-tags` and cryptographically verified in CI via `verify-bolt-tag.yml`) so every release artifact and tagged snapshot can be rebuilt and verified byte-for-byte.
3. **Clear boundaries:** `QUALITY.md` states what our checks cover *and* where they stop, including supported platforms, links to published pre-registered audit records, and any known slowdowns in `CHANGELOG.md`.
4. **Semver discipline:** no breaking API changes within a `1.x` major version; every user-visible change documented in `CHANGELOG.md`.
5. **No silent abandonment:** if an Official project is ever retired or demoted, we will mark it plainly in its README, release notes, and package registry.

### We explicitly do NOT promise:
- **No bug-free guarantee** (audits and proofs narrow risk; every verification layer states where it stops).
- **No backports to older releases** (support covers the latest release only).
- **No support commitment for Experimental projects, Infrastructure repos, or pre-1.0 candidates** (pre-1.0 candidates like `BLAKE3-Servil`, `b3sum`, `BLINCS`, `jj-bolt`, and `git-bolt-app` still receive active security fixes and advisories as we work toward `1.0`, while APIs may still change).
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
