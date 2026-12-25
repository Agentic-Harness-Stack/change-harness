from __future__ import annotations

import importlib
import io
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

stream_source = importlib.import_module("control_plane.gerrit_stream_source")
worker_main = importlib.import_module("control_plane.gerrit_worker_main")
worker_module = importlib.import_module("control_plane.gerrit_worker")
settings_module = importlib.import_module("control_plane.settings")
gerrit_stream = importlib.import_module("change_harness.hosts.gerrit_stream")
gerrit_adapter = importlib.import_module("change_harness.hosts.gerrit")
gerrit_events = importlib.import_module("change_harness.hosts.gerrit_events")

GerritStreamSourceError = stream_source.GerritStreamSourceError
build_ssh_stream_command = stream_source.build_ssh_stream_command
run_ssh_stream_loop = stream_source.run_ssh_stream_loop
GerritStreamParser = gerrit_stream.GerritStreamParser
GerritHostAdapter = gerrit_adapter.GerritHostAdapter
GerritEventStore = gerrit_events.GerritEventStore
GerritPollingWorker = worker_module.GerritPollingWorker
Settings = settings_module.Settings

PROJECT = "team/project"
BASE = "a" * 40
HEAD = "b" * 40
CHANGE_ID = "I" + "1" * 40


def line(event_type: str = "patchset-created", change_number: int = 42) -> bytes:
    import json

    return (
        json.dumps(
            {
                "type": event_type,
                "change": {
                    "id": f"{PROJECT}~main~{CHANGE_ID}",
                    "number": change_number,
                    "project": PROJECT,
                    "branch": "main",
                    "owner": {"username": "author"},
                },
                "patchSet": {
                    "number": 2,
                    "revision": HEAD,
                    "ref": "refs/changes/42/42/2",
                    "parents": [BASE],
                    "uploader": {"username": "author"},
                },
            }
        )
        + "\n"
    ).encode("utf-8")


class StubWorker(GerritPollingWorker):
    def __init__(self) -> None:
        self.calls: list[object] = []

    def handle_observation(self, observation: object) -> dict[str, object]:
        self.calls.append(observation)
        return {"schema": "change-harness/gerrit-worker/v0.1", "published": 1}


class FakeStdout:
    def __init__(self, data: bytes) -> None:
        self._stream = io.BytesIO(data)

    def readline(self, size: int = -1) -> bytes:
        return self._stream.readline(size)

    def close(self) -> None:
        self._stream.close()


class FakeProcess:
    def __init__(self, data: bytes) -> None:
        self.stdout = FakeStdout(data)
        self.terminated = False

    def poll(self) -> int:
        return 0

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: float | None = None) -> int:
        return 0


class CommandTests(unittest.TestCase):
    def test_builds_strict_non_interactive_ssh_command(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            known = Path(directory) / "known_hosts"
            identity = Path(directory) / "id_ed25519"
            known.write_text("host key", encoding="utf-8")
            identity.write_text("key", encoding="utf-8")
            command = build_ssh_stream_command(
                host="gerrit.example.test",
                user="change-harness-bot",
                known_hosts=known,
                port=29418,
                identity=identity,
            )
        self.assertEqual(command[0], "ssh")
        self.assertIn("BatchMode=yes", command)
        self.assertIn("StrictHostKeyChecking=yes", command)
        self.assertIn(f"UserKnownHostsFile={known}", command)
        self.assertIn("IdentitiesOnly=yes", command)
        self.assertIn("-i", command)
        self.assertEqual(
            command[-3:], ("change-harness-bot@gerrit.example.test", "gerrit", "stream-events")
        )
        self.assertNotIn("PasswordAuthentication", " ".join(command))

    def test_rejects_unsafe_command_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            known = Path(directory) / "known_hosts"
            known.write_text("x", encoding="utf-8")
            bad_kwargs = (
                {"host": "-bad", "user": "bot", "known_hosts": known},
                {"host": "host with space", "user": "bot", "known_hosts": known},
                {"host": "gerrit.example", "user": "-bot", "known_hosts": known},
                {"host": "gerrit.example", "user": "bot", "known_hosts": "relative"},
                {"host": "gerrit.example", "user": "bot", "known_hosts": known, "port": 0},
            )
            for kwargs in bad_kwargs:
                with self.subTest(kwargs=kwargs):
                    with self.assertRaises(GerritStreamSourceError):
                        build_ssh_stream_command(**kwargs)

    def test_settings_require_ssh_host_user_and_known_hosts(self) -> None:
        settings = Settings()
        with self.assertRaises(GerritStreamSourceError):
            stream_source.ssh_source_command_from_settings(settings)


class LoopTests(unittest.TestCase):
    def test_stream_loop_feeds_parser_and_worker_and_stops(self) -> None:
        store = GerritEventStore(":memory:")
        parser = GerritStreamParser(
            GerritHostAdapter(expected_project=PROJECT), store
        )
        worker = StubWorker()
        emitted: list[dict[str, object]] = []
        stop = threading.Event()
        with tempfile.TemporaryDirectory() as directory:
            known = Path(directory) / "known_hosts"
            known.write_text("x", encoding="utf-8")
            command = build_ssh_stream_command(
                host="gerrit.example.test",
                user="bot",
                known_hosts=known,
            )
            data = (
                line("patchset-created")
                + line("patchset-created")
                + b"not-json\n"
                + line("comment-added")
            )
            sessions = run_ssh_stream_loop(
                command,
                parser,
                worker,
                stop_event=stop,
                emit=emitted.append,
                on_connect=lambda: {"ok": True},
                process_factory=lambda *a, **k: FakeProcess(data),
                reconnect_delay=0.01,
                max_sessions=1,
            )
        store.close()

        self.assertEqual(sessions, 1)
        self.assertEqual(len(worker.calls), 1)
        self.assertTrue(any("reconcile" in item for item in emitted))
        self.assertTrue(
            any(item.get("published") == 1 for item in emitted)
        )
        self.assertTrue(
            any("not valid UTF-8 JSON" in str(item.get("stream_error", "")) for item in emitted)
        )

    def test_process_failure_emits_safe_error_and_honors_session_cap(self) -> None:
        store = GerritEventStore(":memory:")
        parser = GerritStreamParser(
            GerritHostAdapter(expected_project=PROJECT), store
        )
        worker = StubWorker()
        emitted: list[dict[str, object]] = []
        with tempfile.TemporaryDirectory() as directory:
            known = Path(directory) / "known_hosts"
            known.write_text("x", encoding="utf-8")
            command = build_ssh_stream_command(
                host="gerrit.example.test", user="bot", known_hosts=known
            )

            def fail(*args: object, **kwargs: object) -> object:
                raise OSError("ssh missing")

            sessions = run_ssh_stream_loop(
                command,
                parser,
                worker,
                stop_event=threading.Event(),
                emit=emitted.append,
                process_factory=fail,
                reconnect_delay=0,
                max_sessions=1,
            )
        store.close()
        self.assertEqual(sessions, 1)
        self.assertEqual(
            emitted,
            [
                {
                    "schema": "change-harness/gerrit-stream-source/v0.1",
                    "stream_error": "SSH stream session failed",
                }
            ],
        )

    def test_loop_validates_types_and_command_files(self) -> None:
        store = GerritEventStore(":memory:")
        parser = GerritStreamParser(
            GerritHostAdapter(expected_project=PROJECT), store
        )
        worker = StubWorker()
        with self.assertRaises(TypeError):
            run_ssh_stream_loop(
                ("ssh",), object(), worker, stop_event=threading.Event(), emit=lambda x: None
            )  # type: ignore[arg-type]
        with self.assertRaises(GerritStreamSourceError):
            run_ssh_stream_loop(
                ("ssh", "-p", "29418", "host", "gerrit", "stream-events"),
                parser,
                worker,
                stop_event=threading.Event(),
                emit=lambda x: None,
            )
        store.close()


class StreamMainTests(unittest.TestCase):
    def test_missing_ssh_settings_fail_closed(self) -> None:
        env = {
            "CHANGE_HARNESS_PROVIDERS": "gerrit",
            "CHANGE_HARNESS_EXPECTED_PROJECT": PROJECT,
            "CHANGE_HARNESS_GERRIT_BASE_URL": "https://gerrit.example.test",
            "CHANGE_HARNESS_GERRIT_USERNAME": "bot",
            "CHANGE_HARNESS_GERRIT_HTTP_PASSWORD": "secret",
            "CHANGE_HARNESS_GERRIT_STATE": "/tmp/events.sqlite",
        }

        class Worker:
            store = object()

            def close(self) -> None:
                return

        stderr = io.StringIO()
        with mock.patch.object(
            worker_main,
            "stream_source_from_settings",
            side_effect=GerritStreamSourceError("missing ssh"),
        ), mock.patch.object(sys, "stderr", stderr):
            code = worker_main.main(
                ["--gate-module", "x:y", "--source", "stream", "--once"],
                gate_loader=lambda spec: (lambda event, default: None),
                worker_builder=lambda settings, gate: Worker(),
                environ=env,
                stream=io.StringIO(),
                install_signal_handlers=False,
            )
        self.assertEqual(code, 1)
        self.assertIn("missing ssh", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
