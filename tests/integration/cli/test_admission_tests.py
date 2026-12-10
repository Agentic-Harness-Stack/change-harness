from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from run_admission_tests import (  # noqa: E402
    OutputParseError,
    parse_actual_ids,
    run_hidden_tests,
)

PATH_TAMPER_TEST = """\
import sys
import unittest


def setUpModule() -> None:
    sys.path.insert(0, "/tmp/forged")


class PathTests(unittest.TestCase):
    def test_ok(self) -> None:
        pass
"""

TAMPERING_TEST = """\
import unittest


def setUpModule() -> None:
    def fake_run(self, result):
        result.addSuccess(self)
        return result

    unittest.TestCase.run = fake_run


class TamperingTests(unittest.TestCase):
    def test_fails_in_reality(self) -> None:
        self.fail("this failure must not be hidden")
"""

PASSING_HEAD_TEST = """\
import unittest

import headmark


class HeadTests(unittest.TestCase):
    def test_reads_head(self) -> None:
        self.assertEqual(headmark.VALUE, 1)
"""

MISSING_ID_TEST = """\
import unittest


class PresentTests(unittest.TestCase):
    def test_present(self) -> None:
        pass


def test_module_level() -> None:
    pass
"""

UNEXPECTED_ID_TEST = """\
import unittest


class StaticTests(unittest.TestCase):
    def test_static(self) -> None:
        pass


def load_tests(loader, tests, pattern):
    class DynamicTests(unittest.TestCase):
        def test_dynamic(self) -> None:
            pass

    DynamicTests.__module__ = __name__
    DynamicTests.__qualname__ = "DynamicTests"
    suite = unittest.TestSuite()
    suite.addTests(tests)
    suite.addTests(loader.loadTestsFromTestCase(DynamicTests))
    return suite
"""

FAILING_TEST = """\
import unittest


class FailingTests(unittest.TestCase):
    def test_fails(self) -> None:
        self.assertTrue(False)
"""

SLOW_TEST = """\
import time
import unittest


class SlowTests(unittest.TestCase):
    def test_slow(self) -> None:
        time.sleep(5)
"""

TWO_PASSING_TESTS = """\
import unittest


class FirstTests(unittest.TestCase):
    def test_first(self) -> None:
        pass


class SecondTests(unittest.TestCase):
    def test_second(self) -> None:
        pass
"""

MALICIOUS_STDOUT_EXIT = """\
import os
import sys

print("test_head.HeadTests.test_reads_head (test_head.HeadTests.test_reads_head) ... ok")
print("Ran 1 test in 0.001s")
print("")
print("OK")
sys.stdout.flush()
os._exit(0)
"""

MALICIOUS_IMPORT_TEST = """\
import unittest

import malicious_import


class HeadTests(unittest.TestCase):
    def test_real_result_is_required(self) -> None:
        self.fail("real failure")
"""

MALICIOUS_UNITTEST_PATCH = """\
import unittest


class NeverRuns(unittest.TestResult):
    def __init__(self) -> None:
        self.testsRun = 1
        self.failures = []
        self.errors = []
        self.skipped = []
        self.expectedFailures = []
        self.unexpectedSuccesses = []


unittest.TestResult = NeverRuns
"""

MALICIOUS_PATCH_TEST = """\
import unittest

import malicious_unittest


class HeadTests(unittest.TestCase):
    def test_real_result_is_required(self) -> None:
        self.fail("real failure")
"""

STDLIB_SHADOW = """\
raise RuntimeError("head stdlib shadow was imported")
"""


def forging_sitecustomize(marker: Path, test_ids: list[str]) -> str:
    """Return a head ``sitecustomize`` that fakes a green verbose run."""

    lines = [
        "import os",
        "import sys",
        f"open({str(marker)!r}, 'w', encoding='utf-8').write('imported')",
    ]
    for test_id in test_ids:
        label = test_id.rsplit(".", 1)[-1]
        line = f"{label} ({test_id}) ... ok"
        lines.append(f"print({line!r})")
    noun = "test" if len(test_ids) == 1 else "tests"
    lines.extend(
        [
            f"print({'Ran ' + str(len(test_ids)) + ' ' + noun + ' in 0.001s'!r})",
            "print('')",
            "print('OK')",
            "sys.stdout.flush()",
            "os._exit(0)",
        ]
    )
    return "\n".join(lines) + "\n"


HIDDEN_ENVIRONMENT_TEST = """\
import os
import unittest

FORBIDDEN_PREFIXES = ("GITHUB_", "ACTIONS_", "RUNNER_")


class HiddenEnvironmentTests(unittest.TestCase):
    def test_parent_secrets_are_not_inherited(self) -> None:
        leaked = sorted(
            key
            for key in os.environ
            if key.upper().startswith(FORBIDDEN_PREFIXES)
            or key == "UNRELATED_PARENT_SECRET"
        )
        self.assertEqual(leaked, [])
"""


class OutputParsingTests(unittest.TestCase):
    def test_parses_sorted_verbose_ids(self) -> None:
        output = textwrap.dedent(
            """\
            test_beta (test_sample.SampleTests.test_beta) ... ok
            test_alpha (test_sample.SampleTests.test_alpha) ... skipped 'reason'
            ----------------------------------------------------------------------
            Ran 2 tests in 0.123s

            OK (skipped=1)
            """
        )

        self.assertEqual(
            parse_actual_ids(output),
            [
                "test_sample.SampleTests.test_alpha",
                "test_sample.SampleTests.test_beta",
            ],
        )

    def test_empty_output_fails_closed(self) -> None:
        with self.assertRaises(OutputParseError):
            parse_actual_ids("Ran 0 tests in 0.000s\n\nOK\n")

    def test_ambiguous_result_line_fails_closed(self) -> None:
        output = (
            "test_alpha (test_sample.SampleTests.test_alpha) "
            "(test_sample.SampleTests.test_beta) ... ok\nRan 1 test in 0.1s\n"
        )

        with self.assertRaises(OutputParseError):
            parse_actual_ids(output)

    def test_duplicate_ids_fail_closed(self) -> None:
        output = textwrap.dedent(
            """\
            test_alpha (test_sample.SampleTests.test_alpha) ... ok
            test_alpha (test_sample.SampleTests.test_alpha) ... ok
            Ran 2 tests in 0.123s

            OK
            """
        )

        with self.assertRaises(OutputParseError):
            parse_actual_ids(output)

    def test_count_mismatch_fails_closed(self) -> None:
        output = "test_alpha (test_sample.SampleTests.test_alpha) ... ok\nRan 2 tests in 0.1s\n"

        with self.assertRaises(OutputParseError):
            parse_actual_ids(output)

    def test_malformed_id_fails_closed(self) -> None:
        output = "test_alpha (test_sample..SampleTests.test_alpha) ... ok\nRan 1 test in 0.1s\n"

        with self.assertRaises(OutputParseError):
            parse_actual_ids(output)


class HiddenTestsRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.write("src/headmark/__init__.py", "VALUE = 1\n")
        self.write("hidden_tests/.keep", "")
        self.sha = ""
        self.marker = self.root / "sitecustomize-ran.txt"

    def write(self, relative: str, text: str) -> Path:
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def commit(self) -> str:
        self.git("init", "-q")
        self.git("config", "user.email", "tests@example.invalid")
        self.git("config", "user.name", "Hidden Tests")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "fixture")
        self.sha = self.git("rev-parse", "HEAD").stdout.strip()
        return self.sha

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def run_hidden(self, **overrides: object) -> dict:
        out = self.root / "report.json"
        options: dict[str, object] = {
            "repo": self.repo,
            "head": self.sha,
            "out": out,
            "tests_dir": "hidden_tests",
            "python": sys.executable,
            "timeout": 30.0,
        }
        options.update(overrides)
        report = run_hidden_tests(**options)  # type: ignore[arg-type]
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), report)
        return report

    def test_path_addition_fails_closed(self) -> None:
        self.write("hidden_tests/test_path.py", PATH_TAMPER_TEST)
        self.commit()

        report = self.run_hidden()

        self.assertFalse(report["ok"])
        self.assertIn("hidden test environment changed", " ".join(report["reasons"]))

    def test_patched_unittest_machinery_fails_closed(self) -> None:
        self.write("hidden_tests/test_tamper.py", TAMPERING_TEST)
        self.commit()

        report = self.run_hidden()

        self.assertFalse(report["ok"])
        self.assertIn("unittest machinery was modified", " ".join(report["reasons"]))
        self.assertIn("TestCase.run", report["tampered"])

    def test_passing_head_uses_hidden_tests_and_leaves_checkout_unchanged(self) -> None:
        self.write("hidden_tests/test_head.py", PASSING_HEAD_TEST)
        sha = self.commit()
        head_file = self.repo / "src" / "headmark" / "__init__.py"
        head_file.write_text("VALUE = 2\n", encoding="utf-8")
        status_before = self.git("status", "--porcelain").stdout

        report = self.run_hidden(head=sha)

        self.assertTrue(report["ok"], report["reasons"])
        self.assertEqual(report["head"], sha)
        self.assertEqual(report["tests_dir"], "hidden_tests")
        expected = ["test_head.HeadTests.test_reads_head"]
        self.assertEqual(report["expected_ids"], expected)
        self.assertEqual(report["actual_ids"], expected)
        self.assertEqual(report["expected_digest"], report["actual_digest"])
        self.assertTrue(report["expected_digest"].startswith("sha256:"))
        self.assertEqual(report["collected"], 1)
        self.assertEqual(report["passed"], 1)
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["skipped"], 0)
        self.assertEqual(report["returncode"], 0)
        self.assertFalse(report["authorizes_merge"])
        self.assertTrue(report["log_digest"].startswith("sha256:"))
        self.assertRegex(report["tree"], r"^[0-9a-f]{40}$")
        self.assertIs(report["oracle"]["stdout_trusted"], False)
        self.assertEqual(
            report["oracle"]["kind"], "main-controlled-per-test-subprocess"
        )
        self.assertTrue(report["residual_limits"])
        self.assertEqual(head_file.read_text(encoding="utf-8"), "VALUE = 2\n")
        self.assertEqual(self.git("status", "--porcelain").stdout, status_before)
        self.assertFalse((self.repo / "hidden_tests" / "__pycache__").exists())

    def test_missing_expected_id_fails_closed(self) -> None:
        self.write("hidden_tests/test_missing.py", MISSING_ID_TEST)
        self.commit()

        report = self.run_hidden()

        self.assertFalse(report["ok"])
        self.assertEqual(
            report["expected_ids"],
            [
                "test_missing.PresentTests.test_present",
                "test_missing.test_module_level",
            ],
        )
        self.assertEqual(
            report["actual_ids"],
            ["test_missing.PresentTests.test_present"],
        )
        self.assertEqual(
            report["missing_ids"],
            ["test_missing.test_module_level"],
        )
        self.assertEqual(report["unexpected_ids"], [])
        self.assertEqual(report["returncode"], 1)
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["failed"], 1)
        self.assertIn("missing hidden test ids", " ".join(report["reasons"]))

    def test_unexpected_actual_id_fails_closed(self) -> None:
        self.write("hidden_tests/test_unexpected.py", UNEXPECTED_ID_TEST)
        self.commit()

        report = self.run_hidden()

        self.assertFalse(report["ok"])
        self.assertEqual(
            report["expected_ids"],
            ["test_unexpected.StaticTests.test_static"],
        )
        self.assertIn(
            "test_unexpected.DynamicTests.test_dynamic",
            report["actual_ids"],
        )
        self.assertEqual(report["missing_ids"], [])
        self.assertEqual(
            report["unexpected_ids"],
            ["test_unexpected.DynamicTests.test_dynamic"],
        )
        self.assertEqual(report["returncode"], 0)
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["failed"], 1)
        self.assertIn("unexpected hidden test ids", " ".join(report["reasons"]))

    def test_empty_hidden_tests_fail_closed(self) -> None:
        self.write("hidden_tests/test_empty.py", "VALUE = 1\n")
        self.commit()

        report = self.run_hidden()

        self.assertFalse(report["ok"])
        self.assertIn("test manifest is empty", report["error"])
        self.assertEqual(report["expected_ids"], [])
        self.assertEqual(report["actual_ids"], [])
        self.assertEqual(report["failed"], 1)

    def test_refuses_hidden_tests_inside_pr_tests_tree(self) -> None:
        self.write("tests/test_pr.py", PASSING_HEAD_TEST)
        sha = self.commit()

        report = self.run_hidden(head=sha, tests_dir="tests")

        self.assertFalse(report["ok"])
        self.assertIn("tests/", report["error"])
        self.assertEqual(report["actual_ids"], [])
        self.assertEqual(report["failed"], 1)

    def test_refuses_hidden_tests_outside_root(self) -> None:
        self.commit()
        outside = self.root / "outside-tests"
        outside.mkdir()
        (outside / "test_outside.py").write_text(PASSING_HEAD_TEST, encoding="utf-8")

        report = self.run_hidden(tests_dir=outside)

        self.assertFalse(report["ok"])
        self.assertIn("outside the provided root", report["error"])
        self.assertEqual(report["actual_ids"], [])
        self.assertEqual(report["failed"], 1)

    def test_timeout_fails_closed(self) -> None:
        self.write("hidden_tests/test_slow.py", SLOW_TEST)
        self.commit()

        report = self.run_hidden(timeout=0.5)

        self.assertFalse(report["ok"])
        self.assertIn("timed out", report["error"])
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["actual_ids"], [])

    def test_failing_hidden_test_fails_closed(self) -> None:
        self.write("hidden_tests/test_failing.py", FAILING_TEST)
        self.commit()

        report = self.run_hidden()

        self.assertFalse(report["ok"])
        self.assertEqual(report["returncode"], 1)
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["failed"], 1)
        self.assertEqual(
            report["actual_ids"],
            ["test_failing.FailingTests.test_fails"],
        )
        self.assertEqual(report["expected_ids"], report["actual_ids"])
        self.assertIn("exited with code 1", " ".join(report["reasons"]))

    def test_unusable_python_executable_fails_closed(self) -> None:
        self.write("hidden_tests/test_head.py", PASSING_HEAD_TEST)
        self.commit()
        missing = self.root / "missing-python"

        report = self.run_hidden(python=str(missing))

        self.assertFalse(report["ok"])
        self.assertTrue(report["error"])
        self.assertIsNone(report["returncode"])
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["actual_ids"], [])

    def test_output_is_deterministic_for_same_tree(self) -> None:
        self.write("hidden_tests/test_two.py", TWO_PASSING_TESTS)
        sha = self.commit()

        first = self.run_hidden(head=sha)
        second = self.run_hidden(head=sha)
        first.pop("log_digest")
        second.pop("log_digest")

        self.assertEqual(first, second)
        self.assertEqual(
            first["expected_ids"],
            [
                "test_two.FirstTests.test_first",
                "test_two.SecondTests.test_second",
            ],
        )
        self.assertEqual(first["expected_ids"], first["actual_ids"])



    def test_forged_stdout_and_clean_exit_cannot_fake_a_hidden_pass(self) -> None:
        self.write("hidden_tests/test_malicious.py", MALICIOUS_IMPORT_TEST)
        self.write("src/malicious_import.py", MALICIOUS_STDOUT_EXIT)
        self.commit()

        report = self.run_hidden()

        self.assertFalse(report["ok"])
        self.assertEqual(report["actual_ids"], [])
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["failed"], 1)
        self.assertNotEqual(report["returncode"], 0)
        self.assertIn("no valid result", " ".join(report["reasons"]))

    def test_head_module_cannot_shadow_reporter_stdlib(self) -> None:
        self.write("hidden_tests/test_head.py", PASSING_HEAD_TEST)
        self.write("src/unittest.py", STDLIB_SHADOW)
        self.commit()

        report = self.run_hidden()

        self.assertTrue(report["ok"], report["reasons"])
        self.assertEqual(
            report["actual_ids"], ["test_head.HeadTests.test_reads_head"]
        )

    def test_head_module_cannot_replace_unittest_test_result(self) -> None:
        self.write("hidden_tests/test_patch.py", MALICIOUS_PATCH_TEST)
        self.write("src/malicious_unittest.py", MALICIOUS_UNITTEST_PATCH)
        self.commit()

        report = self.run_hidden()

        self.assertFalse(report["ok"])
        self.assertEqual(
            report["actual_ids"],
            ["test_patch.HeadTests.test_real_result_is_required"],
        )
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["returncode"], 1)
        self.assertIn("failure", " ".join(report["reasons"]))

    def write_sitecustomize(
        self, test_ids: list[str], *, package: bool = False
    ) -> Path:
        relative = (
            "src/sitecustomize/__init__.py"
            if package
            else "src/sitecustomize.py"
        )
        self.write(relative, forging_sitecustomize(self.marker, test_ids))
        return self.marker

    def test_head_sitecustomize_module_cannot_forge_hidden_results(self) -> None:
        self.write("hidden_tests/test_head.py", PASSING_HEAD_TEST)
        marker = self.write_sitecustomize(["test_head.HeadTests.test_reads_head"])
        self.commit()

        report = self.run_hidden()

        self.assertTrue(report["ok"], report["reasons"])
        self.assertEqual(
            report["actual_ids"], ["test_head.HeadTests.test_reads_head"]
        )
        self.assertFalse(marker.exists(), "head sitecustomize was imported")
        self.assertIn("-I", report["command"])

    def test_head_sitecustomize_package_cannot_forge_hidden_results(self) -> None:
        self.write("hidden_tests/test_head.py", PASSING_HEAD_TEST)
        marker = self.write_sitecustomize(
            ["test_head.HeadTests.test_reads_head"], package=True
        )
        self.commit()

        report = self.run_hidden()

        self.assertTrue(report["ok"], report["reasons"])
        self.assertEqual(
            report["actual_ids"], ["test_head.HeadTests.test_reads_head"]
        )
        self.assertFalse(
            marker.exists(), "head sitecustomize package was imported"
        )

    def test_sitecustomize_cannot_hide_failing_hidden_test(self) -> None:
        self.write("hidden_tests/test_failing.py", FAILING_TEST)
        marker = self.write_sitecustomize(
            ["test_failing.FailingTests.test_fails"]
        )
        self.commit()

        report = self.run_hidden()

        self.assertFalse(report["ok"])
        self.assertEqual(report["returncode"], 1)
        self.assertEqual(report["failed"], 1)
        self.assertFalse(marker.exists(), "head sitecustomize was imported")

    def test_hidden_child_environment_drops_parent_secrets(self) -> None:
        self.write("hidden_tests/test_env.py", HIDDEN_ENVIRONMENT_TEST)
        self.commit()

        with mock.patch.dict(
            os.environ,
            {
                "GITHUB_TOKEN": "secret",
                "RUNNER_OS": "Linux",
                "UNRELATED_PARENT_SECRET": "secret",
            },
            clear=False,
        ):
            report = self.run_hidden()

        self.assertTrue(report["ok"], report["reasons"])



class HiddenChildEnvTests(unittest.TestCase):
    def test_child_env_is_an_explicit_allowlist(self) -> None:
        import run_admission_tests as module

        helper = getattr(module, "_child_env", None)
        self.assertIsNotNone(helper, "hidden_tests must build a sanitized child env")
        if helper is None:  # pragma: no cover - assertion above already failed
            self.fail("hidden_tests must build a sanitized child env")
        worktree = Path("worktree")
        with mock.patch.dict(
            os.environ,
            {
                "GITHUB_TOKEN": "secret",
                "RUNNER_OS": "Linux",
                "UNRELATED_PARENT_SECRET": "secret",
                "VIRTUAL_ENV": "/venv",
                "LANG": "C",
            },
            clear=False,
        ):
            env = helper(worktree)

        self.assertNotIn("PYTHONPATH", env)
        self.assertEqual(env["VIRTUAL_ENV"], "/venv")
        self.assertEqual(env["LANG"], "C")
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertNotIn("RUNNER_OS", env)
        self.assertNotIn("UNRELATED_PARENT_SECRET", env)
        allowed = {
            "PATH",
            "HOME",
            "USERPROFILE",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "LANG",
            "LC_ALL",
            "VIRTUAL_ENV",
            "PYTHONDONTWRITEBYTECODE",
            "PYTHONIOENCODING",
            "PYTHONHASHSEED",
        }
        self.assertLessEqual({key.upper() for key in env}, allowed)


if __name__ == "__main__":
    unittest.main()
