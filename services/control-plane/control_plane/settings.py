"""Environment-backed configuration for the single-tenant control plane.

Configuration is explicit and required: a missing webhook secret, token, or
expected repository/project binding is a
:class:`ConfigurationError`, never a wildcard.  Secrets are read once from the
environment or supplied directly and are only handed to the host adapters; they
are never rendered, logged, or included in a dispatch result.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from change_harness.host_contract import CHECK_NAME, Decision

from .hosts.gerrit import GerritHostAdapter
from .hosts.github import GitHubHostAdapter
from .hosts.gitlab import GitLabHostAdapter
from .hosts.webhook import WebhookVerificationError

GITHUB_WEBHOOK_SECRET_ENV = (
    "CHANGE_HARNESS_GITHUB_WEBHOOK_SECRET",
    "CONTROL_PLANE_GITHUB_WEBHOOK_SECRET",
    "GITHUB_WEBHOOK_SECRET",
)
GITLAB_WEBHOOK_TOKEN_ENV = (
    "CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN",
    "CONTROL_PLANE_GITLAB_WEBHOOK_TOKEN",
    "GITLAB_WEBHOOK_TOKEN",
    "CHANGE_HARNESS_GITLAB_TOKEN",
)
EXPECTED_REPO_ENV = (
    "CHANGE_HARNESS_EXPECTED_REPO",
    "CHANGE_HARNESS_GITHUB_EXPECTED_REPO",
    "CONTROL_PLANE_EXPECTED_REPO",
    "CONTROL_PLANE_GITHUB_REPO",
    "EXPECTED_REPO",
)
EXPECTED_PROJECT_ENV = (
    "CHANGE_HARNESS_EXPECTED_PROJECT",
    "CHANGE_HARNESS_GITLAB_EXPECTED_PROJECT",
    "CHANGE_HARNESS_GERRIT_EXPECTED_PROJECT",
    "CONTROL_PLANE_EXPECTED_PROJECT",
    "CONTROL_PLANE_GITLAB_PROJECT",
    "EXPECTED_PROJECT",
)
CHECK_NAME_ENV = (
    "CHANGE_HARNESS_CHECK_NAME",
    "CONTROL_PLANE_CHECK_NAME",
    "CHECK_NAME",
)


class ConfigurationError(ValueError):
    """The control plane is missing or has invalid required configuration."""


SettingsError = ConfigurationError


def _lookup(
    environ: Mapping[str, str], names: tuple[str, ...]
) -> str | None:
    for name in names:
        value = environ.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _required_secret(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{label} is required")
    return value


def _required_binding(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{label} is required")
    return value.strip()


@dataclass(frozen=True)
class Settings:
    """Single-tenant webhook configuration.

    ``expected_repo`` is the GitHub ``owner/repo`` binding; GitLab and Gerrit
    use ``expected_project``.  Either binding may act as the fallback for the
    other so a single-tenant deployment can configure one target, but at least
    one binding is required for every adapter and there is no wildcard.
    """

    github_webhook_secret: str | None = field(default=None, repr=False)
    gitlab_webhook_token: str | None = field(default=None, repr=False)
    expected_repo: str | None = None
    expected_project: str | None = None
    check_name: str = CHECK_NAME

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        require_all: bool = True,
    ) -> Settings:
        """Read settings from ``environ`` (default: ``os.environ``)."""

        env = os.environ if environ is None else environ
        check_name = _lookup(env, CHECK_NAME_ENV)
        settings = cls(
            github_webhook_secret=_lookup(env, GITHUB_WEBHOOK_SECRET_ENV),
            gitlab_webhook_token=_lookup(env, GITLAB_WEBHOOK_TOKEN_ENV),
            expected_repo=_lookup(env, EXPECTED_REPO_ENV),
            expected_project=_lookup(env, EXPECTED_PROJECT_ENV),
            check_name=(
                check_name.strip() if check_name is not None else CHECK_NAME
            ),
        )
        if require_all:
            settings.validate()
        return settings

    @classmethod
    def from_environment(
        cls, environ: Mapping[str, str] | None = None
    ) -> Settings:
        """Alias for :meth:`from_env`."""

        return cls.from_env(environ)

    @property
    def github_repo(self) -> str | None:
        return self.expected_repo or self.expected_project

    @property
    def gitlab_project(self) -> str | None:
        return self.expected_project or self.expected_repo

    @property
    def gerrit_project(self) -> str | None:
        return self.expected_project or self.expected_repo

    def validate_check_name(self) -> None:
        try:
            Decision(verdict="unknown", risk="C0", check_name=self.check_name)
        except (TypeError, ValueError):
            raise ConfigurationError(
                "check_name is not a valid check name"
            ) from None

    def github_adapter(self) -> GitHubHostAdapter:
        self.validate_check_name()
        secret = _required_secret(
            self.github_webhook_secret, "GitHub webhook secret"
        )
        repo = _required_binding(
            self.github_repo, "expected GitHub repository"
        )
        try:
            return GitHubHostAdapter(secret, expected_repo=repo)
        except (WebhookVerificationError, ValueError):
            raise ConfigurationError(
                "GitHub webhook configuration is invalid"
            ) from None

    def gitlab_adapter(self) -> GitLabHostAdapter:
        self.validate_check_name()
        token = _required_secret(
            self.gitlab_webhook_token, "GitLab webhook token"
        )
        project = _required_binding(
            self.gitlab_project, "expected GitLab project"
        )
        try:
            return GitLabHostAdapter(token, expected_project=project)
        except (WebhookVerificationError, ValueError):
            raise ConfigurationError(
                "GitLab webhook configuration is invalid"
            ) from None

    def gerrit_adapter(self) -> GerritHostAdapter:
        self.validate_check_name()
        project = _required_binding(
            self.gerrit_project, "expected Gerrit project"
        )
        try:
            return GerritHostAdapter(expected_project=project)
        except (WebhookVerificationError, ValueError):
            raise ConfigurationError(
                "Gerrit webhook configuration is invalid"
            ) from None

    def validate(self) -> None:
        """Fail closed unless every exposed provider is configured."""

        self.github_adapter()
        self.gitlab_adapter()
        self.gerrit_adapter()


ControlPlaneSettings = Settings

__all__ = [
    "CHECK_NAME_ENV",
    "ConfigurationError",
    "ControlPlaneSettings",
    "EXPECTED_PROJECT_ENV",
    "EXPECTED_REPO_ENV",
    "GITHUB_WEBHOOK_SECRET_ENV",
    "GITLAB_WEBHOOK_TOKEN_ENV",
    "Settings",
    "SettingsError",
]
