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

    def test_token_budget_guardrails_reserve_output_headroom_and_reject_oversized_partitions(self):
        # Anthropic honors reasoning.max_tokens: 128k max_tokens with <=64k reasoning cap -> >=64k output reserve!
        c = audit_run.resolve_token_budget({"id": "anthropic/claude-fable-5.2", "reasoning_effort": "high"})
        self.assertEqual(c["max_tokens"], 128_000)
        self.assertEqual(c["min_output_tokens"], 32_000)
        self.assertEqual(c["reasoning"], {"max_tokens": 64_000})

        # Google ignores reasoning.max_tokens (live-probed 2026-12-14) and honors reasoning.effort.
        # When strictly pinned to standard `google-ai-studio`, cap max_tokens to 65,536 so OpenRouter
        # does not 404; opting out via `provider: {}` unlocks 256k headroom on Vertex/flex endpoints.
        g_pinned = audit_run.resolve_token_budget({"id": "google/gemini-4-neon", "reasoning_effort": "high"}, provider_cap=943_718)
        self.assertEqual(g_pinned["max_tokens"], 65_536)
        self.assertEqual(g_pinned["reasoning"], {"effort": "high"})
        g_pinned_step2 = audit_run.make_ceiling_recovery_budget(g_pinned, provider_cap=943_718)
        self.assertEqual(g_pinned_step2["max_tokens"], 65_536)
        self.assertEqual(g_pinned_step2["reasoning"], {"effort": "medium"})

        g = audit_run.resolve_token_budget({"id": "google/gemini-4-neon", "reasoning_effort": "high", "provider": {}}, provider_cap=943_718)
        self.assertEqual(g["max_tokens"], 256_000)
        self.assertEqual(g["reasoning"], {"effort": "high"})
        g_step2 = audit_run.make_ceiling_recovery_budget(g, provider_cap=943_718)
        self.assertEqual(g_step2["reasoning"], {"effort": "medium"})
        g_step3 = audit_run.make_ceiling_recovery_budget(g_step2, provider_cap=943_718)
        self.assertEqual(g_step3["reasoning"], {"effort": "low"})

        # OpenAI honors effort (ignores reasoning.max_tokens) while still getting explicit 128k max_tokens!
        o = audit_run.resolve_token_budget({"id": "openai/gpt-6.3-astra", "reasoning_effort": "high"}, provider_cap=128_000)
        self.assertEqual(o["max_tokens"], 128_000)
        self.assertEqual(o["reasoning"], {"effort": "high"})

        # Clamps safely when provider_cap < requested max_tokens while keeping 32k output reserve.
        clamped = audit_run.resolve_token_budget({"id": "anthropic/claude-fable-5.2"}, provider_cap=80_000)
        self.assertEqual(clamped["max_tokens"], 80_000)
        self.assertEqual(clamped["reasoning"], {"max_tokens": 48_000})

        # Rejects dangerously low max_tokens or reasoning_max_tokens leaving insufficient output headroom.
        with self.assertRaisesRegex(ValueError, "max_tokens"):
            audit_run.resolve_token_budget({"id": "anthropic/claude-fable-5.2", "max_tokens": 32_000})
        with self.assertRaisesRegex(ValueError, "reasoning_max_tokens"):
            audit_run.resolve_token_budget({"id": "anthropic/claude-fable-5.2", "max_tokens": 128_000, "reasoning_max_tokens": 120_000})

        # Oversized partition (> 120 KiB) rejected at build time BEFORE spending any tokens!
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _, c2 = self._make_git_repo(root)
            (repo / "huge.rs").write_text("x" * 130_000 + "\n", encoding="utf-8")
            env = {"PATH": "/opt/homebrew/bin:/usr/bin:/bin", "LC_ALL": "C"}
            subprocess.run(["git", "add", "huge.rs"], cwd=repo, env=env, check=True)
            subprocess.run(["git", "commit", "-m", "huge", "--quiet"], cwd=repo, env=env, check=True)
            c3 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, env=env, text=True).strip()
            audit_dir = root / "audit"
            audit_dir.mkdir()
            (audit_dir / "tpl.txt").write_text("{{CONTEXT}}", encoding="utf-8")
            mpath = audit_dir / "manifest.json"
            mpath.write_text(
                json.dumps(
                    {
                        "schema": audit_run.SCHEMA,
                        "release": "v0.1.0",
                        "repository": "https://github.com/servil-software-factory/example",
                        "candidate_commit": c3,
                        "candidate_bolt_id": "a" * 64,
                        "models": [{"id": "anthropic/claude-fable-5.2"}],
                        "partitions": [{"name": "huge", "template": "tpl.txt", "mode": "git-files", "paths": ["huge.rs"]}],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "byte cap"):
                audit_run.build_prompts(mpath, repo, root / "out")

    def test_ceiling_recovery_archives_attempt1_and_retries_once_with_halved_reasoning(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import threading

        seen_payloads: list[dict] = []

        class MockOpenRouter(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                seen_payloads.append(body)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if len(seen_payloads) == 1:
                    # Simulate Run #4: 0 visible text, finish_reason="length", reasoning hit ceiling!
                    chunk = {
                        "id": "gen-attempt1",
                        "choices": [{"delta": {"content": ""}, "finish_reason": "length"}],
                        "usage": {"prompt_tokens": 1000, "completion_tokens": 128000, "completion_tokens_details": {"reasoning_tokens": 128000}, "cost": 1.25},
                    }
                else:
                    chunk = {
                        "id": "gen-attempt2",
                        "choices": [{"delta": {"content": "# Audit PASS\nAll checked.\n"}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 1000, "completion_tokens": 5000, "completion_tokens_details": {"reasoning_tokens": 4000}, "cost": 0.40},
                    }
                self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode("utf-8"))

        srv = HTTPServer(("127.0.0.1", 0), MockOpenRouter)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                repo, _, c2 = self._make_git_repo(root)
                audit_dir = root / "audit"
                audit_dir.mkdir()
                (audit_dir / "tpl.txt").write_text("Audit {{CONTEXT}}", encoding="utf-8")
                mpath = audit_dir / "manifest.json"
                mpath.write_text(
                    json.dumps(
                        {
                            "schema": audit_run.SCHEMA,
                            "release": "v0.1.0",
                            "repository": "https://github.com/servil-software-factory/example",
                            "candidate_commit": c2,
                            "candidate_bolt_id": "a" * 64,
                            "models": [{"id": "anthropic/claude-fable-5.2", "reasoning_effort": "high"}],
                            "partitions": [{"name": "core", "template": "tpl.txt", "mode": "git-files", "paths": ["lib.rs"]}],
                        }
                    ),
                    encoding="utf-8",
                )
                out_dir = root / "out"
                audit_run.build_prompts(mpath, repo, out_dir)
                orig_key = audit_run.os.environ.get("OPENROUTER_API_KEY")
                audit_run.os.environ["OPENROUTER_API_KEY"] = "sk-or-v1-test-dummy"
                try:
                    summary = audit_run.run_audits(mpath, repo, out_dir, f"http://127.0.0.1:{port}/v1/chat/completions", 15, parallel_models=False)
                finally:
                    if orig_key is None:
                        audit_run.os.environ.pop("OPENROUTER_API_KEY", None)
                    else:
                        audit_run.os.environ["OPENROUTER_API_KEY"] = orig_key

                self.assertEqual(len(seen_payloads), 2)
                self.assertEqual(seen_payloads[0]["max_tokens"], 128_000)
                self.assertEqual(seen_payloads[0]["reasoning"], {"max_tokens": 64_000})
                self.assertEqual(seen_payloads[1]["reasoning"], {"max_tokens": 32_000})
                self.assertEqual(len(summary["runs"]), 2)
                self.assertTrue(summary["runs"][0]["ceiling_recovery_triggered"])
                self.assertEqual(summary["runs"][0]["raw_file"], "raw/anthropic_claude-fable-5.2--core.attempt1.raw.md")
                self.assertEqual(summary["runs"][1]["finish_reason"], "stop")
                self.assertIn("Audit PASS", (out_dir / summary["runs"][1]["raw_file"]).read_text(encoding="utf-8"))
                rep = audit_run.render_report(mpath, out_dir).read_text(encoding="utf-8")
                self.assertIn("$1.6500", rep)
                self.assertIn("attempt 2", rep)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_content_filter_is_not_retried_wastefully(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import threading

        calls = 0

        class MockFilter(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                nonlocal calls
                calls += 1
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunk = {
                    "id": "gen-filter",
                    "choices": [{"delta": {"content": ""}, "finish_reason": "content_filter"}],
                    "usage": {"prompt_tokens": 500, "completion_tokens": 1000, "completion_tokens_details": {"reasoning_tokens": 1000}, "cost": 0.10},
                }
                self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode("utf-8"))

        srv = HTTPServer(("127.0.0.1", 0), MockFilter)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                repo, _, c2 = self._make_git_repo(root)
                audit_dir = root / "audit"
                audit_dir.mkdir()
                (audit_dir / "tpl.txt").write_text("Audit {{CONTEXT}}", encoding="utf-8")
                mpath = audit_dir / "manifest.json"
                mpath.write_text(
                    json.dumps(
                        {
                            "schema": audit_run.SCHEMA,
                            "release": "v0.1.0",
                            "repository": "https://github.com/servil-software-factory/example",
                            "candidate_commit": c2,
                            "candidate_bolt_id": "a" * 64,
                            "models": [{"id": "anthropic/claude-fable-5.2", "reasoning_effort": "high"}],
                            "partitions": [{"name": "core", "template": "tpl.txt", "mode": "git-files", "paths": ["lib.rs"]}],
                        }
                    ),
                    encoding="utf-8",
                )
                out_dir = root / "out"
                audit_run.build_prompts(mpath, repo, out_dir)
                orig_key = audit_run.os.environ.get("OPENROUTER_API_KEY")
                audit_run.os.environ["OPENROUTER_API_KEY"] = "sk-or-v1-test-dummy"
                try:
                    summary = audit_run.run_audits(mpath, repo, out_dir, f"http://127.0.0.1:{port}/v1/chat/completions", 15, parallel_models=False)
                finally:
                    if orig_key is None:
                        audit_run.os.environ.pop("OPENROUTER_API_KEY", None)
                    else:
                        audit_run.os.environ["OPENROUTER_API_KEY"] = orig_key
                self.assertEqual(calls, 1)
                self.assertEqual(len(summary["runs"]), 1)
                self.assertEqual(summary["runs"][0]["finish_reason"], "content_filter")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_ask_rejects_low_max_tokens_and_recovers_on_ceiling(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import threading

        with self.assertRaisesRegex(ValueError, "max_tokens=16384"):
            audit_run.run_ask(["anthropic/claude-fable-5.2"], "hello", max_tokens=16384)

        seen_payloads: list[dict] = []

        class MockAsk(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                seen_payloads.append(json.loads(self.rfile.read(length).decode("utf-8")))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if len(seen_payloads) == 1:
                    chunk = {
                        "id": "ask-1",
                        "choices": [{"delta": {"content": ""}, "finish_reason": "length"}],
                        "usage": {"prompt_tokens": 500, "completion_tokens": 128000, "completion_tokens_details": {"reasoning_tokens": 128000}, "cost": 0.50},
                    }
                else:
                    chunk = {
                        "id": "ask-2",
                        "choices": [{"delta": {"content": "Clean ask output"}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 500, "completion_tokens": 2000, "completion_tokens_details": {"reasoning_tokens": 1000}, "cost": 0.15},
                    }
                self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode("utf-8"))

        srv = HTTPServer(("127.0.0.1", 0), MockAsk)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = Path(td)
                orig_key = audit_run.os.environ.get("OPENROUTER_API_KEY")
                audit_run.os.environ["OPENROUTER_API_KEY"] = "sk-or-v1-test-dummy"
                try:
                    recs = audit_run.run_ask(
                        ["anthropic/claude-fable-5.2"],
                        "review this",
                        out_dir=out_dir,
                        api_url=f"http://127.0.0.1:{port}/v1/chat/completions",
                        timeout_s=15,
                    )
                finally:
                    if orig_key is None:
                        audit_run.os.environ.pop("OPENROUTER_API_KEY", None)
                    else:
                        audit_run.os.environ["OPENROUTER_API_KEY"] = orig_key
                self.assertEqual(len(seen_payloads), 2)
                self.assertEqual(seen_payloads[0]["max_tokens"], 128_000)
                self.assertEqual(seen_payloads[0]["reasoning"], {"max_tokens": 64_000})
                self.assertEqual(seen_payloads[1]["reasoning"], {"max_tokens": 32_000})
                self.assertEqual(recs[0]["finish_reason"], "stop")
                self.assertEqual((out_dir / "anthropic_claude-fable-5.2.md").read_text(encoding="utf-8"), "Clean ask output")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_provider_routing_gzip_and_effort_snapping(self):
        import gzip
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import threading

        # 1. Gemini Neon defaults strictly to google-ai-studio; explicit {} opts out; effort snaps cleanly.
        self.assertEqual(
            audit_run.resolve_provider_routing({"id": "google/gemini-4-neon"}),
            {"order": ["google-ai-studio"], "allow_fallbacks": False},
        )
        self.assertIsNone(audit_run.resolve_provider_routing({"id": "google/gemini-4-neon", "provider": {}}))
        self.assertIsNone(audit_run.resolve_provider_routing({"id": "openai/gpt-6.3-astra"}))
        self.assertEqual(audit_run.snap_effort("xhigh", ["low", "medium", "high"]), "high")
        self.assertEqual(audit_run.snap_effort("low", ["medium", "high"]), "medium")
        b = audit_run.resolve_token_budget(
            {"id": "openai/gpt-6.3-astra", "reasoning_effort": "xhigh"},
            supported_efforts=["low", "medium", "high"],
        )
        self.assertEqual(b["reasoning"], {"effort": "high"})

        # 2. Live HTTP check: >= 4 KiB prompt is gzip-compressed, carries provider routing, and handles list delta content.
        seen_headers: list[dict] = []
        seen_payloads: list[dict] = []

        class MockGzip(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                ce = (self.headers.get("Content-Encoding") or "").lower()
                seen_headers.append({"content-encoding": ce, "wire_bytes": len(raw)})
                if ce == "gzip":
                    raw = gzip.decompress(raw)
                seen_payloads.append(json.loads(raw.decode("utf-8")))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunk = {
                    "id": "gz-1",
                    "choices": [{"delta": {"content": [{"type": "text", "text": "Part1 "}, {"type": "text", "text": "Part2"}]}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1200, "completion_tokens": 50, "cost": 0.01},
                }
                self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode("utf-8"))

        srv = HTTPServer(("127.0.0.1", 0), MockGzip)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            big_prompt = "review this repeated code block\n" * 400
            res = audit_run.stream_openrouter(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                "sk-or-v1-test-dummy",
                {"id": "google/gemini-4-neon", "reasoning_effort": "high"},
                big_prompt,
                timeout_s=15,
                supported_params={"max_tokens", "reasoning"},
            )
            self.assertEqual(seen_headers[0]["content-encoding"], "gzip")
            self.assertLess(seen_headers[0]["wire_bytes"], len(big_prompt))
            self.assertEqual(seen_payloads[0]["provider"], {"order": ["google-ai-studio"], "allow_fallbacks": False})
            self.assertEqual(seen_payloads[0]["max_tokens"], 65_536)
            self.assertNotIn("temperature", seen_payloads[0])
            self.assertEqual(res["text"], "Part1 Part2")
        finally:
            srv.shutdown()
            srv.server_close()


    def test_assemble_partition_prompt_fails_closed_without_context_placeholder(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.txt").write_text("Review {CONTEXT} with wrong single braces", encoding="utf-8")
            manifest = {
                "release": "v0.1.0",
                "repository": "https://example.invalid/repo",
                "candidate_commit": "0" * 40,
                "candidate_bolt_id": "b3:" + "0" * 52,
            }
            part = {"name": "p1", "template": "bad.txt", "mode": "git-files", "paths": ["README.md"]}
            with self.assertRaisesRegex(ValueError, "missing required.*CONTEXT"):
                audit_run.assemble_partition_prompt(manifest, root, root, part)


if __name__ == "__main__":
    unittest.main()
