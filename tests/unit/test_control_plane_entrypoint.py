"""Behavioural tests for the standalone control-plane process entrypoint."""

from __future__ import annotations

import importlib
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SERVICE_SRC = REPO / "services" / "control-plane" / "src"
if str(SERVICE_SRC) not in sys.path:
    sys.path.insert(0, str(SERVICE_SRC))


def _entrypoint():
    return importlib.import_module("control_plane.__main__")


class EntrypointTests(unittest.TestCase):
    def test_defaults_use_factory_mode_on_the_service_app(self) -> None:
        calls: list[tuple[tuple, dict]] = []

        class FakeUvicorn(types.ModuleType):
            def run(self, *args, **kwargs) -> None:
                calls.append((args, kwargs))

        fake = FakeUvicorn("uvicorn")
        env = {"CHANGE_HARNESS_HOST": "0.0.0.0", "CHANGE_HARNESS_PORT": "8765"}
        with mock.patch.dict(sys.modules, {"uvicorn": fake}), mock.patch.dict(
            os.environ, env, clear=False
        ):
            result = _entrypoint().main()

        self.assertEqual(result, 0)
        self.assertEqual(len(calls), 1)
        args, kwargs = calls[0]
        self.assertEqual(args, ("control_plane.api.app:create_app",))
        self.assertEqual(
            kwargs,
            {"factory": True, "host": "0.0.0.0", "port": 8765},
        )

    def test_host_and_port_come_from_the_environment(self) -> None:
        calls: list[dict] = []

        class FakeUvicorn(types.ModuleType):
            def run(self, *args, **kwargs) -> None:
                calls.append(kwargs)

        fake = FakeUvicorn("uvicorn")
        env = {"CHANGE_HARNESS_HOST": "127.0.0.1", "CHANGE_HARNESS_PORT": "9001"}
        with mock.patch.dict(sys.modules, {"uvicorn": fake}), mock.patch.dict(
            os.environ, env, clear=False
        ):
            self.assertEqual(_entrypoint().main(), 0)

        self.assertEqual(calls, [{"factory": True, "host": "127.0.0.1", "port": 9001}])

    def test_invalid_port_fails_before_starting_uvicorn(self) -> None:
        calls: list[dict] = []

        class FakeUvicorn(types.ModuleType):
            def run(self, *args, **kwargs) -> None:
                calls.append(kwargs)

        fake = FakeUvicorn("uvicorn")
        with mock.patch.dict(sys.modules, {"uvicorn": fake}), mock.patch.dict(
            os.environ, {"CHANGE_HARNESS_PORT": "not-a-port"}, clear=False
        ):
            with self.assertRaises(ValueError):
                _entrypoint().main()

        self.assertEqual(calls, [])
