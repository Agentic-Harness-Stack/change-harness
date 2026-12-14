"""Runner capability collection, validation, and requirement matching."""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from change_harness import runner_capability as capability_module

SCHEMA = "change-harness/runner-capability/v0.1"
REQUIREMENTS_SCHEMA = "change-harness/verification-requirements/v0.1"


def capability(**overrides: object) -> dict[str, object]:
    document: dict[str, object] = {
        "schema": SCHEMA,
        "runner_id": "quality-311",
        "labels": ["self-hosted", "linux", "x64", "quality-311"],
        "os": "linux",
        "arch": "x64",
        "runtimes": {"python": ["3.11"]},
        "tools": {"git": True, "docker": False},
        "network": "unknown",
        "source": "registered",
    }
    document.update(overrides)
    return document


class MatchRequirementsTests(unittest.TestCase):
    def test_python_311_runner_rejects_a_312_requirement(self) -> None:
        result = capability_module.match_requirements(
            {"runtimes": {"python": ["3.12"]}}, capability()
        )

        self.assertFalse(result["compatible"])
        self.assertEqual(
            result["mismatches"],
            ["runtime version mismatch: python 3.12 unavailable (have: 3.11)"],
        )
        self.assertIn("3.12", result["reason"])

    def test_matching_python_requirement_is_compatible(self) -> None:
        result = capability_module.match_requirements(
            {"runtimes": {"python": ["3.11"]}}, capability()
        )

        self.assertTrue(result["compatible"])
        self.assertEqual(result["mismatches"], [])
        self.assertEqual(result["reason"], "compatible")

    def test_label_selector_all_any_none(self) -> None:
        requirements = {
            "labels": ["self-hosted"],
            "selector": {
                "all": ["linux"],
                "any": ["quality-311", "quality-312"],
                "none": ["windows", "arm64"],
            },
        }

        result = capability_module.match_requirements(requirements, capability())

        self.assertTrue(result["compatible"])
        self.assertEqual(result["mismatches"], [])

    def test_label_selector_reports_each_unsatisfied_arm(self) -> None:
        requirements = {
            "labels": ["quality-312"],
            "selector": {
                "all": ["docker"],
                "any": ["quality-312", "quality-313"],
                "none": ["linux"],
            },
        }

        result = capability_module.match_requirements(requirements, capability())

        self.assertFalse(result["compatible"])
        self.assertEqual(
            result["mismatches"],
            [
                "missing label: quality-312",
                "selector requires label: docker",
                "selector matched none of: quality-312, quality-313",
                "selector forbids label: linux",
            ],
        )

    def test_unknown_runtime_fails_closed(self) -> None:
        result = capability_module.match_requirements(
            {"runtimes": {"node": ["20.11"]}}, capability()
        )

        self.assertFalse(result["compatible"])
        self.assertEqual(result["mismatches"], ["unknown runtime: node"])
        self.assertIn("node", result["reason"])

    def test_unknown_tool_and_requirement_field_fail_closed(self) -> None:
        unknown_tool = capability_module.match_requirements({"tools": {"gpu": True}}, capability())
        self.assertFalse(unknown_tool["compatible"])
        self.assertEqual(unknown_tool["mismatches"], ["unknown tool: gpu"])

        unknown_field = capability_module.match_requirements({"gpu": ["a100"]}, capability())
        self.assertFalse(unknown_field["compatible"])
        self.assertIn("unknown fields", unknown_field["reason"])
        self.assertIn("gpu", unknown_field["reason"])

    def test_os_and_arch_mismatch(self) -> None:
        result = capability_module.match_requirements(
            {"os": "macos", "arch": "arm64"}, capability()
        )

        self.assertFalse(result["compatible"])
        self.assertEqual(
            result["mismatches"],
            [
                "os mismatch: required macos, runner linux",
                "arch mismatch: required arm64, runner x64",
            ],
        )

    def test_matching_is_deterministic(self) -> None:
        requirements = {
            "schema": REQUIREMENTS_SCHEMA,
            "runtimes": {"python": ["3.12"]},
            "tools": {"docker": True},
        }

        first = capability_module.match_requirements(requirements, capability())
        second = capability_module.match_requirements(requirements, capability())

        self.assertEqual(first, second)

    def test_tool_requirement_can_assert_absence(self) -> None:
        result = capability_module.match_requirements(
            {"tools": {"git": True, "docker": False}}, capability()
        )

        self.assertTrue(result["compatible"])

    def test_unknown_capability_field_is_incompatible(self) -> None:
        result = capability_module.match_requirements({"os": "linux"}, capability(secret="value"))

        self.assertFalse(result["compatible"])
        self.assertIn("unknown fields", result["reason"])


class CollectionTests(unittest.TestCase):
    def test_collect_normalizes_platform_and_tools_without_paths(self) -> None:
        secret = "ghp_" + "a" * 36
        executable_paths = {
            "git": "/home/example/private/bin/git",
            "python3.13": "/home/example/private/bin/python3.13",
        }

        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": secret}):
            document = capability_module.collect_capability(
                system="Darwin",
                machine="x86_64",
                labels=("quality-311",),
                which=lambda name: executable_paths.get(name),
                version_probe=lambda path: "Python 3.13.2",
                python_versions=("3.12.4",),
            )

        self.assertEqual(document["os"], "macos")
        self.assertEqual(document["arch"], "x64")
        self.assertEqual(document["runner_id"], "local-macos-x64")
        self.assertEqual(
            document["labels"],
            ["self-hosted", "macos", "x64", "quality-311"],
        )
        self.assertEqual(document["runtimes"], {"python": ["3.12"]})
        self.assertTrue(document["tools"]["git"])
        self.assertFalse(document["tools"]["docker"])
        self.assertEqual(document["network"], "unknown")
        self.assertEqual(document["source"], "local-inspect")

        text = capability_module.serialize_capability(document)
        self.assertNotIn("/home/example", text)
        self.assertNotIn("private", text)
        self.assertNotIn(secret, text)
        self.assertNotIn("GITHUB_TOKEN", text)
        self.assertEqual(json.loads(text), document)

    def test_collect_discovers_probed_python_versions(self) -> None:
        document = capability_module.collect_capability(
            system="Linux",
            machine="aarch64",
            which=lambda name: "/private/bin/python3.13" if name == "python3.13" else None,
            version_probe=lambda path: "3.13.2",
        )

        self.assertIn("3.13", document["runtimes"]["python"])
        self.assertEqual(document["arch"], "arm64")
        self.assertNotIn("/private/bin", capability_module.serialize_capability(document))

    def test_secret_like_label_is_rejected(self) -> None:
        with self.assertRaises(capability_module.RunnerCapabilityError):
            capability_module.validate_capability(capability(labels=["ghp_" + "a" * 36]))


class ValidationTests(unittest.TestCase):
    def test_serialization_round_trips(self) -> None:
        document = capability_module.validate_capability(capability())

        text = capability_module.serialize_capability(document)
        self.assertEqual(capability_module.deserialize_capability(text), document)
        self.assertEqual(text, capability_module.serialize_capability(document))
        self.assertEqual(json.loads(text)["schema"], SCHEMA)

    def test_unknown_capability_field_is_rejected(self) -> None:
        with self.assertRaises(capability_module.RunnerCapabilityError) as caught:
            capability_module.validate_capability(capability(gpu=True))
        self.assertIn("unknown fields", str(caught.exception))

    def test_patch_versions_normalize_to_major_minor(self) -> None:
        document = capability_module.validate_capability(
            capability(runtimes={"python": ["3.11.9"]})
        )

        self.assertEqual(document["runtimes"], {"python": ["3.11"]})


if __name__ == "__main__":
    unittest.main()
