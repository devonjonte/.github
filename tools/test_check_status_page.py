#!/usr/bin/env python3
"""Planted-fault unit tests for tools/check_status_page.py Tier 3 automation-bug checks."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_status_page as csp


class TestTier3FreshnessDetector(unittest.TestCase):
    def test_clean_repo_passes(self):
        readme = '<img src="docs/images/hash-epyc-128mib.svg" alt="chart">\nSee https://servil-software-factory.github.io/bench-hashes/.'
        docs = [{"name": "index.html"}, {"name": "metrics.json"}]
        svg = "<svg><!-- ssf-provenance: github.com/servil-software-factory/BLAKE3 --><text>BLAKE3-Servil 0.20.0+abc</text></svg>"
        problems = csp.check_readme_invariants(
            "BLAKE3", readme, docs, "v0.20.0+blake3-deadbeef", lambda p: svg if p.endswith("hash-epyc-128mib.svg") else None
        )
        self.assertEqual(problems, [])

    def test_detects_scratch_preview_html(self):
        docs = [{"name": "index.html"}, {"name": "preview-copy-draft.html"}]
        problems = csp.check_readme_invariants("bench-sigs", "# ok", docs, None, lambda _: None)
        self.assertEqual(len(problems), 1)
        self.assertIn("preview-copy-draft.html", problems[0])

    def test_detects_deprecated_personal_pages_url(self):
        readme = "Live map: https://devonjonte.github.io/bench-sigs/"
        problems = csp.check_readme_invariants("bench-sigs", readme, [], None, lambda _: None)
        self.assertEqual(len(problems), 1)
        self.assertIn("deprecated personal GitHub Pages", problems[0])

    def test_detects_stale_own_version_readme_svg(self):
        readme = '![bench](docs/images/b3sum-epyc-1000-files.svg)'
        stale_svg = "<svg><text>b3sum 0.16.0 (abc1234, blake3-servil 0.20.0) github.com/servil-software-factory/b3sum</text></svg>"
        problems = csp.check_readme_invariants(
            "b3sum", readme, [], "v0.17.0+blake3-deadbeef", lambda _: stale_svg
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("0.16.0 != latest release 0.17.0", problems[0])

    def test_detects_untraceable_readme_benchmark_svg(self):
        readme = '![bench](docs/images/b3sum-epyc-1000-files.svg)'
        untraceable_svg = "<svg><text>b3sum 0.17.0 (abc1234, blake3-servil 0.20.0)</text></svg>"
        problems = csp.check_readme_invariants(
            "b3sum", readme, [], "v0.17.0+blake3-deadbeef", lambda _: untraceable_svg
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("lacks a traceable servil-software-factory source URL", problems[0])

    def test_allows_non_versioned_logo_svgs(self):
        readme = '<img src="media/BLAKE3.svg">'
        problems = csp.check_readme_invariants(
            "BLAKE3", readme, [], "v0.20.0+blake3-deadbeef", lambda _: "<svg><path/></svg>"
        )
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
