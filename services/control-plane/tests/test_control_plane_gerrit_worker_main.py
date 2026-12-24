from __future__ import annotations

import importlib
import io
import json
import sys
import threading
import types
import unittest
from unittest import mock

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

worker_main = importlib.import_module("control_plane.gerrit_worker_main")
settings_module = importlib.import_module("control_plane.settings")

GerritWorkerMainError = worker_main.GerritWorkerMainError
run_worker_loop = worker_main.run_worker_loop
load_gate = worker_main.load_gate
main = worker_main.main
Settings = settings_module.Settings

ENV = {
    "CHANGE_HARNESS_PROVIDERS": "gerrit",
    "CHANGE_HARNESS_EXPECTED_PROJECT": "team/project",
    "CHANGE_HARNESS_GERRIT_BASE_URL": "https://gerrit.example.test",
    "CHANGE_HARNESS_GERRIT_USERNAME": "bot",
    "CHANGE_HARNESS_GERRIT_HTTP_PASSWORD": "secret",
    "CHANGE_HARNESS_GERRIT_STATE": "/tmp/gerrit-events.sqlite",
}


class FakeWorker:
    def __init__(self, stop: threading.Event | None = None) -> None:
        self.calls: list[tuple[int, tuple[str, ...]]] = []
        self.closed = False
        self._stop = stop

    def poll_once(self, *, limit: int, branches: tuple[str, ...]) -> dict[str, object]:
        self.calls.append((limit, branches))
        report: dict[str, object] = {
            "schema": "change-harness/gerrit-worker/v0.1",
            "project": "team/project",
            "published": 0,
            "blocked": 0,
            "skipped": 0,
            "errors": 0,
            "results": [],
            "branch_events": 0,
            "verdict_only": True,
            "ok": True,
        }
        if self._stop is not None:
            self._stop.set()
        return report

    def close(self) -> None:
        self.closed = True


class LoadGateTests(unittest.TestCase):
    def test_loads_callable_from_module_spec(self) -> None:
        module = types.ModuleType("fake_gate_for_worker_test")

        def gate(event: object, default: object) -> None:
            return None

        module.gate = gate  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"fake_gate_for_worker_test": module}):
            loaded = load_gate("fake_gate_for_worker_test:gate")
        self.assertIs(loaded, gate)

    def test_rejects_invalid_gate_specs(self) -> None:
        for spec in ("", "module-only", "bad module:gate", "missing_module:gate"):
            with self.subTest(spec=spec):
                with self.assertRaises(GerritWorkerMainError):
                    load_gate(spec)
        module = types.ModuleType("fake_gate_non_callable")
        module.value = 1  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"fake_gate_non_callable": module}):
            with self.assertRaises(GerritWorkerMainError):
                load_gate("fake_gate_non_callable:value")


class LoopTests(unittest.TestCase):
    def test_loop_stops_when_stop_event_set_during_first_poll(self) -> None:
        stop = threading.Event()
        worker = FakeWorker(stop)
        emitted: list[dict[str, object]] = []

        reports = run_worker_loop(
            worker,
            interval_seconds=60,
            limit=10,
            branches=("main",),
            stop_event=stop,
            emit=emitted.append,
        )

        self.assertEqual(len(reports), 1)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(worker.calls, [(10, ("main",))])

    def test_loop_rejects_invalid_arguments(self) -> None:
        worker = FakeWorker()
        with self.assertRaises(ValueError):
            run_worker_loop(worker, interval_seconds=0, once=True)
        with self.assertRaises(ValueError):
            run_worker_loop(worker, limit=0, once=True)
        with self.assertRaises(ValueError):
            run_worker_loop(worker, branches="main", once=True)  # type: ignore[arg-type]


class MainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.worker = FakeWorker()
        self.gate_calls: list[str] = []

        def gate_loader(spec: str):
            self.gate_calls.append(spec)

            def gate(event: object, default: object) -> None:
                return None

            return gate

        def builder(settings: object, gate: object) -> FakeWorker:
            assert isinstance(settings, Settings)
            assert callable(gate)
            return self.worker

        self.gate_loader = gate_loader
        self.builder = builder

    def test_once_emits_json_report_and_closes_worker(self) -> None:
        output = io.StringIO()
        code = main(
            ["--gate-module", "tests:gate", "--once", "--branch", "main"],
            gate_loader=self.gate_loader,
            worker_builder=self.builder,
            environ=dict(ENV),
            stream=output,
            install_signal_handlers=False,
        )

        self.assertEqual(code, 0)
        self.assertEqual(self.gate_calls, ["tests:gate"])
        self.assertEqual(self.worker.calls, [(100, ("main",))])
        self.assertTrue(self.worker.closed)
        document = json.loads(output.getvalue())
        self.assertEqual(
            document["schema"], "change-harness/gerrit-worker-process/v0.1"
        )
        self.assertTrue(document["report"]["ok"])

    def test_missing_gate_module_fails_closed(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(sys, "stderr", stderr):
            code = main(
                ["--once"],
                gate_loader=self.gate_loader,
                worker_builder=self.builder,
                environ=dict(ENV),
                stream=io.StringIO(),
                install_signal_handlers=False,
            )
        self.assertEqual(code, 2)
        self.assertIn("gate module is required", stderr.getvalue())
        self.assertEqual(self.worker.calls, [])


if __name__ == "__main__":
    unittest.main()
