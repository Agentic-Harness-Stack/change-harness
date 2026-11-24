from __future__ import annotations

import re
import unittest
from pathlib import Path

from change_harness.policy import classify, load_policy

ROOT = Path(__file__).resolve().parents[1]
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
            {"mode", "autonomy", "author", "reviewers", "profile"},
        )
        self.assertEqual(keys["mode"], "shadow")
        self.assertEqual(keys["autonomy"], "R1")
        self.assertEqual(keys["author"], "kilocode")
        self.assertEqual(keys["profile"], "auto")
        self.assertNotIn("policy", keys)
        self.assertNotIn("policy_overlay", keys)

    def test_yaml_declares_two_reviewer_seats(self) -> None:
        text = CONFIG.read_text(encoding="utf-8")
        seats = re.findall(r"^\s*-\s*seat:\s*(\S+)\s*$", text, re.MULTILINE)
        self.assertEqual(len(seats), 2)
        self.assertEqual(len(set(seats)), 2)

    def test_ownership_loads_with_generic_policy_loader(self) -> None:
        policy = load_policy(OWNERSHIP)
        self.assertEqual(policy["profile"], "doc-harness")
        self.assertEqual(policy["autonomy"], "R1")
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