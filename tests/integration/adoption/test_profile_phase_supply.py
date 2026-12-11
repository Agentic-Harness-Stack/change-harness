"""The shipped profile must name the phases a separate pinned CI job covers.

Why this exists
---------------
`externally_satisfied` was added (r96, PR #555) so a profile can say "this
required phase is run by another job, not by the report I feed". The field was
never used: `profiles/change-harness.json` still demanded a `docs` result from
the verdict workflow, and that workflow never runs `docs` (`make validate`).
Every verification report therefore came out blocked with
"missing phase result: docs" -- for every PR, independently of its content.

These tests are the anti-regression ratchet for that wiring. `static` is NOT
declared: the required `ci / test` job runs `python3 -m compileall -q src`
(`ci.yml:30`), so a declaration would excuse a result another required job
already produces.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
from pathlib import Path
import tempfile
import unittest

from change_harness import verification as V

REPO_ROOT = repo_root()
SHIPPED_PROFILE = REPO_ROOT / "profiles" / "change-harness.json"

# Phases a required CI job produces itself, so declaring them external would
# excuse a result that already exists: `static` from the required `ci / test`
# job (`ci.yml:30`, compileall), `tests` from the trusted-evidence job. Named
# for the property, not for a workflow -- an earlier name said verdict.yml and
# was wrong (Bishop N2, r99 round 3).
PRODUCED_BY_REQUIRED_CI = frozenset({"static", "tests"})


def _load() -> V.VerificationProfile:
    return V.load_profile(SHIPPED_PROFILE)


def _load_raw(data: dict) -> V.VerificationProfile:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "profile.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return V.load_profile(path)


def _shipped_raw() -> dict:
    return json.loads(SHIPPED_PROFILE.read_text(encoding="utf-8"))


class ShippedProfileDeclaresSupply(unittest.TestCase):
    def test_shipped_profile_redeems_docs(self) -> None:
        self.assertEqual(
            _load().externally_satisfied,
            ("docs",),
            "the shipped profile must declare `docs` as supplied elsewhere: "
            "verdict.yml never runs `make validate`, so no report can carry it",
        )

    def test_declared_phase_is_not_related_to_one_required_ci_produces(self) -> None:
        overlap = set(_load().externally_satisfied) & PRODUCED_BY_REQUIRED_CI
        self.assertEqual(
            overlap,
            set(),
            f"{sorted(overlap)} is produced by a required CI job; declaring it "
            "external would excuse a result that job already produces",
        )

    def test_declaration_is_bounded_and_never_tests(self) -> None:
        declared = _shipped_raw().get("externally_satisfied", [])
        self.assertLessEqual(len(declared), 1, "at most one phase may be excused")
        self.assertNotIn("tests", declared, "tests are the merge authority")

    def test_every_redeemed_phase_is_required_by_some_risk(self) -> None:
        profile = _load()
        required = {p for phases in profile.risks.values() for p in phases}
        for phase in profile.externally_satisfied:
            self.assertIn(
                phase,
                required,
                f"redeeming {phase!r} is meaningless: no risk class requires it",
            )


class StrictnessIsPreserved(unittest.TestCase):
    def test_undeclared_profile_stays_strict(self) -> None:
        raw = _shipped_raw()
        raw.pop("externally_satisfied", None)
        self.assertEqual(_load_raw(raw).externally_satisfied, ())

    def test_tests_can_never_be_declared(self) -> None:
        raw = _shipped_raw()
        raw["externally_satisfied"] = ["tests"]
        with self.assertRaises(ValueError):
            _load_raw(raw)

    def test_more_than_one_phase_is_refused_by_the_schema(self) -> None:
        # `maxItems: 1` is a JSON-Schema constraint; `load_profile` does not run
        # the schema, so this pins the documented contract where it lives.
        schema = json.loads(
            (REPO_ROOT / "spec" / "admission" / "schemas" / "verification-profile.schema.json")
            .read_text(encoding="utf-8")
        )
        cap = schema["properties"]["externally_satisfied"]["allOf"][0]
        self.assertEqual(cap["maxItems"], 1)


if __name__ == "__main__":
    unittest.main()
