#!/usr/bin/env python3
"""End-to-end tests for embedded scripts in require-git-bolt.yml and verify-branch-bolt.yml."""

import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent


def extract_shell_block(workflow_rel: str, marker: str) -> str:
    text = (REPO_ROOT / workflow_rel).read_text(encoding="utf-8")
    start_tag = f"# BEGIN {marker}\n"
    end_tag = f"# END {marker}"
    start = text.index(start_tag) + len(start_tag)
    end = text.index(end_tag, start)
    return textwrap.dedent(text[start:end])


REQUIRE_SCRIPT = extract_shell_block(".github/workflows/require-git-bolt.yml", "REQUIRE_GIT_BOLT_SH")
BRANCH_SCRIPT = extract_shell_block(".github/workflows/verify-branch-bolt.yml", "VERIFY_BRANCH_BOLT_SH")


def git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        GIT_AUTHOR_NAME="Test Author",
        GIT_AUTHOR_EMAIL="author@example.org",
        GIT_AUTHOR_DATE="2026-12-27T00:00:00Z",
        GIT_COMMITTER_NAME="Test Author",
        GIT_COMMITTER_EMAIL="author@example.org",
        GIT_COMMITTER_DATE="2026-12-27T00:00:00Z",
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_SYSTEM="/dev/null",
    )
    if extra:
        env.update(extra)
    return env


def run_git(cwd: Path, *args: str, extra_env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(cwd), *args],
        env=git_env(extra_env),
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def bolt_stamp_head(cwd: Path, bolt_bin: str) -> str:
    subprocess.run([bolt_bin, "__hook-post-commit"], cwd=cwd, env=git_env(), check=True, capture_output=True, text=True)
    return run_git(cwd, "rev-parse", "HEAD")


def simulate_github_rebase_commit(cwd: Path, commit_sha: str, new_parent: str) -> str:
    """Reproduce GitHub's 'Rebase and merge': copy bolt-links verbatim while rewriting parent + committer."""
    raw = run_git(cwd, "cat-file", "-p", commit_sha)
    header_part, msg = raw.split("\n\n", 1)
    out_lines = []
    for line in header_part.splitlines():
        if line.startswith("parent "):
            out_lines.append(f"parent {new_parent}")
        elif line.startswith("committer "):
            out_lines.append("committer GitHub Rebase <rebase@github.example> 1798350000 +0000")
        else:
            out_lines.append(line)
    rebuilt = "\n".join(out_lines) + "\n\n" + msg + ("\n" if not msg.endswith("\n") else "")
    proc = subprocess.run(
        ["git", "-C", str(cwd), "hash-object", "-t", "commit", "-w", "--stdin"],
        input=rebuilt,
        env=git_env(),
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def run_require_script(cwd: Path, base_ref: str, base_sha: str, head_sha: str) -> subprocess.CompletedProcess:
    env = git_env(
        {
            "REQUIRE_GIT_BOLT_OFFLINE": "1",
            "PR_BASE_REF": base_ref,
            "PR_BASE_SHA": base_sha,
            "PR_HEAD_SHA": head_sha,
            "PR_NUMBER": "1",
        }
    )
    return subprocess.run(["bash", "-c", REQUIRE_SCRIPT], cwd=cwd, env=env, capture_output=True, text=True)


def run_branch_script(cwd: Path, target_rev: str, before_sha: str = "", ref_name: str = "main") -> subprocess.CompletedProcess:
    env = git_env(
        {
            "TARGET_REV": target_rev,
            "BEFORE_SHA": before_sha,
            "REF_NAME": ref_name,
        }
    )
    return subprocess.run(["bash", "-c", BRANCH_SCRIPT], cwd=cwd, env=env, capture_output=True, text=True)


class RequireAndBranchBoltTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bolt_bin = shutil.which("git-bolt")
        if not cls.bolt_bin:
            raise unittest.SkipTest("git-bolt binary not on PATH")

    def make_repo(self) -> tuple[tempfile.TemporaryDirectory, Path, str]:
        td = tempfile.TemporaryDirectory(prefix="test-require-bolt-")
        repo = Path(td.name)
        run_git(repo, "init", "-b", "main")
        (repo / "README.md").write_text("init\n", encoding="utf-8")
        run_git(repo, "add", "README.md")
        run_git(repo, "commit", "-m", "initial")
        base_sha = bolt_stamp_head(repo, self.bolt_bin)
        run_git(repo, "update-ref", "refs/remotes/origin/main", base_sha)
        return td, repo, base_sha

    def test_single_uptodate_stamped_commit_passes_and_survives_github_rebase(self):
        td, repo, base = self.make_repo()
        with td:
            run_git(repo, "checkout", "-b", "feat/ok", base)
            (repo / "a.txt").write_text("hello\n", encoding="utf-8")
            run_git(repo, "add", "a.txt")
            run_git(repo, "commit", "-m", "feat: single stamped commit")
            head = bolt_stamp_head(repo, self.bolt_bin)

            res = run_require_script(repo, "main", base, head)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("PASS: single up-to-date non-empty commit", res.stdout)

            # Simulate GitHub's Rebase and merge rewriting committer metadata:
            rebased = simulate_github_rebase_commit(repo, head, base)
            self.assertNotEqual(rebased, head)
            bres = run_branch_script(repo, rebased, before_sha=base, ref_name="main")
            self.assertEqual(bres.returncode, 0, bres.stdout + bres.stderr)
            self.assertIn("PASS: branch 'main'", bres.stdout)

    def test_multi_commit_pr_rejected_and_branch_monitor_catches_rebase_regression(self):
        td, repo, base = self.make_repo()
        with td:
            run_git(repo, "checkout", "-b", "feat/two", base)
            (repo / "a.txt").write_text("1\n", encoding="utf-8")
            run_git(repo, "add", "a.txt")
            run_git(repo, "commit", "-m", "commit 1")
            c1 = bolt_stamp_head(repo, self.bolt_bin)
            (repo / "b.txt").write_text("2\n", encoding="utf-8")
            run_git(repo, "add", "b.txt")
            run_git(repo, "commit", "-m", "commit 2")
            c2 = bolt_stamp_head(repo, self.bolt_bin)

            res = run_require_script(repo, "main", base, c2)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("PR has 2 commits", res.stdout + res.stderr)

            # Prove why: simulating GitHub Rebase and merge breaks c2's bolt-links and triggers GREEN->RED!
            c1_rebased = simulate_github_rebase_commit(repo, c1, base)
            c2_rebased = simulate_github_rebase_commit(repo, c2, c1_rebased)
            bres = run_branch_script(repo, c2_rebased, before_sha=base, ref_name="main")
            self.assertNotEqual(bres.returncode, 0)
            self.assertIn("REGRESSION: branch 'main' went from git-bolt GREEN", bres.stdout + bres.stderr)

    def test_stale_base_single_commit_rejected(self):
        td, repo, base = self.make_repo()
        with td:
            run_git(repo, "checkout", "-b", "feat/stale", base)
            (repo / "feat.txt").write_text("feat\n", encoding="utf-8")
            run_git(repo, "add", "feat.txt")
            run_git(repo, "commit", "-m", "feat on older base")
            head = bolt_stamp_head(repo, self.bolt_bin)

            # Advance origin/main by one commit:
            run_git(repo, "checkout", "main")
            (repo / "main.txt").write_text("main advance\n", encoding="utf-8")
            run_git(repo, "add", "main.txt")
            run_git(repo, "commit", "-m", "advance main")
            new_main = bolt_stamp_head(repo, self.bolt_bin)
            run_git(repo, "update-ref", "refs/remotes/origin/main", new_main)

            res = run_require_script(repo, "main", base, head)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("stale parent", res.stdout + res.stderr)

    def test_empty_single_commit_rejected(self):
        td, repo, base = self.make_repo()
        with td:
            run_git(repo, "checkout", "-b", "feat/empty", base)
            run_git(repo, "commit", "--allow-empty", "-m", "empty commit")
            head = bolt_stamp_head(repo, self.bolt_bin)

            res = run_require_script(repo, "main", base, head)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("empty tree diff", res.stdout + res.stderr)

    def test_unstamped_single_commit_rejected(self):
        td, repo, base = self.make_repo()
        with td:
            run_git(repo, "checkout", "-b", "feat/plain", base)
            (repo / "p.txt").write_text("plain\n", encoding="utf-8")
            run_git(repo, "add", "p.txt")
            run_git(repo, "commit", "-m", "unstamped")
            head = run_git(repo, "rev-parse", "HEAD")

            res = run_require_script(repo, "main", base, head)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("failed strict git-bolt verification", res.stdout + res.stderr)

    def test_merge_commit_rejected(self):
        td, repo, base = self.make_repo()
        with td:
            # Advance main by 1 commit, then create a 2-parent merge commit whose parents are (new_main, base)
            (repo / "m.txt").write_text("m\n", encoding="utf-8")
            run_git(repo, "add", "m.txt")
            run_git(repo, "commit", "-m", "advance main")
            new_main = bolt_stamp_head(repo, self.bolt_bin)
            run_git(repo, "update-ref", "refs/remotes/origin/main", new_main)

            run_git(repo, "checkout", "-b", "feat/merge", new_main)
            (repo / "m2.txt").write_text("m2\n", encoding="utf-8")
            run_git(repo, "add", "m2.txt")
            tree = run_git(repo, "write-tree")
            merge_sha = run_git(repo, "commit-tree", tree, "-p", new_main, "-p", base, "-m", "merge commit")
            run_git(repo, "reset", "--hard", merge_sha)
            head = bolt_stamp_head(repo, self.bolt_bin)

            res = run_require_script(repo, "main", new_main, head)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("must have exactly 1 parent", res.stdout + res.stderr)

    def test_dual_branch_next_promotion_allowed_while_unrelated_multi_commit_main_pr_rejected(self):
        td, repo, base = self.make_repo()
        with td:
            # Create a 2-commit origin/next branch:
            run_git(repo, "checkout", "-b", "next", base)
            (repo / "n1.txt").write_text("n1\n", encoding="utf-8")
            run_git(repo, "add", "n1.txt")
            run_git(repo, "commit", "-m", "next 1")
            bolt_stamp_head(repo, self.bolt_bin)
            (repo / "n2.txt").write_text("n2\n", encoding="utf-8")
            run_git(repo, "add", "n2.txt")
            run_git(repo, "commit", "-m", "next 2")
            next_tip = bolt_stamp_head(repo, self.bolt_bin)
            run_git(repo, "update-ref", "refs/remotes/origin/next", next_tip)

            # Genuine next -> main promotion passes:
            prom = run_require_script(repo, "main", base, next_tip)
            self.assertEqual(prom.returncode, 0, prom.stdout + prom.stderr)
            self.assertIn("dual-branch next->main promotion verified", prom.stdout)

            # Unrelated 2-commit PR to main MUST still be rejected even though origin/next exists!
            run_git(repo, "checkout", "-b", "feat/unrelated", base)
            (repo / "u1.txt").write_text("u1\n", encoding="utf-8")
            run_git(repo, "add", "u1.txt")
            run_git(repo, "commit", "-m", "u1")
            bolt_stamp_head(repo, self.bolt_bin)
            (repo / "u2.txt").write_text("u2\n", encoding="utf-8")
            run_git(repo, "add", "u2.txt")
            run_git(repo, "commit", "-m", "u2")
            u2 = bolt_stamp_head(repo, self.bolt_bin)

            unrel = run_require_script(repo, "main", base, u2)
            self.assertNotEqual(unrel.returncode, 0)
            self.assertIn("PR has 2 commits", unrel.stdout + unrel.stderr)


if __name__ == "__main__":
    unittest.main()
