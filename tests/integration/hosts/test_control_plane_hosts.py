from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import hashlib
import hmac
import importlib
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = repo_root()
SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

host_contract = importlib.import_module("change_harness.host_contract")
webhook = importlib.import_module("change_harness.hosts.webhook")
github = importlib.import_module("change_harness.hosts.github")
gitlab = importlib.import_module("change_harness.hosts.gitlab")
gerrit = importlib.import_module("change_harness.hosts.gerrit")

HostEvent = host_contract.HostEvent
Decision = host_contract.Decision
CHECK_NAME = host_contract.CHECK_NAME
body_digest = host_contract.body_digest
decision_external_id = host_contract.decision_external_id
document_digest = host_contract.document_digest

SECRET = "github-webhook-secret-value"
TOKEN = "gitlab-webhook-token-value"
BASE = "a" * 40
HEAD = "b" * 40
OTHER = "c" * 40
DIGEST = "sha256:" + "d" * 64
REPO = "owner/repo"
PROJECT = "group/subgroup/project"
CHANGE_ID = "I" + "3" * 40


def json_body(payload: object) -> bytes:
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def github_signature(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(
        secret.encode("utf-8"), body, hashlib.sha256
    ).hexdigest()


def github_headers(
    body: bytes,
    *,
    event: str = "pull_request",
    signature: str | None = None,
) -> dict[str, str]:
    return {
        "X-Hub-Signature-256": (
            github_signature(body) if signature is None else signature
        ),
        "X-GitHub-Event": event,
    }


def pull_request_payload() -> dict[str, object]:
    return {
        "action": "opened",
        "number": 7,
        "repository": {"full_name": REPO},
        "pull_request": {
            "number": 7,
            "base": {"sha": BASE, "repo": {"full_name": REPO}},
            "head": {"sha": HEAD},
            "user": {"login": "author"},
            "labels": [
                {"name": "ready"},
                {"name": "gate"},
                {"name": "ready"},
            ],
        },
        "sender": {"login": "author"},
    }


def merge_group_payload(
    head_ref: str = (
        f"refs/heads/gh-readonly-queue/main/pr-7-{HEAD}"
    ),
    base_ref: str | None = "refs/heads/main",
) -> dict[str, object]:
    group: dict[str, object] = {
        "head_ref": head_ref,
        "base_sha": BASE,
        "head_sha": HEAD,
    }
    if base_ref is not None:
        group["base_ref"] = base_ref
    return {
        "action": "checks_requested",
        "merge_group": group,
        "repository": {"full_name": REPO},
        "sender": {"login": "queue[bot]"},
    }


def merge_request_payload() -> dict[str, object]:
    return {
        "object_kind": "merge_request",
        "user": {"username": "alice"},
        "project": {"path_with_namespace": PROJECT},
        "object_attributes": {
            "iid": 42,
            "action": "open",
            "diff_refs": {
                "base_sha": BASE,
                "head_sha": HEAD,
                "start_sha": BASE,
            },
            "last_commit": {"id": HEAD},
            "labels": [{"title": "ignored"}],
        },
        "labels": [{"title": "ready"}, {"title": "gate"}, {"title": "ready"}],
    }


def gitlab_headers(token: str = TOKEN) -> dict[str, str]:
    return {
        "X-Gitlab-Token": token,
        "X-Gitlab-Event": "Merge Request Hook",
    }


def patchset_payload() -> dict[str, object]:
    return {
        "type": "patchset-created",
        "change": {
            "id": f"team/project~main~{CHANGE_ID}",
            "project": "team/project",
            "branch": "main",
            "owner": {"username": "owner"},
        },
        "patchSet": {
            "number": 2,
            "revision": HEAD,
            "parents": [BASE],
            "uploader": {"email": "alice@example.com"},
        },
    }


def make_event(
    provider: str = "github",
    *,
    repo: str = REPO,
    labels: tuple[str, ...] = (),
) -> HostEvent:
    return HostEvent(
        provider=provider,
        repo=repo,
        change_id="42",
        base_sha=BASE,
        head_sha=HEAD,
        actor="alice",
        raw_digest=DIGEST,
        labels=labels,
    )


class GitHubWebhookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = github.GitHubHostAdapter(
            SECRET, expected_repo=REPO
        )

    def test_parses_pull_request_to_host_event(self) -> None:
        body = json_body(pull_request_payload())

        event = self.adapter.parse_event(github_headers(body), body)

        self.assertEqual(
            event,
            HostEvent(
                provider="github",
                repo=REPO,
                change_id="7",
                base_sha=BASE,
                head_sha=HEAD,
                actor="author",
                raw_digest=body_digest(body),
                labels=("ready", "gate"),
            ),
        )

    def test_header_lookup_is_case_insensitive(self) -> None:
        body = json_body(pull_request_payload())
        headers = {
            "x-hub-signature-256": github_signature(body),
            "x-github-event": "pull_request",
        }

        event = self.adapter.parse_event(headers, body)

        self.assertEqual(event.change_id, "7")

    def test_rejects_bad_signature(self) -> None:
        body = json_body(pull_request_payload())
        for signature in (
            github_signature(body, "wrong-secret"),
            "sha1=" + "0" * 40,
            "sha256=" + "0" * 64,
            "sha256=not-hex",
            "",
        ):
            with self.subTest(signature=signature):
                with self.assertRaises(webhook.WebhookVerificationError) as caught:
                    self.adapter.parse_event(
                        github_headers(body, signature=signature), body
                    )
                self.assertNotIn(SECRET, str(caught.exception))

    def test_rejects_missing_signature_and_event_headers(self) -> None:
        body = json_body(pull_request_payload())
        with self.assertRaises(webhook.WebhookVerificationError):
            self.adapter.parse_event({}, body)
        with self.assertRaises(github.GitHubWebhookError):
            self.adapter.parse_event(
                {"X-Hub-Signature-256": github_signature(body)}, body
            )

    def test_rejects_unsupported_event(self) -> None:
        body = json_body({"action": "opened"})
        with self.assertRaises(github.GitHubWebhookError):
            self.adapter.parse_event(
                github_headers(body, event="issues"), body
            )

    def test_rejects_malformed_payloads(self) -> None:
        cases: list[tuple[bytes, str]] = [
            (b"{", "pull_request"),
            (b"[]", "pull_request"),
            (json_body({"action": "opened"}), "pull_request"),
        ]
        for body, event in cases:
            with self.subTest(body=body):
                with self.assertRaises(github.GitHubWebhookError):
                    self.adapter.parse_event(
                        github_headers(body, event=event), body
                    )

    def test_rejects_invalid_numbers_shas_actors_and_labels(self) -> None:
        payloads: list[dict[str, object]] = []
        payload = pull_request_payload()
        payload["pull_request"]["number"] = 0  # type: ignore[index]
        payloads.append(payload)
        payload = pull_request_payload()
        payload["pull_request"]["head"]["sha"] = OTHER[:-1]  # type: ignore[index]
        payloads.append(payload)
        payload = pull_request_payload()
        del payload["sender"]
        del payload["pull_request"]["user"]  # type: ignore[index]
        payloads.append(payload)
        payload = pull_request_payload()
        payload["pull_request"]["labels"] = "ready"  # type: ignore[index]
        payloads.append(payload)
        payload = pull_request_payload()
        payload["pull_request"]["base"]["repo"]["full_name"] = "other/repo"  # type: ignore[index]
        payloads.append(payload)
        payload = pull_request_payload()
        payload["repository"]["full_name"] = "owner"  # type: ignore[index]
        payloads.append(payload)
        for payload in payloads:
            body = json_body(payload)
            with self.subTest(payload=payload):
                with self.assertRaises(github.GitHubWebhookError):
                    self.adapter.parse_event(github_headers(body), body)

    def test_rejects_unexpected_repository(self) -> None:
        adapter = github.GitHubHostAdapter(SECRET, expected_repo="other/repo")
        body = json_body(pull_request_payload())
        with self.assertRaises(github.GitHubWebhookError):
            adapter.parse_event(github_headers(body), body)

    def test_parses_merge_group_minimally(self) -> None:
        body = json_body(merge_group_payload())
        event = self.adapter.parse_event(
            github_headers(body, event="merge_group"), body
        )
        self.assertEqual(event.provider, "github")
        self.assertEqual(event.change_id, "7")
        self.assertEqual(event.base_sha, BASE)
        self.assertEqual(event.head_sha, HEAD)
        self.assertEqual(event.actor, "queue[bot]")
        self.assertEqual(event.labels, ())
        self.assertEqual(event.raw_digest, body_digest(body))

        nested = json_body(
            merge_group_payload(
                (
                    "refs/heads/gh-readonly-queue/release/1.0/"
                    f"pr-7-{HEAD}"
                ),
                base_ref="refs/heads/release/1.0",
            )
        )
        event = self.adapter.parse_event(
            github_headers(nested, event="merge_group"), nested
        )
        self.assertEqual(event.change_id, "7")

    def test_rejects_malformed_merge_group_refs(self) -> None:
        head_refs = (
            "refs/heads/gh-readonly-queue/main/batch-1",
            "refs/heads/gh-readonly-queue/main/pr-7-nothex",
            "refs/heads/gh-readonly-queue/main/pr-0-" + HEAD,
            "refs/heads/gh-readonly-queue/../main/pr-7-" + HEAD,
            "refs/heads/gh-readonly-queue//pr-7-" + HEAD,
        )
        for head_ref in head_refs:
            body = json_body(merge_group_payload(head_ref))
            with self.subTest(head_ref=head_ref):
                with self.assertRaises(github.GitHubWebhookError):
                    self.adapter.parse_event(
                        github_headers(body, event="merge_group"), body
                    )

    def test_rejects_mismatched_merge_group_base_ref(self) -> None:
        body = json_body(
            merge_group_payload(base_ref="refs/heads/other")
        )
        with self.assertRaises(github.GitHubWebhookError):
            self.adapter.parse_event(
                github_headers(body, event="merge_group"), body
            )

    def test_builds_deterministic_check_run_payloads(self) -> None:
        event = make_event()
        decision = Decision(
            verdict="pass",
            risk="R0",
            reasons=("policy passed",),
            evidence_digests=(DIGEST,),
        )

        payload = self.adapter.build_check_run(event, decision)

        self.assertEqual(
            payload,
            {
                "name": CHECK_NAME,
                "head_sha": HEAD,
                "status": "completed",
                "conclusion": "success",
                "external_id": decision_external_id(event, decision),
                "output": {
                    "title": f"{CHECK_NAME}: pass",
                    "summary": (
                        "verdict: pass\n"
                        "risk: R0\n"
                        f"repo: {REPO}\n"
                        f"base: {BASE}\n"
                        f"head: {HEAD}\n"
                        "reasons: policy passed\n"
                        f"evidence: {DIGEST}"
                    ),
                },
            },
        )
        self.assertEqual(payload, self.adapter.build_status(event, decision))
        self.assertEqual(
            payload, self.adapter.build_check_run(event, decision)
        )

        conclusions = {
            "fail": "failure",
            "unknown": "action_required",
        }
        for verdict, conclusion in conclusions.items():
            with self.subTest(verdict=verdict):
                payload = self.adapter.build_check_run(
                    event, Decision(verdict=verdict, risk="C0")
                )
                self.assertEqual(payload["conclusion"], conclusion)
        unknown = self.adapter.build_check_run(
            event, Decision(verdict="unknown", risk="C0")
        )
        self.assertNotIn(
            unknown["conclusion"],
            {"success", "neutral", "skipped"},
        )

    def test_rejects_wrong_provider_for_check_run(self) -> None:
        with self.assertRaises(github.GitHubWebhookError):
            self.adapter.build_check_run(
                make_event("gitlab"), Decision(verdict="pass", risk="R0")
            )

    def test_module_level_entry_points(self) -> None:
        body = json_body(pull_request_payload())
        event = github.parse_event(
            github_headers(body), body, SECRET, expected_repo=REPO
        )
        self.assertEqual(
            event, self.adapter.parse_event(github_headers(body), body)
        )
        decision = Decision(verdict="pass", risk="R0")
        self.assertEqual(
            github.build_check_run(event, decision),
            self.adapter.build_check_run(event, decision),
        )

    def test_check_payload_does_not_leak_secret_or_local_paths(self) -> None:
        payload = pull_request_payload()
        payload["pull_request"]["labels"] = [  # type: ignore[index]
            {"name": "/home/alice/private"}
        ]
        body = json_body(payload)
        event = self.adapter.parse_event(github_headers(body), body)
        decision = Decision(verdict="pass", risk="R0")

        rendered = json.dumps(
            self.adapter.build_check_run(event, decision), sort_keys=True
        )

        self.assertNotIn(SECRET, rendered)
        self.assertNotIn("/home/alice/private", rendered)
        self.assertNotIn(event.raw_digest, rendered)
        self.assertNotIn(SECRET, repr(self.adapter))


class GitLabWebhookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = gitlab.GitLabHostAdapter(
            TOKEN, expected_project=PROJECT
        )

    def test_parses_merge_request_to_host_event(self) -> None:
        body = json_body(merge_request_payload())

        event = self.adapter.parse_event(gitlab_headers(), body)

        self.assertEqual(
            event,
            HostEvent(
                provider="gitlab",
                repo=PROJECT,
                change_id="42",
                base_sha=BASE,
                head_sha=HEAD,
                actor="alice",
                raw_digest=body_digest(body),
                labels=("ready", "gate"),
            ),
        )

    def test_accepts_open_and_update_actions(self) -> None:
        for action in ("open", "update", "Update"):
            with self.subTest(action=action):
                payload = merge_request_payload()
                payload["object_attributes"]["action"] = action  # type: ignore[index]
                body = json_body(payload)
                event = self.adapter.parse_event(gitlab_headers(), body)
                self.assertEqual(event.change_id, "42")
                self.assertEqual(event.head_sha, HEAD)

    def test_header_lookup_is_case_insensitive(self) -> None:
        body = json_body(merge_request_payload())
        headers = {
            "x-gitlab-token": TOKEN,
            "x-gitlab-event": "Merge Request Hook",
        }
        self.assertEqual(
            self.adapter.parse_event(headers, body).change_id, "42"
        )

    def test_rejects_bad_token(self) -> None:
        body = json_body(merge_request_payload())
        for token in ("wrong-token", ""):
            with self.subTest(token=token):
                with self.assertRaises(webhook.WebhookVerificationError) as caught:
                    self.adapter.parse_event(gitlab_headers(token), body)
                self.assertNotIn(TOKEN, str(caught.exception))
        with self.assertRaises(webhook.WebhookVerificationError):
            self.adapter.parse_event(
                {"X-Gitlab-Event": "Merge Request Hook"}, body
            )

    def test_rejects_unsupported_or_malformed_events(self) -> None:
        body = json_body(merge_request_payload())
        with self.assertRaises(gitlab.GitLabWebhookError):
            self.adapter.parse_event(
                {
                    "X-Gitlab-Token": TOKEN,
                    "X-Gitlab-Event": "Push Hook",
                },
                body,
            )
        for body in (b"{", b"[]"):
            with self.subTest(body=body):
                with self.assertRaises(gitlab.GitLabWebhookError):
                    self.adapter.parse_event(gitlab_headers(), body)

    def test_rejects_invalid_payload_fields(self) -> None:
        payloads: list[dict[str, object]] = []
        payload = merge_request_payload()
        payload["object_kind"] = "push"
        payloads.append(payload)
        payload = merge_request_payload()
        payload["project"]["path_with_namespace"] = "other/project"  # type: ignore[index]
        payloads.append(payload)
        payload = merge_request_payload()
        payload["project"]["path_with_namespace"] = "project"  # type: ignore[index]
        payloads.append(payload)
        payload = merge_request_payload()
        payload["object_attributes"]["iid"] = 0  # type: ignore[index]
        payloads.append(payload)
        payload = merge_request_payload()
        del payload["object_attributes"]["action"]  # type: ignore[index]
        payloads.append(payload)
        for action in ("merge", "close", "approved", "reopen", 1):
            payload = merge_request_payload()
            payload["object_attributes"]["action"] = action  # type: ignore[index]
            payloads.append(payload)
        payload = merge_request_payload()
        payload["object_attributes"]["iid"] = "42"  # type: ignore[index]
        payloads.append(payload)
        payload = merge_request_payload()
        payload["object_attributes"]["iid"] = -1  # type: ignore[index]
        payloads.append(payload)
        payload = merge_request_payload()
        payload["object_attributes"]["iid"] = True  # type: ignore[index]
        payloads.append(payload)
        payload = merge_request_payload()
        del payload["object_attributes"]["diff_refs"]  # type: ignore[index]
        payloads.append(payload)
        payload = merge_request_payload()
        payload["object_attributes"]["diff_refs"]["head_sha"] = "bad"  # type: ignore[index]
        payloads.append(payload)
        payload = merge_request_payload()
        payload["object_attributes"]["last_commit"]["id"] = OTHER  # type: ignore[index]
        payloads.append(payload)
        payload = merge_request_payload()
        del payload["user"]
        payloads.append(payload)
        payload = merge_request_payload()
        payload["labels"] = "ready"
        payloads.append(payload)
        for payload in payloads:
            body = json_body(payload)
            with self.subTest(payload=payload):
                with self.assertRaises(gitlab.GitLabWebhookError):
                    self.adapter.parse_event(gitlab_headers(), body)

    def test_rejects_unexpected_project(self) -> None:
        adapter = gitlab.GitLabHostAdapter(
            TOKEN, expected_project="other/project"
        )
        body = json_body(merge_request_payload())
        with self.assertRaises(gitlab.GitLabWebhookError):
            adapter.parse_event(gitlab_headers(), body)

    def test_builds_deterministic_commit_status_payloads(self) -> None:
        event = make_event("gitlab", repo=PROJECT)
        decision = Decision(
            verdict="pass", risk="R0", reasons=("policy passed",)
        )

        payload = self.adapter.build_commit_status(event, decision)

        self.assertEqual(
            payload,
            {
                "name": CHECK_NAME,
                "state": "success",
                "sha": HEAD,
                "target_url": f"/{PROJECT}/-/merge_requests/42",
                "description": (
                    f"pass (R0) {decision_external_id(event, decision)}: "
                    "policy passed"
                ),
            },
        )
        self.assertEqual(payload, self.adapter.build_status(event, decision))
        self.assertEqual(
            payload, self.adapter.build_commit_status(event, decision)
        )

        states = {"fail": "failed", "unknown": "failed"}
        for verdict, state in states.items():
            with self.subTest(verdict=verdict):
                payload = self.adapter.build_commit_status(
                    event, Decision(verdict=verdict, risk="R1")
                )
                self.assertEqual(payload["state"], state)
                self.assertNotEqual(payload["state"], "success")

    def test_target_url_can_be_overridden(self) -> None:
        event = make_event("gitlab", repo=PROJECT)
        decision = Decision(verdict="pass", risk="R0")

        payload = self.adapter.build_commit_status(
            event,
            decision,
            target_url="https://ci.example.test/verdict/42",
        )

        self.assertEqual(
            payload["target_url"], "https://ci.example.test/verdict/42"
        )
        adapter = gitlab.GitLabHostAdapter(
            TOKEN,
            expected_project=PROJECT,
            target_url="https://ci.example.test/fixed",
        )
        self.assertEqual(
            adapter.build_commit_status(event, decision)["target_url"],
            "https://ci.example.test/fixed",
        )
        for bad in (
            "javascript:alert(1)",
            "//evil.example/path",
            "relative/path",
            "/path with space",
            "https://user:pass@ci.example/path",
        ):
            with self.subTest(target_url=bad):
                with self.assertRaises(gitlab.GitLabWebhookError):
                    self.adapter.build_commit_status(
                        event, decision, target_url=bad
                    )

    def test_rejects_wrong_provider_for_status(self) -> None:
        with self.assertRaises(gitlab.GitLabWebhookError):
            self.adapter.build_commit_status(
                make_event("github"), Decision(verdict="pass", risk="R0")
            )

    def test_module_level_entry_points(self) -> None:
        body = json_body(merge_request_payload())
        event = gitlab.parse_event(
            gitlab_headers(), body, TOKEN, expected_project=PROJECT
        )
        self.assertEqual(
            event, self.adapter.parse_event(gitlab_headers(), body)
        )
        decision = Decision(verdict="fail", risk="R1")
        self.assertEqual(
            gitlab.build_commit_status(event, decision),
            self.adapter.build_commit_status(event, decision),
        )

    def test_status_payload_does_not_leak_secret_or_local_paths(self) -> None:
        payload = merge_request_payload()
        payload["labels"] = [{"title": "/home/alice/private"}]
        body = json_body(payload)
        event = self.adapter.parse_event(gitlab_headers(), body)
        decision = Decision(verdict="pass", risk="R0")

        rendered = json.dumps(
            self.adapter.build_commit_status(event, decision), sort_keys=True
        )

        self.assertNotIn(TOKEN, rendered)
        self.assertNotIn("/home/alice/private", rendered)
        self.assertNotIn(event.raw_digest, rendered)
        self.assertNotIn(TOKEN, repr(self.adapter))


class GitLabAdapterTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        templates = ROOT / "templates" / "hosts" / "gitlab"
        cls.template = (templates / "gitlab-ci.yml").read_text(
            encoding="utf-8"
        )
        cls.readme = (templates / "README.md").read_text(encoding="utf-8")

    def test_template_is_not_active_gitlab_configuration(self) -> None:
        lowered = self.template.lower()
        self.assertIn("template only", lowered)
        self.assertIn("not active gitlab ci configuration", lowered)
        self.assertIn("copy", lowered)
        self.assertIn("not the verdict producer", lowered)
        self.assertIn("change-harness/verdict", lowered)

    def test_template_uses_a_protected_runner_and_variables(self) -> None:
        self.assertIn("change-harness-protected", self.template)
        lowered = self.template.lower()
        self.assertIn("protected", lowered)
        self.assertIn("masked", lowered)
        self.assertIn("CHANGE_HARNESS_GITLAB_API_TOKEN", self.template)
        self.assertIn("CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN", self.template)

    def test_template_covers_trusted_base_ref_tests(self) -> None:
        self.assertIn('CI_PIPELINE_SOURCE == "merge_request_event"', self.template)
        self.assertIn("CI_MERGE_REQUEST_DIFF_BASE_SHA", self.template)
        self.assertIn("CI_MERGE_REQUEST_TARGET_BRANCH_SHA", self.template)
        self.assertIn("CI_MERGE_REQUEST_SOURCE_BRANCH_SHA", self.template)
        self.assertIn("CI_MERGE_REQUEST_IID", self.template)
        self.assertIn("PYTHONPATH", self.template)
        self.assertIn("pyproject.toml", self.template)

    def test_template_contains_no_secret_values(self) -> None:
        secret_patterns = (
            r"glpat-[A-Za-z0-9_-]{8,}",
            r"gldt-[A-Za-z0-9_-]{8,}",
            r"glrt-[A-Za-z0-9_-]{8,}",
            r"PRIVATE-TOKEN:\s*(?!\$)[^\s\"']+",
            r"Bearer\s+(?!\$)[A-Za-z0-9._-]{16,}",
        )
        combined = self.template + "\n" + self.readme
        for pattern in secret_patterns:
            with self.subTest(pattern=pattern):
                self.assertIsNone(re.search(pattern, combined))
        self.assertNotIn("secrets.", combined)
        self.assertNotIn("BEGIN PRIVATE KEY", combined)

    def test_readme_documents_private_gitlab_boundary(self) -> None:
        lowered = self.readme.lower()
        for phrase in (
            "template",
            "not active",
            "protected",
            "masked",
            "base-ref",
            "no github app",
            "commit status",
            "mwps",
            "merge train",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, lowered)


class GerritWebhookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = gerrit.GerritHostAdapter(
            expected_project="team/project"
        )

    def test_parses_patchset_created_to_host_event(self) -> None:
        body = json_body(patchset_payload())

        event = self.adapter.parse_event({}, body)

        self.assertEqual(
            event,
            HostEvent(
                provider="gerrit",
                repo="team/project",
                change_id=CHANGE_ID,
                base_sha=BASE,
                head_sha=HEAD,
                actor="alice@example.com",
                raw_digest=body_digest(body),
                labels=(),
            ),
        )

    def test_mapping_input_uses_canonical_digest(self) -> None:
        payload = patchset_payload()
        event = self.adapter.parse_event(None, payload)
        self.assertEqual(event.raw_digest, document_digest(payload))

    def test_accepts_hook_data_without_type(self) -> None:
        payload = patchset_payload()
        del payload["type"]
        event = self.adapter.parse_event({}, json_body(payload))
        self.assertEqual(event.change_id, CHANGE_ID)

    def test_rejects_unsupported_or_malformed_events(self) -> None:
        payload = patchset_payload()
        payload["type"] = "change-merged"
        with self.assertRaises(gerrit.GerritWebhookError):
            self.adapter.parse_event({}, json_body(payload))
        for body in (b"{", b"[]", b"not-json"):
            with self.subTest(body=body):
                with self.assertRaises(gerrit.GerritWebhookError):
                    self.adapter.parse_event({}, body)

    def test_rejects_invalid_payload_fields(self) -> None:
        payloads: list[dict[str, object]] = []
        payload = patchset_payload()
        del payload["change"]
        payloads.append(payload)
        payload = patchset_payload()
        del payload["patchSet"]
        payloads.append(payload)
        payload = patchset_payload()
        payload["change"]["project"] = "team/other"  # type: ignore[index]
        payloads.append(payload)
        payload = patchset_payload()
        payload["patchSet"]["revision"] = "bad"  # type: ignore[index]
        payloads.append(payload)
        payload = patchset_payload()
        del payload["patchSet"]["parents"]  # type: ignore[index]
        payloads.append(payload)
        payload = patchset_payload()
        del payload["patchSet"]["uploader"]  # type: ignore[index]
        del payload["change"]["owner"]  # type: ignore[index]
        payloads.append(payload)
        payload = patchset_payload()
        payload["labels"] = 7
        payloads.append(payload)
        for payload in payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(gerrit.GerritWebhookError):
                    self.adapter.parse_event({}, payload)

    def test_rejects_unexpected_project(self) -> None:
        adapter = gerrit.GerritHostAdapter(
            expected_project="team/other"
        )
        with self.assertRaises(gerrit.GerritWebhookError):
            adapter.parse_event({}, patchset_payload())

    def test_builds_deterministic_verified_label_payloads(self) -> None:
        event = make_event("gerrit", repo="team/project")
        decision = Decision(
            verdict="pass",
            risk="R0",
            reasons=("policy passed",),
            evidence_digests=(DIGEST,),
        )

        payload = self.adapter.build_verified_label(event, decision)

        self.assertEqual(
            payload,
            {
                "labels": {"Verified": "+1"},
                "message": (
                    f"{CHECK_NAME}: pass (R0)\n"
                    "repo: team/project\n"
                    f"base: {BASE}\n"
                    f"head: {HEAD}\n"
                    f"binding: {decision_external_id(event, decision)}\n"
                    "reasons: policy passed\n"
                    f"evidence: {DIGEST}"
                ),
                "tag": "change-harness",
            },
        )
        self.assertEqual(payload, self.adapter.build_status(event, decision))
        self.assertEqual(
            payload, self.adapter.build_verified_label(event, decision)
        )

        values = {"fail": "-1", "unknown": "-1"}
        for verdict, value in values.items():
            with self.subTest(verdict=verdict):
                payload = self.adapter.build_verified_label(
                    event, Decision(verdict=verdict, risk="R2")
                )
                self.assertEqual(payload["labels"]["Verified"], value)

    def test_rejects_wrong_provider_for_label(self) -> None:
        with self.assertRaises(gerrit.GerritWebhookError):
            self.adapter.build_verified_label(
                make_event("github"), Decision(verdict="pass", risk="R0")
            )

    def test_module_level_entry_points(self) -> None:
        event = gerrit.parse_event(
            {}, patchset_payload(), expected_project="team/project"
        )
        self.assertEqual(
            event, self.adapter.parse_event({}, patchset_payload())
        )
        decision = Decision(verdict="fail", risk="R2")
        self.assertEqual(
            gerrit.build_verified_label(event, decision),
            self.adapter.build_verified_label(event, decision),
        )

    def test_label_payload_does_not_leak_paths(self) -> None:
        payload = patchset_payload()
        payload["change"]["id"] = (  # type: ignore[index]
            f"/home/alice/private~main~{CHANGE_ID}"
        )
        event = self.adapter.parse_event({}, json_body(payload))
        rendered = json.dumps(
            self.adapter.build_verified_label(
                event, Decision(verdict="pass", risk="R0")
            ),
            sort_keys=True,
        )
        self.assertNotIn("/home/alice/private", rendered)


class RequiredBindingTests(unittest.TestCase):
    def test_github_repository_binding_is_required(self) -> None:
        with self.assertRaises(TypeError):
            github.GitHubHostAdapter(SECRET)  # type: ignore[call-arg]
        with self.assertRaises(github.GitHubWebhookError):
            github.GitHubHostAdapter(
                SECRET, expected_repo=None  # type: ignore[arg-type]
            )

    def test_gitlab_project_binding_is_required(self) -> None:
        with self.assertRaises(TypeError):
            gitlab.GitLabHostAdapter(TOKEN)  # type: ignore[call-arg]
        with self.assertRaises(gitlab.GitLabWebhookError):
            gitlab.GitLabHostAdapter(
                TOKEN, expected_project=None  # type: ignore[arg-type]
            )

    def test_gerrit_project_binding_is_required(self) -> None:
        with self.assertRaises(TypeError):
            gerrit.GerritHostAdapter()  # type: ignore[call-arg]
        with self.assertRaises(gerrit.GerritWebhookError):
            gerrit.GerritHostAdapter(
                expected_project=None  # type: ignore[arg-type]
            )

    def test_module_parse_event_requires_binding(self) -> None:
        body = json_body(pull_request_payload())
        with self.assertRaises(TypeError):
            github.parse_event(  # type: ignore[call-arg]
                github_headers(body), body, SECRET
            )


class MergeGroupRefTests(unittest.TestCase):
    def _load_script(self) -> object:
        path = ROOT / "scripts" / "merge_group_check.py"
        spec = importlib.util.spec_from_file_location(
            "merge_group_check_under_test", path
        )
        if spec is None or spec.loader is None:
            raise AssertionError("cannot load merge_group_check.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(spec.name, None)
        return module

    def _document(self, head_ref: str) -> dict[str, object]:
        return {
            "repository": {"full_name": REPO},
            "merge_group": {
                "head_ref": head_ref,
                "base_ref": "refs/heads/main",
                "base_sha": BASE,
                "head_sha": HEAD,
            },
        }

    def test_script_accepts_real_and_nested_queue_refs(self) -> None:
        script = self._load_script()
        group = script.parse_event(
            self._document(
                f"refs/heads/gh-readonly-queue/main/pr-7-{HEAD}"
            )
        )
        self.assertEqual(group.pr, 7)
        self.assertEqual(group.base_branch, "main")

        nested = self._document(
            (
                "refs/heads/gh-readonly-queue/release/1.0/"
                f"pr-7-{HEAD}"
            )
        )
        nested["merge_group"]["base_ref"] = "refs/heads/release/1.0"  # type: ignore[index]
        group = script.parse_event(nested)
        self.assertEqual(group.pr, 7)
        self.assertEqual(group.base_branch, "release/1.0")

    def test_script_rejects_malformed_queue_refs(self) -> None:
        script = self._load_script()
        for head_ref in (
            "refs/heads/gh-readonly-queue/main/batch-1",
            "refs/heads/gh-readonly-queue/main/pr-7-nothex",
            "refs/heads/gh-readonly-queue/../main/pr-7-" + HEAD,
        ):
            with self.subTest(head_ref=head_ref):
                with self.assertRaises(script.MergeGroupError):
                    script.parse_event(self._document(head_ref))


class WebhookPrimitiveTests(unittest.TestCase):
    def test_github_verification_uses_compare_digest(self) -> None:
        body = b"{}"
        signature = github_signature(body)
        with mock.patch.object(
            webhook.hmac,
            "compare_digest",
            wraps=hmac.compare_digest,
        ) as compare:
            webhook.verify_github_signature(SECRET, body, signature)
        compare.assert_called_once()

    def test_gitlab_verification_uses_compare_digest(self) -> None:
        with mock.patch.object(
            webhook.hmac,
            "compare_digest",
            wraps=hmac.compare_digest,
        ) as compare:
            webhook.verify_gitlab_token(TOKEN, TOKEN)
        compare.assert_called_once()

    def test_secret_validation_fails_closed(self) -> None:
        for secret in ("", b"", None, 1):
            with self.subTest(secret=secret):
                with self.assertRaises(webhook.WebhookVerificationError):
                    webhook.secret_bytes(secret)  # type: ignore[arg-type]

    def test_header_lookup_rejects_malformed_input(self) -> None:
        with self.assertRaises(webhook.WebhookVerificationError):
            webhook.header_value([], "X-Test")  # type: ignore[arg-type]
        with self.assertRaises(webhook.WebhookVerificationError):
            webhook.header_value({"X-Test": 1}, "X-Test")  # type: ignore[dict-item]
        self.assertEqual(webhook.header_value({"x-test": "v"}, "X-Test"), "v")
        self.assertIsNone(webhook.header_value({}, "X-Test"))


if __name__ == "__main__":
    unittest.main()
