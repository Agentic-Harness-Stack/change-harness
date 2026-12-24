from __future__ import annotations

import importlib
import json
import sys
import unittest
from urllib.parse import urlsplit

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

clients = importlib.import_module("control_plane.clients")
worker_module = importlib.import_module("control_plane.gerrit_worker")
service_module = importlib.import_module("control_plane.service")
settings_module = importlib.import_module("control_plane.settings")
gerrit_forge = importlib.import_module("change_harness.hosts.gerrit_forge")
gerrit_events = importlib.import_module("change_harness.hosts.gerrit_events")
gerrit_observation = importlib.import_module("change_harness.hosts.gerrit")
host_contract = importlib.import_module("change_harness.host_contract")

Decision = host_contract.Decision
HostEvent = host_contract.HostEvent
Settings = settings_module.Settings
ControlPlaneService = service_module.ControlPlaneService
GerritForge = gerrit_forge.GerritForge
GerritForgeError = gerrit_forge.GerritForgeError
GerritEventStore = gerrit_events.GerritEventStore
GerritApiTransport = worker_module.GerritApiTransport
GerritPollingWorker = worker_module.GerritPollingWorker

PROJECT = "team/project"
ORIGIN = "https://gerrit.example.test"
API = f"{ORIGIN}/a"
BASE = "a" * 40
HEAD = "b" * 40
OLD = "c" * 40
NEW = "d" * 40
CHANGE_ID = "I" + "1" * 40
USERNAME = "change-harness-bot"
PASSWORD = "gerrit-password-marker"


def json_response(payload: object, status: int = 200) -> clients.Response:
    return clients.Response(
        status=status,
        body=(")]}'\n" + json.dumps(payload)).encode("utf-8"),
    )


def change_payload(
    *,
    revision: str = HEAD,
    requirements: list[dict[str, str]] | None = None,
    topic: str | None = None,
    work_in_progress: bool | None = None,
    is_private: bool | None = None,
    status: str = "NEW",
) -> dict[str, object]:
    payload: dict[str, object] = {
        "number": 42,
        "project": PROJECT,
        "branch": "main",
        "status": status,
        "subject": "fixture",
        "change_id": CHANGE_ID,
        "owner": {"username": "author"},
        "current_revision": revision,
        "revisions": {
            revision: {
                "_number": 2,
                "ref": "refs/changes/42/42/2",
                "commit": {"parents": [{"commit": BASE}]},
            }
        },
        "labels": {"Verified": {"value": 0}},
        "submit_requirements": (
            [{"name": "Verified"}]
            if requirements is None
            else requirements
        ),
    }
    if topic is not None:
        payload["topic"] = topic
    if work_in_progress is not None:
        payload["work_in_progress"] = work_in_progress
    if is_private is not None:
        payload["is_private"] = is_private
    return payload


class RouteTransport:
    def __init__(
        self,
        payload: dict[str, object],
        *,
        checks_available: bool = False,
    ) -> None:
        self.payload = payload
        self.checks_available = checks_available
        self.published_check_state: str | None = None
        self.checker_uuid = "change-harness:verdict"
        self.related_numbers = [42]
        self.branch_head = BASE
        self.calls: list[tuple[str, str]] = []

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> clients.Response:
        path = urlsplit(url).path
        self.calls.append((method, path))
        if method != "GET":
            return json_response({"error": "read only"}, status=405)
        if path == "/a/changes/":
            return json_response([self.payload])
        if path == "/a/changes/42":
            return json_response(self.payload)
        if path == "/a/accounts/self":
            return json_response({"_account_id": 1001, "username": USERNAME})
        if path == "/a/config/server/version":
            return json_response("3.9.0")
        if path == "/a/projects/team%2Fproject/config":
            return json_response({"submit_type": "MERGE_IF_NECESSARY"})
        if path == "/a/projects/team%2Fproject/labels/":
            return json_response({"Verified": {}})
        if path == "/a/projects/team%2Fproject/branches/main":
            return json_response({"revision": self.branch_head})
        if path == f"/a/changes/42/revisions/{HEAD}/related":
            return json_response(
                {
                    "changes": [
                        {
                            "project": PROJECT,
                            "_change_number": number,
                        }
                        for number in self.related_numbers
                    ]
                }
            )
        if path == f"/a/changes/42/revisions/{HEAD}/checks":
            if not self.checks_available:
                return json_response({"error": "not found"}, status=404)
            if self.published_check_state is None:
                return json_response([])
            return json_response(
                [
                    {
                        "checker_uuid": self.checker_uuid,
                        "state": self.published_check_state,
                    }
                ]
            )
        return json_response({"error": "not found"}, status=404)


class FakeHostClient:
    def __init__(self, *, apply_effects: bool = True) -> None:
        self.calls: list[dict[str, object]] = []
        self.transport: RouteTransport | None = None
        self.apply_effects = apply_effects

    def set_verified_label(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        username: str,
        http_password: str,
    ) -> object:
        self.calls.append(
            {
                "method": "set_verified_label",
                "event": event,
                "decision": decision,
                "username": username,
                "http_password": http_password,
            }
        )
        if self.apply_effects and self.transport is not None:
            labels = self.transport.payload["labels"]
            assert isinstance(labels, dict)
            verified = labels["Verified"]
            assert isinstance(verified, dict)
            verified["value"] = 1 if decision.verdict == "pass" else -1
        return clients.Response(status=200)

    def set_gerrit_check(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        username: str,
        http_password: str,
        checker_uuid: str,
    ) -> object:
        self.calls.append(
            {
                "method": "set_gerrit_check",
                "event": event,
                "decision": decision,
                "username": username,
                "http_password": http_password,
                "checker_uuid": checker_uuid,
            }
        )
        if self.apply_effects and self.transport is not None:
            self.transport.published_check_state = (
                "SUCCESSFUL" if decision.verdict == "pass" else "FAILED"
            )
        return clients.Response(status=200)


class Gate:
    def __init__(self, verdict: str = "pass") -> None:
        self.verdict = verdict
        self.calls: list[HostEvent] = []

    def __call__(self, event: HostEvent, default: Decision) -> Decision:
        self.calls.append(event)
        return Decision(verdict=self.verdict, risk="R0")


def make_settings(*, checker_uuid: str | None = None) -> Settings:
    return Settings(
        providers=("gerrit",),
        expected_project=PROJECT,
        gerrit_username=USERNAME,
        gerrit_http_password=PASSWORD,
        gerrit_base_url=ORIGIN,
        gerrit_checker_uuid=checker_uuid,
    )


def make_worker(
    *,
    payload: dict[str, object] | None = None,
    checks_available: bool = False,
    reconciler: object | None = None,
    checker_uuid: str | None = None,
) -> tuple[GerritPollingWorker, FakeHostClient, Gate, RouteTransport]:
    transport = RouteTransport(
        change_payload() if payload is None else payload,
        checks_available=checks_available,
    )
    forge = GerritForge(
        GerritApiTransport(transport),
        PROJECT,
        ORIGIN,
        username=USERNAME,
        http_password=PASSWORD,
        checker_uuid=checker_uuid,
    )
    store = GerritEventStore(":memory:")
    host = FakeHostClient()
    host.transport = transport
    gate = Gate()
    settings = make_settings(checker_uuid=checker_uuid)
    service = ControlPlaneService(settings, gate=gate, host_client=host)
    worker = GerritPollingWorker(
        settings,
        service,
        forge=forge,
        store=store,
        reconciler=reconciler,  # type: ignore[arg-type]
    )
    return worker, host, gate, transport


class WorkerTests(unittest.TestCase):
    def test_poll_publishes_once_for_current_verified_change(self) -> None:
        worker, host, gate, transport = make_worker()
        first = worker.poll_once()
        second = worker.poll_once()
        worker.close()

        self.assertTrue(first["ok"])
        self.assertEqual(first["published"], 1)
        self.assertEqual(second["published"], 0)
        self.assertEqual(len(gate.calls), 1)
        self.assertEqual(len(host.calls), 1)
        call = host.calls[0]
        self.assertEqual(call["method"], "set_verified_label")
        self.assertEqual(call["username"], USERNAME)
        self.assertEqual(call["decision"].verdict, "pass")
        self.assertEqual(call["event"].change_id, "42")
        self.assertEqual(call["event"].actor, "author")
        self.assertTrue(all(method == "GET" for method, _ in transport.calls))
        self.assertNotIn(PASSWORD, json.dumps(first))
        self.assertTrue(first["verdict_only"])

    def test_checks_surface_publishes_with_configured_checker(self) -> None:
        payload = change_payload(
            requirements=[{"name": "checks~change-harness/verdict"}]
        )
        checker = "change-harness:verdict"
        worker, host, gate, _ = make_worker(
            payload=payload,
            checks_available=True,
            checker_uuid=checker,
        )
        report = worker.poll_once()
        worker.close()

        self.assertEqual(report["published"], 1)
        self.assertEqual(report["verification_failed"], 0)
        self.assertEqual(len(gate.calls), 1)
        call = host.calls[0]
        self.assertEqual(call["method"], "set_gerrit_check")
        self.assertEqual(call["checker_uuid"], checker)
        self.assertEqual(call["decision"].verdict, "pass")

    def test_write_after_read_mismatch_is_reported(self) -> None:
        worker, host, gate, _ = make_worker()
        host.apply_effects = False
        report = worker.poll_once()
        worker.close()

        self.assertEqual(report["published"], 0)
        self.assertEqual(report["verification_failed"], 1)
        self.assertIn(
            "publication verification failed",
            report["results"][0]["detail"],
        )

    def test_checks_surface_without_matching_checker_blocks(self) -> None:
        payload = change_payload(
            requirements=[{"name": "checks~change-harness/verdict"}]
        )
        worker, host, gate, _ = make_worker(
            payload=payload,
            checks_available=True,
        )
        report = worker.poll_once()
        worker.close()

        self.assertEqual(report["published"], 0)
        self.assertEqual(report["blocked"], 1)
        self.assertEqual(len(gate.calls), 0)
        self.assertEqual(len(host.calls), 0)
        self.assertIn("checker UUID", report["results"][0]["detail"])

    def test_missing_submit_requirement_blocks_without_write(self) -> None:
        payload = change_payload(requirements=[])
        worker, host, gate, _ = make_worker(payload=payload)
        report = worker.poll_once()
        worker.close()

        self.assertEqual(report["published"], 0)
        self.assertEqual(report["blocked"], 1)
        self.assertEqual(len(gate.calls), 0)
        self.assertEqual(len(host.calls), 0)
        self.assertIn("submit requirement", report["results"][0]["detail"])

    def test_topic_change_is_blocked_without_write(self) -> None:
        worker, host, gate, _ = make_worker(
            payload=change_payload(topic="feature-x")
        )
        report = worker.poll_once()
        worker.close()

        self.assertEqual(report["published"], 0)
        self.assertEqual(report["blocked"], 1)
        self.assertEqual(len(gate.calls), 0)
        self.assertEqual(len(host.calls), 0)
        self.assertIn("topic/relation-chain", report["results"][0]["detail"])

    def test_work_in_progress_and_private_and_non_new_are_skipped(self) -> None:
        for payload, expected in (
            (change_payload(work_in_progress=True), "work-in-progress"),
            (change_payload(is_private=True), "private"),
            (change_payload(status="ABANDONED"), "not NEW"),
        ):
            with self.subTest(expected=expected):
                worker, host, gate, _ = make_worker(payload=payload)
                report = worker.poll_once()
                worker.close()
                self.assertEqual(report["published"], 0)
                self.assertEqual(report["skipped"], 1)
                self.assertEqual(len(gate.calls), 0)
                self.assertEqual(len(host.calls), 0)
                self.assertIn(expected, report["results"][0]["detail"])

    def test_stale_target_base_is_blocked_without_write(self) -> None:
        worker, host, gate, transport = make_worker()
        transport.branch_head = NEW
        report = worker.poll_once()
        worker.close()

        self.assertEqual(report["published"], 0)
        self.assertEqual(report["blocked"], 1)
        self.assertEqual(len(gate.calls), 0)
        self.assertEqual(len(host.calls), 0)
        self.assertIn("target branch advanced", report["results"][0]["detail"])

    def test_relation_chain_is_blocked_without_write(self) -> None:
        worker, host, gate, transport = make_worker()
        transport.related_numbers = [42, 43]
        report = worker.poll_once()
        worker.close()

        self.assertEqual(report["published"], 0)
        self.assertEqual(report["blocked"], 1)
        self.assertEqual(len(gate.calls), 0)
        self.assertEqual(len(host.calls), 0)
        self.assertIn("relation chain", report["results"][0]["detail"])

    def test_poll_forever_runs_bounded_iterations_and_reports_errors(self) -> None:
        worker, host, gate, transport = make_worker()
        sleeps: list[float] = []
        seen: list[dict[str, object]] = []

        reports = worker.poll_forever(
            interval_seconds=0.25,
            max_iterations=2,
            on_report=seen.append,
            sleep=sleeps.append,
        )
        worker.close()

        self.assertEqual(len(reports), 2)
        self.assertEqual(len(seen), 2)
        self.assertEqual(sleeps, [0.25])
        self.assertEqual(len(host.calls), 1)
        with self.assertRaises(ValueError):
            worker.poll_forever(interval_seconds=0, max_iterations=1)
        with self.assertRaises(ValueError):
            worker.poll_forever(max_iterations=0)

    def test_stale_observation_is_skipped_without_gate_or_write(self) -> None:
        class StubReconciler:
            def poll_open_changes(self, *, limit: int = 100):
                return (
                    gerrit_observation.GerritObservation(
                        kind="patchset-created",
                        project=PROJECT,
                        raw_digest="sha256:" + "1" * 64,
                        change_number=42,
                        change_id=CHANGE_ID,
                        branch="main",
                        patchset=2,
                        revision=OLD,
                        base_sha=BASE,
                        actor="author",
                    ),
                )

        worker, host, gate, _ = make_worker(reconciler=StubReconciler())
        report = worker.poll_once()
        worker.close()

        self.assertEqual(report["published"], 0)
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(len(gate.calls), 0)
        self.assertEqual(len(host.calls), 0)
        self.assertIn("no longer current", report["results"][0]["detail"])


class TransportTests(unittest.TestCase):
    def test_non_success_status_is_reported_without_body(self) -> None:
        class ErrorTransport:
            def request(self, *args: object, **kwargs: object) -> clients.Response:
                return clients.Response(status=401, body=b"secret body")

        transport = GerritApiTransport(ErrorTransport())
        with self.assertRaises(GerritForgeError) as caught:
            transport.get_json(f"{API}/accounts/self", "bot", "secret")
        self.assertEqual(caught.exception.status, 401)
        self.assertNotIn("secret body", str(caught.exception))

    def test_worker_requires_service_and_settings(self) -> None:
        with self.assertRaises(TypeError):
            GerritPollingWorker(make_settings(), object())  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
