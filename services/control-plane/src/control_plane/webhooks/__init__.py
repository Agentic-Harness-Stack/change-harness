"""Pure webhook dispatch for the single-tenant control plane.

``dispatch_webhook`` verifies the provider webhook credential, parses the raw
body into a :class:`~change_harness.host_contract.HostEvent`, and builds the
host-specific status request for a supplied
:class:`~change_harness.host_contract.Decision` (default: ``unknown``).  It is a
pure function: no network, no logging, no check/status/label creation, and no
state.  Results are plain JSON-serializable dictionaries.

Failures are structured and contain only a stable error code plus a fixed
message.  Secrets, headers, and raw request bodies are never echoed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from change_harness.host_contract import (
    CHECK_NAME,
    PROVIDERS,
    Decision,
    HostEvent,
)
from change_harness.hosts.gerrit import GerritWebhookError
from change_harness.hosts.github import GitHubWebhookError
from change_harness.hosts.gitlab import GitLabIgnoredEvent, GitLabWebhookError
from change_harness.hosts.webhook import (
    GERRIT_GATEWAY_TOKEN_HEADER,
    WebhookVerificationError,
    header_value,
    verify_gateway_token,
)

from ..settings import ConfigurationError, Settings

_DEFAULT_RISK = "C0"
_SETTINGS_ALIASES = {
    "github_secret": "github_webhook_secret",
    "github_webhook_token": "github_webhook_secret",
    "gitlab_token": "gitlab_webhook_token",
    "repo": "expected_repo",
    "project": "expected_project",
    "github_repo": "expected_repo",
    "gitlab_project": "expected_project",
}


def _provider_name(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    name = value.strip().casefold()
    return name if name in PROVIDERS else None


def _provider_label(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip()[:64] or None


def _coerce_settings(value: object) -> Settings:
    if isinstance(value, Settings):
        return value
    if isinstance(value, Mapping):
        try:
            data = {
                _SETTINGS_ALIASES.get(str(key), str(key)): item
                for key, item in value.items()
            }
            return Settings(**data)
        except TypeError:
            raise ConfigurationError("settings are invalid") from None
    raise ConfigurationError("settings must be a Settings instance")


def _event_payload(event: HostEvent) -> dict[str, Any]:
    return {
        "provider": event.provider,
        "repo": event.repo,
        "change_id": event.change_id,
        "base_sha": event.base_sha,
        "head_sha": event.head_sha,
        "actor": event.actor,
        "labels": list(event.labels),
        "raw_digest": event.raw_digest,
    }


def _decision_payload(decision: Decision) -> dict[str, Any]:
    return {
        "verdict": decision.verdict,
        "risk": decision.risk,
        "reasons": list(decision.reasons),
        "evidence_digests": list(decision.evidence_digests),
        "check_name": decision.check_name,
    }


def _decision_for(
    value: object, settings: Settings
) -> Decision:
    if value is None:
        settings.validate_check_name()
        return Decision(
            verdict="unknown",
            risk=_DEFAULT_RISK,
            check_name=settings.check_name,
        )
    if isinstance(value, Decision):
        if value.check_name == CHECK_NAME and settings.check_name != CHECK_NAME:
            settings.validate_check_name()
            return replace(value, check_name=settings.check_name)
        return value
    if isinstance(value, Mapping):
        try:
            data = dict(value)
            if "check_name" not in data:
                data["check_name"] = settings.check_name
            return Decision(**data)
        except (TypeError, ValueError):
            raise ValueError("decision is invalid") from None
    raise ValueError("decision must be a Decision or a mapping")


def _failure(
    provider: object, code: str, message: str
) -> dict[str, Any]:
    return {
        "ok": False,
        "provider": _provider_label(provider),
        "error": {"code": code, "message": message},
    }


def _success(
    event: HostEvent, decision: Decision, status: dict[str, Any]
) -> dict[str, Any]:
    return {
        "ok": True,
        "provider": event.provider,
        "event": _event_payload(event),
        "decision": _decision_payload(decision),
        "status": status,
        "payload": status,
    }


def _body_bytes(value: object) -> bytes | None:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value)
    return None


def _headers_mapping(value: object) -> Mapping[str, str] | None:
    if isinstance(value, Mapping):
        return value
    return None


def dispatch_webhook(
    provider: str,
    headers: Mapping[str, str],
    body: bytes,
    settings: Settings,
    decision: Decision | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify, parse, and build one host status request without side effects.

    ``decision`` defaults to a fail-closed ``unknown`` verdict with risk ``C0``.
    Unknown providers and invalid config, credentials, payloads, or decisions
    return ``{"ok": False, "error": {"code": ..., "message": ...}}``.
    """

    name = _provider_name(provider)
    if name is None:
        return _failure(
            provider,
            "unsupported_provider",
            "provider must be one of github, gitlab, gerrit",
        )

    header_map: Mapping[str, str] | None
    if headers is None and name == "gerrit":
        header_map = {}
    else:
        header_map = _headers_mapping(headers)
    if header_map is None:
        return _failure(
            name, "invalid_request", "webhook headers must be a mapping"
        )
    raw_body: object
    if name == "gerrit" and isinstance(body, (str, Mapping)):
        raw_body = body
    else:
        raw_body = _body_bytes(body)
    if raw_body is None:
        return _failure(
            name, "invalid_request", "webhook body must be raw bytes"
        )

    try:
        config = _coerce_settings(settings)
        chosen = _decision_for(decision, config)
    except ConfigurationError as exc:
        return _failure(name, "configuration_error", str(exc))
    except (TypeError, ValueError):
        return _failure(name, "invalid_decision", "decision is invalid")

    try:
        if name == "github":
            adapter = config.github_adapter()
            event = adapter.parse_event(header_map, raw_body)
            status = adapter.build_check_run(event, chosen)
        elif name == "gitlab":
            adapter = config.gitlab_adapter()
            try:
                event = adapter.parse_event(header_map, raw_body)
            except GitLabIgnoredEvent as exc:
                return {
                    "ok": True,
                    "provider": "gitlab",
                    "ignored": True,
                    "reason": str(exc),
                }
            status = adapter.build_commit_status(event, chosen)
        else:
            selected = config.gerrit_adapter()
            if config.gerrit_webhook_token is not None:
                supplied = header_value(
                    header_map, GERRIT_GATEWAY_TOKEN_HEADER
                )
                if supplied is None:
                    raise WebhookVerificationError(
                        "Gerrit gateway token is missing"
                    )
                verify_gateway_token(
                    config.gerrit_webhook_token, supplied
                )
            event = selected.parse_event(header_map, raw_body)
            status = selected.build_verified_label(event, chosen)
    except ConfigurationError as exc:
        return _failure(name, "configuration_error", str(exc))
    except WebhookVerificationError:
        code = (
            "invalid_signature"
            if name == "github"
            else "invalid_token"
            if name == "gitlab"
            else "verification_failed"
        )
        return _failure(
            name,
            code,
            "webhook authenticity verification failed",
        )
    except (GitHubWebhookError, GitLabWebhookError, GerritWebhookError):
        return _failure(
            name,
            "invalid_event",
            f"{name} webhook event is invalid or unsupported",
        )
    except Exception:
        return _failure(
            name,
            "internal_error",
            "webhook dispatch failed",
        )

    return _success(event, chosen, status)


__all__ = ["dispatch_webhook"]
