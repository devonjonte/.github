#!/usr/bin/env python3
"""Unit tests for tools/audit_run.py (deterministic prompt assembly, tamper check, report metrics)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_run


class AuditRunTests(unittest.TestCase):
    def _make_git_repo(self, root: Path) -> tuple[Path, str, str]:
        repo = root / "repo"
        repo.mkdir()
        env = {"PATH": "/opt/homebrew/bin:/usr/bin:/bin", "LC_ALL": "C"}
        subprocess.run(["git", "init", "-b", "main", "--quiet"], cwd=repo, env=env, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, env=env, check=True)
        subprocess.run(["git", "config", "user.email", "t@e"], cwd=repo, env=env, check=True)
        (repo / "lib.rs").write_text("pub fn f() -> u32 { 1 }\n", encoding="utf-8")
        subprocess.run(["git", "add", "lib.rs"], cwd=repo, env=env, check=True)
        subprocess.run(["git", "commit", "-m", "c1", "--quiet"], cwd=repo, env=env, check=True)
        c1 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, env=env, text=True).strip()

        (repo / "lib.rs").write_text("pub fn f() -> u32 { 2 }\n", encoding="utf-8")
        subprocess.run(["git", "add", "lib.rs"], cwd=repo, env=env, check=True)
        subprocess.run(["git", "commit", "-m", "c2", "--quiet"], cwd=repo, env=env, check=True)
        c2 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, env=env, text=True).strip()
        return repo, c1, c2

    def test_build_is_byte_reproducible_and_run_rejects_tampered_preregistration(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, c1, c2 = self._make_git_repo(root)
            audit_dir = root / "audit"
            audit_dir.mkdir()
            (audit_dir / "tpl.txt").write_text("Audit {{RELEASE}} {{CANDIDATE_COMMIT}} {{PARTITION_NAME}}\n{{CONTEXT}}\n", encoding="utf-8")
            manifest = {
                "schema": audit_run.SCHEMA,
                "release": "v0.1.0",
                "repository": "https://github.com/servil-software-factory/example",
                "base_ref": c1,
                "candidate_commit": c2,
                "candidate_bolt_id": "a" * 64,
                "models": [
                    {"id": "openai/gpt-5.4", "reasoning_effort": "high", "temperature": 0.2},
                    {"id": "google/gemini-3.1-pro-preview", "reasoning_effort": "high", "temperature": 0.2},
                ],
                "partitions": [
                    {"name": "delta", "template": "tpl.txt", "mode": "git-diff", "paths": ["lib.rs"]},
                    {"name": "full", "template": "tpl.txt", "mode": "git-files", "paths": ["lib.rs"]},
                ],
            }
            mpath = audit_dir / "manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")

            out1, out2 = root / "out1", root / "out2"
            lock1 = audit_run.build_prompts(mpath, repo, out1)
            lock2 = audit_run.build_prompts(mpath, repo, out2)
            self.assertEqual(lock1["prompts"], lock2["prompts"])
            prereg_txt = (out1 / "PREREGISTRATION.md").read_text(encoding="utf-8")
            self.assertIn("openai/gpt-5.4", prereg_txt)
            self.assertIn(lock1["prompts"][0]["sha256"], prereg_txt)
            self.assertIn("[`tpl.txt`](tpl.txt)", prereg_txt)
            self.assertIn("[`manifest.json`](manifest.json)", prereg_txt)
            self.assertIn("[`prompts.json`](prompts.json)", prereg_txt)
            self.assertIn(f"[`lib.rs`](https://github.com/servil-software-factory/example/blob/{c2}/lib.rs)", prereg_txt)
            self.assertIn("Audit {{RELEASE}} {{CANDIDATE_COMMIT}} {{PARTITION_NAME}}", prereg_txt)

            # Tamper pre-registered hash -> `run_audits` MUST fail closed BEFORE calling API!
            tampered = json.loads((out1 / "prompts.json").read_text(encoding="utf-8"))
            tampered["prompts"][0]["sha256"] = "0" * 64
            (out1 / "prompts.json").write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "pre-registration mismatch"):
                audit_run.run_audits(mpath, repo, out1, "http://127.0.0.1:1/unused", 5)

    def test_render_report_totals_wall_clock_tokens_and_usd(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            manifest = {
                "schema": audit_run.SCHEMA,
                "release": "v2.0.0",
                "repository": "https://github.com/servil-software-factory/example",
                "candidate_commit": "1" * 40,
                "candidate_bolt_id": "b" * 64,
                "models": [{"id": "openai/gpt-5.4"}],
                "partitions": [{"name": "core", "template": "tpl.txt", "mode": "git-files", "paths": ["a.rs"]}],
            }
            mpath = root / "manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            runs = {
                "schema": audit_run.SCHEMA,
                "release": "v2.0.0",
                "candidate_commit": "1" * 40,
                "runs": [
                    {
                        "model": "openai/gpt-5.4",
                        "partition": "core",
                        "elapsed_seconds": 61.5,
                        "prompt_tokens": 10000,
                        "completion_tokens": 12000,
                        "reasoning_tokens": 11000,
                        "cost_usd": 0.25,
                        "raw_file": "raw/gpt54--core.raw.md",
                    },
                    {
                        "model": "google/gemini-3.1-pro-preview",
                        "partition": "core",
                        "elapsed_seconds": 48.25,
                        "prompt_tokens": 11000,
                        "completion_tokens": 9000,
                        "reasoning_tokens": 8500,
                        "cost_usd": 0.125,
                        "raw_file": "raw/gemini--core.raw.md",
                    },
                ],
            }
            (root / "runs.json").write_text(json.dumps(runs), encoding="utf-8")
            rep_path = audit_run.render_report(mpath, root)
            txt = rep_path.read_text(encoding="utf-8")
            self.assertIn("**109.75**", txt)
            self.assertIn("**21,000**", txt)
            self.assertIn("**$0.3750**", txt)


if __name__ == "__main__":
    unittest.main()
