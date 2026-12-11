"""Tests for the optional ``ch server`` entrypoint.

The control-plane package and its FastAPI/uvicorn dependencies are optional,
so every test here either exercises the parser or injects fake modules through
``sys.modules``.  No test installs the service, opens a socket, or echoes a
secret.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from change_harness import __version__, cli

REPO = repo_root()
SERVICES = REPO / "services" / "control-plane" / "src"
if str(SERVICES) not in sys.path:
    sys.path.insert(0, str(SERVICES))
SECRET = "server-test-secret-value"
PRIVATE_PATH = "/tmp/server-test-private/profiles"


def invoke(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


def fake_app_module(create_app: object, *, fastapi_available: bool = True) -> types.ModuleType:
    module = types.ModuleType("control_plane.app")
    module.create_app = create_app  # type: ignore[attr-defined]
    module.FASTAPI_AVAILABLE = fastapi_available  # type: ignore[attr-defined]
    return module


class ServerParserTests(unittest.TestCase):
    def test_server_is_a_documented_subcommand(self) -> None:
        parser = cli.build_parser()
        choices = next(
            action.choices
            for action in parser._actions
            if hasattr(action, "choices") and action.choices
        )
        self.assertIn("server", choices)

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                parser.parse_args(["server", "--help"])
        self.assertEqual(raised.exception.code, 0)
        help_text = stdout.getvalue()
        self.assertIn("--host", help_text)
        self.assertIn("--port", help_text)
        self.assertIn("--check", help_text)
        self.assertIn("--reload", help_text)

    def test_server_defaults_are_loopback_and_8765(self) -> None:
        args = cli.build_parser().parse_args(["server"])
        self.assertEqual(args.command, "server")
        self.assertEqual(args.host, "127.0.0.1")
        self.assertEqual(args.port, 8765)
        self.assertFalse(args.check)
        self.assertFalse(args.reload)

    def test_existing_commands_still_parse(self) -> None:
        parser = cli.build_parser()
        args = parser.parse_args(["verify", "--bundle", "b.json", "--permit", "p.json"])
        self.assertEqual(args.command, "verify")

    def test_importing_the_cli_does_not_import_server_dependencies(self) -> None:
        probe = """
import sys
import change_harness.cli

forbidden = ("control_plane", "fastapi", "starlette", "uvicorn")
loaded = sorted(
    name
    for name in sys.modules
    if any(name == item or name.startswith(item + ".") for item in forbidden)
)
if loaded:
    print("imported server dependencies:", ",".join(loaded))
    raise SystemExit(1)
"""
        env = os.environ.copy()
        env["PYTHONPATH"] = str(REPO / "src")
        result = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"stdout={result.stdout!r} stderr={result.stderr!r}",
        )


class ServerCheckTests(unittest.TestCase):
    def test_check_reports_github_only_configuration(self) -> None:
        environ = {
            "CHANGE_HARNESS_PROVIDERS": "github",
            "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
            "CHANGE_HARNESS_EXPECTED_REPO": "owner/repo",
        }
        with mock.patch.dict(os.environ, environ, clear=True), mock.patch.dict(
            sys.modules, {"uvicorn": None, "control_plane.app": None}
        ):
            code, stdout, stderr = invoke(["server", "--check"])

        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["check"], "server")
        self.assertEqual(payload["providers"], ["github"])
        self.assertEqual(payload["remote_ui"], {"enabled": False})
        self.assertNotIn(SECRET, stdout)

    def test_check_validates_remote_ui_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp).resolve() / "control-plane.sqlite3"
            environ = {
                "CHANGE_HARNESS_PROVIDERS": "github",
                "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
                "CHANGE_HARNESS_EXPECTED_REPO": "owner/repo",
                "CHANGE_HARNESS_REMOTE_UI": "1",
                "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID": "oauth-client-id",
                "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI": (
                    "https://example.test/ui/callback"
                ),
                "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET": (
                    "oauth-state-secret-value"
                ),
                "CHANGE_HARNESS_TENANT_ID": "tenant-1",
                "CHANGE_HARNESS_TENANT_PROVIDER": "github",
                "CHANGE_HARNESS_STORE": str(store),
            }
            with mock.patch.dict(os.environ, environ, clear=True), mock.patch.dict(
                sys.modules, {"uvicorn": None, "control_plane.app": None}
            ):
                code, stdout, stderr = invoke(["server", "--check"])

            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            payload = json.loads(stdout)
            self.assertEqual(
                payload["remote_ui"],
                {
                    "enabled": True,
                    "oauth": True,
                    "tenant": True,
                    "store": True,
                },
            )
            self.assertFalse(
                store.exists(),
                "--check must not create or open the configured store",
            )

    def test_check_uses_the_native_default_store_without_creating_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp).resolve() / "state" / "control-plane.sqlite3"
            environ = {
                "CHANGE_HARNESS_PROVIDERS": "github",
                "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
                "CHANGE_HARNESS_EXPECTED_REPO": "owner/repo",
                "CHANGE_HARNESS_REMOTE_UI": "1",
                "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID": "oauth-client-id",
                "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI": (
                    "https://example.test/ui/callback"
                ),
                "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET": (
                    "oauth-state-secret-value"
                ),
                "CHANGE_HARNESS_TENANT_ID": "tenant-1",
            }
            with mock.patch.object(
                cli.resources, "is_frozen", return_value=True
            ), mock.patch.object(
                cli.resources, "default_store_path", return_value=store
            ), mock.patch.dict(os.environ, environ, clear=True):
                code, stdout, stderr = invoke(["server", "--check"])

            self.assertEqual(code, 0)
            self.assertEqual(stderr, "")
            self.assertEqual(json.loads(stdout)["remote_ui"]["store"], True)
            self.assertFalse(store.exists())
            self.assertFalse(store.parent.exists())

    def test_check_fails_closed_when_remote_ui_oauth_is_missing(self) -> None:
        environ = {
            "CHANGE_HARNESS_PROVIDERS": "github",
            "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
            "CHANGE_HARNESS_EXPECTED_REPO": "owner/repo",
            "CHANGE_HARNESS_REMOTE_UI": "1",
        }
        with mock.patch.dict(os.environ, environ, clear=True):
            code, stdout, _stderr = invoke(["server", "--check"])

        self.assertEqual(code, 2)
        payload = json.loads(stdout)
        self.assertFalse(payload["ok"])
        self.assertIn("OAuth/tenant", payload["error"])
        self.assertNotIn(SECRET, stdout)

    def test_check_fails_closed_when_remote_ui_store_is_missing(self) -> None:
        environ = {
            "CHANGE_HARNESS_PROVIDERS": "github",
            "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
            "CHANGE_HARNESS_EXPECTED_REPO": "owner/repo",
            "CHANGE_HARNESS_REMOTE_UI": "1",
            "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID": "oauth-client-id",
            "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI": (
                "https://example.test/ui/callback"
            ),
            "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET": (
                "oauth-state-secret-value"
            ),
            "CHANGE_HARNESS_TENANT_ID": "tenant-1",
        }
        with mock.patch.dict(os.environ, environ, clear=True):
            code, stdout, _stderr = invoke(["server", "--check"])

        self.assertEqual(code, 2)
        payload = json.loads(stdout)
        self.assertFalse(payload["ok"])
        self.assertIn("no store is configured", payload["error"])
        self.assertNotIn("oauth-state-secret-value", stdout)

    def test_check_rejects_an_invalid_remote_ui_store_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            environ = {
                "CHANGE_HARNESS_PROVIDERS": "github",
                "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET": SECRET,
                "CHANGE_HARNESS_EXPECTED_REPO": "owner/repo",
                "CHANGE_HARNESS_REMOTE_UI": "1",
                "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID": "oauth-client-id",
                "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI": (
                    "https://example.test/ui/callback"
                ),
                "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET": (
                    "oauth-state-secret-value"
                ),
                "CHANGE_HARNESS_TENANT_ID": "tenant-1",
                "CHANGE_HARNESS_STORE": str(Path(tmp).resolve()),
            }
            with mock.patch.dict(os.environ, environ, clear=True):
                code, stdout, _stderr = invoke(["server", "--check"])

            self.assertEqual(code, 2)
            payload = json.loads(stdout)
            self.assertFalse(payload["ok"])
            self.assertIn("store path", payload["error"])
            self.assertNotIn(str(Path(tmp).resolve()), stdout)

    def test_check_fails_closed_without_a_provider(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            code, stdout, _stderr = invoke(["server", "--check"])

        self.assertEqual(code, 2)
        payload = json.loads(stdout)
        self.assertFalse(payload["ok"])
        self.assertIn("provider", payload["error"])

    def test_check_exits_2_when_control_plane_is_absent(self) -> None:
        with mock.patch.dict(
            sys.modules,
            {"control_plane": None, "control_plane.settings": None},
        ):
            code, stdout, stderr = invoke(["server", "--check"])

        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("change-harness-control-plane[server]", stderr)


class ServerDependencyTests(unittest.TestCase):
    def test_missing_control_plane_exits_2_with_install_hint(self) -> None:
        with mock.patch.dict(
            sys.modules, {"control_plane": None, "control_plane.app": None}
        ):
            code, stdout, stderr = invoke(["server"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn('pip install "change-harness-control-plane[server]"', stderr)
        self.assertNotIn(str(REPO), stderr)
        self.assertNotIn(SECRET, stderr)

    def test_missing_create_app_exits_2_with_install_hint(self) -> None:
        module = fake_app_module(None)
        with mock.patch.dict(
            sys.modules, {"control_plane": types.ModuleType("control_plane"), "control_plane.app": module}
        ):
            code, _stdout, stderr = invoke(["server"])
        self.assertEqual(code, 2)
        self.assertIn("change-harness-control-plane[server]", stderr)

    def test_missing_fastapi_exits_2_with_install_hint(self) -> None:
        module = fake_app_module(lambda: object(), fastapi_available=False)
        with mock.patch.dict(
            sys.modules, {"control_plane": types.ModuleType("control_plane"), "control_plane.app": module}
        ):
            code, _stdout, stderr = invoke(["server"])
        self.assertEqual(code, 2)
        self.assertIn("change-harness-control-plane[server]", stderr)

    def test_factory_import_error_exits_2_with_install_hint(self) -> None:
        def fail() -> object:
            raise ImportError(f"missing fastapi at {PRIVATE_PATH} {SECRET}")

        module = fake_app_module(fail)
        with mock.patch.dict(
            sys.modules,
            {
                "control_plane": types.ModuleType("control_plane"),
                "control_plane.app": module,
            },
        ):
            code, _stdout, stderr = invoke(["server"])
        self.assertEqual(code, 2)
        self.assertIn("change-harness-control-plane[server]", stderr)
        self.assertNotIn(SECRET, stderr)
        self.assertNotIn(PRIVATE_PATH, stderr)

    def test_missing_uvicorn_exits_2_with_install_hint(self) -> None:
        module = fake_app_module(lambda: object())
        with mock.patch.dict(
            sys.modules,
            {
                "control_plane": types.ModuleType("control_plane"),
                "control_plane.app": module,
                "uvicorn": None,
            },
        ):
            code, _stdout, stderr = invoke(["server"])
        self.assertEqual(code, 2)
        self.assertIn("change-harness-control-plane[server]", stderr)


class ServerRunTests(unittest.TestCase):
    def run_with_fakes(
        self,
        argv: list[str],
        *,
        app_factory: object | None = None,
    ) -> tuple[int, str, str, list[tuple[object, dict[str, object]]]]:
        app = object()
        calls: list[tuple[object, dict[str, object]]] = []
        factory = (lambda: app) if app_factory is None else app_factory
        fake_app = fake_app_module(factory)
        fake_uvicorn = types.ModuleType("uvicorn")

        def run(target: object, **kwargs: object) -> None:
            calls.append((target, kwargs))

        fake_uvicorn.run = run  # type: ignore[attr-defined]
        with mock.patch.dict(
            sys.modules,
            {
                "control_plane": types.ModuleType("control_plane"),
                "control_plane.app": fake_app,
                "uvicorn": fake_uvicorn,
            },
        ):
            code, stdout, stderr = invoke(argv)
        return code, stdout, stderr, calls

    def test_successful_run_passes_host_and_port_to_uvicorn(self) -> None:
        code, stdout, stderr, calls = self.run_with_fakes(
            ["server", "--host", "127.0.0.2", "--port", "9999"]
        )
        self.assertEqual((code, stdout, stderr), (0, "", ""))
        self.assertEqual(len(calls), 1)
        target, kwargs = calls[0]
        self.assertIsInstance(target, object)
        self.assertEqual(kwargs, {"host": "127.0.0.2", "port": 9999, "reload": False})

    def test_reload_uses_the_import_string_factory(self) -> None:
        code, stdout, stderr, calls = self.run_with_fakes(["server", "--reload"])
        self.assertEqual((code, stdout, stderr), (0, "", ""))
        self.assertEqual(len(calls), 1)
        target, kwargs = calls[0]
        self.assertEqual(target, "control_plane.app:create_app")
        self.assertEqual(kwargs["factory"], True)
        self.assertEqual(kwargs["reload"], True)
        self.assertEqual(kwargs["host"], "127.0.0.1")
        self.assertEqual(kwargs["port"], 8765)

    def test_startup_failure_does_not_echo_secrets_or_paths(self) -> None:
        def fail() -> object:
            raise RuntimeError(f"boom {SECRET} at {PRIVATE_PATH}")

        code, stdout, stderr, calls = self.run_with_fakes(["server"], app_factory=fail)
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertEqual(calls, [])
        self.assertNotIn(SECRET, stderr)
        self.assertNotIn(PRIVATE_PATH, stderr)
        self.assertNotIn(str(REPO), stderr)
        self.assertIn("could not be created", stderr)

    def test_existing_version_command_works_without_server_dependencies(self) -> None:
        with mock.patch.dict(
            sys.modules, {"control_plane": None, "control_plane.app": None, "uvicorn": None}
        ):
            code, stdout, stderr = invoke(["version"])
        self.assertEqual((code, stderr), (0, ""))
        self.assertEqual(stdout.strip(), __version__)


if __name__ == "__main__":
    unittest.main()
