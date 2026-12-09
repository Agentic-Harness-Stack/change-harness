"""Resource resolution for checkout, installed, and frozen layouts.

The frozen branch is the one a CI checkout never takes: PyInstaller exposes the
runtime directory as ``sys._MEIPASS`` while ``__file__`` lives one level deeper
than a checkout's ``src/`` tree. These tests drive that branch in-process so a
broken resolver fails here rather than after a native build.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import cli, resources


class FrozenLayoutTests(unittest.TestCase):
    def test_frozen_root_wins_over_the_checkout_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = root / "payload"
            policy = payload / "policies" / "default.policy.json"
            policy.parent.mkdir(parents=True)
            policy.write_text("{}\n", encoding="utf-8")
            module = root / "payload" / "change_harness" / "policy.py"
            module.parent.mkdir(parents=True)
            module.write_text("", encoding="utf-8")

            with mock.patch.object(resources, "is_frozen", return_value=True), \
                    mock.patch.object(resources.sys, "_MEIPASS", str(payload), create=True):
                found, tried = resources.locate_dir(
                    "policies", module_file=module, marker="default.policy.json"
                )

            self.assertEqual(found, payload / "policies")
            self.assertEqual(tried[0], payload / "policies")

    def test_data_env_override_is_tried_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            override = root / "override"
            (override / "profiles").mkdir(parents=True)
            (override / "profiles" / "change-harness.json").write_text(
                "{}\n", encoding="utf-8"
            )
            module = root / "src" / "change_harness" / "verification.py"
            module.parent.mkdir(parents=True)
            module.write_text("", encoding="utf-8")

            found, tried = resources.locate_dir(
                "profiles",
                module_file=module,
                marker="change-harness.json",
                environ={resources.DATA_ENV: str(override)},
            )

            self.assertEqual(found, override / "profiles")
            self.assertEqual(tried[0], override / "profiles")

    def test_missing_payload_returns_every_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "src" / "change_harness" / "cli.py"
            module.parent.mkdir(parents=True)
            module.write_text("", encoding="utf-8")
            share = root / "share" / "change-harness"
            with mock.patch.object(resources, "is_frozen", return_value=False), \
                    mock.patch.object(resources, "installed_share_root", return_value=share):
                found, tried = resources.locate_dir(
                    "scripts",
                    module_file=module,
                    marker="doctor.py",
                    override=str(root / "override"),
                )

            self.assertIsNone(found)
            self.assertEqual(
                tried,
                [
                    root / "override",
                    root / "scripts",
                    share / "scripts",
                ],
            )

    def test_installed_share_is_the_third_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "Lib" / "site-packages" / "change_harness" / "root_policy.py"
            module.parent.mkdir(parents=True)
            module.write_text("", encoding="utf-8")
            share = root / "share" / "change-harness"
            schema = share / "spec" / "v0.1" / "policy-profile.schema.json"
            schema.parent.mkdir(parents=True)
            schema.write_text("{}\n", encoding="utf-8")

            with mock.patch.object(resources, "is_frozen", return_value=False), \
                    mock.patch.object(resources, "installed_share_root", return_value=share):
                found, _tried = resources.locate_file(
                    "spec/v0.1/policy-profile.schema.json", module_file=module
                )

            self.assertEqual(found, schema)


class PlatformDirectoryTests(unittest.TestCase):
    def test_windows_state_and_config_live_under_localappdata(self) -> None:
        local = r"C:\Users\operator\AppData\Local"
        env = {"LOCALAPPDATA": local}
        state = resources.state_home(env, platform="win32")
        config = resources.config_home(env, platform="win32")
        self.assertTrue(
            state.as_posix().replace("\\", "/").endswith(
                "Users/operator/AppData/Local/change-harness"
            ),
            state,
        )
        self.assertEqual(
            state.as_posix().replace("\\", "/"), config.as_posix().replace("\\", "/")
        )

    def test_windows_without_localappdata_uses_home(self) -> None:
        home = Path.home()
        state = resources.state_home({}, platform="win32")
        self.assertEqual(state, home / "AppData" / "Local" / "change-harness")

    def test_linux_keeps_xdg_locations(self) -> None:
        env = {
            "XDG_STATE_HOME": "/tmp/state",
            "XDG_CONFIG_HOME": "/tmp/config",
        }
        self.assertEqual(
            resources.state_home(env, platform="linux"),
            Path("/tmp/state/change-harness"),
        )
        self.assertEqual(
            resources.config_home(env, platform="linux"),
            Path("/tmp/config/change-harness"),
        )

    def test_explicit_overrides_win(self) -> None:
        env = {
            resources.STATE_ENV: "/tmp/explicit-state",
            resources.CONFIG_ENV: "/tmp/explicit-config",
            "LOCALAPPDATA": r"C:\ignored",
        }
        self.assertEqual(
            resources.state_home(env, platform="win32"), Path("/tmp/explicit-state")
        )
        self.assertEqual(
            resources.config_home(env, platform="win32"), Path("/tmp/explicit-config")
        )

    def test_default_store_is_a_file_under_state(self) -> None:
        env = {resources.STATE_ENV: "/tmp/ch-state"}
        self.assertEqual(
            resources.default_store_path(env),
            Path("/tmp/ch-state/control-plane.sqlite3"),
        )


class NativeStoreDefaultTests(unittest.TestCase):
    def test_frozen_server_sets_a_store_only_when_one_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "state" / "control-plane.sqlite3"
            environ: dict[str, str] = {}
            with mock.patch.object(resources, "is_frozen", return_value=True), \
                    mock.patch.object(resources, "default_store_path", return_value=store):
                self.assertEqual(
                    cli._apply_native_store_default(environ), str(store)
                )
            self.assertEqual(environ["CHANGE_HARNESS_STORE"], str(store))
            self.assertTrue(store.parent.is_dir())

    def test_explicit_store_and_source_mode_are_untouched(self) -> None:
        environ = {"CHANGE_HARNESS_STORE": "/tmp/explicit.sqlite3"}
        with mock.patch.object(resources, "is_frozen", return_value=True), \
                mock.patch.object(resources, "default_store_path") as default:
            self.assertIsNone(cli._apply_native_store_default(environ))
            default.assert_not_called()
        self.assertEqual(environ["CHANGE_HARNESS_STORE"], "/tmp/explicit.sqlite3")

        source_environ: dict[str, str] = {}
        with mock.patch.object(resources, "is_frozen", return_value=False):
            self.assertIsNone(cli._apply_native_store_default(source_environ))
        self.assertEqual(source_environ, {})


if __name__ == "__main__":
    unittest.main()
