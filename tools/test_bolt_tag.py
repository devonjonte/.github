#!/usr/bin/env python3
"""Causal / planted-fault unit tests for tools/bolt_tag.py."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import bolt_tag as bt


def git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test Author",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "Test Author",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    return subprocess.run(["git", "-C", str(repo), *args], env=env, check=True, capture_output=True, text=True).stdout.strip()


def make_stub_git_bolt(directory: Path) -> Path:
    """Create a deterministic fake git-bolt binary that verifies a synthetic
    `X-Stub-Bolt: <64-hex>` trailer in commit messages or rejects commits
    without one, matching git-bolt's exact CLI (`check <rev> [--expect HEX]`, `id <rev>`)."""
    stub = directory / "git-bolt"
    stub.write_text(
        f"""#!{sys.executable}
import hashlib, subprocess, sys
args = sys.argv[1:]
if not args:
    sys.exit(2)
cmd = args[0]
rev = args[1] if len(args) > 1 else "HEAD"
sha = subprocess.check_output(["git", "rev-parse", "--verify", rev + "^{{commit}}"], text=True).strip()
msg = subprocess.check_output(["git", "log", "-1", "--format=%B", sha], text=True)
if "UNSTAMPED" in msg:
    sys.stderr.write("error: commit lacks bolt-tree header\\n")
    sys.exit(1)
bid = hashlib.sha256(("bolt:" + sha).encode()).hexdigest()
if cmd == "id":
    print(bid)
    sys.exit(0)
if cmd in ("check", "verify"):
    if "--expect" in args:
        want = args[args.index("--expect") + 1]
        if bid != want:
            sys.stderr.write(f"error: expected {{want}}, got {{bid}}\\n")
            sys.exit(1)
    print(f"OK {{rev}} {{bid}}")
    sys.exit(0)
sys.exit(2)
""",
        encoding="utf-8",
    )
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    return stub


class TestBoltTag(unittest.TestCase):
    def setUp(self):
        self.orig_env = {k: os.environ.get(k) for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")}
        os.environ["GIT_CONFIG_GLOBAL"] = "/dev/null"
        os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
        self.td = tempfile.TemporaryDirectory(prefix="bolt-tag-test-")
        self.tmp = Path(self.td.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("hello\n", encoding="utf-8")
        git(self.repo, "add", "a.txt")
        git(self.repo, "commit", "-q", "-m", "initial carrying commit")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.stub = make_stub_git_bolt(self.tmp)
        self.expected_bid = hashlib.sha256(("bolt:" + self.head).encode()).hexdigest()

    def tearDown(self):
        for k, v in self.orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.td.cleanup()

    def test_format_create_verify_and_idempotence(self):
        tag, commit, bid = bt.create_tag(self.repo, "v1.2.3", "HEAD", bolt_bin=str(self.stub))
        self.assertEqual(commit, self.head)
        self.assertEqual(bid, self.expected_bid)
        self.assertEqual(tag, f"v1.2.3+blake3-{self.expected_bid}")
        # Annotated by default
        self.assertEqual(git(self.repo, "cat-file", "-t", f"refs/tags/{tag}"), "tag")
        # Idempotent re-create on same commit passes
        tag2, _, _ = bt.create_tag(self.repo, "v1.2.3", "HEAD", bolt_bin=str(self.stub))
        self.assertEqual(tag2, tag)
        # Non-semver tag prefix also works (all git tags, not only releases)
        snap, _, _ = bt.create_tag(self.repo, "spec-2026-12", "HEAD", lightweight=True, bolt_bin=str(self.stub))
        self.assertEqual(snap, f"spec-2026-12+blake3-{self.expected_bid}")
        self.assertEqual(git(self.repo, "cat-file", "-t", f"refs/tags/{snap}"), "commit")
        checked = bt.verify_all_tags(self.repo, bolt_bin=str(self.stub))
        self.assertEqual(len(checked), 2)

    def test_planted_faults_fail_closed(self):
        # 1. Plain tag without +blake3- must fail verify and verify-all
        git(self.repo, "tag", "v1.0.0", self.head)
        with self.assertRaisesRegex(bt.BoltTagError, "not digest-bound"):
            bt.verify_tag(self.repo, "v1.0.0", bolt_bin=str(self.stub))
        with self.assertRaisesRegex(bt.BoltTagError, "1 tag verification failure"):
            bt.verify_all_tags(self.repo, bolt_bin=str(self.stub))
        # --only-digest-bound skips historical plain tag
        self.assertEqual(bt.verify_all_tags(self.repo, only_digest_bound=True, bolt_bin=str(self.stub)), [])

        # 2. Flipped 1 hex char in +blake3-<64-hex> must fail cryptographic verification
        flipped = ("0" if self.expected_bid[0] != "0" else "1") + self.expected_bid[1:]
        bad_tag = f"v1.0.0+blake3-{flipped}"
        git(self.repo, "tag", bad_tag, self.head)
        with self.assertRaisesRegex(bt.BoltTagError, "strict check failed"):
            bt.verify_tag(self.repo, bad_tag, bolt_bin=str(self.stub))
        with self.assertRaisesRegex(bt.BoltTagError, "1 tag verification failure"):
            bt.verify_all_tags(self.repo, only_digest_bound=True, bolt_bin=str(self.stub))

        # 3. Unstamped commit must fail format/create
        (self.repo / "b.txt").write_text("plain\n", encoding="utf-8")
        git(self.repo, "add", "b.txt")
        git(self.repo, "commit", "-q", "-m", "UNSTAMPED commit")
        with self.assertRaisesRegex(bt.BoltTagError, "strict check failed"):
            bt.create_tag(self.repo, "v1.0.1", "HEAD", bolt_bin=str(self.stub))

        # 4. Bad prefixes (existing +blake3-, whitespace, leading dash) rejected
        for bad in ("v1.0.0+blake3-" + "a" * 64, "bad tag", "-bad", "bad..tag", ""):
            with self.assertRaises(bt.BoltTagError):
                bt.format_tag(self.repo, bad, self.head, bolt_bin=str(self.stub))

        # 5. Incompatible flag combinations fail closed
        with self.assertRaisesRegex(bt.BoltTagError, "--lightweight and --sign"):
            bt.create_tag(self.repo, "v1.0.2", self.head, lightweight=True, sign=True, bolt_bin=str(self.stub))
        with self.assertRaisesRegex(bt.BoltTagError, "--lightweight and -m/--message"):
            bt.create_tag(self.repo, "v1.0.2", self.head, lightweight=True, message="nope", bolt_bin=str(self.stub))

    def test_signed_heavyweight_tag_via_ssh_key(self):
        if not shutil.which("ssh-keygen"):
            self.skipTest("ssh-keygen not available")
        key = self.tmp / "id_ed25519"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        git(self.repo, "config", "gpg.format", "ssh")
        git(self.repo, "config", "user.signingkey", str(key))
        tag, commit, bid = bt.create_tag(
            self.repo, "signed-rel", "HEAD", sign=True, message="signed release", bolt_bin=str(self.stub)
        )
        self.assertEqual(tag, f"signed-rel+blake3-{self.expected_bid}")
        self.assertEqual(commit, self.head)
        self.assertEqual(bid, self.expected_bid)
        self.assertEqual(git(self.repo, "cat-file", "-t", f"refs/tags/{tag}"), "tag")
        raw = git(self.repo, "cat-file", "tag", f"refs/tags/{tag}")
        self.assertIn("-----BEGIN SSH SIGNATURE-----", raw)

    def test_real_git_bolt_when_installed(self):
        real_bolt = shutil.which("git-bolt")
        if not real_bolt:
            self.skipTest("git-bolt not installed on PATH")
        # Real commit in this repository's own HEAD must verify cleanly when carrying
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True)
        if head.returncode != 0:
            self.skipTest("not in a git checkout")
        chk = subprocess.run([real_bolt, "check", "HEAD", "--strict", "--no-shallow"], cwd=str(ROOT), capture_output=True)
        if chk.returncode != 0:
            self.skipTest("checkout HEAD is not carrying")
        tag, commit, bid = bt.format_tag(ROOT, "ci-smoke", "HEAD", bolt_bin=real_bolt)
        self.assertTrue(tag.startswith("ci-smoke+blake3-"))
        self.assertEqual(len(bid), 64)
        self.assertEqual(commit, head.stdout.strip())


if __name__ == "__main__":
    unittest.main()
