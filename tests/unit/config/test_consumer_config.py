"""Tests for the unified consumer configuration loader and model.

These tests are written before ``change_harness.consumer_config`` exists and
pin the contract shared by bootstrap, GitHub settings, and reviewer loading.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from change_harness.consumer_config import (
    DEFAULT_APP,
    DEFAULT_AUTONOMY,
    DEFAULT_BRANCH,
    DEFAULT_ENVIRONMENT,
    DEFAULT_MODE,
    DEFAULT_PROFILE,
    DEFAULT_ROOT,
    DEFAULT_RUNNER,
    REQUIRED_CHECK,
    AppConfig,
    ConsumerConfig,
    ConsumerConfigError,
    infer_repository,
    load_config,
    parse_github_remote,
    parse_yaml,
)

ROOT = repo_root()
REPO = "owner/doc-harness"
CONSUMER_SCHEMA = "change-harness/consumer/v0.1"


def write_config(tmp: str, text: str) -> Path:
    path = Path(tmp) / "change-harness.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def settings_yaml() -> str:
    return (
        "schema: change-harness/consumer/v1\n"
        f"repository: {REPO}\n"
        "required_checks:\n"
        "  - change-harness/verdict\n"
        "environment:\n"
        "  name: admission\n"
        "  deployment_branch: main\n"
        "app:\n"
        "  slug: change-harness-app\n"
        "  app_id: 123\n"
        "  installation_id: 9001\n"
    )


class DefaultTests(unittest.TestCase):
    def test_defaults_are_shadow_r0_and_minimal(self) -> None:
        config = ConsumerConfig.from_mapping({"repository": REPO})

        self.assertEqual(config.repository, REPO)
        self.assertEqual(config.mode, DEFAULT_MODE)
        self.assertEqual(config.mode, "shadow")
        self.assertEqual(config.autonomy, DEFAULT_AUTONOMY)
        self.assertEqual(config.autonomy, "R0")
        self.assertIsNone(config.author)
        self.assertEqual(config.reviewers, ())
        self.assertEqual(config.profile, DEFAULT_PROFILE)
        self.assertEqual(config.profile, "auto")
        self.assertEqual(config.root, DEFAULT_ROOT)
        self.assertEqual(config.app, AppConfig(mode=DEFAULT_APP))
        self.assertEqual(config.runner, DEFAULT_RUNNER)
        self.assertEqual(config.branch, DEFAULT_BRANCH)
        self.assertEqual(config.required_checks, (REQUIRED_CHECK,))
        self.assertEqual(config.environment, DEFAULT_ENVIRONMENT)
        self.assertEqual(config.deployment_branch, DEFAULT_BRANCH)
        self.assertFalse(config.merge_queue_enabled)
        self.assertEqual(config.merge_queue_method, "SQUASH")
        self.assertTrue(config.block_force_push)
        self.assertTrue(config.block_deletion)
        self.assertTrue(config.require_linear_history)

    def test_author_omitted_stays_none(self) -> None:
        text = (
            f"schema: {CONSUMER_SCHEMA}\n"
            f"repo: {REPO}\n"
            "mode: shadow\n"
            "autonomy: R0\n"
            "reviewers: []\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = load_config(write_config(tmp, text))

        self.assertIsNone(config.author)
        self.assertEqual(config.reviewers, ())

    def test_reviewers_empty_is_allowed_for_shadow_r0(self) -> None:
        config = ConsumerConfig.from_mapping(
            {"repository": REPO, "mode": "shadow", "autonomy": "R0", "reviewers": []}
        )

        self.assertEqual(config.reviewers, ())

    def test_json_document_is_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = load_config(
                write_config(
                    tmp,
                    json.dumps({"repository": REPO, "mode": "shadow"}, indent=2),
                )
            )

        self.assertEqual(config.repository, REPO)
        self.assertEqual(config.mode, "shadow")


class LoaderTests(unittest.TestCase):
    def test_malformed_yaml_is_rejected(self) -> None:
        for text in (
            "repository: [owner/repo\n",
            "repository: owner/repo\n  branch: main\n",
            "repository: owner/repo\n\tmode: shadow\n",
        ):
            with self.subTest(text=text):
                with self.assertRaises(ConsumerConfigError):
                    parse_yaml(text)

    def test_unknown_top_level_keys_are_rejected(self) -> None:
        with self.assertRaisesRegex(ConsumerConfigError, "unknown key"):
            ConsumerConfig.from_mapping({"repository": REPO, "unexpected": True})

    def test_missing_config_file_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(
                ConsumerConfigError, "configuration not found"
            ):
                load_config(Path(tmp) / "absent.yaml")

    def test_settings_style_document_is_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = load_config(write_config(tmp, settings_yaml()))

        self.assertEqual(config.repository, REPO)
        self.assertEqual(config.branch, "main")
        self.assertEqual(config.required_checks, (REQUIRED_CHECK,))
        self.assertEqual(config.environment, "admission")
        self.assertEqual(config.deployment_branch, "main")
        self.assertEqual(config.app.slug, "change-harness-app")
        self.assertEqual(config.app.app_id, 123)
        self.assertEqual(config.app.installation_id, 9001)

    def test_repo_alias_and_repository_are_equivalent(self) -> None:
        via_repo = ConsumerConfig.from_mapping({"repo": REPO})
        via_repository = ConsumerConfig.from_mapping({"repository": REPO})

        self.assertEqual(via_repo.repository, via_repository.repository)

    def test_minimal_adopter_example_is_valid_without_repo(self) -> None:
        text = (
            ROOT / "examples" / "adopters" / "doc-harness" / "change-harness.yaml"
        ).read_text(encoding="utf-8")
        config = ConsumerConfig.from_mapping(
            parse_yaml(text), require_repository=False
        )

        self.assertIsNone(config.repository)
        self.assertEqual(config.mode, "shadow")
        self.assertEqual(config.autonomy, "R0")
        self.assertIsNone(config.author)
        self.assertEqual(config.reviewers, ())
        self.assertEqual(config.profile, "auto")


class InferenceTests(unittest.TestCase):
    def init_git(self, root: Path, remotes: dict[str, str]) -> None:
        subprocess.run(
            ["git", "init", "-q"], cwd=root, check=True, capture_output=True, text=True
        )
        for name, url in remotes.items():
            subprocess.run(
                ["git", "remote", "add", name, url],
                cwd=root,
                check=True,
                capture_output=True,
                text=True,
            )

    def test_parse_github_remote_forms(self) -> None:
        cases = {
            "https://github.com/owner/name.git": "owner/name",
            "https://github.com/owner/name": "owner/name",
            "https://token@github.com/owner/name.git": "owner/name",
            "git@github.com:owner/name.git": "owner/name",
            "ssh://git@github.com/owner/name.git": "owner/name",
            "ssh://github.com/owner/name": "owner/name",
            "https://github.com/owner/name.git/": "owner/name",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(parse_github_remote(url), expected)
        self.assertIsNone(parse_github_remote("https://gitlab.com/owner/name.git"))
        self.assertIsNone(parse_github_remote("not a url"))

    def test_infer_repository_from_origin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.init_git(root, {"origin": "https://github.com/owner/doc-harness.git"})
            self.assertEqual(infer_repository(root), REPO)

    def test_load_config_infers_missing_repository(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.init_git(root, {"origin": "git@github.com:owner/doc-harness.git"})
            path = write_config(tmp, "mode: shadow\nautonomy: R0\nreviewers: []\n")

            config = load_config(path, infer_from=root)

        self.assertEqual(config.repository, REPO)

    def test_missing_repository_without_inference_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_config(tmp, "mode: shadow\n")
            with self.assertRaisesRegex(ConsumerConfigError, "repository is required"):
                load_config(path)

    def test_no_remote_fails_with_clear_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.init_git(root, {})
            with self.assertRaisesRegex(ConsumerConfigError, "cannot infer repository"):
                infer_repository(root)


class ConflictTests(unittest.TestCase):
    def test_repo_and_repository_must_agree(self) -> None:
        with self.assertRaisesRegex(ConsumerConfigError, "conflict"):
            ConsumerConfig.from_mapping(
                {"repository": REPO, "repo": "other/repo"}
            )

    def test_enforce_requires_reviewers(self) -> None:
        with self.assertRaisesRegex(ConsumerConfigError, "reviewer"):
            ConsumerConfig.from_mapping(
                {"repository": REPO, "mode": "enforce", "autonomy": "R0"}
            )

    def test_r1_or_higher_requires_reviewers(self) -> None:
        for autonomy in ("R1", "R2", "R3"):
            with self.subTest(autonomy=autonomy):
                with self.assertRaisesRegex(ConsumerConfigError, "reviewer"):
                    ConsumerConfig.from_mapping(
                        {"repository": REPO, "autonomy": autonomy}
                    )

    def test_r2_or_higher_requires_two_reviewers(self) -> None:
        with self.assertRaisesRegex(ConsumerConfigError, "two reviewers"):
            ConsumerConfig.from_mapping(
                {
                    "repository": REPO,
                    "autonomy": "R2",
                    "reviewers": ["reviewer-a"],
                }
            )

    def test_policy_overlay_aliases_must_agree(self) -> None:
        with self.assertRaisesRegex(ConsumerConfigError, "conflict"):
            ConsumerConfig.from_mapping(
                {
                    "repository": REPO,
                    "policy_overlay": {"a": 1},
                    "overlay": {"a": 2},
                }
            )

    def test_invalid_enums_are_rejected(self) -> None:
        cases = (
            {"mode": "block"},
            {"autonomy": "R4"},
            {"root": "adopt"},
            {"runner": "self-hosted:"},
            {"profile": "../outside.json"},
            {"profile": "C:/outside.json"},
        )
        for extra in cases:
            with self.subTest(extra=extra):
                with self.assertRaises(ConsumerConfigError):
                    ConsumerConfig.from_mapping({"repository": REPO, **extra})

    def test_invalid_reviewer_shapes_are_rejected(self) -> None:
        cases = (
            "not-a-list-or-mapping",
            [{"principal": "agent:a"}],
            ["a", "a"],
            {"seat_a": {"seat": "seat_b", "principal": "agent:b"}},
        )
        for reviewers in cases:
            with self.subTest(reviewers=reviewers):
                with self.assertRaises(ConsumerConfigError):
                    ConsumerConfig.from_mapping(
                        {"repository": REPO, "reviewers": reviewers}
                    )


class FullConfigTests(unittest.TestCase):
    def test_full_bootstrap_config_normalizes_all_sources(self) -> None:
        config = ConsumerConfig.from_mapping(
            {
                "schema": CONSUMER_SCHEMA,
                "repository": REPO,
                "mode": "enforce",
                "autonomy": "R2",
                "author": "agent-a",
                "reviewers": [
                    {
                        "seat": "reviewer-a",
                        "principal": "agent:a",
                        "command": ["python", "x.py"],
                    },
                    "reviewer-b",
                ],
                "profile": "profiles/doc-harness.json",
                "root": "existing",
                "app": {
                    "mode": "create",
                    "slug": "doc-app",
                    "app_id": 7,
                    "installation_id": 8,
                },
                "runner": "self-hosted:gpu",
                "ownership": {
                    "candidates": "change-harness.ownership.yaml",
                    "codeowners": ".github/CODEOWNERS",
                },
                "protected_paths": ["docs/process/**", "schema/**"],
                "policy": {"profile": "doc-harness"},
                "policy_overlay": "docs/overlay.json",
            }
        )

        self.assertEqual(config.author, "agent-a")
        self.assertEqual(
            [reviewer.seat for reviewer in config.reviewers],
            ["reviewer-a", "reviewer-b"],
        )
        self.assertEqual(config.reviewers[0].command, ("python", "x.py"))
        self.assertEqual(config.reviewers[1].seat, "reviewer-b")
        self.assertEqual(config.profile, "profiles/doc-harness.json")
        self.assertEqual(config.root, "existing")
        self.assertEqual(config.app.mode, "create")
        self.assertEqual(config.app.slug, "doc-app")
        self.assertEqual(config.runner, "self-hosted:gpu")
        self.assertEqual(
            config.protected_paths, ("docs/process/**", "schema/**")
        )
        self.assertEqual(config.policy, {"profile": "doc-harness"})
        self.assertEqual(config.overlay, "docs/overlay.json")
        self.assertEqual(
            dict(config.ownership),
            {
                "candidates": "change-harness.ownership.yaml",
                "codeowners": ".github/CODEOWNERS",
            },
        )

    def test_github_settings_shape_maps_to_settings_fields(self) -> None:
        text = settings_yaml() + (
            "branch: release\n"
            "merge_queue:\n"
            "  enabled: true\n"
            "  merge_method: rebase\n"
            "protections:\n"
            "  block_deletion: false\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = load_config(write_config(tmp, text))

        self.assertEqual(config.branch, "release")
        self.assertEqual(config.deployment_branch, "main")
        self.assertTrue(config.merge_queue_enabled)
        self.assertEqual(config.merge_queue_method, "REBASE")
        self.assertFalse(config.block_deletion)

    def test_branch_names_may_use_nested_slash_but_not_unsafe_forms(self) -> None:
        config = ConsumerConfig.from_mapping(
            {
                "repository": REPO,
                "branch": "release/1.0",
                "environment": {"deployment_branch": "release/1.0"},
            }
        )
        self.assertEqual(config.branch, "release/1.0")
        self.assertEqual(config.deployment_branch, "release/1.0")
        for branch in ("", "../main", "release//1.0", "release 1.0", "-main", "main."):
            with self.subTest(branch=branch), self.assertRaises(ConsumerConfigError):
                ConsumerConfig.from_mapping({"repository": REPO, "branch": branch})


class AssuranceTests(unittest.TestCase):
    def test_explicit_dual_accepts_two_reviewers_for_r2(self) -> None:
        config = ConsumerConfig.from_mapping(
            {
                "repository": REPO,
                "mode": "enforce",
                "autonomy": "R2",
                "assurance": "dual",
                "reviewers": ["kilo_reviewer", "workbuddy_reviewer"],
            }
        )

        self.assertEqual(config.assurance, "dual")
        self.assertEqual(
            [reviewer.seat for reviewer in config.reviewers],
            ["kilo_reviewer", "workbuddy_reviewer"],
        )

    def test_explicit_assurance_requires_the_declared_seat_count(self) -> None:
        cases = (
            {"assurance": "dual", "reviewers": ["only-one"]},
            {"assurance": "dual", "reviewers": ["a", "b", "c"]},
            {"assurance": "triple", "reviewers": ["a", "b"]},
            {"assurance": "triple", "reviewers": ["a", "b", "c", "d"]},
            {"assurance": "single", "reviewers": ["a"]},
        )
        for extra in cases:
            with self.subTest(extra=extra), self.assertRaises(ConsumerConfigError):
                ConsumerConfig.from_mapping({"repository": REPO, **extra})

    def test_dual_blocks_r3_and_keeps_triple_three_seat_contract(self) -> None:
        with self.assertRaises(ConsumerConfigError):
            ConsumerConfig.from_mapping(
                {
                    "repository": REPO,
                    "autonomy": "R3",
                    "assurance": "dual",
                    "reviewers": ["a", "b"],
                }
            )
        config = ConsumerConfig.from_mapping(
            {
                "repository": REPO,
                "autonomy": "R3",
                "assurance": "triple",
                "reviewers": ["a", "b", "c"],
            }
        )
        self.assertEqual(config.assurance, "triple")
        self.assertEqual(len(config.reviewers), 3)

    def test_legacy_config_without_assurance_keeps_two_reviewer_r2_compatibility(self) -> None:
        config = ConsumerConfig.from_mapping(
            {
                "repository": REPO,
                "autonomy": "R2",
                "reviewers": ["a", "b"],
            }
        )

        self.assertIsNone(config.assurance)
        self.assertEqual(len(config.reviewers), 2)

    def test_schema_declares_assurance_enum(self) -> None:
        path = ROOT / "spec" / "runtime" / "schemas" / "consumer-config.schema.json"
        document = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(
            document["properties"]["assurance"]["enum"], ["dual", "triple"]
        )


class SchemaTests(unittest.TestCase):
    def test_consumer_config_schema_is_present_and_valid(self) -> None:
        path = ROOT / "spec" / "runtime" / "schemas" / "consumer-config.schema.json"
        self.assertTrue(path.is_file())
        document = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(
            document["$schema"], "https://json-schema.org/draft/2020-12/schema"
        )
        self.assertEqual(document["type"], "object")
        self.assertTrue(document["title"])
        self.assertIs(document["additionalProperties"], False)
        properties = document["properties"]
        for key in (
            "schema",
            "repository",
            "repo",
            "mode",
            "autonomy",
            "author",
            "reviewers",
            "profile",
            "root",
            "app",
            "runner",
            "ownership",
            "protected_paths",
            "policy",
            "policy_overlay",
        ):
            with self.subTest(key=key):
                self.assertIn(key, properties)


if __name__ == "__main__":
    unittest.main()