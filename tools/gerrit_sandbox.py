#!/usr/bin/env python3
"""Offline Gerrit sandbox and evidence matrix.

The tool exercises the real pure Gerrit parser, Forge adapter, capability
probe, fail-closed label map, and event store without opening a socket.  It is
evidence about those components, not a live Gerrit record.

Usage::

    PYTHONPATH=src python3 tools/gerrit_sandbox.py --matrix --json --require-pass
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping
from typing import Any

from change_harness.hosts.host_contract import Decision, HostEvent
from change_harness.hosts.gerrit import (
    CHANGE_ABANDONED,
    GerritHostAdapter,
    GerritWebhookError,
    build_verified_label,
)
from change_harness.hosts.gerrit_events import GerritEventStore
from change_harness.hosts.gerrit_forge import (
    GerritForge,
    GerritForgeError,
    decode_json_response,
)
from change_harness.hosts.gerrit_remote import (
    GerritRemoteError,
    parse_gerrit_remote,
    parse_gitreview,
)

SCHEMA = "change-harness/gerrit-sandbox/v0.1"
PROJECT = "team/project"
TARGET_URL = (
    "https://gerrit.example.test/gitweb?p=team%2Fproject.git;a=summary"
)
ORIGIN = "https://gerrit.example.test"
BASE = "1" * 40
HEAD = "2" * 40
NEW = "3" * 40
TREE = "4" * 40
CHANGE_ID = "I" + "5" * 40
FIXTURE_DIGEST = "sha256:" + "6" * 64
CHANGE_NUMBER = 42


class _FakeTransport:
    def __init__(self, responses: Mapping[str, Any]) -> None:
        self.responses = dict(responses)
        self.calls: list[str] = []

    def get_json(
        self,
        url: str,
        username: str | None,
        http_password: str | None,
    ) -> Any:
        self.calls.append(url.split("?", 1)[0])
        if url in self.responses:
            value = self.responses[url]
        elif url.split("?", 1)[0] in self.responses:
            value = self.responses[url.split("?", 1)[0]]
        else:
            raise GerritForgeError("missing fixture response", status=404)
        if isinstance(value, Exception):
            raise value
        return value


def _payload() -> dict[str, Any]:
    return {
        "type": "patchset-created",
        "change": {
            "id": f"{PROJECT}~main~{CHANGE_ID}",
            "number": CHANGE_NUMBER,
            "project": PROJECT,
            "branch": "main",
            "owner": {"email": "author@example.test"},
        },
        "patchSet": {
            "number": 3,
            "revision": HEAD,
            "ref": "refs/changes/42/42/3",
            "parents": [BASE],
            "uploader": {"username": "author"},
        },
    }


def _change_payload(requirements: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "number": CHANGE_NUMBER,
        "project": PROJECT,
        "branch": "main",
        "status": "NEW",
        "subject": "fixture change",
        "change_id": CHANGE_ID,
        "current_revision": HEAD,
        "revisions": {
            HEAD: {
                "_number": 3,
                "ref": "refs/changes/42/42/3",
                "commit": {"parents": [{"commit": BASE}]},
            }
        },
        "labels": {"Verified": {"value": 0}},
        "submit_requirements": requirements,
    }


def _forge_responses(
    requirements: list[dict[str, str]],
    *,
    checks_available: bool,
) -> dict[str, Any]:
    base = f"{ORIGIN}/a"
    payload = _change_payload(requirements)
    change_url = (
        f"{base}/changes/{CHANGE_NUMBER}?o=CURRENT_REVISION&o=CURRENT_COMMIT"
        "&o=LABELS&o=SUBMIT_REQUIREMENTS&o=DETAILED_ACCOUNTS"
    )
    return {
        f"{base}/accounts/self": {
            "_account_id": 1001,
            "username": "change-harness-bot",
        },
        f"{base}/config/server/version": "3.9.0",
        f"{base}/projects/team%2Fproject/config": {},
        f"{base}/projects/team%2Fproject/labels/": {
            "Verified": {"values": {"+1": "pass"}}
        },
        change_url: payload,
        f"{base}/changes/{CHANGE_NUMBER}/revisions/{HEAD}/checks": (
            [] if checks_available else GerritForgeError("not found", status=404)
        ),
    }


def _label_probe() -> dict[str, Any]:
    transport = _FakeTransport(
        _forge_responses([{"name": "Verified"}], checks_available=False)
    )
    forge = GerritForge(transport, PROJECT, ORIGIN)
    report = forge.probe_capabilities(change_id=str(CHANGE_NUMBER))
    return report.to_dict()


def _checks_probe() -> dict[str, Any]:
    transport = _FakeTransport(
        _forge_responses(
            [{"name": "checks~change-harness/verdict"}],
            checks_available=True,
        )
    )
    forge = GerritForge(
        transport,
        PROJECT,
        ORIGIN,
        checker_uuid="change-harness:verdict",
    )
    report = forge.probe_capabilities(change_id=str(CHANGE_NUMBER))
    return report.to_dict()


def _missing_requirement_probe() -> dict[str, Any]:
    transport = _FakeTransport(
        _forge_responses([], checks_available=False)
    )
    forge = GerritForge(transport, PROJECT, ORIGIN)
    report = forge.probe_capabilities(change_id=str(CHANGE_NUMBER))
    return report.to_dict()


def run_matrix() -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    target = parse_gerrit_remote(TARGET_URL)
    cases.append(
        {
            "id": "target-gitweb-project",
            "ok": target.project == PROJECT
            and target.web_base_url == ORIGIN
            and target.source == "gitweb",
        }
    )
    gitreview = parse_gitreview(
        "[gerrit]\nhost=gerrit.example.test\nproject=team/project.git\n"
    )
    cases.append(
        {
            "id": "gitreview-project",
            "ok": gitreview.project == PROJECT and gitreview.ssh_port == 29418,
        }
    )
    rejected_bad_remote = False
    try:
        parse_gerrit_remote("https://user:secret@gerrit.example.test/team/project")
    except GerritRemoteError:
        rejected_bad_remote = True
    cases.append({"id": "reject-remote-credentials", "ok": rejected_bad_remote})

    adapter = GerritHostAdapter(expected_project=PROJECT)
    observation = adapter.observe({}, json.dumps(_payload()))
    cases.append(
        {
            "id": "observe-patchset",
            "ok": observation.change_number == CHANGE_NUMBER
            and observation.patchset == 3
            and observation.ref == "refs/changes/42/42/3"
            and observation.event_key == f"patchset-created|{PROJECT}|42|3|{HEAD}",
        }
    )
    abandoned = _payload()
    abandoned["type"] = CHANGE_ABANDONED
    abandoned["abandoner"] = {"username": "maintainer"}
    abandoned["patchSet"] = {"number": 3, "revision": HEAD}
    lifecycle = adapter.observe({}, json.dumps(abandoned))
    cases.append(
        {
            "id": "observe-lifecycle",
            "ok": lifecycle.kind == CHANGE_ABANDONED
            and lifecycle.actor == "maintainer",
        }
    )
    wrong_project = _payload()
    wrong_project["change"]["project"] = "other/project"
    rejected_project = False
    try:
        adapter.observe({}, json.dumps(wrong_project))
    except GerritWebhookError:
        rejected_project = True
    cases.append({"id": "reject-project-mismatch", "ok": rejected_project})

    event = HostEvent(
        provider="gerrit",
        repo=PROJECT,
        change_id=CHANGE_ID,
        base_sha=BASE,
        head_sha=HEAD,
        actor="author",
        raw_digest=FIXTURE_DIGEST,
    )
    label_payload = build_verified_label(
        event, Decision(verdict="unknown", risk="R2")
    )
    cases.append(
        {
            "id": "unknown-blocks",
            "ok": label_payload["labels"]["Verified"] == "-1",
        }
    )

    with GerritEventStore() as store:
        once = store.record(observation, observed_at="2026-01-01T00:00:00Z")
        twice = store.record(observation, observed_at="2026-01-01T00:00:01Z")
    cases.append({"id": "durable-dedupe", "ok": once and not twice})

    label_report = _label_probe()
    cases.append(
        {
            "id": "capability-verified-label",
            "ok": label_report["recommended_surface"] == "verified_label"
            and label_report["label_enforceable"] is True
            and label_report["blockers"] == [],
        }
    )
    checks_report = _checks_probe()
    cases.append(
        {
            "id": "capability-checks",
            "ok": checks_report["recommended_surface"] == "checks"
            and checks_report["checks_enforceable"] is True,
        }
    )
    missing_report = _missing_requirement_probe()
    cases.append(
        {
            "id": "capability-not-enforceable",
            "ok": missing_report["recommended_surface"] == "none"
            and bool(missing_report["blockers"]),
        }
    )
    decoded = decode_json_response(b")]}'\n{\"ok\": true}")
    cases.append({"id": "xssi-prefix", "ok": decoded == {"ok": True}})

    cases.sort(key=lambda item: str(item["id"]))
    digest_material = json.dumps(
        cases, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return {
        "schema": SCHEMA,
        "read_only": True,
        "cases": cases,
        "passed": all(item["ok"] for item in cases),
        "matrix_digest": "sha256:" + hashlib.sha256(digest_material).hexdigest(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline Gerrit sandbox evidence matrix"
    )
    parser.add_argument("--matrix", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--require-pass", action="store_true")
    args = parser.parse_args(argv)
    if not args.matrix:
        parser.error("--matrix is required")
    report = run_matrix()
    print(json.dumps(report, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
    if args.require_pass and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
