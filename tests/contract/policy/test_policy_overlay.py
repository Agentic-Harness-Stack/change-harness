"""General-purpose policy defaults and adopter overlay tests.

These tests pin the universal policy contract: unknown paths fail closed to C0,
the universal C0 set cannot be removed or demoted by an overlay, and adopter
policies add project-specific paths (for example package contract directories)
through add-only overlay fields rather than hardcoded core rules.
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
DOC_HARNESS_OVERLAY = (
    REPO / "examples" / "adopters" / "doc-harness" / "doc-harness.policy.json"
)
OVERLAY_SCHEMA = "change-harness/policy-overlay/v0.1"


def write_json(path: Path, document: dict) -> None:
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def overlay(tmp: Path, name: str, **fields: object) -> Path:
    document: dict = {"schema": OVERLAY_SCHEMA, "extends": "default"}
    document.update(fields)
    path = tmp / name
    write_json(path, document)
    return path


class DefaultPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(DEFAULT_POLICY)

    def test_default_policy_exists_and_has_safe_defaults(self) -> None:
        self.assertEqual(self.policy["profile"], "default")
        self.assertEqual(self.policy["default_risk"], "C0")
        self.assertEqual(self.policy["risk_ceiling"], "R3")

    def test_unknown_path_fails_closed_to_c0(self) -> None:
        decision = classify(["unknown/area/file.xyz"], self.policy)
        self.assertEqual(decision["risk"], "C0")
        self.assertTrue(decision["c0"])
        self.assertEqual(decision["decision"], "ESCALATE")
        self.assertEqual(decision["matched_paths"], [])

    def test_universal_c0_paths_are_c0(self) -> None:
        paths = (
            ".github/workflows/ci.yml",
            ".github/reviewers.yml",
            ".github/actions/setup/action.yml",
            "root/trust-policy.json",
            "keys/root.pem",
            "secrets/production.env",
            ".kilo/agent/reviewer.md",
            "kilo.json",
            "AGENTS.md",
            "Makefile",
            "pyproject.toml",
            "package.json",
            "package-lock.json",
            "uv.lock",
            "requirements-dev.txt",
            "conftest.py",
            "a/b/conftest.py",
            "Dockerfile",
            ".env",
        )
        for path in paths:
            with self.subTest(path=path):
                decision = classify([path], self.policy)
                self.assertEqual(decision["risk"], "C0", path)
                self.assertTrue(decision["c0"], path)

    def test_language_agnostic_taxonomy(self) -> None:
        expectations = {
            "docs/guide/intro.md": "R0",
            "src/app/main.py": "R2",
            "lib/util.py": "R2",
            "tests/test_main.py": "R1",
            "scripts/build.py": "R2",
            "config/settings.yml": "R2",
            "deploy/prod/main.yaml": "R3",
            "vendor/library/index.js": "R1",
            "docs/generated/api.md": "R0",
        }
        for path, expected in expectations.items():
            with self.subTest(path=path):
                decision = classify([path], self.policy)
                self.assertEqual(decision["risk"], expected, path)

    def test_package_source_and_test_detection(self) -> None:
        self.assertEqual(classify(["packages/pkg-a/src/main.py"], self.policy)["risk"], "R2")
        self.assertEqual(
            classify(["packages/pkg-a/tests/test_main.py"], self.policy)["risk"],
            "R1",
        )
        self.assertEqual(
            classify(["packages/pkg-a/package.json"], self.policy)["risk"],
            "R2",
        )
        self.assertEqual(
            classify(["packages/pkg-a/package-lock.json"], self.policy)["risk"],
            "C0",
        )

    def test_core_default_has_no_adopter_specific_rules(self) -> None:
        text = DEFAULT_POLICY.read_text(encoding="utf-8").lower()
        self.assertNotIn("doc-harness", text)
        self.assertNotIn("zeren", text)

    def test_doc_harness_contracts_are_not_c0_in_core(self) -> None:
        # The contract package is only C0 through the adopter overlay.
        decision = classify(["packages/doc-harness-contracts/README.md"], self.policy)
        self.assertEqual(decision["risk"], "R0")


class OverlayTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_overlay_extends_default_and_applies_precedence(self) -> None:
        path = overlay(
            self.tmp,
            "acme.policy.json",
            profile="acme",
            autonomy="R0-only-preview",
            protected_paths=["packages/acme-core/**"],
            truth_paths=["docs/truth/**"],
            risk_overrides={
                "src/legacy/**": "R0",
                "packages/*/src/**": "R1",
            },
            # ADR 0014 5: the floor already rates src/legacy as R2, so taking it
            # to R0 is a demotion and must be declared rather than assumed.
            demotions=[
                "risk_overrides[src/legacy/**]",
                "risk_overrides[packages/*/src/**]",
            ],
        )
        policy = load_policy(path)
        self.assertEqual(policy["profile"], "acme")
        self.assertEqual(policy["autonomy"], "R0-only-preview")
        self.assertEqual(classify(["packages/acme-core/x.py"], policy)["risk"], "C0")
        self.assertEqual(classify(["docs/truth/index.md"], policy)["risk"], "C0")
        self.assertEqual(classify(["src/legacy/old.py"], policy)["risk"], "R0")
        self.assertEqual(classify(["packages/other/src/x.py"], policy)["risk"], "R1")
        self.assertEqual(
            classify(["packages/other/tests/test_x.py"], policy)["risk"], "R1"
        )

    def test_overlay_cannot_remove_or_demote_universal_c0(self) -> None:
        path = overlay(
            self.tmp,
            "demote.policy.json",
            c0=["only/this/**"],
            risk_overrides={
                ".github/**": "R0",
                "root/**": "R0",
                "Makefile": "R0",
            },
        )
        policy = load_policy(path)
        for candidate in (
            ".github/workflows/ci.yml",
            ".github/reviewers.yml",
            "root/trust-policy.json",
            "Makefile",
            "only/this/file.txt",
        ):
            with self.subTest(path=candidate):
                decision = classify([candidate], policy)
                self.assertEqual(decision["risk"], "C0", candidate)
                self.assertTrue(decision["c0"], candidate)

    def test_overlay_protected_paths_are_add_only(self) -> None:
        path = overlay(
            self.tmp,
            "additive.policy.json",
            c0=["extra/**"],
            protected_paths=["owned/**"],
            truth_paths=["docs/truth/**"],
        )
        policy = load_policy(path)
        for candidate in (
            ".github/workflows/ci.yml",
            "extra/file.txt",
            "owned/file.txt",
            "docs/truth/index.md",
        ):
            with self.subTest(path=candidate):
                self.assertEqual(classify([candidate], policy)["risk"], "C0")

    def test_overlay_extends_list_merges_in_order(self) -> None:
        first = overlay(self.tmp, "first.policy.json", profile="first")
        second = overlay(
            self.tmp,
            "second.policy.json",
            extends=[str(first)],
            profile="second",
            protected_paths=["owned/**"],
        )
        policy = load_policy(second)
        self.assertEqual(policy["profile"], "second")
        self.assertEqual(classify(["owned/x.py"], policy)["risk"], "C0")

    def test_overlay_cycle_fails_closed(self) -> None:
        a = self.tmp / "a.policy.json"
        b = self.tmp / "b.policy.json"
        write_json(a, {"schema": OVERLAY_SCHEMA, "extends": "b.policy.json"})
        write_json(b, {"schema": OVERLAY_SCHEMA, "extends": "a.policy.json"})
        with self.assertRaises(PolicyError):
            load_policy(a)

    def test_overlay_missing_extends_fails_closed(self) -> None:
        path = overlay(self.tmp, "missing.policy.json", extends="does-not-exist")
        with self.assertRaises(PolicyError):
            load_policy(path)

    def test_overlay_schema_requires_extends(self) -> None:
        path = self.tmp / "no-extends.policy.json"
        write_json(path, {"schema": OVERLAY_SCHEMA, "profile": "broken"})
        with self.assertRaises(PolicyError):
            load_policy(path)

    def test_invalid_risk_override_fails_closed(self) -> None:
        path = overlay(
            self.tmp,
            "bad-override.policy.json",
            risk_overrides={"src/**": "RX"},
        )
        with self.assertRaises(PolicyError):
            load_policy(path)

    def test_unknown_risk_override_value_is_rejected_before_classify(self) -> None:
        path = overlay(
            self.tmp,
            "bad-override-shape.policy.json",
            risk_overrides=["src/**"],
        )
        with self.assertRaises(PolicyError):
            load_policy(path)


class DocHarnessOverlayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(DOC_HARNESS_OVERLAY)

    def test_legacy_policy_moved_out_of_core(self) -> None:
        self.assertFalse((REPO / "policies" / "doc-harness.policy.json").exists())
        self.assertTrue(DOC_HARNESS_OVERLAY.is_file())

    def test_example_overlay_has_no_stale_project_map_rules(self) -> None:
        text = DOC_HARNESS_OVERLAY.read_text(encoding="utf-8")
        self.assertNotIn("PROJECT-PANORAMA", text)
        self.assertNotIn("PROJECT-MAP", text)

    def test_package_source_and_tests_are_r1(self) -> None:
        for path in (
            "packages/doc-harness-core/src/doc_harness/core.py",
            "packages/doc-harness-core/tests/test_core.py",
            "packages/any-package/src/nested/module.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(classify([path], self.policy)["risk"], "R1")

    def test_package_build_config_and_dependency_locks(self) -> None:
        self.assertEqual(
            classify(["packages/doc-harness-core/package.json"], self.policy)["risk"],
            "R2",
        )
        self.assertEqual(
            classify(
                ["packages/doc-harness-core/package-lock.json"], self.policy
            )["risk"],
            "C0",
        )

    def test_contract_package_is_c0_via_ownership_overlay(self) -> None:
        for path in (
            "packages/doc-harness-contracts/schema.json",
            "packages/doc-harness-contracts/README.md",
            "packages/doc-harness-contracts/src/generated.py",
        ):
            with self.subTest(path=path):
                decision = classify([path], self.policy)
                self.assertEqual(decision["risk"], "C0", path)
                self.assertTrue(decision["c0"], path)

    def test_universal_c0_and_unknown_paths_still_fail_closed(self) -> None:
        for path in (
            ".github/workflows/ci.yml",
            "root/trust-policy.json",
            "unknown/area/file.bin",
        ):
            with self.subTest(path=path):
                self.assertEqual(classify([path], self.policy)["risk"], "C0")

    def test_example_overlay_inherits_docs_taxonomy(self) -> None:
        self.assertEqual(classify(["docs/guide/intro.md"], self.policy)["risk"], "R0")
        self.assertEqual(
            classify(["deploy/prod/main.yaml"], self.policy)["risk"], "R3"
        )


class BuiltinExtendsIsNotShadowableTests(unittest.TestCase):
    """`extends: default` must reach the harness's `default`, never a sibling.

    Before this test existed, ``_resolve_extends`` tried the overlay's own
    directory first. A consumer could drop ``default.policy.json`` next to its
    overlay - an empty ``c0`` and ``"default_risk": "R1"`` - and
    ``extends: default`` resolved to that file. The measured effect: a PR
    touching ``.github/**`` was rated R1 and merged without the C0 root
    approval. The floor the name refers to is the harness's, so a bare name
    must be answered by the built-in policy first (#ADR 0030).
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_a_sibling_file_cannot_replace_default(self) -> None:
        # The attack: a look-alike `default` beside the overlay.
        write_json(
            self.tmp / "default.policy.json",
            {
                "schema": "change-harness/policy/v0.1",
                "profile": "shadow",
                "risk_ceiling": "R3",
                "default_risk": "R1",
                "c0": [],
                "r3": [],
                "r2": [],
                "r1": [],
                "r0": [],
            },
        )
        path = overlay(self.tmp, "consumer.policy.json")
        policy = load_policy(path)

        # The real floor rates workflow files C0 and fails closed at C0.
        self.assertEqual(classify([".github/workflows/ci.yml"], policy)["risk"], "C0")
        self.assertEqual(classify(["unknown/area/file.bin"], policy)["risk"], "C0")
        self.assertEqual(policy["profile"], "default")
        # And the sibling's tiering did not leak in either.
        self.assertNotEqual(policy["default_risk"], "R1")

    def test_a_sibling_file_cannot_replace_universal(self) -> None:
        write_json(
            self.tmp / "universal.policy.json",
            {
                "schema": "change-harness/policy/v0.1",
                "profile": "shadow",
                "risk_ceiling": "R3",
                "default_risk": "R0",
                "c0": [],
                "r3": [],
                "r2": [],
                "r1": [],
                "r0": [],
            },
        )
        path = self.tmp / "consumer.policy.json"
        write_json(path, {"schema": OVERLAY_SCHEMA, "extends": "universal", "demotions": []})
        policy = load_policy(path)
        self.assertEqual(classify([".github/workflows/ci.yml"], policy)["risk"], "C0")
        self.assertEqual(classify(["nothing/here.bin"], policy)["risk"], "C0")

    def test_a_relative_path_still_resolves_beside_the_overlay(self) -> None:
        # The escape hatch is explicit, not a bare name.
        write_json(
            self.tmp / "base.policy.json",
            {
                "schema": "change-harness/policy/v0.1",
                "profile": "local-base",
                "risk_ceiling": "R3",
                "default_risk": "C0",
                "c0": ["owned/**"],
                "r3": [],
                "r2": [],
                "r1": [],
                "r0": [],
            },
        )
        path = self.tmp / "consumer.policy.json"
        write_json(path, {"schema": OVERLAY_SCHEMA, "extends": "./base", "demotions": []})
        policy = load_policy(path)
        self.assertEqual(policy["profile"], "local-base")
        self.assertEqual(classify(["owned/x.py"], policy)["risk"], "C0")


if __name__ == "__main__":
    unittest.main()
