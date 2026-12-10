"""Guard the fail-closed invariant against ``python -O`` (issue #321 follow-up).

``src/change_harness`` used to carry 13 ``assert`` statements that narrowed
``_text()`` results and other internal invariants. ``python -O`` strips every
``assert``, so a broken invariant would silently become a ``None`` value in a
configuration parser / verifier instead of an error. Those checks are now
ordinary runtime branches raising the module's own error type.

#354 briefly reintroduced three type-narrowing asserts in ``admission.py``;
#361 removed them at the source (explicit re-checks), so ``src/`` is back to
zero asserts and this module is a plain zero-tolerance ratchet again. The
behavioural test below still proves that ``python -O`` cannot open a
fail-open path in the quorum prechecks, which also guards the later
``typing.cast`` refinement.

These tests are CLI/subprocess driven and stdlib-only: no sys.path bootstrap,
no importlib loader stubs, no test-to-test imports.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = repo_root()
SRC = REPO / "src" / "change_harness"


def run_python(script: str, *, optimize: bool = True) -> subprocess.CompletedProcess[str]:
    command = [sys.executable]
    if optimize:
        command.append("-O")
    command += ["-c", script]
    env = dict(os.environ, PYTHONPATH=str(REPO / "src"))
    return subprocess.run(
        command, cwd=REPO, env=env, capture_output=True, text=True, check=False,
    )


def src_asserts() -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    for path in sorted(SRC.rglob("*.py")):
        # utf-8-sig tolerates src/change_harness/evidence/test_manifest.py, the
        # one declared BOM exception in the encoding baseline.
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                found.append((path.relative_to(REPO).as_posix(), node.lineno))
    return found


class NoRuntimeAssertsTests(unittest.TestCase):
    def test_src_has_no_assert_statements(self) -> None:
        # Zero tolerance: any `assert` in src/ fails here. #361 removed the
        # three type-narrowing asserts at the source, so no exceptions remain.
        self.assertEqual(
            src_asserts(), [],
            "src/ must not rely on assert: python -O removes it",
        )

    def test_quorum_prechecks_stay_fail_closed_under_O(self) -> None:
        # Behavioural proof that -O still rejects bad inputs: _run_quorum's
        # explicit prechecks fire before any type narrowing, so the
        # fail-closed path never depends on an assert (or on a cast). This
        # also guards the later typing.cast refinement of the same function.
        completed = run_python(
            "from types import SimpleNamespace\n"
            "from change_harness.verification import admission as a\n"
            "req = SimpleNamespace(risk='R1')\n"
            "res, failures = a._run_quorum(\n"
            "    req, None, (), None, None, None, '2026-01-01')\n"
            "guarded = (res is None and len(failures) >= 3\n"
            "           and 'quorum policy is required' in failures)\n"
            "print('GUARDED:' + str(guarded))\n"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("GUARDED:True", completed.stdout)

    def test_python_O_really_strips_asserts(self) -> None:
        # Evidence that the threat is real, not theoretical.
        completed = run_python("assert False\nprint('SURVIVED')")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("SURVIVED", completed.stdout)

    def test_require_text_fails_closed_under_O(self) -> None:
        completed = run_python(
            "from change_harness.hosts import consumer_config as c\n"
            "try:\n"
            "    c._require_text(None, 'probe')\n"
            "except c.ConsumerConfigError as exc:\n"
            "    print('RAISED:' + str(exc))\n"
            "else:\n"
            "    print('SILENT')\n"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("RAISED:probe is required", completed.stdout)
        self.assertNotIn("SILENT", completed.stdout)

    def test_require_text_returns_the_value_under_O(self) -> None:
        completed = run_python(
            "from change_harness.hosts import consumer_config as c\n"
            "print('VALUE:' + c._require_text('  ok  ', 'probe'))\n"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("VALUE:  ok  ", completed.stdout)

    def test_enum_path_raises_instead_of_returning_none_under_O(self) -> None:
        # Simulate the invariant breaking: _text() unexpectedly yields None.
        completed = run_python(
            "from unittest import mock\n"
            "from change_harness.hosts import consumer_config as c\n"
            "with mock.patch.object(c, '_text', return_value=None):\n"
            "    try:\n"
            "        c._enum(123, 'mode', ['a'], 'a')\n"
            "    except c.ConsumerConfigError as exc:\n"
            "        print('RAISED:' + str(exc))\n"
            "    else:\n"
            "        print('SILENT')\n"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("RAISED:mode is required", completed.stdout)
        self.assertNotIn("SILENT", completed.stdout)

    def test_load_config_rejects_missing_repository_explicitly(self) -> None:
        completed = run_python(
            "from types import SimpleNamespace\n"
            "from unittest import mock\n"
            "from change_harness import github_settings as g\n"
            "stub = SimpleNamespace(repository=None)\n"
            "with mock.patch.object(g.consumer_config, 'load_config', return_value=stub):\n"
            "    try:\n"
            "        g.load_config('ignored')\n"
            "    except g.ConfigError as exc:\n"
            "        print('RAISED:' + str(exc))\n"
            "    else:\n"
            "        print('SILENT')\n"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("RAISED:repository is required", completed.stdout)
        self.assertNotIn("SILENT", completed.stdout)

    def test_every_replaced_invariant_has_an_explicit_guard(self) -> None:
        # Structural ratchet for the four guards that are not reachable through
        # a simple public call: their messages must stay specific, not generic.
        texts = {
            name: path.read_text(encoding="utf-8")
            for name, path in {
                "consumer_config.py": SRC / "hosts" / "consumer_config.py",
                "github_settings.py": SRC / "hosts" / "github_settings.py",
                "audit.py": SRC / "cli" / "audit.py",
            }.items()
        }
        expected = {
            "consumer_config.py": ["raise ConsumerConfigError(f\"{name} is required\")"],
            "github_settings.py": [
                "raise ConfigError(\"repository is required\")",
                "cannot apply action without method/url",
                "managed ruleset id is required to update a ruleset",
            ],
            "audit.py": ["risk ceiling check requires a loaded policy"],
        }
        for name, needles in expected.items():
            for needle in needles:
                with self.subTest(file=name, guard=needle):
                    self.assertIn(needle, texts[name])

    def test_edited_modules_import_cleanly_under_O(self) -> None:
        completed = run_python(
            "import change_harness.consumer_config, "
            "change_harness.github_settings, change_harness.audit\n"
            "print('IMPORTED')\n"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("IMPORTED", completed.stdout)


if __name__ == "__main__":
    unittest.main()
