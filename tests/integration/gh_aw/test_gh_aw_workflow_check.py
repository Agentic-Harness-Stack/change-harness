from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = repo_root()
MODULE_PATH = ROOT / "tools" / "gh_aw" / "check_workflow.py"
SPEC = importlib.util.spec_from_file_location("gh_aw_check", MODULE_PATH)
assert SPEC and SPEC.loader
gh = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gh)


VALID = (ROOT / "examples" / "gh-aw" / "doc-harness-reviewer.md").read_text(encoding="utf-8")


class GhAwWorkflowCheckTests(unittest.TestCase):
    def check(self, text: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "reviewer.md"
            p.write_text(text, encoding="utf-8")
            return gh.check_source(p)

    def test_valid_example_passes(self) -> None:
        self.assertEqual(self.check(VALID), [])

    def test_merge_pull_request_rejected(self) -> None:
        errors = self.check(VALID.replace("  create-check-run:", "  merge-pull-request:\n    max: 1\n  create-check-run:"))
        self.assertTrue(any("merge-pull-request" in e for e in errors))

    def test_create_pull_request_rejected(self) -> None:
        errors = self.check(VALID.replace("  create-check-run:", "  create-pull-request:\n  create-check-run:"))
        self.assertTrue(any("create-pull-request" in e for e in errors))

    def test_write_permission_rejected(self) -> None:
        errors = self.check(VALID.replace("  contents: read", "  contents: write"))
        self.assertTrue(any("contents: write" in e for e in errors))

    def test_secret_reference_rejected(self) -> None:
        errors = self.check(VALID.replace("  actions: read", "  actions: read\n  env:\n    TOKEN: ${{ secrets.REVIEWER_KEY }}"))
        self.assertTrue(any("secrets" in e or "REVIEWER_KEY" in e for e in errors))

    def test_target_wildcard_rejected(self) -> None:
        errors = self.check(VALID.replace("    target: triggering", '    target: "*"'))
        self.assertTrue(any("wildcard" in e for e in errors))

    def test_check_name_must_be_advisory(self) -> None:
        errors = self.check(VALID.replace("gh-aw-review-advisory", "change-harness/verdict"))
        self.assertTrue(any("advisory name" in e for e in errors))

    def test_missing_strict_rejected(self) -> None:
        errors = self.check(VALID.replace("strict: true", "strict: false"))
        self.assertTrue(any("strict" in e for e in errors))

    def test_report_issue_write_rejected(self) -> None:
        errors = self.check(VALID.replace("    report-as-issue: false", "    report-as-issue: true"))
        self.assertTrue(any("issue writes" in e for e in errors))

    def test_upload_without_max_rejected(self) -> None:
        errors = self.check(VALID.replace("    max-uploads: 1", "    max-uploads: 5"))
        self.assertTrue(any("max-uploads" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
