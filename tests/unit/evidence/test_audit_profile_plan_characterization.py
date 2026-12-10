"""Behaviour contracts for the shared profile-planning block of the audit gate (#321).

Laid down with the extraction of ``_profile_plan`` out of the two verbatim
copies that used to live in ``explain_decision`` and ``observe_repo``. It pins
the helper contract at the seam the refactor touches:

* the four plan outcomes (unavailable / blocked / missing / clean) produce the
  exact same summary shape, reason code, severity and message as before;
* reasons are appended to the caller's own list, in order;
* the caller's two returned values drive ``profile_summary`` and
  ``profile_blocked`` exactly as the inlined block did.

Expected values were captured from the implementation on a clean tree. A
refactor that changes any of them must update these tests consciously.
Fixtures are file-local: no sibling-test imports, no ``sys.path`` injection,
no bare ``assert``, nothing written outside ``TemporaryDirectory``.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from change_harness.audit import _profile_plan, _reason

PLAN = "change_harness.cli.audit._plan"
SUMMARY = "change_harness.cli.audit._profile_summary"


def profile() -> SimpleNamespace:
    return SimpleNamespace(project="fixture", autonomy_ceiling="R1")


def planned(
    *, blocked: bool = False, missing: list[str] | None = None
) -> SimpleNamespace:
    return SimpleNamespace(
        selected=["static"],
        required=["static"],
        missing=missing or [],
        blocked=blocked,
        reason="phase failed" if blocked else "ok",
    )


class ProfilePlanContractTests(unittest.TestCase):
    def test_unavailable_plan_marks_summary_unavailable_and_adds_warning(self) -> None:
        reasons: list[dict[str, str]] = []
        with patch(PLAN, return_value=(None, "no such risk")) as plan_mock:
            summary, blocked = _profile_plan(
                Path("profiles/demo.json"), profile(), "R9", reasons
            )
        plan_mock.assert_called_once()
        self.assertIs(blocked, False)
        self.assertEqual(
            summary,
            {
                "path": "profiles/demo.json",
                "available": False,
                "reason": "no such risk",
            },
        )
        self.assertEqual(
            reasons,
            [_reason("profile.plan_unavailable", "warning", "no such risk")],
        )

    def test_unavailable_reason_falls_back_when_message_is_none(self) -> None:
        reasons: list[dict[str, str]] = []
        with patch(PLAN, return_value=(None, None)):
            _profile_plan("p.json", profile(), "R9", reasons)
        self.assertEqual(
            reasons,
            [_reason("profile.plan_unavailable", "warning", "")],
        )

    def test_blocked_plan_adds_blocked_reason_and_returns_blocked(self) -> None:
        reasons: list[dict[str, str]] = []
        plan = planned(blocked=True)
        with patch(PLAN, return_value=(plan, None)), patch(
            SUMMARY, return_value={"available": True, "blocked": True}
        ) as summary_mock:
            summary, blocked = _profile_plan("p.json", profile(), "R1", reasons)
        self.assertIs(blocked, True)
        self.assertEqual(summary, {"available": True, "blocked": True})
        summary_mock.assert_called_once()
        self.assertEqual(
            reasons, [_reason("profile.plan_blocked", "error", "phase failed")]
        )

    def test_missing_plan_adds_missing_reason_and_returns_blocked(self) -> None:
        reasons: list[dict[str, str]] = []
        plan = planned(missing=["docs", "tests"])
        with patch(PLAN, return_value=(plan, None)), patch(
            SUMMARY, return_value={"available": True}
        ):
            summary, blocked = _profile_plan("p.json", profile(), "R1", reasons)
        self.assertIs(blocked, True)
        self.assertEqual(
            reasons,
            [
                _reason(
                    "profile.plan_missing",
                    "error",
                    "missing required phases: docs, tests",
                )
            ],
        )

    def test_blocked_takes_precedence_over_missing(self) -> None:
        reasons: list[dict[str, str]] = []
        plan = planned(blocked=True, missing=["docs"])
        with patch(PLAN, return_value=(plan, None)), patch(
            SUMMARY, return_value={}
        ):
            _, blocked = _profile_plan("p.json", profile(), "R1", reasons)
        self.assertIs(blocked, True)
        codes = [r["code"] for r in reasons]
        self.assertEqual(codes, ["profile.plan_blocked"])
        self.assertNotIn("profile.plan_missing", codes)

    def test_clean_plan_adds_no_reason_and_returns_not_blocked(self) -> None:
        reasons: list[dict[str, str]] = []
        plan = planned()
        with patch(PLAN, return_value=(plan, None)), patch(
            SUMMARY, return_value={"available": True}
        ):
            _, blocked = _profile_plan("p.json", profile(), "R1", reasons)
        self.assertIs(blocked, False)
        self.assertEqual(reasons, [])

    def test_reasons_are_appended_in_place_to_callers_list(self) -> None:
        reasons = [_reason("preexisting", "info", "kept")]
        with patch(PLAN, return_value=(planned(blocked=True), None)), patch(
            SUMMARY, return_value={}
        ):
            _profile_plan("p.json", profile(), "R1", reasons)
        self.assertEqual(
            [r["code"] for r in reasons],
            ["preexisting", "profile.plan_blocked"],
        )

    def test_merge_cadence_and_real_risk_are_forwarded(self) -> None:
        reasons: list[dict[str, str]] = []
        plan = planned()
        prof = profile()
        with patch(PLAN, return_value=(plan, None)) as plan_mock, patch(
            SUMMARY, return_value={}
        ) as summary_mock:
            _profile_plan("p.json", prof, "R2", reasons)
        plan_mock.assert_called_once_with(prof, "R2")
        args = summary_mock.call_args.args
        self.assertEqual(args[0], "p.json")
        self.assertIs(args[1], prof)
        self.assertEqual(args[2], "R2")
        self.assertIs(args[3], plan)
        self.assertEqual(args[4], "merge")

    def test_real_profile_summary_shape_is_preserved(self) -> None:
        # No mock of _profile_summary: pin the real summary dict the callers
        # hand back to the why/observe payload.
        reasons: list[dict[str, str]] = []
        plan = planned()
        with patch(PLAN, return_value=(plan, None)):
            summary, blocked = _profile_plan(
                Path("profiles/demo.json"), profile(), "R1", reasons
            )
        self.assertIs(blocked, False)
        self.assertEqual(
            summary,
            {
                "path": "profiles/demo.json",
                "available": True,
                "project": "fixture",
                "cadence": "merge",
                "risk": "R1",
                "selected": ["static"],
                "required": ["static"],
                "missing": [],
                "blocked": False,
                "reason": "ok",
                "autonomy_ceiling": "R1",
            },
        )


if __name__ == "__main__":
    unittest.main()
