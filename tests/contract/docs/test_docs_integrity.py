"""Contract tests for ``tools/check_docs_integrity.py``.

CLI-driven and stdlib-only, like ``test_live_pins.py``: no sys.path bootstrap,
no importlib loader stubs and no test-to-test imports. The tool is exercised
through its real exit codes and JSON contract, so a regression in the ratchet
itself cannot hide behind an in-process import.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
TOOL = REPO / "tools" / "check_docs_integrity.py"
PLAN = REPO / "docs" / "plan.json"
KEYS = ("docs_root_files", "duplicate_basenames", "plan_missing_refs")


def run_tool(root: Path | None = None, *extra: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(TOOL)]
    if root is not None:
        command += ["--root", str(root)]
    command += list(extra)
    return subprocess.run(
        command, cwd=REPO, capture_output=True, text=True, check=False,
    )


def report(root: Path | None = None) -> dict[str, object]:
    completed = run_tool(root, "--json")
    if completed.returncode not in (0, 1):
        raise AssertionError("unexpected exit: %s\n%s" % (
            completed.returncode, completed.stdout + completed.stderr))
    return json.loads(completed.stdout)


def baseline() -> dict[str, list[str]]:
    completed = run_tool(None, "--list-baseline", "--json")
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def make_tree(tmp: str, declared: dict[str, list[str]]) -> Path:
    """Materialise a minimal tree that exactly matches the declared baseline."""
    root = Path(tmp)
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    for name in declared["docs_root_files"]:
        (docs / name).write_text("# %s\n" % name, encoding="utf-8")
    # One duplicate basename: the basename must also live in a subdirectory.
    for name in declared["duplicate_basenames"]:
        sub = docs / "design"
        sub.mkdir(exist_ok=True)
        (sub / name).write_text("# historical\n", encoding="utf-8")
    plan = {
        "current": "R0",
        "nodes": [
            {
                "id": "R0",
                "status": "active",
                "evidence": ["docs/README.md", *declared["plan_missing_refs"]],
            }
        ],
    }
    (docs / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return root


class DocsIntegrityTests(unittest.TestCase):
    def test_current_repository_matches_declared_baseline(self) -> None:
        result = report(REPO)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["drift"], {})

    def test_json_report_has_the_documented_shape(self) -> None:
        result = report(REPO)
        self.assertEqual(
            set(result),
            {"root", "ok", "observed", "baseline", "drift",
             "unreferenced_docs", "counts", "note"},
        )
        for key in KEYS:
            self.assertIn(key, result["observed"])
            self.assertIn(key, result["baseline"])
        self.assertIn("read-only", result["note"])

    def test_list_baseline_is_deterministic_sorted_and_complete(self) -> None:
        first = run_tool(None, "--list-baseline", "--json")
        second = run_tool(None, "--list-baseline", "--json")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout, "baseline must be deterministic")
        payload = json.loads(first.stdout)
        self.assertEqual(set(payload), set(KEYS))
        for key in KEYS:
            with self.subTest(key=key):
                self.assertEqual(payload[key], sorted(set(payload[key])))
        # Zero is the intended end state for a debt class, not a missing
        # entry: dangling plan references and duplicate Markdown basenames
        # have both been paid off. Pin that explicitly so they cannot grow back.
        self.assertEqual(payload["plan_missing_refs"], [])
        self.assertGreater(len(payload["docs_root_files"]), 0)
        self.assertEqual(payload["duplicate_basenames"], [])

    def test_list_baseline_without_json_is_an_argument_error(self) -> None:
        completed = run_tool(None, "--list-baseline")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("--json", completed.stderr)

    def test_minimal_tree_matching_the_baseline_is_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, baseline())
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 0, completed.stdout)
            self.assertTrue(json.loads(completed.stdout)["ok"])

    def test_new_loose_docs_root_file_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, baseline())
            (root / "docs" / "yet-another-canary.md").write_text("x\n", encoding="utf-8")
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 1)
            result = json.loads(completed.stdout)
            self.assertFalse(result["ok"])
            self.assertIn(
                "yet-another-canary.md",
                result["drift"]["docs_root_files"]["added"],
            )

    def test_removing_a_declared_file_also_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, baseline())
            victim = "roadmap.md"
            (root / "docs" / victim).unlink()
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 1)
            result = json.loads(completed.stdout)
            self.assertIn(victim, result["drift"]["docs_root_files"]["removed"])

    def test_new_duplicate_basename_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, baseline())
            (root / "docs" / "reports").mkdir(exist_ok=True)
            (root / "docs" / "reports" / "status.md").write_text("x\n", encoding="utf-8")
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 1)
            result = json.loads(completed.stdout)
            self.assertIn(
                "status.md", result["drift"]["duplicate_basenames"]["added"]
            )

    def test_new_dangling_plan_evidence_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, baseline())
            plan_path = root / "docs" / "plan.json"
            data = json.loads(plan_path.read_text(encoding="utf-8"))
            data["nodes"][0]["evidence"].append("docs/reviews/does-not-exist.md")
            plan_path.write_text(json.dumps(data), encoding="utf-8")
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 1)
            result = json.loads(completed.stdout)
            self.assertIn(
                "docs/reviews/does-not-exist.md",
                result["drift"]["plan_missing_refs"]["added"],
            )

    def test_plan_reference_baseline_is_zero_tolerance(self) -> None:
        """The v0.1 retired snapshots were fixed; no dangling ref is allowed."""
        result = report(REPO)
        self.assertEqual(result["baseline"]["plan_missing_refs"], [])
        self.assertEqual(result["observed"]["plan_missing_refs"], [])
        self.assertTrue(result["ok"])

    def test_retired_snapshot_evidence_is_descriptive_and_traceable(self) -> None:
        """Fixing the refs must not erase the historical evidence identity.

        The exact snapshot filenames stay in docs/plan.json as descriptive
        notes, and docs/reports/README.md still catalogues them by name.
        """
        plan_text = PLAN.read_text(encoding="utf-8")
        catalog = (REPO / "docs" / "reports" / "README.md").read_text(
            encoding="utf-8"
        )
        for name in (
            "2026-11-22-final-audit.md",
            "2026-11-22-trusted-verifier-p0.md",
        ):
            with self.subTest(name=name):
                self.assertIn(name, plan_text)
                self.assertIn(name, catalog)
        # Rewritten as descriptive notes: they are no longer path references.
        self.assertNotIn("docs/reviews/2026-11-22-final-audit.md", plan_text)
        self.assertNotIn(
            "docs/reviews/2026-11-22-trusted-verifier-p0.md", plan_text
        )

    def test_dangling_evidence_dot_prefix_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, baseline())
            plan_path = root / "docs" / "plan.json"
            data = json.loads(plan_path.read_text(encoding="utf-8"))
            data["nodes"][0]["evidence"].append("./docs/reviews/gone.md")
            plan_path.write_text(json.dumps(data), encoding="utf-8")
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 1)
            result = json.loads(completed.stdout)
            self.assertIn(
                "./docs/reviews/gone.md",
                result["drift"]["plan_missing_refs"]["added"],
            )

    def test_dangling_evidence_fragment_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, baseline())
            plan_path = root / "docs" / "plan.json"
            data = json.loads(plan_path.read_text(encoding="utf-8"))
            data["nodes"][0]["evidence"].append("docs/reviews/gone.md#L1")
            plan_path.write_text(json.dumps(data), encoding="utf-8")
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 1)
            result = json.loads(completed.stdout)
            self.assertIn(
                "docs/reviews/gone.md#L1",
                result["drift"]["plan_missing_refs"]["added"],
            )

    def test_missing_plan_is_a_structural_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, baseline())
            (root / "docs" / "plan.json").unlink()
            completed = run_tool(root, "--json")
            self.assertEqual(completed.returncode, 2)
            self.assertIn("structural error", completed.stderr)

    def test_bad_root_is_an_argument_error(self) -> None:
        absent = REPO / "this-tree-does-not-exist"
        completed = run_tool(absent, "--json")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("not a usable tree", completed.stderr)

    def test_tool_never_writes_documentation(self) -> None:
        before = PLAN.read_bytes()
        readme = (REPO / "docs" / "README.md").read_bytes()
        run_tool(REPO, "--json")
        run_tool(REPO)
        run_tool(None, "--list-baseline", "--json")
        self.assertEqual(PLAN.read_bytes(), before, "preflight must be read-only")
        self.assertEqual((REPO / "docs" / "README.md").read_bytes(), readme)

    def test_unreferenced_docs_are_reported_but_never_block(self) -> None:
        result = report(REPO)
        self.assertTrue(result["ok"])
        self.assertIsInstance(result["unreferenced_docs"], list)
        self.assertGreater(len(result["unreferenced_docs"]), 0)

    def test_human_output_names_drift_and_the_fix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, baseline())
            (root / "docs" / "extra.md").write_text("x\n", encoding="utf-8")
            completed = run_tool(root)
            self.assertEqual(completed.returncode, 1)
            self.assertIn("DRIFT", completed.stdout)
            self.assertIn("extra.md", completed.stdout)
            self.assertIn("Fix:", completed.stdout)


if __name__ == "__main__":
    unittest.main()
