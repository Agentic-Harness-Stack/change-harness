"""Tests for deterministic R3 seat, policy, and grant provisioning primitives."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from change_harness.custody import registry
from change_harness.root import grants
from change_harness.review import review_policy
from change_harness.review.r3_seats import (
    DEFAULT_EPOCH,
    DEFAULT_VERSION,
    R3SeatsError,
    SEAT_REGISTRY_SCHEMA,
    STANDING_GRANT_SCHEMA,
    build_review_policy,
    build_seat_registry_candidate,
    build_standing_grant_candidate,
    validate_review_policy,
    validate_seat_registry_candidate,
    validate_standing_grant_candidate,
)

SEATS = ["primary_reviewer", "adversarial_reviewer", "contracts_reviewer"]


def make_binding(seat: str, index: int, **overrides: str) -> dict[str, str]:
    values = {
        "seat": seat,
        "principal": f"agent:reviewer-{index}",
        "vendor": f"vendor-{index}",
        "model_family": f"model-{index}",
        "framework": f"framework-{index}",
        "context": f"context-{index}",
        "key_id": f"key-{index}",
    }
    values.update(overrides)
    return values


def default_roster() -> list[dict[str, str]]:
    return [make_binding(seat, index) for index, seat in enumerate(SEATS)]


def grant_kwargs(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "grant_id": "example-docs-adapters",
        "scopes": [
            {
                "paths": ["docs/design/**", "templates/hosts/**"],
                "risk": "R1",
                "required_seats": SEATS[:2],
            }
        ],
        "valid_from": "2026-11-23T00:00:00Z",
        "valid_until": "2027-02-28T23:59:59Z",
        "required_seats": list(SEATS),
        "forbidden_paths": [
            "root/**",
            ".github/**",
            "scripts/**",
            "gate/**",
            "src/**",
            "spec/**",
            "policies/**",
        ],
    }
    values.update(overrides)
    return values


class ReviewPolicyTests(unittest.TestCase):
    def test_defaults_are_three_seats_with_r2_r3_c0_quorums(self) -> None:
        document = build_review_policy(SEATS)
        self.assertIsNone(validate_review_policy(document))
        self.assertEqual(document["schema"], review_policy.SCHEMA)
        self.assertEqual(document["allowed_seats"], SEATS)
        self.assertEqual(
            document["rules"]["R2"],
            {"required": 2, "of": 2, "waivers": []},
        )
        self.assertEqual(
            document["rules"]["R3"],
            {"required": 2, "of": 3, "waivers": []},
        )
        self.assertEqual(
            document["rules"]["C0"],
            {"required": 3, "of": 3, "root": True, "waivers": []},
        )

        policy = review_policy.parse_policy(document)
        r3 = policy.rule_for("R3")
        self.assertEqual((r3.required, r3.of), (2, 3))
        self.assertTrue(r3.require_distinct_framework)
        c0 = policy.rule_for("C0")
        self.assertEqual((c0.required, c0.of), (3, 3))
        self.assertTrue(c0.root_required)

    def test_explicit_waiver_relaxes_only_the_named_dimension(self) -> None:
        document = build_review_policy(
            SEATS,
            {"R3": {"required": 2, "of": 3, "waivers": ["framework"]}},
        )
        policy = review_policy.parse_policy(document)
        rule = policy.rule_for("R3")
        self.assertEqual(rule.waivers, ("framework",))
        self.assertFalse(rule.require_distinct_framework)
        self.assertTrue(rule.require_distinct_vendor)
        self.assertTrue(rule.require_distinct_model_family)
        self.assertTrue(rule.require_distinct_context)
        self.assertEqual(set(document["rules"]), {"R2", "R3", "C0"})
        self.assertTrue(document["rules"]["C0"]["root"])

    def test_empty_overrides_keep_the_defaults(self) -> None:
        document = build_review_policy(SEATS, {})
        self.assertEqual(set(document["rules"]), {"R2", "R3", "C0"})

    def test_custom_rules_cannot_weaken_the_r2_r3_or_c0_floors(self) -> None:
        cases = (
            {"R2": {"required": 1, "of": 2}},
            {"R3": {"required": 1, "of": 3}},
            {"C0": {"required": 2, "of": 2, "root": True}},
            {"C0": {"required": 3, "of": 3}},
            {"C0": {"required": 3, "of": 3, "root": True, "waivers": ["framework"]}},
        )
        for rules in cases:
            with self.subTest(rules=rules):
                with self.assertRaises(R3SeatsError):
                    build_review_policy(SEATS, rules)

    def test_custom_rules_may_raise_the_quorum(self) -> None:
        document = build_review_policy(
            SEATS, {"R3": {"required": 3, "of": 3, "waivers": ["framework"]}}
        )
        self.assertEqual(document["rules"]["R3"]["required"], 3)
        self.assertEqual(document["rules"]["R3"]["of"], 3)

    def test_invalid_seat_names_and_duplicates_are_rejected(self) -> None:
        for seats in (
            ["primary_reviewer", "bad seat", "contracts_reviewer"],
            ["primary_reviewer", "../root", "contracts_reviewer"],
            ["primary_reviewer", "primary_reviewer", "contracts_reviewer"],
            ["primary_reviewer", "adversarial_reviewer"],
        ):
            with self.subTest(seats=seats):
                with self.assertRaises(R3SeatsError):
                    build_review_policy(seats)

    def test_required_may_not_exceed_of(self) -> None:
        with self.assertRaises(R3SeatsError):
            build_review_policy(SEATS, {"R3": {"required": 3, "of": 2}})

    def test_of_may_not_exceed_allowed_seats(self) -> None:
        with self.assertRaises(R3SeatsError):
            build_review_policy(SEATS, {"R3": {"required": 3, "of": 4}})

    def test_unknown_waiver_dimension_is_rejected(self) -> None:
        with self.assertRaises(R3SeatsError):
            build_review_policy(
                SEATS,
                {"R3": {"required": 2, "of": 3, "waivers": ["provider-region"]}},
            )

    def test_duplicate_waiver_dimension_is_rejected(self) -> None:
        with self.assertRaises(R3SeatsError):
            build_review_policy(
                SEATS,
                {"R3": {"required": 2, "of": 3, "waivers": ["framework", "framework"]}},
            )

    def test_independence_flags_require_an_explicit_waiver(self) -> None:
        with self.assertRaises(R3SeatsError):
            build_review_policy(
                SEATS,
                {"R3": {"required": 2, "of": 3, "require_distinct_framework": False}},
            )

    def test_risk_names_are_case_normalized_and_not_duplicated(self) -> None:
        document = build_review_policy(
            SEATS, {"r3": {"required": 2, "of": 3}}
        )
        self.assertIn("R3", document["rules"])
        with self.assertRaises(R3SeatsError):
            build_review_policy(
                SEATS,
                {"R3": {"required": 2, "of": 3}, "r3": {"required": 2, "of": 3}},
            )

    def test_loader_rejects_weakened_or_empty_policies(self) -> None:
        base = {
            "schema": review_policy.SCHEMA,
            "allowed_seats": list(SEATS),
            "rules": {"R3": {"required": 2, "of": 3, "waivers": []}},
        }
        for document in (
            {**base, "allowed_seats": []},
            {**base, "rules": {"R3": {"required": 1, "of": 3}}},
            {**base, "rules": {"R2": {"required": 1, "of": 2}}},
            {**base, "rules": {"C0": {"required": 1, "of": 1, "root": True}}},
            {**base, "rules": {"C0": {"required": 3, "of": 3}}},
            {
                **base,
                "rules": {
                    "C0": {
                        "required": 3,
                        "of": 3,
                        "root": True,
                        "waivers": ["framework"],
                    }
                },
            },
        ):
            with self.subTest(document=document):
                with self.assertRaises(review_policy.ReviewPolicyError):
                    review_policy.parse_policy(document)

        valid = {
            **base,
            "rules": {
                "R2": {"required": 2, "of": 2},
                "R3": {"required": 3, "of": 3},
                "C0": {"required": 3, "of": 3, "root": True},
            },
        }
        parsed = review_policy.parse_policy(valid)
        self.assertEqual(parsed.rule_for("R3").required, 3)
        self.assertTrue(parsed.rule_for("C0").root_required)

    def test_validate_rejects_unsigned_shape_violations(self) -> None:
        document = build_review_policy(SEATS)
        with self.assertRaises(R3SeatsError):
            validate_review_policy({**document, "extra": True})
        with self.assertRaises(R3SeatsError):
            validate_review_policy({**document, "schema": "change-harness/review-policy/v9"})
        with self.assertRaises(R3SeatsError):
            validate_review_policy({**document, "rules": {}})


class SeatRegistryCandidateTests(unittest.TestCase):
    def test_builds_unsigned_three_seat_candidate(self) -> None:
        document = build_seat_registry_candidate(default_roster())
        self.assertIsNone(validate_seat_registry_candidate(document))
        self.assertEqual(document["schema"], SEAT_REGISTRY_SCHEMA)
        self.assertEqual(document["version"], DEFAULT_VERSION)
        self.assertEqual(document["epoch"], DEFAULT_EPOCH)
        self.assertNotIn("signature", document)
        self.assertEqual(len(document["bindings"]), 3)
        self.assertEqual(
            [item["seat"] for item in document["bindings"]], sorted(SEATS)
        )
        for binding in document["bindings"]:
            self.assertEqual(set(binding), set(make_binding("seat", 0)))

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seat-registry.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            loaded = registry.load_seat_registry(path)
        self.assertEqual(loaded.version, DEFAULT_VERSION)
        self.assertEqual(loaded.epoch, DEFAULT_EPOCH)
        self.assertFalse(loaded.signature_verified)
        self.assertEqual(
            set(loaded.key_ids),
            {(item["seat"], item["principal"]) for item in document["bindings"]},
        )

    def test_accepts_agent_to_binding_mapping(self) -> None:
        roster = {
            f"agent-{index}": make_binding(seat, index)
            for index, seat in enumerate(SEATS)
        }
        document = build_seat_registry_candidate(roster, version=2, epoch=5)
        self.assertEqual(document["version"], 2)
        self.assertEqual(document["epoch"], 5)
        self.assertEqual(len(document["bindings"]), 3)

    def test_fewer_than_three_bindings_are_rejected(self) -> None:
        with self.assertRaises(R3SeatsError):
            build_seat_registry_candidate(default_roster()[:2])

    def test_duplicate_seat_principal_and_key_id_are_rejected(self) -> None:
        cases = {
            "seat": {1: {"seat": SEATS[0]}},
            "principal": {1: {"principal": "agent:reviewer-0"}},
            "key_id": {1: {"key_id": "key-0"}},
        }
        for label, overrides in cases.items():
            roster = default_roster()
            for index, values in overrides.items():
                roster[index].update(values)
            with self.subTest(field=label):
                with self.assertRaises(R3SeatsError):
                    build_seat_registry_candidate(roster)

    def test_missing_or_unknown_binding_fields_are_rejected(self) -> None:
        missing = default_roster()
        del missing[0]["key_id"]
        with self.assertRaises(R3SeatsError):
            build_seat_registry_candidate(missing)

        unknown = default_roster()
        unknown[0]["identity"] = "https://example.invalid"
        with self.assertRaises(R3SeatsError):
            build_seat_registry_candidate(unknown)

    def test_secret_path_and_placeholder_values_are_rejected(self) -> None:
        cases = (
            {"key_id": "-----BEGIN PRIVATE KEY-----"},
            {"key_id": "ghp_exampletokenvalue"},
            {"principal": "/home/operator/.ssh/id_ed25519.pub"},
            {"principal": "REPLACE_WITH_YOUR_REVIEWER"},
        )
        for overrides in cases:
            roster = default_roster()
            roster[0].update(overrides)
            with self.subTest(overrides=overrides):
                with self.assertRaises(R3SeatsError):
                    build_seat_registry_candidate(roster)

    def test_validate_rejects_signature_and_unknown_fields(self) -> None:
        document = build_seat_registry_candidate(default_roster())
        with self.assertRaises(R3SeatsError):
            validate_seat_registry_candidate({**document, "signature": {}})
        with self.assertRaises(R3SeatsError):
            validate_seat_registry_candidate({**document, "issued_by": "root"})
        with self.assertRaises(R3SeatsError):
            validate_seat_registry_candidate({**document, "schema": "other"})
        with self.assertRaises(R3SeatsError):
            validate_seat_registry_candidate(
                {**document, "bindings": document["bindings"][:2]}
            )

    def test_candidate_contains_no_secret_strings(self) -> None:
        text = json.dumps(build_seat_registry_candidate(default_roster()))
        for marker in ("PRIVATE KEY", "BEGIN", "GHP_", "AKIA", "password"):
            self.assertNotIn(marker, text.upper())


class StandingGrantCandidateTests(unittest.TestCase):
    def test_builds_unsigned_candidate_loadable_by_grants(self) -> None:
        document = build_standing_grant_candidate(**grant_kwargs())
        self.assertIsNone(validate_standing_grant_candidate(document))
        self.assertEqual(document["schema"], STANDING_GRANT_SCHEMA)
        self.assertNotIn("signature", document)
        self.assertNotIn("issued_by", document)
        self.assertEqual(document["required_seats"], SEATS)
        self.assertEqual(document["scopes"][0]["paths"], ["docs/design/**", "templates/hosts/**"])

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "standing-grants.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            loaded = grants.load_grants(path)
        self.assertEqual(loaded["grant_id"], "example-docs-adapters")
        self.assertEqual(loaded["required_seats"], SEATS)

    def test_string_scopes_are_expanded_to_path_objects(self) -> None:
        document = build_standing_grant_candidate(
            **grant_kwargs(scopes=["docs/**"])
        )
        self.assertEqual(document["scopes"], [{"paths": ["docs/**"]}])

    def test_scope_risk_allows_r0_to_r3_and_c0_scoped_only(self) -> None:
        for risk in ("C0", "C0-critical", "R9", "nope", ""):
            with self.subTest(risk=risk):
                with self.assertRaises(R3SeatsError):
                    build_standing_grant_candidate(
                        **grant_kwargs(scopes=[{"paths": ["docs/**"], "risk": risk}])
                    )
        document = build_standing_grant_candidate(
            **grant_kwargs(scopes=[{"paths": ["docs/**"], "risk": "r3"}])
        )
        self.assertEqual(document["scopes"][0]["risk"], "R3")
        document = build_standing_grant_candidate(
            **grant_kwargs(scopes=[{"paths": ["docs/**"], "risk": "C0-scoped"}])
        )
        self.assertEqual(document["scopes"][0]["risk"], "C0-SCOPED")

    def test_c0_protected_scope_paths_are_rejected(self) -> None:
        paths = (
            "root/**",
            "root/x",
            "gate/**",
            "spec/**",
            "policies/**",
            ".github/workflows/**",
            "src/**",
            "scripts/**",
            "docs/config.policy.json",
            "*.policy.json",
            "**/root/**",
            "ROOT/**",
        )
        for path in paths:
            with self.subTest(path=path):
                with self.assertRaises(R3SeatsError):
                    build_standing_grant_candidate(
                        **grant_kwargs(scopes=[{"paths": [path]}])
                    )

    def test_c0_scoped_scope_requires_two_distinct_seats(self) -> None:
        with self.assertRaises(R3SeatsError):
            build_standing_grant_candidate(
                **grant_kwargs(
                    scopes=[
                        {
                            "paths": ["docs/**"],
                            "risk": "C0-scoped",
                            "required_seats": SEATS[:1],
                        }
                    ]
                )
            )
        with self.assertRaises(R3SeatsError):
            build_standing_grant_candidate(
                **grant_kwargs(
                    required_seats=SEATS[:1],
                    scopes=[{"paths": ["docs/**"], "risk": "C0-scoped"}],
                )
            )

    def test_scope_paths_cannot_escape_the_repository_root(self) -> None:
        for path in ("docs/../../root/x", "../root/**", "/root/**", "docs\\design\\**"):
            with self.subTest(path=path):
                with self.assertRaises(R3SeatsError):
                    build_standing_grant_candidate(
                        **grant_kwargs(scopes=[{"paths": [path]}])
                    )

    def test_bad_validity_windows_are_rejected(self) -> None:
        cases = (
            {"valid_until": "2026-11-23T00:00:00Z"},
            {"valid_until": "2026-11-22T23:59:59Z"},
            {"valid_from": "2026-11-23T00:00:00+01:00"},
            {"valid_until": "2026-11-23 00:00:00Z"},
            {"valid_until": "2026-13-01T00:00:00Z"},
            {"valid_until": "2027-02-28T23:59:59"},
            {"valid_from": "not-a-time"},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(R3SeatsError):
                    build_standing_grant_candidate(**grant_kwargs(**overrides))

    def test_accepted_utc_offsets_still_compare_correctly(self) -> None:
        document = build_standing_grant_candidate(
            **grant_kwargs(
                valid_from="2026-11-23T00:00:00+00:00",
                valid_until="2026-11-24T00:00:00+00:00",
            )
        )
        self.assertEqual(document["valid_from"], "2026-11-23T00:00:00+00:00")
        with self.assertRaises(R3SeatsError):
            build_standing_grant_candidate(
                **grant_kwargs(
                    valid_from="2026-11-23T00:00:00+00:00",
                    valid_until="2026-11-23T00:00:00Z",
                )
            )

    def test_scopes_and_paths_must_be_non_empty(self) -> None:
        for scopes in ([], [{"paths": []}], [{"paths": [""]}], [{"paths": "docs/**"}]):
            with self.subTest(scopes=scopes):
                with self.assertRaises(R3SeatsError):
                    build_standing_grant_candidate(**grant_kwargs(scopes=scopes))

    def test_required_seats_are_validated(self) -> None:
        for required in ([], ["bad seat"], [SEATS[0], SEATS[0]]):
            with self.subTest(required=required):
                with self.assertRaises(R3SeatsError):
                    build_standing_grant_candidate(
                        **grant_kwargs(required_seats=required)
                    )

    def test_unknown_and_duplicate_fields_are_rejected(self) -> None:
        with self.assertRaises(R3SeatsError):
            build_standing_grant_candidate(
                **grant_kwargs(scopes=[{"paths": ["docs/**"], "unknown": True}])
            )
        with self.assertRaises(R3SeatsError):
            build_standing_grant_candidate(
                **grant_kwargs(forbidden_paths=["root/**", "root/**"])
            )
        for forbidden in ("docs/../secrets/**", "../secrets/**", "/secrets/**"):
            with self.subTest(forbidden=forbidden):
                with self.assertRaises(R3SeatsError):
                    build_standing_grant_candidate(
                        **grant_kwargs(forbidden_paths=[forbidden])
                    )

    def test_validate_rejects_signature_and_unknown_fields(self) -> None:
        document = build_standing_grant_candidate(**grant_kwargs())
        with self.assertRaises(R3SeatsError):
            validate_standing_grant_candidate({**document, "signature": "signed"})
        with self.assertRaises(R3SeatsError):
            validate_standing_grant_candidate({**document, "issued_by": "root"})
        with self.assertRaises(R3SeatsError):
            validate_standing_grant_candidate({**document, "schema": "other"})
        with self.assertRaises(R3SeatsError):
            validate_standing_grant_candidate(
                {**document, "scopes": [{"paths": ["root/**"]}]}
            )

    def test_candidate_contains_no_secret_strings(self) -> None:
        text = json.dumps(build_standing_grant_candidate(**grant_kwargs()))
        for marker in ("PRIVATE KEY", "BEGIN", "GHP_", "AKIA", "password"):
            self.assertNotIn(marker, text.upper())


class AssuranceSeatCountTests(unittest.TestCase):
    def test_dual_policy_is_two_of_two_r2_and_blocks_c0_and_r3(self) -> None:
        dual = SEATS[:2]
        document = build_review_policy(dual, assurance="dual")

        self.assertEqual(document["assurance"], "dual")
        self.assertEqual(document["allowed_seats"], dual)
        self.assertEqual(
            document["rules"], {"R2": {"required": 2, "of": 2, "waivers": []}}
        )
        self.assertIsNone(validate_review_policy(document))
        policy = review_policy.parse_policy(document)
        self.assertEqual(policy.assurance, "dual")
        r2 = policy.rule_for("R2")
        self.assertEqual((r2.required, r2.of), (2, 2))
        self.assertEqual(r2.quorum_policy().required_seats, 2)
        with self.assertRaises(review_policy.ReviewPolicyError):
            policy.rule_for("C0")
        with self.assertRaises(review_policy.ReviewPolicyError):
            policy.rule_for("R3")

        for rules in (
            {"C0": {"required": 3, "of": 3, "root": True}},
            {"C0": {"required": 2, "of": 2, "root": True}},
            {"R3": {"required": 2, "of": 3}},
        ):
            with self.subTest(rules=rules), self.assertRaises(R3SeatsError):
                build_review_policy(dual, assurance="dual", rules=rules)

        for seats in (SEATS[:1], SEATS):
            with self.subTest(seats=seats), self.assertRaises(R3SeatsError):
                build_review_policy(seats, assurance="dual")

    def test_loader_rejects_c0_rule_with_dual_allowed_seats(self) -> None:
        for document in (
            {
                "schema": review_policy.SCHEMA,
                "assurance": "dual",
                "allowed_seats": SEATS[:2],
                "rules": {
                    "R2": {"required": 2, "of": 2},
                    "C0": {"required": 3, "of": 3, "root": True},
                },
            },
            {
                "schema": review_policy.SCHEMA,
                "allowed_seats": SEATS[:2],
                "rules": {
                    "R2": {"required": 2, "of": 2},
                    "C0": {"required": 3, "of": 3, "root": True},
                },
            },
        ):
            with self.subTest(document=document), self.assertRaises(
                review_policy.ReviewPolicyError
            ):
                review_policy.parse_policy(document)

    def test_triple_policy_keeps_r3_two_of_three_and_c0_three_of_three(self) -> None:
        document = build_review_policy(SEATS, assurance="triple")

        self.assertEqual(document["assurance"], "triple")
        self.assertEqual(
            document["rules"]["R3"], {"required": 2, "of": 3, "waivers": []}
        )
        self.assertEqual(
            document["rules"]["C0"],
            {"required": 3, "of": 3, "root": True, "waivers": []},
        )
        policy = review_policy.parse_policy(document)
        self.assertEqual(policy.assurance, "triple")
        r3 = policy.rule_for("R3")
        self.assertEqual((r3.required, r3.of), (2, 3))
        self.assertEqual(r3.quorum_policy().required_seats, 2)
        c0 = policy.rule_for("C0")
        self.assertEqual((c0.required, c0.of), (3, 3))
        self.assertTrue(c0.root_required)
        self.assertEqual(c0.quorum_policy().required_seats, 3)

    def test_dual_registry_candidate_accepts_exactly_two_bindings(self) -> None:
        roster = default_roster()[:2]
        with self.assertRaises(R3SeatsError):
            build_seat_registry_candidate(roster)
        document = build_seat_registry_candidate(roster, assurance="dual")
        self.assertEqual(len(document["bindings"]), 2)
        self.assertIsNone(
            validate_seat_registry_candidate(document, assurance="dual")
        )
        with self.assertRaises(R3SeatsError):
            validate_seat_registry_candidate(document)
        for bindings in (default_roster()[:1], default_roster()):
            with self.subTest(bindings=len(bindings)), self.assertRaises(
                R3SeatsError
            ):
                build_seat_registry_candidate(bindings, assurance="dual")


if __name__ == "__main__":
    unittest.main()
