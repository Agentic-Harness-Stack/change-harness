"""The CI retry helper must retry transport failures and never hide a real one."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import io
import pathlib
import subprocess
import sys
import unittest

ROOT = repo_root()


def _load_tool():
    path = ROOT / "tools" / "retry_cmd.py"
    spec = importlib.util.spec_from_file_location("ci_retry_cmd", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


retry = _load_tool()


class _Done:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class FakeRunner:
    """Fail the first ``failures`` calls, then succeed."""

    def __init__(self, failures: int, *, code: int = 128, stderr: str = "curl 7 timed out") -> None:
        self.failures = failures
        self.code = code
        self.stderr = stderr
        self.calls: list[list[str]] = []

    def __call__(self, command, **kwargs):
        self.calls.append(list(command))
        if len(self.calls) <= self.failures:
            return _Done(self.code, stderr=self.stderr)
        return _Done(0, stdout="fetched\n")


class RunWithRetriesTests(unittest.TestCase):
    def _run(self, runner, *, attempts=4, delays=(2, 4, 8)):
        slept: list[float] = []
        out, err = io.StringIO(), io.StringIO()
        status = retry.run_with_retries(
            ["git", "fetch", "origin"],
            attempts=attempts,
            delays=delays,
            runner=runner,
            sleeper=slept.append,
            out=out,
            err=err,
        )
        return status, slept, out.getvalue(), err.getvalue()

    def test_three_failures_then_success_is_zero_after_scheduled_backoff(self) -> None:
        runner = FakeRunner(3)
        status, slept, out, err = self._run(runner)
        self.assertEqual(status, 0)
        self.assertEqual(len(runner.calls), 4)
        self.assertEqual(slept, [2.0, 4.0, 8.0])
        self.assertEqual(err.count("WARN:"), 3)
        self.assertIn("attempt 1/4", err)
        self.assertIn("attempt 3/4", err)
        self.assertNotIn("FAIL:", err)
        self.assertEqual(out, "fetched\n")

    def test_all_attempts_fail_returns_last_nonzero_and_prints_fail(self) -> None:
        runner = FakeRunner(99, code=128, stderr="Empty reply from server")
        status, slept, _out, err = self._run(runner)
        self.assertEqual(status, 128)
        self.assertEqual(len(runner.calls), 4)
        self.assertEqual(slept, [2.0, 4.0, 8.0])
        self.assertEqual(err.count("WARN:"), 3)
        self.assertIn("FAIL:", err)
        self.assertIn("after 4 attempts", err)
        self.assertIn("Empty reply from server", err)

    def test_first_attempt_success_does_not_sleep(self) -> None:
        runner = FakeRunner(0)
        status, slept, _out, err = self._run(runner)
        self.assertEqual(status, 0)
        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(slept, [])
        self.assertEqual(err, "")

    def test_unrunnable_command_is_not_retried(self) -> None:
        calls: list[list[str]] = []

        def runner(command, **kwargs):
            calls.append(list(command))
            raise FileNotFoundError("git")

        status, slept, _out, err = self._run(runner)
        self.assertEqual(status, 127)
        self.assertEqual(len(calls), 1)
        self.assertEqual(slept, [])
        self.assertIn("cannot run", err)


class CommandLineTests(unittest.TestCase):
    def _tool(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "tools" / "retry_cmd.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_passes_through_success_and_arguments(self) -> None:
        done = self._tool("--delays", "0,0,0", "--", sys.executable, "-c", "print('hi')")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "hi")

    def test_failing_command_exits_nonzero_after_four_attempts(self) -> None:
        code = "import sys; sys.stderr.write('boom\\n'); sys.exit(3)"
        done = self._tool("--delays", "0,0,0", "--", sys.executable, "-c", code)
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(done.stderr.count("WARN:"), 3)
        self.assertIn("FAIL:", done.stderr)
        self.assertIn("boom", done.stderr)

    def test_missing_command_is_a_usage_error(self) -> None:
        done = self._tool()
        self.assertEqual(done.returncode, 2)
        self.assertIn("no command given", done.stderr)


if __name__ == "__main__":
    unittest.main()
