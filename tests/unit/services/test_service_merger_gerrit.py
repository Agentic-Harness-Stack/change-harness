"""Tests for the opt-in Gerrit merger host and principal provenance gate."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = repo_root()
MERGER_SRC = ROOT / "services" / "merger" / "src"
if str(MERGER_SRC) not in sys.path:
    sys.path.insert(0, str(MERGER_SRC))

merger = importlib.import_module("merger")
gerrit_merger = importlib.import_module("merger.gerrit")

BASE = "1" * 40
HEAD = "2" * 40
TREE = "3" * 40
LANDED = "4" * 40
LANDED_TREE = "5" * 40
POLICY = "sha256:" + "6" * 64
PERMIT = "sha256:" + "7" * 64
CHECK = "change-harness/verdict"
REPO = "team/project"
CHANGE = "42"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
PRINCIPAL = "gerrit:1001"


def target(**overrides: object) -> object:
    values = {
        "provider": "gerrit",
        "repo": REPO,
        "change_id": CHANGE,
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "policy_digest": POLICY,
        "check_name": CHECK,
    }
    values.update(overrides)
    return merger.MergeTarget(**values)


def state(**overrides: object) -> object:
    values = {
        "consumed": True,
        "verdict": "PASS",
        "repo": REPO,
        "change_id": CHANGE,
        "base_sha": BASE,
        "head_sha": HEAD,
        "result_tree_sha": TREE,
        "policy_digest": POLICY,
        "expires_at": NOW + timedelta(hours=1),
        "permit_digest": PERMIT,
        "permit_id": "permit-1",
        "signature_verified": True,
        "adjudicator_principal": PRINCIPAL,
    }
    values.update(overrides)
    return merger.PermitState(**values)


class FakeVerifier:
    def __init__(self, value: object | None = None) -> None:
        self.value = state() if value is None else value

    def verify(self, permit: object, target: object, now: object) -> object:
        return self.value


class FakeTransport:
    def __init__(self) -> None:
        self.status = "NEW"
        self.branch_head = BASE
        self.submitted = False
        self.get_calls: list[tuple[str, str | None, str | None]] = []
        self.post_calls: list[tuple[str, str | None, str | None, dict[str, object]]] = []
        self.fail_submit = False

    def get_json(
        self, url: str, username: str | None, http_password: str | None
    ) -> object:
        self.get_calls.append((url, username, http_password))
        if url == (
            "https://gerrit.example.test/a/changes/42?"
            "o=CURRENT_REVISION&o=CURRENT_COMMIT"
        ):
            return {
                "number": 42,
                "project": REPO,
                "branch": "main",
                "status": self.status,
                "current_revision": HEAD,
                "revisions": {
                    HEAD: {
                        "_number": 2,
                        "ref": "refs/changes/42/42/2",
                        "commit": {"parents": [{"commit": BASE}]},
                    }
                },
            }
        if url == (
            "https://gerrit.example.test/a/projects/team%2Fproject"
            f"/commits/{HEAD}"
        ):
            return {"commit": HEAD, "tree": {"sha": TREE}}
        if url == (
            "https://gerrit.example.test/a/projects/team%2Fproject"
            f"/commits/{LANDED}"
        ):
            return {"commit": LANDED, "tree": {"sha": LANDED_TREE}}
        if url == (
            "https://gerrit.example.test/a/projects/team%2Fproject"
            "/branches/main"
        ):
            return {"revision": self.branch_head}
        raise AssertionError(f"unexpected GET {url}")

    def post_json(
        self,
        url: str,
        username: str | None,
        http_password: str | None,
        payload: dict[str, object],
    ) -> object:
        self.post_calls.append((url, username, http_password, dict(payload)))
        if self.fail_submit:
            raise RuntimeError("submit failed")
        self.submitted = True
        self.status = "MERGED"
        self.branch_head = LANDED
        return {"status": "MERGED"}


def make_host(transport: FakeTransport) -> object:
    return gerrit_merger.GerritSubmitHost(
        transport,
        REPO,
        "https://gerrit.example.test",
        username="merger-bot",
        http_password="merger-secret",
    )


class GerritMergerHostTests(unittest.TestCase):
    def test_current_change_reads_patchset_base_and_tree(self) -> None:
        transport = FakeTransport()
        host = make_host(transport)
        current = host.current_change(target())
        self.assertEqual(current.base_sha, BASE)
        self.assertEqual(current.head_sha, HEAD)
        self.assertEqual(current.tree_sha, TREE)
        self.assertTrue(all(call[1] == "merger-bot" for call in transport.get_calls))

    def test_current_change_uses_tree_resolver_when_rest_commit_omits_tree(self) -> None:
        transport = FakeTransport()
        original_get = transport.get_json

        def get_without_tree(url, username, http_password):
            payload = original_get(url, username, http_password)
            if isinstance(payload, dict) and "tree" in payload:
                return {"commit": payload["commit"]}
            return payload

        transport.get_json = get_without_tree  # type: ignore[method-assign]
        host = gerrit_merger.GerritSubmitHost(
            transport,
            REPO,
            "https://gerrit.example.test",
            username="merger-bot",
            http_password="merger-secret",
            tree_resolver=lambda sha: TREE,
        )
        current = host.current_change(target())
        self.assertEqual(current.tree_sha, TREE)

    def test_merge_submits_with_wait_and_re_reads_landed_branch(self) -> None:
        transport = FakeTransport()
        host = make_host(transport)
        result = host.merge(target(), expected_head=HEAD)

        self.assertEqual(result["sha"], LANDED)
        self.assertEqual(result["tree_sha"], LANDED_TREE)
        self.assertEqual(result["status"], "MERGED")
        self.assertEqual(len(transport.post_calls), 1)
        url, username, password, payload = transport.post_calls[0]
        self.assertEqual(
            url, "https://gerrit.example.test/a/changes/42/submit"
        )
        self.assertEqual(username, "merger-bot")
        self.assertEqual(password, "merger-secret")
        self.assertEqual(payload, {"wait_for_merge": True})
        self.assertNotIn("on_behalf_of", payload)

    def test_submit_failure_and_invalid_project_fail_closed(self) -> None:
        transport = FakeTransport()
        transport.fail_submit = True
        host = make_host(transport)
        with self.assertRaises(gerrit_merger.GerritMergerHostError):
            host.merge(target(), expected_head=HEAD)
        with self.assertRaises(gerrit_merger.GerritMergerHostError):
            host.current_change(target(repo="other/project"))
        with self.assertRaises(gerrit_merger.GerritMergerHostError):
            host.current_change(target(change_id="I-not-numeric"))

    def test_non_merged_status_after_submit_is_rejected(self) -> None:
        transport = FakeTransport()

        def post(*args: object) -> object:
            return {"status": "NEW"}

        transport.post_json = post  # type: ignore[method-assign]
        host = make_host(transport)
        with self.assertRaises(gerrit_merger.GerritMergerHostError):
            host.merge(target(), expected_head=HEAD)

    def test_constructor_rejects_credentials_in_url_and_path(self) -> None:
        transport = FakeTransport()
        for base_url in (
            "https://user:pass@gerrit.example.test",
            "https://gerrit.example.test/gitweb",
            "ftp://gerrit.example.test",
        ):
            with self.subTest(base_url=base_url):
                with self.assertRaises(gerrit_merger.GerritMergerHostError):
                    gerrit_merger.GerritSubmitHost(
                        transport,
                        REPO,
                        base_url,
                        username="merger-bot",
                        http_password="secret",
                    )


class GerritMergerProvenanceTests(unittest.TestCase):
    def test_gerrit_merge_requires_matching_configured_principal(self) -> None:
        transport = FakeTransport()
        host = make_host(transport)
        subject = merger.Merger(
            host,
            FakeVerifier(),
            expected_adjudicator_principal=PRINCIPAL,
        )
        outcome = subject.merge(
            merger.MergeRequest(
                target=target(), permit={"id": "permit-1"}, now=NOW
            )
        )
        self.assertTrue(outcome.merged)
        self.assertEqual(outcome.merge_commit_sha, LANDED)
        self.assertTrue(transport.submitted)

    def test_gerrit_refuses_missing_configured_or_permit_principal(self) -> None:
        cases = (
            (None, PRINCIPAL, "adjudicator_principal_missing"),
            (PRINCIPAL, "", "permit_adjudicator_principal_missing"),
            (PRINCIPAL, "gerrit:9999", "permit_adjudicator_principal_mismatch"),
        )
        for configured, permit_principal, expected_error in cases:
            with self.subTest(expected_error=expected_error):
                transport = FakeTransport()
                host = make_host(transport)
                subject = merger.Merger(
                    host,
                    FakeVerifier(state(adjudicator_principal=permit_principal)),
                    expected_adjudicator_principal=configured,
                )
                outcome = subject.merge(
                    merger.MergeRequest(
                        target=target(),
                        permit={"id": "permit-1"},
                        now=NOW,
                    )
                )
                self.assertFalse(outcome.merged)
                self.assertEqual(outcome.error, expected_error)
                self.assertEqual(transport.post_calls, [])

    def test_gerrit_still_requires_signed_permit(self) -> None:
        transport = FakeTransport()
        subject = merger.Merger(
            make_host(transport),
            FakeVerifier(state(signature_verified=False)),
            expected_adjudicator_principal=PRINCIPAL,
        )
        outcome = subject.merge(
            merger.MergeRequest(
                target=target(), permit={"id": "permit-1"}, now=NOW
            )
        )
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_signature_not_verified")
        self.assertEqual(transport.post_calls, [])

    def test_gitlab_requires_permit_principal(self) -> None:
        transport = FakeTransport()
        subject = merger.Merger(
            make_host(transport),
            FakeVerifier(state(adjudicator_principal="")),
            expected_adjudicator_principal=PRINCIPAL,
        )
        outcome = subject.merge(
            merger.MergeRequest(
                target=target(provider="gitlab"),
                permit={"id": "permit-1"},
                now=NOW,
            )
        )
        self.assertFalse(outcome.merged)
        self.assertEqual(
            outcome.error, "permit_adjudicator_principal_missing"
        )

    def test_verify_state_cli_accepts_gerrit_principal(self) -> None:
        document = {
            "target": target().to_dict(),
            "state": {
                "consumed": True,
                "verdict": "PASS",
                "repo": REPO,
                "change_id": CHANGE,
                "base_sha": BASE,
                "head_sha": HEAD,
                "result_tree_sha": TREE,
                "policy_digest": POLICY,
                "expires_at": (NOW + timedelta(hours=1)).isoformat(),
                "permit_digest": PERMIT,
                "permit_id": "permit-1",
                "signature_verified": True,
                "adjudicator_principal": PRINCIPAL,
            },
            "now": NOW.isoformat(),
        }
        main = importlib.import_module("merger.__main__").main
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            self.assertEqual(
                main(
                    [
                        "--verify-state",
                        str(path),
                        "--expected-adjudicator-principal",
                        PRINCIPAL,
                    ]
                ),
                0,
            )
            self.assertEqual(
                main(
                    [
                        "--verify-state",
                        str(path),
                        "--expected-adjudicator-principal",
                        "gerrit:9999",
                    ]
                ),
                1,
            )


if __name__ == "__main__":
    unittest.main()
