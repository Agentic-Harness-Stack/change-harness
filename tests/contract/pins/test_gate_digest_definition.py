"""Compare the pinned gate-script digest to how it can actually change.

The gate must move ``gate_scripts_digest`` when one of its own scripts changes:
that is the whole point of pinning the set. A digest that ignores the bytes of a
member file is not a pin - it is a list of names wearing one.

This test is the reason ``check_trust_policy.directory_digest`` hashes with
``update`` per member instead of ``sha256(b"".join(parts))``. The two are the
same function only until a member is added or removed; after that they differ
silently and the pin stops moving.

It lives here rather than in ``test_check_trust_policy`` because it does not
need a repository: it compares two implementations of the *stated* algorithm
against each other, and against the round-trip property the gate relies on.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import hashlib
import importlib.util
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = repo_root()
sys.path.insert(0, str(REPO / "scripts"))

import check_trust_policy as gate  # noqa: E402


def _reference_digest(parts: list[tuple[str, bytes]]) -> str:
    """The algorithm ``directory_digest``'s docstring describes."""

    hasher = hashlib.sha256()
    for relative, content in sorted(parts):
        hasher.update(relative.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(content.replace(b"\r\n", b"\n"))
    return "sha256:" + hasher.hexdigest()


class DirectoryDigestJoiningTests(unittest.TestCase):
    def test_digest_matches_the_streamed_definition(self) -> None:
        parts = [
            ("scripts/a.py", b"print('a')\n"),
            ("src/change_harness/b.py", b"print('b')\n"),
            ("gate/c.mjs", b"export {};\n"),
        ]
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for relative, content in parts:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            actual = gate.directory_digest(root, tuple(p for p, _ in parts))
        self.assertEqual(actual, _reference_digest(parts))

    def test_editing_a_member_moves_the_digest(self) -> None:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "a.py").write_bytes(b"x = 1\n")
            before = gate.directory_digest(root, ("scripts/a.py",))
            (root / "scripts" / "a.py").write_bytes(b"x = 2\n")
            after = gate.directory_digest(root, ("scripts/a.py",))
        self.assertNotEqual(before, after)

    def test_adding_a_member_moves_the_digest(self) -> None:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "a.py").write_bytes(b"x = 1\n")
            (root / "scripts" / "b.py").write_bytes(b"y = 1\n")
            one = gate.directory_digest(root, ("scripts/a.py",))
            two = gate.directory_digest(root, ("scripts/a.py", "scripts/b.py"))
        self.assertNotEqual(one, two)


class WorkflowSetParityTests(unittest.TestCase):
    """#664: the tool must not carry a second workflow list."""

    def test_tool_workflows_equal_gate_workflows(self) -> None:
        tool_path = REPO / "tools" / "gate_digest.py"
        spec = importlib.util.spec_from_file_location("gate_digest_tool", tool_path)
        assert spec is not None and spec.loader is not None
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        self.assertEqual(tuple(tool.gate_workflow_files()), tuple(gate.GATE_WORKFLOW_FILES))
        discovered = sorted(
            path.relative_to(REPO).as_posix()
            for path in (REPO / ".github" / "workflows").glob("*.yml")
        )
        self.assertEqual(sorted(gate.GATE_WORKFLOW_FILES), discovered)
        self.assertIn(".github/workflows/change-harness-merge-group.yml", tool.gate_workflow_files())
        self.assertIn(".github/workflows/scorecard.yml", tool.gate_workflow_files())
        self.assertIn(".github/workflows/upstream-watch.yml", tool.gate_workflow_files())

    def test_cli_matches_the_locked_digest(self) -> None:
        expected = re.search(
            r"^\s*gate_workflows_digest:\s*(\S+)\s*$",
            (REPO / "root" / "gates.lock").read_text(encoding="utf-8"),
            re.MULTILINE,
        )
        self.assertIsNotNone(expected)
        completed = subprocess.run(
            [sys.executable, str(REPO / "tools" / "gate_digest.py"), "--root", str(REPO), "workflows"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stdout.strip(), expected.group(1))  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()
