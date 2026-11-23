from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.cli import main
from change_harness.runtime import _clean_env, run_runtime


class RuntimeGuardTests(unittest.TestCase):
    def test_success_records_digests_and_no_merge_authority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "runtime.json"
            result = run_runtime("echo ok", out=out, cwd=tmp)
            self.assertTrue(result["passed"])
            self.assertEqual(result["exit_code"], 0)
            self.assertFalse(result["authorizes_merge"])
            self.assertRegex(result["stdout_digest"], r"^sha256:[0-9a-f]{64}$")
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["passed"], True)

    def test_cli_runtime_subcommand(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(main(["runtime", "--command", "echo ok", "--out", str(Path(tmp) / "r.json")]), 0)

    def test_env_scrubs_ci_and_secret_variables(self) -> None:
        import os

        old = dict(os.environ)
        try:
            os.environ["GITHUB_ENV"] = "x"
            os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] = "x"
            os.environ["RUNNER_TEMP"] = "x"
            os.environ["CI"] = "true"
            os.environ["MY_TOKEN"] = "x"
            env = _clean_env()
            self.assertNotIn("GITHUB_ENV", env)
            self.assertNotIn("ACTIONS_ID_TOKEN_REQUEST_URL", env)
            self.assertNotIn("RUNNER_TEMP", env)
            self.assertNotIn("CI", env)
            self.assertNotIn("MY_TOKEN", env)
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_all_skipped_junit_is_not_passed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            junit = Path(tmp) / "junit.xml"
            junit.write_text(
                "<testsuite tests=\"2\" failures=\"0\" errors=\"0\" skipped=\"2\"/>",
                encoding="utf-8",
            )
            result = run_runtime("echo ok", out=Path(tmp) / "runtime.json", cwd=tmp, junit=junit)
            self.assertFalse(result["passed"])

    def test_failure_is_not_passed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_runtime("exit 1", out=Path(tmp) / "runtime.json", cwd=tmp)
            self.assertFalse(result["passed"])
            self.assertNotEqual(result["exit_code"], 0)

    def test_timeout_is_not_passed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_runtime("python -c \"import time; time.sleep(2)\"", out=Path(tmp) / "runtime.json", cwd=tmp, timeout=1)
            self.assertFalse(result["passed"])
            self.assertTrue(result["timed_out"])

    def test_junit_failure_is_not_passed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            junit = Path(tmp) / "junit.xml"
            junit.write_text(
                "<testsuite tests=\"2\" failures=\"1\" errors=\"0\" skipped=\"0\"/>",
                encoding="utf-8",
            )
            result = run_runtime("echo ok", out=Path(tmp) / "runtime.json", cwd=tmp, junit=junit)
            self.assertFalse(result["passed"])
            self.assertEqual(result["junit"]["failures"], 1)

    def test_invalid_head_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                run_runtime("echo ok", out=Path(tmp) / "runtime.json", cwd=tmp, head_sha="abc")


if __name__ == "__main__":
    unittest.main()
