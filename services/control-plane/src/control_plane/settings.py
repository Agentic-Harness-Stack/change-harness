"""Environment-backed configuration for the single-tenant control plane.

Configuration is explicit and required: a missing webhook secret, token, or
expected repository/project binding is a
:class:`ConfigurationError`, never a wildcard.  Secrets are read once from the
environment or supplied directly and are only handed to the host adapters; they
are never rendered, logged, or included in a dispatch result.
"""

from __future__ import annotations

import os
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field

from change_harness.host_contract import CHECK_NAME, Decision
from change_harness.hosts.gerrit import GerritHostAdapter
from change_harness.hosts.github import GitHubHostAdapter
from change_harness.hosts.gitlab import GitLabHostAdapter
from change_harness.hosts.webhook import WebhookVerificationError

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
PUBLISH_ENABLED_ENV = (
    "CHANGE_HARNESS_PUBLISH_ENABLED",
    "CHANGE_HARNESS_OUTBOUND_ENABLED",
    "CONTROL_PLANE_PUBLISH_ENABLED",
)
GITHUB_APP_ID_ENV = (
    "CHANGE_HARNESS_APP_ID",
    "CHANGE_HARNESS_GITHUB_APP_ID",
    "CONTROL_PLANE_GITHUB_APP_ID",
    "GITHUB_APP_ID",
    "GH_APP_ID",
)
FORBIDDEN_APP_PRIVATE_KEY_ENV = (
    "CHANGE_HARNESS_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_GITHUB_APP_PRIVATE_KEY",
    "CONTROL_PLANE_GITHUB_APP_PRIVATE_KEY",
    "GITHUB_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_APP_PRIVATE_KEY_REF",
    "CHANGE_HARNESS_APP_PRIVATE_KEY_FILE",
    "CHANGE_HARNESS_APP_PRIVATE_KEY_PATH",
    "CHANGE_HARNESS_GITHUB_APP_PRIVATE_KEY_REF",
    "CONTROL_PLANE_GITHUB_APP_PRIVATE_KEY_REF",
    "GITHUB_APP_PRIVATE_KEY_REF",
    "GITHUB_APP_PRIVATE_KEY_FILE",
)
SIGNER_URL_ENV = (
    "CHANGE_HARNESS_SIGNER_URL",
    "CONTROL_PLANE_SIGNER_URL",
)
SIGNER_TOKEN_ENV = (
    "CHANGE_HARNESS_SIGNER_TOKEN",
    "CONTROL_PLANE_SIGNER_TOKEN",
)
GITHUB_INSTALLATION_ID_ENV = (
    "CHANGE_HARNESS_INSTALLATION_ID",
    "CHANGE_HARNESS_GITHUB_INSTALLATION_ID",
    "CONTROL_PLANE_GITHUB_INSTALLATION_ID",
    "GITHUB_INSTALLATION_ID",
    "GH_INSTALLATION_ID",
)
GITLAB_API_TOKEN_ENV = (
    "CHANGE_HARNESS_GITLAB_API_TOKEN",
    "CHANGE_HARNESS_GITLAB_OUTBOUND_TOKEN",
    "CONTROL_PLANE_GITLAB_API_TOKEN",
    "CONTROL_PLANE_GITLAB_TOKEN",
    "GITLAB_API_TOKEN",
    "GITLAB_PRIVATE_TOKEN",
)
GITLAB_API_BASE_ENV = (
    "CHANGE_HARNESS_GITLAB_API_BASE",
    "CHANGE_HARNESS_GITLAB_URL",
    "CONTROL_PLANE_GITLAB_API_BASE",
    "GITLAB_API_BASE",
    "GITLAB_API_URL",
)
GITLAB_TARGET_URL_ENV = (
    "CHANGE_HARNESS_GITLAB_TARGET_URL",
    "CONTROL_PLANE_GITLAB_TARGET_URL",
    "GITLAB_TARGET_URL",
)
GERRIT_USERNAME_ENV = (
    "CHANGE_HARNESS_GERRIT_USERNAME",
    "CHANGE_HARNESS_GERRIT_HTTP_USERNAME",
    "CONTROL_PLANE_GERRIT_USERNAME",
    "GERRIT_USERNAME",
    "GERRIT_HTTP_USERNAME",
)
GERRIT_HTTP_PASSWORD_ENV = (
    "CHANGE_HARNESS_GERRIT_HTTP_PASSWORD",
    "CHANGE_HARNESS_GERRIT_PASSWORD",
    "CONTROL_PLANE_GERRIT_HTTP_PASSWORD",
    "GERRIT_HTTP_PASSWORD",
    "GERRIT_PASSWORD",
)
GERRIT_BASE_URL_ENV = (
    "CHANGE_HARNESS_GERRIT_BASE_URL",
    "CHANGE_HARNESS_GERRIT_URL",
    "CONTROL_PLANE_GERRIT_BASE_URL",
    "GERRIT_BASE_URL",
    "GERRIT_URL",
)
GERRIT_WEBHOOK_TOKEN_ENV = (
    "CHANGE_HARNESS_GERRIT_WEBHOOK_TOKEN",
    "CHANGE_HARNESS_GERRIT_GATEWAY_TOKEN",
    "CONTROL_PLANE_GERRIT_WEBHOOK_TOKEN",
    "GERRIT_WEBHOOK_TOKEN",
)
GERRIT_CA_BUNDLE_ENV = (
    "CHANGE_HARNESS_GERRIT_CA_BUNDLE",
    "CHANGE_HARNESS_CA_BUNDLE",
    "CONTROL_PLANE_GERRIT_CA_BUNDLE",
    "GERRIT_CA_BUNDLE",
)
GERRIT_STATE_PATH_ENV = (
    "CHANGE_HARNESS_GERRIT_STATE",
    "CHANGE_HARNESS_GERRIT_STATE_PATH",
    "CHANGE_HARNESS_GERRIT_EVENT_STORE",
    "CONTROL_PLANE_GERRIT_STATE",
    "GERRIT_STATE_PATH",
)
GERRIT_CHECKER_UUID_ENV = (
    "CHANGE_HARNESS_GERRIT_CHECKER_UUID",
    "CONTROL_PLANE_GERRIT_CHECKER_UUID",
    "GERRIT_CHECKER_UUID",
    "GERRIT_CHECKER",
)
GERRIT_SSH_HOST_ENV = (
    "CHANGE_HARNESS_GERRIT_SSH_HOST",
    "CONTROL_PLANE_GERRIT_SSH_HOST",
    "GERRIT_SSH_HOST",
)
GERRIT_SSH_PORT_ENV = (
    "CHANGE_HARNESS_GERRIT_SSH_PORT",
    "CONTROL_PLANE_GERRIT_SSH_PORT",
    "GERRIT_SSH_PORT",
)
GERRIT_SSH_USER_ENV = (
    "CHANGE_HARNESS_GERRIT_SSH_USER",
    "CONTROL_PLANE_GERRIT_SSH_USER",
    "GERRIT_SSH_USER",
)
GERRIT_SSH_KNOWN_HOSTS_ENV = (
    "CHANGE_HARNESS_GERRIT_SSH_KNOWN_HOSTS",
    "CONTROL_PLANE_GERRIT_SSH_KNOWN_HOSTS",
    "GERRIT_SSH_KNOWN_HOSTS",
)
GERRIT_SSH_IDENTITY_ENV = (
    "CHANGE_HARNESS_GERRIT_SSH_IDENTITY",
    "CONTROL_PLANE_GERRIT_SSH_IDENTITY",
    "GERRIT_SSH_IDENTITY",
)
PROVIDERS_ENV = (
    "CHANGE_HARNESS_PROVIDERS",
    "CONTROL_PLANE_PROVIDERS",
    "CHANGE_HARNESS_PROVIDER",
    "CONTROL_PLANE_PROVIDER",
)
REMOTE_UI_ENV = (
    "CHANGE_HARNESS_REMOTE_UI",
    "CONTROL_PLANE_REMOTE_UI",
)
REMOTE_UI_AUDIT_LOG_ENV = (
    "CHANGE_HARNESS_REMOTE_UI_AUDIT_LOG",
    "CHANGE_HARNESS_AUDIT_LOG",
    "CONTROL_PLANE_AUDIT_LOG",
)
REMOTE_UI_TRUSTED_ORIGINS_ENV = (
    "CHANGE_HARNESS_REMOTE_UI_TRUSTED_ORIGINS",
    "CONTROL_PLANE_REMOTE_UI_TRUSTED_ORIGINS",
)
STORE_ENV = (
    "CHANGE_HARNESS_STORE",
    "CHANGE_HARNESS_STORE_PATH",
    "CONTROL_PLANE_STORE",
)
_ENABLED_VALUES = frozenset({"1", "true", "yes", "on"})
_DISABLED_VALUES = frozenset({"", "0", "false", "no", "off"})

# Canonical order; also the only accepted names in CHANGE_HARNESS_PROVIDERS.
PROVIDER_NAMES = ("github", "gitlab", "gerrit")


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


def remote_ui_enabled(
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Return whether the deployment explicitly enabled the Remote UI.

    An absent flag keeps the previous application surface.  Recognized true
    and false values are accepted; any other value fails closed with a fixed
    message that carries no configuration values.
    """

    env = os.environ if environ is None else environ
    for name in REMOTE_UI_ENV:
        value = env.get(name)
        if value is None:
            continue
        normalized = value.strip().casefold()
        if normalized in _ENABLED_VALUES:
            return True
        if normalized in _DISABLED_VALUES:
            return False
        raise ConfigurationError(
            "the Remote UI enable flag must be one of "
            "1/0, true/false, yes/no, or on/off"
        )
    return False


def _normalize_providers(value: object) -> tuple[str, ...] | None:
    """Return a canonical, duplicate-free provider tuple.

    ``None`` means the deployment did not pin a list; the enabled set is then
    inferred from the webhook credentials it configured.  An explicit list is
    the only way to enable Gerrit, which has no inbound secret to infer from.
    """

    if value is None:
        return None
    if isinstance(value, str):
        raw: list[object] = list(value.split(","))
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raise ConfigurationError(
            "providers must be a comma-separated string or a sequence"
        )
    selected: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            raise ConfigurationError(
                "providers must contain only provider names"
            )
        name = item.strip().casefold()
        if not name:
            continue
        if name not in PROVIDER_NAMES:
            raise ConfigurationError(f"unknown provider name: {name!r}")
        selected.add(name)
    if not selected:
        raise ConfigurationError(
            "providers must name at least one of github, gitlab, gerrit"
        )
    return tuple(name for name in PROVIDER_NAMES if name in selected)


def _required_secret(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{label} is required")
    return value


def _required_binding(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{label} is required")
    return value.strip()


def _optional_int(value: object, label: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ConfigurationError(f"{label} must be a positive integer")
    if isinstance(value, int):
        if value <= 0:
            raise ConfigurationError(f"{label} must be a positive integer")
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.isdigit() and int(text) > 0:
            return int(text)
    raise ConfigurationError(f"{label} must be a positive integer")


def _optional_bool(value: object, label: str) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().casefold()
        if text in {"1", "true", "yes", "on", "enabled"}:
            return True
        if text in {"", "0", "false", "no", "off", "disabled"}:
            return False
    raise ConfigurationError(f"{label} must be a boolean")


_SETTING_ALIASES = {
    "app_id": "github_app_id",
    "signer": "signer_url",
    "signer_endpoint": "signer_url",
    "signer_service_token": "signer_token",
    "installation_id": "github_installation_id",
    "github_install_id": "github_installation_id",
    "github_app_install_id": "github_installation_id",
    "gitlab_token": "gitlab_api_token",
    "gitlab_private_token": "gitlab_api_token",
    "gitlab_outbound_token": "gitlab_api_token",
    "gitlab_api_url": "gitlab_api_base",
    "gitlab_url": "gitlab_api_base",
    "gitlab_target": "gitlab_target_url",
    "gerrit_http_username": "gerrit_username",
    "gerrit_user": "gerrit_username",
    "gerrit_password": "gerrit_http_password",
    "gerrit_http_pass": "gerrit_http_password",
    "gerrit_url": "gerrit_base_url",
    "gerrit_gateway_token": "gerrit_webhook_token",
    "gerrit_ca": "gerrit_ca_bundle",
    "gerrit_state": "gerrit_state_path",
    "gerrit_checker": "gerrit_checker_uuid",
    "gerrit_ssh_known_hosts_file": "gerrit_ssh_known_hosts",
    "gerrit_ssh_key": "gerrit_ssh_identity",
    "publish": "publish_enabled",
    "outbound_enabled": "publish_enabled",
}


@dataclass(frozen=True, init=False)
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
    providers: tuple[str, ...] | None = None
    check_name: str = CHECK_NAME
    publish_enabled: bool = False
    github_app_id: int | None = None
    signer_url: str | None = None
    signer_token: str | None = field(default=None, repr=False)
    github_installation_id: int | None = None
    gitlab_api_token: str | None = field(default=None, repr=False)
    gitlab_api_base: str | None = None
    gitlab_target_url: str | None = None
    gerrit_username: str | None = None
    gerrit_http_password: str | None = field(default=None, repr=False)
    gerrit_base_url: str | None = None
    gerrit_webhook_token: str | None = field(default=None, repr=False)
    gerrit_ca_bundle: str | None = None
    gerrit_state_path: str | None = None
    gerrit_checker_uuid: str | None = None
    gerrit_ssh_host: str | None = None
    gerrit_ssh_port: int | None = None
    gerrit_ssh_user: str | None = None
    gerrit_ssh_known_hosts: str | None = None
    gerrit_ssh_identity: str | None = None

    def __init__(
        self,
        github_webhook_secret: str | None = None,
        gitlab_webhook_token: str | None = None,
        expected_repo: str | None = None,
        expected_project: str | None = None,
        providers: object = None,
        check_name: str = CHECK_NAME,
        publish_enabled: bool = False,
        github_app_id: int | None = None,
        signer_url: str | None = None,
        signer_token: str | None = None,
        github_installation_id: int | None = None,
        gitlab_api_token: str | None = None,
        gitlab_api_base: str | None = None,
        gitlab_target_url: str | None = None,
        gerrit_username: str | None = None,
        gerrit_http_password: str | None = None,
        gerrit_base_url: str | None = None,
        gerrit_webhook_token: str | None = None,
        gerrit_ca_bundle: str | None = None,
        gerrit_state_path: str | None = None,
        gerrit_checker_uuid: str | None = None,
        gerrit_ssh_host: str | None = None,
        gerrit_ssh_port: int | None = None,
        gerrit_ssh_user: str | None = None,
        gerrit_ssh_known_hosts: str | None = None,
        gerrit_ssh_identity: str | None = None,
        **aliases: object,
    ) -> None:
        for legacy in (
            "github_app_private_key",
            "github_app_private_key_ref",
            "private_key",
            "private_key_ref",
            "github_private_key",
            "github_app_key",
            "app_private_key",
            "private_key_pem",
            "github_private_key_ref",
            "github_private_key_file",
            "github_private_key_path",
            "github_app_private_key_file",
            "github_app_private_key_path",
            "github_app_key_ref",
        ):
            if legacy in aliases and aliases.pop(legacy) is not None:
                raise ConfigurationError(
                    "GitHub App private keys are not accepted by the control "
                    "plane; use the signer service"
                )
        values: dict[str, object] = {
            "github_webhook_secret": github_webhook_secret,
            "gitlab_webhook_token": gitlab_webhook_token,
            "expected_repo": expected_repo,
            "expected_project": expected_project,
            "providers": _normalize_providers(providers),
            "check_name": check_name,
            "publish_enabled": publish_enabled,
            "github_app_id": github_app_id,
            "signer_url": signer_url,
            "signer_token": signer_token,
            "github_installation_id": github_installation_id,
            "gitlab_api_token": gitlab_api_token,
            "gitlab_api_base": gitlab_api_base,
            "gitlab_target_url": gitlab_target_url,
            "gerrit_username": gerrit_username,
            "gerrit_http_password": gerrit_http_password,
            "gerrit_base_url": gerrit_base_url,
            "gerrit_webhook_token": gerrit_webhook_token,
            "gerrit_ca_bundle": gerrit_ca_bundle,
            "gerrit_state_path": gerrit_state_path,
            "gerrit_checker_uuid": gerrit_checker_uuid,
            "gerrit_ssh_host": gerrit_ssh_host,
            "gerrit_ssh_port": gerrit_ssh_port,
            "gerrit_ssh_user": gerrit_ssh_user,
            "gerrit_ssh_known_hosts": gerrit_ssh_known_hosts,
            "gerrit_ssh_identity": gerrit_ssh_identity,
        }
        for key, value in aliases.items():
            target = _SETTING_ALIASES.get(key)
            if target is None:
                raise TypeError(
                    f"Settings() got an unexpected keyword argument {key!r}"
                )
            values[target] = value
        for name, value in values.items():
            object.__setattr__(self, name, value)

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        validate_config: bool = True,
        require_all: bool | None = None,
    ) -> Settings:
        """Read settings from ``environ`` (default: ``os.environ``).

        ``validate_config`` validates the providers this deployment enables,
        not every known provider.  ``require_all`` is retained as an alias for
        existing callers; when supplied it overrides ``validate_config``.
        """

        if require_all is not None:
            validate_config = require_all
        env = os.environ if environ is None else environ
        for forbidden in FORBIDDEN_APP_PRIVATE_KEY_ENV:
            if _lookup(env, (forbidden,)) is not None:
                raise ConfigurationError(
                    "GitHub App private keys are not accepted by the control "
                    "plane; use the signer service"
                )
        check_name = _lookup(env, CHECK_NAME_ENV)
        settings = cls(
            github_webhook_secret=_lookup(env, GITHUB_WEBHOOK_SECRET_ENV),
            gitlab_webhook_token=_lookup(env, GITLAB_WEBHOOK_TOKEN_ENV),
            expected_repo=_lookup(env, EXPECTED_REPO_ENV),
            expected_project=_lookup(env, EXPECTED_PROJECT_ENV),
            providers=_lookup(env, PROVIDERS_ENV),
            check_name=(
                check_name.strip() if check_name is not None else CHECK_NAME
            ),
            publish_enabled=_optional_bool(
                _lookup(env, PUBLISH_ENABLED_ENV), "publish_enabled"
            ),
            github_app_id=_optional_int(
                _lookup(env, GITHUB_APP_ID_ENV), "GitHub App id"
            ),
            signer_url=_lookup(env, SIGNER_URL_ENV),
            signer_token=_lookup(env, SIGNER_TOKEN_ENV),
            github_installation_id=_optional_int(
                _lookup(env, GITHUB_INSTALLATION_ID_ENV),
                "GitHub installation id",
            ),
            gitlab_api_token=_lookup(env, GITLAB_API_TOKEN_ENV),
            gitlab_api_base=_lookup(env, GITLAB_API_BASE_ENV),
            gitlab_target_url=_lookup(env, GITLAB_TARGET_URL_ENV),
            gerrit_username=_lookup(env, GERRIT_USERNAME_ENV),
            gerrit_http_password=_lookup(env, GERRIT_HTTP_PASSWORD_ENV),
            gerrit_base_url=_lookup(env, GERRIT_BASE_URL_ENV),
            gerrit_webhook_token=_lookup(env, GERRIT_WEBHOOK_TOKEN_ENV),
            gerrit_ca_bundle=_lookup(env, GERRIT_CA_BUNDLE_ENV),
            gerrit_state_path=_lookup(env, GERRIT_STATE_PATH_ENV),
            gerrit_checker_uuid=_lookup(env, GERRIT_CHECKER_UUID_ENV),
            gerrit_ssh_host=_lookup(env, GERRIT_SSH_HOST_ENV),
            gerrit_ssh_port=_optional_int(
                _lookup(env, GERRIT_SSH_PORT_ENV), "Gerrit SSH port"
            ),
            gerrit_ssh_user=_lookup(env, GERRIT_SSH_USER_ENV),
            gerrit_ssh_known_hosts=_lookup(env, GERRIT_SSH_KNOWN_HOSTS_ENV),
            gerrit_ssh_identity=_lookup(env, GERRIT_SSH_IDENTITY_ENV),
        )
        if validate_config:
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

    def enabled_providers(self) -> tuple[str, ...]:
        """Return the providers this deployment serves.

        An explicit ``providers`` selection wins.  Otherwise GitHub and GitLab
        are inferred from their inbound webhook credentials.  Gerrit must be
        selected explicitly because it has no inbound secret to infer from.
        """

        if self.providers is not None:
            return self.providers
        enabled: list[str] = []
        if (
            isinstance(self.github_webhook_secret, str)
            and self.github_webhook_secret.strip()
        ):
            enabled.append("github")
        if (
            isinstance(self.gitlab_webhook_token, str)
            and self.gitlab_webhook_token.strip()
        ):
            enabled.append("gitlab")
        return tuple(enabled)

    @property
    def gitlab_token(self) -> str | None:
        return self.gitlab_api_token

    @property
    def gitlab_outbound_token(self) -> str | None:
        return self.gitlab_api_token

    @property
    def gerrit_http_username(self) -> str | None:
        return self.gerrit_username

    @property
    def gerrit_password(self) -> str | None:
        return self.gerrit_http_password

    @property
    def gitlab_private_token(self) -> str | None:
        return self.gitlab_api_token

    def signer_publish_config(self) -> tuple[int, int, str, str]:
        """Return the App id, installation id, signer URL, and service token."""

        app_id = _optional_int(self.github_app_id, "GitHub App id")
        if app_id is None:
            raise ConfigurationError("GitHub App id is required")
        installation_id = _optional_int(
            self.github_installation_id, "GitHub installation id"
        )
        if installation_id is None:
            raise ConfigurationError("GitHub installation id is required")
        if not isinstance(self.signer_url, str) or not self.signer_url.strip():
            raise ConfigurationError("signer URL is required")
        parts = urllib.parse.urlsplit(self.signer_url.strip())
        if (
            not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
        ):
            raise ConfigurationError("signer URL is invalid")
        if parts.scheme != "https" and not (
            parts.scheme == "http"
            and parts.hostname in {"127.0.0.1", "::1", "localhost"}
        ):
            raise ConfigurationError("signer URL must use HTTPS")
        if (
            not isinstance(self.signer_token, str)
            or len(self.signer_token.strip()) < 16
        ):
            raise ConfigurationError(
                "signer service token must be at least 16 characters"
            )
        return (
            app_id,
            installation_id,
            self.signer_url.strip(),
            self.signer_token.strip(),
        )

    def github_publish_config(self) -> tuple[int, int, str, str]:
        return self.signer_publish_config()

    def gitlab_publish_token(self) -> str:
        return _required_secret(
            self.gitlab_api_token, "GitLab API token"
        )

    def gerrit_publish_credentials(self) -> tuple[str, str, str]:
        username = _required_binding(
            self.gerrit_username, "Gerrit username"
        )
        password = _required_secret(
            self.gerrit_http_password, "Gerrit HTTP password"
        )
        base_url = _required_binding(
            self.gerrit_base_url, "Gerrit base URL"
        )
        return username, password, base_url

    def validate_publishing(self) -> None:
        """Validate outbound credentials only when publishing is enabled."""

        if not self.publish_enabled:
            return
        configured = False
        if (
            self.github_app_id is not None
            or self.signer_url is not None
            or self.github_installation_id is not None
        ):
            configured = True
            self.signer_publish_config()
        if self.gitlab_api_token is not None:
            configured = True
            self.gitlab_publish_token()
        if (
            self.gerrit_username is not None
            or self.gerrit_http_password is not None
            or self.gerrit_base_url is not None
        ):
            configured = True
            self.gerrit_publish_credentials()
        if not configured:
            raise ConfigurationError(
                "publishing is enabled but no outbound credentials are "
                "configured"
            )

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
            return GitLabHostAdapter(
                token,
                expected_project=project,
                target_url_prefix=self.gitlab_target_url,
            )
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
        """Fail closed unless every enabled provider is fully configured."""

        providers = self.enabled_providers()
        if not providers:
            raise ConfigurationError(
                "no webhook provider is configured; set "
                "CHANGE_HARNESS_PROVIDERS to github, gitlab, or gerrit (or a "
                "comma-separated subset) and configure that provider's "
                "inbound credential"
            )
        for provider in providers:
            getattr(self, f"{provider}_adapter")()
        self.validate_publishing()

    def validate_all(self) -> None:
        """Fail closed unless every known provider is configured."""

        self.github_adapter()
        self.gitlab_adapter()
        self.gerrit_adapter()
        self.validate_publishing()


ControlPlaneSettings = Settings

__all__ = [
    "CHECK_NAME_ENV",
    "ConfigurationError",
    "ControlPlaneSettings",
    "EXPECTED_PROJECT_ENV",
    "EXPECTED_REPO_ENV",
    "GERRIT_BASE_URL_ENV",
    "GERRIT_CA_BUNDLE_ENV",
    "GERRIT_CHECKER_UUID_ENV",
    "GERRIT_HTTP_PASSWORD_ENV",
    "GERRIT_SSH_HOST_ENV",
    "GERRIT_SSH_IDENTITY_ENV",
    "GERRIT_SSH_KNOWN_HOSTS_ENV",
    "GERRIT_SSH_PORT_ENV",
    "GERRIT_SSH_USER_ENV",
    "GERRIT_STATE_PATH_ENV",
    "GERRIT_USERNAME_ENV",
    "GERRIT_WEBHOOK_TOKEN_ENV",
    "FORBIDDEN_APP_PRIVATE_KEY_ENV",
    "GITHUB_APP_ID_ENV",
    "GITHUB_INSTALLATION_ID_ENV",
    "GITHUB_WEBHOOK_SECRET_ENV",
    "GITLAB_API_BASE_ENV",
    "GITLAB_API_TOKEN_ENV",
    "GITLAB_TARGET_URL_ENV",
    "GITLAB_WEBHOOK_TOKEN_ENV",
    "PROVIDERS_ENV",
    "PROVIDER_NAMES",
    "PUBLISH_ENABLED_ENV",
    "REMOTE_UI_AUDIT_LOG_ENV",
    "REMOTE_UI_ENV",
    "REMOTE_UI_TRUSTED_ORIGINS_ENV",
    "SIGNER_TOKEN_ENV",
    "SIGNER_URL_ENV",
    "STORE_ENV",
    "Settings",
    "SettingsError",
    "remote_ui_enabled",
]
