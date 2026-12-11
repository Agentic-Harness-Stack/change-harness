"""Unit tests for deterministic consumer policy calibration.

The calibrator turns a small plan into a ``policy-overlay/v0.1`` document. The
contract pinned here: the written bytes are deterministic, the plan cannot
lower the universal C0 floor, a lowering value is refused unless it is declared
in ``demotions``, no-write is the default, and neither stdout nor the result
document echoes private material.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.policy import classify, load_policy
from change_harness.policy.calibration import (
    CALIBRATION_SCHEMA,
    PREVIEW_PATHS,
    CalibrationError,
    calibrate,
    render_human,
    render_overlay,
    validate_plan,
)

OVERLAY_SCHEMA = "change-harness/policy-overlay/v0.1"


class CalibrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.out = self.dir / "policies" / "consumer.policy.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _plan(self, **fields: object) -> dict:
        document: dict = {}
        document.update(fields)
        return document

    def test_success_writes_overlay_and_previews_representative_paths(self) -> None:
        plan = self._plan(
            profile="payments",
            risk_overrides={
                "src/**": "R2",
                "tests/**": "R1",
                "docs/**": "R0",
            },
            demotions=["risk_overrides[docs/**]"],
        )

        result = calibrate(plan, write=True, out=self.out)

        self.assertTrue(result["ok"])
        self.assertTrue(result["written"])
        self.assertEqual(result["schema"], CALIBRATION_SCHEMA)
        self.assertEqual(result["extends"], "universal")
        self.assertEqual(result["default_risk"], "C0")
        document = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(
            document,
            {
                "schema": OVERLAY_SCHEMA,
                "profile": "payments",
                "extends": "universal",
                "demotions": ["risk_overrides[docs/**]"],
                "risk_overrides": {
                    "docs/**": "R0",
                    "src/**": "R2",
                    "tests/**": "R1",
                },
            },
        )
        merged = load_policy(self.out)
        self.assertEqual(merged["default_risk"], "C0")
        self.assertEqual(classify(["unknown/area/file.xyz"], merged)["risk"], "C0")

        preview = {row["path"]: row for row in result["preview"]}
        for path in PREVIEW_PATHS:
            self.assertIn(path, preview)
        self.assertEqual(preview["src/app.py"]["before"], "C0")
        self.assertEqual(preview["src/app.py"]["after"], "R2")
        self.assertTrue(preview["src/app.py"]["changed"])
        self.assertEqual(preview["tests/test_app.py"]["after"], "R1")
        self.assertEqual(preview["docs/guide.md"]["after"], "R0")
        self.assertEqual(preview[".github/workflows/ci.yml"]["after"], "C0")
        self.assertEqual(preview["policies/consumer.policy.json"]["after"], "C0")
        self.assertEqual(preview["unknown/area/file.xyz"]["after"], "C0")

    def test_overrides_are_sorted_and_output_is_deterministic(self) -> None:
        first = calibrate(
            self._plan(risk_overrides={"tests/**": "R1", "src/**": "R2"}),
            out=self.out,
        )
        second = calibrate(
            self._plan(risk_overrides={"src/**": "R2", "tests/**": "R1"}),
            out=self.out,
        )
        self.assertEqual(first, second)
        self.assertEqual(
            list(first["overlay"]["risk_overrides"]),
            ["src/**", "tests/**"],
        )
        self.assertEqual(
            render_overlay(first["overlay"]),
            render_overlay(second["overlay"]),
        )

    def test_invalid_risk_values_are_rejected_without_echoing_them(self) -> None:
        for value in ("R9", "r0", "R0 ", 1, None, True):
            with self.subTest(value=value):
                with self.assertRaises(CalibrationError) as raised:
                    calibrate(self._plan(risk_overrides={"src/**": value}))
                self.assertIn("R0, R1, R2, R3", str(raised.exception))

    def test_c0_is_not_an_override_value(self) -> None:
        with self.assertRaises(CalibrationError) as raised:
            calibrate(self._plan(risk_overrides={"src/**": "C0"}))
        self.assertIn("C0", str(raised.exception))
        self.assertIn("floor", str(raised.exception))

    def test_non_object_plan_and_unknown_keys_are_rejected(self) -> None:
        for document in (None, [], "plan", 3):
            with self.subTest(document=document):
                with self.assertRaises(CalibrationError):
                    calibrate(document)
        with self.assertRaises(CalibrationError) as raised:
            calibrate(self._plan(profile="x", default_risk="R0"))
        self.assertIn("default_risk", str(raised.exception))

    def test_demotion_releases_the_floor_and_is_written(self) -> None:
        plan = self._plan(
            risk_overrides={"tests/**": "R0"},
            demotions=["risk_overrides[tests/**]"],
        )
        result = calibrate(plan, write=True, out=self.out)
        self.assertEqual(result["demotions"], ["risk_overrides[tests/**]"])
        self.assertEqual(
            result["overlay"]["risk_overrides"]["tests/**"], "R0"
        )
        merged = load_policy(self.out)
        self.assertEqual(classify(["tests/test_app.py"], merged)["risk"], "R0")
        preview = {row["path"]: row for row in result["preview"]}
        self.assertEqual(preview["tests/test_app.py"]["before"], "R1")
        self.assertEqual(preview["tests/test_app.py"]["after"], "R0")

    def test_undeclared_lowering_is_rejected(self) -> None:
        with self.assertRaises(CalibrationError) as raised:
            calibrate(self._plan(risk_overrides={"tests/**": "R0"}))
        self.assertIn("demotions", str(raised.exception))
        self.assertIn("R1", str(raised.exception))

    def test_universal_c0_paths_cannot_be_overridden_or_demoted(self) -> None:
        cases = (
            {"risk_overrides": {"root/**": "R0"}},
            {
                "risk_overrides": {"root/**": "R0"},
                "demotions": ["risk_overrides[root/**]"],
            },
            {"risk_overrides": {".github/workflows/**": "R3"}},
            {"risk_overrides": {"src/change_harness/permit.py": "R0"}},
        )
        for plan in cases:
            with self.subTest(plan=plan):
                with self.assertRaises(CalibrationError) as raised:
                    calibrate(plan)
                self.assertIn("C0", str(raised.exception))

    def test_malformed_or_unknown_demotions_are_rejected(self) -> None:
        cases = (
            {"demotions": ["default_risk"]},
            {"demotions": ["risk_overrides['tests/**']"]},
            {"demotions": ["risk_overrides[tests/**]"]},
            {
                "risk_overrides": {"src/**": "R2"},
                "demotions": ["risk_overrides[tests/**]"],
            },
            {
                "risk_overrides": {"src/**": "R2"},
                "demotions": ["risk_overrides[src/**]", "risk_overrides[src/**]"],
            },
            {
                "risk_overrides": {"**": "R0"},
                "demotions": ["risk_overrides[**]"],
            },
        )
        for plan in cases:
            with self.subTest(plan=plan):
                with self.assertRaises(CalibrationError):
                    calibrate(plan)

    def test_inert_demotion_warns_but_is_not_a_failure(self) -> None:
        result = calibrate(
            self._plan(
                risk_overrides={"src/**": "R2"},
                demotions=["risk_overrides[src/**]"],
            )
        )
        self.assertEqual(result["risk_overrides"]["src/**"], "R2")
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("inert", result["warnings"][0])

    def test_no_write_mode_is_the_default_and_leaves_the_target_absent(self) -> None:
        result = calibrate(self._plan(risk_overrides={"src/**": "R2"}), out=self.out)
        self.assertFalse(result["written"])
        self.assertFalse(self.out.exists())
        self.assertEqual(result["output"], str(self.out))

    def test_no_write_mode_does_not_overwrite_an_existing_file(self) -> None:
        self.out.parent.mkdir(parents=True)
        self.out.write_text("sentinel\n", encoding="utf-8")
        result = calibrate(self._plan(risk_overrides={"src/**": "R2"}), out=self.out)
        self.assertFalse(result["written"])
        self.assertEqual(self.out.read_text(encoding="utf-8"), "sentinel\n")

    def test_write_refuses_an_existing_file_without_force(self) -> None:
        self.out.parent.mkdir(parents=True)
        self.out.write_text(json.dumps({"schema": OVERLAY_SCHEMA}), encoding="utf-8")
        with self.assertRaises(CalibrationError) as raised:
            calibrate(
                self._plan(risk_overrides={"src/**": "R2"}),
                write=True,
                out=self.out,
            )
        self.assertIn("--force", str(raised.exception))
        self.assertEqual(
            self.out.read_text(encoding="utf-8"),
            json.dumps({"schema": OVERLAY_SCHEMA}),
        )

        calibrate(
            self._plan(risk_overrides={"src/**": "R2"}),
            write=True,
            out=self.out,
            force=True,
        )
        self.assertIn(OVERLAY_SCHEMA, self.out.read_text(encoding="utf-8"))

    def test_output_and_result_do_not_contain_private_material(self) -> None:
        secret = "-----BEGIN OPENSSH PRIVATE KEY-----\nnot-a-real-key\n"
        secret_file = self.dir / "keys" / "root.key"
        secret_file.parent.mkdir(parents=True)
        secret_file.write_text(secret, encoding="utf-8")

        with self.assertRaises(CalibrationError) as raised:
            calibrate(self._plan(private_key=secret))
        self.assertNotIn(secret, str(raised.exception))

        result = calibrate(
            self._plan(risk_overrides={"keys/**": "R3"}), out=self.out
        )
        rendered = json.dumps(result) + render_human(result)
        self.assertNotIn("PRIVATE KEY", rendered)
        self.assertNotIn(secret, rendered)
        self.assertNotIn("not-a-real-key", rendered)
        self.assertFalse(self.out.exists())

    def test_full_overlay_supports_ceiling_default_and_additive_c0(self) -> None:
        plan = self._plan(
            profile="pptforge",
            risk_overrides={"src/pptforge/**": "R2", "tests/**": "R1"},
            risk_ceiling="R2",
            default_risk="C0",
            c0=["ops/**", "policies/**"],
        )
        result = calibrate(plan, write=True, out=self.out)

        self.assertTrue(result["written"])
        document = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(document["risk_ceiling"], "R2")
        self.assertEqual(document["default_risk"], "C0")
        self.assertEqual(document["c0"], ["ops/**", "policies/**"])
        self.assertEqual(document["risk_overrides"], {"src/pptforge/**": "R2", "tests/**": "R1"})
        merged = load_policy(self.out)
        self.assertEqual(merged["risk_ceiling"], "R2")
        self.assertEqual(classify(["ops/tool.sh"], merged)["risk"], "C0")
        self.assertEqual(classify(["policies/consumer.policy.json"], merged)["risk"], "C0")

    def test_invalid_ceiling_and_catch_all_c0_are_rejected(self) -> None:
        for plan in (
            self._plan(risk_ceiling="C0"),
            self._plan(risk_ceiling="R9"),
            self._plan(c0=["**"]),
            self._plan(c0="ops/**"),
        ):
            with self.subTest(plan=plan):
                with self.assertRaises(CalibrationError):
                    calibrate(plan)

    def test_validate_plan_returns_normalized_sorted_values(self) -> None:
        profile, overrides, demotions, ceiling, default_risk, c0 = validate_plan(
            {
                "profile": "  payments  ",
                "risk_overrides": {"tests/**": "R0", "docs/**": "R0"},
                "demotions": ["risk_overrides[tests/**]"],
                "risk_ceiling": "R2",
                "default_risk": "C0",
                "c0": ["ops/**"],
            }
        )
        self.assertEqual(profile, "payments")
        self.assertEqual(overrides, {"tests/**": "R0", "docs/**": "R0"})
        self.assertEqual(demotions, ["risk_overrides[tests/**]"])
        self.assertEqual(ceiling, "R2")
        self.assertEqual(default_risk, "C0")
        self.assertEqual(c0, ["ops/**"])

    def test_protected_policy_names_are_refused(self) -> None:
        plan = self._plan(risk_overrides={"src/**": "R2"})
        for name in ("universal.policy.json", "change-harness.policy.json"):
            with self.subTest(name=name):
                out = self.dir / "policies" / name
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text("sentinel\n", encoding="utf-8")
                with self.assertRaises(CalibrationError) as raised:
                    calibrate(plan, write=True, out=out, force=True)
                self.assertIn("protected policy", str(raised.exception))
                self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")

    def test_force_refuses_to_drop_unexpressible_fields(self) -> None:
        out = self.dir / "policies" / "consumer.policy.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {
                    "schema": OVERLAY_SCHEMA,
                    "packages": {"roots": ["apps"]},
                    "r1": ["scripts/**"],
                }
            ),
            encoding="utf-8",
        )
        before = out.read_text(encoding="utf-8")
        with self.assertRaises(CalibrationError) as raised:
            calibrate(
                self._plan(risk_overrides={"src/**": "R2"}),
                write=True,
                out=out,
                force=True,
            )
        self.assertIn("cannot preserve", str(raised.exception))
        self.assertEqual(out.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
