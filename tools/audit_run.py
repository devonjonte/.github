#!/usr/bin/env python3
"""Deterministic runner for SSF Pre-Registered & Published Pre-Release Audits.

Subcommands:
  build  --manifest PATH --repo DIR --out-dir DIR
         Deterministically assemble every partition prompt from pinned Git
         objects + template, compute SHA-256 (and BLAKE3 if `b3sum` is on PATH),
         and write `PREREGISTRATION.md` + `prompts.json` (lock of prompt hashes).

  run    --manifest PATH --repo DIR --out-dir DIR [--api-url URL]
         Rebuild prompts, verify byte-for-byte hash parity against `prompts.json`,
         stream each pre-registered (model, partition) call via OpenRouter, and
         record raw unedited outputs + wall-clock seconds, tokens, and USD cost
         into `runs.json` and `raw/*.raw.md`.

  report --manifest PATH --out-dir DIR
         Render `REPORT.md` containing the wall-clock/token/USD disclosure table,
         raw report links, and a finding-disposition ledger skeleton.

  ask    --model MODEL [--three-families] [--effort high] [--prompt-file PATH] [--out-dir DIR]
         Run ad-hoc OpenRouter reasoning calls (Simplicity Audits, Rule 2 reviews,
         editing passes) under the exact same fail-closed token-budget and ceiling-
         recovery guardrails as pre-registered audits.

Uses Python 3 standard library only. Never prints API keys.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SCHEMA = "ssf-preregistered-audit-v1"
DEFAULT_API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODELS_URL = "https://openrouter.ai/api/v1/models"
DEFAULT_MAX_TOKENS = 128_000
HIGH_CAP_DEFAULT_MAX_TOKENS = 256_000
DEFAULT_ANTHROPIC_MAX_REASONING = 64_000
DEFAULT_MIN_OUTPUT_TOKENS = 32_000
MIN_SAFE_MAX_TOKENS = 65_536
MIN_REASONING_BUDGET = 16_384
MAX_RECOMMENDED_PARTITION_BYTES = 120_000
MAX_RECOVERY_ATTEMPTS = 2
DEFAULT_TIMEOUT_SECONDS = 900
GZIP_MIN_BYTES = 4096
EFFORT_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
# Default OpenRouter provider routing overrides (matching ops/pi/pi-openrouter-neon-setup.sh):
# pin Gemini Neon strictly to google-ai-studio rather than silently falling back to google-vertex/global.
DEFAULT_PROVIDER_ROUTING: dict[str, dict] = {
    "google/gemini-4-neon": {"order": ["google-ai-studio"], "allow_fallbacks": False},
    "~google/gemini-neon-latest": {"order": ["google-ai-studio"], "allow_fallbacks": False},
}
# Hard completion caps enforced by pinned OpenRouter provider endpoints when `allow_fallbacks: False`.
# OpenRouter's `/models` `top_provider.max_completion_tokens` reflects the highest endpoint (e.g.
# `google-vertex/global` at 943,718), whereas standard `google-ai-studio` caps at 65,536 and returns
# HTTP 404 when `max_tokens > 65,536` is sent with `allow_fallbacks: False`.
PINNED_PROVIDER_MAX_TOKENS: dict[str, int] = {
    "google-ai-studio": 65_536,
}
THREE_FAMILIES = [
    "anthropic/claude-fable-5.2",
    "google/gemini-4-neon",
    "openai/gpt-6.3-astra",
]


def resolve_provider_routing(model_cfg: dict) -> dict | None:
    """Resolve OpenRouter `provider` routing preference (explicit model_cfg['provider'] wins; {} disables)."""
    if "provider" in model_cfg:
        raw = model_cfg["provider"]
        return dict(raw) if isinstance(raw, dict) and raw else None
    default = DEFAULT_PROVIDER_ROUTING.get(str(model_cfg.get("id", "")).strip().lower())
    return dict(default) if default else None


def resolve_pinned_provider_cap(model_cfg: dict) -> int | None:
    """Return the strictest completion cap when `provider` pins exclusively to known capped endpoints."""
    routing = resolve_provider_routing(model_cfg)
    if not routing or routing.get("allow_fallbacks", True):
        return None
    order = routing.get("order")
    if not isinstance(order, list) or not order:
        return None
    caps = [PINNED_PROVIDER_MAX_TOKENS.get(str(p).strip().lower()) for p in order]
    if all(c is not None for c in caps):
        return max(int(c) for c in caps if c is not None)
    return None


def snap_effort(requested: str, supported_efforts: list[str] | tuple[str, ...] | None) -> str:
    """Snap `requested` reasoning effort to the nearest supported effort in EFFORT_ORDER."""
    if not supported_efforts:
        return requested
    supported = [str(e).lower() for e in supported_efforts]
    req = requested.lower()
    if req in supported:
        return req
    if req in EFFORT_ORDER:
        req_idx = EFFORT_ORDER.index(req)
        lower = [e for e in EFFORT_ORDER[:req_idx] if e in supported]
        if lower:
            return lower[-1]
        higher = [e for e in EFFORT_ORDER[req_idx + 1 :] if e in supported]
        if higher:
            return higher[0]
    return supported[0]


def supports_explicit_reasoning_cap(model_id: str) -> bool:
    """Empirically verified OpenRouter rule (2026-12-14 live probes):
    - `anthropic/*` strictly enforces `reasoning.max_tokens` below `max_tokens`.
    - `google/*` IGNORES `reasoning.max_tokens` (probe: requested 500, spent 1,420)
      and honors `reasoning.effort` (`low`=778 vs `high`=1,369).
    - `openai/*` ignores `reasoning.max_tokens` and honors `reasoning.effort`.
    """
    return model_id.lower().startswith("anthropic/")


def resolve_token_budget(
    model_cfg: dict,
    provider_cap: int | None = None,
    supported_efforts: list[str] | tuple[str, ...] | None = None,
) -> dict:
    """Resolve safe completion & reasoning token budgets so reasoning cannot hit `finish=length`.

    - Never omits `max_tokens` (avoids OpenRouter's silent 65,536-token default ceiling).
    - For effort-based high-ceiling providers (such as `google/gemini-4-neon`, whose
      `max_completion_tokens` is 943,718) without a smaller explicit `max_tokens`, defaults
      to `256,000` (clamped to `provider_cap`) so deep reasoning bursts finish cleanly.
    - For `anthropic/*` (which enforces `reasoning.max_tokens`), caps default reasoning at
      `min(64,000, effective_max - min_output_tokens)` so at least 64,000 tokens remain
      for visible output at `max_tokens = 128,000`.
    """
    model_id = str(model_cfg["id"])
    allow_small = bool(model_cfg.get("allow_small_budget", False))
    pinned_cap = resolve_pinned_provider_cap(model_cfg)
    if pinned_cap is not None:
        provider_cap = min(provider_cap, pinned_cap) if provider_cap and provider_cap > 0 else pinned_cap
    explicit_max = model_cfg.get("max_tokens")
    if explicit_max is not None:
        requested_max = int(explicit_max)
    elif not supports_explicit_reasoning_cap(model_id) and (
        (provider_cap is not None and provider_cap >= HIGH_CAP_DEFAULT_MAX_TOKENS)
        or (provider_cap is None and model_id.lower().startswith("google/"))
    ):
        requested_max = HIGH_CAP_DEFAULT_MAX_TOKENS
    else:
        requested_max = DEFAULT_MAX_TOKENS
    min_output = int(model_cfg.get("min_output_tokens") or DEFAULT_MIN_OUTPUT_TOKENS)
    effort = snap_effort(str(model_cfg.get("reasoning_effort", "high")), supported_efforts)

    if requested_max < MIN_SAFE_MAX_TOKENS and not allow_small:
        raise ValueError(
            f"model {model_id!r} sets max_tokens={requested_max} (< {MIN_SAFE_MAX_TOKENS}); "
            "raise max_tokens (default 128000) or set allow_small_budget=true explicitly"
        )
    effective_max = min(requested_max, provider_cap) if provider_cap and provider_cap > 0 else requested_max
    if min_output < 4096 and not allow_small:
        raise ValueError(f"model {model_id!r} sets min_output_tokens={min_output} (< 4096)")
    if effective_max <= min_output:
        if allow_small:
            min_output = max(1024, effective_max // 4)
        else:
            raise ValueError(
                f"model {model_id!r} effective max_tokens={effective_max} leaves no reasoning room above min_output_tokens={min_output}"
            )

    explicit_rcap = model_cfg.get("reasoning_max_tokens")
    if explicit_rcap is not None:
        rcap = int(explicit_rcap)
        max_allowed_rcap = effective_max - min_output
        if rcap > max_allowed_rcap:
            if allow_small:
                rcap = max_allowed_rcap
            else:
                raise ValueError(
                    f"model {model_id!r} reasoning_max_tokens={rcap} exceeds max_tokens - min_output_tokens ({max_allowed_rcap})"
                )
        reasoning_param: dict = {"max_tokens": max(1024, rcap)}
    elif supports_explicit_reasoning_cap(model_id) and effort in ("high", "xhigh", "medium", "low"):
        cap_room = effective_max - min_output
        if cap_room < MIN_REASONING_BUDGET and not allow_small:
            raise ValueError(
                f"model {model_id!r} leaves only {cap_room} reasoning tokens (< {MIN_REASONING_BUDGET}); "
                "raise max_tokens or lower min_output_tokens"
            )
        default_ceiling = min(cap_room, DEFAULT_ANTHROPIC_MAX_REASONING)
        scale = {"xhigh": 1.0, "high": 1.0, "medium": 0.65, "low": 0.35}[effort]
        rcap = max(MIN_REASONING_BUDGET if not allow_small else 1024, int(default_ceiling * scale))
        rcap = min(rcap, cap_room)
        reasoning_param = {"max_tokens": rcap}
    else:
        reasoning_param = {"effort": effort}

    return {
        "max_tokens": effective_max,
        "min_output_tokens": min_output,
        "reasoning": reasoning_param,
        "reasoning_effort": effort,
        "pinned_cap": pinned_cap,
    }


def make_ceiling_recovery_budget(budget: dict, provider_cap: int | None = None) -> dict:
    """Compute the next step on the pre-registered recovery ladder after `finish_reason == 'length'`.

    - Expands `max_tokens` up to `min(256,000, effective_cap)` when headroom remains.
    - Steps down `reasoning.effort` (`xhigh`/`high` -> `medium` -> `low`) for effort-based
      models (`google/*`, `openai/*`), or halves `reasoning.max_tokens` (`64k` -> `32k` -> `16k`)
      for `anthropic/*`.
    """
    pinned_cap = budget.get("pinned_cap")
    if pinned_cap is not None:
        provider_cap = min(provider_cap, int(pinned_cap)) if provider_cap and provider_cap > 0 else int(pinned_cap)
    max_tok = int(budget["max_tokens"])
    if provider_cap and provider_cap > max_tok:
        max_tok = min(provider_cap, max(max_tok * 2, HIGH_CAP_DEFAULT_MAX_TOKENS))
    reasoning = dict(budget["reasoning"])
    if "max_tokens" in reasoning:
        prev_cap = int(reasoning["max_tokens"])
        new_cap = max(MIN_REASONING_BUDGET, min(prev_cap // 2, max_tok // 2))
        new_cap = min(new_cap, max(1024, max_tok - max(int(budget["min_output_tokens"]), 32_000)))
        reasoning = {"max_tokens": new_cap}
    else:
        prev_eff = str(reasoning.get("effort", "high"))
        next_eff = "medium" if prev_eff in ("high", "xhigh") else "low"
        reasoning = {"effort": next_eff}
    return {**budget, "max_tokens": max_tok, "reasoning": reasoning}


def fetch_provider_model_caps(api_url: str) -> dict[str, dict]:
    """Best-effort fetch of live OpenRouter model metadata (`max_completion_tokens`, `supported_parameters`)."""
    if "openrouter.ai" not in api_url:
        return {}
    try:
        req = urllib.request.Request(DEFAULT_MODELS_URL, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            rows = json.loads(r.read().decode("utf-8")).get("data") or []
        out: dict[str, dict] = {}
        for row in rows:
            mid = row.get("id")
            if not mid:
                continue
            tp = row.get("top_provider") or {}
            reasoning_meta = row.get("reasoning") if isinstance(row.get("reasoning"), dict) else {}
            efforts = reasoning_meta.get("supported_efforts")
            out[mid] = {
                "max_completion_tokens": tp.get("max_completion_tokens"),
                "supported_parameters": set(row.get("supported_parameters") or []),
                "supported_efforts": list(efforts) if isinstance(efforts, list) and efforts else None,
            }
        return out
    except Exception:
        return {}


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def blake3_hex_optional(data: bytes) -> str | None:
    b3 = shutil.which("b3sum")
    if not b3:
        return None
    res = subprocess.run([b3, "--no-names", "-"], input=data, capture_output=True)
    if res.returncode == 0:
        tok = res.stdout.decode("utf-8", errors="ignore").strip().split()[0]
        if len(tok) == 64 and all(c in "0123456789abcdef" for c in tok):
            return tok
    return None


def slugify(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")


def load_manifest(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise ValueError(f"manifest schema must be {SCHEMA!r}, got {data.get('schema')!r}")
    for key in ("release", "repository", "candidate_commit", "candidate_bolt_id", "models", "partitions"):
        if not data.get(key):
            raise ValueError(f"manifest missing required non-empty field {key!r}")
    if not isinstance(data["models"], list) or len(data["models"]) < 1:
        raise ValueError("manifest `models` must be a non-empty list")
    if not isinstance(data["partitions"], list) or len(data["partitions"]) < 1:
        raise ValueError("manifest `partitions` must be a non-empty list")
    return data


def git_bytes(repo: Path, args: list[str]) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["LC_ALL"] = "C"
    res = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=str(repo),
        env=env,
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.decode('utf-8', errors='replace').strip()}")
    return res.stdout


def assemble_partition_prompt(manifest: dict, manifest_dir: Path, repo: Path, part: dict) -> bytes:
    tpl_path = manifest_dir / part["template"]
    template = tpl_path.read_text(encoding="utf-8")
    if "{{CONTEXT}}" not in template:
        raise ValueError(
            f"partition {part['name']!r} template {str(tpl_path)!r} is missing required '{{{{CONTEXT}}}}' placeholder"
        )
    mode = part["mode"]
    paths = list(part.get("paths") or [])
    if not paths:
        raise ValueError(f"partition {part['name']!r} requires non-empty `paths`")
    head = manifest["candidate_commit"]
    if mode == "git-diff":
        base = part.get("base_ref") or manifest.get("base_ref")
        if not base:
            raise ValueError(f"partition {part['name']!r} uses mode='git-diff' without `base_ref`")
        payload = git_bytes(repo, ["diff", "--no-ext-diff", "--no-color", f"{base}..{head}", "--", *paths]).decode("utf-8", errors="replace")
    elif mode == "git-files":
        chunks: list[str] = []
        for p in paths:
            content = git_bytes(repo, ["show", f"{head}:{p}"]).decode("utf-8", errors="replace")
            chunks.append(f"\n===== FILE: {p} ({len(content.splitlines())} lines) =====\n{content}")
        payload = "\n".join(chunks)
    else:
        raise ValueError(f"unsupported partition mode {mode!r} (expected 'git-diff' or 'git-files')")

    rendered = (
        template.replace("{{RELEASE}}", str(manifest["release"]))
        .replace("{{REPOSITORY}}", str(manifest["repository"]))
        .replace("{{BASE_REF}}", str(part.get("base_ref") or manifest.get("base_ref") or ""))
        .replace("{{CANDIDATE_COMMIT}}", head)
        .replace("{{CANDIDATE_BOLT_ID}}", str(manifest["candidate_bolt_id"]))
        .replace("{{PARTITION_NAME}}", str(part["name"]))
        .replace("{{CONTEXT}}", payload)
    )
    return rendered.encode("utf-8")


def build_prompts(manifest_path: Path, repo: Path, out_dir: Path) -> dict:
    manifest = load_manifest(manifest_path)
    manifest_dir = manifest_path.resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)
    prompts_dir = out_dir / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)

    prompt_records: list[dict] = []
    for part in manifest["partitions"]:
        name = part["name"]
        raw = assemble_partition_prompt(manifest, manifest_dir, repo, part)
        if len(raw) > MAX_RECOMMENDED_PARTITION_BYTES and not part.get("allow_oversized_partition", False):
            raise ValueError(
                f"partition {name!r} is {len(raw):,} bytes (> {MAX_RECOMMENDED_PARTITION_BYTES:,} byte cap); "
                "split into smaller partitions so reasoning models do not exhaust completion budgets "
                "(or set allow_oversized_partition=true explicitly)"
            )
        s256 = sha256_hex(raw)
        b3 = blake3_hex_optional(raw)
        prompt_file = prompts_dir / f"{slugify(name)}.txt"
        prompt_file.write_bytes(raw)
        prompt_records.append(
            {
                "name": name,
                "mode": part["mode"],
                "template": part["template"],
                "paths": part["paths"],
                "bytes": len(raw),
                "lines": raw.count(b"\n"),
                "sha256": s256,
                "blake3": b3,
            }
        )

    resolved_models: list[dict] = []
    for m in manifest["models"]:
        budget = resolve_token_budget(m)
        resolved_models.append({**m, "resolved_budget": budget})

    lock = {
        "schema": SCHEMA,
        "release": manifest["release"],
        "repository": manifest["repository"],
        "base_ref": manifest.get("base_ref"),
        "candidate_commit": manifest["candidate_commit"],
        "candidate_bolt_id": manifest["candidate_bolt_id"],
        "models": resolved_models,
        "prompts": prompt_records,
    }
    (out_dir / "prompts.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")

    repo_url = str(manifest["repository"]).rstrip("/")
    cand = str(manifest["candidate_commit"])
    base_ref = manifest.get("base_ref")
    if base_ref:
        base_enc = str(base_ref).replace("+", "%2B")
        base_md = f"[`{base_ref}`]({repo_url}/releases/tag/{base_enc})" if str(base_ref).startswith("v") else f"[`{base_ref}`]({repo_url}/tree/{base_ref})"
    else:
        base_md = "`clean-room (whole files)`"

    lines = [
        f"# Pre-Registration: {manifest['release']} Security & Correctness Audit",
        "",
        "Committed and published **before** running any audit model so the target commit, model choices, prompt template, and exact assembled context are immutable and byte-reproducible.",
        "",
        "## Target & Pre-Registration Artifacts",
        f"- **Repository:** {repo_url}",
        f"- **Release:** `{manifest['release']}`",
        f"- **Base ref:** {base_md}",
        f"- **Candidate commit:** [`{cand}`]({repo_url}/tree/{cand})",
        f"- **Canonical `git-bolt` BLAKE3 ID:** `{manifest['candidate_bolt_id']}`",
        f"- **Machine-readable manifest:** [`{manifest_path.name}`]({manifest_path.name})",
        "- **Locked prompt digests:** [`prompts.json`](prompts.json)",
        "",
        "## Pre-Registered Models & Parameters",
        "| Model ID | Max Tokens | Reasoning Budget / Effort | Reserved Output | Temperature |",
        "|---|---:|---|---:|---|",
    ]
    for m in resolved_models:
        b = m["resolved_budget"]
        r_desc = f"`max_tokens={b['reasoning']['max_tokens']:,}`" if "max_tokens" in b["reasoning"] else f"`effort={b['reasoning']['effort']}`"
        lines.append(
            f"| `{m['id']}` | `{b['max_tokens']:,}` | {r_desc} | `{b['min_output_tokens']:,}` | `{m.get('temperature', 0.2)}` |"
        )

    lines += [
        "",
        "## Deterministic Prompt Partitions",
        "| Partition | Mode | Template | Bytes | SHA-256 | BLAKE3 |",
        "|---|---|---|---:|---|---|",
    ]
    for pr in prompt_records:
        b3_col = f"`{pr['blake3']}`" if pr["blake3"] else "*(n/a)*"
        tpl = pr["template"]
        lines.append(f"| `{pr['name']}` | `{pr['mode']}` | [`{tpl}`]({tpl}) | {pr['bytes']} | `{pr['sha256']}` | {b3_col} |")

    lines += ["", "## Exact Context Files per Partition"]
    for pr in prompt_records:
        lines.append(f"- **`{pr['name']}`** (`{pr['mode']}`):")
        for rel_p in pr["paths"]:
            if rel_p.endswith("/"):
                lines.append(f"  - [`{rel_p}`]({repo_url}/tree/{cand}/{rel_p.rstrip('/')})")
            else:
                lines.append(f"  - [`{rel_p}`]({repo_url}/blob/{cand}/{rel_p})")

    unique_templates: list[str] = []
    for pr in prompt_records:
        if pr["template"] not in unique_templates:
            unique_templates.append(pr["template"])
    lines += ["", "## Prompt Template(s) Verbatim"]
    for tpl in unique_templates:
        tpl_text = (manifest_dir / tpl).read_text(encoding="utf-8").rstrip("\n")
        fence = "~~~~" if "```" in tpl_text else "```"
        lines += [
            f"### [`{tpl}`]({tpl})",
            f"{fence}text",
            tpl_text,
            fence,
            "",
        ]

    lines += [
        "## Reproduce Exact Prompts",
        "Using [`servil-software-factory/.github/tools/audit_run.py`](https://github.com/servil-software-factory/.github/blob/main/tools/audit_run.py):",
        "```sh",
        f"python3 audit_run.py build --manifest audits/{manifest['release']}/{manifest_path.name} --repo . --out-dir audits/{manifest['release']}",
        "```",
        "",
        "## Disposition Rules (Stated Upfront)",
        "- Every finding is verified at primary source and classified `FIXED`, `REFUTED-AT-SOURCE`, or `ACCEPTED-LIMIT`.",
        "- Explicit completion budgets (`max_tokens` + provider-verified reasoning controls) are enforced automatically (`256,000` + `reasoning.effort` for high-ceiling effort models like `google/*`; `128,000` + `reasoning.max_tokens <= 64,000` for `anthropic/*`; `128,000` + `reasoning.effort` for `openai/*`). If a run still finishes with `finish_reason=length` (or non-filter 0-byte text), a pre-registered 2-step recovery ladder steps reasoning down (`high -> medium -> low` or `64k -> 32k -> 16k`, raising `max_tokens` where provider headroom exists) while archiving and accounting for **all** attempts verbatim in `runs.json` and `REPORT.md`. `content_filter` outcomes are archived verbatim without wasteful identical retries.",
        "- Complete unedited raw reports, wall-clock duration, token counts, and USD cost are published in `REPORT.md` after remediation of any serious issue affecting current users.",
        "",
    ]
    (out_dir / "PREREGISTRATION.md").write_text("\n".join(lines), encoding="utf-8")
    return lock


def resolve_openrouter_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY")
    if key:
        return key.strip()
    for p in (Path.home() / "openrouter-api-key.private.txt", Path.home() / "secrets" / "openrouter-api-key.txt"):
        if p.is_file():
            m = re.search(r"sk-or-v1-[A-Za-z0-9_-]+", p.read_text(errors="ignore"))
            if m:
                return m.group(0)
    raise RuntimeError("OPENROUTER_API_KEY not set and no local OpenRouter key file found")


def _extract_delta_text(delta: dict) -> str:
    content = delta.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return ""


def stream_openrouter(
    api_url: str,
    api_key: str,
    model_cfg: dict,
    prompt_text: str,
    timeout_s: int = DEFAULT_TIMEOUT_SECONDS,
    budget: dict | None = None,
    supported_params: set[str] | None = None,
    gzip_request: bool = True,
) -> dict:
    resolved = budget or resolve_token_budget(model_cfg)
    payload: dict = {
        "model": model_cfg["id"],
        "messages": [{"role": "user", "content": prompt_text}],
        "max_tokens": resolved["max_tokens"],
        "reasoning": resolved["reasoning"],
        "stream": True,
    }
    if supported_params is None or "temperature" in supported_params:
        payload["temperature"] = model_cfg.get("temperature", 0.2)
    provider = resolve_provider_routing(model_cfg)
    if provider is not None:
        payload["provider"] = provider
    raw_body = json.dumps(payload).encode("utf-8")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body_bytes = raw_body
    if gzip_request and len(raw_body) >= GZIP_MIN_BYTES:
        compressed = gzip.compress(raw_body, compresslevel=6)
        if len(compressed) < len(raw_body):
            body_bytes = compressed
            headers["Content-Encoding"] = "gzip"
    req = urllib.request.Request(api_url, data=body_bytes, headers=headers)
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t0 = time.monotonic()
    chunks: list[str] = []
    usage: dict = {}
    resp_id = ""
    finish_reason = ""
    with urllib.request.urlopen(req, timeout=timeout_s) as r:
        for raw_line in r:
            line = raw_line.decode("utf-8", errors="ignore").strip()
            if not line.startswith("data: "):
                continue
            data = line[6:]
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
            except json.JSONDecodeError:
                continue
            if not resp_id and obj.get("id"):
                resp_id = str(obj["id"])
            if obj.get("usage"):
                usage = obj["usage"]
            for ch in obj.get("choices") or []:
                if ch.get("finish_reason"):
                    finish_reason = str(ch["finish_reason"])
                delta_text = _extract_delta_text(ch.get("delta") or {})
                if delta_text:
                    chunks.append(delta_text)
    elapsed = round(time.monotonic() - t0, 2)
    finished_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = "".join(chunks)
    comp_details = usage.get("completion_tokens_details") or {}
    return {
        "response_id": resp_id,
        "finish_reason": finish_reason or "unknown",
        "max_tokens_sent": resolved["max_tokens"],
        "reasoning_sent": resolved["reasoning"],
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "elapsed_seconds": elapsed,
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
        "reasoning_tokens": int(comp_details.get("reasoning_tokens") or 0),
        "cost_usd": float(usage.get("cost") or 0.0),
        "text": text,
    }


def _run_model_partitions(
    m: dict,
    partitions: list[dict],
    assembled: dict[str, bytes],
    expected_by_name: dict[str, str],
    out_dir: Path,
    api_url: str,
    api_key: str,
    timeout_s: int,
    provider_meta: dict[str, dict],
) -> list[dict]:
    pmeta = provider_meta.get(m["id"]) or {}
    provider_cap = pmeta.get("max_completion_tokens")
    supported_efforts = pmeta.get("supported_efforts")
    base_budget = resolve_token_budget(m, provider_cap=provider_cap, supported_efforts=supported_efforts)
    supported_params = pmeta.get("supported_parameters") or None
    model_runs: list[dict] = []

    for part in partitions:
        pname = part["name"]
        prompt_text = assembled[pname].decode("utf-8")
        cur_budget = base_budget
        for attempt in range(1, MAX_RECOVERY_ATTEMPTS + 2):
            res = stream_openrouter(
                api_url, api_key, m, prompt_text, timeout_s=timeout_s, budget=cur_budget, supported_params=supported_params
            )
            text = res.pop("text")
            raw_bytes = text.encode("utf-8")
            is_content_filter = res["finish_reason"] == "content_filter"
            hit_ceiling = res["finish_reason"] == "length" or (len(text.strip()) == 0 and not is_content_filter)
            has_next = attempt <= MAX_RECOVERY_ATTEMPTS

            if not hit_ceiling or not has_next:
                raw_rel = f"raw/{slugify(m['id'])}--{slugify(pname)}.raw.md"
                (out_dir / raw_rel).write_bytes(raw_bytes)
                rec = {
                    "model": m["id"],
                    "partition": pname,
                    "attempt": attempt,
                    **({"recovery_from_attempt": attempt - 1} if attempt > 1 else {}),
                    "prompt_sha256": expected_by_name[pname],
                    "raw_file": raw_rel,
                    "raw_sha256": sha256_hex(raw_bytes),
                    "raw_blake3": blake3_hex_optional(raw_bytes),
                    **res,
                }
                model_runs.append(rec)
                att_note = f" attempt {attempt}" if attempt > 1 else ""
                print(
                    f"{m['id']} [{pname}]{att_note}: {rec['elapsed_seconds']}s, finish={rec['finish_reason']}, "
                    f"prompt={rec['prompt_tokens']} comp={rec['completion_tokens']} "
                    f"(reasoning={rec['reasoning_tokens']}), ${rec['cost_usd']:.4f} -> {raw_rel}",
                    flush=True,
                )
                break

            # Pre-registered automatic ceiling recovery: archive failed attempt verbatim & step down budget.
            raw_rel_prev = f"raw/{slugify(m['id'])}--{slugify(pname)}.attempt{attempt}.raw.md"
            (out_dir / raw_rel_prev).write_bytes(raw_bytes)
            rec_prev = {
                "model": m["id"],
                "partition": pname,
                "attempt": attempt,
                "ceiling_recovery_triggered": True,
                **({"recovery_from_attempt": attempt - 1} if attempt > 1 else {}),
                "prompt_sha256": expected_by_name[pname],
                "raw_file": raw_rel_prev,
                "raw_sha256": sha256_hex(raw_bytes),
                "raw_blake3": blake3_hex_optional(raw_bytes),
                **res,
            }
            model_runs.append(rec_prev)
            next_budget = make_ceiling_recovery_budget(cur_budget, provider_cap=provider_cap)
            print(
                f"WARN {m['id']} [{pname}] attempt {attempt} hit ceiling (finish={rec_prev['finish_reason']}, bytes={len(raw_bytes)}); "
                f"archived -> {raw_rel_prev}, running pre-registered recovery attempt {attempt + 1} "
                f"(max_tokens={next_budget['max_tokens']}, reasoning={next_budget['reasoning']})...",
                flush=True,
            )
            cur_budget = next_budget
    return model_runs


def run_audits(
    manifest_path: Path,
    repo: Path,
    out_dir: Path,
    api_url: str,
    timeout_s: int,
    parallel_models: bool = True,
) -> dict:
    manifest = load_manifest(manifest_path)
    lock_path = out_dir / "prompts.json"
    if not lock_path.is_file():
        raise RuntimeError(f"missing pre-registered {lock_path} (run `build` and commit pre-registration first)")
    expected_lock = json.loads(lock_path.read_text(encoding="utf-8"))
    expected_by_name = {p["name"]: p["sha256"] for p in expected_lock["prompts"]}

    manifest_dir = manifest_path.resolve().parent
    assembled: dict[str, bytes] = {}
    for part in manifest["partitions"]:
        raw = assemble_partition_prompt(manifest, manifest_dir, repo, part)
        got = sha256_hex(raw)
        want = expected_by_name.get(part["name"])
        if got != want:
            raise RuntimeError(f"pre-registration mismatch on partition {part['name']!r}: rebuilt sha256={got}, pre-registered={want}")
        assembled[part["name"]] = raw

    api_key = resolve_openrouter_key()
    provider_meta = fetch_provider_model_caps(api_url)
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    t_wall0 = time.monotonic()
    runs: list[dict] = []

    if parallel_models and len(manifest["models"]) > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(manifest["models"])) as pool:
            futs = [
                pool.submit(
                    _run_model_partitions,
                    m,
                    manifest["partitions"],
                    assembled,
                    expected_by_name,
                    out_dir,
                    api_url,
                    api_key,
                    timeout_s,
                    provider_meta,
                )
                for m in manifest["models"]
            ]
            for fut in futs:
                runs.extend(fut.result())
    else:
        for m in manifest["models"]:
            runs.extend(
                _run_model_partitions(
                    m,
                    manifest["partitions"],
                    assembled,
                    expected_by_name,
                    out_dir,
                    api_url,
                    api_key,
                    timeout_s,
                    provider_meta,
                )
            )

    parallel_wall = round(time.monotonic() - t_wall0, 2)
    summary = {
        "schema": SCHEMA,
        "release": manifest["release"],
        "candidate_commit": manifest["candidate_commit"],
        "parallel_wall_clock_seconds": parallel_wall,
        "runs": runs,
    }
    (out_dir / "runs.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def render_report(manifest_path: Path, out_dir: Path) -> Path:
    manifest = load_manifest(manifest_path)
    runs_data = json.loads((out_dir / "runs.json").read_text(encoding="utf-8"))
    runs = runs_data["runs"]

    tot_s = sum(float(r["elapsed_seconds"]) for r in runs)
    tot_pt = sum(int(r["prompt_tokens"]) for r in runs)
    tot_ct = sum(int(r["completion_tokens"]) for r in runs)
    tot_rt = sum(int(r["reasoning_tokens"]) for r in runs)
    tot_usd = sum(float(r["cost_usd"]) for r in runs)

    par_s = runs_data.get("parallel_wall_clock_seconds")
    lines = [
        f"# Published Security & Correctness Audit Report: {manifest['release']}",
        "",
        f"- **Repository:** {manifest['repository']}",
        f"- **Pre-registration:** [`PREREGISTRATION.md`](PREREGISTRATION.md)",
        f"- **Candidate commit:** `{manifest['candidate_commit']}` (`git-bolt` BLAKE3 `{manifest['candidate_bolt_id']}`)",
    ]
    if par_s is not None:
        lines.append(f"- **Overall parallel wall-clock time:** `{float(par_s):.2f} s` (sum of per-run wall-clock times: `{tot_s:.2f} s`)")
    lines += [
        "",
        "## Execution Metrics (Wall-Clock Time, Tokens, USD)",
        "| Model | Partition | Finish | Wall-Clock (s) | Prompt Tok | Completion Tok | Reasoning Tok | Cost (USD) | Raw Report |",
        "|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in runs:
        fin = r.get("finish_reason", "stop")
        part_label = f"`{r['partition']}`" + (f" (attempt {r['attempt']})" if r.get("attempt", 1) > 1 or r.get("ceiling_recovery_triggered") else "")
        lines.append(
            f"| `{r['model']}` | {part_label} | `{fin}` | {r['elapsed_seconds']:.2f} | {r['prompt_tokens']:,} | "
            f"{r['completion_tokens']:,} | {r['reasoning_tokens']:,} | ${r['cost_usd']:.4f} | [`{r['raw_file']}`]({r['raw_file']}) |"
        )
    lines += [
        f"| **Total** | **{len(runs)} run(s)** | | **{tot_s:.2f}** | **{tot_pt:,}** | **{tot_ct:,}** | **{tot_rt:,}** | **${tot_usd:.4f}** | |",
        "",
        "## Primary-Source Finding Disposition Ledger",
        "*(Fill in every finding from each raw report after verifying at primary source and remediating user-affecting defects.)*",
        "",
        "| # | Model / Partition | Severity | Summary | Disposition (`FIXED` / `REFUTED-AT-SOURCE` / `ACCEPTED-LIMIT`) | Evidence / Fix PR |",
        "|---|---|---|---|---|---|",
        "",
    ]
    out_path = out_dir / "REPORT.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def run_ask(
    models: list[str],
    prompt_text: str,
    *,
    effort: str = "high",
    max_tokens: int | None = None,
    reasoning_max_tokens: int | None = None,
    allow_small_budget: bool = False,
    temperature: float | None = None,
    provider_order: list[str] | None = None,
    allow_fallbacks: bool | None = None,
    gzip_request: bool = True,
    out_dir: Path | None = None,
    api_url: str = DEFAULT_API_URL,
    timeout_s: int = DEFAULT_TIMEOUT_SECONDS,
) -> list[dict]:
    """Run one or more ad-hoc OpenRouter calls under the shared token-budget and recovery guardrails."""
    if not models:
        raise ValueError("pass at least one --model or --three-families")
    if len(models) > 1 and out_dir is None:
        raise ValueError("--out-dir DIR is required when running multiple models")

    # Validate budgets fail-closed BEFORE loading API keys or touching the network.
    cfgs: dict[str, dict] = {}
    for m in models:
        cfg: dict = {
            "id": m,
            "reasoning_effort": effort,
            "allow_small_budget": allow_small_budget,
        }
        if max_tokens is not None:
            cfg["max_tokens"] = max_tokens
        if reasoning_max_tokens is not None:
            cfg["reasoning_max_tokens"] = reasoning_max_tokens
        if temperature is not None:
            cfg["temperature"] = temperature
        if provider_order is not None:
            prov: dict = {"order": list(provider_order)}
            if allow_fallbacks is not None:
                prov["allow_fallbacks"] = allow_fallbacks
            cfg["provider"] = prov
        resolve_token_budget(cfg)
        cfgs[m] = cfg

    api_key = resolve_openrouter_key()
    provider_meta = fetch_provider_model_caps(api_url)
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    def _run_one(model_id: str) -> tuple[str, dict]:
        cfg = cfgs[model_id]
        pmeta = provider_meta.get(model_id) or {}
        provider_cap = pmeta.get("max_completion_tokens")
        supported_params = pmeta.get("supported_parameters") or None
        supported_efforts = pmeta.get("supported_efforts")
        cur_budget = resolve_token_budget(cfg, provider_cap=provider_cap, supported_efforts=supported_efforts)
        attempts: list[dict] = []
        text = ""
        res: dict = {}
        for attempt in range(1, MAX_RECOVERY_ATTEMPTS + 2):
            res = stream_openrouter(
                api_url,
                api_key,
                cfg,
                prompt_text,
                timeout_s=timeout_s,
                budget=cur_budget,
                supported_params=supported_params,
                gzip_request=gzip_request,
            )
            text = res.pop("text")
            attempts.append({"attempt": attempt, **res, "output_chars": len(text)})
            is_content_filter = res["finish_reason"] == "content_filter"
            hit_ceiling = res["finish_reason"] == "length" or (len(text.strip()) == 0 and not is_content_filter)
            if not hit_ceiling or attempt > MAX_RECOVERY_ATTEMPTS:
                break
            cur_budget = make_ceiling_recovery_budget(cur_budget, provider_cap=provider_cap)
        rec = {
            "model": model_id,
            "finish_reason": res.get("finish_reason", "unknown"),
            "elapsed_seconds": round(sum(a["elapsed_seconds"] for a in attempts), 2),
            "cost_usd": round(sum(a["cost_usd"] for a in attempts), 6),
            "output_chars": len(text),
            "attempts": attempts,
        }
        if out_dir is not None:
            (out_dir / f"{slugify(model_id)}.md").write_text(text, encoding="utf-8")
            print(
                f"DONE {model_id}: finish={rec['finish_reason']} {rec['elapsed_seconds']}s "
                f"out={rec['output_chars']} chars attempts={len(attempts)} cost=${rec['cost_usd']:.4f}",
                file=sys.stderr,
                flush=True,
            )
        return text, rec

    if len(models) == 1:
        text, rec = _run_one(models[0])
        if out_dir is not None:
            (out_dir / "runs.json").write_text(json.dumps([rec], indent=2) + "\n", encoding="utf-8")
        else:
            sys.stdout.write(text)
        return [rec]

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(models)) as ex:
        futs = [ex.submit(_run_one, m) for m in models]
        recs = [f.result()[1] for f in futs]
    assert out_dir is not None
    (out_dir / "runs.json").write_text(json.dumps(recs, indent=2) + "\n", encoding="utf-8")
    return recs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="SSF Pre-Registered Pre-Release Audit Runner")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="Deterministically build prompts & PREREGISTRATION.md")
    b.add_argument("--manifest", required=True, type=Path)
    b.add_argument("--repo", required=True, type=Path)
    b.add_argument("--out-dir", required=True, type=Path)

    r = sub.add_parser("run", help="Verify pre-registered prompt hashes & execute models")
    r.add_argument("--manifest", required=True, type=Path)
    r.add_argument("--repo", required=True, type=Path)
    r.add_argument("--out-dir", required=True, type=Path)
    r.add_argument("--api-url", default=DEFAULT_API_URL)
    r.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    r.add_argument("--sequential", action="store_true", help="Run model families sequentially instead of in parallel")

    rep = sub.add_parser("report", help="Render REPORT.md from runs.json")
    rep.add_argument("--manifest", required=True, type=Path)
    rep.add_argument("--out-dir", required=True, type=Path)

    a = sub.add_parser("ask", help="Run ad-hoc OpenRouter reasoning call(s) with fail-closed token budgets")
    a.add_argument("--model", action="append", default=[], help="OpenRouter model id (repeatable)")
    a.add_argument("--three-families", action="store_true", help="Run all three SSF leading-edge model families in parallel")
    a.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh"])
    a.add_argument("--max-tokens", type=int, default=None)
    a.add_argument("--reasoning-max-tokens", type=int, default=None)
    a.add_argument("--allow-small-budget", action="store_true")
    a.add_argument("--temperature", type=float, default=None)
    a.add_argument("--provider-order", default=None, help="Comma-separated OpenRouter provider order override (e.g. google-ai-studio)")
    a.add_argument("--allow-fallbacks", action=argparse.BooleanOptionalAction, default=None)
    a.add_argument("--no-gzip", action="store_true", help="Disable Content-Encoding: gzip compression on >= 4 KiB POST bodies")
    a.add_argument("--prompt-file", type=Path, default=None, help="Read prompt from file (default: stdin)")
    a.add_argument("--out-dir", type=Path, default=None, help="Write per-model .md + runs.json here (required for >1 model)")
    a.add_argument("--api-url", default=DEFAULT_API_URL)
    a.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)

    args = ap.parse_args(argv)
    if args.cmd == "build":
        lock = build_prompts(args.manifest, args.repo, args.out_dir)
        print(f"Built {len(lock['prompts'])} prompt(s) -> {args.out_dir / 'PREREGISTRATION.md'}")
    elif args.cmd == "run":
        run_audits(args.manifest, args.repo, args.out_dir, args.api_url, args.timeout, parallel_models=not args.sequential)
    elif args.cmd == "report":
        p = render_report(args.manifest, args.out_dir)
        print(f"Wrote {p}")
    elif args.cmd == "ask":
        models = list(args.model)
        if args.three_families:
            for m in THREE_FAMILIES:
                if m not in models:
                    models.append(m)
        prompt_text = args.prompt_file.read_text(encoding="utf-8") if args.prompt_file else sys.stdin.read()
        provider_order = [s.strip() for s in args.provider_order.split(",") if s.strip()] if args.provider_order else None
        recs = run_ask(
            models,
            prompt_text,
            effort=args.effort,
            max_tokens=args.max_tokens,
            reasoning_max_tokens=args.reasoning_max_tokens,
            allow_small_budget=args.allow_small_budget,
            temperature=args.temperature,
            provider_order=provider_order,
            allow_fallbacks=args.allow_fallbacks,
            gzip_request=not args.no_gzip,
            out_dir=args.out_dir,
            api_url=args.api_url,
            timeout_s=args.timeout,
        )
        ok = all(r["finish_reason"] == "stop" and r["output_chars"] > 0 for r in recs)
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
