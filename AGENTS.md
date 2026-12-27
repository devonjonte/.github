# Agent Handbook — Servil Software Factory

Operational instructions for AI coding agents working across Servil Software Factory repositories. Human-facing engineering explanations live in the [Servil Software Factory Manual](manual/01-philosophy.md).

Read this handbook at the start of a session and after context compaction.

## Six triggers — pause before writing code

1. **Adding a mechanism, mode, cache, or bridge?** Simplify or delete first. Read your diff as an inventory: every type, flag, file, and rule must earn its place. Collapse duplicates into one implementation with multiple callers.
2. **Leaving a half-migration, duplicate, or "later" cleanup?** Finish in one landing and delete superseded paths in the same commit without spending time benchmarking dead code. After a wave of features, run a dedicated whole-module cross-family [Simplicity Audit](manual/simplicity-audit-prompt.md) separately from bug audits.
3. **Writing "caller must..." in a comment, or adding a crate?** Move invariants into private fields, checked constructors, newtypes, state machines, and RAII guards so internal and external callers go through the same checked doors. Shift obligations from callee to caller case by case when it simplifies the callee, avoids runtime checks or copies, or preserves future-hardware headroom. Keep critical safety checks active in release builds (fail stop, no silent fallbacks), document every `unsafe` (`// Sound:`) and shipped `debug_assert!` (`// Debug-only:`), prefer small owned code over dependencies, hash-pin every CI/build input, and keep [`git-bolt`](guides/git-bolt-contributors.md) active (`--stamp-commits` + digest-bound tags).
4. **Adding a check, hitting a flake/hang twice, or waiting serially?** Practice Causal Testing (below). Never repeat a hang-and-wait cycle twice — fix the root cause. Overlap independent fast gates, and hold heavy dedicated-hardware timing runs until fast gates and one-round cross-family landing review pass.
5. **Touching hot code, resource lifetimes, or timing?** Speed, efficiency, and halting are part of correctness. Use crash-only lifetimes for process/thread singletons and caller workspaces; free dynamically constructed library objects cleanly. Count cache lines, page faults, and cross-core traffic. Measure natively on quiet dedicated fleet hosts (`bench-hashes`, alternating fresh layouts, all cells judged together); VMs are best-effort only.
6. **Writing docs or supporting a platform?** One audience per document; positive framing; explicit boundaries. Classify targets cleanly as Tier 1 (Linux x86-64, Windows x86-64, macOS AArch64, Linux AArch64, plus bare-metal `*-unknown-none` sharing those kernels) or Tier 2 (64-bit RISC-V, Arm Cortex-M), refusing unlisted targets clearly at build time. Waive any check that cannot observe a change in one checkable sentence.

## Causal Testing playbook (every commit)

1. **Write the witness test first.** Reproduce the bug, enforce the new contract, or add a `compile_fail` doctest (paired with a compiling `no_run` positive control) through the public API whenever possible. Run it on `BASE` and confirm it catches the bug (turns red).
2. **Check the five blind spots:** exact boundaries (`0`, `1`, `threshold ± 1`, max/overflow), independent expected answers (fixed golden vectors, never testing a predicate against itself), negative/fail-stop paths, positive controls alongside `compile_fail`, and arithmetic dispatch/work counters when two paths return the same answer.
3. **Implement the minimal change** and run `cargo causal --base origin/<base>` (declaring `Causal-Mode: fix|api|perf|refactor` honestly in commit trailers; never write circular tests just to force a red run).
4. **Run one-round cross-family landing review** using a model from a different family than the author. The reviewer invents 3–5 realistic semantic faults, plants each in a scratch copy, runs tests, and flags any surviving fault. Hold landing **only** for wrong results, UB/memory unsafety, crashes/panics, hangs/deadlocks, or real slowdowns (`> 2%`). File non-blocking polish as follow-ups.
5. **Gate heavy timing behind fast gates + landing review:** submit dedicated-hardware `cells` runs only after fast correctness checks and landing review pass.

## New-Surface QA Contract

Whenever a change introduces a new target/ISA, verifier/gate, runtime mode, or public subsystem, include in the same landing:

1. **Planted-fault / negative test** proving the new check rejects violations (`Causal-Mode: refactor|perf` never exempts verifier or gate code from runnable tests).
2. **Toolchain invariance:** use concrete instructions (not assembler-dependent pseudo-ops) in proved code, and verify on CI's oldest supported toolchain as well as the build host.
3. **Auto-discovering completeness wiring:** register new suites/families automatically in CI, proof runners, and shared contract tests rather than hardcoded allowlists.
4. **Four-line New-Surface QA Receipt** in the PR/landing summary naming: (a) claimed invariants, (b) planted faults that proved rejection, (c) CI/toolchain matrix running them, and (d) what remains outside them.

## Release, audit, and workload checklists

- **Ad-hoc LLM calls & pre-registered audits:** Use `python3 tools/audit_run.py ask` / `build` / `run` (never hand-roll OpenRouter requests) so provider completion ceilings (`256k` Google, `128k` Anthropic/OpenAI), provider-specific reasoning controls (`reasoning.max_tokens <= 64k` for `anthropic/*`; `reasoning.effort` for `google/*` and `openai/*`), SSE streaming, and the 2-step ceiling-recovery ladder apply automatically. For pre-release audits, commit and externally archive `PREREGISTRATION.md`, `manifest.json`, and `prompts.json` *before* spending a token, commit raw report hashes immediately if holding under responsible-disclosure embargo, verify every finding at primary source (`FIXED` / `REFUTED-AT-SOURCE` / `ACCEPTED-LIMIT`), and publish raw reports unedited once remediated. Manifest schema (`schema: "ssf-preregistered-audit-v1"`, `mode: "git-diff" | "git-files"`):

```json
{
  "schema": "ssf-preregistered-audit-v1",
  "release": "vX.Y.Z",
  "repository": "https://github.com/servil-software-factory/<repo>",
  "base_ref": "vPREV+b3-<52-crockford>",
  "candidate_commit": "<40-or-64-hex>",
  "candidate_bolt_id": "b3:<52-crockford>",
  "models": [
    { "id": "<family-a>/<model-id>", "reasoning_effort": "high", "temperature": 0.2 },
    { "id": "<family-b>/<model-id>", "reasoning_effort": "high", "temperature": 0.2 }
  ],
  "partitions": [
    { "name": "core-diff", "template": "prompt-template.txt", "mode": "git-diff", "paths": ["src/", "SPEC.md"] }
  ]
}
```

- **Private security advisory playbook (`state: triage`):** Keep all advisory IDs, PoCs, and exploit details strictly private until a patched release is live. Reproduce at primary source, hunt sibling bugs, build the minimal fix on a private local branch with red→green regression tests + planted-fault controls + cross-family landing review, ship the patched release with verified byte-reproducible artifacts (revoking the ephemeral publish token immediately), then publish the advisory (`triage → draft → published`) crediting the reporter and deciding explicitly whether to yank affected versions.
- **Release announcements:** Run the fresh-context cross-family editorial pass in [`manual/announcement-editor-prompt.md`](manual/announcement-editor-prompt.md) (separate passes for short social posts vs. GitHub Release notes; no technical implementation minutiae under "strict requirements").
- **Interleaved workloads:** Whenever SIMD dispatch thresholds or execution modes change, verify at least one interleaved real-caller workload (`blincs` KeyGen/Sign/Verify + mixed-size `b3sum`) on native hardware alongside `cells`.
- **Clean-`$HOME` CLI smoke tests:** Run installed CLI/hook binaries (`git-bolt`, `jj-bolt`, `b3sum`) in a clean temporary `$HOME` through real end-user workflows (`clone` normal/shallow/submodule, `fetch`, `rebase`, `worktree`, `tag`).
- **Two-layer benchmarking:** Keep internal realistic benchmarks (`bench-hashes`, `bench-sigs`) on quiet dedicated fleet hosts and external SUPERCOP/eBACS C99+assembly verification deterministic in per-PR CI (`SECCOMP_MODE_STRICT`, KATs, overlap safety), running `./do-part` on quiet native hosts at release time.
- **CI hygiene:** Keep Rust CodeQL disabled on Rust crates; keep heavy pinned external-mirror release containers off routine per-PR CI (run on tags, weekly schedule, and manual dispatch); path-scope ISA emulation jobs (`SDE`, `QEMU`) fail-closed to affected code.

## Preventing bitrot structurally

1. **Delete copies (default):** Never copy volatile version numbers, proof/test counts, toolchain pins, or benchmark numbers into static prose or HTML when a canonical file or live link exists.
2. **Generate with provenance when embedding:** Where a document genuinely embeds a chart or table, generate it deterministically from one canonical data source (`latest/<machine>/`), embed provenance (repo URL, commit/version, machine, date, reproduction command) both visibly and in metadata comments, and gate CI fail-closed with `--check`.
3. **Treat freshness scans as automation-bug detectors:** When a scan flags drift, add the missing generator/deletion instead of hand-patching the stale copy. Leave historical records (`CHANGELOG.md`, tagged release notes, published audit snapshots) untouched.
