"""Machine-check the polyglot repository layout contract (issue #323).

`docs/design/architecture/repository-layout.md` declares one contract row per top-level
directory and an index row per CI workflow. Without a guard, both tables drift
the moment a directory or workflow is added. These tests make the document a
live contract instead of prose:

- every tracked top-level directory has exactly one contract row, and no row
  points at a directory that no longer exists;
- every workflow under `.github/workflows/` has an index row, its declared
  trigger matches the file, and no stale row survives a workflow rename;
- the Node gate stays a zero-dependency ES module, which is *why* it has no
  lockfile (a C0 + dependency_paths path in the policy). This closes the
  ticket's "no lockfile" item as a false positive with an executable reason.

Deliberately stdlib-only: no `sys.path` bootstrap, no test-to-test imports, no
`importlib` loader stubs. See #317 / #322 for those debts. Gate structure
invariants live in `test_repository_layout.py`; this file owns the *document*
contract.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

REPO = repo_root()
LAYOUT = REPO / "docs" / "design" / "architecture" / "repository-layout.md"
WORKFLOWS = REPO / ".github" / "workflows"
NODE_GATE = REPO / "gate" / "github"

_TRANSIENT = {
    "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache",
    ".ruff_cache", ".pytest_cache", "htmlcov", "build", "dist",
    ".idea", ".vscode", ".codebuddy",
}

# First table cell of a contract/index row, e.g. `| `gate/` | ... |`.
_ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|", re.M)
_IMPORT_SPEC = re.compile(r"(?:from\s+|import\s*\(?\s*)[\"']([^\"']+)[\"']")
_LOCKFILES = ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "npm-shrinkwrap.json")


def _section(text: str, heading: str) -> str:
    """Return the body of one `## heading` section."""
    captured: list[str] = []
    active = False
    for line in text.splitlines():
        if line.startswith("## "):
            active = line.strip() == "## " + heading
            continue
        if active:
            captured.append(line)
    return "\n".join(captured)


def _rows(heading: str) -> list[str]:
    return _ROW.findall(_section(LAYOUT.read_text(encoding="utf-8"), heading))


def _tracked_paths() -> list[str] | None:
    """Repo-relative paths git reports as tracked, or None if git is unusable."""
    try:
        listed = subprocess.run(
            ["git", "-C", str(REPO), "ls-files", "-z", "--cached"],
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return [p for p in listed.stdout.decode("utf-8", "surrogateescape").split("\x00") if p]


def _top_level_dirs() -> set[str]:
    """Tracked top-level directories, without build/cache noise.

    The contract is about what the repository *ships*, so the source of truth is
    `git ls-files`: an untracked scratch directory (e.g. `temp/` left behind by a
    local run) must not turn this test red, while a genuinely new tracked
    top-level directory must still be caught. Only when git is unavailable (an
    exported tarball) does this fall back to the filesystem scan, which can only
    over-report and therefore fails safe.
    """
    tracked = _tracked_paths()
    found: set[str] = set()
    if tracked is not None:
        for path in tracked:
            head = path.split("/", 1)[0]
            if "/" not in path or not head:
                continue
            if head in _TRANSIENT or head.endswith(".egg-info"):
                continue
            if head.startswith(".") and head != ".github":
                continue
            found.add(head + "/")
        return found
    for entry in REPO.iterdir():
        if not entry.is_dir():
            continue
        name = entry.name
        if name == ".git" or name in _TRANSIENT or name.endswith(".egg-info"):
            continue
        if name.startswith(".") and name != ".github":
            continue
        found.add(name + "/")
    return found


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, check=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "layout", "GIT_AUTHOR_EMAIL": "layout@example.invalid",
            "GIT_COMMITTER_NAME": "layout", "GIT_COMMITTER_EMAIL": "layout@example.invalid",
        },
    )


@unittest.skipUnless(_tracked_paths() is not None, "git is required for this assertion")
class TopLevelDirsIsTrackedOnlyTests(unittest.TestCase):
    """`_top_level_dirs` must read the index, not the working tree.

    Regression: an untracked scratch directory in the repo root (`temp/`) turned
    `test_every_top_level_directory_has_a_contract_row` red. The set must ignore
    untracked paths and still catch a genuinely new *tracked* top-level dir.
    """

    def _derived(self, repo: Path) -> set[str]:
        with unittest.mock.patch.object(sys.modules[__name__], "REPO", repo):
            return _top_level_dirs()

    def test_untracked_dir_is_ignored_and_tracked_dir_is_caught(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            repo = Path(scratch).resolve()
            _git(["init"], repo)
            for name in ("docs/x.md", "newdir/x", "temp/scratch.txt"):
                target = repo / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("x\n", encoding="utf-8")
            _git(["add", "docs", "newdir"], repo)
            # `temp/` exists on disk but is deliberately untracked.
            self.assertTrue((repo / "temp" / "scratch.txt").is_file())
            self.assertEqual(self._derived(repo), {"docs/", "newdir/"})


class LayoutContractTests(unittest.TestCase):
    def test_every_top_level_directory_has_a_contract_row(self) -> None:
        documented = set(_rows("Top-level directory contract"))
        missing = sorted(_top_level_dirs() - documented)
        self.assertEqual(
            missing, [],
            "top-level directories missing from repository-layout.md: %s" % missing,
        )

    def test_contract_table_has_no_stale_rows(self) -> None:
        documented = set(_rows("Top-level directory contract"))
        stale = sorted(documented - _top_level_dirs())
        self.assertEqual(
            stale, [],
            "contract rows for directories that no longer exist: %s" % stale,
        )

    def test_contract_rows_are_complete(self) -> None:
        body = _section(LAYOUT.read_text(encoding="utf-8"), "Top-level directory contract")
        for line in body.splitlines():
            if not line.startswith("|") or "|---" in line or line.startswith("| Path |"):
                continue
            self.assertEqual(
                line.count("|"), 7,
                "contract row must have 6 columns: %s" % line,
            )

    def test_every_workflow_has_an_index_row(self) -> None:
        documented = set(_rows("Workflow index"))
        actual = {p.name for p in WORKFLOWS.glob("*.yml")}
        self.assertTrue(actual, "no workflows found")
        self.assertEqual(
            sorted(actual - documented), [],
            "workflows missing from repository-layout.md index",
        )

    def test_workflow_index_has_no_stale_rows(self) -> None:
        documented = set(_rows("Workflow index"))
        actual = {p.name for p in WORKFLOWS.glob("*.yml")}
        self.assertEqual(
            sorted(documented - actual), [],
            "index rows for workflows that no longer exist",
        )

    def test_declared_triggers_match_the_workflow_files(self) -> None:
        expected = {
            "artifact-freeze.yml": "workflow_dispatch",
            "base-ref.yml": "workflow_call",
            "branch-hygiene.yml": "pull_request",
            "change-harness-enforce.yml": "workflow_call",
            "change-harness-merge-group.yml": "merge_group",
            "change-harness-pr.yml": "workflow_call",
            "change-harness-verdict.yml": "workflow_call",
            "change-harness-verify.yml": "workflow_call",
            "ci.yml": "pull_request",
            "evidence.yml": "pull_request",
            "reviewer-evidence.yml": "pull_request",
            "policy-shadow.yml": "pull_request",
            "scorecard.yml": "schedule",
            "upstream-watch.yml": "schedule",
            "v02-acceptance.yml": "workflow_dispatch",
            "container-smoke.yml": "pull_request",
            "coverage.yml": "push",
            "platform-smoke.yml": "pull_request",
            "release.yml": "push",
            "native-build.yml": "pull_request",
            "v02-acceptance.yml": "workflow_dispatch",
            "verdict.yml": "workflow_run",
        }
        self.assertEqual(set(expected), {p.name for p in WORKFLOWS.glob("*.yml")})
        for name, trigger in expected.items():
            with self.subTest(workflow=name):
                text = (WORKFLOWS / name).read_text(encoding="utf-8")
                self.assertIn(trigger + ":", text)

    def test_node_gate_declares_no_dependencies(self) -> None:
        package = json.loads((NODE_GATE / "package.json").read_text(encoding="utf-8"))
        for key in (
            "dependencies", "devDependencies", "optionalDependencies",
            "peerDependencies", "bundledDependencies",
        ):
            with self.subTest(key=key):
                self.assertNotIn(key, package)

    def test_node_gate_imports_only_builtins_and_relative_paths(self) -> None:
        offenders: list[str] = []
        for path in sorted(NODE_GATE.rglob("*.mjs")):
            text = path.read_text(encoding="utf-8")
            for spec in _IMPORT_SPEC.findall(text):
                if not (spec.startswith("node:") or spec.startswith(".")):
                    offenders.append("%s: %s" % (path.relative_to(REPO).as_posix(), spec))
        self.assertEqual(
            offenders, [],
            "third-party import in a package with no lockfile: %s" % offenders,
        )

    def test_node_gate_test_script_targets_exist(self) -> None:
        package = json.loads((NODE_GATE / "package.json").read_text(encoding="utf-8"))
        script = package["scripts"]["test"]
        targets = re.findall(r"[\w./-]+\.mjs", script)
        self.assertTrue(targets, "test script names no .mjs targets")
        for target in targets:
            with self.subTest(target=target):
                self.assertTrue((NODE_GATE / target).is_file(), "missing test target")

    def test_no_lockfile_in_the_zero_dependency_node_gate(self) -> None:
        for name in _LOCKFILES:
            with self.subTest(name=name):
                self.assertFalse(
                    (NODE_GATE / name).exists(),
                    "lockfiles are C0 + dependency_paths; this gate has zero deps",
                )


if __name__ == "__main__":
    unittest.main()
