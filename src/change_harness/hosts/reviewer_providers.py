"""Minimal reviewer provider and runner contract for GitHub Actions deployment.

The contract separates provider identity from runner placement. Local agent
frameworks stay local; cloud and HTTP providers default to the GitHub Actions
runner. Secret names in this module are the stable GitHub environment secret
names; runtime environment variables are assigned by the workflow contract.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, NoReturn

RUNNER_LOCATION_LOCAL = "local"
RUNNER_LOCATION_GITHUB_ACTIONS = "github-actions"
RUNNER_LOCATIONS: tuple[str, ...] = (
    RUNNER_LOCATION_LOCAL,
    RUNNER_LOCATION_GITHUB_ACTIONS,
)

PROVIDER_LOCAL_AGENT = "local-agent"
PROVIDER_LOCAL_AGENT_KILO_CLI = "local-agent-kilo-cli"
PROVIDER_LOCAL_AGENT_OPENCLAW = "local-agent-openclaw"
PROVIDER_LOCAL_AGENT_HERMES = "local-agent-hermes"
PROVIDER_KILO_CLOUD = "kilo-cloud"
PROVIDER_WORKBUDDY_CODE_CLI = "workbuddy-code-cli"
PROVIDER_WORKBUDDY_MANAGED_AGENT = "workbuddy-managed-agent"
PROVIDER_VENDOR_MANAGED_AGENT = "vendor-managed-agent"
PROVIDER_RAW_MODEL_API = "raw-model-api"
PROVIDER_COZE = "coze"
PROVIDER_CUSTOM = "custom"

PROVIDER_ALIASES: Mapping[str, str] = {
    "vendor-managed-kilo-cloud": PROVIDER_KILO_CLOUD,
    "vendor-managed-workbuddy": PROVIDER_WORKBUDDY_MANAGED_AGENT,
    "workbuddy": PROVIDER_WORKBUDDY_MANAGED_AGENT,
    "workbuddy-managed": PROVIDER_WORKBUDDY_MANAGED_AGENT,
    "workbuddy-personal": PROVIDER_WORKBUDDY_CODE_CLI,
    "codebuddy-code-cli": PROVIDER_WORKBUDDY_CODE_CLI,
    "codebuddy-cli": PROVIDER_WORKBUDDY_CODE_CLI,
    "coze-agent": PROVIDER_COZE,
    "coze-bot": PROVIDER_COZE,
}

KILO_API_KEY_SECRET = "CHANGE_HARNESS_KILO_API_KEY"
WORKBUDDY_API_KEY_SECRET = "CHANGE_HARNESS_WORKBUDDY_API_KEY"
COZE_API_KEY_SECRET = "CHANGE_HARNESS_COZE_API_KEY"
REVIEWER_PRIVATE_KEY_SECRET_PREFIX = "CHANGE_HARNESS_REVIEWER_"
REVIEWER_PRIVATE_KEY_SECRET_SUFFIX = "_PRIVATE_KEY"
KILO_API_KEY_RUNTIME_ENV = "KILO_API_KEY"
WORKBUDDY_API_KEY_RUNTIME_ENV = "CODEBUDDY_API_KEY"
COZE_API_KEY_RUNTIME_ENV = "COZE_API_TOKEN"
DEFAULT_COZE_BASE_URL = "https://api.coze.cn"
WORKBUDDY_CODE_CLI_ENVIRONMENT_VARIABLE = "CODEBUDDY_INTERNET_ENVIRONMENT"
WORKBUDDY_CODE_CLI_ENVIRONMENT_VALUE = "internal"

PROVIDER_RUNTIME_ENV_NAMES: Mapping[str, str] = {
    KILO_API_KEY_SECRET: KILO_API_KEY_RUNTIME_ENV,
    WORKBUDDY_API_KEY_SECRET: WORKBUDDY_API_KEY_RUNTIME_ENV,
    COZE_API_KEY_SECRET: COZE_API_KEY_RUNTIME_ENV,
}
WORKBUDDY_CODE_CLI_VARIABLES: tuple[tuple[str, str], ...] = (
    (
        WORKBUDDY_CODE_CLI_ENVIRONMENT_VARIABLE,
        WORKBUDDY_CODE_CLI_ENVIRONMENT_VALUE,
    ),
)

PROVIDER_CONFIG_FIELDS: tuple[str, ...] = (
    "enterprise_id",
    "agent_id",
    "session_id",
    "workspace_id",
    "internet_environment",
    "bot_id",
    "base_url",
    "user_id",
)
MANAGED_AGENT_FIELDS: tuple[str, ...] = (
    "enterprise_id",
    "agent_id",
    "session_id",
    "workspace_id",
)
MANAGED_AGENT_REQUIRED_FIELDS: tuple[str, ...] = (
    "enterprise_id",
    "agent_id",
    "session_id",
)
WORKBUDDY_CODE_CLI_FIELDS: tuple[str, ...] = ("internet_environment",)
COZE_REQUIRED_FIELDS: tuple[str, ...] = ("bot_id",)
COZE_OPTIONAL_FIELDS: tuple[str, ...] = ("base_url", "user_id")
PROVIDER_SECRET_NAMES: tuple[str, ...] = (
    KILO_API_KEY_SECRET,
    WORKBUDDY_API_KEY_SECRET,
    COZE_API_KEY_SECRET,
)
WORKBUDDY_CODE_CLI_PROVIDER_ID = PROVIDER_WORKBUDDY_CODE_CLI

_SEAT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
_REVIEWER_SECRET_RE = re.compile(
    r"CHANGE_HARNESS_REVIEWER_[A-Z0-9][A-Z0-9_]*_PRIVATE_KEY\Z"
)
_FIELD_VALUE_RE = re.compile(r"[^\r\n\0]{1,512}\Z")


class ReviewerProviderError(ValueError):
    """The reviewer provider configuration is invalid or unsafe."""


def _fail(message: str) -> NoReturn:
    raise ReviewerProviderError(message)


@dataclass(frozen=True)
class ReviewerProviderPreset:
    id: str
    label: str
    adapter_kind: str
    execution: str
    signing: str
    default_runner_location: str
    allowed_runner_locations: tuple[str, ...]
    agent_template: str
    vendor: str
    model_family: str
    framework: str
    context_template: str = "{seat}"
    api_key_secret_name: str | None = None
    api_key_runtime_env: str | None = None
    required_fields: tuple[str, ...] = ()
    optional_fields: tuple[str, ...] = ()
    region_variables: tuple[tuple[str, str], ...] = ()
    personal: bool = False

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "adapter_kind": self.adapter_kind,
            "execution": self.execution,
            "signing": self.signing,
            "default_runner_location": self.default_runner_location,
            "allowed_runner_locations": list(self.allowed_runner_locations),
            "api_key_secret": self.api_key_secret_name,
            "runtime_env": self.api_key_runtime_env,
            "required_fields": list(self.required_fields),
            "optional_fields": list(self.optional_fields),
            "region_variables": dict(self.region_variables),
            "personal": self.personal,
        }


_PRESETS: dict[str, ReviewerProviderPreset] = {
    PROVIDER_LOCAL_AGENT: ReviewerProviderPreset(
        id=PROVIDER_LOCAL_AGENT,
        label="Local / self-hosted agent framework",
        adapter_kind="local-agent",
        execution="command",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_LOCAL,
        allowed_runner_locations=(RUNNER_LOCATION_LOCAL,),
        agent_template="local-agent-{role}",
        vendor="local-agent",
        model_family="agent-managed",
        framework="local-agent",
    ),
    PROVIDER_LOCAL_AGENT_KILO_CLI: ReviewerProviderPreset(
        id=PROVIDER_LOCAL_AGENT_KILO_CLI,
        label="Kilo CLI (local agent framework)",
        adapter_kind="local-agent",
        execution="command",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_LOCAL,
        allowed_runner_locations=(RUNNER_LOCATION_LOCAL,),
        agent_template="kilo-cli-{role}",
        vendor="kilo",
        model_family="agent-managed",
        framework="kilo-cli",
    ),
    PROVIDER_LOCAL_AGENT_OPENCLAW: ReviewerProviderPreset(
        id=PROVIDER_LOCAL_AGENT_OPENCLAW,
        label="OpenClaw (local agent framework)",
        adapter_kind="local-agent",
        execution="command",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_LOCAL,
        allowed_runner_locations=(RUNNER_LOCATION_LOCAL,),
        agent_template="openclaw-{role}",
        vendor="openclaw",
        model_family="agent-managed",
        framework="openclaw",
    ),
    PROVIDER_LOCAL_AGENT_HERMES: ReviewerProviderPreset(
        id=PROVIDER_LOCAL_AGENT_HERMES,
        label="Hermes (local agent framework)",
        adapter_kind="local-agent",
        execution="command",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_LOCAL,
        allowed_runner_locations=(RUNNER_LOCATION_LOCAL,),
        agent_template="hermes-{role}",
        vendor="hermes",
        model_family="agent-managed",
        framework="hermes",
    ),
    PROVIDER_KILO_CLOUD: ReviewerProviderPreset(
        id=PROVIDER_KILO_CLOUD,
        label="Kilo Cloud",
        adapter_kind="cloud-http",
        execution="http-json",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_GITHUB_ACTIONS,
        allowed_runner_locations=(
            RUNNER_LOCATION_GITHUB_ACTIONS,
            RUNNER_LOCATION_LOCAL,
        ),
        agent_template="kilo-cloud-{role}",
        vendor="kilo",
        model_family="kilo-cloud",
        framework="kilo-cloud",
        api_key_secret_name=KILO_API_KEY_SECRET,
        api_key_runtime_env=KILO_API_KEY_RUNTIME_ENV,
    ),
    PROVIDER_WORKBUDDY_CODE_CLI: ReviewerProviderPreset(
        id=PROVIDER_WORKBUDDY_CODE_CLI,
        label="WorkBuddy personal Code CLI",
        adapter_kind="cloud-cli",
        execution="command",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_GITHUB_ACTIONS,
        allowed_runner_locations=(
            RUNNER_LOCATION_GITHUB_ACTIONS,
            RUNNER_LOCATION_LOCAL,
        ),
        agent_template="workbuddy-code-{role}",
        vendor="workbuddy",
        model_family="workbuddy-personal",
        framework="workbuddy-code-cli",
        optional_fields=WORKBUDDY_CODE_CLI_FIELDS,
        region_variables=WORKBUDDY_CODE_CLI_VARIABLES,
        api_key_secret_name=WORKBUDDY_API_KEY_SECRET,
        api_key_runtime_env=WORKBUDDY_API_KEY_RUNTIME_ENV,
        personal=True,
    ),
    PROVIDER_COZE: ReviewerProviderPreset(
        id=PROVIDER_COZE,
        label="Coze Agent API",
        adapter_kind="managed-agent",
        execution="http-json",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_GITHUB_ACTIONS,
        allowed_runner_locations=(
            RUNNER_LOCATION_GITHUB_ACTIONS,
            RUNNER_LOCATION_LOCAL,
        ),
        agent_template="coze-agent-{role}",
        vendor="bytedance",
        model_family="coze",
        framework="coze-agent",
        required_fields=COZE_REQUIRED_FIELDS,
        optional_fields=COZE_OPTIONAL_FIELDS,
        api_key_secret_name=COZE_API_KEY_SECRET,
        api_key_runtime_env=COZE_API_KEY_RUNTIME_ENV,
        personal=True,
    ),
    PROVIDER_WORKBUDDY_MANAGED_AGENT: ReviewerProviderPreset(
        id=PROVIDER_WORKBUDDY_MANAGED_AGENT,
        label="WorkBuddy Managed Agent (optional)",
        adapter_kind="managed-agent",
        execution="http-json",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_GITHUB_ACTIONS,
        allowed_runner_locations=(
            RUNNER_LOCATION_GITHUB_ACTIONS,
            RUNNER_LOCATION_LOCAL,
        ),
        agent_template="workbuddy-managed-{role}",
        vendor="workbuddy",
        model_family="workbuddy-managed",
        framework="workbuddy-managed-agents",
        required_fields=MANAGED_AGENT_REQUIRED_FIELDS,
        optional_fields=("workspace_id",),
    ),
    PROVIDER_VENDOR_MANAGED_AGENT: ReviewerProviderPreset(
        id=PROVIDER_VENDOR_MANAGED_AGENT,
        label="Vendor-managed agent API",
        adapter_kind="managed-agent",
        execution="http-json",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_GITHUB_ACTIONS,
        allowed_runner_locations=(
            RUNNER_LOCATION_GITHUB_ACTIONS,
            RUNNER_LOCATION_LOCAL,
        ),
        agent_template="vendor-agent-{role}",
        vendor="vendor-managed",
        model_family="vendor-managed",
        framework="vendor-managed-agent",
    ),
    PROVIDER_RAW_MODEL_API: ReviewerProviderPreset(
        id=PROVIDER_RAW_MODEL_API,
        label="Raw-model API (optional, lower assurance)",
        adapter_kind="raw-model",
        execution="http-json",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_GITHUB_ACTIONS,
        allowed_runner_locations=(
            RUNNER_LOCATION_GITHUB_ACTIONS,
            RUNNER_LOCATION_LOCAL,
        ),
        agent_template="raw-model-{role}",
        vendor="raw-model",
        model_family="raw-model",
        framework="raw-model-api",
    ),
    PROVIDER_CUSTOM: ReviewerProviderPreset(
        id=PROVIDER_CUSTOM,
        label="Custom adapter",
        adapter_kind="custom",
        execution="http-json",
        signing="runtime",
        default_runner_location=RUNNER_LOCATION_LOCAL,
        allowed_runner_locations=RUNNER_LOCATIONS,
        agent_template="custom-flow-{role}",
        vendor="custom",
        model_family="custom",
        framework="custom",
    ),
}
_PRESETS_BY_KEY = dict(_PRESETS)
_PRESETS_BY_KEY.update(
    {alias: _PRESETS[canonical] for alias, canonical in PROVIDER_ALIASES.items()}
)


@dataclass(frozen=True)
class SeatProviderConfig:
    provider: str | None
    runner_location: str | None
    preset: ReviewerProviderPreset | None
    fields: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ReviewerDeploymentRequirements:
    github_actions_seats: tuple[str, ...]
    reviewer_secret_names: tuple[str, ...]
    provider_secret_names: tuple[str, ...]
    variables: tuple[tuple[str, str], ...]


def provider_presets() -> tuple[ReviewerProviderPreset, ...]:
    return tuple(_PRESETS.values())


def public_provider_presets() -> tuple[dict[str, Any], ...]:
    return tuple(preset.public_dict() for preset in _PRESETS.values())


def normalize_provider_id(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail("provider must be a non-empty string")
    key = value.strip().lower()
    preset = _PRESETS_BY_KEY.get(key)
    if preset is None:
        _fail(f"unsupported reviewer provider {key!r}")
    return preset.id


def get_provider(value: object) -> ReviewerProviderPreset:
    canonical = normalize_provider_id(value)
    return _PRESETS[canonical]


def reviewer_private_key_secret_name(seat: object) -> str:
    if not isinstance(seat, str) or _SEAT_RE.fullmatch(seat) is None:
        _fail("seat name is invalid for a reviewer key secret")
    normalized = re.sub(r"[^A-Za-z0-9]", "_", seat).upper()
    return (
        f"{REVIEWER_PRIVATE_KEY_SECRET_PREFIX}"
        f"{normalized}{REVIEWER_PRIVATE_KEY_SECRET_SUFFIX}"
    )


def is_reviewer_private_key_secret_name(name: object) -> bool:
    return isinstance(name, str) and _REVIEWER_SECRET_RE.fullmatch(name) is not None


def _text_field(value: object, label: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        _fail(f"{label} must be a non-empty string")
    text = str(value).strip()
    if not text or _FIELD_VALUE_RE.fullmatch(text) is None:
        _fail(f"{label} must be a non-empty single-line string")
    if "REPLACE_WITH" in text.upper():
        _fail(f"{label} still contains a placeholder")
    return text


def _provider_fields(
    raw: Mapping[str, Any],
    label: str,
    preset: ReviewerProviderPreset,
) -> dict[str, str]:
    collected: dict[str, str] = {}
    nested = raw.get("provider_config")
    if nested is not None:
        if not isinstance(nested, Mapping):
            _fail(f"{label}.provider_config must be an object")
        for raw_key, raw_value in nested.items():
            key = str(raw_key)
            if key not in PROVIDER_CONFIG_FIELDS:
                _fail(f"{label}.provider_config.{key} is not a supported provider field")
            if raw_value is None:
                continue
            collected[key] = _text_field(raw_value, f"{label}.provider_config.{key}")
    for key in PROVIDER_CONFIG_FIELDS:
        if key not in raw:
            continue
        raw_value = raw.get(key)
        if raw_value is None or (
            isinstance(raw_value, str) and not raw_value.strip()
        ):
            continue
        value = _text_field(raw_value, f"{label}.{key}")
        if key in collected and collected[key] != value:
            _fail(f"{label}.{key} conflicts with provider_config.{key}")
        collected[key] = value
    allowed = set(preset.required_fields) | set(preset.optional_fields)
    for key, value in collected.items():
        if key in MANAGED_AGENT_FIELDS and preset.id != PROVIDER_WORKBUDDY_MANAGED_AGENT:
            _fail(
                f"{label}.{key} is only supported for provider "
                f"{PROVIDER_WORKBUDDY_MANAGED_AGENT}"
            )
        if key == "internet_environment" and preset.id != PROVIDER_WORKBUDDY_CODE_CLI:
            _fail(
                f"{label}.{key} is only supported for provider "
                f"{PROVIDER_WORKBUDDY_CODE_CLI}"
            )
        if key not in allowed:
            _fail(f"{label}.{key} is not supported for provider {preset.id}")
        if key == "internet_environment":
            normalized = value.strip().lower()
            if normalized != WORKBUDDY_CODE_CLI_ENVIRONMENT_VALUE:
                _fail(
                    f"{label}.internet_environment must be "
                    f"{WORKBUDDY_CODE_CLI_ENVIRONMENT_VALUE!r}"
                )
            collected[key] = normalized
    missing = [
        key
        for key in preset.required_fields
        if not collected.get(key)
    ]
    if missing:
        _fail(
            f"{label}.provider {preset.id} requires provider fields: "
            + ", ".join(missing)
        )
    return collected


def normalize_seat_provider_config(
    raw: Mapping[str, Any],
    *,
    label: str = "seat",
) -> SeatProviderConfig | None:
    if not isinstance(raw, Mapping):
        _fail(f"{label} must be an object")
    has_provider = "provider" in raw and raw.get("provider") is not None
    has_runner = "runner_location" in raw and raw.get("runner_location") is not None
    has_config = "provider_config" in raw and raw.get("provider_config") is not None
    has_fields = any(
        key in raw
        and raw.get(key) is not None
        and not (isinstance(raw.get(key), str) and not str(raw.get(key)).strip())
        for key in PROVIDER_CONFIG_FIELDS
    )
    if not (has_provider or has_runner or has_config or has_fields):
        return None
    provider_id: str | None = None
    preset: ReviewerProviderPreset | None = None
    if has_provider:
        provider_id = normalize_provider_id(raw.get("provider"))
        preset = _PRESETS[provider_id]
    elif has_config or has_fields:
        _fail(f"{label}.provider is required when provider fields are configured")
    raw_runner = raw.get("runner_location")
    if raw_runner is None:
        if preset is not None:
            runner_location = preset.default_runner_location
        else:
            runner_location = None
    else:
        if not isinstance(raw_runner, str) or not raw_runner.strip():
            _fail(f"{label}.runner_location must be local or github-actions")
        runner_location = raw_runner.strip().lower()
        if runner_location not in RUNNER_LOCATIONS:
            _fail(f"{label}.runner_location must be local or github-actions")
    if preset is not None and runner_location is not None:
        if runner_location not in preset.allowed_runner_locations:
            if preset.adapter_kind == "local-agent":
                _fail(
                    f"{label}.provider {preset.id} remains local; "
                    "runner_location must be local"
                )
            _fail(
                f"{label}.provider {preset.id} does not support "
                f"runner_location={runner_location}"
            )
    fields: dict[str, str] = {}
    if preset is not None:
        fields = _provider_fields(raw, label, preset)
    elif has_config or has_fields:
        _fail(f"{label}.provider is required when provider fields are configured")
    return SeatProviderConfig(
        provider=provider_id,
        runner_location=runner_location,
        preset=preset,
        fields=fields,
    )


def _role_token(seat: str) -> str:
    token = re.sub(r"_reviewer$", "", seat)
    token = re.sub(r"[^A-Za-z0-9_-]", "", token)
    return token or "reviewer"


def provider_plan_defaults(
    config: SeatProviderConfig,
    *,
    seat: str,
) -> dict[str, str]:
    preset = config.preset
    if preset is None:
        return {}
    role = _role_token(seat)
    agent = preset.agent_template.replace("{role}", role).replace("{seat}", seat)
    return {
        "owner": f"{role}-owner",
        "agent": agent,
        "principal": f"agent:{agent}",
        "vendor": preset.vendor,
        "model_family": preset.model_family,
        "framework": preset.framework,
        "context": preset.context_template.replace("{role}", role).replace("{seat}", seat),
        "execution": preset.execution,
        "signing": preset.signing,
    }


def normalized_provider_fields(config: SeatProviderConfig) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if config.provider is not None:
        result["provider"] = config.provider
    if config.runner_location is not None:
        result["runner_location"] = config.runner_location
    for key in PROVIDER_CONFIG_FIELDS:
        if key in config.fields:
            result[key] = config.fields[key]
    return result


def _seat_order(seat: str) -> tuple[int, str]:
    known = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")
    if seat in known:
        return (0, f"{known.index(seat):02d}")
    return (1, seat)


def analyze_reviewer_seats(
    seats: object,
) -> ReviewerDeploymentRequirements:
    if isinstance(seats, (str, bytes)) or not isinstance(seats, Sequence):
        _fail("reviewer plan seats must be a sequence")
    seen: set[str] = set()
    github_actions_seats: list[str] = []
    reviewer_secret_names: list[str] = []
    provider_secret_names: set[str] = set()
    variables: dict[str, str] = {}
    for index, raw in enumerate(seats):
        if not isinstance(raw, Mapping):
            _fail(f"seats[{index}] must be an object")
        seat = raw.get("seat")
        if not isinstance(seat, str) or _SEAT_RE.fullmatch(seat) is None:
            _fail(f"seats[{index}].seat is invalid")
        if seat in seen:
            _fail(f"reviewer plan contains duplicate seat {seat}")
        seen.add(seat)
        config = normalize_seat_provider_config(raw, label=f"seats[{index}]")
        if config is None:
            continue
        if config.runner_location != RUNNER_LOCATION_GITHUB_ACTIONS:
            continue
        secret_name = reviewer_private_key_secret_name(seat)
        if secret_name in reviewer_secret_names:
            _fail("reviewer seats map to a duplicate private-key secret name")
        github_actions_seats.append(seat)
        reviewer_secret_names.append(secret_name)
        preset = config.preset
        if preset is None:
            continue
        if preset.api_key_secret_name:
            provider_secret_names.add(preset.api_key_secret_name)
        for name, value in preset.region_variables:
            existing = variables.get(name)
            if existing is not None and existing != value:
                _fail(f"conflicting variable {name} for reviewer providers")
            variables[name] = value
    ordered_seats = sorted(github_actions_seats, key=_seat_order)
    ordered_secret_names = [
        reviewer_private_key_secret_name(seat) for seat in ordered_seats
    ]
    ordered_provider_secrets = tuple(
        name for name in PROVIDER_SECRET_NAMES if name in provider_secret_names
    )
    return ReviewerDeploymentRequirements(
        github_actions_seats=tuple(ordered_seats),
        reviewer_secret_names=tuple(ordered_secret_names),
        provider_secret_names=ordered_provider_secrets,
        variables=tuple(
            sorted(variables.items(), key=lambda item: item[0])
        ),
    )


__all__ = [
    "COZE_API_KEY_RUNTIME_ENV",
    "COZE_API_KEY_SECRET",
    "COZE_OPTIONAL_FIELDS",
    "COZE_REQUIRED_FIELDS",
    "DEFAULT_COZE_BASE_URL",
    "KILO_API_KEY_RUNTIME_ENV",
    "KILO_API_KEY_SECRET",
    "MANAGED_AGENT_FIELDS",
    "MANAGED_AGENT_REQUIRED_FIELDS",
    "PROVIDER_ALIASES",
    "PROVIDER_CONFIG_FIELDS",
    "PROVIDER_COZE",
    "PROVIDER_CUSTOM",
    "PROVIDER_KILO_CLOUD",
    "PROVIDER_LOCAL_AGENT",
    "PROVIDER_LOCAL_AGENT_HERMES",
    "PROVIDER_LOCAL_AGENT_KILO_CLI",
    "PROVIDER_LOCAL_AGENT_OPENCLAW",
    "PROVIDER_RAW_MODEL_API",
    "PROVIDER_RUNTIME_ENV_NAMES",
    "PROVIDER_SECRET_NAMES",
    "PROVIDER_VENDOR_MANAGED_AGENT",
    "PROVIDER_WORKBUDDY_CODE_CLI",
    "PROVIDER_WORKBUDDY_MANAGED_AGENT",
    "REVIEWER_PRIVATE_KEY_SECRET_PREFIX",
    "REVIEWER_PRIVATE_KEY_SECRET_SUFFIX",
    "RUNNER_LOCATIONS",
    "RUNNER_LOCATION_GITHUB_ACTIONS",
    "RUNNER_LOCATION_LOCAL",
    "ReviewerDeploymentRequirements",
    "ReviewerProviderError",
    "ReviewerProviderPreset",
    "SeatProviderConfig",
    "WORKBUDDY_API_KEY_RUNTIME_ENV",
    "WORKBUDDY_API_KEY_SECRET",
    "WORKBUDDY_CODE_CLI_ENVIRONMENT_VALUE",
    "WORKBUDDY_CODE_CLI_ENVIRONMENT_VARIABLE",
    "WORKBUDDY_CODE_CLI_FIELDS",
    "WORKBUDDY_CODE_CLI_PROVIDER_ID",
    "WORKBUDDY_CODE_CLI_VARIABLES",
    "analyze_reviewer_seats",
    "get_provider",
    "is_reviewer_private_key_secret_name",
    "normalize_provider_id",
    "normalize_seat_provider_config",
    "normalized_provider_fields",
    "provider_plan_defaults",
    "provider_presets",
    "public_provider_presets",
    "reviewer_private_key_secret_name",
]
