# Contributor Guide: `git-bolt` Integrity and Landing

All Servil Software Factory repositories enforce independent 256-bit BLAKE3 commit, tag, and workflow-pin integrity via [`git-bolt`](https://github.com/servil-software-factory/git-bolt) (or [`jj-bolt`](https://github.com/servil-software-factory/jj-bolt) for Jujutsu users). See [Manual Chapter 3: Supply chain](../manual/03-supply-chain.md) for the security model.

## 1. One-time setup (Git 2.56+, SHA-1 and SHA-256 repos)

1. Install the latest `git-bolt` release and verify its published `.sha256` and `.b3` digests.
2. Enable `git-bolt` with commit stamping (globally or `--local` per repository):

```sh
git bolt enable --stamp-commits
```

- Plain `git bolt enable` installs read-only Git 2.56+ native `[hook]` entries (leaving `core.hooksPath`, Husky, and `pre-commit` untouched) backed by a 256-way sharded local Notebook that detects history rewrites or SHA-1 substitution on `git fetch`.
- Adding `--stamp-commits` automatically attaches `bolt-links b31` 256-bit BLAKE3 headers to every new or rebased commit in both SHA-1 and native SHA-256 (`extensions.objectFormat = sha256`) repositories (and automatically re-signs SSH, OpenPGP, and X.509 signed commits over the carrying payload when `bolt.resign = true`).
- To stamp an existing unstamped PR branch retroactively:

```sh
git rebase --force-rebase <base>
git push --force-with-lease
```

- Repositories migrating from SHA-1 to SHA-256 (`bolt-bridge sync` or `git fast-export --all | git fast-import`) keep the exact same canonical `b3:<52-crockford>` commit ID (for trees without unasserted submodules). Optional shareable `refs/bolt/index` v3 enables fast SHA-1 ↔ SHA-256 ↔ `b3:` cross-lookup.
- Local hooks use a strictly local, BLAKE3-checksummed digest cache; explicit audit commands (`git bolt fsck`, `check`, `id`, `coverage`, `verify`) always verify raw objects from memory.

## 2. Digest-bound tags and workflow pins

- **Workflow pins:** Pin GitHub Actions workflows in `.bolt/policy` and `.bolt/pins.lock` (`# git-bolt-pins-v4`), updated with `git bolt lock` and verified with `git bolt verify`.
- **Digest-bound tags (lightweight and annotated/signed heavyweight):** Every Git tag across SSF repositories — releases, specification/paper snapshots, benchmark checkpoints, and audit bases — embeds the target commit's canonical `git-bolt` 256-bit BLAKE3 ID (`<prefix>+b3-<52-crockford>`; legacy `<prefix>+blake3-<64-hex>` remains verified):
  - Signed annotated tag: `git bolt tag --digest-name <prefix> <rev>` (or `tools/bolt_tag.py create --sign`)
  - Unsigned annotated tag: `git bolt tag --unsigned --digest-name <prefix> <rev>` (or `tools/bolt_tag.py create`)
  - Lightweight tag: `git bolt tag --lightweight --digest-name <prefix> <rev>` (or `tools/bolt_tag.py create --lightweight`)
- *Narrow exception:* If an external ecosystem forbids `+` or long tag names, document the exception explicitly and record the commit's canonical `b3:<52-crockford>` ID alongside the tag. Release announcements link the percent-encoded digest-bound tag URL directly.

## 3. Organization-wide rulesets and history-preserving landing

Two organization rulesets apply across `~ALL` SSF repositories with **zero bypass actors** (enforced for org admins and all contributors alike):

1. **`git-bolt-pr-enforcement`** (on `~DEFAULT_BRANCH` and `refs/heads/next`, excluding only the private `mac-runner` queue while its bridge migrates): requires linear history, up-to-date base branches (`strict_required_status_checks_policy=true`), and the SHA-256-verified reusable workflow [`require-git-bolt.yml`](../.github/workflows/require-git-bolt.yml), which checks that standard PRs contain **exactly 1 non-empty commit** whose parent equals the live base branch tip and passes `git-bolt check <sha> --strict --no-shallow` (keeping both `tree` and `parent` invariant if GitHub's "Rebase and merge" rewrites committer metadata). Genuine dual-branch `next -> main` release promotions remain verified commit-by-commit and land via fast-forward push or [`/bolt-merge`](../.github/workflows/bolt-merge.yml).
2. **`git-bolt-digest-bound-tags`**: enforces digest-bound tag syntax and immutability across all lightweight and heavyweight tags, paired with [`verify-bolt-tag.yml`](../.github/workflows/verify-bolt-tag.yml) and `release-artifacts.yml` verifying `git-bolt check <tag>^{commit} --expect <id> --strict --no-shallow`.
3. **Post-push branch monitor ([`verify-branch-bolt.yml`](../.github/workflows/verify-branch-bolt.yml))**: runs `git-bolt check HEAD --strict --no-shallow` after every push to `main`/`next` and flags any `GREEN -> RED` commitment regression immediately.

**Rebase-safe, history-preserving landing:** GitHub's "Create a merge commit" and "Squash and merge" buttons are disabled (`allow_merge_commit=false`, `allow_squash_merge=false`) because they synthesize unstamped commits without `bolt-*` headers. Open a single-commit PR rebased onto the live base tip so `require-git-bolt.yml` verifies it on GitHub, then land via local fast-forward push (`git push origin <sha>:refs/heads/<base>`; automated on `BLAKE3` via `tools/land.py`), [`/bolt-merge`](../.github/workflows/bolt-merge.yml), or rebase-safe single-commit merge.
