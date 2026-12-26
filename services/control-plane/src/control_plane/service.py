"""Single-tenant webhook-to-status service.

The service verifies a webhook through the pure dispatcher, asks the injected
gate for a decision, and publishes exactly one host status through the injected
host client.  It never merges, approves, queues, or mutates repository settings.

Failures are fail-closed: a gate failure or timeout becomes an ``unknown``
decision before publication, and a credential or publish failure returns an
``unknown``/blocking result without reporting a successful publish.  Raw bodies,
webhook secrets, private keys, and access tokens never appear in a result.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from change_harness.host_contract import CHECK_NAME, Decision, HostEvent
from change_harness.hosts import gerrit, github, gitlab

from .settings import ConfigurationError, Settings
from .signer_client import (
    CredentialError,
    InstallationTokenProvider,
    SignerClient,
)
from .webhooks import dispatch_webhook

Gate = Callable[
    [HostEvent, Decision],
    Decision | Mapping[str, Any] | None,
]

_TOKEN_METHODS = ("get_token", "installation_token", "mint", "token")


class ControlPlaneService:
    """Verify, gate, and publish one host status per webhook."""

    def __init__(
        self,
        settings: Settings,
        *,
        gate: Gate,
        host_client: object,
        github_credentials: object | None = None,
        installation_id: int | None = None,
    ) -> None:
        if not isinstance(settings, Settings):
            if not isinstance(settings, Mapping):
                raise ConfigurationError(
                    "settings must be a Settings instance"
                )
            try:
                settings = Settings(**dict(settings))
            except TypeError:
                raise ConfigurationError("settings are invalid") from None
        if not callable(gate):
            raise TypeError("gate must be callable")
        if not callable(getattr(host_client, "publish_check_run", None)) and (
            not callable(getattr(host_client, "create_commit_status", None))
            and not callable(getattr(host_client, "set_verified_label", None))
        ):
            raise TypeError("host_client must provide a status publisher")
        self._settings = settings
        self._gate = gate
        self._host_client = host_client
        self._installation_id = installation_id
        self._github_credentials = github_credentials
        self._github_token_provider: object | None = None
        self._check_runs: dict[tuple[str, str, str], int] = {}

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def installation_id(self) -> int | None:
        return self._installation_id

    def handle_webhook(
        self,
        provider: str,
        headers: Mapping[str, str],
        body: bytes,
        *,
        check_run_id: int | None = None,
    ) -> dict[str, Any]:
        """Verify, gate, and publish one webhook; no success on failure."""

        dispatched = dispatch_webhook(
            provider, headers, body, self._settings
        )
        if not dispatched.get("ok"):
            return dispatched
        if dispatched.get("ignored"):
            return dispatched
        try:
            raw_event = dispatched["event"]
            event = (
                raw_event
                if isinstance(raw_event, HostEvent)
                else HostEvent(**raw_event)
            )
            raw_default = dispatched["decision"]
            default = (
                raw_default
                if isinstance(raw_default, Decision)
                else Decision(**raw_default)
            )
        except (KeyError, TypeError, ValueError):
            return _failure(
                provider,
                "internal_error",
                "webhook dispatch result is invalid",
            )

        return self.handle_event(
            event, default, check_run_id=check_run_id
        )

    def handle_event(
        self,
        event: HostEvent,
        default_decision: Decision | Mapping[str, Any] | None = None,
        *,
        check_run_id: int | None = None,
    ) -> dict[str, Any]:
        """Gate and publish one already-normalized host event.

        This is the shared path used by authenticated polling workers and by
        webhook dispatch.  It still runs the injected gate and fails closed;
        callers that require capability preflight (Gerrit polling) must prove
        that before invoking it.
        """

        if not isinstance(event, HostEvent):
            return _failure(
                "unknown", "invalid_event", "event must be a HostEvent"
            )
        try:
            if default_decision is None:
                default = _unknown(self._settings, "no default decision")
            elif isinstance(default_decision, Decision):
                default = default_decision
            elif isinstance(default_decision, Mapping):
                data = dict(default_decision)
                data.setdefault("check_name", self._settings.check_name)
                default = Decision(**data)
            else:
                raise ValueError("decision must be a Decision or a mapping")
        except (TypeError, ValueError):
            return _failure(
                event.provider,
                "invalid_decision",
                "decision is invalid",
            )

        decision, gate_failure = self._run_gate(event, default)
        try:
            status = _status_payload(
                event,
                decision,
                target_url_prefix=self._settings.gitlab_target_url,
            )
        except Exception:
            return _failure(
                event.provider,
                "internal_error",
                "host status payload is invalid",
            )

        try:
            self._publish(event, decision, check_run_id=check_run_id)
        except CredentialError:
            return _blocked(
                event,
                decision,
                "credential_error",
                "outbound credentials are unavailable or invalid",
                target_url_prefix=self._settings.gitlab_target_url,
            )
        except Exception:
            return _blocked(
                event,
                decision,
                "publish_error",
                "host status publication failed",
                target_url_prefix=self._settings.gitlab_target_url,
            )

        result: dict[str, Any] = {
            "ok": True,
            "provider": event.provider,
            "event": _event_payload(event),
            "decision": _decision_payload(decision),
            "status": status,
            "payload": status,
            "published": True,
        }
        if gate_failure is not None:
            result["gate_failed"] = True
            result["gate_error"] = gate_failure
        return result

    def _run_gate(
        self, event: HostEvent, default: Decision
    ) -> tuple[Decision, str | None]:
        try:
            value = self._gate(event, default)
        except TimeoutError:
            return _unknown(self._settings, "gate timed out"), "gate_timeout"
        except Exception:
            return _unknown(self._settings, "gate failed"), "gate_error"
        if value is None:
            return default, None
        try:
            if isinstance(value, Decision):
                decision = value
            elif isinstance(value, Mapping):
                data = dict(value)
                if "check_name" not in data:
                    data["check_name"] = self._settings.check_name
                decision = Decision(**data)
            else:
                raise ValueError("decision must be a Decision or a mapping")
        except (TypeError, ValueError):
            return _unknown(self._settings, "gate returned an invalid decision"), (
                "gate_error"
            )
        if (
            decision.check_name == CHECK_NAME
            and self._settings.check_name != CHECK_NAME
        ):
            decision = replace(
                decision, check_name=self._settings.check_name
            )
        return decision, None

    def _publish(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        check_run_id: int | None = None,
    ) -> object:
        if event.provider == "github":
            token = self._github_token()
            remembered = self._check_runs.get(_check_key(event, decision))
            chosen_id = check_run_id if check_run_id is not None else remembered
            response = self._host_client.publish_check_run(  # type: ignore[attr-defined]
                event,
                decision,
                installation_token=token,
                check_run_id=chosen_id,
            )
            self._remember_check_run(event, decision, response)
            return response
        if event.provider == "gitlab":
            token = self._gitlab_token()
            return self._host_client.create_commit_status(  # type: ignore[attr-defined]
                event, decision, token=token
            )
        username, password = self._gerrit_credentials()
        checker_uuid = self._settings.gerrit_checker_uuid
        if isinstance(checker_uuid, str) and checker_uuid.strip():
            return self._host_client.set_gerrit_check(  # type: ignore[attr-defined]
                event,
                decision,
                username=username,
                http_password=password,
                checker_uuid=checker_uuid.strip(),
            )
        return self._host_client.set_verified_label(  # type: ignore[attr-defined]
            event,
            decision,
            username=username,
            http_password=password,
        )

    def _github_token(self) -> str:
        provider = self._github_provider()
        if provider is None:
            raise CredentialError(
                "GitHub App credentials are not configured"
            )
        if isinstance(provider, str):
            return _token_text(provider)
        for name in _TOKEN_METHODS:
            method = getattr(provider, name, None)
            if callable(method):
                return _token_text(
                    _invoke_token_method(method, self._installation_id)
                )
        static = getattr(provider, "token", None)
        if isinstance(static, str):
            return _token_text(static)
        if callable(provider):
            return _token_text(
                _invoke_token_method(provider, self._installation_id)
            )
        raise CredentialError(
            "GitHub App credentials are not configured"
        )

    def _github_provider(self) -> object | None:
        if self._github_token_provider is not None:
            return self._github_token_provider
        raw = self._github_credentials
        if raw is None:
            try:
                (
                    app_id,
                    installation_id,
                    signer_url,
                    signer_token,
                ) = self._settings.signer_publish_config()
            except ConfigurationError:
                return None
            provider = InstallationTokenProvider(
                SignerClient(signer_url, signer_token),
                app_id,
                (
                    self._installation_id
                    if self._installation_id is not None
                    else installation_id
                ),
            )
            self._github_token_provider = provider
            return provider
        if isinstance(raw, InstallationTokenProvider):
            self._github_token_provider = raw
            return raw
        if isinstance(raw, SignerClient):
            if self._settings.github_app_id is None:
                raise CredentialError(
                    "GitHub App id is required to use the signer client"
                )
            if self._installation_id is not None:
                installation_id = _positive_int(
                    self._installation_id, "installation_id"
                )
            else:
                installation_id = self._settings.github_installation_id
            if installation_id is None:
                raise CredentialError(
                    "GitHub installation id is not configured"
                )
            provider = InstallationTokenProvider(
                raw, self._settings.github_app_id, installation_id
            )
            self._github_token_provider = provider
            return provider
        return raw

    def _gitlab_token(self) -> str:
        try:
            return _token_text(self._settings.gitlab_publish_token())
        except ConfigurationError:
            raise CredentialError(
                "GitLab outbound token is not configured"
            ) from None

    def _gerrit_credentials(self) -> tuple[str, str]:
        try:
            username, password, _ = (
                self._settings.gerrit_publish_credentials()
            )
        except ConfigurationError:
            raise CredentialError(
                "Gerrit outbound credentials are not configured"
            ) from None
        return username, password

    def _remember_check_run(
        self,
        event: HostEvent,
        decision: Decision,
        response: object,
    ) -> None:
        payload = _response_payload(response)
        if payload is None:
            return
        value = payload.get("id")
        if isinstance(value, bool):
            return
        if isinstance(value, str) and value.isdigit():
            value = int(value)
        if isinstance(value, int) and value > 0:
            self._check_runs[_check_key(event, decision)] = value


def _check_key(
    event: HostEvent, decision: Decision
) -> tuple[str, str, str]:
    return (event.repo, event.head_sha, decision.check_name)


def _invoke_token_method(method: object, installation_id: int | None) -> object:
    if not callable(method):
        raise CredentialError(
            "GitHub App credentials are not configured"
        )
    try:
        if installation_id is None:
            return method()
        try:
            return method(installation_id)
        except TypeError:
            return method()
    except CredentialError:
        raise
    except Exception:
        raise CredentialError(
            "GitHub installation token request failed"
        ) from None


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            value = int(text)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise CredentialError(f"{name} must be a positive integer")
    return value


def _token_text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CredentialError(
            "GitHub installation token response is invalid"
        )
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise CredentialError(
            "GitHub installation token response is invalid"
        )
    return value


def _unknown(settings: Settings, reason: str) -> Decision:
    return Decision(
        verdict="unknown",
        risk="C0",
        reasons=(reason,),
        check_name=settings.check_name,
    )


def _status_payload(
    event: HostEvent,
    decision: Decision,
    *,
    target_url_prefix: str | None = None,
) -> dict[str, Any]:
    if event.provider == "github":
        return github.build_check_run(event, decision)
    if event.provider == "gitlab":
        return gitlab.build_commit_status(
            event, decision, target_url_prefix=target_url_prefix
        )
    return gerrit.build_verified_label(event, decision)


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


def _blocked(
    event: HostEvent,
    decision: Decision,
    code: str,
    message: str,
    *,
    target_url_prefix: str | None = None,
) -> dict[str, Any]:
    blocked = Decision(
        verdict="unknown",
        risk="C0",
        reasons=("outbound publication failed",),
        check_name=decision.check_name,
    )
    try:
        status = _status_payload(
            event, blocked, target_url_prefix=target_url_prefix
        )
    except Exception:
        status = {}
    return {
        "ok": False,
        "provider": event.provider,
        "event": _event_payload(event),
        "decision": _decision_payload(blocked),
        "status": status,
        "payload": status,
        "published": False,
        "error": {"code": code, "message": message},
    }


def _failure(
    provider: object, code: str, message: str
) -> dict[str, Any]:
    label = provider.strip().casefold()[:64] if isinstance(provider, str) else None
    return {
        "ok": False,
        "provider": label or None,
        "error": {"code": code, "message": message},
    }


def _response_payload(response: object) -> Mapping[str, Any] | None:
    if isinstance(response, Mapping):
        return response
    json_method = getattr(response, "json", None)
    if callable(json_method):
        try:
            payload = json_method()
        except Exception:
            payload = None
        if isinstance(payload, Mapping):
            return payload
    body = getattr(response, "body", b"")
    if isinstance(body, str):
        raw = body.encode("utf-8")
    elif isinstance(body, (bytes, bytearray, memoryview)):
        raw = bytes(body)
    else:
        return None
    if not raw:
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, Mapping) else None


__all__ = ["ControlPlaneService", "Gate"]
