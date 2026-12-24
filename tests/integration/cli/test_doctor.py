from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "doctor.py"
REPO = "owner/repo"
ENVIRONMENT = "admission"
ENV_URL = f"https://api.github.com/repos/{REPO}/environments/{ENVIRONMENT}"
BRANCH_URL = f"{ENV_URL}/deployment-branch-policies"
ENV_SECRETS_URL = f"{ENV_URL}/secrets"
REPO_SECRETS_URL = f"https://api.github.com/repos/{REPO}/actions/secrets"
RULESETS_URL = f"https://api.github.com/repos/{REPO}/rulesets"
LEDGER_RULESET_ID = 30411886
LEDGER_RULESET_URL = f"{RULESETS_URL}/{LEDGER_RULESET_ID}"
TOKEN = "test-token-value"


def load_module():
    spec = importlib.util.spec_from_file_location("doctor_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def json_response(payload: dict, status: int = 200) -> tuple[int, str]:
    return status, json.dumps(payload)


def profile_data() -> dict:
    return {
        "schema": "change-harness/verification-profile/v0.1",
        "project": "change-harness",
        "phases": {
            name: {"command": "true", "timeout": 60}
            for name in ("static", "docs", "tests")
        },
        "cadences": {
            "verify": ["static", "docs", "tests"],
            "merge": ["static", "docs", "tests"],
        },
        "risks": {"R0": ["docs"], "R1": ["static", "docs", "tests"]},
        "autonomy_ceiling": "R0",
    }


class FakeTransport:
    def __init__(self, responses: dict[str, tuple[int, str]], error: Exception | None = None):
        self.responses = dict(responses)
        self.error = error
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def __call__(self, method: str, url: str, headers: dict[str, str]) -> tuple[int, str]:
        self.calls.append((method, url, dict(headers)))
        if self.error is not None:
            raise self.error
        try:
            return self.responses[url]
        except KeyError as exc:
            raise AssertionError(f"unexpected request: {method} {url}") from exc


class DoctorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.profile = self.root / "profile.json"
        self.profile.write_text(json.dumps(profile_data()), encoding="utf-8")

    def base_responses(self) -> dict[str, tuple[int, str]]:
        names = list(self.module.REQUIRED_ENVIRONMENT_SECRETS)
        return {
            ENV_URL: json_response(
                {
                    "name": ENVIRONMENT,
                    "can_admins_bypass": False,
                    "deployment_branch_policy": {
                        "protected_branches": False,
                        "custom_branch_policies": True,
                    },
                }
            ),
            BRANCH_URL: json_response(
                {
                    "total_count": 1,
                    "branch_policies": [{"id": 1, "name": "main", "type": "branch"}],
                }
            ),
            ENV_SECRETS_URL: json_response(
                {
                    "total_count": len(names),
                    "secrets": [{"name": name} for name in names],
                }
            ),
            REPO_SECRETS_URL: json_response({"total_count": 0, "secrets": []}),
            RULESETS_URL: json_response([{"id": LEDGER_RULESET_ID, "name": "ledger protection"}]),
            LEDGER_RULESET_URL: json_response(
                {
                    "id": LEDGER_RULESET_ID,
                    "name": "ledger protection",
                    "target": "branch",
                    "enforcement": "active",
                    "conditions": {
                        "ref_name": {"include": ["refs/heads/ledger"], "exclude": []}
                    },
                    "bypass_actors": [
                        {
                            "actor_id": 6262140,
                            "actor_type": "Integration",
                            "bypass_mode": "always",
                        }
                    ],
                    "rules": [
                        {"type": "update", "parameters": {"update_allows_fetch_and_merge": False}},
                        {"type": "deletion"},
                        {"type": "non_fast_forward"},
                    ],
                }
            ),
        }

    def run_doctor(
        self,
        *,
        responses: dict[str, tuple[int, str]] | None = None,
        token: str | None = TOKEN,
        profile: Path | None = None,
        error: Exception | None = None,
        root_dir: Path | None = None,
    ):
        transport = FakeTransport(responses or self.base_responses(), error=error)
        result = self.module.run_doctor(
            REPO,
            ENVIRONMENT,
            profile or self.profile,
            token=token,
            token_env="GITHUB_TOKEN",
            transport=transport,
            root_dir=root_dir,
        )
        return result, transport

    def check(self, result: dict, name: str) -> dict:
        return next(item for item in result["checks"] if item["name"] == name)

    def test_all_checks_pass(self) -> None:
        result, transport = self.run_doctor()

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["local_status"], "PASS")
        self.assertEqual(result["remote_status"], "PASS")
        self.assertTrue(result["local_ok"])
        self.assertTrue(result["remote_ok"])
        self.assertEqual(result["schema"], "change-harness/doctor/v0.1")
        self.assertEqual(result["counts"], {"pass": 11, "warn": 0, "fail": 0})
        self.assertEqual(
            [item["name"] for item in result["checks"]],
            [
                "profile",
                "root-instance",
                "template-identity",
                "live-root-identity",
                "repository",
                "token",
                "environment",
                "branch-policy",
                "environment-secrets",
                "repository-secrets",
                "ledger-protection",
            ],
        )
        self.assertTrue(all(item["status"] == "PASS" for item in result["checks"]))
        self.assertEqual(
            [url for _, url, _ in transport.calls],
            [ENV_URL, BRANCH_URL, ENV_SECRETS_URL, REPO_SECRETS_URL, RULESETS_URL, LEDGER_RULESET_URL],
        )
        self.assertTrue(all(method == "GET" for method, _, _ in transport.calls))
        self.assertTrue(all("Authorization" in headers for _, _, headers in transport.calls))
        self.assertNotIn(TOKEN, json.dumps(result))
        for _, url, _ in transport.calls:
            self.assertIsNone(re.search(r"/secrets/[^/]+$", url), url)

    def test_missing_environment_fails(self) -> None:
        responses = self.base_responses()
        responses[ENV_URL] = json_response({"message": "Not Found"}, status=404)

        result, transport = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(self.check(result, "environment")["status"], "FAIL")
        self.assertIn("does not exist", self.check(result, "environment")["reason"])
        self.assertEqual([url for _, url, _ in transport.calls], [ENV_URL])

    def test_wrong_branch_policy_fails(self) -> None:
        responses = self.base_responses()
        responses[BRANCH_URL] = json_response(
            {
                "total_count": 1,
                "branch_policies": [{"id": 1, "name": "release", "type": "branch"}],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "branch-policy")["status"], "FAIL")
        self.assertIn("exactly 'main'", self.check(result, "branch-policy")["reason"])
        self.assertIn("release", self.check(result, "branch-policy")["reason"])

    def test_wildcard_branch_policy_fails(self) -> None:
        responses = self.base_responses()
        responses[BRANCH_URL] = json_response(
            {
                "total_count": 1,
                "branch_policies": [{"id": 1, "name": "*", "type": "branch"}],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "branch-policy")["status"], "FAIL")

    def test_branch_policy_extra_branch_fails(self) -> None:
        responses = self.base_responses()
        responses[BRANCH_URL] = json_response(
            {
                "total_count": 2,
                "branch_policies": [
                    {"id": 1, "name": "main", "type": "branch"},
                    {"id": 2, "name": "release", "type": "branch"},
                ],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(self.check(result, "branch-policy")["status"], "FAIL")
        self.assertIn("release", self.check(result, "branch-policy")["reason"])

    def test_branch_policy_tag_fails(self) -> None:
        responses = self.base_responses()
        responses[BRANCH_URL] = json_response(
            {
                "total_count": 2,
                "branch_policies": [
                    {"id": 1, "name": "main", "type": "branch"},
                    {"id": 2, "name": "v1", "type": "tag"},
                ],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "branch-policy")["status"], "FAIL")
        self.assertIn("v1 (tag)", self.check(result, "branch-policy")["reason"])

    def test_branch_policy_pull_merge_ref_fails(self) -> None:
        responses = self.base_responses()
        responses[BRANCH_URL] = json_response(
            {
                "total_count": 1,
                "branch_policies": [
                    {"id": 1, "name": "refs/pull/*/merge", "type": "branch"}
                ],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "branch-policy")["status"], "FAIL")
        self.assertIn(
            "refs/pull/*/merge", self.check(result, "branch-policy")["reason"]
        )

    def test_duplicate_main_branch_policy_fails(self) -> None:
        responses = self.base_responses()
        responses[BRANCH_URL] = json_response(
            {
                "total_count": 2,
                "branch_policies": [
                    {"id": 1, "name": "main", "type": "branch"},
                    {"id": 2, "name": "main", "type": "branch"},
                ],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "branch-policy")["status"], "FAIL")

    def test_protected_branches_policy_fails_without_claiming_main(self) -> None:
        responses = self.base_responses()
        responses[ENV_URL] = json_response(
            {
                "name": ENVIRONMENT,
                "can_admins_bypass": False,
                "deployment_branch_policy": {
                    "protected_branches": True,
                    "custom_branch_policies": False,
                },
            }
        )
        responses.pop(BRANCH_URL)

        result, transport = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(self.check(result, "branch-policy")["status"], "FAIL")
        self.assertIn("protected", self.check(result, "branch-policy")["reason"])
        self.assertNotIn(BRANCH_URL, [url for _, url, _ in transport.calls])

    def test_lowercase_environment_secret_names_pass_case_insensitive(self) -> None:
        responses = self.base_responses()
        names = list(self.module.REQUIRED_ENVIRONMENT_SECRETS)
        responses[ENV_SECRETS_URL] = json_response(
            {
                "total_count": len(names),
                "secrets": [{"name": name.lower()} for name in names],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertTrue(result["ok"])
        self.assertEqual(self.check(result, "environment-secrets")["status"], "PASS")

    def test_lowercase_repository_secret_copy_fails_case_insensitive(self) -> None:
        responses = self.base_responses()
        name = self.module.REQUIRED_ENVIRONMENT_SECRETS[0]
        responses[REPO_SECRETS_URL] = json_response(
            {"total_count": 1, "secrets": [{"name": name.lower()}]}
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "repository-secrets")["status"], "FAIL")
        self.assertIn(name, self.check(result, "repository-secrets")["reason"])

    def test_malformed_repository_secrets_response_fails(self) -> None:
        responses = self.base_responses()
        responses[REPO_SECRETS_URL] = json_response(
            {"total_count": 1, "secrets": "not-a-list"}
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "repository-secrets")["status"], "FAIL")
        self.assertIn("unexpected", self.check(result, "repository-secrets")["reason"])

    def test_repository_secrets_total_count_mismatch_fails(self) -> None:
        responses = self.base_responses()
        name = self.module.REQUIRED_ENVIRONMENT_SECRETS[0]
        responses[REPO_SECRETS_URL] = json_response(
            {"total_count": 2, "secrets": [{"name": name}]}
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "repository-secrets")["status"], "FAIL")
        self.assertIn("total_count", self.check(result, "repository-secrets")["reason"])

    def test_repository_secrets_missing_total_count_fails(self) -> None:
        responses = self.base_responses()
        responses[REPO_SECRETS_URL] = json_response({"secrets": []})

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "repository-secrets")["status"], "FAIL")
        self.assertIn("total_count", self.check(result, "repository-secrets")["reason"])

    def test_malformed_environment_secrets_response_fails(self) -> None:
        responses = self.base_responses()
        names = list(self.module.REQUIRED_ENVIRONMENT_SECRETS)
        responses[ENV_SECRETS_URL] = json_response(
            {
                "total_count": len(names),
                "secrets": [{"not_a_name": name} for name in names],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "environment-secrets")["status"], "FAIL")
        self.assertIn("unexpected", self.check(result, "environment-secrets")["reason"])

    def test_environment_secrets_total_count_mismatch_fails(self) -> None:
        responses = self.base_responses()
        names = list(self.module.REQUIRED_ENVIRONMENT_SECRETS)
        responses[ENV_SECRETS_URL] = json_response(
            {
                "total_count": len(names) + 1,
                "secrets": [{"name": name} for name in names],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "environment-secrets")["status"], "FAIL")
        self.assertIn("total_count", self.check(result, "environment-secrets")["reason"])

    def test_branch_policy_total_count_mismatch_fails(self) -> None:
        responses = self.base_responses()
        responses[BRANCH_URL] = json_response(
            {
                "total_count": 2,
                "branch_policies": [{"id": 1, "name": "main", "type": "branch"}],
            }
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "branch-policy")["status"], "FAIL")
        self.assertIn("total_count", self.check(result, "branch-policy")["reason"])

    def test_missing_environment_secret_name_fails(self) -> None:
        responses = self.base_responses()
        names = list(self.module.REQUIRED_ENVIRONMENT_SECRETS)[:-1]
        responses[ENV_SECRETS_URL] = json_response(
            {"total_count": len(names), "secrets": [{"name": name} for name in names]}
        )
        missing = self.module.REQUIRED_ENVIRONMENT_SECRETS[-1]

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "environment-secrets")["status"], "FAIL")
        self.assertIn(missing, self.check(result, "environment-secrets")["reason"])

    def test_repository_secret_overlap_fails(self) -> None:
        responses = self.base_responses()
        name = self.module.REQUIRED_ENVIRONMENT_SECRETS[0]
        responses[REPO_SECRETS_URL] = json_response(
            {"total_count": 1, "secrets": [{"name": name}]}
        )

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["counts"], {"pass": 10, "warn": 0, "fail": 1})
        self.assertEqual(self.check(result, "repository-secrets")["status"], "FAIL")
        self.assertIn(name, self.check(result, "repository-secrets")["reason"])

    def test_secret_values_in_payload_are_not_printed(self) -> None:
        responses = self.base_responses()
        names = list(self.module.REQUIRED_ENVIRONMENT_SECRETS)
        responses[ENV_SECRETS_URL] = json_response(
            {
                "total_count": len(names),
                "secrets": [{"name": name, "value": "leak-env"} for name in names],
            }
        )
        responses[REPO_SECRETS_URL] = json_response(
            {"total_count": 1, "secrets": [{"name": names[0], "value": "leak-repo"}]}
        )

        result, _ = self.run_doctor(responses=responses)
        text = json.dumps(result)

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "FAIL")
        self.assertNotIn("leak-env", text)
        self.assertNotIn("leak-repo", text)

    def test_missing_profile_fails(self) -> None:
        result, _ = self.run_doctor(profile=self.root / "missing.json")

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "profile")["status"], "FAIL")
        self.assertIn("profile not found", self.check(result, "profile")["reason"])

    def test_profile_missing_r1_risk_fails(self) -> None:
        data = profile_data()
        del data["risks"]["R1"]
        self.profile.write_text(json.dumps(data), encoding="utf-8")

        result, _ = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "profile")["status"], "FAIL")
        self.assertIn("R1", self.check(result, "profile")["reason"])

    def test_profile_r1_without_tests_fails(self) -> None:
        data = profile_data()
        data["risks"]["R1"] = ["static", "docs"]
        self.profile.write_text(json.dumps(data), encoding="utf-8")

        result, _ = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "profile")["status"], "FAIL")
        self.assertIn("does not require the 'tests' phase", self.check(result, "profile")["reason"])

    def test_missing_required_phase_fails(self) -> None:
        data = profile_data()
        del data["phases"]["tests"]
        data["cadences"] = {
            "verify": ["static", "docs"],
            "merge": ["static", "docs"],
        }
        data["risks"]["R1"] = ["static", "docs"]
        self.profile.write_text(json.dumps(data), encoding="utf-8")

        result, _ = self.run_doctor()

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "profile")["status"], "FAIL")
        self.assertIn("missing phase 'tests'", self.check(result, "profile")["reason"])

    def test_unprotected_ledger_fails_readiness(self) -> None:
        responses = self.base_responses()
        responses[RULESETS_URL] = json_response([{"id": 30080805, "name": "change-harness-gate"}])
        responses[f"{RULESETS_URL}/30080805"] = json_response(
            {
                "id": 30080805,
                "name": "change-harness-gate",
                "target": "branch",
                "enforcement": "active",
                "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
                "bypass_actors": [],
                "rules": [{"type": "deletion"}],
            }
        )
        result, _ = self.run_doctor(responses=responses)
        check = self.check(result, "ledger-protection")
        self.assertEqual(check["status"], "FAIL")
        self.assertIn("unprotected", check["reason"])

    def test_ledger_merger_app_mismatch_fails(self) -> None:
        transport = FakeTransport(self.base_responses())
        result = self.module.run_doctor(
            REPO,
            ENVIRONMENT,
            self.profile,
            token=TOKEN,
            token_env="GITHUB_TOKEN",
            transport=transport,
            ledger_merger_app=999,
        )
        check = self.check(result, "ledger-protection")
        self.assertEqual(check["status"], "FAIL")
        self.assertIn("LEDGER_MERGER_APP_MISMATCH", check["reason"])

    def test_missing_token_skips_remote_without_network(self) -> None:
        """No token: the remote layer is skipped, not failed, and not passed."""
        # A consumer tree without root/ templates, so the local layer is exactly
        # profile + three root checks + repository, and the counts are fixed
        # regardless of what this checkout's own root/ directory contains.
        consumer = self.build_consumer_tree()
        result, transport = self.run_doctor(token=None, root_dir=consumer)

        # The local layer is clean and says so on its own.
        self.assertEqual(result["local_status"], "PASS")
        self.assertTrue(result["local_ok"])
        # The remote layer did not run. SKIP is neither PASS nor FAIL.
        self.assertEqual(result["remote_status"], "SKIP")
        self.assertFalse(result["remote_ok"])
        # No check named "token" exists: an unrun layer emits no checks, so
        # there is nothing to misread as "the token was checked".
        self.assertEqual([item["name"] for item in result["checks"]], ["profile", "root-instance", "template-identity", "live-root-identity", "repository"])
        self.assertEqual([item["layer"] for item in result["checks"]], ["local"] * 5)
        self.assertEqual(result["counts"], {"pass": 5, "warn": 0, "fail": 0})
        self.assertTrue(result["ok"])
        self.assertEqual(self.module.exit_code(result), 0)
        self.assertEqual(transport.calls, [])

    def test_no_token_text_cannot_read_as_a_remote_pass(self) -> None:
        """A human reading the run must see the remote layer was not checked."""
        result, _ = self.run_doctor(token=None)
        text = self.module.render_human(result)
        layers = next(line for line in text.splitlines() if line.startswith("LAYERS:"))

        self.assertEqual(layers, "LAYERS: local=PASS remote=SKIP")
        self.assertIn("remote checks were not run", text)
        self.assertIn("they did not pass", text)
        # Assert positively on the layer line, not as a substring of the whole
        # text: "local=PASS remote=SKIP" contains "PASS remote" spuriously.
        self.assertNotIn("remote=PASS", layers)
        self.assertNotIn("remote=WARN", layers)

    def test_no_token_with_a_broken_local_layer_still_fails(self) -> None:
        """Exit 0 is only for a clean local layer; a local FAIL still blocks."""
        result, _ = self.run_doctor(token=None, profile=self.root / "missing.json")

        self.assertEqual(result["local_status"], "FAIL")
        self.assertFalse(result["local_ok"])
        self.assertFalse(result["ok"])
        self.assertEqual(self.module.exit_code(result), 1)

    def test_token_present_but_rejected_still_fails(self) -> None:
        """The token-failure scenario stays a failure: present != valid."""
        responses = self.base_responses()
        responses[ENV_URL] = json_response({"message": "Bad credentials"}, status=401)

        result, transport = self.run_doctor(responses=responses)

        self.assertEqual(result["local_status"], "PASS")
        self.assertEqual(result["remote_status"], "FAIL")
        self.assertFalse(result["remote_ok"])
        self.assertFalse(result["ok"])
        self.assertEqual(self.module.exit_code(result), 1)
        # With a token the request is made: a skip here would hide a bad token.
        self.assertEqual([url for _, url, _ in transport.calls], [ENV_URL])
        self.assertEqual(self.check(result, "environment")["status"], "FAIL")
        self.assertIn("401", self.check(result, "environment")["reason"])
        self.assertEqual(self.check(result, "token")["status"], "PASS")
        self.assertEqual(self.check(result, "token")["layer"], "remote")

    def test_invalid_repository_fails_without_network(self) -> None:
        transport = FakeTransport(self.base_responses())
        result = self.module.run_doctor(
            "not-a-repository",
            ENVIRONMENT,
            self.profile,
            token=TOKEN,
            token_env="GITHUB_TOKEN",
            transport=transport,
        )

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "repository")["status"], "FAIL")
        self.assertEqual(transport.calls, [])

    def test_invalid_repository_without_token_reports_local_only(self) -> None:
        """A bad slug is a local failure; it is still readable with no token."""
        transport = FakeTransport(self.base_responses())
        result = self.module.run_doctor(
            "not-a-repository",
            ENVIRONMENT,
            self.profile,
            token=None,
            token_env="GITHUB_TOKEN",
            transport=transport,
        )

        self.assertEqual(result["local_status"], "FAIL")
        self.assertEqual(result["remote_status"], "SKIP")
        self.assertEqual(self.check(result, "repository")["layer"], "local")
        self.assertEqual(transport.calls, [])

    def test_invalid_repository_with_token_fails_the_remote_layer_closed(self) -> None:
        """A token cannot rescue a slug no remote check can address."""
        result, transport = self.run_doctor(responses=self.base_responses())
        self.assertTrue(result["ok"])

        transport = FakeTransport(self.base_responses())
        result = self.module.run_doctor(
            "not-a-repository",
            ENVIRONMENT,
            self.profile,
            token=TOKEN,
            token_env="GITHUB_TOKEN",
            transport=transport,
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["remote_status"], "FAIL")
        self.assertEqual(self.check(result, "remote-unaddressed")["status"], "FAIL")
        self.assertEqual(self.check(result, "repository")["status"], "FAIL")
        self.assertEqual(transport.calls, [])

    def test_transport_error_fails(self) -> None:
        result, transport = self.run_doctor(error=self.module.TransportError("connection refused"))

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(self.check(result, "transport")["status"], "FAIL")
        self.assertIn("connection refused", self.check(result, "transport")["reason"])
        self.assertEqual(len(transport.calls), 1)

    def test_environment_http_error_fails(self) -> None:
        responses = self.base_responses()
        responses[ENV_URL] = json_response({"message": "Forbidden"}, status=403)

        result, _ = self.run_doctor(responses=responses)

        self.assertFalse(result["ok"])
        self.assertEqual(self.check(result, "environment")["status"], "FAIL")
        self.assertIn("403", self.check(result, "environment")["reason"])

    def run_cli(self, token: str = "cli-secret-token") -> tuple[int, str]:
        transport = FakeTransport(self.base_responses())
        stdout = io.StringIO()
        with mock.patch.object(self.module, "urllib_transport", transport):
            with mock.patch.dict(os.environ, {"DOCTOR_TOKEN": token}, clear=False):
                with contextlib.redirect_stdout(stdout):
                    code = self.module.main(
                        [
                            "--repo",
                            REPO,
                            "--environment",
                            ENVIRONMENT,
                            "--profile",
                            str(self.profile),
                            "--token-env",
                            "DOCTOR_TOKEN",
                            "--json",
                        ]
                    )
        return code, stdout.getvalue()

    def test_json_output_is_deterministic_and_hides_token(self) -> None:
        code_one, output_one = self.run_cli()
        code_two, output_two = self.run_cli()

        self.assertEqual(code_one, 0)
        self.assertEqual(code_two, 0)
        self.assertEqual(output_one, output_two)
        self.assertNotIn("cli-secret-token", output_one)
        data = json.loads(output_one)
        self.assertEqual(data["schema"], "change-harness/doctor/v0.1")
        self.assertEqual(data["status"], "PASS")
        self.assertTrue(data["ok"])
        self.assertEqual(data["counts"], {"pass": 11, "warn": 0, "fail": 0})

    def test_cli_returns_nonzero_on_fail(self) -> None:
        responses = self.base_responses()
        responses[ENV_URL] = json_response({"message": "Not Found"}, status=404)
        transport = FakeTransport(responses)
        stdout = io.StringIO()
        with mock.patch.object(self.module, "urllib_transport", transport):
            with mock.patch.dict(os.environ, {"DOCTOR_TOKEN": TOKEN}, clear=False):
                with contextlib.redirect_stdout(stdout):
                    code = self.module.main(
                        [
                            "--repo",
                            REPO,
                            "--environment",
                            ENVIRONMENT,
                            "--profile",
                            str(self.profile),
                            "--token-env",
                            "DOCTOR_TOKEN",
                            "--json",
                        ]
                    )

        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "FAIL")

    def test_human_output_lists_statuses_and_result(self) -> None:
        result, _ = self.run_doctor()
        text = self.module.render_human(result)

        self.assertIn("PASS profile:", text)
        self.assertIn("PASS environment:", text)
        self.assertIn("RESULT: PASS", text)
        self.assertIn("LAYERS: local=PASS remote=PASS", text)
        self.assertNotIn(TOKEN, text)

    def build_consumer_tree(self) -> Path:
        consumer = self.root / "consumer"
        root_dir = consumer / "root"
        root_dir.mkdir(parents=True)
        # Live root files carry this deployment's own identity, never factory tokens.
        (root_dir / "apps.yaml").write_text("app_id: 123456\n", encoding="utf-8")
        (root_dir / "trustees.yaml").write_text("id: consumer-root\n", encoding="utf-8")
        (root_dir / "authority.yaml").write_text("mode: consumer\n", encoding="utf-8")
        # A clean placeholder template keeps the template-identity check at PASS.
        (root_dir / "apps.example.yaml").write_text(
            "app_id: REPLACE_WITH_YOUR_APP_ID\n", encoding="utf-8"
        )
        return consumer

    def test_root_dir_runs_local_checks_against_consumer_tree(self) -> None:
        consumer = self.build_consumer_tree()

        result, _ = self.run_doctor(root_dir=consumer)

        self.assertTrue(result["ok"])
        for name in ("root-instance", "template-identity", "live-root-identity"):
            check = self.check(result, name)
            self.assertEqual(check["status"], "PASS", check["reason"])
        self.assertIn("consumer", self.check(result, "root-instance")["reason"])

    def test_root_dir_detects_self_hosted_marker(self) -> None:
        consumer = self.root / "selfhost"
        root_dir = consumer / "root"
        root_dir.mkdir(parents=True)
        marker = {
            "schema": "change-harness/self-hosted-root/v0.1",
            "kind": "self-hosting",
            "decision": "docs/decision.md",
            "onboarding": "docs/onboarding.md",
        }
        (root_dir / "self-hosted.json").write_text(json.dumps(marker), encoding="utf-8")
        (consumer / "docs").mkdir(parents=True)
        (consumer / "docs" / "decision.md").write_text("x\n", encoding="utf-8")
        (consumer / "docs" / "onboarding.md").write_text("x\n", encoding="utf-8")

        result, _ = self.run_doctor(root_dir=consumer)

        check = self.check(result, "root-instance")
        self.assertEqual(check["status"], "PASS", check["reason"])
        self.assertIn("self-hosting", check["reason"])

    def test_relative_profile_resolves_against_root_dir(self) -> None:
        consumer = self.root / "consumer"
        (consumer / "profiles").mkdir(parents=True)
        rel_profile = consumer / "profiles" / "change-harness.json"
        rel_profile.write_text(json.dumps(profile_data()), encoding="utf-8")

        resolved = self.module._resolve_profile("profiles/change-harness.json", consumer)

        self.assertEqual(resolved.resolve(), rel_profile.resolve())

    def test_cli_root_dir_targets_consumer_tree(self) -> None:
        consumer = self.build_consumer_tree()
        (consumer / "profiles").mkdir(parents=True)
        consumer_profile = consumer / "profiles" / "change-harness.json"
        consumer_profile.write_text(json.dumps(profile_data()), encoding="utf-8")
        transport = FakeTransport(self.base_responses())
        stdout = io.StringIO()
        with mock.patch.object(self.module, "urllib_transport", transport):
            with mock.patch.dict(os.environ, {"DOCTOR_TOKEN": TOKEN}, clear=False):
                with contextlib.redirect_stdout(stdout):
                    code = self.module.main(
                        [
                            "--repo",
                            REPO,
                            "--root-dir",
                            str(consumer),
                            "--token-env",
                            "DOCTOR_TOKEN",
                            "--json",
                        ]
                    )

        self.assertEqual(code, 0)
        data = json.loads(stdout.getvalue())
        self.assertTrue(data["ok"])
        self.assertEqual(self.check(data, "root-instance")["status"], "PASS")


class RootDeploymentChecksTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "root").mkdir()

    def write(self, relative: str, payload: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")

    def marker(self, **overrides: object) -> None:
        payload = {
            "schema": "change-harness/self-hosted-root/v0.1",
            "kind": "self-hosting",
            "decision": "docs/adr/0007-root-is-per-deployment.md",
            "onboarding": "docs/operations/start/consumer-root.md",
        }
        payload.update(overrides)
        self.write("root/self-hosted.json", json.dumps(payload))
        self.write("docs/adr/0007-root-is-per-deployment.md", "x\n")
        self.write("docs/operations/start/consumer-root.md", "x\n")

    def test_unmarked_tree_is_a_consumer_deployment(self) -> None:
        status, reason = self.module.check_root_instance(self.root)
        self.assertEqual(status, "PASS", reason)
        self.assertIn("consumer", reason)

    def test_valid_marker_passes(self) -> None:
        self.marker()
        status, reason = self.module.check_root_instance(self.root)
        self.assertEqual(status, "PASS", reason)

    def test_marker_with_wrong_schema_fails(self) -> None:
        self.marker(schema="change-harness/self-hosted-root/v9")
        status, reason = self.module.check_root_instance(self.root)
        self.assertEqual(status, "FAIL", reason)

    def test_marker_with_wrong_kind_fails(self) -> None:
        self.marker(kind="consumer")
        status, reason = self.module.check_root_instance(self.root)
        self.assertEqual(status, "FAIL", reason)

    def test_marker_referencing_missing_file_fails(self) -> None:
        self.marker(decision="docs/adr/missing.md")
        status, reason = self.module.check_root_instance(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("decision", reason)

    def test_unreadable_marker_fails(self) -> None:
        self.write("root/self-hosted.json", "not json\n")
        status, reason = self.module.check_root_instance(self.root)
        self.assertEqual(status, "FAIL", reason)

    def test_templates_with_factory_identity_fail(self) -> None:
        self.write("root/apps.example.yaml", "app_id: 5871655\n")
        status, reason = self.module.check_template_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("5871655", reason)

    def test_templates_with_placeholders_pass(self) -> None:
        self.write("root/trustees.example.yaml", "id: REPLACE_WITH_YOUR_TRUSTEE_ID\n")
        status, reason = self.module.check_template_identity(self.root)
        self.assertEqual(status, "PASS", reason)

    def test_absent_templates_on_an_empty_root_pass(self) -> None:
        # A consumer tree that ran the scaffold carries templates; one that
        # never adopted a root has nothing that could inherit factory identity.
        # WARN here made every correctly onboarded consumer read "not clean".
        status, reason = self.module.check_template_identity(self.root)
        self.assertEqual(status, "PASS", reason)
        self.assertIn("nothing to inherit", reason)

    def test_live_root_without_templates_still_fails(self) -> None:
        # A tree that already carries live root files but no templates cannot
        # be checked for factory identity, and it is not a tree we may call
        # clean: the absence of templates is only harmless when root/ is empty.
        self.write("root/apps.yaml", "app_id: 123456\n")
        status, reason = self.module.check_template_identity(self.root)
        self.assertEqual(status, "WARN", reason)
        self.assertIn("no root/*.example.*", reason)

    def test_consumer_live_root_inheriting_factory_identity_fails(self) -> None:
        self.write("root/apps.yaml", "id: ralf003\n")
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("ralf003", reason)

    def test_consumer_live_root_with_own_identity_passes(self) -> None:
        self.write("root/apps.yaml", "app_id: 123456\n")
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "PASS", reason)

    def test_a_correct_consumer_policy_naming_the_harness_repo_passes(self) -> None:
        """``reuse.repository`` is *supposed* to name the harness.

        The scaffold asks for ``REPLACE_WITH_CHANGE_HARNESS_REPOSITORY``, so a
        consumer that fills it in correctly ends up holding the string
        ``Agentic-Harness-Stack/change-harness``. Matching raw text reported
        that as inherited identity, which is a FAIL a new adopter cannot
        resolve: the only way to clear it is to put back a value the scaffold
        told them to replace. This is the shape that reproduced it on a real
        consumer tree.
        """

        self.write(
            "root/lightweight-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/lightweight-policy/v0.1",
                    "epoch": 1,
                    "root_fingerprint": "aa:bb:cc",
                    "reuse": {
                        "repository": "Agentic-Harness-Stack/change-harness",
                        "ref": "0" * 40,
                    },
                    "apps": {
                        "adjudicator": {"app_id": 111, "installation_id": 222},
                        "merger": {"app_id": 333, "installation_id": 444},
                    },
                },
                indent=2,
            ),
        )
        self.write("root/trustees.yaml", "threshold: 1\ntrustees:\n  - id: my-org-owner\n")
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "PASS", reason)

    def test_dropping_the_reuse_block_does_not_hide_stolen_identity(self) -> None:
        """The exemption must cover only ``reuse``, not the rest of the file.

        Without this, the fix above could be satisfied by ignoring the whole
        policy document, which would let a tree that copied the factory's App
        ids pass.
        """

        self.write(
            "root/lightweight-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/lightweight-policy/v0.1",
                    "epoch": 1,
                    "root_fingerprint": "aa:bb:cc",
                    "reuse": {
                        "repository": "Agentic-Harness-Stack/change-harness",
                        "ref": "0" * 40,
                    },
                    "apps": {
                        "adjudicator": {"app_id": 5871655, "installation_id": 222},
                        "merger": {"app_id": 333, "installation_id": 444},
                    },
                },
                indent=2,
            ),
        )
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("5871655", reason)

    def test_adopter_policy_approved_by_is_not_a_deployment_identity(self) -> None:
        """``approved_by`` records a person, not the deployment a tree came from.

        A consumer that names a real reviewer in ``boundary_allowlist`` ends up
        holding the harness maintainer's handle there, which is correct policy
        content. Reading it as inherited identity produced a FAIL the adopter
        could not fix without falsifying its own approval trail.
        """

        self.write(
            "root/lightweight-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/lightweight-policy/v0.1",
                    "epoch": 1,
                    "root_fingerprint": "aa:bb:cc",
                    "reuse": {
                        "repository": "Agentic-Harness-Stack/change-harness",
                        "ref": "0" * 40,
                    },
                    "apps": {
                        "adjudicator": {"app_id": 111, "installation_id": 222},
                        "merger": {"app_id": 333, "installation_id": 444},
                    },
                    "boundary_allowlist": [
                        {"kind": "reviewer", "approved_by": "ralf003"}
                    ],
                },
                indent=2,
            ),
        )
        self.write("root/trustees.yaml", "threshold: 1\ntrustees:\n  - id: my-org-owner\n")
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "PASS", reason)

    def test_approved_by_exemption_does_not_hide_a_copied_app_id(self) -> None:
        """Dropping the ``approved_by`` value must not excuse a copied App id.

        The exemption is one field wide. A tree that also copied the factory's
        adjudicator App id into ``apps`` is still inheriting an identity and
        must FAIL on that field.
        """

        self.write(
            "root/lightweight-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/lightweight-policy/v0.1",
                    "epoch": 1,
                    "root_fingerprint": "aa:bb:cc",
                    "reuse": {
                        "repository": "Agentic-Harness-Stack/change-harness",
                        "ref": "0" * 40,
                    },
                    "apps": {
                        "adjudicator": {"app_id": 5871655, "installation_id": 222},
                        "merger": {"app_id": 333, "installation_id": 444},
                    },
                    "boundary_allowlist": [
                        {"kind": "reviewer", "approved_by": "ralf003"}
                    ],
                },
                indent=2,
            ),
        )
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("5871655", reason)

    def test_reuse_block_still_fails_when_it_names_the_harness_tree(self) -> None:
        """The reuse / approved_by exemptions must not blanket-hide a factory tree.

        A policy that names the harness in ``reuse`` and a maintainer in
        ``approved_by`` looks like an adopter until you read ``apps.yaml``,
        which still holds a factory App id (``5875157``). Both exemptions are
        one-field-wide, so that copied id must still FAIL; the adjacent
        ``test_dropping_the_reuse_block_does_not_hide_stolen_identity`` pins the
        same guarantee for App ids inside the policy itself.
        """

        self.write(
            "root/lightweight-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/lightweight-policy/v0.1",
                    "epoch": 1,
                    "root_fingerprint": "aa:bb:cc",
                    "reuse": {
                        "repository": "Agentic-Harness-Stack/change-harness",
                        "ref": "0" * 40,
                    },
                    "apps": {
                        "adjudicator": {"app_id": 111, "installation_id": 222},
                        "merger": {"app_id": 333, "installation_id": 444},
                    },
                    "boundary_allowlist": [
                        {"kind": "reviewer", "approved_by": "ralf003"}
                    ],
                },
                indent=2,
            ),
        )
        # ``reuse`` without identity is the passing shape the adopter test uses;
        # here the same document must still fail once the reused ref names the
        # factory's own adoption, proving the reuse block was not blanket-trusted.
        self.write("root/apps.yaml", "app_id: 5875157\n")
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("5875157", reason)

    def test_consumer_live_root_with_unfilled_placeholders_fails(self) -> None:
        self.write("root/trustees.yaml", "id: REPLACE_WITH_YOUR_TRUSTEE_ID\n")
        self.write("root/apps.yaml", "app_id: 123456\n")
        self.write("root/authority.yaml", "root: REPLACE_WITH_YOUR_ROOT_PRINCIPAL\n")
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("REPLACE_WITH_YOUR_TRUSTEE_ID", reason)

    def test_consumer_live_root_with_digest_placeholder_fails(self) -> None:
        for name in ("trustees.yaml", "apps.yaml", "authority.yaml"):
            self.write(f"root/{name}", "id: filled\n")
        self.write("root/gates.lock", "gate_scripts_digest: sha256:REPLACE_WITH_COMPUTED_DIGEST\n")
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("sha256:REPLACE_WITH_COMPUTED_DIGEST", reason)

    def test_consumer_live_root_placeholders_in_policy_and_lock_fail(self) -> None:
        for name in ("trustees.yaml", "apps.yaml", "authority.yaml"):
            self.write(f"root/{name}", "id: filled\n")
        self.write("root/gates.lock", "root: REPLACE_WITH_ROOT_FINGERPRINT\n")
        self.write("root/trust-policy.json", '{"root": "REPLACE_WITH_ROOT_FINGERPRINT"}\n')
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("gates.lock", reason)
        self.assertIn("trust-policy.json", reason)

    def test_consumer_live_root_fully_filled_passes(self) -> None:
        for name in ("trustees.yaml", "apps.yaml", "authority.yaml"):
            self.write(f"root/{name}", "id: filled\n")
        self.write("root/gates.lock", f"gate_scripts_digest: sha256:{'a' * 64}\n")
        fill = "sha256:" + "b" * 64
        self.write("root/trust-policy.json", f'{{"root": "{fill}"}}\n')
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "PASS", reason)
        self.assertIn("REPLACE_WITH_", reason)

    def test_self_hosted_tree_may_keep_its_live_identity(self) -> None:
        self.marker()
        self.write("root/apps.yaml", "app_id: 5871655\n")
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "PASS", reason)

    def test_live_root_scope_covers_every_scaffolded_root_file(self) -> None:
        """A file the scaffold copies with placeholders must be audited.

        This is the #480 review blocker, pinned: `init_consumer_root.py` writes
        seat-registry/standing-grants into root/ with markers in them, and
        `docs/operations/start/consumer-root.md` lists them as consumer-supplied. A
        file that is scaffolded but not audited is a tree that reports PASS
        while still holding the scaffold.
        """
        scaffold_targets = set(self.module.LIVE_ROOT_NAMES)
        init = REPO_ROOT / "scripts" / "init_consumer_root.py"
        text = init.read_text(encoding="utf-8")
        copied = set()
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith('"') and '": "root/' in stripped:
                copied.add(stripped.split('": "root/', 1)[1].rstrip('",'))
        self.assertTrue(copied, "could not read the scaffold targets")
        # trust-policy.json is copied by onboard, not by init_consumer_root; it
        # is audited anyway, so only a one-way containment is required here.
        # A tree carries trust-policy.json (full) or lightweight-policy.json
        # (lightweight), never both; being audited for either is enough.
        missing = copied - scaffold_targets - {"lightweight-policy.json"}
        self.assertEqual(missing, set(), f"scaffolded but not audited: {sorted(missing)}")

    def test_consumer_live_root_with_an_unfilled_seat_file_fails(self) -> None:
        for name in ("trustees.yaml", "apps.yaml", "authority.yaml"):
            self.write(f"root/{name}", "id: filled\n")
        self.write("root/gates.lock", f"gate_scripts_digest: sha256:{'a' * 64}\n")
        self.write("root/trust-policy.json", f'{{"root": "sha256:{'b' * 64}"}}\n')
        self.write("root/seat-registry.example.json", '{"issued_by": "filled"}\n')
        self.write(
            "root/standing-grants.example.json",
            '{"issued_by": "REPLACE_WITH_YOUR_ROOT_KEY_ID"}\n',
        )
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("standing-grants.example.json", reason)

    def test_a_lightweight_tree_with_an_unfilled_policy_fails(self) -> None:
        """The lightweight mode carries lightweight-policy.json, not trust-policy.json.

        Auditing only the full-mode document would let a lightweight tree report
        PASS with its policy still holding the scaffold's markers.
        """
        for name in ("trustees.yaml", "apps.yaml", "authority.yaml"):
            self.write(f"root/{name}", "id: filled\n")
        self.write("root/gates.lock", f"gate_scripts_digest: sha256:{'a' * 64}\n")
        self.write(
            "root/lightweight-policy.json",
            '{"valid_until": "REPLACE_WITH_YYYY-MM-DD"}\n',
        )
        status, reason = self.module.check_live_root_identity(self.root)
        self.assertEqual(status, "FAIL", reason)
        self.assertIn("lightweight-policy.json", reason)

    def test_this_repository_passes_the_local_root_checks(self) -> None:
        for check in (
            self.module.check_root_instance,
            self.module.check_template_identity,
            self.module.check_live_root_identity,
        ):
            with self.subTest(check=check.__name__):
                status, reason = check(REPO_ROOT)
                self.assertEqual(status, "PASS", reason)

    def test_this_repository_passes_the_local_doctor_layer(self) -> None:
        """Run the real doctor over this checkout, with no token."""
        result = self.module.run_doctor(
            "Agentic-Harness-Stack/change-harness",
            "admission",
            REPO_ROOT / "profiles" / "change-harness.json",
            token=None,
        )

        self.assertEqual(result["local_status"], "PASS", result["checks"])
        self.assertEqual(result["remote_status"], "SKIP")
        self.assertTrue(result["local_ok"])
        self.assertTrue(result["ok"])

    def test_this_repository_root_metadata_paths_exist(self) -> None:
        """Every repository path named by root metadata must resolve here.

        A self-hosting marker or trustee ceremony pointer to a path that no
        longer exists is not a cosmetic docs bug: doctor's root-instance check
        fails the tree, and an operator following the pointer finds nothing.
        """

        marker = json.loads(
            (REPO_ROOT / "root" / "self-hosted.json").read_text(encoding="utf-8")
        )
        self.assertEqual(marker.get("schema"), self.module.SELF_HOSTED_SCHEMA)
        self.assertEqual(marker.get("kind"), "self-hosting")
        for key in ("decision", "onboarding"):
            with self.subTest(marker_key=key):
                relative = marker.get(key)
                self.assertIsInstance(relative, str)
                self.assertTrue(
                    (REPO_ROOT / relative).is_file(),
                    f"root/self-hosted.json {key} names a missing path: {relative}",
                )
        for pattern in marker.get("templates", []):
            with self.subTest(template=pattern):
                self.assertTrue(
                    list(REPO_ROOT.glob(pattern)),
                    f"root/self-hosted.json template names no files: {pattern}",
                )

        trustees = (REPO_ROOT / "root" / "trustees.yaml").read_text(encoding="utf-8")
        match = re.search(r"^ceremony:\s*(\S+)\s*$", trustees, re.MULTILINE)
        self.assertIsNotNone(match, "root/trustees.yaml must name its ceremony document")
        ceremony = match.group(1)
        self.assertTrue(
            (REPO_ROOT / ceremony).is_file(),
            f"root/trustees.yaml ceremony names a missing path: {ceremony}",
        )


if __name__ == "__main__":
    unittest.main()