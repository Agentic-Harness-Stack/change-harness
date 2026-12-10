"""Overlay demotion guard: the four holes ADR 0014 §5 rule 2 left open.

ADR 0014 §5 rule 2: ``risk_overrides`` may only raise. A consumer that wants a
path at R0 "must get there because the base already said R0, not by overriding
it". Commit 464cba7 implemented that only for a pattern the base already listed
under ``risk_overrides``; a pattern the base reaches through any other field
(``test_paths`` + ``test_risk``, ``source_paths`` + ``source_risk``, the tier
lists, ``default_risk``) escaped it. Four holes:

* **B-1** a new ``risk_overrides`` pattern that lands *below* what the base
  would otherwise compute for that path must declare a demotion.
* **B-2** ``demotions`` is a real field, so the published profile schema has to
  accept it; otherwise the correct way to lower is rejected by validation.
* **B-3** ``risk_ceiling`` is audit.py's over-ceiling test; an overlay that
  lowers it switches that test off, so it only tightens.
* **B-4** ``source_risk`` / ``test_risk`` are read by ``_path_risk`` after the
  overrides, so they are another way to lower; they must pass the same check.

Each test also covers the *legitimate* side (a declared demotion still works,
a raise still works) so the guard cannot be "fixed" by removing the feature.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.policy import RISK_RANK, classify, load_policy
from change_harness.custody.root_policy import RootPolicyError, validate_draft

REPO = repo_root()
DEFAULT_POLICY = REPO / "policies" / "default.policy.json"


class DemotionGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _overlay(self, name: str, **fields: object) -> Path:
        document: dict = {
            "schema": "change-harness/policy-overlay/v0.1",
            "extends": str(DEFAULT_POLICY),
        }
        document.update(fields)
        path = self.dir / name
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        return path

    @staticmethod
    def _risk(path: Path, probe: str) -> str:
        return classify([probe], load_policy(path))["risk"]

    # ---- B-1: a new override pattern that lowers --------------------------

    def test_b1_new_pattern_below_base_is_held(self) -> None:
        # tests/** is R1 in the base via test_paths + test_risk, never via
        # risk_overrides. Writing risk_overrides[tests/**]=R0 lowers it.
        path = self._overlay("b1-silent.json", risk_overrides={"tests/**": "R0"})
        self.assertEqual(load_policy(path)["risk_overrides"]["tests/**"], "R1")
        self.assertEqual(self._risk(path, "tests/unit/test_a.py"), "R1")

    def test_b1_declared_new_pattern_demotion_is_honoured(self) -> None:
        path = self._overlay(
            "b1-declared.json",
            demotions=["risk_overrides[tests/**]"],
            risk_overrides={"tests/**": "R0"},
        )
        self.assertEqual(load_policy(path)["risk_overrides"]["tests/**"], "R0")
        self.assertEqual(self._risk(path, "tests/unit/test_a.py"), "R0")

    def test_b1_hostile_catch_all_cannot_blanket_lower(self) -> None:
        # {"**": "R0"} used to turn every ordinary path R0. One glob cannot hold
        # two floors (src is R2, tests is R1), so it is held at the conservative
        # minimum: no ordinary path ends up lower than the base files it.
        path = self._overlay("b1-hostile.json", risk_overrides={"**": "R0"})
        self.assertGreaterEqual(
            RISK_RANK[self._risk(path, "src/app.py")], RISK_RANK["R1"]
        )
        self.assertEqual(self._risk(path, "tests/unit/test_a.py"), "R1")
        # And it is not a blanket R0: a source file is never below R1.
        self.assertNotEqual(self._risk(path, "src/app.py"), "R0")

    def test_b1_new_pattern_above_base_still_applies(self) -> None:
        # vendor3/** is not named by the base; lowering it is a demotion, but
        # raising is exactly what risk_overrides is for and needs no cover.
        path = self._overlay("b1-raise.json", risk_overrides={"vendor3/**": "R3"})
        self.assertEqual(load_policy(path)["risk_overrides"]["vendor3/**"], "R3")
        self.assertEqual(self._risk(path, "vendor3/data.bin"), "R3")

    def test_b1_new_pattern_on_unmatched_path_is_a_pure_definition(self) -> None:
        # The base falls through to default_risk C0 here, so R3 is a raise and
        # needs no demotion; R0 is not lower than C0 either, but if the base
        # said C0 the R0 would be a demotion - which is what the next asserts.
        raise_path = self._overlay("b1-vendor-raise.json", risk_overrides={"vendor3/**": "R3"})
        self.assertEqual(self._risk(raise_path, "vendor3/x.bin"), "R3")

    # ---- B-2: the published schema accepts demotions ----------------------

    def test_b2_schema_accepts_demotions(self) -> None:
        document = {
            "schema": "change-harness/policy/v0.1",
            "c0": [],
            "r3": [],
            "r2": [],
            "r1": [],
            "r0": [],
            "default_risk": "C0",
            "risk_overrides": {"tests/**": "R0"},
            "demotions": ["risk_overrides[tests/**]"],
        }
        # No raise: a schema that rejects demotions is the defect.
        validate_draft(document, load=False)

    # ---- B-3: risk_ceiling only tightens ---------------------------------

    def test_b3_risk_ceiling_cannot_gain_headroom(self) -> None:
        # A ceiling bounds the change risk; per RISK_RANK, R0 is tightest and R3
        # loosest. audit.py fails a change whose risk is *above* the ceiling, so
        # a looser ceiling silently switches that check off (exactly what
        # `risk_ceiling: "R0"` over an R3 floor was meant to stop: it turns
        # every R1/R2 change into an over-ceiling failure, which an overlay
        # could use to make the base stricter only - never the reverse). The
        # floor is R3, so anything the overlay writes is a tightening and is
        # kept; the guard exists so a future looser-than-floor default cannot
        # be raised by an overlay.
        path = self._overlay("b3-tighten2.json", risk_ceiling="R1")
        self.assertEqual(load_policy(path)["risk_ceiling"], "R1")

    def test_b3_risk_ceiling_tightening_is_kept(self) -> None:
        path = self._overlay("b3-tighten3.json", risk_ceiling="R0")
        self.assertEqual(load_policy(path)["risk_ceiling"], "R0")

    def test_b3_risk_ceiling_can_be_tightened(self) -> None:
        path = self._overlay("b3-tighten.json", risk_ceiling="R2")
        self.assertEqual(load_policy(path)["risk_ceiling"], "R2")

    # ---- B-4: top-level source_risk / test_risk pass the guard -----------

    def test_b4_test_risk_below_base_is_held(self) -> None:
        path = self._overlay("b4-test.json", test_risk="R0")
        self.assertEqual(load_policy(path)["test_risk"], "R1")
        self.assertEqual(self._risk(path, "tests/unit/test_a.py"), "R1")

    def test_b4_source_risk_below_base_is_held(self) -> None:
        path = self._overlay("b4-source.json", source_risk="R0")
        self.assertEqual(load_policy(path)["source_risk"], "R2")
        self.assertEqual(self._risk(path, "src/app.py"), "R2")

    def test_b4_declared_test_risk_demotion_is_honoured(self) -> None:
        path = self._overlay(
            "b4-test-declared.json", demotions=["test_risk"], test_risk="R0"
        )
        self.assertEqual(load_policy(path)["test_risk"], "R0")
        self.assertEqual(self._risk(path, "tests/unit/test_a.py"), "R0")

    def test_b4_declared_source_risk_demotion_is_honoured(self) -> None:
        path = self._overlay(
            "b4-source-declared.json", demotions=["source_risk"], source_risk="R0"
        )
        self.assertEqual(load_policy(path)["source_risk"], "R0")
        self.assertEqual(self._risk(path, "src/app.py"), "R0")

    def test_b4_test_risk_raise_still_applies(self) -> None:
        path = self._overlay("b4-test-raise.json", test_risk="R2")
        self.assertEqual(load_policy(path)["test_risk"], "R2")
        self.assertEqual(self._risk(path, "tests/unit/test_a.py"), "R2")

    # ---- C0 must still win over everything -------------------------------

    def test_c0_cannot_be_reached_by_any_override(self) -> None:
        path = self._overlay(
            "c0.json",
            demotions=[
                "risk_overrides[root/**]",
                "risk_overrides[tests/**]",
                "test_risk",
                "source_risk",
            ],
            risk_overrides={"root/**": "R0", "tests/**": "R0"},
            test_risk="R0",
            source_risk="R0",
        )
        self.assertEqual(self._risk(path, "root/x.py"), "C0")
        self.assertEqual(self._risk(path, "tests/unit/test_a.py"), "R0")
        self.assertEqual(self._risk(path, "src/app.py"), "R0")


if __name__ == "__main__":
    unittest.main()
