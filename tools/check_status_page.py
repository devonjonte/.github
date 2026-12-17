#!/usr/bin/env python3
"""Fail if profile/README.md disagrees with reality or Tier 1/2 anti-bitrot automation missed a surface.

Runs weekly in CI (or by hand: `python3 tools/check_status_page.py`).
Per Manual Ch. 1 (Tier 3), the org-wide checks below are strictly an
automation-bug detector — when any invariant fires, fix the missing or broken
Tier 1/Tier 2 guard in the affected repository, not only the drifted file.

Checks:
1. Every servil-software-factory repository linked from profile/README.md exists,
   is public, and has a non-empty description.
2. Every crates.io package linked from profile/README.md exists on crates.io.
3. No linked repository publishes scratch `docs/preview-*.html` pages.
4. No linked repository README links deprecated personal GitHub Pages URLs
   (`devonjonte.github.io/` or `johnservil.github.io/`).
5. Any local benchmark SVG embedded in a linked repository's README that stamps
   that repository's own release version matches the repository's latest GitHub
   Release X.Y.Z, and embeds a traceable source repository/page URL inside the
   SVG so detached copies can be traced back and reproduced (detecting gaps in
   per-repo Tier 2 release/CI chart checks).

Exit 1 (with one line per problem) on any mismatch. No credentials needed
(uses GITHUB_TOKEN when set to avoid anonymous rate limits).
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request

ORG = "servil-software-factory"
UA = {"User-Agent": "ssf-status-page-check/2.0"}

DEPRECATED_PAGES_RE = re.compile(r"https?://(?:devonjonte|johnservil)\.github\.io/", re.IGNORECASE)
TRACEABLE_SOURCE_RE = re.compile(
    r"(?:github\.com/servil-software-factory/|servil-software-factory\.github\.io/)",
    re.IGNORECASE,
)
README_SVG_RE = re.compile(r"""(?:!\[[^\]]*\]\(|<img[^>]+src=["'])([^)"'\s]+\.svg)\b""", re.IGNORECASE)
TAG_SEMVER_RE = re.compile(r"^v?(\d+\.\d+\.\d+)(?:[+-].*)?$")
OWN_CHART_VERSION_RES: dict[str, re.Pattern[str]] = {
    "BLAKE3": re.compile(r"BLAKE3[- ]servil\s+(\d+\.\d+\.\d+)\b", re.IGNORECASE),
    "b3sum": re.compile(r"\bb3sums?\s+(\d+\.\d+\.\d+)\b", re.IGNORECASE),
}


def get_json(url: str, headers: dict[str, str] | None = None):
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def get_optional_json(url: str, headers: dict[str, str] | None = None):
    try:
        return get_json(url, headers=headers)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def decode_contents_text(payload: dict | None) -> str | None:
    if not isinstance(payload, dict) or payload.get("encoding") != "base64":
        return None
    return base64.b64decode(payload["content"]).decode("utf-8", errors="replace")


def check_readme_invariants(
    repo: str,
    readme_text: str | None,
    docs_entries: list[dict] | None,
    latest_release_tag: str | None,
    fetch_svg,
) -> list[str]:
    """Pure, unit-testable Tier 3 automation-bug checks for one repository."""
    problems: list[str] = []

    if isinstance(docs_entries, list):
        for entry in docs_entries:
            name = entry.get("name", "") if isinstance(entry, dict) else ""
            if name.startswith("preview-") and name.endswith(".html"):
                problems.append(
                    f"{repo}: scratch preview page docs/{name} is published (Tier 2 CI guard missing/bypassed)"
                )

    if readme_text:
        if DEPRECATED_PAGES_RE.search(readme_text):
            problems.append(
                f"{repo}: README.md links deprecated personal GitHub Pages URL (devonjonte/johnservil.github.io)"
            )

        ver_re = OWN_CHART_VERSION_RES.get(repo)
        rel_m = TAG_SEMVER_RE.match(latest_release_tag) if latest_release_tag else None
        if ver_re and rel_m:
            want_xyz = rel_m.group(1)
            for rel_svg in sorted(set(README_SVG_RE.findall(readme_text))):
                if rel_svg.startswith(("http://", "https://")):
                    continue
                svg_text = fetch_svg(rel_svg)
                if not svg_text:
                    continue
                m = ver_re.search(svg_text)
                if m:
                    if m.group(1) != want_xyz:
                        problems.append(
                            f"{repo}: README chart {rel_svg} stamps {m.group(1)} != latest release {want_xyz} "
                            "(Tier 2 chart freshness guard failed/missing)"
                        )
                    if not TRACEABLE_SOURCE_RE.search(svg_text):
                        problems.append(
                            f"{repo}: README chart {rel_svg} lacks a traceable servil-software-factory source URL "
                            "(Tier 2 chart provenance guard failed/missing)"
                        )

    return problems


def main() -> int:
    text = open("profile/README.md", encoding="utf-8").read()
    problems: list[str] = []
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
            d = get_json(f"https://api.github.com/repos/{ORG}/{repo}", headers=gh_headers)
        except Exception as e:
            problems.append(f"{repo}: cannot fetch repo ({e})")
            continue
        if d.get("private"):
            problems.append(f"{repo}: linked from the public status page but is private")
            continue
        if not (d.get("description") or "").strip():
            problems.append(f"{repo}: has no repository description")

        # Tier 3 automation-bug checks on default branch
        try:
            readme_text = decode_contents_text(
                get_optional_json(f"https://api.github.com/repos/{ORG}/{repo}/contents/README.md", headers=gh_headers)
            )
            docs_entries = get_optional_json(
                f"https://api.github.com/repos/{ORG}/{repo}/contents/docs", headers=gh_headers
            )
            rel = get_optional_json(
                f"https://api.github.com/repos/{ORG}/{repo}/releases/latest", headers=gh_headers
            )
            latest_tag = rel.get("tag_name") if isinstance(rel, dict) else None

            def fetch_svg(rel_path: str, _repo: str = repo) -> str | None:
                return decode_contents_text(
                    get_optional_json(
                        f"https://api.github.com/repos/{ORG}/{_repo}/contents/{rel_path.lstrip('./')}",
                        headers=gh_headers,
                    )
                )

            problems.extend(check_readme_invariants(repo, readme_text, docs_entries, latest_tag, fetch_svg))
        except Exception as e:
            problems.append(f"{repo}: Tier 3 freshness check failed ({e})")

    for crate in linked_crates:
        try:
            d = get_json(f"https://crates.io/api/v1/crates/{crate}")
            if not d.get("crate", {}).get("max_version"):
                problems.append(f"crates.io/{crate}: missing max_version")
        except Exception as e:
            problems.append(f"crates.io/{crate}: cannot fetch crate ({e})")

    if problems:
        print("status page & Tier 3 freshness check FAILED:")
        for p in problems:
            print(" -", p)
        return 1
    print(
        f"status page & Tier 3 freshness check OK ({len(linked_repos)} linked repos, "
        f"{len(linked_crates)} linked crates verified)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
