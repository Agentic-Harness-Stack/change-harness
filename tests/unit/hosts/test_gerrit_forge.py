from __future__ import annotations

import unittest
from collections.abc import Mapping
from typing import Any

from change_harness.gerrit_forge import (
    GerritForge,
    GerritForgeError,
    decode_json_response,
    strip_xssi,
)
from change_harness.forge import ChangeRef, ForgePort

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
OTHER = "d" * 40
PROJECT = "team/project"
ENCODED_PROJECT = "team%2Fproject"
ORIGIN = "https://gerrit.example.test"
API = f"{ORIGIN}/a"
CHANGE = 42
CHANGE_URL = (
    f"{API}/changes/{CHANGE}?o=CURRENT_REVISION&o=CURRENT_COMMIT&o=LABELS"
    "&o=SUBMIT_REQUIREMENTS&o=DETAILED_ACCOUNTS"
)
ACCOUNT_URL = f"{API}/accounts/self"
VERSION_URL = f"{API}/config/server/version"
CONFIG_URL = f"{API}/projects/{ENCODED_PROJECT}/config"
LABELS_URL = f"{API}/projects/{ENCODED_PROJECT}/labels/"
BRANCH_URL = f"{API}/projects/{ENCODED_PROJECT}/branches/main"
CHECKS_URL = f"{API}/changes/{CHANGE}/revisions/{HEAD}/checks"


def change_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "number": CHANGE,
        "project": PROJECT,
        "branch": "main",
        "status": "NEW",
        "subject": "Support private Gerrit",
        "change_id": "I" + "1" * 40,
        "current_revision": HEAD,
        "revisions": {
            HEAD: {
                "_number": 3,
                "ref": "refs/changes/42/42/3",
                "commit": {"parents": [{"commit": BASE}]},
            }
        },
        "labels": {"Verified": {"value": 1}},
        "submit_requirements": [{"name": "Verified"}],
    }
    payload.update(overrides)
    return payload


class FakeTransport:
    def __init__(
        self,
        responses: Mapping[str, Any] | None = None,
        *,
        errors: Mapping[str, Exception] | None = None,
    ) -> None:
        self.responses = dict(responses or {})
        self.errors = dict(errors or {})
        self.calls: list[tuple[str, str | None, str | None]] = []

    def get_json(
        self,
        url: str,
        username: str | None,
        http_password: str | None,
    ) -> Any:
        self.calls.append((url, username, http_password))
        if url in self.errors:
            raise self.errors[url]
        if url not in self.responses:
            raise AssertionError(f"unexpected GET {url}")
        return self.responses[url]


class MappingTests(unittest.TestCase):
    def test_maps_change_patchset_and_parent_onto_forge_port(self) -> None:
        transport = FakeTransport({CHANGE_URL: change_payload()})
        forge = GerritForge(
            transport,
            PROJECT,
            ORIGIN,
            username="bot",
            http_password="secret",
        )

        ref = forge.get_change(str(CHANGE))

        self.assertEqual(ref.provider, "gerrit")
        self.assertEqual(ref.repository, PROJECT)
        self.assertEqual(ref.change_id, str(CHANGE))
        self.assertEqual(ref.base_sha, BASE)
        self.assertEqual(ref.head_sha, HEAD)
        self.assertEqual(ref.merge_ref, "refs/changes/42/42/3")
        self.assertEqual(ref.metadata["patchset"], 3)
        self.assertEqual(ref.metadata["branch"], "main")
        self.assertEqual(ref.metadata["change_id"], "I" + "1" * 40)
        self.assertEqual(ref.metadata["submit_requirements"], [{"name": "Verified"}])
        self.assertEqual(
            transport.calls,
            [(CHANGE_URL, "bot", "secret")],
        )
        self.assertIsInstance(forge, ForgePort)
        self.assertEqual(forge.merge_ref(ref), "refs/changes/42/42/3")

    def test_rejects_project_mismatch_and_malformed_sha(self) -> None:
        for payload in (
            change_payload(project="other/project"),
            change_payload(number=43),
            change_payload(current_revision="bad"),
            change_payload(revisions={}),
            change_payload(
                revisions={
                    HEAD: {
                        "_number": 3,
                        "ref": "refs/changes/42/42/3",
                        "commit": {"parents": []},
                    }
                }
            ),
        ):
            with self.subTest(payload=payload):
                transport = FakeTransport({CHANGE_URL: payload})
                forge = GerritForge(transport, PROJECT, ORIGIN)
                with self.assertRaises(GerritForgeError):
                    forge.get_change(str(CHANGE))

    def test_related_changes_exclude_self_and_other_projects(self) -> None:
        related_url = f"{API}/changes/{CHANGE}/revisions/{HEAD}/related"
        transport = FakeTransport(
            {
                related_url: {
                    "changes": [
                        {"project": PROJECT, "_change_number": CHANGE},
                        {"project": PROJECT, "_change_number": 43},
                        {"project": PROJECT, "_change_number": 43},
                        {"project": "other/project", "_change_number": 44},
                        {"project": PROJECT},
                    ]
                }
            }
        )
        forge = GerritForge(transport, PROJECT, ORIGIN)

        self.assertEqual(
            forge.get_related_change_numbers(str(CHANGE), HEAD), (43,)
        )

    def test_branch_and_project_paths_are_encoded(self) -> None:
        transport = FakeTransport({BRANCH_URL: {"revision": HEAD}})
        forge = GerritForge(transport, PROJECT, ORIGIN)

        self.assertEqual(forge.get_branch_head("main"), HEAD)
        self.assertEqual(transport.calls[0][0], BRANCH_URL)
        with self.assertRaises(GerritForgeError):
            forge.get_branch_head("../bad")

    def test_commit_lookup_returns_tree_and_parents(self) -> None:
        commit_url = (
            f"{API}/projects/{ENCODED_PROJECT}/commits/{HEAD}"
        )
        transport = FakeTransport(
            {
                commit_url: {
                    "commit": HEAD,
                    "tree": {"sha": TREE},
                    "parents": [{"commit": BASE}],
                }
            }
        )
        forge = GerritForge(transport, PROJECT, ORIGIN)
        ref = ChangeRef(
            provider="gerrit",
            repository=PROJECT,
            change_id=str(CHANGE),
            base_sha=BASE,
            head_sha=HEAD,
            merge_ref="refs/changes/42/42/3",
        )

        commits = forge.fetch_commits(ref)
        self.assertEqual(commits[0].sha, HEAD)
        self.assertEqual(commits[0].tree_sha, TREE)
        self.assertEqual(commits[0].parents, (BASE,))


class CapabilityTests(unittest.TestCase):
    def _transport(
        self,
        *,
        payload: Mapping[str, Any] | None = None,
        checks: Any = None,
        checks_error: Exception | None = None,
    ) -> FakeTransport:
        responses: dict[str, Any] = {
            ACCOUNT_URL: {"_account_id": 1001, "username": "change-harness-bot"},
            VERSION_URL: "3.9.0",
            CONFIG_URL: {"submit_type": "MERGE_IF_NECESSARY"},
            LABELS_URL: {"Verified": {"values": {"+1": "pass"}}},
            CHANGE_URL: dict(payload or change_payload()),
            BRANCH_URL: {"revision": HEAD},
        }
        errors: dict[str, Exception] = {}
        if checks_error is not None:
            errors[CHECKS_URL] = checks_error
        else:
            responses[CHECKS_URL] = [] if checks is None else checks
        query_url = (
            f"{API}/changes/?q=project%3Ateam%2Fproject+status%3Aopen&n=1"
            "&o=CURRENT_REVISION&o=CURRENT_COMMIT&o=LABELS"
            "&o=SUBMIT_REQUIREMENTS&o=DETAILED_ACCOUNTS"
        )
        responses[query_url] = [dict(payload or change_payload())]
        return FakeTransport(responses, errors=errors)

    def test_label_surface_requires_verified_submit_requirement(self) -> None:
        transport = self._transport(
            checks_error=GerritForgeError("not found", status=404)
        )
        forge = GerritForge(
            transport,
            PROJECT,
            ORIGIN,
            username="bot",
            http_password="secret",
        )

        report = forge.probe_capabilities()

        self.assertEqual(report.account_id, 1001)
        self.assertEqual(report.server_version, "3.9.0")
        self.assertFalse(report.checks_plugin)
        self.assertTrue(report.label_defined)
        self.assertEqual(report.submit_requirements, ("Verified",))
        self.assertTrue(report.label_enforceable)
        self.assertFalse(report.checks_enforceable)
        self.assertEqual(report.recommended_surface, "verified_label")
        self.assertEqual(report.blockers, ())
        self.assertTrue(any("target branch HEAD" in item for item in report.warnings))
        self.assertTrue(
            all(call[0].startswith(ORIGIN + "/a/") for call in transport.calls)
        )

    def test_checks_surface_is_preferred_when_requirement_matches(self) -> None:
        payload = change_payload(
            submit_requirements=[{"name": "checks~change-harness/verdict"}]
        )
        transport = self._transport(payload=payload, checks=[])
        forge = GerritForge(
            transport,
            PROJECT,
            ORIGIN,
            checker_uuid="change-harness:verdict",
        )

        report = forge.probe_capabilities(change_id=str(CHANGE))

        self.assertTrue(report.checks_plugin)
        self.assertTrue(report.checks_enforceable)
        self.assertFalse(report.label_enforceable)
        self.assertEqual(report.checker_uuid, "change-harness:verdict")
        self.assertEqual(report.recommended_surface, "checks")
        self.assertEqual(report.blockers, ())

    def test_checks_requirement_without_checker_uuid_is_not_enforceable(self) -> None:
        payload = change_payload(
            submit_requirements=[{"name": "checks~change-harness/verdict"}]
        )
        transport = self._transport(payload=payload, checks=[])
        forge = GerritForge(transport, PROJECT, ORIGIN)

        report = forge.probe_capabilities(change_id=str(CHANGE))

        self.assertFalse(report.checks_enforceable)
        self.assertEqual(report.recommended_surface, "none")
        self.assertTrue(
            any("checker UUID" in item for item in report.blockers)
        )

    def test_missing_submit_requirement_is_not_enforceable(self) -> None:
        payload = change_payload(submit_requirements=[])
        transport = self._transport(
            payload=payload,
            checks_error=GerritForgeError("not found", status=404),
        )
        forge = GerritForge(transport, PROJECT, ORIGIN)

        report = forge.probe_capabilities(change_id=str(CHANGE))

        self.assertEqual(report.recommended_surface, "none")
        self.assertFalse(report.label_enforceable)
        self.assertFalse(report.checks_enforceable)
        self.assertTrue(any("submit requirement" in item for item in report.blockers))


class ResponseDecodingTests(unittest.TestCase):
    def test_strips_xssi_prefix_from_gerrit_json(self) -> None:
        self.assertEqual(
            decode_json_response(b")]}'\n{\"value\": 1}"),
            {"value": 1},
        )
        self.assertEqual(strip_xssi(")]}'\n[]"), "[]")
        self.assertEqual(strip_xssi("\ufeff)]}'\n[\"ok\"]"), "[\"ok\"]")

    def test_rejects_invalid_payloads(self) -> None:
        for body in (b"{", b"\xff", 7):
            with self.subTest(body=body):
                with self.assertRaises(GerritForgeError):
                    decode_json_response(body)


if __name__ == "__main__":
    unittest.main()
