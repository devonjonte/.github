#!/usr/bin/env python3
"""Fail if profile/README.md's project-status tables disagree with reality.

Checks (weekly in CI, or run by hand: python3 tools/check_status_page.py):
- Every servil-software-factory repository linked from profile/README.md
  exists, is public, and has a non-empty description.
- Every crates.io package linked from profile/README.md exists on crates.io.
Exit 1 (with one line per problem) on any mismatch. No credentials needed.
"""
import json, os, re, sys, urllib.request

ORG = "servil-software-factory"
UA = {"User-Agent": "ssf-status-page-check/1.0"}


def get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    text = open("profile/README.md", encoding="utf-8").read()
    problems = []
    linked_repos = {
        repo
        for repo in re.findall(rf"github\.com/{ORG}/([A-Za-z0-9._-]+)", text)
        if repo not in ("profile",)
    }
    linked_crates = sorted(set(re.findall(r"crates\.io/crates/([A-Za-z0-9_-]+)", text)))

    gh_headers = dict(UA)
    if os.environ.get("GITHUB_TOKEN"):
        gh_headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]

    for repo in sorted(linked_repos):
        try:
            d = get(f"https://api.github.com/repos/{ORG}/{repo}", headers=gh_headers)
        except Exception as e:
            problems.append(f"{repo}: cannot fetch repo ({e})")
            continue
        if d.get("private"):
            problems.append(f"{repo}: linked from the public status page but is private")
        if not (d.get("description") or "").strip():
            problems.append(f"{repo}: has no repository description")

    for crate in linked_crates:
        try:
            d = get(f"https://crates.io/api/v1/crates/{crate}")
            if not d.get("crate", {}).get("max_version"):
                problems.append(f"crates.io/{crate}: missing max_version")
        except Exception as e:
            problems.append(f"crates.io/{crate}: cannot fetch crate ({e})")

    if problems:
        print("status page check FAILED:")
        for p in problems:
            print(" -", p)
        return 1
    print(f"status page check OK ({len(linked_repos)} linked repos, {len(linked_crates)} linked crates verified)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
