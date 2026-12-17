#!/usr/bin/env python3
"""Create and cryptographically verify git-bolt digest-bound Git tags.

Policy (Servil Software Factory Manual, Chapters 1 & 3):
  Every Git tag across SSF repositories — both lightweight tags and
  annotated/signed ("heavyweight") tags — must always, when possible, carry
  the target commit's canonical git-bolt 256-bit BLAKE3 identity:

      <prefix>+blake3-<64-hex>

  For example:
      v0.19.0+blake3-5e110f0a6d40539a0f2cbf61001a8628ff8601ce5030e969994147917bf2fa70
      spec-2026-12+blake3-<64-hex>
      audit-base+blake3-<64-hex>

Subcommands:
  bolt_tag.py format <prefix> [rev]
      Strictly verify <rev> with git-bolt and print <prefix>+blake3-<64-hex>.

  bolt_tag.py create <prefix> [rev] [-m MESSAGE] [--sign | --lightweight]
      Strictly verify <rev>, create an annotated (default), signed (`-s` / `--sign`),
      or lightweight (`--lightweight`) digest-bound tag <prefix>+blake3-<64-hex>,
      re-verify the tag, and print its name.

  bolt_tag.py verify <tag>
      Verify <tag> matches ^.+\\+blake3-([0-9a-f]{64})$ AND cryptographically
      matches `git-bolt check refs/tags/<tag>^{commit} --expect <64-hex> --strict --no-shallow`.

  bolt_tag.py verify-all [--only-digest-bound]
      Verify every tag in the repository (or every +blake3- tag when historical
      pre-policy tags exist).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

DIGEST_TAG_RE = re.compile(r"^(.+)\+blake3-([0-9a-f]{64})$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
BAD_PREFIX_RE = re.compile(r"(?:\+blake3-|\s|\.\.|~|\^|:|\?|\*|\[|\\)")


class BoltTagError(RuntimeError):
    """Fail-closed error for tag formatting, creation, or verification."""


def run_cmd(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(cmd, cwd=str(cwd), capture_output=True)
    except OSError as exc:
        raise BoltTagError(f"failed to execute {cmd[0]!r}: {exc}") from exc


def find_git_bolt(bolt_bin: str | None = None) -> str:
    if bolt_bin:
        p = Path(bolt_bin)
        if p.is_file():
            return str(p)
        resolved = shutil.which(bolt_bin)
        if resolved:
            return resolved
        raise BoltTagError(f"git-bolt binary not found: {bolt_bin!r}")
    resolved = shutil.which("git-bolt")
    if not resolved:
        raise BoltTagError("git-bolt is not on PATH; install git-bolt v1.2.1+ first")
    return resolved


def validate_prefix(prefix: str) -> str:
    if not prefix or prefix.startswith("-") or prefix.startswith("/") or prefix.endswith("/") or prefix.endswith("."):
        raise BoltTagError(f"invalid tag prefix: {prefix!r}")
    if BAD_PREFIX_RE.search(prefix):
        raise BoltTagError(f"tag prefix must not contain whitespace, ref-metacharacters, or an existing '+blake3-' suffix: {prefix!r}")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in prefix):
        raise BoltTagError(f"tag prefix contains control characters: {prefix!r}")
    return prefix


def resolve_commit(repo: Path, rev: str) -> str:
    res = run_cmd(["git", "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"], repo)
    if res.returncode != 0:
        raise BoltTagError(f"revision {rev!r} does not resolve to a commit")
    return res.stdout.decode("ascii", errors="replace").strip()


def bolt_verify_and_id(repo: Path, commit: str, bolt_bin: str | None = None, expect: str | None = None) -> str:
    exe = find_git_bolt(bolt_bin)
    check_cmd = [exe, "check", commit, "--strict", "--no-shallow"]
    if expect is not None:
        check_cmd.extend(["--expect", expect])
    chk = run_cmd(check_cmd, repo)
    if chk.returncode != 0:
        msg = (chk.stderr or chk.stdout).decode("utf-8", errors="replace").strip()
        raise BoltTagError(f"git-bolt strict check failed for {commit}: {msg or chk.returncode}")

    id_res = run_cmd([exe, "id", commit], repo)
    if id_res.returncode != 0:
        msg = (id_res.stderr or id_res.stdout).decode("utf-8", errors="replace").strip()
        raise BoltTagError(f"git-bolt id failed for {commit}: {msg or id_res.returncode}")
    lines = [ln.strip() for ln in id_res.stdout.decode("utf-8", errors="replace").splitlines() if ln.strip()]
    bid = lines[-1] if lines else ""
    if not HEX64_RE.fullmatch(bid):
        raise BoltTagError(f"unexpected git-bolt id output for {commit}: {bid!r}")
    if expect is not None and bid != expect:
        raise BoltTagError(f"digest mismatch for {commit}: expected {expect}, got {bid}")
    return bid


def format_tag(repo: Path, prefix: str, rev: str = "HEAD", bolt_bin: str | None = None) -> tuple[str, str, str]:
    validate_prefix(prefix)
    commit = resolve_commit(repo, rev)
    bid = bolt_verify_and_id(repo, commit, bolt_bin=bolt_bin)
    return f"{prefix}+blake3-{bid}", commit, bid


def create_tag(
    repo: Path,
    prefix: str,
    rev: str = "HEAD",
    *,
    message: str | None = None,
    lightweight: bool = False,
    sign: bool = False,
    bolt_bin: str | None = None,
) -> tuple[str, str, str]:
    if lightweight and sign:
        raise BoltTagError("--lightweight and --sign cannot be combined (lightweight tags cannot carry signatures)")
    if lightweight and message is not None:
        raise BoltTagError("--lightweight and -m/--message cannot be combined (lightweight tags have no message body)")
    tag, commit, bid = format_tag(repo, prefix, rev, bolt_bin=bolt_bin)
    existing = run_cmd(["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}"], repo)
    if existing.returncode == 0:
        existing_commit = resolve_commit(repo, f"refs/tags/{tag}")
        if existing_commit != commit:
            raise BoltTagError(f"tag {tag!r} already exists on different commit {existing_commit} (wanted {commit})")
        verify_tag(repo, tag, bolt_bin=bolt_bin)
        return tag, commit, bid

    if lightweight:
        mk = run_cmd(["git", "tag", tag, commit], repo)
    else:
        msg = message if message is not None else f"{prefix} (blake3:{bid})"
        flag = "-s" if sign else "-a"
        mk = run_cmd(["git", "tag", flag, tag, commit, "-m", msg], repo)
    if mk.returncode != 0:
        err = (mk.stderr or mk.stdout).decode("utf-8", errors="replace").strip()
        raise BoltTagError(f"git tag failed for {tag!r}: {err}")

    verify_tag(repo, tag, bolt_bin=bolt_bin)
    return tag, commit, bid


def verify_tag(repo: Path, tag: str, bolt_bin: str | None = None) -> tuple[str, str]:
    m = DIGEST_TAG_RE.fullmatch(tag)
    if not m:
        raise BoltTagError(f"tag {tag!r} is not digest-bound (expected <prefix>+blake3-<64-hex>)")
    expected_bid = m.group(2)
    commit = resolve_commit(repo, f"refs/tags/{tag}")
    actual_bid = bolt_verify_and_id(repo, commit, bolt_bin=bolt_bin, expect=expected_bid)
    return commit, actual_bid


def list_tags(repo: Path) -> list[str]:
    res = run_cmd(["git", "tag", "--list"], repo)
    if res.returncode != 0:
        raise BoltTagError("git tag --list failed")
    return [ln.strip() for ln in res.stdout.decode("utf-8", errors="replace").splitlines() if ln.strip()]


def verify_all_tags(repo: Path, *, only_digest_bound: bool = False, bolt_bin: str | None = None) -> list[tuple[str, str, str]]:
    tags = list_tags(repo)
    checked: list[tuple[str, str, str]] = []
    errors: list[str] = []
    for tag in tags:
        if only_digest_bound and "+blake3-" not in tag:
            continue
        try:
            commit, bid = verify_tag(repo, tag, bolt_bin=bolt_bin)
            checked.append((tag, commit, bid))
        except BoltTagError as exc:
            errors.append(str(exc))
    if errors:
        raise BoltTagError(f"{len(errors)} tag verification failure(s):\n  " + "\n  ".join(errors))
    return checked


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Create and verify git-bolt digest-bound Git tags (<prefix>+blake3-<64-hex>).")
    ap.add_argument("--repo", type=Path, default=Path("."), help="Path to Git repository (default: .)")
    ap.add_argument("--git-bolt", dest="bolt_bin", default=None, help="Explicit path to git-bolt binary")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_fmt = sub.add_parser("format", help="Print canonical <prefix>+blake3-<64-hex> for <rev>")
    p_fmt.add_argument("prefix", help="Tag prefix (e.g. v0.19.0, spec-2026-12)")
    p_fmt.add_argument("rev", nargs="?", default="HEAD", help="Target revision (default: HEAD)")

    p_mk = sub.add_parser("create", help="Verify <rev> and create digest-bound tag <prefix>+blake3-<64-hex>")
    p_mk.add_argument("prefix", help="Tag prefix (e.g. v0.19.0, spec-2026-12)")
    p_mk.add_argument("rev", nargs="?", default="HEAD", help="Target revision (default: HEAD)")
    p_mk.add_argument("-m", "--message", default=None, help="Annotated/signed tag message")
    p_mk.add_argument("-s", "--sign", action="store_true", help="Create a cryptographically signed heavyweight tag (`git tag -s`)")
    p_mk.add_argument("--lightweight", action="store_true", help="Create a lightweight digest-bound tag instead of heavyweight")

    p_ver = sub.add_parser("verify", help="Cryptographically verify a single digest-bound tag")
    p_ver.add_argument("tag", help="Tag name to verify")

    p_all = sub.add_parser("verify-all", help="Cryptographically verify tags in the repository")
    p_all.add_argument("--only-digest-bound", action="store_true", help="Check only tags containing '+blake3-' (skip historical pre-policy tags)")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "format":
            tag, _commit, _bid = format_tag(args.repo, args.prefix, args.rev, bolt_bin=args.bolt_bin)
            print(tag)
        elif args.cmd == "create":
            tag, _commit, _bid = create_tag(
                args.repo,
                args.prefix,
                args.rev,
                message=args.message,
                lightweight=args.lightweight,
                sign=args.sign,
                bolt_bin=args.bolt_bin,
            )
            print(tag)
        elif args.cmd == "verify":
            commit, bid = verify_tag(args.repo, args.tag, bolt_bin=args.bolt_bin)
            print(f"OK {args.tag} -> {commit[:12]} (blake3:{bid})")
        elif args.cmd == "verify-all":
            checked = verify_all_tags(args.repo, only_digest_bound=args.only_digest_bound, bolt_bin=args.bolt_bin)
            print(f"OK {len(checked)} tag(s) verified")
    except BoltTagError as exc:
        print(f"bolt_tag: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
