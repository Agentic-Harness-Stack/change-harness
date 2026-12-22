from __future__ import annotations

import json
import unittest

from change_harness.hosts.ci_binding import (
    GATE_CHECK,
    GitHubCheckRunObserver,
    host_ci_support,
)

HEAD = "a" * 40
OTHER_HEAD = "b" * 40
REPO = "acme/demo"
SECRET_TOKEN = "ghs_superSecretInstallationToken1234567890"


class FakeResponse:
    def __init__(self, status: int, payload: object = None) -> None:
        self.status = status
        self.payload = payload


class FakeTransport:
    def __init__(
        self,
        response: object | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self.response = response
        self.error = error
        self.calls: list[tuple[str, str, str | None]] = []

    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: object = None,
    ) -> object:
        self.calls.append((method, url, token))
        if self.error is not None:
            raise self.error
        return self.response


def check_run(
    *,
    name: str = "quality",
    head_sha: str | None = HEAD,
    status: str = "completed",
    conclusion: str | None = "success",
    app_id: int | None = 15368,
    installation_id: int | None = None,
    repo: str | None = REPO,
    run_id: int = 7,
) -> dict[str, object]:
    run: dict[str, object] = {
        "id": run_id,
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "output": {"text": f"log line {SECRET_TOKEN}"},
    }
    if head_sha is not None:
        run["head_sha"] = head_sha
    if app_id is not None:
        run["app"] = {"id": app_id, "slug": "github-actions"}
    if installation_id is not None:
        run["installation_id"] = installation_id
    if repo is not None:
        run["repository"] = {"full_name": repo}
    return run


def response_with(*runs: dict[str, object]) -> FakeResponse:
    return FakeResponse(200, {"total_count": len(runs), "check_runs": list(runs)})


_DEFAULT_PROVIDER = object()


def _token_provider() -> str:
    return SECRET_TOKEN


class GitHubCheckRunObserverTests(unittest.TestCase):
    def observe(
        self,
        transport: FakeTransport,
        *,
        token_provider: object = _DEFAULT_PROVIDER,
        expected: list[str] | None = None,
        **kwargs: object,
    ):
        if token_provider is _DEFAULT_PROVIDER:
            token_provider = _token_provider
        observer = GitHubCheckRunObserver(
            transport=transport, token_provider=token_provider
        )
        return observer.observe(
            repo=REPO,
            head_sha=HEAD,
            expected_check_names=expected or ["quality"],
            **kwargs,
        )

    def test_observed_requires_matching_head_name_app_and_success(self) -> None:
        transport = FakeTransport(
            response_with(
                check_run(installation_id=42, repo=REPO),
            )
        )
        result = self.observe(
            transport,
            token_provider=lambda: SECRET_TOKEN,
            expected_app_id=15368,
            expected_installation_id=42,
        )
        self.assertEqual(result.status, "observed")
        self.assertEqual(result.evidence_obs, "observed")
        self.assertEqual(result.observed_check_names, ("quality",))
        self.assertEqual(result.missing_check_names, ())
        self.assertEqual(result.reasons, ())
        self.assertEqual(result.observed_checks[0].app_id, 15368)
        self.assertEqual(result.observed_checks[0].conclusion, "success")
        self.assertEqual(transport.calls[0][0], "GET")
        self.assertIn(
            f"/repos/{REPO}/commits/{HEAD}/check-runs", transport.calls[0][1]
        )
        self.assertEqual(transport.calls[0][2], SECRET_TOKEN)
        serialized = json.dumps(result.to_dict())
        self.assertNotIn(SECRET_TOKEN, serialized)
        self.assertNotIn("log line", serialized)

    def test_minimal_check_run_without_status_still_requires_success_conclusion(self) -> None:
        minimal = {
            "name": "quality",
            "head_sha": HEAD,
            "conclusion": "success",
            "app": {"id": 15368},
        }
        transport = FakeTransport(response_with(minimal))
        result = self.observe(transport)
        self.assertEqual(result.status, "observed")
        self.assertEqual(result.evidence_obs, "observed")
        self.assertEqual(result.observed_check_names, ("quality",))

        minimal_no_app = {
            "name": "quality",
            "head_sha": HEAD,
            "conclusion": "success",
        }
        result = self.observe(FakeTransport(response_with(minimal_no_app)))
        self.assertEqual(result.status, "mismatch")
        self.assertNotEqual(result.evidence_obs, "observed")

    def test_bound_without_token_is_awaiting_auth_and_never_calls_transport(self) -> None:
        for provider in (None, lambda: None, lambda: "", object()):
            with self.subTest(provider=provider):
                transport = FakeTransport(error=AssertionError("must not call"))
                result = self.observe(transport, token_provider=provider)
                self.assertEqual(result.status, "awaiting_auth")
                self.assertEqual(result.evidence_obs, "unobserved")
                self.assertEqual(result.reason_code, "auth_required")
                self.assertEqual(result.observed_check_names, ())
                self.assertEqual(transport.calls, [])

    def test_missing_check_is_mismatch_and_never_observed(self) -> None:
        transport = FakeTransport(response_with(check_run(name="lint")))
        result = self.observe(transport)
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertEqual(result.observed_check_names, ())
        self.assertEqual(result.missing_check_names, ("quality",))
        self.assertTrue(any("missing expected check" in r for r in result.reasons))

    def test_context_name_only_without_app_identity_is_rejected(self) -> None:
        transport = FakeTransport(response_with(check_run(app_id=None)))
        result = self.observe(transport)
        self.assertEqual(result.status, "mismatch")
        self.assertNotEqual(result.evidence_obs, "observed")
        self.assertEqual(result.observed_check_names, ())
        self.assertTrue(any("App identity" in reason for reason in result.reasons))
        self.assertTrue(
            any("context-name-only" in reason for reason in result.reasons)
        )

    def test_wrong_app_and_wrong_installation_are_mismatch(self) -> None:
        wrong_app = FakeTransport(
            response_with(check_run(app_id=999, installation_id=42))
        )
        result = self.observe(
            wrong_app, expected_app_id=15368, expected_installation_id=42
        )
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertEqual(result.observed_check_names, ())
        self.assertTrue(any("required App" in reason for reason in result.reasons))

        wrong_install = FakeTransport(
            response_with(check_run(app_id=15368, installation_id=77))
        )
        result = self.observe(
            wrong_install, expected_app_id=15368, expected_installation_id=42
        )
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertTrue(any("installation" in reason for reason in result.reasons))

    def test_nondecimal_digit_strings_do_not_crash_identity_parsing(self) -> None:
        # str.isdigit() is True for superscripts/circled digits, but int()
        # raises ValueError on them. These must be rejected, not raised.
        for value in ("²", "③", "Ⅷ"):
            with self.subTest(value=value):
                transport = FakeTransport(
                    response_with(check_run(app_id=value))  # type: ignore[arg-type]
                )
                result = self.observe(transport)
                self.assertEqual(result.status, "mismatch")
                self.assertEqual(result.evidence_obs, "mismatch")

    def test_non_ascii_decimal_digits_are_rejected_not_coerced(self) -> None:
        # "١٢٣" and "１５３６８" satisfy isdecimal() and int() silently returns
        # 123 / 15368. A malformed identity must be a mismatch, never a match
        # for a different ASCII App id.
        for value in ("١٢٣", "１５３６８", "१२३"):
            with self.subTest(value=value):
                observed = self.observe(
                    FakeTransport(response_with(check_run(app_id=value))),  # type: ignore[arg-type]
                    expected_app_id=123,
                )
                self.assertEqual(observed.status, "mismatch")
                self.assertEqual(observed.evidence_obs, "mismatch")
                expected = self.observe(
                    FakeTransport(response_with(check_run(app_id=123))),
                    expected_app_id=value,  # type: ignore[arg-type]
                )
                self.assertNotEqual(expected.status, "observed")
                self.assertNotEqual(expected.evidence_obs, "observed")

    def test_oversized_decimal_identity_does_not_crash_observation(self) -> None:
        # Python 3.11+ caps int(str) at 4300 digits; a malformed App id must be
        # rejected as a mismatch, not raised out of observe().
        huge = FakeTransport(
            response_with(check_run(app_id="9" * 5000))  # type: ignore[arg-type]
        )
        result = self.observe(huge)
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")

    def test_missing_installation_is_mismatch_when_binding_requires_one(self) -> None:
        # A configured installation id is a floor: a check run that omits it
        # must fail closed rather than being accepted as observed evidence.
        # ADR 0050 decision 1 and verify.adjudicator_identity_errors agree.
        missing = FakeTransport(
            response_with(check_run(app_id=15368, installation_id=None))
        )
        result = self.observe(
            missing, expected_app_id=15368, expected_installation_id=42
        )
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertEqual(result.observed_check_names, ())
        self.assertTrue(
            any("installation identity" in reason for reason in result.reasons)
        )

    def test_missing_adjudicator_installation_is_mismatch_for_gate_check(self) -> None:
        missing = FakeTransport(
            response_with(check_run(name=GATE_CHECK, app_id=111, installation_id=None))
        )
        result = self.observe(
            missing,
            expected=[GATE_CHECK],
            adjudicator_app_id=111,
            adjudicator_installation_id=222,
        )
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertTrue(
            any("installation identity" in reason for reason in result.reasons)
        )

    def test_adjudicator_app_identity_is_required_for_gate_check(self) -> None:
        wrong_app = FakeTransport(
            response_with(check_run(name=GATE_CHECK, app_id=999))
        )
        result = self.observe(
            wrong_app,
            expected=[GATE_CHECK],
            adjudicator_app_id=111,
            adjudicator_installation_id=222,
        )
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.observed_check_names, ())
        self.assertTrue(any("required App 111" in reason for reason in result.reasons))

        wrong_installation = FakeTransport(
            response_with(
                check_run(name=GATE_CHECK, app_id=111, installation_id=333)
            )
        )
        result = self.observe(
            wrong_installation,
            expected=[GATE_CHECK],
            adjudicator_app_id=111,
            adjudicator_installation_id=222,
        )
        self.assertEqual(result.status, "mismatch")
        self.assertTrue(any("installation" in reason for reason in result.reasons))

        unconfigured = FakeTransport(
            response_with(check_run(name=GATE_CHECK, app_id=111))
        )
        result = self.observe(unconfigured, expected=[GATE_CHECK])
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertTrue(
            any("configured adjudicator App identity" in reason for reason in result.reasons)
        )

        valid = FakeTransport(
            response_with(
                check_run(name=GATE_CHECK, app_id=111, installation_id=222)
            )
        )
        result = self.observe(
            valid,
            expected=[GATE_CHECK],
            adjudicator_app_id=111,
            adjudicator_installation_id=222,
        )
        self.assertEqual(result.status, "observed")
        self.assertEqual(result.evidence_obs, "observed")
        self.assertEqual(result.observed_check_names, (GATE_CHECK,))

    def test_head_sha_and_repository_mismatch_are_mismatch(self) -> None:
        wrong_head = FakeTransport(response_with(check_run(head_sha=OTHER_HEAD)))
        result = self.observe(wrong_head)
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertTrue(any("head SHA" in reason for reason in result.reasons))

        missing_head = FakeTransport(response_with(check_run(head_sha=None)))
        result = self.observe(missing_head)
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertTrue(any("missing its head SHA" in reason for reason in result.reasons))

        wrong_repo = FakeTransport(
            response_with(check_run(repo="other/repo"))
        )
        result = self.observe(wrong_repo)
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertTrue(any("repository" in reason for reason in result.reasons))

    def test_pending_check_stays_bound_and_failure_is_not_observed(self) -> None:
        pending = FakeTransport(
            response_with(check_run(status="in_progress", conclusion=None))
        )
        result = self.observe(pending)
        self.assertEqual(result.status, "bound")
        self.assertEqual(result.evidence_obs, "unobserved")
        self.assertEqual(result.reason_code, "evidence_pending")
        self.assertEqual(result.observed_check_names, ())

        failing = FakeTransport(
            response_with(check_run(conclusion="failure"))
        )
        result = self.observe(failing)
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")
        self.assertEqual(result.observed_check_names, ())
        self.assertTrue(any("not 'success'" in reason for reason in result.reasons))

        no_conclusion = FakeTransport(
            response_with(check_run(status="completed", conclusion=None))
        )
        result = self.observe(no_conclusion)
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(result.evidence_obs, "mismatch")

    def test_api_and_transport_errors_are_safe_and_hide_token(self) -> None:
        server_error = FakeTransport(FakeResponse(500, {"message": SECRET_TOKEN}))
        result = self.observe(server_error)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.evidence_obs, "error")
        self.assertEqual(result.reason_code, "api_http_error")
        self.assertIn("HTTP 500", result.reasons[0])
        self.assertNotIn(SECRET_TOKEN, json.dumps(result.to_dict()))

        unauthorized = FakeTransport(FakeResponse(401, {}))
        result = self.observe(unauthorized)
        self.assertEqual(result.status, "awaiting_auth")
        self.assertEqual(result.evidence_obs, "unobserved")
        self.assertEqual(result.reason_code, "auth_rejected")

        failure = FakeTransport(error=RuntimeError(f"boom {SECRET_TOKEN}"))
        result = self.observe(failure)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.evidence_obs, "error")
        self.assertEqual(result.reason_code, "api_request_failed")
        serialized = json.dumps(result.to_dict())
        self.assertNotIn(SECRET_TOKEN, serialized)
        self.assertNotIn("boom", serialized)

        malformed = FakeTransport(FakeResponse(200, {"check_runs": "nope"}))
        result = self.observe(malformed)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.reason_code, "api_response_invalid")

    def test_invalid_targets_fail_closed_before_any_request(self) -> None:
        transport = FakeTransport(error=AssertionError("must not call"))
        observer = GitHubCheckRunObserver(
            transport=transport, token_provider=lambda: SECRET_TOKEN
        )
        cases = (
            {"repo": "not-a-repo", "head_sha": HEAD, "expected_check_names": ["q"]},
            {"repo": REPO, "head_sha": "short", "expected_check_names": ["q"]},
            {"repo": REPO, "head_sha": HEAD, "expected_check_names": []},
            {
                "repo": REPO,
                "head_sha": HEAD,
                "expected_check_names": [f"quality {SECRET_TOKEN}"],
            },
        )
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                result = observer.observe(**kwargs)
                self.assertEqual(result.status, "error")
                self.assertEqual(result.evidence_obs, "error")
                self.assertEqual(transport.calls, [])

    def test_token_provider_failure_is_safe(self) -> None:
        def broken() -> str:
            raise RuntimeError(SECRET_TOKEN)

        result = self.observe(FakeTransport(), token_provider=broken)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.reason_code, "token_provider_failed")
        self.assertNotIn(SECRET_TOKEN, json.dumps(result.to_dict()))


class HostSupportTests(unittest.TestCase):
    def test_github_is_supported_but_not_live_verified(self) -> None:
        support = host_ci_support("github")
        self.assertTrue(support["supported"])
        self.assertTrue(support["check_run_observation_supported"])
        self.assertEqual(support["live_support"], "implemented_unverified")
        self.assertTrue(support["contract"]["read_only"])
        self.assertTrue(support["contract"]["never_context_name_only"])

    def test_gitlab_is_contract_only_and_never_fakes_check_runs(self) -> None:
        support = host_ci_support("gitlab")
        self.assertFalse(support["supported"])
        self.assertFalse(support["check_run_observation_supported"])
        self.assertEqual(support["status"], "contract_only")
        self.assertEqual(support["live_support"], "contract_only")
        self.assertIn("not GitHub check-runs", support["reason"])
        self.assertNotIn("endpoint", support["contract"])

    def test_gerrit_is_unsupported_and_never_fakes_check_runs(self) -> None:
        support = host_ci_support("gerrit")
        self.assertFalse(support["supported"])
        self.assertFalse(support["check_run_observation_supported"])
        self.assertEqual(support["status"], "unsupported")
        self.assertEqual(support["live_support"], "unsupported")
        self.assertIn("not", support["reason"])


if __name__ == "__main__":
    unittest.main()
