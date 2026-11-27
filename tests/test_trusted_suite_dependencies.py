"""The trusted suite must declare the dependencies it actually needs.

Background (2026-11-27): every `change-harness/verdict` run on `main` failed
with `trusted tests skipped cases: test_gh_aw_attest.*` (26 cases) while the
evidence bundle reported `failed: 0`. The suite was not broken; it was
unevaluable. `tests/test_gh_aw_attest.py` imports PyNaCl behind
``skipUnless(HAVE_NACL)``, and neither the `test` extra nor the evidence
workflow installed it, so a clean runner silently downgraded 26 tests to
skips. The gate reads a skipped suite as skipped, correctly - the defect was
in the environment the gate was handed.

These tests pin the two halves of the fix:

* `test_extra_declares_nacl` - the `test` extra names PyNaCl, so
  ``pip install -e ".[test]"`` yields the same test set a developer runs.
* `test_evidence_runs_the_base_tree_interpreter` - the evidence workflow runs
  the suite with its own interpreter (whose environment it installed), instead
  of an arbitrary `python3` that may lack the extra.

They are deliberately static: they read the declared configuration, not a live
run. A live run is pinned by the existing zero-skip ratchet in
`tests/test_trusted_tests.py` and by CI itself.
"""

from __future__ import annotations

import re
import sys
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PYPROJECT = REPO / "pyproject.toml"
EVIDENCE = REPO / ".github" / "workflows" / "evidence.yml"
VERDICT = REPO / ".github" / "workflows" / "verdict.yml"


def _load_pyproject() -> dict:
    with PYPROJECT.open("rb") as handle:
        return tomllib.load(handle)


class TestExtraTests(unittest.TestCase):
    def test_extra_declares_nacl(self):
        extras = _load_pyproject()["project"]["optional-dependencies"]
        self.assertIn("test", extras, "pyproject must declare a `test` extra")
        requirements = [item.split(";")[0].strip() for item in extras["test"]]
        names = [re.split(r"[<>=!~\[ ]", item, maxsplit=1)[0].lower() for item in requirements]
        self.assertIn(
            "pynacl",
            names,
            "`test` extra must install PyNaCl: tests/test_gh_aw_attest.py skips 26 "
            "cases without it, and a skipped suite is treated as unevaluable",
        )

    def test_runtime_dependencies_stay_empty(self):
        # The signer must not become a runtime dependency of the package.
        project = _load_pyproject()["project"]
        names = [re.split(r"[<>=!~\[ ]", str(item), maxsplit=1)[0].lower() for item in project["dependencies"]]
        self.assertNotIn("pynacl", names)


class EvidenceWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = EVIDENCE.read_text(encoding="utf-8")

    def test_evidence_runs_the_base_tree_interpreter(self):
        self.assertRegex(
            self.text,
            r"--test-command \"\$RUNNER_TEMP/venv/bin/python",
            "the evidence suite must run with the interpreter whose environment "
            "was installed from the base tree's declared extras",
        )

    def test_evidence_installs_the_base_tree_first(self):
        # Base first: the dependencies a run installs by default must come from
        # the tree whose tests are run. The head declaration is only the fallback
        # for a base that predates the extra (see the step comment).
        self.assertRegex(
            self.text,
            r"pip\" install .*-e \"\$RUNNER_TEMP/base-tests\"",
            "the evidence workflow must install the base tree first (never the PR "
            "head only) so PR-supplied test files cannot choose the dependencies",
        )

    def test_evidence_falls_back_to_this_runs_own_declaration(self):
        # A run executes the workflow file it carries, so the base commit may
        # still declare `test = []`; without the fallback the fix can never
        # bootstrap itself onto an older base.
        self.assertRegex(
            self.text,
            r"-e \"\$RUNNER_TEMP/base-tests\" \\\s*\n\s*\|\| .*pip\" install .*-e \.",
            "the evidence workflow must fall back to this run's own declaration "
            "when the base tree does not provide the extra",
        )


class VerdictWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = VERDICT.read_text(encoding="utf-8")

    def test_trusted_suite_gets_an_explicit_dependency_dir(self):
        # The suite runs with ``-S``; without --deps-dir, third-party packages
        # are unreachable and the zero-skip rule is unsatisfiable on a clean
        # runner.
        self.assertRegex(
            self.text,
            r"trusted_tests\.py .*--deps-dir \"\$DEPS\"",
            "verdict must pass --deps-dir so the hardened (-S) suite can import "
            "its declared dependencies",
        )

    def test_dependency_dir_is_installed_from_this_checkout(self):
        self.assertRegex(
            self.text,
            r"pip install .*--target \"\$DEPS\" \"\.\[test\]\"",
            "the dependency prefix must be built from this checkout's declared "
            "test extra, not from a PR-controlled path",
        )


if __name__ == "__main__":
    sys.exit(unittest.main())
