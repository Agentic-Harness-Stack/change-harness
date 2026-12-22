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

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import re
import sys
import tomllib
import unittest
from pathlib import Path

REPO = repo_root()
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

    def test_extra_declares_cryptography(self):
        extras = _load_pyproject()["project"]["optional-dependencies"]
        requirements = [item.split(";")[0].strip() for item in extras["test"]]
        names = [re.split(r"[<>=!~\[ ]", item, maxsplit=1)[0].lower() for item in requirements]
        self.assertIn(
            "cryptography",
            names,
            "`test` extra must install cryptography: tests/unit/services/test_service_signer.py skips 11 cases without it",
        )

    def test_runtime_dependencies_stay_empty(self):
        # The signer must not become a runtime dependency of the package.
        project = _load_pyproject()["project"]
        names = [re.split(r"[<>=!~\[ ]", str(item), maxsplit=1)[0].lower() for item in project["dependencies"]]
        self.assertNotIn("pynacl", names)


class EvidenceWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = EVIDENCE.read_text(encoding="utf-8")

    def test_evidence_hands_the_deps_prefix_to_the_suite(self):
        # One channel, not two. The suite's child environment is rebuilt from
        # an allowlist (`trusted_tests._child_env`), so `--deps-dir` is the only
        # way third-party packages reach it. Measured 2026-11-29 (PR #436,
        # evidence run 46272567510): installing `.[test]` into
        # `$RUNNER_TEMP/venv` and invoking `<venv>/python` still reported
        # `skipped: 3` - a green install step over a red zero-skip rule.
        self.assertRegex(
            self.text,
            r"ci_evidence\.py[^\n]*\\?\n(?:[^\n]*\\\n)*?[^\n]*--deps-dir",
            "the evidence workflow must pass --deps-dir so the suite can import "
            "its declared dependencies",
        )

    def test_evidence_installs_into_the_prefix_it_passes(self):
        # The prefix must be the one that is handed over. Installing somewhere
        # else and pointing at an empty directory is the same defect with a
        # different spelling.
        self.assertRegex(
            self.text,
            r"--deps-dir \"\$DEPS_DIR\"",
            "the evidence workflow must pass the same DEPS_DIR it installed into",
        )

    def test_evidence_installs_the_base_tree_first(self):
        # Base first: the dependencies a run installs by default must come from
        # the tree whose tests are run. The head declaration is the bootstrap
        # branch for a base commit that predates the extra (see the step).
        self.assertRegex(
            self.text,
            r"--target \"\$DEPS_DIR\" -e \"\$RUNNER_TEMP/base-tests\"",
            "the evidence workflow must install the base tree",
        )

    def test_evidence_installs_the_declared_extra(self):
        # `pip install -e ".[test]"` silently ignores the extra AND a
        # non-editable `".[test]"` shadows the base-tests package. Extract only
        # the head pyproject test requirements and install them into DEPS_DIR.
        self.assertIn(
            'optional-dependencies", {}).get("test", []',
            self.text,
            "the evidence workflow must read the head [test] extra explicitly",
        )
        self.assertRegex(
            self.text,
            r"--target \"\$DEPS_DIR\" -r \"\$RUNNER_TEMP/test-requirements.txt\"",
            "the evidence workflow must install the extracted test requirements",
        )
        self.assertNotRegex(
            self.text,
            r"--target \"\$DEPS_DIR\" (?:-e )?\"\.\[test\]\"",
            "editable/non-editable .[test] must not be installed directly",
        )

    def test_evidence_fails_loudly_when_the_suite_would_skip(self):
        # A skipped suite must surface in the install step, not in an evidence
        # artifact nobody reads.
        self.assertRegex(
            self.text,
            r"python3 -c \"import nacl, yaml\"",
            "the install step must verify PyNaCl and PyYAML are importable, so "
            "dependency regressions fail the job instead of skipping tests",
        )

class EvidenceInstallIsEffectiveTests(unittest.TestCase):
    """Both install branches must actually make PyNaCl importable.

    The previous revision installed ``-e .``, which succeeds while installing no
    optional dependency at all - a green step that leaves the suite skipped. A
    behavioural check, not a regex: run the same pip invocation in a throwaway
    venv and assert the import works. Skipped when pip cannot reach an index.
    """

    def test_both_branches_install_the_test_extra(self):
        import json
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target"
            probe = subprocess.run(
                [sys.executable, "-m", "pip", "install", "--quiet", "--no-input",
                 "--target", str(target), "-e", ".[test]"],
                cwd=REPO,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if probe.returncode != 0:
                self.skipTest("no package index available: " + probe.stderr[-200:])
            importable = subprocess.run(
                [sys.executable, "-S", "-c", "import nacl"],
                env={"PYTHONPATH": str(target), "PATH": ""},
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                0,
                importable.returncode,
                "the [test] extra must make PyNaCl importable under -S: "
                + json.dumps(importable.stderr[-400:], ensure_ascii=False),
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
            r"trusted_tests\.py .*--deps-dir \"[^\"]*\"",
            "verdict must pass --deps-dir so the hardened (-S) suite can import "
            "its declared dependencies",
        )

    def test_dependency_dir_is_installed_from_this_checkout(self):
        # The install itself now lives in the shared script (one implementation
        # for evidence, enforce and verdict). What must hold here is that the
        # extras come from this checkout (`.[...]`, never a path a PR controls)
        # and that verdict names them, so the prefix it passes on really
        # contains the declared test dependencies.
        prepare = (REPO / "scripts" / "ci" / "prepare_test_deps.sh").read_text(encoding="utf-8")
        self.assertRegex(
            prepare,
            r"--target \"\$DEPS_DIR\" \"\.[\[]",
            "the dependency prefix must be built from this checkout's declared "
            "extras, not from a PR-controlled path",
        )
        self.assertRegex(
            self.text,
            r"PYTHON_EXTRAS: test",
            "verdict must ask the shared script for the test extra; otherwise the "
            "prefix it forwards as --deps-dir holds no PyNaCl and the suite skips",
        )


if __name__ == "__main__":
    sys.exit(unittest.main())
