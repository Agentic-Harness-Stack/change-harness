"""Authenticated Gerrit polling worker (Phase A, verdict-only).

The worker uses outbound HTTPS only: it lists open changes through the
read-only Gerrit Forge, re-reads each current change and target branch through
the reconciler, proves the enforcement surface with a read-only capability
probe, then passes a fresh normalized ``HostEvent`` to the injected
``ControlPlaneService`` gate/publish path.  It never submits a change and never
exposes an inbound webhook route.

Capability proof is fail-closed:

* no proven Checks or label submit requirement -> blocked, no write;
* Checks surface proven with a matching configured checker UUID -> publish a
  Checks result through the configured adjudicator;
* ``Verified`` label proven -> publish the label through the configured
  adjudicator;
* stale patchset (event revision no longer current) -> skipped, no write.
"""

from __future__ import annotations

import base64
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from change_harness.host_contract import Decision, HostEvent
from change_harness.hosts.gerrit import GerritObservation
from change_harness.hosts.gerrit_events import GerritEventStore
from change_harness.hosts.gerrit_forge import (
    GerritForge,
    GerritForgeError,
    decode_json_response,
)
from change_harness.hosts.gerrit_poller import GerritReconciler

from .clients import (
    DEFAULT_TIMEOUT_SECONDS,
    USER_AGENT,
    Transport,
    TransportError,
    TransportTimeout,
    UrllibTransport,
)
from .service import ControlPlaneService
from .settings import ConfigurationError, Settings

WORKER_SCHEMA = "change-harness/gerrit-worker/v0.1"


class GerritWorkerError(RuntimeError):
    """The Gerrit polling worker is not configured or cannot poll safely."""


class GerritApiTransport:
    """Adapt the control-plane ``Transport`` protocol to GerritForge reads."""

    def __init__(
        self,
        transport: Transport | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._transport: Transport = (
            UrllibTransport(default_timeout=timeout)
            if transport is None
            else transport
        )
        if not callable(getattr(self._transport, "request", None)):
            raise TypeError("transport must provide request()")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be positive")
        self._timeout = float(timeout)

    def get_json(
        self,
        url: str,
        username: str | None,
        http_password: str | None,
    ) -> Any:
        headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if username is not None and http_password is not None:
            token = base64.b64encode(
                f"{username}:{http_password}".encode("utf-8")
            ).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        try:
            response = self._transport.request(
                "GET", url, headers, None, self._timeout
            )
        except TransportTimeout:
            raise GerritForgeError("Gerrit request timed out") from None
        except TransportError:
            raise GerritForgeError("Gerrit request failed in transport") from None
        status = getattr(response, "status", None)
        body = getattr(response, "body", None)
        if isinstance(status, bool) or not isinstance(status, int):
            raise GerritForgeError("Gerrit transport returned an invalid response")
        if not isinstance(body, (bytes, bytearray, memoryview)):
            raise GerritForgeError("Gerrit transport returned an invalid response")
        if status >= 400:
            raise GerritForgeError(
                f"Gerrit request failed with HTTP {status}",
                status=status,
            )
        return decode_json_response(bytes(body))


@dataclass(frozen=True)
class _WorkerResult:
    outcome: str
    change_number: int | None
    revision: str | None
    detail: str
    published: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "outcome": self.outcome,
            "change_number": self.change_number,
            "revision": self.revision,
            "detail": self.detail,
            "published": self.published,
        }


class GerritPollingWorker:
    """Poll authenticated Gerrit, gate, and publish proven verdict surfaces."""

    def __init__(
        self,
        settings: Settings,
        service: ControlPlaneService,
        *,
        forge: GerritForge | None = None,
        store: GerritEventStore | None = None,
        reconciler: GerritReconciler | None = None,
        transport: Transport | None = None,
        polling_label: str = "Verified",
    ) -> None:
        if not isinstance(settings, Settings):
            raise TypeError("settings must be a Settings instance")
        if not isinstance(service, ControlPlaneService):
            raise TypeError("service must be a ControlPlaneService")
        if forge is None:
            username, password, base_url = settings.gerrit_publish_credentials()
            project = settings.gerrit_project
            if not project:
                raise ConfigurationError(
                    "Gerrit project is required to poll changes"
                )
            api_transport = transport or UrllibTransport(
                ca_bundle=settings.gerrit_ca_bundle
            )
            gerrit_transport = GerritApiTransport(api_transport)
            forge = GerritForge(
                gerrit_transport,
                project,
                base_url,
                username=username,
                http_password=password,
                label=polling_label,
                checker_uuid=settings.gerrit_checker_uuid,
            )
        if store is None:
            state_path = settings.gerrit_state_path
            if not isinstance(state_path, str) or not state_path.strip():
                raise GerritWorkerError(
                    "durable Gerrit event state path is required; set "
                    "CHANGE_HARNESS_GERRIT_STATE or inject a store"
                )
            try:
                store = GerritEventStore(state_path.strip())
            except Exception:
                raise GerritWorkerError(
                    "durable Gerrit event store could not be opened"
                ) from None
        if reconciler is None:
            reconciler = GerritReconciler(forge, store)
        self._settings = settings
        self._service = service
        self._forge = forge
        self._store = store
        self._reconciler = reconciler

    @property
    def forge(self) -> GerritForge:
        return self._forge

    @property
    def store(self) -> GerritEventStore:
        return self._store

    def poll_once(
        self,
        *,
        limit: int = 100,
        branches: tuple[str, ...] = (),
    ) -> dict[str, object]:
        """Reconcile once and publish only for capability-proven, current changes."""

        results: list[_WorkerResult] = []
        try:
            change_observations = self._reconciler.poll_open_changes(
                limit=limit
            )
        except (GerritForgeError, ValueError, TypeError) as exc:
            return self._report(
                [],
                error={"code": "poll_failed", "message": str(exc)},
            )
        branch_observations: tuple[object, ...] = ()
        if branches:
            try:
                branch_observations = self._reconciler.poll_target_branches(
                    branches
                )
            except (GerritForgeError, ValueError, TypeError) as exc:
                return self._report(
                    [],
                    error={"code": "branch_poll_failed", "message": str(exc)},
                    branch_events=0,
                )
        for observation in change_observations:
            results.append(self._handle_observation(observation))
        return self._report(
            results,
            branch_events=len(branch_observations),
        )

    def poll_forever(
        self,
        *,
        interval_seconds: float = 30.0,
        max_iterations: int | None = None,
        limit: int = 100,
        branches: tuple[str, ...] = (),
        on_report: Callable[[dict[str, object]], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> tuple[dict[str, object], ...]:
        """Run ``poll_once`` on a fixed interval until an optional cap.

        The caller owns process supervision and invokes this from a dedicated
        worker process/thread.  A failed poll is returned in the report and the
        loop continues after the interval; it never throws away the previous
        durable event state.  Tests pass ``sleep`` and ``max_iterations``.
        """

        if (
            isinstance(interval_seconds, bool)
            or not isinstance(interval_seconds, (int, float))
            or interval_seconds <= 0
        ):
            raise ValueError("interval_seconds must be positive")
        if max_iterations is not None and (
            isinstance(max_iterations, bool)
            or not isinstance(max_iterations, int)
            or max_iterations <= 0
        ):
            raise ValueError("max_iterations must be a positive integer or None")
        reports: list[dict[str, object]] = []
        count = 0
        while max_iterations is None or count < max_iterations:
            report = self.poll_once(limit=limit, branches=branches)
            reports.append(report)
            if on_report is not None:
                on_report(report)
            count += 1
            if max_iterations is not None and count >= max_iterations:
                break
            sleep(float(interval_seconds))
        return tuple(reports)

    def handle_observation(
        self, observation: GerritObservation
    ) -> dict[str, object]:
        """Process one already-authenticated stream observation once."""

        if not isinstance(observation, GerritObservation):
            raise TypeError("observation must be a GerritObservation")
        return self._report([self._handle_observation(observation)])

    def _handle_observation(self, observation: object) -> _WorkerResult:
        kind = getattr(observation, "kind", "")
        number = getattr(observation, "change_number", None)
        revision = getattr(observation, "revision", None)
        if kind != "patchset-created" or not isinstance(number, int):
            return _WorkerResult(
                "skipped",
                number if isinstance(number, int) else None,
                revision if isinstance(revision, str) else None,
                "observation is not a patchset-created change",
            )
        try:
            fresh = self._forge.get_change(str(number))
        except (GerritForgeError, ValueError) as exc:
            return _WorkerResult(
                "error", number, revision if isinstance(revision, str) else None,
                str(exc),
            )
        if (
            not isinstance(revision, str)
            or revision != fresh.head_sha
        ):
            return _WorkerResult(
                "skipped",
                number,
                revision if isinstance(revision, str) else None,
                "patchset revision is no longer current",
            )
        blocked = self._change_scope_block(fresh)
        if blocked is not None:
            return blocked
        try:
            capabilities = self._forge.probe_capabilities(
                change_id=str(number)
            )
        except (GerritForgeError, ValueError) as exc:
            return _WorkerResult(
                "blocked", number, fresh.head_sha,
                f"capability preflight failed: {exc}",
            )
        if capabilities.blockers:
            return _WorkerResult(
                "blocked",
                number,
                fresh.head_sha,
                "capability blockers: " + "; ".join(capabilities.blockers),
            )
        if capabilities.recommended_surface == "checks":
            configured_checker = self._settings.gerrit_checker_uuid
            if (
                not isinstance(configured_checker, str)
                or not configured_checker.strip()
                or capabilities.checker_uuid != configured_checker.strip()
            ):
                return _WorkerResult(
                    "blocked",
                    number,
                    fresh.head_sha,
                    "Checks surface is proven but the configured checker UUID does not match",
                )
        elif capabilities.recommended_surface != "verified_label":
            return _WorkerResult(
                "blocked",
                number,
                fresh.head_sha,
                "no proven enforcement surface",
            )
        try:
            current = self._forge.get_change(str(number))
        except (GerritForgeError, ValueError) as exc:
            return _WorkerResult(
                "error", number, fresh.head_sha,
                f"final change revalidation failed: {exc}",
            )
        if current.head_sha != revision:
            return _WorkerResult(
                "skipped",
                number,
                revision,
                "patchset revision changed during capability preflight",
            )
        try:
            event = self._host_event(observation, current)
        except (ValueError, TypeError) as exc:
            return _WorkerResult(
                "blocked", number, current.head_sha, f"invalid host event: {exc}"
            )
        default = Decision(
            verdict="unknown",
            risk="C0",
            check_name=self._settings.check_name,
        )
        result = self._service.handle_event(event, default)
        if result.get("ok") and result.get("published"):
            verdict = "unknown"
            raw_decision = result.get("decision")
            if isinstance(raw_decision, Mapping):
                candidate = raw_decision.get("verdict")
                if isinstance(candidate, str):
                    verdict = candidate
            verified, detail = self._verify_publication(
                number,
                current.head_sha,
                verdict,
                capabilities.recommended_surface,
                capabilities.label_name,
                capabilities.checker_uuid,
                capabilities.account_id,
            )
            if verified:
                return _WorkerResult(
                    "published", number, current.head_sha, detail, True
                )
            return _WorkerResult(
                "verification_failed",
                number,
                current.head_sha,
                detail,
            )
        code = "unknown"
        error = result.get("error")
        if isinstance(error, Mapping):
            code = str(error.get("code", "unknown"))
        elif result.get("gate_failed"):
            code = str(result.get("gate_error", "gate_failed"))
        return _WorkerResult(
            "blocked", number, fresh.head_sha, f"publication blocked: {code}"
        )

    def _change_scope_block(self, fresh: object) -> _WorkerResult | None:
        metadata = getattr(fresh, "metadata", {})
        if not isinstance(metadata, Mapping):
            return _WorkerResult("blocked", None, None, "change metadata is invalid")
        revision = getattr(fresh, "head_sha", None)
        try:
            number = int(getattr(fresh, "change_id", "0"))
        except (TypeError, ValueError):
            return _WorkerResult("blocked", None, revision, "change number is invalid")
        status = metadata.get("status")
        if isinstance(status, str) and status != "NEW":
            return _WorkerResult(
                "skipped", number, revision, f"change status is {status}, not NEW"
            )
        if metadata.get("work_in_progress") is True:
            return _WorkerResult(
                "skipped", number, revision, "change is work-in-progress"
            )
        if metadata.get("is_private") is True:
            return _WorkerResult(
                "skipped", number, revision, "change is private"
            )
        topic = metadata.get("topic")
        if isinstance(topic, str) and topic.strip():
            return _WorkerResult(
                "blocked",
                number,
                revision,
                "topic/relation-chain submission is not supported in Phase A",
            )
        if isinstance(revision, str):
            try:
                related = self._forge.get_related_change_numbers(
                    str(number), revision
                )
            except GerritForgeError as exc:
                if exc.status == 404:
                    return None
                return _WorkerResult(
                    "blocked",
                    number,
                    revision,
                    f"related-change check failed: {exc}",
                )
            except ValueError as exc:
                return _WorkerResult(
                    "blocked", number, revision, f"related-change check failed: {exc}"
                )
            if related:
                return _WorkerResult(
                    "blocked",
                    number,
                    revision,
                    "relation chain detected; Phase A evaluates single changes only",
                )
        branch = metadata.get("branch")
        base_sha = getattr(fresh, "base_sha", None)
        if isinstance(branch, str) and isinstance(base_sha, str):
            try:
                branch_head = self._forge.get_branch_head(branch)
            except (GerritForgeError, ValueError) as exc:
                return _WorkerResult(
                    "blocked",
                    number,
                    revision,
                    f"target branch check failed: {exc}",
                )
            if branch_head.lower() != base_sha.lower():
                return _WorkerResult(
                    "blocked",
                    number,
                    revision,
                    "target branch advanced; patchset base is stale and requires re-verification",
                )
        return None

    def _verify_publication(
        self,
        change_number: int,
        revision: str,
        verdict: str,
        surface: str,
        label_name: str,
        checker_uuid: str | None,
        account_id: int | None = None,
    ) -> tuple[bool, str]:
        try:
            observed = self._forge.get_change(str(change_number))
        except (GerritForgeError, ValueError) as exc:
            return False, f"publication verification failed: {exc}"
        if observed.head_sha != revision:
            return False, "publication verification failed: patchset advanced"
        if surface == "checks":
            if not checker_uuid:
                return False, "publication verification failed: missing checker UUID"
            try:
                checks = self._forge.get_checks(str(change_number), revision)
            except (GerritForgeError, ValueError) as exc:
                return False, f"publication verification failed: {exc}"
            if not isinstance(checks, list):
                return False, "publication verification failed: checks response is not a list"
            expected = "SUCCESSFUL" if verdict == "pass" else "FAILED"
            for item in checks:
                if not isinstance(item, Mapping):
                    continue
                if item.get("checker_uuid") != checker_uuid:
                    continue
                if item.get("state") == expected:
                    return True, "Checks verdict published and verified"
                return (
                    False,
                    f"publication verification failed: checker state is {item.get('state')!r}, expected {expected}",
                )
            return False, "publication verification failed: checker result was not found"
        labels = observed.metadata.get("labels")
        label_info = labels.get(label_name) if isinstance(labels, Mapping) else None
        if not isinstance(label_info, Mapping):
            return False, "publication verification failed: label result was not found"
        raw_value = label_info.get("value")
        if raw_value is None:
            votes = label_info.get("all")
            if isinstance(votes, list):
                for vote in votes:
                    if not isinstance(vote, Mapping):
                        continue
                    if account_id is not None and vote.get("_account_id") != account_id:
                        continue
                    raw_value = vote.get("value")
                    if raw_value is not None:
                        break
        if isinstance(raw_value, bool) or not isinstance(raw_value, (int, str)):
            return False, "publication verification failed: label value is missing"
        try:
            value = int(raw_value)
        except ValueError:
            return False, "publication verification failed: label value is missing"
        expected_value = 1 if verdict == "pass" else -1
        if value != expected_value:
            return (
                False,
                f"publication verification failed: label value is {value}, expected {expected_value}",
            )
        return True, "Verified label published and verified"

    def _host_event(self, observation: object, fresh: object) -> HostEvent:
        project = getattr(observation, "project", None)
        if project != self._forge.project:
            raise ValueError("observation project does not match configured project")
        labels = getattr(observation, "labels", ())
        actor = getattr(observation, "actor", None)
        return HostEvent(
            provider="gerrit",
            repo=str(project),
            change_id=str(fresh.change_id),  # type: ignore[attr-defined]
            base_sha=fresh.base_sha,  # type: ignore[attr-defined]
            head_sha=fresh.head_sha,  # type: ignore[attr-defined]
            actor=actor if isinstance(actor, str) and actor.strip() else "gerrit-poller",
            raw_digest=getattr(observation, "raw_digest"),
            labels=labels if isinstance(labels, tuple) else (),
        )

    def _report(
        self,
        results: list[_WorkerResult],
        *,
        error: Mapping[str, object] | None = None,
        branch_events: int = 0,
    ) -> dict[str, object]:
        document: dict[str, object] = {
            "schema": WORKER_SCHEMA,
            "project": self._forge.project,
            "published": sum(1 for item in results if item.published),
            "blocked": sum(1 for item in results if item.outcome == "blocked"),
            "verification_failed": sum(
                1 for item in results if item.outcome == "verification_failed"
            ),
            "skipped": sum(1 for item in results if item.outcome == "skipped"),
            "errors": sum(1 for item in results if item.outcome == "error"),
            "results": [item.to_dict() for item in results],
            "branch_events": branch_events,
            "verdict_only": True,
        }
        if error is not None:
            document["ok"] = False
            document["error"] = dict(error)
        else:
            document["ok"] = True
        return document

    def close(self) -> None:
        self._store.close()


__all__ = [
    "GerritApiTransport",
    "GerritPollingWorker",
    "GerritWorkerError",
    "WORKER_SCHEMA",
]
