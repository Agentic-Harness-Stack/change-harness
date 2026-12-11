from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import re
import unittest
from pathlib import Path

from change_harness.policy import classify, load_policy

ROOT = repo_root()
EXAMPLE_DIR = ROOT / "examples" / "adopters" / "doc-harness"
CONFIG = EXAMPLE_DIR / "change-harness.yaml"
OWNERSHIP = EXAMPLE_DIR / "ownership.example.json"

EXPECTED_PROTECTED = {
    "GOVERNANCE.md",
    "AGENTS.md",
    "docs/process/**",
    "packages/doc-harness-contracts/**",
    "schema/**",
}

PROTECTED_PATHS = (
    "GOVERNANCE.md",
    "AGENTS.md",
    "docs/process/UNIFIED-AGENT-WORKFLOW.md",
    "docs/process/nested/page.md",
    "packages/doc-harness-contracts/README.md",
    "schema/example.schema.json",
)

FOREIGN_TRUTH_PATHS = (
    "docs/PROJECT-PANORAMA.md",
    "docs/PROJECT-MAP.html",
    "docs/PROJECT-MAP.svg",
)


def _top_level_keys(text: str) -> dict[str, str]:
    keys: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0].isspace():
            continue
        match = re.fullmatch(r"([A-Za-z0-9_-]+):[ \t]*(.*)", line)
        if match:
            keys[match.group(1)] = match.group(2).strip()
    return keys


class AdopterExampleTests(unittest.TestCase):
    def test_example_files_exist(self) -> None:
        for path in (CONFIG, OWNERSHIP, EXAMPLE_DIR / "README.md"):
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file(), path)

    def test_yaml_keeps_only_minimal_bootstrap_params(self) -> None:
        keys = _top_level_keys(CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(
            set(keys),
            {"mode", "autonomy", "reviewers", "profile"},
        )
        self.assertEqual(keys["mode"], "shadow")
        self.assertEqual(keys["autonomy"], "R0")
        self.assertEqual(keys["profile"], "auto")
        self.assertEqual(keys["reviewers"], "[]")
        self.assertNotIn("author", keys)
        self.assertNotIn("policy", keys)
        self.assertNotIn("policy_overlay", keys)

    def test_author_is_optional_and_documented_as_kilo_compatible(self) -> None:
        text = CONFIG.read_text(encoding="utf-8")
        self.assertIn("# author is optional", text)
        self.assertIn("author: kilo", text)
        self.assertNotRegex(text, r"(?m)^author:")

    def test_reviewers_are_optional_for_shadow_r0(self) -> None:
        text = CONFIG.read_text(encoding="utf-8")
        seats = re.findall(r"^\s*-\s*seat:\s*(\S+)\s*$", text, re.MULTILINE)
        self.assertEqual(seats, [])
        self.assertIn("reviewers: []", text)

    def test_ownership_loads_with_generic_policy_loader(self) -> None:
        policy = load_policy(OWNERSHIP)
        self.assertEqual(policy["profile"], "doc-harness")
        self.assertEqual(policy["autonomy"], "R0")
        self.assertEqual(set(policy["c0"]), EXPECTED_PROTECTED)

    def test_doc_harness_truth_docs_are_protected(self) -> None:
        policy = load_policy(OWNERSHIP)
        for path in PROTECTED_PATHS:
            with self.subTest(path=path):
                result = classify([path], policy)
                self.assertEqual(result["risk"], "C0", path)
                self.assertTrue(result["c0"], path)
                self.assertEqual(result["decision"], "ESCALATE", path)
                self.assertEqual(result["matched_paths"], [path], path)

    def test_example_does_not_inherit_foreign_truth_docs(self) -> None:
        policy = load_policy(OWNERSHIP)
        for path in FOREIGN_TRUTH_PATHS:
            with self.subTest(path=path):
                result = classify([path], policy)
                self.assertNotEqual(result["risk"], "C0", path)
                self.assertFalse(result["c0"], path)
        joined = "\n".join(policy["c0"])
        self.assertNotIn("PROJECT-PANORAMA", joined)
        self.assertNotIn("PROJECT-MAP", joined)
        for path in ("root/**", ".github/workflows/**", "Makefile", "pyproject.toml"):
            with self.subTest(path=path):
                self.assertNotIn(path, policy["c0"])

    def test_ownership_does_not_protect_arbitrary_paths(self) -> None:
        policy = load_policy(OWNERSHIP)
        for path in ("src/app.py", "tests/test_app.py", "README.md", "unknown/file.xyz"):
            with self.subTest(path=path):
                result = classify([path], policy)
                self.assertNotEqual(result["risk"], "C0", path)
                self.assertFalse(result["c0"], path)


if __name__ == "__main__":
    unittest.main()