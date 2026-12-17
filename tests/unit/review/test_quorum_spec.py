from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.review.reviewer_config import (
    QUORUM_SPEC_SCHEMA,
    RISK_FLOORS,
    QuorumSpec,
    QuorumSpecError,
    RuleSpec,
    load_quorum_spec,
    parse_quorum_spec,
)

SEAT_IDENTITY = {
    "principal": "agent:alpha",
    "vendor": "vendor-a",
    "model_family": "model-a",
    "framework": "framework-a",
    "context": "ctx-a",
}


def seat(
    name: str = "primary_reviewer",
    *,
    principal: str = "agent:alpha",
    **identity_overrides: object,
) -> dict:
    identity = dict(SEAT_IDENTITY)
    identity["principal"] = principal
    identity.update(identity_overrides)
    return {
        "name": name,
        "connector": "kilo-code",
        "identity": identity,
    }


def rule(**overrides: object) -> dict:
    values: dict[str, object] = {
        "required_seats": 1,
        "required_seat_names": ["primary_reviewer"],
        "independence": {
            "distinct_vendor": True,
            "distinct_model_family": True,
            "distinct_framework": True,
            "distinct_context": True,
        },
    }
    values.update(overrides)
    return values


def document(**overrides: object) -> dict:
    values: dict[str, object] = {
        "schema": QUORUM_SPEC_SCHEMA,
        "seats": [seat()],
        "rules": {"R1": rule()},
    }
    values.update(overrides)
    return values


class QuorumSpecFloorTests(unittest.TestCase):
    def test_declared_floors(self) -> None:
        self.assertEqual(RISK_FLOORS["R1"], 1)
        self.assertEqual(RISK_FLOORS["R2"], 2)
        self.assertEqual(RISK_FLOORS["R3"], 2)
        self.assertEqual(RISK_FLOORS["C0"], 3)

    def test_r1_maps_to_one_seat(self) -> None:
        spec = parse_quorum_spec(document())
        policy = spec.to_quorum_policy("R1")
        self.assertEqual(policy.required_seats, 1)
        self.assertEqual(policy.required_seat_names, ("primary_reviewer",))
        self.assertTrue(policy.require_distinct_vendor)
        self.assertTrue(policy.require_distinct_model_family)
        self.assertTrue(policy.require_distinct_framework)
        self.assertTrue(policy.require_distinct_context)
        self.assertFalse(spec.root_required("R1"))

    def test_missing_rules_use_the_existing_floors(self) -> None:
        spec = parse_quorum_spec(document(rules={"R1": rule()}))
        self.assertEqual(spec.to_quorum_policy("R2").required_seats, 2)
        self.assertEqual(spec.to_quorum_policy("R3").required_seats, 2)
        self.assertEqual(spec.to_quorum_policy("C0").required_seats, 3)

    def test_r3_and_c0_require_root_and_r1_r2_do_not(self) -> None:
        spec = parse_quorum_spec(
            document(
                seats=[
                    seat(),
                    seat(
                        "adversarial_reviewer",
                        principal="agent:beta",
                        vendor="vendor-b",
                        model_family="model-b",
                        framework="framework-b",
                        context="ctx-b",
                    ),
                    seat(
                        "contracts_reviewer",
                        principal="agent:gamma",
                        vendor="vendor-c",
                        model_family="model-c",
                        framework="framework-c",
                        context="ctx-c",
                    ),
                ],
                rules={
                    "R1": rule(),
                    "R2": rule(required_seats=2, required_seat_names=[]),
                    "R3": rule(required_seats=2, required_seat_names=[]),
                    "C0": rule(
                        required_seats=3,
                        required_seat_names=[],
                        of=3,
                    ),
                },
            )
        )
        self.assertFalse(spec.root_required("R1"))
        self.assertFalse(spec.root_required("R2"))
        self.assertTrue(spec.root_required("R3"))
        self.assertTrue(spec.root_required("C0"))
        self.assertEqual(spec.to_quorum_policy("C0").required_seats, 3)

    def test_a_rule_may_raise_a_floor(self) -> None:
        spec = parse_quorum_spec(
            document(
                seats=[
                    seat(),
                    seat(
                        "adversarial_reviewer",
                        principal="agent:beta",
                        vendor="vendor-b",
                        model_family="model-b",
                        framework="framework-b",
                        context="ctx-b",
                    ),
                ],
                rules={
                    "R1": rule(
                        required_seats=2,
                        required_seat_names=[],
                    )
                },
            )
        )
        self.assertEqual(spec.to_quorum_policy("R1").required_seats, 2)

    def test_r1_lower_floor_is_refused(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(rules={"R1": rule(required_seats=0)})
            )

    def test_r2_lower_floor_is_refused(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(rules={"R2": rule(required_seats=1)})
            )

    def test_r3_lower_floor_is_refused(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(rules={"R3": rule(required_seats=1)})
            )

    def test_c0_lower_floor_is_refused(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(rules={"C0": rule(required_seats=2)})
            )

    def test_rule_spec_directly_refuses_a_lower_floor(self) -> None:
        with self.assertRaises(QuorumSpecError):
            RuleSpec(risk="R2", required_seats=1)

    def test_r0_is_not_a_reviewer_quorum(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(document(rules={"R0": rule(required_seats=1)}))


class QuorumSpecValidationTests(unittest.TestCase):
    def test_required_seat_names_must_exist(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(
                    rules={
                        "R1": rule(
                            required_seat_names=["missing_seat"]
                        )
                    }
                )
            )

    def test_required_seat_names_must_be_unique(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(
                    rules={
                        "R1": rule(
                            required_seat_names=[
                                "primary_reviewer",
                                "primary_reviewer",
                            ]
                        )
                    }
                )
            )

    def test_duplicate_seat_names_are_refused(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(
                    seats=[
                        seat(),
                        seat(principal="agent:beta", vendor="vendor-b"),
                    ]
                )
            )

    def test_duplicate_principals_are_refused(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(
                    seats=[
                        seat(),
                        seat("adversarial_reviewer", vendor="vendor-b"),
                    ]
                )
            )

    def test_explicit_rule_above_declared_seat_count_is_refused(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(
                    rules={
                        "R2": rule(
                            required_seats=2,
                            required_seat_names=[],
                        )
                    }
                )
            )

    def test_of_above_declared_seat_count_is_refused(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(
                    rules={
                        "R1": rule(
                            required_seats=1,
                            required_seat_names=[],
                            of=3,
                        )
                    }
                )
            )

    def test_unknown_top_level_field_is_refused(self) -> None:
        payload = document()
        payload["extra"] = True
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(payload)

    def test_unknown_seat_field_is_refused(self) -> None:
        raw_seat = seat()
        raw_seat["extra"] = True
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(document(seats=[raw_seat]))

    def test_unknown_rule_field_is_refused(self) -> None:
        raw_rule = rule()
        raw_rule["extra"] = True
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(document(rules={"R1": raw_rule}))

    def test_unknown_independence_field_is_refused(self) -> None:
        raw_rule = rule(independence={"distinct_trust_domain": True})
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(document(rules={"R1": raw_rule}))

    def test_root_required_cannot_be_lowered_for_r3(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(
                    rules={
                        "R3": rule(
                            required_seats=2,
                            required_seat_names=[],
                            root_required=False,
                        )
                    }
                )
            )

    def test_root_required_cannot_be_raised_for_r1(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(rules={"R1": rule(root_required=True)})
            )

    def test_secret_material_is_refused(self) -> None:
        raw_seat = seat()
        raw_seat["connector"] = "ghp_" + "a" * 36
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(document(seats=[raw_seat]))

    def test_seat_lookup(self) -> None:
        spec = parse_quorum_spec(document())
        self.assertEqual(spec.seat("primary_reviewer").connector, "kilo-code")
        with self.assertRaises(QuorumSpecError):
            spec.seat("missing_seat")

    def test_unknown_risk_is_refused(self) -> None:
        spec = parse_quorum_spec(document())
        with self.assertRaises(QuorumSpecError):
            spec.to_quorum_policy("R9")

    def test_spec_requires_at_least_one_rule(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(document(rules={}))

    def test_spec_requires_at_least_one_seat(self) -> None:
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(document(seats=[]))


    def test_dual_two_seat_r2_quorum_and_c0_fail_closed(self) -> None:
        dual_seats = [
            seat(),
            seat(
                "adversarial_reviewer",
                principal="agent:beta",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
            ),
        ]
        spec = parse_quorum_spec(
            document(
                seats=dual_seats,
                rules={
                    "R2": rule(
                        required_seats=2,
                        required_seat_names=[],
                    )
                },
            )
        )
        self.assertEqual(spec.seat_names, ("primary_reviewer", "adversarial_reviewer"))
        self.assertEqual(spec.to_quorum_policy("R2").required_seats, 2)
        self.assertEqual(spec.to_quorum_policy("C0").required_seats, 3)
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(
                document(
                    seats=dual_seats,
                    rules={
                        "R2": rule(
                            required_seats=2,
                            required_seat_names=[],
                        ),
                        "C0": rule(
                            required_seats=3,
                            required_seat_names=[],
                            of=3,
                        ),
                    },
                )
            )

class QuorumSpecLoaderTests(unittest.TestCase):
    def test_loads_a_json_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quorum-spec.json"
            path.write_text(json.dumps(document()), encoding="utf-8")
            spec = load_quorum_spec(path)
        self.assertIsInstance(spec, QuorumSpec)
        self.assertEqual(spec.to_quorum_policy("R1").required_seats, 1)

    def test_missing_file_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(QuorumSpecError):
                load_quorum_spec(Path(tmp) / "missing.json")

    def test_malformed_json_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quorum-spec.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(QuorumSpecError):
                load_quorum_spec(path)

    def test_wrong_schema_is_refused(self) -> None:
        payload = document()
        payload["schema"] = "change-harness/quorum-spec/v9"
        with self.assertRaises(QuorumSpecError):
            parse_quorum_spec(payload)


if __name__ == "__main__":
    unittest.main()
