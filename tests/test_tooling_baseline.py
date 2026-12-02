"""Guard the tooling baseline against silent regression (issue #320).

`make lint` / `make type` used to be compileall in disguise. These tests keep
the real tool wiring and the pinned rule set honest, and - when ruff happens to
be installed - assert that the enforced scope is actually clean.
"""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def resolve_tool(name: str) -> str | None:
    """Absolute path to an executable, without widening ``PATH``.

    The trusted-test runner deliberately does not put the deps directory on
    ``PATH`` so PR-controlled code cannot inherit arbitrary directories. It
    names that one directory in ``CH_DEPS_BIN`` instead. A guard that only asks
    ``shutil.which`` therefore reports "not installed" for a tool the runner
    *did* install, and the test silently skips in exactly the environment the
    rule exists to police.

    Lookup order: ``PATH`` first (an ordinary developer machine), then the
    single directory the runner named. Nothing else is searched.
    """

    found = shutil.which(name)
    if found:
        return found
    deps_bin = os.environ.get("CH_DEPS_BIN")
    if not deps_bin:
        return None
    deps = Path(deps_bin)
    # Windows console scripts land as .exe, and a small shim may be .cmd/.bat;
    # honour the same extensions PATH lookup would.
    extensions = ("", ".exe", ".cmd", ".bat") if os.name == "nt" else ("",)
    for extension in extensions:
        candidate = deps / f"{name}{extension}"
        if candidate.is_file():
            return str(candidate)
    return None


def _ruff_if_available() -> str | None:
    """Resolve once at import time so the decorator and the body agree."""

    return resolve_tool("ruff")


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

    @unittest.skipUnless(_ruff_if_available(), "ruff is not installed")
    def test_enforced_scope_is_lint_clean(self) -> None:
        ruff = _ruff_if_available() or "ruff"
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


if __name__ == "__main__":
    unittest.main()
