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

Uses Python 3 standard library only. Never prints API keys.
"""

from __future__ import annotations

import argparse
import datetime as dt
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

    lock = {
        "schema": SCHEMA,
        "release": manifest["release"],
        "repository": manifest["repository"],
        "base_ref": manifest.get("base_ref"),
        "candidate_commit": manifest["candidate_commit"],
        "candidate_bolt_id": manifest["candidate_bolt_id"],
        "models": manifest["models"],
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
        "| Model ID | Reasoning Effort | Temperature |",
        "|---|---|---|",
    ]
    for m in manifest["models"]:
        lines.append(f"| `{m['id']}` | `{m.get('reasoning_effort', 'high')}` | `{m.get('temperature', 0.2)}` |")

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


def stream_openrouter(api_url: str, api_key: str, model_cfg: dict, prompt_text: str, timeout_s: int = 360) -> dict:
    payload = {
        "model": model_cfg["id"],
        "messages": [{"role": "user", "content": prompt_text}],
        "temperature": model_cfg.get("temperature", 0.2),
        "reasoning": {"effort": model_cfg.get("reasoning_effort", "high")},
        "stream": True,
    }
    req = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    started_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t0 = time.monotonic()
    chunks: list[str] = []
    usage: dict = {}
    resp_id = ""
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
                delta = (ch.get("delta") or {}).get("content")
                if delta:
                    chunks.append(delta)
    elapsed = round(time.monotonic() - t0, 2)
    finished_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = "".join(chunks)
    comp_details = usage.get("completion_tokens_details") or {}
    return {
        "response_id": resp_id,
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "elapsed_seconds": elapsed,
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
        "reasoning_tokens": int(comp_details.get("reasoning_tokens") or 0),
        "cost_usd": float(usage.get("cost") or 0.0),
        "text": text,
    }


def run_audits(manifest_path: Path, repo: Path, out_dir: Path, api_url: str, timeout_s: int) -> dict:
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
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    runs: list[dict] = []
    for m in manifest["models"]:
        for part in manifest["partitions"]:
            pname = part["name"]
            res = stream_openrouter(api_url, api_key, m, assembled[pname].decode("utf-8"), timeout_s=timeout_s)
            raw_bytes = res.pop("text").encode("utf-8")
            raw_rel = f"raw/{slugify(m['id'])}--{slugify(pname)}.raw.md"
            (out_dir / raw_rel).write_bytes(raw_bytes)
            rec = {
                "model": m["id"],
                "partition": pname,
                "prompt_sha256": expected_by_name[pname],
                "raw_file": raw_rel,
                "raw_sha256": sha256_hex(raw_bytes),
                "raw_blake3": blake3_hex_optional(raw_bytes),
                **res,
            }
            runs.append(rec)
            print(
                f"{m['id']} [{pname}]: {rec['elapsed_seconds']}s, prompt={rec['prompt_tokens']} comp={rec['completion_tokens']} "
                f"(reasoning={rec['reasoning_tokens']}), ${rec['cost_usd']:.4f} -> {raw_rel}"
            )

    summary = {"schema": SCHEMA, "release": manifest["release"], "candidate_commit": manifest["candidate_commit"], "runs": runs}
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

    lines = [
        f"# Published Security & Correctness Audit Report: {manifest['release']}",
        "",
        f"- **Repository:** {manifest['repository']}",
        f"- **Pre-registration:** [`PREREGISTRATION.md`](PREREGISTRATION.md)",
        f"- **Candidate commit:** `{manifest['candidate_commit']}` (`git-bolt` BLAKE3 `{manifest['candidate_bolt_id']}`)",
        "",
        "## Execution Metrics (Wall-Clock Time, Tokens, USD)",
        "| Model | Partition | Wall-Clock (s) | Prompt Tok | Completion Tok | Reasoning Tok | Cost (USD) | Raw Report |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in runs:
        lines.append(
            f"| `{r['model']}` | `{r['partition']}` | {r['elapsed_seconds']:.2f} | {r['prompt_tokens']:,} | "
            f"{r['completion_tokens']:,} | {r['reasoning_tokens']:,} | ${r['cost_usd']:.4f} | [`{r['raw_file']}`]({r['raw_file']}) |"
        )
    lines += [
        f"| **Total** | **{len(runs)} run(s)** | **{tot_s:.2f}** | **{tot_pt:,}** | **{tot_ct:,}** | **{tot_rt:,}** | **${tot_usd:.4f}** | |",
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
    r.add_argument("--timeout", type=int, default=360)

    rep = sub.add_parser("report", help="Render REPORT.md from runs.json")
    rep.add_argument("--manifest", required=True, type=Path)
    rep.add_argument("--out-dir", required=True, type=Path)

    args = ap.parse_args(argv)
    if args.cmd == "build":
        lock = build_prompts(args.manifest, args.repo, args.out_dir)
        print(f"Built {len(lock['prompts'])} prompt(s) -> {args.out_dir / 'PREREGISTRATION.md'}")
    elif args.cmd == "run":
        run_audits(args.manifest, args.repo, args.out_dir, args.api_url, args.timeout)
    elif args.cmd == "report":
        p = render_report(args.manifest, args.out_dir)
        print(f"Wrote {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
