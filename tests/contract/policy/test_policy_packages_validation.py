"""``load_policy`` must validate every schema-declared ``packages`` subfield.

``spec/admission/schemas/policy-profile.schema.json`` and ``spec/runtime/schemas/policy-overlay.schema.json``
both declare ``packages.roots`` / ``*_globs`` as path lists and
``packages.{source,test,build_config,dependency,unknown}_risk`` as R-tier enums.
The loader is the dependency-free authority the gate actually runs (it does not
evaluate the JSON schema), so it must enforce those contracts on every path.

R34/R35 closed the "presence is not validity" gap for the top-level risk and
path fields. Before R36 the ``packages`` block was still exempt on a plain
policy: ``load_policy`` called ``_merge_packages(packages, {})``, and because
that helper validates values only inside the overlay-key loop, an empty overlay
validated nothing but the key set. The extended path, by contrast, passed the
overlay's ``packages`` as the second argument and did validate each subfield.

The fail-open is concrete: ``_package_risk`` reads a package risk with
``risk = packages.get(risk_key, fallback)`` and only accepts it when
``isinstance(risk, str) and risk in RISK_RANK``. So a misspelled
``source_risk: "c0"`` (lower-case) loaded cleanly, was discarded by that guard,
and the path fell back to the hard-coded R2 -- demoting a file the operator had
marked C0. A scalar ``roots`` similarly skipped the whole package stage.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
sys.path.insert(0, str(REPO / "src"))

from change_harness.policy import (  # noqa: E402
    PolicyError,
    classify,
    load_policy,
)

# Minimal but schema-shaped base policy: every required key present and valid,
# with C0 as the universal default floor.
BASE: dict[str, object] = {
    "schema": "change-harness/policy/v0.1",
    "c0": [],
    "r3": [],
    "r2": [],
    "r1": [],
    "r0": [],
    "default_risk": "C0",
}

PACKAGE_LIST_FIELDS = (
    "roots",
    "source_globs",
    "test_globs",
    "build_config_globs",
    "dependency_globs",
)
PACKAGE_RISK_FIELDS = (
    "source_risk",
    "test_risk",
    "build_config_risk",
    "dependency_risk",
    "unknown_risk",
)


def write_policy(directory: str, packages: object) -> Path:
    document = dict(BASE)
    document["packages"] = packages
    target = Path(directory) / "policy.json"
    target.write_text(json.dumps(document), encoding="utf-8")
    return target


class PlainPackagesValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def test_valid_packages_still_load(self) -> None:
        packages = {
            "roots": ["libs/*"],
            "source_globs": ["src/**"],
            "test_globs": ["tests/**"],
            "source_risk": "C0",
            "test_risk": "R1",
            "unknown_risk": "R2",
        }
        policy = load_policy(write_policy(self._tmp.name, packages))
        self.assertEqual(policy["packages"]["source_risk"], "C0")

    def test_malformed_list_fields_are_refused(self) -> None:
        for key in PACKAGE_LIST_FIELDS:
            for value in ("libs/*", 123, {"x": 1}, ["ok", 7], None):
                with self.subTest(key=key, value=value):
                    with self.assertRaises(PolicyError):
                        load_policy(
                            write_policy(self._tmp.name, {key: value})
                        )

    def test_non_enum_risk_fields_are_refused(self) -> None:
        for key in PACKAGE_RISK_FIELDS:
            for value in ("c0", " R3 ", "bogus", "", 3, None, True):
                with self.subTest(key=key, value=value):
                    with self.assertRaises(PolicyError):
                        load_policy(
                            write_policy(self._tmp.name, {key: value})
                        )

    def test_typoed_c0_package_risk_cannot_demote_to_r2(self) -> None:
        """The exact fail-open: a misspelled C0 source_risk used to be silently
        discarded by ``_package_risk`` so the file fell back to R2. With the
        shape validation in place the malformed policy cannot even load."""
        packages = {
            "roots": ["libs/*"],
            "source_globs": ["src/**"],
            "source_risk": "c0",
        }
        path = write_policy(self._tmp.name, packages)
        with self.assertRaises(PolicyError):
            policy = load_policy(path)
            self.assertEqual(
                classify(["libs/foo/src/secret.py"], policy)["risk"], "C0"
            )

    def test_packages_must_be_object(self) -> None:
        for value in (["x"], "roots", 5, None):
            with self.subTest(value=value):
                with self.assertRaises(PolicyError):
                    load_policy(write_policy(self._tmp.name, value))


if __name__ == "__main__":
    unittest.main()
