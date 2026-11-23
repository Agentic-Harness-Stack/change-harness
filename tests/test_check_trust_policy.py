from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_trust_policy.py"
FIXTURE_DIRS = ("root", "spec/v0.1")


def load_module():
    spec = importlib.util.spec_from_file_location("check_trust_policy_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def copy_repo(destination: Path) -> None:
    """Copy exactly the pinned files plus their fixtures into a temp root."""
    module = load_module()
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for relative in FIXTURE_DIRS:
        shutil.copytree(REPO / relative, destination / relative, ignore=ignore)
    for relative in module.GATE_SCRIPT_FILES + module.GATE_WORKFLOW_FILES:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / relative, target)


def run_check(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--policy",
            str(root / "root/trust-policy.json"),
            "--gates",
            str(root / "root/gates.lock"),
            "--trustees",
            str(root / "root/trustees.yaml"),
            "--evidence-pub",
            str(root / "root/trusted-evidence.pub"),
            "--permit-pub",
            str(root / "root/trusted-permit.pub"),
        ],
        capture_output=True,
        text=True,
    )


class TrustPolicyGatePinningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        copy_repo(self.root)

    def assert_failed_with(self, result: subprocess.CompletedProcess[str], token: str) -> None:
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(token, result.stderr)

    def test_unmodified_copy_passes(self) -> None:
        result = run_check(self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"ok": true', result.stdout)

    def test_modified_script_fails(self) -> None:
        target = self.root / "scripts/check_plan.py"
        target.write_bytes(target.read_bytes() + b"\n# tampered\n")
        self.assert_failed_with(run_check(self.root), "gate-scripts")

    def test_modified_workflow_fails(self) -> None:
        target = self.root / ".github/workflows/ci.yml"
        target.write_bytes(target.read_bytes() + b"\n# tampered\n")
        self.assert_failed_with(run_check(self.root), "gate-workflows")

    def test_missing_allowlisted_script_fails(self) -> None:
        (self.root / "scripts/check_plan.py").unlink()
        self.assert_failed_with(run_check(self.root), "gate-scripts-present")

    def test_missing_allowlisted_workflow_fails(self) -> None:
        (self.root / ".github/workflows/ci.yml").unlink()
        self.assert_failed_with(run_check(self.root), "gate-workflows-present")

    def test_extra_unpinned_script_fails(self) -> None:
        (self.root / "scripts/unpinned_gate.py").write_text("print('unpinned')\n", encoding="utf-8")
        self.assert_failed_with(run_check(self.root), "gate-scripts-extra")

    def test_extra_unpinned_workflow_fails(self) -> None:
        (self.root / ".github/workflows/unpinned.yml").write_text("name: unpinned\n", encoding="utf-8")
        self.assert_failed_with(run_check(self.root), "gate-workflows-extra")


class DirectoryDigestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, relative: str, payload: bytes) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)

    def test_digest_is_order_independent(self) -> None:
        self.write("a.py", b"alpha\n")
        self.write("b.py", b"beta\n")
        first = self.module.directory_digest(self.root, ("b.py", "a.py"))
        second = self.module.directory_digest(self.root, ("a.py", "b.py"))
        self.assertEqual(first, second)

    def test_digest_is_path_relative_and_crlf_normalized(self) -> None:
        self.write("a.py", b"alpha\r\n")
        first = self.module.directory_digest(self.root, ("a.py",))
        self.write("a.py", b"alpha\n")
        second = self.module.directory_digest(self.root, ("a.py",))
        self.assertEqual(first, second)

        other_root = Path(self._tmp.name) / "nested"
        (other_root / "a.py").parent.mkdir(parents=True, exist_ok=True)
        (other_root / "a.py").write_bytes(b"alpha\n")
        third = self.module.directory_digest(other_root, ("a.py",))
        self.assertEqual(second, third)

    def test_digest_changes_when_content_changes(self) -> None:
        self.write("a.py", b"alpha\n")
        first = self.module.directory_digest(self.root, ("a.py",))
        self.write("a.py", b"alpha modified\n")
        second = self.module.directory_digest(self.root, ("a.py",))
        self.assertNotEqual(first, second)

    def test_missing_files_reports_absent_allowlist_entries(self) -> None:
        self.write("present.py", b"x\n")
        self.assertEqual(
            self.module.missing_files(self.root, ("present.py", "absent.py")),
            ["absent.py"],
        )

    def test_extra_gate_files_reports_unlisted_matches(self) -> None:
        self.write("scripts/pinned.py", b"x\n")
        self.write("scripts/unpinned.py", b"y\n")
        self.write("scripts/notes.txt", b"z\n")
        self.assertEqual(
            self.module.extra_gate_files(self.root, ("scripts/*.py",), ("scripts/pinned.py",)),
            ["scripts/unpinned.py"],
        )

    def test_extra_gate_files_ignores_untracked_files_in_git_checkout(self) -> None:
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write("scripts/pinned.py", b"x\n")
        subprocess.run(["git", "-C", str(self.root), "add", "scripts/pinned.py"], check=True)
        self.write("scripts/scratch.py", b"y\n")
        self.assertEqual(
            self.module.extra_gate_files(self.root, ("scripts/*.py",), ("scripts/pinned.py",)),
            [],
        )
        subprocess.run(["git", "-C", str(self.root), "add", "scripts/scratch.py"], check=True)
        self.assertEqual(
            self.module.extra_gate_files(self.root, ("scripts/*.py",), ("scripts/pinned.py",)),
            ["scripts/scratch.py"],
        )


if __name__ == "__main__":
    unittest.main()