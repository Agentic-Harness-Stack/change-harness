"""Guard the tooling baseline against silent regression (issue #320).

`make lint` / `make type` used to be compileall in disguise. These tests keep
the real tool wiring and the pinned rule set honest, and - when the tools can be
found - assert that the enforced scope is actually clean for both ruff and mypy.

Where a tool is *found* matters. CI installs the test extras into an isolated
directory and names it in ``CH_DEPS_PATH_EXTRA`` precisely so PR-controlled
code does not get a wider ``PATH``. A guard that looked only at ``PATH`` would
therefore skip on every runner, and the verdict's zero-skip rule turned that
skip into "the whole repository can never be admitted" - including a PR fixing
this very file. So the guard asks one question - can I find ruff at all? - and
searches ``PATH`` first, then the explicitly named dependency directories.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import configparser
import os
import shutil
import subprocess
import tomllib
import unittest
from pathlib import Path

REPO = repo_root()

RUFF = "ruff"
MYPY = "mypy"


def resolve_tool(name: str) -> str | None:
    """Find an executable the way the trusted-test child is told to.

    ``PATH`` is the developer answer. The runner answer is that the tool lives in
    the dependency directory named by ``CH_DEPS_PATH_EXTRA`` and is never on
    ``PATH``; returning its absolute path keeps ``PATH`` narrow while still
    letting the test run the real binary.
    """

    found = shutil.which(name)
    if found:
        return found
    extra = os.environ.get("CH_DEPS_PATH_EXTRA", "")
    # Same extension rules shutil.which uses: on Windows a bare name may match
    # a recorded PATHEXT entry, and the extras must not be more forgiving than
    # PATH is.
    suffixes = [""]
    if os.name == "nt":
        pathext = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD")
        suffixes = [""] + [ext.strip() for ext in pathext.split(os.pathsep) if ext.strip()]
        if Path(name).suffix:
            suffixes = [""]
    for raw in extra.split(os.pathsep):
        if not raw:
            continue
        for suffix in suffixes:
            candidate = Path(raw) / (name + suffix)
            if candidate.is_file():
                return str(candidate)
    return None


class ToolingBaselineTests(unittest.TestCase):
    def test_ruff_config_pins_an_explicit_rule_set(self) -> None:
        data = tomllib.loads((REPO / "ruff.toml").read_text(encoding="utf-8"))
        self.assertEqual(data["target-version"], "py312")
        # An explicit select is the whole point: an implicit default drifts
        # between ruff releases, so this must never be removed.
        self.assertEqual(data["lint"]["select"], ["E4", "E7", "E9", "F"])

    def test_mypy_config_targets_312_and_src(self) -> None:
        parser = configparser.ConfigParser()
        self.assertTrue(parser.read(REPO / "mypy.ini"), "mypy.ini must be readable")
        self.assertEqual(parser["mypy"]["python_version"], "3.12")
        self.assertIn("src/change_harness", parser["mypy"]["files"])

    def test_pre_commit_config_is_present_and_uses_local_hooks(self) -> None:
        text = (REPO / ".pre-commit-config.yaml").read_text(encoding="utf-8")
        self.assertIn("repo: local", text)
        self.assertIn("ruff check", text)
        self.assertIn("language: system", text)

    def test_make_lint_and_type_call_real_tools(self) -> None:
        makefile = (REPO / "Makefile").read_text(encoding="utf-8")
        self.assertIn("$(RUFF) check", makefile, "lint must invoke ruff")
        self.assertIn("ruff.toml", makefile)
        self.assertIn("$(MYPY)", makefile, "type must invoke mypy")
        self.assertIn("mypy.ini", makefile)

        # The regression this file exists to prevent: lint/type quietly
        # degrading back into compileall. Assert on the target bodies, not on
        # the whole file (compileall is legitimately still used by `check`).
        lint_block = makefile.split("lint:", 1)[1].split("\n\n", 1)[0]
        type_block = makefile.split("type:", 1)[1].split("\n\n", 1)[0]
        self.assertNotIn("compileall", lint_block)
        self.assertNotIn("compileall", type_block)
        self.assertIn("check:", makefile)
        self.assertIn("compileall", makefile)

    @unittest.skipUnless(resolve_tool(RUFF), "ruff is not installed")
    def test_enforced_scope_is_lint_clean(self) -> None:
        ruff = resolve_tool(RUFF)
        assert ruff is not None  # the guard above already proved this
        completed = subprocess.run(
            [ruff, "check", "--config", "ruff.toml", "src/change_harness"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            completed.returncode, 0, completed.stdout + completed.stderr
        )

    @unittest.skipUnless(resolve_tool(MYPY), "mypy is not installed")
    def test_enforced_scope_is_type_clean(self) -> None:
        """CI must actually run mypy, not just assert its config exists.

        #586 shipped four type errors with CI green because only ruff had a
        # real execution guard; mypy had a config-only test. mypy is now in the
        # ``[test]`` extras, so the trusted-test deps directory carries it and
        # this guard runs on the zero-skip verdict path as well.
        """
        mypy = resolve_tool(MYPY)
        assert mypy is not None  # the guard above already proved this
        completed = subprocess.run(
            [mypy, "--config-file", "mypy.ini"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            completed.returncode, 0, completed.stdout + completed.stderr
        )


if __name__ == "__main__":
    unittest.main()
