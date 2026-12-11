"""Control-plane wiring for the separate publisher and merger identities.

The control plane owns the publication intake row and the audit/idempotency
record.  It does not own admission, check-run content, merge permission, or a
host credential.  This module translates a stored row into the request types of
the separate ``publisher`` and ``merger`` packages, and lets an injected host
client plus verifier decide the outcome.

Two coordinators keep the identities apart:

* :class:`PublicationCoordinator` calls only ``publisher.Publisher.publish``.
  It marks an intake row ``published`` only after the publisher reports a
  verified ``success`` whose result still matches the row and the published
  evidence bundle.  A written ``action_required`` or ``blocking`` status is a
  failed publication, never a success.
* :class:`MergeCoordinator` calls only ``merger.Merger.merge``.  It requires a
  permit whose canonical digest matches the intake row, and the merger's
  injected permit verifier must still prove a consumed, unexpired ``PASS``
  permit bound to the exact result tree.  A publication row's state is never
  consulted as merge authority.

Both coordinators are network-free until an injected role object is called.
They never receive or return private keys, tokens, raw bodies, or source.  The
adapters import the role packages lazily, so installing the control-plane
package alone still works; a deployment that uses this wire installs the
publisher and/or merger package explicitly.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from change_harness.host_contract import CHECK_NAME
from change_harness.verification.verify import digest

from . import PublicationRequest, PublicationRequestStore

_SHA = re.compile(r"^[0-9a-f]{40}$")


class PublicationWireError(RuntimeError):
    """The wire is misconfigured or a role artifact cannot be bound."""


@dataclass(frozen=True)
class PublicationArtifacts:
    """Gate-signed artifacts for one intake row.

    ``bundle`` is the evidence bundle, ``permit`` is the merge-permit document,
    and ``evidence`` is the publisher gate-signature evidence.  The row stores
    only their digests; the caller loads the documents from its trusted
    artifact boundary.  Optional trust inputs are passed through to the
    publisher verifier.
    """

    bundle: object
    permit: object
    evidence: object
    now: datetime | str | None = None
    verifier: object | None = None
    public_key: object | None = None
    trust_policy: object | None = None
    trust_policy_source: object | None = None
    trust_policy_root_public_key: object | None = None

    def __post_init__(self) -> None:
        if self.bundle is None or self.permit is None or self.evidence is None:
            raise PublicationWireError(
                "bundle, permit, and evidence are required"
            )


@runtime_checkable
class PublisherPort(Protocol):
    """The role-shaped publisher call used by :class:`PublicationCoordinator`."""

    def publish(
        self, row: PublicationRequest, artifacts: PublicationArtifacts
    ) -> object: ...


@runtime_checkable
class MergerPort(Protocol):
    """The role-shaped merger call used by :class:`MergeCoordinator`."""

    def merge(
        self,
        row: PublicationRequest,
        permit: object,
        now: datetime | str | None,
    ) -> object: ...


def _now() -> datetime:
    return datetime.now(tz=UTC)


def _clock_value(clock: Callable[[], datetime] | None) -> datetime:
    value = _now() if clock is None else clock()
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise PublicationWireError("clock must return a timezone-aware datetime")
    return value.astimezone(UTC)


def _role_type(module_name: str, attribute: str) -> type:
    try:
        module = importlib.import_module(module_name)
    except ImportError:
        raise PublicationWireError(
            f"the {module_name} package is not installed"
        ) from None
    candidate = getattr(module, attribute, None)
    if not isinstance(candidate, type):
        raise PublicationWireError(
            f"the {module_name} package does not provide {attribute}"
        )
    return candidate


class PublisherWire:
    """Translate an intake row into a ``publisher.PublicationRequest``."""

    def __init__(
        self,
        publisher: object,
        *,
        target_type: type | None = None,
        request_type: type | None = None,
        check_name: str = CHECK_NAME,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not callable(getattr(publisher, "publish", None)):
            raise PublicationWireError("publisher must provide publish()")
        if target_type is not None and not callable(target_type):
            raise PublicationWireError("target_type must be callable")
        if request_type is not None and not callable(request_type):
            raise PublicationWireError("request_type must be callable")
        self._publisher = publisher
        self._target_type = target_type
        self._request_type = request_type
        self._check_name = check_name
        self._clock = clock

    def publish(
        self, row: PublicationRequest, artifacts: PublicationArtifacts
    ) -> object:
        if not isinstance(row, PublicationRequest):
            raise PublicationWireError("row must be a PublicationRequest")
        if not isinstance(artifacts, PublicationArtifacts):
            raise PublicationWireError(
                "artifacts must be PublicationArtifacts"
            )
        target_type = self._target_type or _role_type(
            "publisher", "PublicationTarget"
        )
        request_type = self._request_type or _role_type(
            "publisher", "PublicationRequest"
        )
        target = target_type(
            provider=row.provider,
            repo=row.repo,
            change_id=row.change_id,
            base_sha=row.base_sha,
            head_sha=row.head_sha,
            tree_sha=row.tree_sha,
            policy_digest=row.policy_digest,
            check_name=row.check_name or self._check_name,
        )
        request = request_type(
            target=target,
            bundle=artifacts.bundle,
            permit=artifacts.permit,
            evidence=artifacts.evidence,
            delivery_id=row.delivery_id,
            now=artifacts.now if artifacts.now is not None else self._clock_value(),
            verifier=artifacts.verifier,
            public_key=artifacts.public_key,
            trust_policy=artifacts.trust_policy,
            trust_policy_source=artifacts.trust_policy_source,
            trust_policy_root_public_key=(
                artifacts.trust_policy_root_public_key
            ),
            tenant=row.tenant_id,
        )
        return self._publisher.publish(request)

    def _clock_value(self) -> datetime:
        return _clock_value(self._clock)


class MergerWire:
    """Translate an intake row into a ``merger.MergeRequest``."""

    def __init__(
        self,
        merger: object,
        *,
        target_type: type | None = None,
        request_type: type | None = None,
        check_name: str = CHECK_NAME,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not callable(getattr(merger, "merge", None)):
            raise PublicationWireError("merger must provide merge()")
        if target_type is not None and not callable(target_type):
            raise PublicationWireError("target_type must be callable")
        if request_type is not None and not callable(request_type):
            raise PublicationWireError("request_type must be callable")
        self._merger = merger
        self._target_type = target_type
        self._request_type = request_type
        self._check_name = check_name
        self._clock = clock

    def merge(
        self,
        row: PublicationRequest,
        permit: object,
        now: datetime | str | None,
    ) -> object:
        if not isinstance(row, PublicationRequest):
            raise PublicationWireError("row must be a PublicationRequest")
        target_type = self._target_type or _role_type(
            "merger", "MergeTarget"
        )
        request_type = self._request_type or _role_type(
            "merger", "MergeRequest"
        )
        target = target_type(
            provider=row.provider,
            repo=row.repo,
            change_id=row.change_id,
            base_sha=row.base_sha,
            head_sha=row.head_sha,
            tree_sha=row.tree_sha,
            policy_digest=row.policy_digest,
            check_name=row.check_name or self._check_name,
        )
        request = request_type(
            target=target,
            permit=permit,
            now=(
                now
                if now is not None
                else _clock_value(self._clock)
            ),
        )
        return self._merger.merge(request)


@dataclass(frozen=True)
class PublicationRun:
    """The control plane's record of one publication attempt."""

    published: bool
    status: str | None
    reasons: tuple[str, ...]
    error: str | None = None
    tenant_id: str = ""
    delivery_id: str = ""
    row_state: str | None = None
    publisher_result: Mapping[str, Any] | None = None
    idempotent_replay: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.published, bool):
            raise PublicationWireError("published must be a bool")
        reasons = tuple(self.reasons)
        if not all(isinstance(reason, str) and reason for reason in reasons):
            raise PublicationWireError(
                "reasons must contain non-empty strings"
            )
        object.__setattr__(
            self, "reasons", reasons or ("publication failed",)
        )
        if self.publisher_result is not None and not isinstance(
            self.publisher_result, Mapping
        ):
            raise PublicationWireError(
                "publisher_result must be a mapping or None"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.published,
            "published": self.published,
            "status": self.status,
            "reasons": list(self.reasons),
            "error": self.error,
            "tenant_id": self.tenant_id,
            "delivery_id": self.delivery_id,
            "row_state": self.row_state,
            "idempotent_replay": self.idempotent_replay,
            "publisher_result": (
                dict(self.publisher_result)
                if self.publisher_result is not None
                else None
            ),
            "authorizes_merge": False,
            "merge": "not_performed",
        }


@dataclass(frozen=True)
class MergeRun:
    """The control plane's view of one merger call.

    ``merged`` reflects the separate merger's verified decision.  The control
    plane itself never authorizes a merge, even when this value is true.
    """

    merged: bool
    reasons: tuple[str, ...]
    merge_commit_sha: str | None = None
    error: str | None = None
    tenant_id: str = ""
    delivery_id: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.merged, bool):
            raise PublicationWireError("merged must be a bool")
        reasons = tuple(self.reasons)
        if not all(isinstance(reason, str) and reason for reason in reasons):
            raise PublicationWireError(
                "reasons must contain non-empty strings"
            )
        object.__setattr__(
            self, "reasons", reasons or ("merge failed",)
        )
        if self.merge_commit_sha is not None and (
            not isinstance(self.merge_commit_sha, str)
            or _SHA.fullmatch(self.merge_commit_sha) is None
        ):
            raise PublicationWireError(
                "merge_commit_sha must be a 40-character hexadecimal SHA"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.merged,
            "merged": self.merged,
            "reasons": list(self.reasons),
            "merge_commit_sha": self.merge_commit_sha,
            "error": self.error,
            "tenant_id": self.tenant_id,
            "delivery_id": self.delivery_id,
            "creates_check_run": False,
            "control_plane_authorizes_merge": False,
            "merge_authority": "merger_verified_consumed_permit",
        }


class PublicationCoordinator:
    """Publish one intake row through the injected publisher identity."""

    def __init__(
        self,
        store: PublicationRequestStore,
        publisher: PublisherPort,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not callable(getattr(store, "get", None)) or not callable(
            getattr(store, "mark", None)
        ):
            raise PublicationWireError(
                "store must provide get() and mark()"
            )
        if not callable(getattr(publisher, "publish", None)):
            raise PublicationWireError("publisher must provide publish()")
        self._store = store
        self._publisher = publisher
        self._clock = clock

    def publish(
        self,
        tenant_id: str,
        delivery_id: str,
        artifacts: PublicationArtifacts,
    ) -> PublicationRun:
        row, load_error, load_reason = self._load(tenant_id, delivery_id)
        if row is None:
            return PublicationRun(
                published=False,
                status=None,
                reasons=(load_reason,),
                error=load_error,
                tenant_id=str(tenant_id),
                delivery_id=str(delivery_id),
            )
        if row.state != "pending":
            return PublicationRun(
                published=False,
                status=None,
                reasons=("publication request is not pending",),
                error="request_not_pending",
                tenant_id=row.tenant_id,
                delivery_id=row.delivery_id,
                row_state=row.state,
            )
        if not isinstance(artifacts, PublicationArtifacts):
            return self._fail(
                row,
                "artifacts_invalid",
                ("publication artifacts are invalid",),
            )
        try:
            permit_digest = _canonical_digest(artifacts.permit)
            bundle_digest = _canonical_digest(artifacts.bundle)
            evidence_digest = _canonical_digest(artifacts.evidence)
            _check_row_binding(
                row, permit_digest, bundle_digest, evidence_digest
            )
            if artifacts.now is None:
                artifacts = replace(artifacts, now=_clock_value(self._clock))
        except Exception:
            return self._fail(
                row,
                "artifact_binding_mismatch",
                ("publication artifacts do not match the intake request",),
            )
        try:
            outcome = self._publisher.publish(row, artifacts)
        except Exception:
            return self._fail(
                row,
                "publisher_failed",
                ("publisher call failed",),
            )
        fields = _publication_fields(outcome)
        if not fields["published"] or fields["status"] != "success":
            return self._fail(
                row,
                fields["error"] or "publisher_refused",
                fields["reasons"]
                or ("publisher did not report verified success",),
                status=fields["status"],
                result=fields["result"],
            )
        mismatch = _result_binding_error(
            row, bundle_digest, fields["result"]
        )
        if mismatch is not None:
            return self._fail(
                row,
                "result_binding_mismatch",
                fields["reasons"] + (mismatch,),
                status=fields["status"],
                result=fields["result"],
            )
        try:
            updated = self._store.mark(
                row.tenant_id, row.delivery_id, "published"
            )
        except Exception:
            return PublicationRun(
                published=False,
                status=fields["status"],
                reasons=fields["reasons"]
                + ("publication state could not be recorded",),
                error="row_update_failed",
                tenant_id=row.tenant_id,
                delivery_id=row.delivery_id,
                row_state=row.state,
                publisher_result=fields["result"],
            )
        return PublicationRun(
            published=True,
            status=fields["status"],
            reasons=fields["reasons"] or ("verified publication succeeded",),
            tenant_id=updated.tenant_id,
            delivery_id=updated.delivery_id,
            row_state=updated.state,
            publisher_result=fields["result"],
            idempotent_replay=fields["idempotent_replay"],
        )

    def _load(
        self, tenant_id: str, delivery_id: str
    ) -> tuple[PublicationRequest | None, str, str]:
        try:
            row = self._store.get(tenant_id, delivery_id)
        except Exception:
            return (
                None,
                "store_unavailable",
                "publication intake is unavailable",
            )
        if row is None:
            return (
                None,
                "request_not_found",
                "publication request is not found",
            )
        return row, "", ""

    def _fail(
        self,
        row: PublicationRequest,
        error: str,
        reasons: Iterable[str],
        *,
        status: str | None = None,
        result: Mapping[str, Any] | None = None,
    ) -> PublicationRun:
        state = row.state
        if row.state == "pending":
            try:
                state = self._store.mark(
                    row.tenant_id, row.delivery_id, "failed"
                ).state
            except Exception:
                pass
        return PublicationRun(
            published=False,
            status=status,
            reasons=tuple(reasons) or ("publication failed",),
            error=error,
            tenant_id=row.tenant_id,
            delivery_id=row.delivery_id,
            row_state=state,
            publisher_result=result,
        )


class MergeCoordinator:
    """Hand one intake row to the injected merger identity.

    The row is metadata only.  The merge decision comes from the merger's
    injected permit verifier; the row state and any earlier publication success
    are deliberately not inputs.
    """

    def __init__(
        self,
        store: PublicationRequestStore,
        merger: MergerPort,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not callable(getattr(store, "get", None)):
            raise PublicationWireError("store must provide get()")
        if not callable(getattr(merger, "merge", None)):
            raise PublicationWireError("merger must provide merge()")
        self._store = store
        self._merger = merger
        self._clock = clock

    def merge(
        self,
        tenant_id: str,
        delivery_id: str,
        permit: object,
        *,
        now: datetime | str | None = None,
    ) -> MergeRun:
        try:
            row = self._store.get(tenant_id, delivery_id)
        except Exception:
            return MergeRun(
                merged=False,
                reasons=("publication intake is unavailable",),
                error="store_unavailable",
                tenant_id=str(tenant_id),
                delivery_id=str(delivery_id),
            )
        if row is None:
            return MergeRun(
                merged=False,
                reasons=("publication request is not found",),
                error="request_not_found",
                tenant_id=str(tenant_id),
                delivery_id=str(delivery_id),
            )
        if permit is None:
            return MergeRun(
                merged=False,
                reasons=("merge permit is missing",),
                error="permit_missing",
                tenant_id=row.tenant_id,
                delivery_id=row.delivery_id,
            )
        try:
            permit_digest = _canonical_digest(permit)
        except Exception:
            return MergeRun(
                merged=False,
                reasons=("merge permit is not canonical",),
                error="permit_invalid",
                tenant_id=row.tenant_id,
                delivery_id=row.delivery_id,
            )
        if permit_digest != row.permit_digest:
            return MergeRun(
                merged=False,
                reasons=("merge permit does not match the intake request",),
                error="permit_digest_mismatch",
                tenant_id=row.tenant_id,
                delivery_id=row.delivery_id,
            )
        moment = now if now is not None else _clock_value(self._clock)
        try:
            outcome = self._merger.merge(row, permit, moment)
        except Exception:
            return MergeRun(
                merged=False,
                reasons=("merger call failed",),
                error="merger_failed",
                tenant_id=row.tenant_id,
                delivery_id=row.delivery_id,
            )
        fields = _merge_fields(outcome)
        return MergeRun(
            merged=fields["merged"],
            reasons=fields["reasons"]
            or (
                "consumed permit verified"
                if fields["merged"]
                else "merger refused the change"
            ),
            merge_commit_sha=fields["merge_commit_sha"],
            error=fields["error"],
            tenant_id=row.tenant_id,
            delivery_id=row.delivery_id,
        )


def _canonical_digest(value: object) -> str:
    try:
        result = digest(value)
    except Exception:
        raise PublicationWireError(
            "artifact is not canonical JSON"
        ) from None
    if not isinstance(result, str) or not result.startswith("sha256:"):
        raise PublicationWireError("artifact digest is malformed")
    return result


def _check_row_binding(
    row: PublicationRequest,
    permit_digest: str,
    bundle_digest: str,
    evidence_digest: str,
) -> None:
    if permit_digest != row.permit_digest:
        raise PublicationWireError(
            "permit digest does not match the intake row"
        )
    if row.evidence_digest not in (bundle_digest, evidence_digest):
        raise PublicationWireError(
            "evidence digest does not match the intake row"
        )


def _result_binding_error(
    row: PublicationRequest,
    bundle_digest: str,
    result: Mapping[str, Any] | None,
) -> str | None:
    if result is None:
        return "publisher result is missing"
    expected = (
        ("repo", row.repo),
        ("base_sha", row.base_sha),
        ("head_sha", row.head_sha),
        ("tree_sha", row.tree_sha),
        ("policy_digest", row.policy_digest),
        ("check_name", row.check_name),
        ("permit_digest", row.permit_digest),
    )
    for field, value in expected:
        if result.get(field) != value:
            return f"publisher result {field} does not match the intake request"
    evidence = result.get("evidence_bundle_digest") or result.get(
        "evidence_digest"
    )
    if evidence != bundle_digest:
        return "publisher result evidence does not match the intake request"
    if result.get("authorizes_merge") not in (False, None):
        return "publisher result must not authorize merge"
    if result.get("merge") not in (None, "not_performed"):
        return "publisher result must not report a merge"
    return None


def _field(value: object, name: str) -> object:
    if isinstance(value, Mapping):
        return value.get(name)
    return getattr(value, name, None)


def _reasons(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,) if value else ()
    if isinstance(value, Iterable):
        return tuple(
            reason for reason in value if isinstance(reason, str) and reason
        )
    return ()


def _publication_fields(value: object) -> dict[str, Any]:
    result = _field(value, "result")
    status = _field(value, "status")
    error = _field(value, "error")
    return {
        "published": _field(value, "published") is True,
        "status": status if isinstance(status, str) else None,
        "reasons": _reasons(_field(value, "reasons")),
        "result": dict(result) if isinstance(result, Mapping) else None,
        "error": error if isinstance(error, str) else None,
        "idempotent_replay": _field(value, "idempotent_replay") is True,
    }


def _merge_fields(value: object) -> dict[str, Any]:
    commit = _field(value, "merge_commit_sha")
    return {
        "merged": _field(value, "merged") is True,
        "reasons": _reasons(_field(value, "reasons")),
        "merge_commit_sha": (
            commit
            if isinstance(commit, str) and _SHA.fullmatch(commit)
            else None
        ),
        "error": (
            _field(value, "error")
            if isinstance(_field(value, "error"), str)
            else None
        ),
    }


__all__ = [
    "MergeCoordinator",
    "MergeRun",
    "MergerPort",
    "MergerWire",
    "PublicationArtifacts",
    "PublicationCoordinator",
    "PublicationRun",
    "PublicationWireError",
    "PublisherPort",
    "PublisherWire",
]
