"""Characterization tests for github_settings.py ruleset planning.

Part of #321 (one hotspot per PR): `_plan_rulesets` is 151 lines with
cyclomatic complexity ~35 and the module had 74% branch coverage. These
tests pin CURRENT behaviour before any behaviour-preserving refactor.

Two layers are characterized:

1. The planning method itself, called directly with empty result lists so
   the App/environment stages cannot interfere. This pins the exact HTTP
   shape validation, the organization-owned-ruleset refusal, the 404
   fallback, and classic branch protection handling.
2. The pure helpers underneath it (_apply_ruleset, _merge_ruleset_payload,
   etc.), including their exact error messages and deepcopy isolation.

All tests use a local in-memory transport: no network, no writes, and no
test-to-test imports (the suite's zero-tolerance ratchet in
tests/contract/test_helpers_contract.py forbids importing another test module;
shared evidence fixtures live in helpers.py, but the settings transport is
specific to this module and stays here).
"""

from __future__ import annotations

import copy
import unittest

from change_harness.github_settings import (
    APP_BOUND_CHECKS,
    DEFAULT_API_BASE,
    MANAGED_RULESET_NAME,
    REQUIRED_CHECK,
    GitHubSettingsClient,
    GitHubSettingsError,
    HttpResponse,
    SettingsAction,
    SettingsCheck,
    SettingsConfig,
    SettingsPlan,
    TransportError,
    _apply_branch_protection,
    _apply_ruleset,
    _check_contexts,
    _create_ruleset_payload,
    _CurrentSettings,
    _describe_missing,
    _desired_rules,
    _merge_ruleset_payload,
    _rule_type,
    _ruleset_targets_branch,
    _safe_message,
    _writable_ruleset,
)

TOKEN = "test-token-value"
REPO = "owner/repo"
REPO_URL = f"{DEFAULT_API_BASE}/repos/{REPO}"
RULESETS_URL = f"{REPO_URL}/rulesets?per_page=100"
PROTECTION_URL = f"{REPO_URL}/branches/main/protection"


def status_rule(contexts: list[str], app_id: int = 123) -> dict:
    entries = []
    for context in contexts:
        entry = {"context": context}
        if context in APP_BOUND_CHECKS:
            entry["integration_id"] = app_id
        entries.append(entry)
    return {
        "type": "required_status_checks",
        "parameters": {
            "strict_required_status_checks_policy": False,
            "required_status_checks": entries,
        },
    }


def all_rules(contexts: list[str] | None = None) -> list[dict]:
    return [
        status_rule(contexts or [REQUIRED_CHECK]),
        {"type": "non_fast_forward"},
        {"type": "deletion"},
        {"type": "required_linear_history"},
    ]


def ruleset(
    ruleset_id: int,
    *,
    name: str = MANAGED_RULESET_NAME,
    rules: list[dict] | None = None,
    active: bool = True,
    include: list[str] | None = None,
) -> dict:
    return {
        "id": ruleset_id,
        "name": name,
        "target": "branch",
        "enforcement": "active" if active else "evaluate",
        "source_type": "Repository",
        "conditions": {
            "ref_name": {
                "include": include or ["refs/heads/main"],
                "exclude": [],
            }
        },
        "rules": rules if rules is not None else all_rules(),
    }


class RulesetsTransport:
    """Minimal read-only GitHub transport for the ruleset endpoints."""

    def __init__(self) -> None:
        self.entries: list[dict] = []
        self.details: dict[int, object] = {}
        self.overrides: dict[tuple[str, str], HttpResponse] = {}
        self.protection: HttpResponse = HttpResponse(404, {"message": "Not Found"})
        self.calls: list[tuple[str, str, str | None, object]] = []

    def add_ruleset(self, detail: dict) -> dict:
        self.entries.append(
            {
                "id": detail["id"],
                "name": detail["name"],
                "target": detail["target"],
                "enforcement": detail["enforcement"],
                "source_type": detail.get("source_type", "Repository"),
            }
        )
        self.details[detail["id"]] = detail
        return detail

    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: object = None,
    ) -> HttpResponse:
        self.calls.append((method, url, token, payload))
        override = self.overrides.get((method, url))
        if override is not None:
            return override
        if method == "GET" and url == REPO_URL:
            return HttpResponse(200, {"full_name": REPO})
        if method == "GET" and url == RULESETS_URL:
            return HttpResponse(200, list(self.entries))
        if method == "GET" and url.startswith(f"{REPO_URL}/rulesets/"):
            ruleset_id = int(url.rsplit("/", 1)[1])
            if ruleset_id in self.details:
                return HttpResponse(200, self.details[ruleset_id])
            return HttpResponse(404, {"message": "Not Found"})
        if method == "GET" and url == PROTECTION_URL:
            return self.protection
        raise AssertionError(f"unexpected request {method} {url}")


def config(**overrides: object) -> SettingsConfig:
    values: dict[str, object] = {"repository": REPO, "app_id": 123}
    values.update(overrides)
    return SettingsConfig(**values)  # type: ignore[arg-type]


def full_detail(**overrides: object) -> dict:
    detail = ruleset(1, rules=all_rules())
    detail.update(overrides)
    return detail


class RulesetPlanTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = RulesetsTransport()

    def client(self, **overrides: object) -> GitHubSettingsClient:
        return GitHubSettingsClient(self.fake, config(**overrides), TOKEN)

    def plan_rulesets(self, **overrides: object) -> dict:
        actions: list = []
        blockers: list[str] = []
        warnings: list[str] = []
        checks: list[SettingsCheck] = []
        self.client(**overrides)._plan_rulesets(
            actions, blockers, warnings, checks
        )
        return {
            "actions": actions,
            "blockers": blockers,
            "warnings": warnings,
            "checks": checks,
        }

    def override_rulesets(self, status: int, payload: object) -> None:
        self.fake.overrides[("GET", RULESETS_URL)] = HttpResponse(status, payload)


class RulesetListShapeTests(RulesetPlanTestCase):
    """Fail-closed validation of the GET /rulesets response."""

    def test_unexpected_list_status_reports_permission_action(self) -> None:
        self.override_rulesets(500, {"message": "server boom"})
        with self.assertRaisesRegex(
            GitHubSettingsError,
            r"GitHub GET .*/rulesets\?per_page=100 failed with HTTP 500: server boom\. "
            r"Action: grant the token Administration: read\.",
        ):
            self.plan_rulesets()

    def test_401_list_status_is_rejected_by_the_transport_wrapper(self) -> None:
        self.override_rulesets(401, {"message": "Bad credentials"})
        with self.assertRaisesRegex(
            GitHubSettingsError, "provide a valid GitHub token"
        ):
            self.plan_rulesets()

    def test_403_list_status_is_rejected_by_the_transport_wrapper(self) -> None:
        self.override_rulesets(403, {"message": "Resource not accessible"})
        with self.assertRaisesRegex(
            GitHubSettingsError, "grant the token Administration: read"
        ):
            self.plan_rulesets()

    def test_list_payload_must_be_an_array(self) -> None:
        self.override_rulesets(200, {"total_count": 0})
        with self.assertRaisesRegex(
            GitHubSettingsError, "ruleset list response is not a JSON array"
        ):
            self.plan_rulesets()

    def test_list_entry_must_be_a_mapping(self) -> None:
        self.override_rulesets(200, [7])
        with self.assertRaisesRegex(
            GitHubSettingsError, "ruleset list entry is malformed"
        ):
            self.plan_rulesets()

    def test_missing_id_is_rejected(self) -> None:
        self.override_rulesets(200, [{"name": "x", "target": "branch"}])
        with self.assertRaisesRegex(
            GitHubSettingsError, "ruleset list entry is missing a positive id"
        ):
            self.plan_rulesets()

    def test_bool_and_string_ids_are_rejected(self) -> None:
        for bad_id in (True, "1", 1.5, None):
            with self.subTest(bad_id=bad_id):
                self.override_rulesets(
                    200, [{"id": bad_id, "name": "x", "target": "branch"}]
                )
                with self.assertRaisesRegex(
                    GitHubSettingsError, "ruleset list entry is missing a positive id"
                ):
                    self.plan_rulesets()

    def test_zero_id_is_accepted_currently(self) -> None:
        # Characterization of the CURRENT guard: it only checks int and not
        # bool; it does not reject non-positive values. A refactor that
        # tightens this must update this test consciously. Note that a
        # converged managed ruleset returns early without appending the
        # "main-ruleset" check, so the proof here is the detail request.
        detail = ruleset(0, rules=all_rules())
        self.fake.add_ruleset(detail)
        result = self.plan_rulesets()
        self.assertEqual(result["actions"], [])
        self.assertEqual(result["blockers"], [])
        detail_urls = [
            url
            for method, url, _token, _payload in self.fake.calls
            if method == "GET" and url.startswith(f"{REPO_URL}/rulesets/")
        ]
        self.assertIn(f"{REPO_URL}/rulesets/0", detail_urls)

    def test_missing_empty_or_non_string_name_is_rejected(self) -> None:
        for bad_name in (None, "", 7, []):
            with self.subTest(bad_name=bad_name):
                self.override_rulesets(
                    200, [{"id": 1, "name": bad_name, "target": "branch"}]
                )
                with self.assertRaisesRegex(
                    GitHubSettingsError, "ruleset list entry is missing a name"
                ):
                    self.plan_rulesets()

    def test_non_branch_target_is_skipped_without_a_detail_request(self) -> None:
        self.override_rulesets(
            200, [{"id": 9, "name": "tag-ruleset", "target": "tag"}]
        )
        result = self.plan_rulesets()
        detail_calls = [
            (method, url)
            for method, url, _token, _payload in self.fake.calls
            if url.startswith(f"{REPO_URL}/rulesets/")
        ]
        self.assertEqual(detail_calls, [])
        self.assertEqual(
            [action.kind for action in result["actions"]], ["create-ruleset"]
        )

    def test_unexpected_detail_status_reports_permission_action(self) -> None:
        self.override_rulesets(
            200, [{"id": 1, "name": "custom", "target": "branch"}]
        )
        detail_url = f"{REPO_URL}/rulesets/1"
        self.fake.overrides[("GET", detail_url)] = HttpResponse(500, {})
        with self.assertRaisesRegex(
            GitHubSettingsError, "failed with HTTP 500.*Administration: read"
        ):
            self.plan_rulesets()

    def test_detail_payload_must_be_an_object(self) -> None:
        self.override_rulesets(
            200, [{"id": 1, "name": "custom", "target": "branch"}]
        )
        self.fake.overrides[("GET", f"{REPO_URL}/rulesets/1")] = HttpResponse(
            200, ["not-an-object"]
        )
        with self.assertRaisesRegex(
            GitHubSettingsError, "ruleset 1 response is not an object"
        ):
            self.plan_rulesets()

    def test_organization_owned_managed_ruleset_is_not_taken_over(self) -> None:
        # Characterization: the planner refuses to PUT an org-owned ruleset
        # (no update action, no writes) and records a blocker. It still
        # proposes a create action afterwards; that is safe only because a
        # blocker makes apply() fail closed. The next test pins that guard.
        detail = full_detail(source_type="Organization")
        self.fake.add_ruleset(detail)
        result = self.plan_rulesets()
        self.assertFalse(
            any(action.kind == "update-ruleset" for action in result["actions"])
        )
        self.assertTrue(
            any("owned by the organization" in item for item in result["blockers"])
        )
        self.assertFalse(
            any(
                method != "GET"
                for method, _url, _token, _payload in self.fake.calls
            )
        )

    def test_organization_owned_blocker_prevents_any_apply(self) -> None:
        # Even though a create action is proposed, apply() must refuse
        # before issuing ANY request when a blocker is present. Feeding the
        # plan directly isolates the guard from the other planning stages.
        plan = SettingsPlan(
            actions=(
                SettingsAction(
                    kind="create-ruleset",
                    summary="create ruleset",
                    method="POST",
                    url=f"{REPO_URL}/rulesets",
                    payload={},
                ),
            ),
            blockers=(
                "ruleset 'change-harness-gate' is owned by the organization. "
                "Action: ask an organization owner to update or remove it.",
            ),
        )
        client = self.client()
        with self.assertRaisesRegex(
            GitHubSettingsError, "resolve the manual action first"
        ):
            client.apply(plan)
        self.assertEqual(self.fake.calls, [])

    def test_managed_ruleset_already_converged_has_no_update(self) -> None:
        self.fake.add_ruleset(full_detail())
        result = self.plan_rulesets()
        self.assertEqual(result["actions"], [])
        self.assertEqual(result["blockers"], [])

    def test_404_rulesets_falls_back_to_classic_protection(self) -> None:
        self.override_rulesets(404, {"message": "Not Found"})
        self.fake.protection = HttpResponse(
            200,
            {
                "required_status_checks": {
                    "contexts": [REQUIRED_CHECK],
                    "checks": [{"context": REQUIRED_CHECK, "app_id": 123}],
                },
                "allow_force_pushes": {"enabled": False},
                "allow_deletions": {"enabled": False},
                "required_linear_history": {"enabled": True},
            },
        )
        result = self.plan_rulesets()
        self.assertEqual(result["actions"], [])
        self.assertEqual(result["blockers"], [])
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("HTTP 404", result["warnings"][0])
        self.assertIn("classic branch protection", result["warnings"][0])
        self.assertIn("main-ruleset", [check.name for check in result["checks"]])

    def test_404_rulesets_with_context_only_classic_check_blocks(self) -> None:
        self.override_rulesets(404, {"message": "Not Found"})
        self.fake.protection = HttpResponse(
            200,
            {
                "required_status_checks": {"contexts": [REQUIRED_CHECK]},
                "allow_force_pushes": {"enabled": False},
                "allow_deletions": {"enabled": False},
                "required_linear_history": {"enabled": True},
            },
        )
        result = self.plan_rulesets()
        self.assertEqual(result["actions"], [])
        self.assertTrue(
            any("rulesets are unavailable" in item for item in result["blockers"])
        )
        self.assertTrue(
            any(REQUIRED_CHECK in item for item in result["blockers"])
        )

    def test_404_rulesets_without_protection_blocks_creation(self) -> None:
        self.override_rulesets(404, {"message": "Not Found"})
        result = self.plan_rulesets()
        self.assertEqual(result["actions"], [])
        self.assertTrue(
            any("rulesets are unavailable" in item for item in result["blockers"])
        )

    def test_protection_payload_must_be_an_object(self) -> None:
        self.override_rulesets(200, [])
        self.fake.overrides[("GET", PROTECTION_URL)] = HttpResponse(200, [1, 2])
        with self.assertRaisesRegex(
            GitHubSettingsError, "branch protection response is not a JSON object"
        ):
            self.plan_rulesets()

    def test_unexpected_protection_status_reports_permission_action(self) -> None:
        self.override_rulesets(200, [])
        self.fake.overrides[("GET", PROTECTION_URL)] = HttpResponse(500, {})
        with self.assertRaisesRegex(
            GitHubSettingsError, "failed with HTTP 500.*Administration: read"
        ):
            self.plan_rulesets()

    def test_create_action_summary_describes_every_missing_item(self) -> None:
        self.override_rulesets(200, [])
        result = self.plan_rulesets()
        actions = result["actions"]
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].kind, "create-ruleset")
        self.assertEqual(actions[0].method, "POST")
        summary = actions[0].summary
        self.assertIn("required check(s) 'change-harness/verdict'", summary)
        for rule in ("block force pushes", "block branch deletion",
                     "require linear history"):
            self.assertIn(rule, summary)

    def test_merge_queue_missing_rule_is_in_the_create_summary(self) -> None:
        self.override_rulesets(200, [])
        result = self.plan_rulesets(merge_queue_enabled=True)
        self.assertEqual(len(result["actions"]), 1)
        self.assertIn("require merge queue", result["actions"][0].summary)

    def test_custom_ruleset_satisfies_without_managed_ruleset(self) -> None:
        self.fake.add_ruleset(ruleset(4, name="custom"))
        result = self.plan_rulesets()
        self.assertEqual(result["actions"], [])
        self.assertIn("main-ruleset", [check.name for check in result["checks"]])


class PureHelperTests(unittest.TestCase):
    """Exact contracts of the helpers feeding _plan_rulesets."""

    def test_rule_type_requires_a_mapping_with_string_type(self) -> None:
        for bad in (None, 3, "x", [], {"type": 7}):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(
                    GitHubSettingsError, "ruleset contains a malformed rule"
                ):
                    _rule_type(bad)
        self.assertEqual(_rule_type({"type": "deletion"}), "deletion")

    def test_check_contexts_ignores_malformed_inputs(self) -> None:
        self.assertEqual(_check_contexts(None), set())
        self.assertEqual(_check_contexts({"required_status_checks": "x"}), set())
        self.assertEqual(
            _check_contexts(
                {
                    "required_status_checks": [
                        {"context": "a"},
                        {"context": 7},
                        3,
                        {},
                        {"context": "b"},
                    ]
                }
            ),
            {"a", "b"},
        )

    def test_ruleset_targets_branch_shape_guards(self) -> None:
        self.assertFalse(_ruleset_targets_branch({}, "main"))
        self.assertFalse(
            _ruleset_targets_branch({"conditions": {"ref_name": {}}}, "main")
        )
        self.assertFalse(
            _ruleset_targets_branch(
                {"conditions": {"ref_name": {"include": "main"}}}, "main"
            )
        )
        for accepted in ("refs/heads/main", "~DEFAULT_BRANCH", "~ALL"):
            with self.subTest(accepted=accepted):
                self.assertTrue(
                    _ruleset_targets_branch(
                        {"conditions": {"ref_name": {"include": [accepted]}}},
                        "main",
                    )
                )
        self.assertFalse(
            _ruleset_targets_branch(
                {"conditions": {"ref_name": {"include": ["refs/heads/dev", 7]}}},
                "main",
            )
        )

    def test_apply_ruleset_ignores_inactive_or_non_branch(self) -> None:
        current = _CurrentSettings(checks=set())
        _apply_ruleset(current, full_detail(enforcement="evaluate"), "main")
        self.assertEqual(current.checks, set())
        _apply_ruleset(current, full_detail(target="tag"), "main")
        self.assertEqual(current.checks, set())

    def test_apply_ruleset_requires_a_rules_list(self) -> None:
        with self.assertRaisesRegex(
            GitHubSettingsError, "ruleset is missing its rules list"
        ):
            _apply_ruleset(
                _CurrentSettings(checks=set()), full_detail(rules="oops"), "main"
            )

    def test_apply_ruleset_populates_every_flag(self) -> None:
        rules = all_rules() + [
            {"type": "merge_queue", "parameters": {"merge_method": "squash"}}
        ]
        current = _CurrentSettings(checks=set())
        _apply_ruleset(current, full_detail(rules=rules), "main")
        self.assertEqual(current.checks, {REQUIRED_CHECK})
        self.assertTrue(current.non_fast_forward)
        self.assertTrue(current.deletion)
        self.assertTrue(current.linear_history)
        self.assertTrue(current.merge_queue)
        self.assertEqual(current.merge_method, "SQUASH")

    def test_apply_ruleset_ignores_a_non_matching_ref(self) -> None:
        current = _CurrentSettings(checks=set())
        _apply_ruleset(
            current,
            full_detail(
                conditions={
                    "ref_name": {"include": ["refs/heads/dev"], "exclude": []}
                }
            ),
            "main",
        )
        self.assertEqual(current.checks, set())

    def test_apply_branch_protection_reads_both_context_shapes(self) -> None:
        current = _CurrentSettings(checks=set())
        _apply_branch_protection(
            current,
            {
                "required_status_checks": {
                    "contexts": ["a", 7],
                    "checks": [{"context": "b"}, {"context": 8}, 3],
                },
                "allow_force_pushes": {"enabled": False},
                "allow_deletions": {"enabled": False},
                "required_linear_history": {"enabled": True},
            },
        )
        self.assertEqual(current.checks, {"a", "b"})
        self.assertTrue(current.non_fast_forward)
        self.assertTrue(current.deletion)
        self.assertTrue(current.linear_history)

    def test_apply_branch_protection_ignores_wrong_types(self) -> None:
        current = _CurrentSettings(checks=set())
        _apply_branch_protection(
            current,
            {
                "required_status_checks": "nope",
                "allow_force_pushes": True,
                "allow_deletions": {"enabled": True},
                "required_linear_history": {"enabled": False},
            },
        )
        self.assertEqual(current.checks, set())
        self.assertFalse(current.non_fast_forward)
        self.assertFalse(current.deletion)
        self.assertFalse(current.linear_history)

    def test_desired_rules_respects_every_switch(self) -> None:
        self.assertEqual(
            [rule["type"] for rule in _desired_rules(config())],
            [
                "required_status_checks",
                "non_fast_forward",
                "deletion",
                "required_linear_history",
            ],
        )
        self.assertEqual(
            [
                rule["type"]
                for rule in _desired_rules(
                    config(
                        block_force_push=False,
                        block_deletion=False,
                        require_linear_history=False,
                    )
                )
            ],
            ["required_status_checks"],
        )
        self.assertEqual(
            [
                rule["type"]
                for rule in _desired_rules(config(merge_queue_enabled=True))
            ][-1],
            "merge_queue",
        )

    def test_create_ruleset_payload_shape(self) -> None:
        payload = _create_ruleset_payload(config())
        self.assertEqual(payload["name"], MANAGED_RULESET_NAME)
        self.assertEqual(payload["target"], "branch")
        self.assertEqual(payload["enforcement"], "active")
        self.assertEqual(
            payload["conditions"]["ref_name"]["include"], ["refs/heads/main"]
        )
        self.assertEqual(payload["bypass_actors"], [])
        self.assertEqual(
            [rule["type"] for rule in payload["rules"]][0],
            "required_status_checks",
        )

    def test_writable_ruleset_deep_copies_inputs(self) -> None:
        detail = full_detail(bypass_actors=[{"actor_id": 1}])
        snapshot = copy.deepcopy(detail)
        writable = _writable_ruleset(detail)
        writable["conditions"]["ref_name"]["include"].append("other")
        writable["rules"].append({"type": "x"})
        writable["bypass_actors"].append({"actor_id": 2})
        self.assertEqual(detail, snapshot)

    def test_merge_ruleset_payload_builds_missing_conditions(self) -> None:
        detail = {
            "name": "old-name",
            "target": "tag",
            "enforcement": "evaluate",
            "rules": [],
        }
        merged = _merge_ruleset_payload(detail, config())
        self.assertEqual(merged["name"], MANAGED_RULESET_NAME)
        self.assertEqual(merged["target"], "branch")
        self.assertEqual(merged["enforcement"], "active")
        self.assertEqual(
            merged["conditions"]["ref_name"]["include"], ["refs/heads/main"]
        )
        self.assertEqual(merged["conditions"]["ref_name"]["exclude"], [])
        types = [rule["type"] for rule in merged["rules"]]
        self.assertEqual(types[0], "required_status_checks")
        self.assertIn("non_fast_forward", types)
        self.assertEqual(detail["target"], "tag")

    def test_merge_ruleset_payload_rejects_malformed_conditions(self) -> None:
        cases = [
            ({"conditions": "bad"}, "managed ruleset conditions are malformed"),
            (
                {"conditions": {"ref_name": "bad"}},
                "managed ruleset ref_name conditions are malformed",
            ),
            (
                {"conditions": {"ref_name": {"include": "bad", "exclude": []}}},
                "managed ruleset include conditions are malformed",
            ),
            ({"rules": "bad"}, "managed ruleset is missing its rules list"),
            (
                {"rules": [{"type": "required_status_checks",
                            "parameters": "bad"}]},
                "managed ruleset required_status_checks parameters are malformed",
            ),
        ]
        for overrides, expected in cases:
            with self.subTest(expected=expected):
                detail = full_detail()
                detail.update(overrides)
                with self.assertRaisesRegex(GitHubSettingsError, expected):
                    _merge_ruleset_payload(detail, config())

    def test_merge_ruleset_payload_updates_existing_merge_queue_method(self) -> None:
        detail = full_detail(
            rules=all_rules()
            + [{"type": "merge_queue", "parameters": {"merge_method": "MERGE"}}]
        )
        merged = _merge_ruleset_payload(
            detail, config(merge_queue_enabled=True, merge_queue_method="SQUASH")
        )
        queue_rules = [
            rule for rule in merged["rules"] if rule["type"] == "merge_queue"
        ]
        self.assertEqual(len(queue_rules), 1)
        self.assertEqual(queue_rules[0]["parameters"]["merge_method"], "SQUASH")
        self.assertEqual(
            detail["rules"][-1]["parameters"]["merge_method"], "MERGE"
        )

    def test_merge_ruleset_payload_appends_missing_merge_queue(self) -> None:
        merged = _merge_ruleset_payload(
            full_detail(), config(merge_queue_enabled=True)
        )
        queue_rules = [
            rule for rule in merged["rules"] if rule["type"] == "merge_queue"
        ]
        self.assertEqual(len(queue_rules), 1)
        self.assertEqual(queue_rules[0]["parameters"]["merge_method"], "SQUASH")

    def test_merge_ruleset_payload_preserves_bypass_actors(self) -> None:
        merged = _merge_ruleset_payload(
            full_detail(bypass_actors=[{"actor_id": 7}]), config()
        )
        self.assertEqual(merged["bypass_actors"], [{"actor_id": 7}])

    def test_merge_ruleset_payload_is_idempotent(self) -> None:
        cfg = config()
        first = _merge_ruleset_payload(full_detail(), cfg)
        second = _merge_ruleset_payload(first, cfg)
        self.assertEqual(second, first)

    def test_safe_message_truncates_and_rejects_wrong_types(self) -> None:
        self.assertEqual(_safe_message(None), "")
        self.assertEqual(_safe_message({"message": 7}), "")
        self.assertEqual(_safe_message({"message": ""}), "")
        self.assertEqual(_safe_message({"message": "x" * 200}), "x" * 160)

    def test_describe_missing_formats_checks_rules_and_empty(self) -> None:
        self.assertEqual(_describe_missing([], []), "no changes")
        self.assertEqual(
            _describe_missing(["a", "b"], []),
            "required check(s) 'a', 'b'",
        )
        self.assertEqual(
            _describe_missing(["a"], ["block force pushes"]),
            "required check(s) 'a'; block force pushes",
        )


class TransportEdgeTests(unittest.TestCase):
    def test_os_error_is_wrapped_with_the_request_details(self) -> None:
        class FailingTransport:
            def request(self, method, url, token, payload=None):
                raise OSError("connection reset")

        client = GitHubSettingsClient(FailingTransport(), config(), TOKEN)
        with self.assertRaisesRegex(
            TransportError, r"network error for GET .*/repos/owner/repo: connection reset"
        ):
            client.plan()

    def test_transport_error_is_propagated_unchanged(self) -> None:
        marker = TransportError("already wrapped")

        class FailingTransport:
            def request(self, method, url, token, payload=None):
                raise marker

        client = GitHubSettingsClient(FailingTransport(), config(), TOKEN)
        with self.assertRaises(TransportError) as caught:
            client.plan()
        self.assertIs(caught.exception, marker)


if __name__ == "__main__":
    unittest.main()
