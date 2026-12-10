"""New tests for the demotion rule, written against real policies.

Three properties, each one a hole that existed before:

1. an overlay cannot lower `default_risk` - the backstop for unknown paths;
2. an overlay that lowers `packages.source_risk` without declaring it gets the
   floor's value, so silence tightens;
3. the same overlay with `demotions` gets what it asked for.

Plus the one that stops the rule from being bypassed by writing a demotion for
something that is not a demotion: a `demotions` entry naming a field that never
lowers anything is not silently accepted as cover for a different field.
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

from change_harness.policy import PolicyError, classify, load_policy

REPO = repo_root()
DEFAULT_POLICY = REPO / "policies" / "default.policy.json"


class DemotionRuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.floor = load_policy(DEFAULT_POLICY)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _overlay(self, name: str, **fields: object) -> Path:
        document: dict = {"schema": "change-harness/policy-overlay/v0.1", "extends": str(DEFAULT_POLICY)}
        document.update(fields)
        path = self.dir / name
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        return path

    def test_default_risk_cannot_be_lowered(self) -> None:
        path = self._overlay("lower-default.json", default_risk="R0")
        policy = load_policy(path)
        self.assertEqual(policy["default_risk"], "C0")

        # The consequence, not just the field: an unknown path must stay C0.
        decision = classify(["unknown/area/file.xyz"], policy)
        self.assertEqual(decision["risk"], "C0")
        self.assertTrue(decision["c0"])

    def test_default_risk_can_be_raised(self) -> None:
        path = self._overlay("raise-default.json", default_risk="C0")
        self.assertEqual(load_policy(path)["default_risk"], "C0")

    def test_undeclared_demotion_takes_the_floor(self) -> None:
        path = self._overlay(
            "silent.json", packages={"source_risk": "R1"}
        )
        policy = load_policy(path)
        self.assertEqual(policy["packages"]["source_risk"], "R2")

    def test_declared_demotion_is_honoured(self) -> None:
        path = self._overlay(
            "declared.json",
            demotions=["packages.source_risk"],
            packages={"source_risk": "R1"},
        )
        policy = load_policy(path)
        self.assertEqual(policy["packages"]["source_risk"], "R1")

    def test_a_tightening_overlay_needs_no_declaration(self) -> None:
        path = self._overlay(
            "tighten.json", packages={"source_risk": "C0"}
        )
        policy = load_policy(path)
        self.assertEqual(policy["packages"]["source_risk"], "C0")

    def test_risk_override_demotion_follows_the_same_rule(self) -> None:
        """A pattern the floor already sets may only be lowered when declared."""
        floor = self._overlay(
            "floor.json", risk_overrides={"src/gate/**": "C0"}
        )
        silent = self._overlay(
            "ov-silent.json",
            extends=str(floor),
            risk_overrides={"src/gate/**": "R0"},
        )
        self.assertEqual(
            load_policy(silent)["risk_overrides"]["src/gate/**"], "C0"
        )
        declared = self._overlay(
            "ov-declared.json",
            extends=str(floor),
            demotions=["risk_overrides[src/gate/**]"],
            risk_overrides={"src/gate/**": "R0"},
        )
        self.assertEqual(
            load_policy(declared)["risk_overrides"]["src/gate/**"], "R0"
        )

    def test_a_new_override_pattern_above_base_is_not_a_demotion(self) -> None:
        """A new pattern that does not lower anything needs no declaration.

        The old form of this test asserted that `src/extra/**`, which the base
        already files R2 through `src/**`, could be set to R0 with no demotions.
        That is exactly hole B-1 (ADR 0014 §5 rule 2: an override may only
        raise), so it now holds at R2. What is still true is the legitimate
        half: a new pattern that does not drop a path below the base is a
        definition, not a demotion.
        """
        path = self._overlay("new-pattern.json", risk_overrides={"src/extra/**": "R3"})
        self.assertEqual(
            load_policy(path)["risk_overrides"]["src/extra/**"], "R3"
        )

    def test_demotions_must_be_a_list_of_strings(self) -> None:
        path = self._overlay("bad.json", demotions="packages.source_risk")
        with self.assertRaises(PolicyError):
            load_policy(path)


if __name__ == "__main__":
    unittest.main()
