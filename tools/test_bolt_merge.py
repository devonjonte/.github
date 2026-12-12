#!/usr/bin/env python3
"""Unit & end-to-end local-remote tests for tools/bolt_merge.py."""

import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
from pathlib import Path
from unittest import mock


def load_embedded_bolt_merge() -> types.ModuleType:
    wf = (Path(__file__).resolve().parent.parent / ".github/workflows/bolt-merge.yml").read_text()
    start = wf.index("python3 - <<'BOLT_MERGE_PY'\n") + len("python3 - <<'BOLT_MERGE_PY'\n")
    end = wf.index("          BOLT_MERGE_PY", start)
    code = textwrap.dedent(wf[start:end])
    mod = types.ModuleType("bolt_merge_embedded")
    exec(compile(code, ".github/workflows/bolt-merge.yml", "exec"), mod.__dict__)
    return mod


bm = load_embedded_bolt_merge()


def git(cwd: Path, *args: str) -> str:
    env = os.environ.copy()
    env.update(
        GIT_AUTHOR_NAME="Test User",
        GIT_AUTHOR_EMAIL="test@example.org",
        GIT_COMMITTER_NAME="Test User",
        GIT_COMMITTER_EMAIL="test@example.org",
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_SYSTEM="/dev/null",
    )
    out = subprocess.run(["git", "-C", str(cwd), *args], env=env, check=True, capture_output=True, text=True)
    return out.stdout.strip()


class BoltMergeUnitTests(unittest.TestCase):
    def test_parse_command_body(self):
        sha = "a" * 40
        self.assertEqual(bm.parse_command_body("/bolt-merge\n\nLooks good!"), ("merge", None))
        self.assertEqual(bm.parse_command_body("  /bolt-merge squash  "), ("squash", None))
        self.assertEqual(bm.parse_command_body(f"/bolt-merge {sha}"), ("merge", sha))
        self.assertEqual(bm.parse_command_body(f"/bolt-merge squash {sha}"), ("squash", sha))
        self.assertIsNone(bm.parse_command_body("Thanks! Next I will run\n/bolt-merge"))
        with self.assertRaises(ValueError):
            bm.parse_command_body("/bolt-merge bogus")

    def test_validators_and_mergeable(self):
        self.assertTrue(bm.is_valid_login("alice"))
        self.assertFalse(bm.is_valid_login("github-actions[bot]"))
        self.assertTrue(bm.is_valid_branch_name("main"))
        self.assertTrue(bm.is_valid_branch_name("release/v1.1"))
        self.assertFalse(bm.is_valid_branch_name("../evil"))
        self.assertFalse(bm.is_valid_branch_name("main.lock"))
        self.assertEqual(bm.sanitize_comment_error("bad\x1b```code```"), "bad '''code'''")

        pr = {
            "number": 7,
            "state": "open",
            "draft": False,
            "mergeable": True,
            "mergeable_state": "clean",
            "base": {"ref": "main", "sha": "1" * 40},
            "head": {"sha": "2" * 40},
        }
        bm.validate_pr_mergeable(pr, "2" * 40)
        with self.assertRaises(RuntimeError):
            bm.validate_pr_mergeable({**pr, "mergeable_state": "blocked"}, None)
        with self.assertRaises(RuntimeError):
            bm.validate_pr_mergeable({**pr, "draft": True}, None)
        with self.assertRaises(RuntimeError):
            bm.validate_pr_mergeable({**pr, "state": "closed"}, None)

    def test_fetch_live_base_sha_and_stale_pr_base_sha(self):
        # Regression test for servil-software-factory/.github#18:
        # GitHub's GET /pulls/{n} can return a stale cached pr.base.sha (main~1)
        # after a direct push advances refs/heads/main. `main()` must resolve the
        # live base tip via GET /git/ref/heads/<base_ref> and reject genuine mid-merge moves.
        stale_sha = "a" * 40
        live_sha = "b" * 40
        moved_sha = "c" * 40
        head_sha = "d" * 40

        seen_paths = []

        def fake_api(_api_base, _token, method, path, payload=None):
            seen_paths.append((method, path))
            if path.endswith("/collaborators/alice/permission"):
                return {"permission": "write"}
            if path.endswith("/pulls/1608"):
                return {
                    "number": 1608,
                    "title": "Test stale base.sha",
                    "state": "open",
                    "draft": False,
                    "mergeable": True,
                    "mergeable_state": "clean",
                    "base": {"ref": "release/v1.0", "sha": stale_sha},
                    "head": {"sha": head_sha},
                }
            if path.endswith("/git/ref/heads/release/v1.0"):
                return {"object": {"type": "commit", "sha": live_sha}}
            if path.endswith("/issues/1608/comments"):
                return {}
            raise AssertionError(f"unexpected API call: {method} {path}")

        captured = {}

        def fake_exec(bare_dir, remote, token, bolt_bin, pr_num, base_ref, exp_base, exp_head, title, commenter, mode, before_push, server_url="https://github.com"):
            captured["exp_base"] = exp_base
            captured["base_ref"] = base_ref
            before_push()
            return {
                "plain_commit_sha": "e" * 40,
                "stamped_commit_sha": "f" * 40,
                "blake3_id": "9" * 64,
                "mode": mode,
                "pr_commit_count": 1,
                "pr_author_stamped_count": 1,
            }

        env = {
            "COMMENT_BODY": "/bolt-merge",
            "GITHUB_REPOSITORY": "dotnet/Nerdbank.GitVersioning",
            "PR_NUMBER": "1608",
            "COMMENTER": "alice",
            "GITHUB_TOKEN": "tok",
            "GITHUB_SERVER_URL": "https://github.com",
        }
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(bm, "gh_api", side_effect=fake_api), \
             mock.patch.object(bm, "execute_merge_against_remote", side_effect=fake_exec):
            self.assertEqual(bm.main(), 0)
        self.assertEqual(captured["exp_base"], live_sha)
        self.assertEqual(captured["base_ref"], "release/v1.0")

        # Genuine mid-merge move on /git/ref/heads/<base> must still be refused inside recheck().
        ref_calls = [0]

        def fake_api_moved(_api_base, _token, method, path, payload=None):
            if path.endswith("/git/ref/heads/release/v1.0"):
                ref_calls[0] += 1
                return {"object": {"type": "commit", "sha": live_sha if ref_calls[0] == 1 else moved_sha}}
            return fake_api(_api_base, _token, method, path, payload)

        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(bm, "gh_api", side_effect=fake_api_moved), \
             mock.patch.object(bm, "execute_merge_against_remote", side_effect=fake_exec):
            self.assertEqual(bm.main(), 1)

        # Non-commit ref object (e.g. tag) must be refused.
        with mock.patch.object(bm, "gh_api", return_value={"object": {"type": "tag", "sha": live_sha}}):
            with self.assertRaisesRegex(RuntimeError, "does not point to a commit"):
                bm.fetch_live_base_sha("https://api.github.com", "tok", "o/r", "main")

    def test_end_to_end_bare_merge_squash_and_refusals(self):
        bolt_bin = shutil.which("git-bolt") or str(Path.home() / ".cargo/bin/git-bolt")
        if not Path(bolt_bin).exists():
            self.skipTest("git-bolt binary not installed")

        with tempfile.TemporaryDirectory(prefix="bolt-merge-e2e-") as tmp:
            root = Path(tmp)
            remote = root / "remote.git"
            work = root / "work"
            remote.mkdir()
            work.mkdir()
            git(remote, "init", "--bare", "-q", "-b", "main")
            git(work, "init", "-q", "-b", "main")
            git(work, "remote", "add", "origin", str(remote))
            (work / "base.txt").write_text("base\n")
            git(work, "add", "base.txt")
            git(work, "commit", "-q", "-m", "base")
            base_sha = git(work, "rev-parse", "HEAD")
            git(work, "push", "-q", "origin", "main:refs/heads/main")

            # Plain PR branch (contributor without git-bolt)
            git(work, "checkout", "-q", "-b", "pr-1")
            (work / "feat.txt").write_text("hello\n")
            git(work, "add", "feat.txt")
            git(work, "commit", "-q", "-m", "plain pr commit")
            head_sha = git(work, "rev-parse", "HEAD")
            git(work, "push", "-q", "origin", "HEAD:refs/pull/10/head")

            # 1. `/bolt-merge` creates verified 2-parent stamped merge commit & pushes FF
            res = bm.execute_merge_against_remote(
                root / "stage1.git",
                str(remote),
                None,
                bolt_bin,
                10,
                "main",
                base_sha,
                head_sha,
                "Add feat.txt",
                "alice",
                "merge",
                lambda: None,
            )
            tip = git(remote, "rev-parse", "refs/heads/main")
            self.assertEqual(tip, res["stamped_commit_sha"])
            self.assertEqual(git(remote, "show", "-s", "--format=%P", tip), f"{base_sha} {head_sha}")
            chk = subprocess.run([bolt_bin, "check", tip, "--strict", "--no-shallow"], cwd=remote, capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, chk.stderr)
            comment = bm.format_success_comment(res, "main", "alice")
            self.assertIn(res["blake3_id"], comment)
            self.assertNotIn("trust", comment.lower())

            # 2. `/bolt-merge squash` creates verified 1-parent stamped squash commit
            git(work, "fetch", "-q", "origin", "main")
            git(work, "checkout", "-q", "-b", "pr-2", "origin/main")
            (work / "sq.txt").write_text("squashed\n")
            git(work, "add", "sq.txt")
            git(work, "commit", "-q", "-m", "squash me")
            sq_head = git(work, "rev-parse", "HEAD")
            git(work, "push", "-q", "origin", "HEAD:refs/pull/11/head")
            res2 = bm.execute_merge_against_remote(
                root / "stage2.git",
                str(remote),
                None,
                bolt_bin,
                11,
                "main",
                tip,
                sq_head,
                "Squash feat",
                "bob",
                "squash",
                lambda: None,
            )
            tip2 = git(remote, "rev-parse", "refs/heads/main")
            self.assertEqual(tip2, res2["stamped_commit_sha"])
            self.assertEqual(git(remote, "show", "-s", "--format=%P", tip2), tip)
            self.assertEqual(git(remote, "show", f"{tip2}:sq.txt"), "squashed")

            # 3. Pre-push TOCTOU refusal leaves remote untouched
            git(work, "fetch", "-q", "origin", "main")
            git(work, "checkout", "-q", "-b", "pr-3", "origin/main")
            (work / "r.txt").write_text("race\n")
            git(work, "add", "r.txt")
            git(work, "commit", "-q", "-m", "race")
            r_head = git(work, "rev-parse", "HEAD")
            git(work, "push", "-q", "origin", "HEAD:refs/pull/12/head")
            with self.assertRaises(RuntimeError):
                bm.execute_merge_against_remote(
                    root / "stage3.git",
                    str(remote),
                    None,
                    bolt_bin,
                    12,
                    "main",
                    tip2,
                    r_head,
                    "Closed mid-flight",
                    "alice",
                    "merge",
                    lambda: (_ for _ in ()).throw(RuntimeError("PR closed")),
                )
            self.assertEqual(git(remote, "rev-parse", "refs/heads/main"), tip2)

            # 4. Atomic CAS rejects even a backward reset of remote `refs/heads/main` between recheck and push!
            def reset_remote_backward() -> None:
                git(remote, "update-ref", "refs/heads/main", base_sha)

            with self.assertRaises(RuntimeError):
                bm.execute_merge_against_remote(
                    root / "stage4.git",
                    str(remote),
                    None,
                    bolt_bin,
                    12,
                    "main",
                    tip2,
                    r_head,
                    "Backward base race",
                    "alice",
                    "merge",
                    reset_remote_backward,
                )
            self.assertEqual(git(remote, "rev-parse", "refs/heads/main"), base_sha)


if __name__ == "__main__":
    unittest.main()
