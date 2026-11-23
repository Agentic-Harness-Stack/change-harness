from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError

from change_harness.roles import Reviewer, RolePlan, route_change


def make_reviewer(
    principal: str,
    *,
    vendor: str | None = None,
    model_family: str | None = None,
    framework: str | None = None,
    context: str | None = None,
    seats: tuple[str, ...] = (),
) -> Reviewer:
    return Reviewer(
        principal=principal,
        vendor=vendor if vendor is not None else f"{principal}-vendor",
        model_family=model_family if model_family is not None else f"{principal}-model",
        framework=framework if framework is not None else f"{principal}-framework",
        context=context if context is not None else f"{principal}-context",
        seats=frozenset(seats),
    )


class ReviewerTests(unittest.TestCase):
    def test_is_frozen_and_defaults_to_no_seats(self) -> None:
        reviewer = Reviewer("amy", "vendor-a", "model-a", "framework-a", "context-a")
        self.assertEqual(reviewer.seats, frozenset())
        with self.assertRaises(FrozenInstanceError):
            reviewer.principal = "bob"

    def test_rejects_invalid_identity_and_seats(self) -> None:
        with self.assertRaises(ValueError):
            Reviewer(" ", "vendor", "model", "framework", "context")
        with self.assertRaises(ValueError):
            Reviewer("amy", "vendor", "model", "framework", "context", seats="primary")


class RoleRoutingTests(unittest.TestCase):
    def test_r0_has_no_reviewers_and_requires_automation_roles(self) -> None:
        plan = route_change(
            "R0",
            author="author",
            available_reviewers=(make_reviewer("amy"),),
        )

        self.assertIsInstance(plan, RolePlan)
        self.assertEqual(plan.risk, "R0")
        self.assertEqual(plan.required_reviewers, 0)
        self.assertEqual(plan.selected_reviewers, ())
        self.assertTrue(plan.verifier_required)
        self.assertTrue(plan.adjudicator_required)
        self.assertTrue(plan.merger_required)
        self.assertFalse(plan.root_required)
        self.assertEqual(plan.feedback_target, "author")
        self.assertTrue(any("verifier" in reason for reason in plan.reasons))
        with self.assertRaises(FrozenInstanceError):
            plan.root_required = True

    def test_r1_selects_one_reviewer(self) -> None:
        plan = route_change(
            "r1",
            author="author",
            available_reviewers=(make_reviewer("zoe"), make_reviewer("amy")),
        )

        self.assertEqual(plan.risk, "R1")
        self.assertEqual(plan.required_reviewers, 1)
        self.assertEqual([reviewer.principal for reviewer in plan.selected_reviewers], ["amy"])
        self.assertEqual(plan.feedback_target, "author")

    def test_excludes_author(self) -> None:
        plan = route_change(
            "R1",
            author="amy",
            available_reviewers=(make_reviewer("amy"), make_reviewer("bob")),
        )

        self.assertEqual([reviewer.principal for reviewer in plan.selected_reviewers], ["bob"])
        self.assertTrue(any("author" in reason for reason in plan.reasons))

    def test_excludes_fixers(self) -> None:
        plan = route_change(
            "R1",
            author="author",
            fixers=("amy",),
            available_reviewers=(make_reviewer("amy"), make_reviewer("bob")),
        )

        self.assertEqual([reviewer.principal for reviewer in plan.selected_reviewers], ["bob"])
        self.assertTrue(any("fixer" in reason for reason in plan.reasons))

    def test_r2_returns_partial_plan_when_reviewers_are_insufficient(self) -> None:
        plan = route_change(
            "R2",
            author="author",
            available_reviewers=(make_reviewer("amy"),),
        )

        self.assertEqual(plan.required_reviewers, 2)
        self.assertEqual([reviewer.principal for reviewer in plan.selected_reviewers], ["amy"])
        self.assertTrue(any("shortfall" in reason for reason in plan.reasons))

    def test_rejects_same_vendor_reviewers(self) -> None:
        plan = route_change(
            "R2",
            author="author",
            available_reviewers=(
                make_reviewer("amy", vendor="shared"),
                make_reviewer("bob", vendor="shared"),
                make_reviewer("cara", vendor="different"),
            ),
        )

        self.assertEqual(
            [reviewer.principal for reviewer in plan.selected_reviewers],
            ["amy", "cara"],
        )
        self.assertTrue(any("vendor" in reason and "bob" in reason for reason in plan.reasons))

    def test_rejects_shared_independence_dimensions(self) -> None:
        dimensions = ("vendor", "model_family", "framework", "context")
        for dimension in dimensions:
            with self.subTest(dimension=dimension):
                values = {
                    dimension: "shared",
                }
                plan = route_change(
                    "R2",
                    author="author",
                    available_reviewers=(
                        make_reviewer("amy", **values),
                        make_reviewer("bob", **values),
                        make_reviewer("cara"),
                    ),
                )
                self.assertEqual(
                    [reviewer.principal for reviewer in plan.selected_reviewers],
                    ["amy", "cara"],
                )

    def test_r3_requires_root_approval(self) -> None:
        plan = route_change(
            "R3",
            author="author",
            available_reviewers=(make_reviewer("amy"), make_reviewer("bob")),
        )

        self.assertEqual(plan.required_reviewers, 2)
        self.assertTrue(plan.root_required)
        self.assertTrue(plan.verifier_required)
        self.assertTrue(plan.adjudicator_required)
        self.assertTrue(plan.merger_required)
        self.assertTrue(any("root" in reason for reason in plan.reasons))

    def test_c0_requires_root_and_never_auto_merges(self) -> None:
        plan = route_change(
            "C0",
            author="author",
            available_reviewers=(make_reviewer("amy"), make_reviewer("bob")),
        )

        self.assertEqual(plan.required_reviewers, 0)
        self.assertEqual(plan.selected_reviewers, ())
        self.assertTrue(plan.root_required)
        self.assertFalse(plan.verifier_required)
        self.assertFalse(plan.adjudicator_required)
        self.assertFalse(plan.merger_required)
        self.assertTrue(any("auto-merge" in reason for reason in plan.reasons))

    def test_selection_is_deterministic_sorted_by_principal(self) -> None:
        reviewers = (
            make_reviewer("cara"),
            make_reviewer("amy"),
            make_reviewer("bob"),
        )

        first = route_change("R2", author="author", available_reviewers=reviewers)
        second = route_change(
            "R2",
            author="author",
            available_reviewers=tuple(reversed(reviewers)),
        )

        self.assertEqual(
            [reviewer.principal for reviewer in first.selected_reviewers],
            ["amy", "bob"],
        )
        self.assertEqual(first.selected_reviewers, second.selected_reviewers)

    def test_seats_are_informational(self) -> None:
        plan = route_change(
            "R1",
            author="author",
            available_reviewers=(
                make_reviewer("amy", seats=("unknown_seat",)),
                make_reviewer("bob", seats=("primary_reviewer",)),
            ),
        )

        self.assertEqual([reviewer.principal for reviewer in plan.selected_reviewers], ["amy"])
        self.assertEqual(plan.selected_reviewers[0].seats, frozenset({"unknown_seat"}))

    def test_required_reviewers_can_raise_but_not_lower_the_risk_minimum(self) -> None:
        reviewers = (
            make_reviewer("amy"),
            make_reviewer("bob"),
            make_reviewer("cara"),
        )

        raised = route_change(
            "R1",
            author="author",
            available_reviewers=reviewers,
            required_reviewers=2,
        )
        clamped = route_change(
            "R2",
            author="author",
            available_reviewers=reviewers,
            required_reviewers=1,
        )

        self.assertEqual(raised.required_reviewers, 2)
        self.assertEqual(clamped.required_reviewers, 2)
        with self.assertRaises(ValueError):
            route_change(
                "R0",
                author="author",
                available_reviewers=reviewers,
                required_reviewers=1,
            )

    def test_unknown_risk_and_invalid_inputs_raise(self) -> None:
        for risk in ("R4", "", " ", None, 1):
            with self.subTest(risk=risk):
                with self.assertRaises(ValueError):
                    route_change(
                        risk,
                        author="author",
                        available_reviewers=(make_reviewer("amy"),),
                    )

        invalid_calls = (
            {"author": "", "available_reviewers": ()},
            {"author": "author", "available_reviewers": (object(),)},
            {
                "author": "author",
                "available_reviewers": (make_reviewer("amy"), make_reviewer("amy")),
            },
            {
                "author": "author",
                "available_reviewers": (make_reviewer("amy"),),
                "required_reviewers": True,
            },
            {
                "author": "author",
                "available_reviewers": (make_reviewer("amy"),),
                "required_reviewers": -1,
            },
        )
        for overrides in invalid_calls:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    route_change("R1", **overrides)


if __name__ == "__main__":
    unittest.main()