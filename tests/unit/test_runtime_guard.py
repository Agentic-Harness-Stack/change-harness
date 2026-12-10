from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from change_harness.cli import main
from change_harness.verification.runtime import _clean_env, run_runtime

PROVIDER_ENV_NAMES = (
    "GITHUB_ENV",
    "GITHUB_PATH",
    "GITHUB_OUTPUT",
    "GITHUB_STEP_SUMMARY",
    "GITHUB_TOKEN",
    "ACTIONS_ID_TOKEN_REQUEST_URL",
    "RUNNER_TEMP",
    "CI",
)


def _process_is_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
        kernel32.GetExitCodeProcess.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong))
        kernel32.GetExitCodeProcess.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        kernel32.CloseHandle.restype = ctypes.c_int
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _wait_for_dead(pid: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _process_is_alive(pid):
            return True
        time.sleep(0.05)
    return not _process_is_alive(pid)


def _init_git_repo(repo: Path) -> str:
    if shutil.which("git") is None:
        raise unittest.SkipTest("git is not available")
    env = dict(os.environ)
    env.update(
        {
            "GIT_AUTHOR_NAME": "Runtime Test",
            "GIT_AUTHOR_EMAIL": "runtime@example.com",
            "GIT_COMMITTER_NAME": "Runtime Test",
            "GIT_COMMITTER_EMAIL": "runtime@example.com",
        }
    )

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=repo,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

    git("init", "-q")
    git("-c", "commit.gpgsign=false", "commit", "--allow-empty", "-q", "-m", "init")
    return git("rev-parse", "HEAD").stdout.strip()


class RuntimeGuardTests(unittest.TestCase):
    def test_success_records_digests_and_no_merge_authority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "runtime.json"
            result = run_runtime("echo ok", out=out, cwd=tmp)
            self.assertTrue(result["passed"])
            self.assertEqual(result["exit_code"], 0)
            self.assertFalse(result["authorizes_merge"])
            self.assertFalse(result["killed_tree"])
            self.assertRegex(result["stdout_digest"], r"^sha256:[0-9a-f]{64}$")
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["passed"], True)

    def test_cli_runtime_subcommand(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(main(["runtime", "--command", "echo ok", "--out", str(Path(tmp) / "r.json")]), 0)

    def test_env_scrubs_ci_and_secret_variables(self) -> None:
        old = dict(os.environ)
        try:
            for name in PROVIDER_ENV_NAMES:
                os.environ[name] = "x"
            os.environ["MY_TOKEN"] = "x"
            env = _clean_env()
            for name in PROVIDER_ENV_NAMES:
                self.assertNotIn(name, env)
            self.assertNotIn("MY_TOKEN", env)
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_child_environment_hides_provider_variables(self) -> None:
        old = dict(os.environ)
        try:
            for name in PROVIDER_ENV_NAMES:
                os.environ[name] = "leak"
            os.environ["CHANGE_HARNESS_SAFE_TEST_VALUE"] = "visible"
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                dumper = root / "dump_env.py"
                dumper.write_text(
                    "import json, os\n"
                    "with open('child_env.json', 'w', encoding='utf-8') as handle:\n"
                    "    json.dump(dict(os.environ), handle)\n",
                    encoding="utf-8",
                )
                result = run_runtime(
                    f'"{sys.executable}" "{dumper}"',
                    out=root / "runtime.json",
                    cwd=root,
                )
                self.assertTrue(result["passed"], result)
                child_env = json.loads((root / "child_env.json").read_text(encoding="utf-8"))
                upper_names = {name.upper() for name in child_env}
                for name in PROVIDER_ENV_NAMES:
                    self.assertNotIn(name.upper(), upper_names)
                self.assertEqual(child_env.get("CHANGE_HARNESS_SAFE_TEST_VALUE"), "visible")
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

    def test_missing_junit_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            junit = Path(tmp) / "missing.xml"
            result = run_runtime("echo ok", out=Path(tmp) / "runtime.json", cwd=tmp, junit=junit)
            self.assertFalse(result["passed"])
            self.assertIn("error", result["junit"])

    def test_zero_test_junit_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            junit = Path(tmp) / "junit.xml"
            junit.write_text(
                "<testsuite tests=\"0\" failures=\"0\" errors=\"0\" skipped=\"0\"/>",
                encoding="utf-8",
            )
            result = run_runtime("echo ok", out=Path(tmp) / "runtime.json", cwd=tmp, junit=junit)
            self.assertFalse(result["passed"])
            self.assertEqual(result["junit"]["tests"], 0)

    def test_valid_junit_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            junit = Path(tmp) / "junit.xml"
            junit.write_text(
                "<testsuite tests=\"3\" failures=\"0\" errors=\"0\" skipped=\"0\"/>",
                encoding="utf-8",
            )
            result = run_runtime("echo ok", out=Path(tmp) / "runtime.json", cwd=tmp, junit=junit)
            self.assertTrue(result["passed"], result)

    def test_failure_is_not_passed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_runtime("exit 1", out=Path(tmp) / "runtime.json", cwd=tmp)
            self.assertFalse(result["passed"])
            self.assertNotEqual(result["exit_code"], 0)

    def test_timeout_is_not_passed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_runtime(
                f'"{sys.executable}" -c "import time; time.sleep(2)"',
                out=Path(tmp) / "runtime.json",
                cwd=tmp,
                timeout=1,
            )
            self.assertFalse(result["passed"])
            self.assertTrue(result["timed_out"])
            self.assertTrue(result["killed_tree"])

    def test_timeout_kills_child_process_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            child = root / "child.py"
            child.write_text(
                "import os, time\n"
                "with open('child_pid.txt', 'w', encoding='utf-8') as handle:\n"
                "    handle.write(str(os.getpid()))\n"
                "while True:\n"
                "    with open('heartbeat.txt', 'a', encoding='utf-8') as handle:\n"
                "        handle.write('x')\n"
                "        handle.flush()\n"
                "    time.sleep(0.05)\n",
                encoding="utf-8",
            )
            parent = root / "parent.py"
            parent.write_text(
                "import subprocess, sys, time\n"
                "child = subprocess.Popen([sys.executable, 'child.py'])\n"
                "with open('parent_child_pid.txt', 'w', encoding='utf-8') as handle:\n"
                "    handle.write(str(child.pid))\n"
                "time.sleep(60)\n",
                encoding="utf-8",
            )
            result = run_runtime(
                f'"{sys.executable}" "{parent}"',
                out=root / "runtime.json",
                cwd=root,
                timeout=2,
            )
            self.assertTrue(result["timed_out"])
            self.assertTrue(result["killed_tree"])
            self.assertFalse(result["passed"])
            pid_file = root / "parent_child_pid.txt"
            self.assertTrue(pid_file.is_file(), "child process did not start")
            child_pid = int(pid_file.read_text(encoding="utf-8").strip())
            heartbeat = root / "heartbeat.txt"
            self.assertTrue(heartbeat.is_file(), "child process heartbeat missing")
            size_before = heartbeat.stat().st_size
            time.sleep(0.5)
            size_after = heartbeat.stat().st_size if heartbeat.exists() else 0
            self.assertEqual(size_before, size_after, "child process kept running after timeout")
            self.assertTrue(_wait_for_dead(child_pid), "child process is still alive after timeout")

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

    def test_matching_head_sha_is_verified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            head = _init_git_repo(repo)
            result = run_runtime(
                "echo ok",
                out=repo / "runtime.json",
                cwd=repo,
                head_sha=head.upper(),
            )
            self.assertTrue(result["passed"], result)
            self.assertTrue(result["head_sha_verified"])
            self.assertEqual(result["head_sha"], head.upper())

    def test_head_sha_mismatch_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _init_git_repo(repo)
            out = repo / "runtime.json"
            with self.assertRaisesRegex(ValueError, "head_sha"):
                run_runtime("echo ok", out=out, cwd=repo, head_sha="0" * 40)
            self.assertFalse(out.exists())

    def test_head_sha_requires_git_head(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "runtime.json"
            with self.assertRaisesRegex(ValueError, "head_sha"):
                run_runtime("echo ok", out=out, cwd=tmp, head_sha="a" * 40)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()