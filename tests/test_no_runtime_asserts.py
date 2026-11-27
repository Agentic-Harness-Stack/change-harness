"""Guard the fail-closed invariant against ``python -O`` (issue #321 follow-up).

``src/change_harness`` used to carry 13 ``assert`` statements that narrowed
``_text()`` results and other internal invariants. ``python -O`` strips every
``assert``, so a broken invariant would silently become a ``None`` value in a
configuration parser / verifier instead of an error. Those checks are now
ordinary runtime branches raising the module's own error type.

A later phase (#354) reintroduced three ``assert isinstance(...)`` calls in
``admission.py`` purely to narrow types for mypy. Those are not runtime guards:
each is preceded by an explicit ``if not <same test>: failures.append(...)``
plus an early ``if failures: return``, so stripping them with ``-O`` cannot
open a fail-open path. They are therefore declared as an auditable,
shrink-only exception set below, and a contract test locks that coupling.
Any *new* assert outside the declared set still fails the ratchet.

These tests are CLI/subprocess driven and stdlib-only: no sys.path bootstrap,
no importlib loader stubs, no test-to-test imports.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src" / "change_harness"

# Declared, auditable exceptions: type-narrowing asserts, NOT runtime guards.
# Keyed by (relative path, unparsed test expression) so the declaration is
# stable across line-number shifts. This is shrink-only technical debt:
# replacing them with ``typing.cast`` removes entries (fine), while adding any
# new assert outside this set fails the ratchet. An entry whose assert has
# disappeared is not an error - it just means that debt was paid off.
DECLARED_NARROWING_ASSERTS: frozenset[tuple[str, str]] = frozenset({
    ("src/change_harness/admission.py", "isinstance(quorum_policy, QuorumPolicy)"),
    ("src/change_harness/admission.py", "isinstance(registry, SeatRegistry)"),
    ("src/change_harness/admission.py", "callable(signature_verifier)"),
})


def run_python(script: str, *, optimize: bool = True) -> subprocess.CompletedProcess[str]:
    command = [sys.executable]
    if optimize:
        command.append("-O")
    command += ["-c", script]
    env = dict(os.environ, PYTHONPATH=str(REPO / "src"))
    return subprocess.run(
        command, cwd=REPO, env=env, capture_output=True, text=True, check=False,
    )


def src_asserts() -> list[tuple[str, int, str]]:
    found: list[tuple[str, int, str]] = []
    for path in sorted(SRC.rglob("*.py")):
        # utf-8-sig tolerates src/change_harness/test_manifest.py, the one
        # declared BOM exception in the encoding baseline.
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                found.append((
                    path.relative_to(REPO).as_posix(),
                    node.lineno,
                    ast.unparse(node.test),
                ))
    return found


class NoRuntimeAssertsTests(unittest.TestCase):
    def test_src_has_no_undeclared_assert_statements(self) -> None:
        # Zero tolerance for any new assert: the only allowed ones are the
        # declared type-narrowing asserts, proven harmless by the test below.
        undeclared = [
            (path, line, expr)
            for path, line, expr in src_asserts()
            if (path, expr) not in DECLARED_NARROWING_ASSERTS
        ]
        self.assertEqual(
            undeclared, [],
            "src/ must not rely on assert: python -O removes it",
        )

    def test_declared_narrowing_asserts_have_explicit_prechecks(self) -> None:
        """A declared assert may never be the only guard against bad input.

        For every declared assert still present, the module must also contain
        an explicit ``if not <same test>:`` precheck and an early
        ``if failures: return``. That coupling is what makes ``python -O``
        harmless; if someone deletes a precheck, -O would open a fail-open
        path and this test fails.
        """
        by_file: dict[str, list[str]] = {}
        for path, _, expr in src_asserts():
            if (path, expr) in DECLARED_NARROWING_ASSERTS:
                by_file.setdefault(path, []).append(expr)
        for path, exprs in by_file.items():
            text = (REPO / path).read_text(encoding="utf-8-sig")
            for expr in exprs:
                with self.subTest(path=path, expr=expr):
                    self.assertIn("if not %s:" % expr, text)
                    self.assertIn("assert %s" % expr, text)
            self.assertIn("if failures:", text)
            self.assertIn("return None, failures", text)

    def test_narrowing_asserts_are_not_the_guard_under_O(self) -> None:
        # Behavioural proof that -O (which strips the declared asserts) still
        # rejects bad inputs: _run_quorum's explicit prechecks fire before the
        # asserts are ever reached, so the fail-closed path does not depend
        # on them.
        completed = run_python(
            "from types import SimpleNamespace\n"
            "from change_harness import admission as a\n"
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
            "from change_harness import consumer_config as c\n"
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
            "from change_harness import consumer_config as c\n"
            "print('VALUE:' + c._require_text('  ok  ', 'probe'))\n"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("VALUE:  ok  ", completed.stdout)

    def test_enum_path_raises_instead_of_returning_none_under_O(self) -> None:
        # Simulate the invariant breaking: _text() unexpectedly yields None.
        completed = run_python(
            "from unittest import mock\n"
            "from change_harness import consumer_config as c\n"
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
            name: (SRC / name).read_text(encoding="utf-8")
            for name in ("consumer_config.py", "github_settings.py", "audit.py")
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
