# Servil Software Factory Manual — Chapter 3: Supply-Chain Defenses

Software often fails outside the code its authors wrote. A compromised transitive crate, a hijacked GitHub Action tag, a mutated container base image, a forged Git mirror serving a SHA-1 collision, or a release artifact altered between source tree and package registry can bypass every unit test and formal proof in the repository.

Servil applies one rule: **remove attack surface first, then cryptographically bind every remaining input and output.**

This chapter defines the supply-chain controls enforced across Servil Software Factory repositories.

---

## 1. Threat Model

These controls target six concrete supply-chain failure modes:

1. **Compromised or typosquatted third-party dependencies** entering a shipped binary or library through direct or transitive crates, build scripts, or proc-macros.
2. **Mutable CI and build-environment inputs** — floating GitHub Action tags (`@v4`), unpinned Docker images, or unverified tool downloads executing arbitrary code with release credentials.
3. **Repository and mirror forgery** — SHA-1 collision attacks, history substitution, or silent branch/tag rewinding by a compromised Git host or mirror.
4. **Source-to-artifact tampering** — a published `.crate` tarball or GitHub Release binary diverging from the audited Git commit (for example, omitting `.cargo_vcs_info.json`, shipping dirty files, or sneaking untracked code into the package).
5. **Credential persistence and over-scoped publish tokens** — long-lived registry or forge tokens leaking from build hosts or agent environments.
6. **Silent policy rot** — a security check that no longer catches violations because nobody verified that it still fails when a violation is introduced.

---

## 2. Eliminate Dependencies First, Then Lock and Audit Every Remainder

The strongest supply-chain defense is code you never import.

- **Zero third-party runtime dependencies by default.** Prefer small, owned, auditable code over external crates. Shipped core libraries (`blake3-servil-core`, `blake3-servil`, `blincs-verify`) carry **zero** third-party runtime dependencies. CLI binaries keep the dependency set small (`b3sum` depends only on `libc`; `git-bolt` depends only on `blake3-servil-core`).
- **Locked dependency graphs everywhere.** Every repository commits `Cargo.lock` and builds and tests in CI and release scripts with `--locked`, never resolving unpinned versions at build time.
- **Enforced advisories, licenses, sources, and `cargo-vet` audits.** Rust repositories enforce dependency policy in CI via `tools/dependency_policy.py` (or the shared reusable workflow `.github/workflows/dependency-policy.yml`), combining:
  - `cargo-deny` (`deny.toml`): blocks known advisories, disallowed licenses, unknown registries, and unpinned Git sources.
  - `cargo-vet` (`supply-chain/audits.toml` + `config.toml`): requires explicit audits for every third-party crate in the workspace, driving `exemptions` toward zero over time.
- **Planted-fault verification of the policy itself.** Where `tools/dependency_policy.py` is deployed, `tools/dependency_policy.py controls` and `tools/test_dependency_policy.py` inject synthetic violations — unvetted crates, forbidden registries, broken advisories, relaxed lockfiles — and prove that the gate rejects each one.

---

## 3. Cryptographically Pin Every CI, Container, and Tool Input

Anything that executes during CI or release packaging is part of the build path.

- **Commit-SHA pinned GitHub Actions.** Every `uses:` entry in `.github/workflows/*.yml` is pinned to an immutable 40-hex Git commit SHA, with the human-readable tag only in a trailing comment, never a floating tag or branch.
- **Hash-pinned toolchains, containers, and external downloads.** Release containers are pinned by image digest (`@sha256:...`), compiler toolchains are recorded in checked-in `tools/*release.toolchain` manifests, and downloaded tools and tarballs are checked against explicit SHA-256 and/or BLAKE3 digests before execution.
- **Pinned release containers kept off routine per-PR flakiness.** Heavy pinned external-mirror release containers, such as `snapshot.ubuntu.com`, run on release tags, weekly schedules, and manual dispatch rather than blocking every routine PR on third-party mirror uptime.

---

## 4. Mandatory 256-Bit BLAKE3 Commit, Tag, and Workflow-Pin Integrity (`git-bolt` & `jj-bolt`)

Standard Git repositories still use 160-bit SHA-1, guarded only by SHA1DC heuristics, for commit, tree, and GitHub Actions workflow-pin identity. Independent 256-bit BLAKE3 commitments via [`git-bolt`](https://github.com/servil-software-factory/git-bolt) or [`jj-bolt`](https://github.com/servil-software-factory/jj-bolt) are **mandatory for all users (maintainers, agents, and contributors) across all Servil Software Factory repositories**:

- **Zero-mutation local Notebook + workflow pin verification + opt-in per-commit stamping.** Every user installs the latest `git-bolt` release (verified by SHA-256 and BLAKE3) with Git 2.56+ (or `jj-bolt` for Jujutsu). Plain `git bolt enable` runs strictly read-only hooks backed by a 256-way sharded local Notebook without altering commit hashes; repositories pin GitHub Actions workflows in `.bolt/policy` + `.bolt/pins.lock` (`git bolt lock` / `git bolt verify`). For SSF repositories that enforce per-commit `bolt-*` headers on PRs, contributors run **`git bolt enable --stamp-commits`** (globally or `--local` per repo) so every new or rebased commit carries 256-bit BLAKE3 headers (`bolt-links b31`, specified in `git-bolt/SPEC.md` and proved in Lean 4), verified automatically on `git fetch`. Existing plain PR commits are re-stamped via `git rebase --force-rebase <base>`.
- **Mandatory organization-wide PR enforcement with zero bypasses (`git-bolt-pr-enforcement`).** Active across all SSF repositories (`~ALL` on `~DEFAULT_BRANCH` and `refs/heads/next`, **zero bypass actors** — enforced for org admins and all users alike; excluding only the private `mac-runner` automated job queue while its bridge migrates), enforcing linear history and the SHA-256-verified reusable workflow [`require-git-bolt.yml`](../.github/workflows/require-git-bolt.yml) (`git-bolt check <sha> --strict --no-shallow` on every commit in `base..head`).
- **Digest-bound Git tags everywhere — both lightweight and annotated/signed heavyweight — when possible (`git-bolt-digest-bound-tags` + cryptographic CI verification).** Every Git tag across all Servil Software Factory repositories — **both lightweight tags and annotated/signed ("heavyweight") tags**, across releases (`vX.Y.Z+b3-<52-crockford>`, with legacy `vX.Y.Z+blake3-<64-hex>` tags remaining verified), specification/paper snapshots, benchmark checkpoints, and audit bases — must always, when possible, embed the target commit's canonical `git-bolt` 256-bit BLAKE3 identity (`<prefix>+b3-<52-crockford>`). Enforcement has two layers:
  1. **Syntax and immutability at the forge:** organization ruleset `git-bolt-digest-bound-tags` is active on `~ALL` repositories with **zero bypass actors** (enforced for org admins and all users alike), blocking tag deletion, mutation, and any tag (lightweight or heavyweight) lacking a valid digest-bound suffix (`+b3-<52-crockford>` or legacy `+blake3-<64-hex>` during migration).
  2. **Deterministic creation and cryptographic verification in automation:** tag creation tools (`git bolt tag --digest-name` [signed, `--unsigned` annotated, or `--lightweight`], [`tools/bolt_tag.py`](../tools/bolt_tag.py) [annotated, `--sign`, or `--lightweight`], `tools/gen-ver.py`, `BLAKE3/tools/release_publish.py`) derive the canonical ID directly from `git bolt id <rev>` after `git bolt check --strict --no-shallow`; tag-push and release workflows ([`verify-bolt-tag.yml`](../.github/workflows/verify-bolt-tag.yml), `release-artifacts.yml`) cryptographically verify `git-bolt check <tag>^{commit} --expect <id> --strict --no-shallow` so a syntactically valid tag (lightweight or heavyweight) with a mismatched hash always fails closed.
  - *When an external system forbids `+` or long tag names:* document the narrow exception explicitly and publish the target commit's canonical `b3:<52-crockford>` `git-bolt` ID alongside the tag. Every public release announcement links the percent-encoded digest-bound tag URL directly.
- **Rebase-safe, history-preserving landing + post-push monitoring.** GitHub's header-stripping "Create a merge commit" and "Squash and merge" buttons are disabled across SSF repositories (`allow_merge_commit=false`, `allow_squash_merge=false`). Because GitHub's "Rebase and merge" button rewrites committer timestamps and identities, landing a multi-commit or stale-base PR via `Rebase and merge` rewrites parent SHA-1s and breaks `bolt-links` commitments after PR checks pass. Two layers close this gap:
  1. **Pre-merge gate ([`require-git-bolt.yml`](../.github/workflows/require-git-bolt.yml) + up-to-date ruleset):** standard PRs must contain **exactly 1 non-empty commit** whose parent equals the live base branch tip (leaving both `tree` and `parent` invariant under GitHub's `Rebase and merge`), paired with **"Require branches to be up to date before merging"** (`strict_required_status_checks_policy=true`) in the org ruleset so the base cannot advance between check and merge. Genuine dual-branch `next -> main` release promotions remain supported and land via local fast-forward push (`git push origin <sha>:refs/heads/<base>`) or [`/bolt-merge`](../.github/workflows/bolt-merge.yml).
  2. **Belt-and-suspenders post-push monitor ([`verify-branch-bolt.yml`](../.github/workflows/verify-branch-bolt.yml)):** reusable `push` workflow for `main`/`next` that immediately runs `git-bolt check HEAD --strict --no-shallow` after every push and flags any `GREEN -> RED` regression on the protected branch.

---

## 5. Byte-Reproducible Releases and Post-Publish Verification

A release is not finished when `cargo publish` exits zero. It is finished only when the live artifacts served to users match a clean local rebuild byte for byte.

- **Deterministic packaging (`tools/crates-release.sh` & per-repo `tools/*-release.sh` / `release-artifacts.yml`).** Release `.crate` archives and binaries are built from a clean, pinned checkout with fixed toolchain versions, normalized timestamps, and intact `.git` metadata so every `.crate` embeds a verified `.cargo_vcs_info.json` matching `HEAD`.
- **Cross-architecture build parity.** CI builds the release `.crate` archives independently on x86-64 Linux and AArch64 Linux runners alongside the release host (`release-artifacts.yml`, `tools/release_artifacts.py`). Builders require byte-for-byte identical `.crate` and binary outputs and emit dual `.sha256` and `.b3` sidecar digests for every artifact.
- **Fail-closed preflight and release verification (`release-artifacts.yml`, `verify-bolt-tag.yml`, `BLAKE3/tools/release-check.py`, `tools/release_publish.py`).** Before pushing a tag or uploading a single byte, release checks verify:
  1. Clean tree and valid `git bolt check HEAD` matching the canonical digest-bound tag.
  2. Non-dev release version parity across `Cargo.toml`, `Cargo.lock`, and `CHANGELOG.md`.
  3. Clean `.cargo_vcs_info.json` inside every `dist/*.crate` matching `HEAD`, never shipping archives packaged from an unversioned copy.
  4. Valid `.sha256` and `.b3` sidecars for every release artifact, with zero stray or `.png` files in `dist/`.
  5. Fresh benchmark chart provenance and completed two-family high-reasoning pre-release audits.
- **Ephemeral publish credentials.** Registry publish tokens are minted with narrow scope and short lifetimes immediately before upload, stored mode `0600` locally only, never printed, and revoked and deleted immediately after publishing completes or fails.
- **Mandatory post-publish round-trip check.** Immediately after crates.io upload and GitHub Release creation, download or query the live `.crate` archive from crates.io (and assets from GitHub Releases, e.g., `tools/release_artifacts.py TAG --published --rebuilt`) and verify exact SHA-256 and BLAKE3 byte identity against the clean local/CI rebuild. Any mismatch halts release promotion immediately.

---

## 6. Private Security Advisory & Responsible-Disclosure Playbook

When a vulnerability is reported privately via GitHub Security Advisories (`state: triage`):

1. **Keep details strictly private until remediation is live.** Never mention the advisory ID, PoC, or exploit details in public issues, PRs, commits, or social posts before a patched release is ready (or without explicit maintainer approval).
2. **Reproduce at primary source and hunt sibling bugs.** Run the reporter's PoC against the released version to confirm the defect, then audit sibling code paths for the same bug class.
3. **Fix locally with regression tests, planted faults, and Rule 2 review.** Build the minimal fix on a local private branch, prove the new regression tests fail against the released version and pass with the fix, add planted-fault controls (`tools/controls.py`), and run a 1-round cross-family Rule 2 diff review before proposing the release.
4. **Ship the patched release first (with maintainer approval).** Merge the fix, push the digest-bound tag, verify reproducible GitHub Release assets and crates.io byte-for-byte checksum parity, and immediately revoke the ephemeral publish token.
5. **Accept and publish the advisory crediting the reporter.** Transition `triage → draft → published` with accurate `vulnerable_version_range`, `patched_versions`, fix commit/release URL, and explicit reporter credit. Decide explicitly whether to yank the affected crates.io version.

---

## 7. Honest Boundaries: What These Defenses Do Not Eliminate

These controls shrink the relied-upon base. They do not remove every risk:

- **Compiler, linker, OS, and hardware compromises.** A malicious `rustc`, LLVM backend, linker, kernel, or CPU can subvert any binary compiled on it. For hand-written assembly kernels in `BLAKE3-Servil`, Z3 machine-code proofs against the Lean 4 specification narrow reliance on the assembler and code generator, but Rust glue and host tooling still rely on the compiler toolchain.
- **Compromised upstream registries or forges.** A compromised crates.io or GitHub server could serve altered artifacts to users after publication; `--published --rebuilt` verification and digest-bound tag URLs detect substitution rather than preventing the registry from serving bad bytes to a client that does not check.
- **Defects in our own owned code.** Eliminating third-party crates removes third-party supply-chain risk, not bugs in our own source. Those are addressed by formal proofs, Causal Testing ([Chapter 2](02-causal-testing.md)), stateful types, and independent cross-family audits ([Chapter 1](01-philosophy.md)).
- **Human security audits.** Unless a project's `QUALITY.md` explicitly cites an independent human audit, none has been performed.

---

*Related chapters:* [Chapter 1: Philosophy, Strategy, Style](01-philosophy.md) · [Chapter 2: Causal Testing](02-causal-testing.md) · [Chapter 4: Compiler Checks and Lints](04-compiler-checks-and-lints.md) · [Organization Profile & Official Standards](../profile/README.md) · [BLAKE3-Servil Quality Manual (`docs/quality-manual.md`)](https://github.com/servil-software-factory/BLAKE3/blob/main/docs/quality-manual.md#blake3-servil-supply-chain--wall-clock-evidence)
