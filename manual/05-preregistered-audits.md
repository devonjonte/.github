# Servil Software Factory Manual — Chapter 5: Pre-Registered & Published Pre-Release Audits

Saying "we ran an AI security audit before releasing" proves very little on its own. Without a public record made *before* the models run, a reader cannot tell whether a team cherry-picked one flattering run out of ten, watered down the prompt until it said "PASS", or omitted expensive findings.

Across Servil Software Factory repositories, every pre-release security and correctness audit follows a **three-stage scientific pre-registration and publication protocol** built on plain Git, `git-bolt` BLAKE3 commit identities, and a small deterministic runner ([`tools/audit_run.py`](../tools/audit_run.py)). For ad-hoc OpenRouter calls (Simplicity Audits, Rule 2 reviews, or fresh-context editing passes), use `python3 tools/audit_run.py ask` rather than hand-rolling API requests so the exact same fail-closed `max_tokens` ceilings, provider-specific reasoning caps, SSE streaming, and 2-step recovery ladder apply automatically.

---

## The Three Stages

### 1. Pre-Register & Publish Publicly (committed, pushed, and externally timestamped *before* running any audit model)

Before spending a single audit token on a release candidate:
1. Commit and push `audits/<release>/manifest.json`, its prompt template(s), `audits/<release>/prompts.json`, and the generated `audits/<release>/PREREGISTRATION.md` (which links directly to `manifest.json`, `prompts.json`, each prompt template verbatim, and every exact file at the pinned candidate commit).
2. **Publish the pre-registration statement to independent third-party archivable venues** — never rely solely on a mutable repository branch or on the maintainer's word:
   - Post the permanent commit URL of `PREREGISTRATION.md`, the pre-registration commit's canonical `git-bolt` BLAKE3 ID, and the audited candidate's `git-bolt` BLAKE3 ID publicly (for example on X and Bluesky) so anyone can archive them immediately.
   - Submit the permanent commit URLs (`PREREGISTRATION.md` and `prompts.json`) to an independent public archive (such as the Internet Archive Wayback Machine) and record the returned snapshot URLs in the audit report.
   - Optionally push an immutable digest-bound pre-registration tag (`audit-prereg-<release>+blake3-<64-hex>`).

A valid pre-registration contains everything a third party needs to reproduce the **exact prompt and context byte-for-byte**:

- **Target identity:** repository URL, comparison base tag (digest-bound `<prev-tag>+blake3-<64-hex>` where applicable), candidate commit SHA, and canonical 64-hex `git-bolt` BLAKE3 commit ID (`git bolt id <candidate>`).
- **Models, decoding parameters, and automatic anti-truncation guardrails:** exact provider/model identifiers across **at least two distinct model families** (for example `anthropic/claude-fable-5.2`, `google/gemini-4-neon`, and `openai/gpt-6.3-astra`), `reasoning.effort` (default `"high"`), `temperature`, and compact deterministic partitions (`<= 120 KiB` per partition by default so reasoning stays fast, focused, and well inside completion limits). [`tools/audit_run.py`](../tools/audit_run.py) enforces four empirically verified anti-`finish=length` protections automatically — even if omitted from `manifest.json`:
  1. **Provider-verified completion ceilings (never relying on OpenRouter's silent `65,536` default):** `256,000` `max_tokens` for high-ceiling effort-controlled families (`google/*`, whose live cap is `943,718`), and `128,000` for `anthropic/*` and `openai/*`, auto-clamped to each model's live `top_provider.max_completion_tokens`.
  2. **Provider-verified reasoning controls (live-probed 2026-12-14):** `anthropic/*` enforces `reasoning.max_tokens` (capped by default at `<= 64,000` out of `128,000`, leaving `>= 64,000` tokens for visible output); `google/*` and `openai/*` ignore `reasoning.max_tokens` and require `reasoning.effort` (`high` / `medium` / `low`).
  3. **Build-time fail-closed size & budget checks:** `audit_run.py build` rejects dangerously small `max_tokens` (`< 65,536`), insufficient output headroom, or oversized partitions (`> 120 KiB`, unless explicitly overridden) before pre-registration.
  4. **Native parallel runner + pre-registered 2-step ceiling-recovery ladder:** `audit_run.py run` runs model families in parallel natively (`--timeout 900` default) and records `finish_reason` on every run. If a run still finishes with `finish_reason = "length"` (or non-filter 0-byte output), it automatically archives the failed attempt verbatim (`*.attempt1.raw.md`, `*.attempt2.raw.md`) and steps down up to two recovery attempts (`effort`: `high -> medium -> low` + raising `max_tokens` up to `min(256,000, provider_cap)` where headroom exists; or halving `reasoning.max_tokens` `64k -> 32k -> 16k` for `anthropic/*`), accounting for **all** attempts in `runs.json` and `REPORT.md`. `content_filter` responses are archived honestly without wasteful identical retries.
- **Deterministic prompt & context builder:** the checked-in prompt template plus exact file list or `git diff <base>..<head> -- <paths>` specification, the exact reproduction command (`python3 audit_run.py build --manifest audits/<release>/manifest.json ...`), and the exact **SHA-256** (and **BLAKE3** when `b3sum` is available) digest of every assembled prompt payload.
- **Upfront triage rules:** every auditor claim is treated as a hypothesis, verified at primary source, and classified into one of three dispositions:
  - `FIXED` — verified real defect; fixed with regression test(s), linking exact PR/commit SHA.
  - `REFUTED-AT-SOURCE` — checked against exact source/stdlib/platform behavior and shown false, with concrete proof.
  - `ACCEPTED-LIMIT` — real boundary outside current scope, explicitly documented in `SECURITY.md` / `QUALITY.md`.

Pre-registering before running exposes **zero** vulnerability details — it only commits the target commit, models, and prompt assembly.

---

### 2. Run & Remediate (private embargo while fixing user-affecting issues)

Run each pre-registered `(model, partition)` via [`tools/audit_run.py`](../tools/audit_run.py) (`run` subcommand). The runner verifies that each assembled prompt matches its pre-registered digest before calling the API, streams the response, and records verbatim:

- **Unedited raw model report** (`<model-slug>--<partition>.raw.md`),
- **Exact wall-clock duration** (`elapsed_seconds`),
- **Exact token usage** (`prompt_tokens`, `completion_tokens`, `reasoning_tokens`),
- **Exact USD spent** (`cost_usd` reported by the API),
- **Response metadata** (`response_id`, `started_utc`, `finished_utc`, SHA-256 of the raw output).

**Responsible-disclosure embargo rule:**

- If an audit discovers a serious security or correctness issue that could be exploited against **current users of an already-released version**, hold publication of the raw report until the issue is fixed, mitigated, or yanked and affected users have a patched release or advisory.
- *(Optional integrity commitment during multi-day remediation)* Commit the SHA-256 / BLAKE3 hash of each raw model report immediately upon completion so readers can verify later that the published raw reports were never edited or softened during remediation.

---

### 3. Publish (after remediation, linked from `QUALITY.md` and Release Notes)

Once remediation is complete, commit and publish `audits/<release>/REPORT.md`, `audits/<release>/runs.json`, and every unedited `*.raw.md` file under `audits/<release>/` (linked directly from `QUALITY.md` and the GitHub Release notes):

1. **Cost, time, and token disclosure table:** per-run and total wall-clock time, prompt tokens, completion tokens, reasoning tokens, and USD spent.
2. **Primary-source disposition ledger:** every finding raised by every pre-registered model, its verified classification (`FIXED` / `REFUTED-AT-SOURCE` / `ACCEPTED-LIMIT`), and its exact fix commit/PR or primary-source refutation.
3. **Complete unedited raw model reports:** published verbatim. If a finding touches an unpatched third-party dependency, redact *only* that exploit detail and mark the redaction explicitly with its tracking reference.

---

## Deterministic Manifest Schema (`audits/<release>/manifest.json`)

```json
{
  "schema": "ssf-preregistered-audit-v1",
  "release": "vX.Y.Z",
  "repository": "https://github.com/servil-software-factory/<repo>",
  "base_ref": "vPREV+blake3-<64-hex>",
  "candidate_commit": "<40-or-64-hex>",
  "candidate_bolt_id": "<64-hex-blake3>",
  "models": [
    { "id": "<family-a>/<model-id>", "reasoning_effort": "high", "temperature": 0.2 },
    { "id": "<family-b>/<model-id>", "reasoning_effort": "high", "temperature": 0.2 }
  ],
  "partitions": [
    {
      "name": "core-diff",
      "template": "prompt-template.txt",
      "mode": "git-diff",
      "paths": ["src/", "SPEC.md"]
    }
  ]
}
```

Supported partition `mode` values in [`tools/audit_run.py`](../tools/audit_run.py):
- `"git-diff"` — deterministic `git -c core.quotepath=false diff --no-ext-diff <base_ref>..<candidate_commit> -- <paths>`.
- `"git-files"` — deterministic concatenation of `git show <candidate_commit>:<path>` for each listed path in manifest order (for clean-room whole-module audits).

---

*Related chapters:* [Chapter 1: Philosophy, Strategy, Style](01-philosophy.md) · [Chapter 2: Causal Testing](02-causal-testing.md) · [Chapter 3: Supply-Chain Defenses](03-supply-chain.md) · [Chapter 4: Compiler Checks and Lints](04-compiler-checks-and-lints.md) · [Organization Profile & Official Standards](../profile/README.md)
