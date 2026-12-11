"""``ch onboard`` and ``ch root policy`` must agree on where the repo root is.

The bug these tests pin: both commands used ``Path.cwd()`` as the root, so a
module that lives in ``repo/scripts/`` saw itself as the repository. The
observable consequence is a policy whose tiers come from the module's
directory listing — ``deploy/**`` and ``docs/**`` vanish and deploy changes
fall to ``default_risk``.

The tests are written at the contract level:

* a draft taken from a nested module equals the draft taken at the repo root,
  field for field;
* from a directory with no repository marker both commands exit non-zero and
  name what is missing;
* ``--root`` is accepted by both; a typed path is an instruction, so it needs
  no marker (the marker rule guards the implicit search only).

``test_mutation_*``-style assertions are deliberately concrete (exact dict
equality, exact exit codes): if ``resolve_root`` is changed to return its
starting directory, the nested-equals-root test goes red.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import shutil

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from change_harness import cli  # noqa: E402
from change_harness import repo_root  # noqa: E402
from change_harness.custody import root_policy  # noqa: E402


def make_module_repo(root: Path) -> Path:
    """A repo whose real content lives beside/inside a ``scripts/`` module."""
    for relative in ("deploy/k8s", "scripts/tools", "docs", "src/app", "tests"):
        (root / relative).mkdir(parents=True, exist_ok=True)
    (root / "scripts" / "tools" / "x.py").write_text("print(1)\n", encoding="utf-8")
    (root / "docs" / "a.md").write_text("# a\n", encoding="utf-8")
    (root / "deploy" / "k8s" / "d.yaml").write_text("a: 1\n", encoding="utf-8")
    if shutil.which("git") is None:
        raise unittest.SkipTest("git is required to build a repository fixture")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def run_cli(argv: list[str], cwd: Path) -> tuple[int, str, str]:
    """Call cli.main with the process cwd set to ``cwd``, capturing streams."""
    previous = Path.cwd()
    import os

    out, err = io.StringIO(), io.StringIO()
    os.chdir(cwd)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
    finally:
        os.chdir(previous)
    return code, out.getvalue(), err.getvalue()


class ResolveRootUnitTests(unittest.TestCase):
    def test_walks_up_to_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_module_repo(Path(tmp))
            nested = repo / "scripts" / "tools"
            self.assertEqual(repo_root.resolve_root(nested), repo.resolve())

    def test_explicit_root_wins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_module_repo(Path(tmp))
            elsewhere = repo / "scripts"
            self.assertEqual(
                repo_root.resolve_root(elsewhere, explicit=repo), repo.resolve()
            )

    def test_explicit_root_without_marker_is_honoured(self) -> None:
        """A typed ``--root`` is an instruction; the marker rule is for ``cd``.

        The implicit search refuses a directory tree with no marker precisely so
        that a stray ``cd`` cannot become the repository. An explicit path is the
        user naming the repository, so it is taken as given -- otherwise a tree
        that is not a checkout yet, or a test fixture, could not be drafted at
        all.
        """
        with tempfile.TemporaryDirectory() as tmp:
            bare = Path(tmp) / "bare"
            bare.mkdir()
            self.assertEqual(repo_root.resolve_root(None, explicit=bare), bare.resolve())

    def test_explicit_root_that_is_not_a_directory_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope"
            with self.assertRaises(repo_root.RepoRootError):
                repo_root.resolve_root(None, explicit=missing)

    def test_no_marker_anywhere_is_refused_not_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(repo_root.RepoRootError) as caught:
                repo_root.resolve_root(Path(tmp))
            self.assertIn("no repository root found", str(caught.exception))


class DraftParityTests(unittest.TestCase):
    """The acceptance criterion from the issue, at the draft level."""

    def test_nested_draft_equals_root_draft(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_module_repo(Path(tmp))
            at_root = root_policy.draft_policy(repo).document
            at_nested = root_policy.draft_policy(
                repo_root.resolve_root(repo / "scripts")
            ).document
            self.assertEqual(at_root, at_nested)
            # And the parity is not vacuous: the root draft carries deploy.
            self.assertIn("deploy/**", at_root["r3"])
            self.assertIn("docs/**", at_root["r0"])


class RootPolicyCliTests(unittest.TestCase):
    def test_draft_from_nested_equals_draft_from_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_module_repo(Path(tmp))
            nested_code, nested_out, _ = run_cli(
                ["root", "policy", "--json"], repo / "scripts"
            )
            root_code, root_out, _ = run_cli(["root", "policy", "--json"], repo)
            self.assertEqual(nested_code, 0)
            self.assertEqual(root_code, 0)
            nested = json.loads(nested_out)
            at_root = json.loads(root_out)
            # Both name the repository, not the module.
            self.assertEqual(nested["root"], str(repo.resolve()))
            self.assertEqual(at_root["root"], str(repo.resolve()))
            self.assertEqual(nested["policy"], at_root["policy"])
            self.assertIn("deploy/**", nested["policy"]["r3"])

    def test_human_output_states_the_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_module_repo(Path(tmp))
            code, out, _ = run_cli(["root", "policy"], repo / "scripts")
            self.assertEqual(code, 0)
            self.assertTrue(out.startswith(f"# root: {repo.resolve()}"), out[:120])

    def test_marker_free_directory_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bare = Path(tmp) / "bare" / "sub"
            bare.mkdir(parents=True)
            code, _out, err = run_cli(["root", "policy"], bare)
            self.assertNotEqual(code, 0)
            self.assertIn("no repository root found", err)
            self.assertIn("change-harness.yaml", err)


class OnboardRootTests(unittest.TestCase):
    def test_onboard_refuses_marker_free_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bare = Path(tmp) / "bare" / "sub"
            bare.mkdir(parents=True)
            code, _out, err = run_cli(["onboard", "--repo", "o/r"], bare)
            self.assertNotEqual(code, 0)
            self.assertIn("no repository root found", err)

    def test_onboard_accepts_root_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_module_repo(Path(tmp))
            subprocess.run(
                ["git", "remote", "add", "origin", "https://github.com/acme/x.git"],
                cwd=repo,
                check=True,
            )
            # Run from a marker-free dir but point --root at the repo: the
            # flag must be accepted (the old parser said "unrecognized").
            elsewhere = Path(tmp) / "away"
            elsewhere.mkdir()
            code, out, err = run_cli(
                [
                    "onboard",
                    "--root",
                    str(repo),
                    "--repo",
                    "acme/x",
                    "--json",
                ],
                elsewhere,
            )
            self.assertEqual(code, 0, err)
            document = json.loads(out)
            self.assertEqual(document["root"], str(repo.resolve()))

    def test_root_plus_a_directory_repo_is_refused_as_a_path(self) -> None:
        # --root already names the tree, so --repo can only be a repository
        # name. A directory there must be refused as a path, the same way the
        # standalone --repo <dir> form is described -- not as a bad owner/name.
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_module_repo(Path(tmp))
            elsewhere = Path(tmp) / "away"
            elsewhere.mkdir()
            other = Path(tmp) / "otherdir"
            other.mkdir()
            code, _out, err = run_cli(
                ["onboard", "--root", str(repo), "--repo", str(other)],
                elsewhere,
            )
            self.assertEqual(code, 2, err)
            self.assertIn("is a directory", err)
            self.assertNotIn("repository must be owner/name", err)

    def test_root_plus_a_missing_path_repo_is_refused_as_a_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_module_repo(Path(tmp))
            elsewhere = Path(tmp) / "away"
            elsewhere.mkdir()
            code, _out, err = run_cli(
                ["onboard", "--root", str(repo), "--repo", "./no/such"],
                elsewhere,
            )
            self.assertEqual(code, 2, err)
            self.assertIn("does not exist", err)

    def test_root_plus_a_bare_word_repo_still_fails_the_slug_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_module_repo(Path(tmp))
            elsewhere = Path(tmp) / "away"
            elsewhere.mkdir()
            code, _out, err = run_cli(
                ["onboard", "--root", str(repo), "--repo", "not-a-slug"],
                elsewhere,
            )
            self.assertEqual(code, 2, err)
            self.assertIn("repository must be owner/name", err)

    def test_missing_root_flag_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            elsewhere = Path(tmp) / "away"
            elsewhere.mkdir()
            code, _out, err = run_cli(
                ["onboard", "--root", str(Path(tmp) / "nope")], elsewhere
            )
            self.assertEqual(code, 2, err)
            self.assertIn("--root", err)

    def test_root_flag_naming_a_file_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            elsewhere = Path(tmp) / "away"
            elsewhere.mkdir()
            regular = Path(tmp) / "a-file.txt"
            regular.write_text("x\n", encoding="utf-8")
            code, _out, err = run_cli(["onboard", "--root", str(regular)], elsewhere)
            self.assertEqual(code, 2, err)
            self.assertIn("not a directory", err)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
