from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import dataclasses
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "install_ecs_runner.py"
UNIT_TEMPLATE = REPO_ROOT / "deploy" / "systemd" / "github-actions-runner.service"
TOKEN_ENV = "RUNNER_REGISTRATION_TOKEN"
SHA256 = "a" * 64


def load_module():
    spec = importlib.util.spec_from_file_location("install_ecs_runner_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


class Recorder:
    def __init__(self, returncode: int = 0):
        self.calls: list[tuple[tuple, dict]] = []
        self.returncode = returncode

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, self.returncode, "", "")


class FetchRecorder:
    def __init__(self, result: Path | None = None):
        self.calls: list[tuple] = []
        self.result = result

    def __call__(self, url, sha256, dest_dir):
        self.calls.append((url, sha256, dest_dir))
        if self.result is not None:
            return self.result
        return Path(dest_dir) / "runner.tar.gz"


class InstallEcsRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def config(self, *argv: str):
        if "--runner-sha256" not in argv:
            argv = (*argv, "--runner-sha256", SHA256)
        args = self.module.parse_args(["--repo", "owner/repo", *argv])
        return self.module.build_config(args)

    def test_default_labels_are_role_specific(self) -> None:
        labels = self.module.parse_labels(self.module.DEFAULT_LABELS)
        self.assertEqual(
            labels,
            ["self-hosted", "linux", "x64", "doc-harness", "heavy"],
        )

    def test_labels_are_split_deduped_and_ordered(self) -> None:
        labels = self.module.parse_labels("self-hosted, linux,  x64,doc-harness,heavy,linux")
        self.assertEqual(labels, ["self-hosted", "linux", "x64", "doc-harness", "heavy"])

    def test_default_config_is_ephemeral_and_hardened(self) -> None:
        config = self.config()
        self.assertTrue(config.ephemeral)
        self.assertEqual(config.runner_user, "gh-runner")
        self.assertEqual(config.runner_dir, "/opt/actions-runner")
        self.assertEqual(config.work_dir, "/opt/actions-runner/_work")
        self.assertEqual(
            config.download_url,
            "https://github.com/actions/runner/releases/download/"
            "v2.327.1/actions-runner-linux-x64-2.327.1.tar.gz",
        )

    def test_rejects_malformed_repo(self) -> None:
        for value in (
            "",
            "owner",
            "owner/repo/extra",
            "own er/repo",
            "../repo",
            "owner/repo;rm -rf /",
            "owner//repo",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.module.validate_repo(value)

    def test_rejects_privileged_labels(self) -> None:
        for value in (
            "verify",
            "merge",
            "admission",
            "root",
            "evidence",
            "permit",
            "doc-harness-verify",
            "doc-harness-merge",
            "trusted-signer",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.module.parse_labels(value)

    def test_rejects_root_runner_user(self) -> None:
        for value in ("root", "0", "ROOT", "ubuntu", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.module.validate_runner_user(value)

    def test_rejects_bad_runner_version(self) -> None:
        for value in ("latest", "2.327", "v2.327.1", "2.327.1-rc1", "../2.327.1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.module.validate_runner_version(value)

    def test_rejects_bad_sha256(self) -> None:
        for value in ("abc", "g" * 64, "a" * 63):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.module.validate_sha256(value)

    def test_runner_sha256_is_required(self) -> None:
        with self.assertRaises(ValueError):
            self.module.build_config(
                self.module.parse_args(["--repo", "owner/repo"])
            )

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.module.main(
                ["--dry-run", "--repo", "owner/repo"], environ={}
            )
        self.assertEqual(code, 1)
        self.assertIn(
            "--runner-sha256", json.loads(stderr.getvalue())["error"]
        )

    def test_rejects_privileged_token_env_names(self) -> None:
        for value in (
            "CHANGE_HARNESS_PERMIT_KEY",
            "CHANGE_HARNESS_EVIDENCE_KEY",
            "CHANGE_HARNESS_APP_PRIVATE_KEY",
            "GITHUB_APP_PRIVATE_KEY",
            "ROOT_KEY",
            "RUNNER_TOKEN;rm",
            "",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.module.validate_token_env(value)

    def test_dry_run_prints_plan_without_token_or_network(self) -> None:
        stdout = io.StringIO()
        with mock.patch.object(self.module.subprocess, "run") as run, mock.patch.object(
            self.module.urllib.request, "urlopen"
        ) as urlopen, contextlib.redirect_stdout(stdout):
            code = self.module.main(
                ["--dry-run", "--repo", "owner/repo", "--runner-sha256", SHA256],
                environ={},
            )
        self.assertEqual(code, 0)
        run.assert_not_called()
        urlopen.assert_not_called()
        plan = json.loads(stdout.getvalue())
        self.assertTrue(plan["ok"])
        self.assertTrue(plan["dry_run"])
        self.assertEqual(plan["runner_sha256"], SHA256)
        self.assertFalse(plan["token_present"])
        self.assertEqual(
            plan["labels"], ["self-hosted", "linux", "x64", "doc-harness", "heavy"]
        )
        self.assertIn("/v2.327.1/actions-runner-linux-x64-2.327.1.tar.gz", plan["download_url"])
        self.assertIn("NoNewPrivileges=true", plan["systemd_unit"])
        self.assertIn("ProtectSystem=strict", plan["systemd_unit"])
        self.assertIn("User=gh-runner", plan["systemd_unit"])
        self.assertIn("$RUNNER_TOKEN", plan["config_script"])
        self.assertNotIn("CHANGE_HARNESS_", json.dumps(plan))

    def test_dry_run_never_leaks_token_value(self) -> None:
        stdout = io.StringIO()
        environ = {TOKEN_ENV: "ghs_super_secret_registration_token"}
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(
                ["--dry-run", "--repo", "owner/repo", "--runner-sha256", SHA256],
                environ=environ,
            )
        self.assertEqual(code, 0)
        output = stdout.getvalue()
        self.assertNotIn("ghs_super_secret_registration_token", output)
        self.assertTrue(json.loads(output)["token_present"])

    def test_dry_run_rejects_bad_labels(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = self.module.main(
                    [
                        "--dry-run",
                        "--repo",
                        "owner/repo",
                        "--runner-sha256",
                        SHA256,
                        "--labels",
                        "verify,heavy",
                    ],
                    environ={},
                )
        self.assertNotEqual(code, 0)
        self.assertFalse(json.loads(stderr.getvalue())["ok"])

    def test_missing_registration_token_fails_closed(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(self.module.subprocess, "run") as run, contextlib.redirect_stderr(
            stderr
        ):
            code = self.module.main(
                ["--repo", "owner/repo", "--runner-sha256", SHA256],
                environ={},
            )
        self.assertEqual(code, 1)
        run.assert_not_called()
        error = json.loads(stderr.getvalue())
        self.assertFalse(error["ok"])
        self.assertIn("registration token", error["error"])

    def test_install_fails_closed_before_any_side_effect(self) -> None:
        config = self.config("--runner-sha256", "a" * 64)
        run, fetch = Recorder(), FetchRecorder()
        with self.assertRaises(self.module.InstallError):
            self.module.install(config, "", run=run, fetch=fetch, euid=0)
        self.assertEqual(run.calls, [])
        self.assertEqual(fetch.calls, [])

    def test_install_refuses_non_root_before_any_side_effect(self) -> None:
        config = self.config("--runner-sha256", "a" * 64)
        run, fetch = Recorder(), FetchRecorder()
        with self.assertRaises(self.module.InstallError):
            self.module.install(config, "token", run=run, fetch=fetch, euid=1000)
        self.assertEqual(run.calls, [])
        self.assertEqual(fetch.calls, [])

    def test_rendered_unit_uses_template_and_hardening(self) -> None:
        config = self.config()
        unit = self.module.render_systemd_unit(config, UNIT_TEMPLATE.read_text(encoding="utf-8"))
        self.assertNotIn("@", unit)
        self.assertIn("User=gh-runner", unit)
        self.assertIn("WorkingDirectory=/opt/actions-runner", unit)
        self.assertIn("NoNewPrivileges=true", unit)
        self.assertIn("ProtectSystem=strict", unit)
        self.assertIn("Restart=on-failure", unit)
        self.assertIn("CapabilityBoundingSet=", unit)
        self.assertNotIn("CHANGE_HARNESS_", unit)

    def test_rendered_config_script_keeps_token_out_of_file(self) -> None:
        script = self.module.render_config_script(self.config())
        self.assertIn('"$RUNNER_TOKEN"', script)
        self.assertIn("--ephemeral", script)
        self.assertIn("--labels self-hosted,linux,x64,doc-harness,heavy", script)
        self.assertIn("/opt/actions-runner/_work", script)
        self.assertNotIn("ghs_", script)

    def test_install_writes_unit_and_script_without_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "runner.tar.gz"
            archive.write_bytes(b"runner-archive")
            config = dataclasses.replace(
                self.config(),
                runner_dir=str(root / "runner"),
                work_dir=str(root / "runner" / "_work"),
                unit_path=str(root / "github-actions-runner.service"),
                config_script_path=str(root / "runner" / "config-runner.sh"),
                unit_template=str(UNIT_TEMPLATE),
                runner_sha256=self.module.hashlib.sha256(
                    archive.read_bytes()
                ).hexdigest(),
            )
            run, fetch = Recorder(), FetchRecorder(archive)
            summary = self.module.install(
                config, "ghs_install_token", run=run, fetch=fetch, euid=0
            )
            unit = Path(config.unit_path).read_text(encoding="utf-8")
            script = Path(config.config_script_path).read_text(encoding="utf-8")
            self.assertNotIn("ghs_install_token", unit)
            self.assertNotIn("ghs_install_token", script)
            self.assertIn("NoNewPrivileges=true", unit)
            self.assertTrue(summary["ok"])
            self.assertEqual(len(fetch.calls), 1)
            commands = [call[0][0] for call in run.calls]
            self.assertTrue(any(cmd[:2] == ["systemctl", "daemon-reload"] for cmd in commands))
            self.assertTrue(any(cmd[:3] == ["systemctl", "enable", "--now"] for cmd in commands))
            runuser = [call for call in run.calls if call[0][0][:1] == ["runuser"]][0]
            self.assertNotIn("ghs_install_token", runuser[0][0])
            self.assertEqual(runuser[1]["env"]["RUNNER_TOKEN"], "ghs_install_token")
            self.assertNotIn("CHANGE_HARNESS_", runuser[1]["env"])

    def test_default_fetch_rejects_digest_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            payload = Path(tmp) / "runner.tar.gz"
            payload.write_bytes(b"not the runner")
            with self.assertRaises(self.module.InstallError):
                self.module.verify_archive(payload, "0" * 64)


if __name__ == "__main__":
    unittest.main()


