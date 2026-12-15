"""The CLI settings-config fallback must fail closed on operator config errors.

``ch plan``/``ch apply`` load ``--config`` through
``_settings_config_from_file``.  A compatibility fallback lets a minimal file
whose ``required_checks`` omit the harness verdict check still work.  But the
fallback used to swallow *every* ConfigError and rebuild a config from only
``repo``/``required_checks`` plus library defaults -- silently discarding a
misspelled or forbidden key and reporting success for settings the operator
never declared.  These tests pin that unknown/forbidden keys are refused.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import sys

REPO_ROOT = repo_root()
for _path in (REPO_ROOT / "src", REPO_ROOT / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from change_harness.cli.main import _settings_config_from_file  # noqa: E402
from change_harness.hosts.github_settings import ConfigError  # noqa: E402


class SettingsConfigFailClosedTests(unittest.TestCase):
    def _load(self, text: str):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.yaml"
            path.write_text(text, encoding="utf-8")
            return _settings_config_from_file(path)

    def test_misspelled_key_is_refused_not_silently_defaulted(self) -> None:
        # The strict loader rejects the unknown key; the fallback must not
        # swallow it and proceed with default environment/bypass settings.
        with self.assertRaises(ConfigError) as ctx:
            self._load(
                "repo: owner/name\n"
                "require_linear_histry: false\n"
                "required_checks:\n"
                "  - change-harness/verdict\n"
            )
        self.assertIn("unknown key", str(ctx.exception))

    def test_admin_bypass_at_top_level_is_refused(self) -> None:
        # ``can_admins_bypass`` is not a top-level key; a typo/misplacement
        # must reach the operator instead of being dropped by the fallback.
        with self.assertRaises(ConfigError) as ctx:
            self._load(
                "repo: owner/name\n"
                "can_admins_bypass: true\n"
                "required_checks:\n"
                "  - change-harness/verdict\n"
            )
        self.assertIn("unknown key", str(ctx.exception))

    def test_minimal_checks_without_verdict_is_still_bridged(self) -> None:
        # Preserve the fallback's legitimate purpose: a minimal config whose
        # only problem is a missing verdict check is still accepted, with the
        # harness check added.
        config = self._load(
            "repo: owner/name\n"
            "app:\n"
            "  app_id: 123\n"
            "required_checks:\n"
            "  - ci/build\n"
        )
        self.assertEqual(config.repository, "owner/name")
        self.assertIn("ci/build", config.required_checks)
        self.assertIn("change-harness/verdict", config.required_checks)

    def test_missing_app_id_is_refused(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            self._load(
                "repo: owner/name\n"
                "required_checks:\n"
                "  - change-harness/verdict\n"
            )
        self.assertIn("app.app_id", str(ctx.exception))

    def test_bad_repository_slug_is_refused(self) -> None:
        with self.assertRaises(ConfigError):
            self._load("repo: not-a-slug\nrequired_checks:\n  - ci/build\n")

    def test_admin_bypass_with_missing_verdict_is_not_bridged(self) -> None:
        # required_checks is validated before environment in the strict loader.
        # The fallback must re-validate, otherwise this illegal field is dropped
        # together with the missing-verdict error and defaults are reported.
        with self.assertRaises(ConfigError) as ctx:
            self._load(
                "repo: owner/name\n"
                "required_checks:\n"
                "  - ci/build\n"
                "environment:\n"
                "  can_admins_bypass: true\n"
            )
        self.assertIn("can_admins_bypass", str(ctx.exception))

    def test_bad_merge_method_with_missing_verdict_is_not_bridged(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            self._load(
                "repo: owner/name\n"
                "required_checks:\n"
                "  - ci/build\n"
                "merge_queue:\n"
                "  merge_method: BOGUS\n"
            )
        self.assertIn("merge_queue.merge_method", str(ctx.exception))

    def test_legal_fields_survive_the_compatibility_bridge(self) -> None:
        config = self._load(
            "repo: owner/name\n"
            "branch: release\n"
            "app:\n"
            "  app_id: 123\n"
            "environment:\n"
            "  name: production\n"
            "  deployment_branch: release\n"
            "required_checks:\n"
            "  - ci/build\n"
        )
        self.assertEqual(config.branch, "release")
        self.assertEqual(config.environment, "production")
        self.assertEqual(config.deployment_branch, "release")
        self.assertIn("ci/build", config.required_checks)
        self.assertIn("change-harness/verdict", config.required_checks)


if __name__ == "__main__":
    unittest.main()
