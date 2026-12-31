"""Executable admission decisions composed from provider-neutral primitives."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from ..evidence.artifact import ArtifactManifest
from .attestation import (
    Attestation,
    QuorumPolicy,
    QuorumResult,
    SeatRegistry,
    verify_quorum,
)
from ..policy import classify
from ..policy.roles import Reviewer, RolePlan, route_change
from .verification import RISKS, VerificationProfile
from .verify import digest

_MISSING = object()
_FALLBACK_REPO = "change-harness"
_QUORUM_RISKS = frozenset({"R1", "R2", "R3", "C0"})
_GRANT_RISKS = frozenset({"R3"})
_RISK_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "C0": 4}


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _sha(value: object, name: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 40
        or any(character not in "0123456789abcdefABCDEF" for character in value)
    ):
        raise ValueError(f"{name} must be a 40-character hexadecimal SHA")
    return value


@dataclass(frozen=True)
class AdmissionRequest:
    """A provider-neutral request for an admission decision.

    The request carries no forge-specific change label. Attestations must agree
    on ``repo``/``change_id``; the exact base, head, tree, policy, evidence, and
    grant values are bound to this request.
    """

    risk: str
    # These five are required at runtime: the sentinel default lets instances
    # exist long enough for ``__post_init__`` to reject a missing value with a
    # clear message, while the declared type stays ``str`` for callers.
    base_sha: str = _MISSING  # type: ignore[assignment]
    head_sha: str = _MISSING  # type: ignore[assignment]
    tree_sha: str = _MISSING  # type: ignore[assignment]
    policy_digest: str = _MISSING  # type: ignore[assignment]
    evidence_bundle_digest: str = _MISSING  # type: ignore[assignment]
    grant_id: str | None = None
    paths: tuple[str, ...] = ()
    verification: dict[str, Any] | None = None
    artifact_digest: str | None = None

    def __post_init__(self) -> None:
        for name in (
            "base_sha",
            "head_sha",
            "tree_sha",
            "policy_digest",
            "evidence_bundle_digest",
        ):
            if getattr(self, name) is _MISSING:
                raise ValueError(f"{name} is required")
        # Each helper returns a validated, normalised ``str``; assigning the
        # result to a name first keeps that narrowed type visible to checkers
        # without a cast and without changing what gets stored.
        normalised_risk = _text(self.risk, "risk").upper()
        if normalised_risk not in RISKS:
            raise ValueError(f"unknown risk: {self.risk!r}")
        object.__setattr__(self, "risk", normalised_risk)
        #
        # The ``type: ignore`` comments are needed because the field defaults are
        # the ``_MISSING`` sentinel above. The loop at the top of this method
        # already replaced any sentinel with a hard error, so by this point each
        # value really is the ``str`` the helper validates.
        normalised_base = _sha(self.base_sha, "base_sha")  # type: ignore[arg-type]
        normalised_head = _sha(self.head_sha, "head_sha")  # type: ignore[arg-type]
        normalised_tree = _sha(self.tree_sha, "tree_sha")  # type: ignore[arg-type]
        normalised_policy = _text(
            self.policy_digest, "policy_digest"  # type: ignore[arg-type]
        )
        normalised_evidence = _text(
            self.evidence_bundle_digest,  # type: ignore[arg-type]
            "evidence_bundle_digest",
        )
        object.__setattr__(self, "base_sha", normalised_base)
        object.__setattr__(self, "head_sha", normalised_head)
        object.__setattr__(self, "tree_sha", normalised_tree)
        object.__setattr__(self, "policy_digest", normalised_policy)
        object.__setattr__(self, "evidence_bundle_digest", normalised_evidence)
        if self.grant_id is not None:
            object.__setattr__(self, "grant_id", _text(self.grant_id, "grant_id"))
        object.__setattr__(
            self, "paths", tuple(_text(path, "paths") for path in self.paths)
        )
        if self.verification is not None:
            if not isinstance(self.verification, Mapping):
                raise ValueError("verification must be a mapping or None")
            object.__setattr__(self, "verification", dict(self.verification))
        if self.artifact_digest is not None:
            object.__setattr__(
                self,
                "artifact_digest",
                _text(self.artifact_digest, "artifact_digest"),
            )


@dataclass(frozen=True)
class AdmissionDecision:
    """Fail-closed admission outcome. It never authorizes a merge."""

    ok: bool
    reasons: tuple[str, ...]
    role_plan: RolePlan
    quorum: QuorumResult | None = None
    verification_passed: bool = False
    artifact_digest: str | None = None
    authority_set_hash: str = ""
    authorizes_merge: bool = False
    mode: str = "gate"

    def __post_init__(self) -> None:
        if not isinstance(self.ok, bool):
            raise ValueError("ok must be a bool")
        if not isinstance(self.role_plan, RolePlan):
            raise ValueError("role_plan must be a RolePlan")
        if self.quorum is not None and not isinstance(self.quorum, QuorumResult):
            raise ValueError("quorum must be a QuorumResult or None")
        if not isinstance(self.verification_passed, bool):
            raise ValueError("verification_passed must be a bool")
        if self.artifact_digest is not None:
            object.__setattr__(
                self,
                "artifact_digest",
                _text(self.artifact_digest, "artifact_digest"),
            )
        if not isinstance(self.authority_set_hash, str):
            raise ValueError("authority_set_hash must be a string")
        if self.authorizes_merge:
            raise ValueError("admission decisions never authorize merge")
        if self.mode not in {"gate", "shadow"}:
            raise ValueError("mode must be 'gate' or 'shadow'")
        if self.mode == "shadow" and self.ok and self.role_plan.risk != "R0":
            raise ValueError("shadow admission cannot pass a non-R0 change")
        if isinstance(self.reasons, (str, bytes)) or not isinstance(
            self.reasons, Iterable
        ):
            raise ValueError("reasons must be an iterable")
        object.__setattr__(
            self,
            "reasons",
            tuple(_text(reason, "reason") for reason in self.reasons),
        )
        if self.ok and self.quorum is not None and not self.quorum.ok:
            raise ValueError("ok decision requires a passing quorum")


def _subject(
    attestations: Iterable[object],
    fallback_change_id: str,
) -> tuple[str, str]:
    groups: dict[tuple[str, str], int] = {}
    for item in attestations:
        if isinstance(item, Attestation):
            key = (item.repo, item.change_id)
            groups[key] = groups.get(key, 0) + 1
    if not groups:
        return fallback_change_id, _FALLBACK_REPO
    repo, change_id = sorted(groups.items(), key=lambda item: (-item[1], item[0]))[0][0]
    return change_id, repo


def _run_quorum(
    request: AdmissionRequest,
    role_plan: RolePlan,
    attestations: tuple[object, ...],
    quorum_policy: QuorumPolicy | None,
    registry: SeatRegistry | None,
    signature_verifier: Callable[[Attestation], bool] | None,
    now: datetime | str,
) -> tuple[QuorumResult | None, list[str]]:
    if request.risk not in _QUORUM_RISKS:
        return None, []
    failures: list[str] = []
    if not attestations:
        failures.append(f"{request.risk} requires reviewer attestations")
    if not isinstance(registry, SeatRegistry):
        failures.append("seat registry is required for quorum")
    if not isinstance(quorum_policy, QuorumPolicy):
        failures.append("quorum policy is required")
    if not callable(signature_verifier):
        failures.append("signature verifier is required")
    if failures:
        return None, failures
    # `assert` disappears under `python -O`, which would let an unchecked
    # `None` reach the verifier in a fail-closed path (see
    # tests/test_no_runtime_asserts.py). Re-check with ordinary branches so the
    # failed state stays an explicit, observable rejection.
    if not isinstance(quorum_policy, QuorumPolicy):
        return None, ["quorum policy is required"]
    if not isinstance(registry, SeatRegistry):
        return None, ["seat registry is required for quorum"]
    if not callable(signature_verifier):
        return None, ["signature verifier is required"]

    required_seats = max(quorum_policy.required_seats, role_plan.required_reviewers)
    policy = replace(quorum_policy, required_seats=required_seats)
    change_id, repo = _subject(attestations, request.head_sha)
    try:
        result = verify_quorum(
            # ``verify_quorum`` filters non-attestations into rejections itself;
            # the wider parameter documents the untrusted input it accepts.
            attestations,  # type: ignore[arg-type]
            policy,
            change_id=change_id,
            repo=repo,
            base_sha=request.base_sha,
            head_sha=request.head_sha,
            signature_verifier=signature_verifier,
            now=now,
            registry=registry,
            require_registry=True,
            tree_sha=request.tree_sha,
            policy_digest=request.policy_digest,
            evidence_bundle_digest=request.evidence_bundle_digest,
            grant_id=request.grant_id,
        )
    except (TypeError, ValueError) as exc:
        return None, [f"quorum verification could not run: {exc}"]

    if result.ok:
        return result, []
    codes = sorted({rejection.code for rejection in result.rejections})
    detail = (
        f"quorum shortfall: required {result.required_seats}, "
        f"accepted {len(result.accepted_principals)}, missing {result.missing_seats}"
    )
    if codes:
        detail += "; rejected: " + ", ".join(codes)
    return result, [detail]


def _verification_outcome(
    request: AdmissionRequest,
    profile: VerificationProfile | None,
) -> tuple[bool, str | None, list[str]]:
    failures: list[str] = []
    artifact_digest = request.artifact_digest
    report = request.verification
    if report is None:
        if request.risk != "R0":
            failures.append(f"{request.risk} requires a passed verification report")
        return False, artifact_digest, failures

    if not isinstance(report, Mapping):
        return False, artifact_digest, ["verification must be a mapping or None"]

    passed = report.get("passed") is True
    if not passed:
        failures.append("verification report did not pass")

    for name, expected in (
        ("base_sha", request.base_sha),
        ("head_sha", request.head_sha),
        ("tree_sha", request.tree_sha),
    ):
        if name not in report:
            failures.append(f"verification report is missing {name}")
            passed = False
        elif report[name] != expected:
            failures.append(f"verification {name} does not match the request")
            passed = False

    required = report.get("required")
    if request.risk != "R0" and required is None:
        failures.append("verification report is missing required phases")
        passed = False
    if required is not None:
        if isinstance(required, (str, bytes)) or not isinstance(required, Iterable):
            failures.append("verification required phases are malformed")
            passed = False
        else:
            required_names = tuple(required)
            if not all(isinstance(item, str) for item in required_names):
                failures.append("verification required phases are malformed")
                passed = False
            else:
                expected_required = (
                    profile.risks.get(request.risk, ()) if profile is not None else ()
                )
                missing = sorted(set(expected_required) - set(required_names))
                if missing:
                    failures.append(
                        "verification report is missing required phases: "
                        + ", ".join(missing)
                    )
                    passed = False

    for name in ("missing", "failed"):
        if report.get(name):
            failures.append(f"verification report has {name} phases")
            passed = False
    if report.get("blocked") is True:
        failures.append("verification report is blocked")
        passed = False

    reported_artifact: object = report.get("artifact_digest")
    manifest = report.get("artifact_manifest")
    if reported_artifact is None and isinstance(manifest, ArtifactManifest):
        reported_artifact = manifest.digest
    elif reported_artifact is None and isinstance(manifest, Mapping):
        reported_artifact = manifest.get("manifest_digest")

    if isinstance(manifest, ArtifactManifest):
        if manifest.head_sha is not None and manifest.head_sha != request.head_sha:
            failures.append("artifact manifest head does not match the request")
            passed = False
        if manifest.base_sha is not None and manifest.base_sha != request.base_sha:
            failures.append("artifact manifest base does not match the request")
            passed = False
    elif isinstance(manifest, Mapping):
        for name, expected in (
            ("base_sha", request.base_sha),
            ("head_sha", request.head_sha),
        ):
            value = manifest.get(name)
            if value is not None and value != expected:
                failures.append(f"artifact manifest {name} does not match the request")
                passed = False

    if request.risk != "R0" and reported_artifact is None and artifact_digest is None:
        failures.append("verification requires an artifact_digest")
        passed = False
    if reported_artifact is not None:
        if not isinstance(reported_artifact, str) or not reported_artifact.strip():
            failures.append("verification artifact_digest is invalid")
            passed = False
        elif artifact_digest is None:
            failures.append("verification requires an artifact_digest")
            passed = False
        elif artifact_digest != reported_artifact:
            failures.append("artifact digest does not match the verification report")
            passed = False
        else:
            artifact_digest = reported_artifact

    return passed, artifact_digest, failures


def admit(
    request: AdmissionRequest,
    *,
    profile: VerificationProfile | None,
    available_reviewers: Iterable[Reviewer],
    attestations: Iterable[Attestation | object],
    quorum_policy: QuorumPolicy | None,
    registry: SeatRegistry | None,
    signature_verifier: Callable[[Attestation], bool] | None,
    grant_verifier: Callable[[str], bool] | None,
    now: datetime | str,
    mode: str = "gate",
) -> AdmissionDecision:
    """Compose role routing, quorum, and verification into a decision."""
    if not isinstance(request, AdmissionRequest):
        raise TypeError("request must be an AdmissionRequest")
    if mode not in {"gate", "shadow"}:
        raise ValueError("mode must be 'gate' or 'shadow'")

    role_plan = route_change(
        request.risk,
        available_reviewers=available_reviewers,
    )
    attestation_items = tuple(attestations)
    failures: list[str] = []
    if mode == "shadow" and request.risk != "R0":
        failures.append(f"shadow admission cannot authorize {request.risk} changes")

    if not isinstance(profile, VerificationProfile):
        failures.append("verification profile is required")
    elif request.risk not in profile.risks:
        failures.append(f"verification profile does not define risk {request.risk}")
    elif request.risk != "C0" and _RISK_RANK[request.risk] > _RISK_RANK[profile.autonomy_ceiling]:
        failures.append(
            f"risk {request.risk} exceeds autonomy ceiling {profile.autonomy_ceiling}"
        )

    if len(role_plan.selected_reviewers) < role_plan.required_reviewers:
        failures.append(
            "role plan reviewer shortfall: required "
            f"{role_plan.required_reviewers}, "
            f"selected {len(role_plan.selected_reviewers)}"
        )

    quorum_result, quorum_failures = _run_quorum(
        request,
        role_plan,
        attestation_items,
        quorum_policy,
        registry,
        signature_verifier,
        now,
    )
    failures.extend(quorum_failures)
    if (
        quorum_result is not None
        and quorum_result.ok
        and role_plan.required_reviewers > 0
    ):
        selected = {reviewer.principal for reviewer in role_plan.selected_reviewers}
        outside = sorted(set(quorum_result.accepted_principals) - selected)
        if outside:
            # Multi-seat consumer workflows legitimately submit extra registered
            # seats beyond the deterministic routed subset (for example a
            # three-seat R2 workflow where any two seats reach quorum). Allow
            # valid attestations from other registered available reviewers; any
            # other principal remains outside the routed plan.
            available = {reviewer.principal for reviewer in available_reviewers}
            outside = [principal for principal in outside if principal not in available]
        if outside:
            failures.append(
                "quorum accepted principals outside the routed role plan: "
                + ", ".join(outside)
            )

    quorum_ok = bool(quorum_result is not None and quorum_result.ok)
    if request.risk == "C0":
        failures.append("C0 requires per-change root approval, not a standing grant")
    elif request.risk in _GRANT_RISKS:
        if not request.grant_id:
            failures.append(f"{request.risk} requires a grant_id for root authority")
        elif not callable(grant_verifier):
            failures.append(f"{request.risk} grant authority could not be verified")
        else:
            context = {
                "grant_id": request.grant_id,
                "risk": request.risk,
                "paths": tuple(request.paths),
                "base_sha": request.base_sha,
                "head_sha": request.head_sha,
                "tree_sha": request.tree_sha,
                "policy_digest": request.policy_digest,
                "now": now,
                "quorum_ok": quorum_ok,
                "seats": [
                    {
                        "seat": item.seat,
                        "principal": item.principal,
                        "key_id": item.key_id,
                    }
                    for item in (
                        quorum_result.accepted_attestations
                        if quorum_result is not None
                        else ()
                    )
                ],
            }
            try:
                # Verifiers may accept an optional scope context; the one-argument
                # form is the documented fallback (see tests/test_admission.py).
                granted = grant_verifier(request.grant_id, context)  # type: ignore[call-arg]
            except TypeError:
                granted = grant_verifier(request.grant_id)
            if granted is not True:
                failures.append(f"{request.risk} grant authority could not be verified")

    verification_passed, artifact_digest, verification_failures = (
        _verification_outcome(
            request,
            profile if isinstance(profile, VerificationProfile) else None,
        )
    )
    failures.extend(verification_failures)

    return AdmissionDecision(
        ok=not failures,
        reasons=tuple(failures),
        role_plan=role_plan,
        quorum=quorum_result,
        verification_passed=verification_passed,
        artifact_digest=artifact_digest,
        authority_set_hash=(
            quorum_result.authority_set_hash if quorum_result is not None else ""
        ),
        mode=mode,
    )


def _fail_closed(
    request: AdmissionRequest,
    available_reviewers: tuple[Reviewer, ...],
    reasons: Iterable[str],
    *,
    risk: str | None = None,
) -> AdmissionDecision:
    routing_risk = risk if risk in RISKS else request.risk
    role_plan = route_change(
        routing_risk,
        available_reviewers=available_reviewers,
    )
    return AdmissionDecision(
        ok=False,
        reasons=tuple(reasons),
        role_plan=role_plan,
    )


def _policy_paths(paths: object) -> tuple[str, ...]:
    if isinstance(paths, (str, bytes)) or not isinstance(paths, Iterable):
        raise ValueError("paths must be an iterable of strings")
    items = tuple(paths)
    if not items:
        raise ValueError("paths must not be empty")
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("paths must contain non-empty strings")
    return items


def admit_with_policy(
    request: AdmissionRequest,
    *,
    paths: Iterable[str],
    policy: Mapping[str, Any],
    available_reviewers: Iterable[Reviewer],
    attestations: Iterable[Attestation | object],
    quorum_policy: QuorumPolicy | None,
    registry: SeatRegistry | None,
    signature_verifier: Callable[[Attestation], bool] | None,
    grant_verifier: Callable[[str], bool] | None,
    now: datetime | str,
    profile: VerificationProfile | None = None,
    mode: str = "gate",
) -> AdmissionDecision:
    """Derive risk from policy before admitting a caller-supplied request.

    The request's ``risk`` and ``policy_digest`` are treated as untrusted
    claims. Risk is re-derived with :func:`change_harness.policy.classify`
    from the changed ``paths`` and the canonical policy digest is recomputed
    locally. Any mismatch fails closed instead of trusting the caller.
    """
    if not isinstance(request, AdmissionRequest):
        raise TypeError("request must be an AdmissionRequest")
    if mode not in {"gate", "shadow"}:
        raise ValueError("mode must be 'gate' or 'shadow'")

    reviewer_items = tuple(available_reviewers)

    if not isinstance(policy, Mapping):
        return _fail_closed(request, reviewer_items, ["policy must be a mapping"])
    try:
        policy_view = dict(policy)
        expected_digest = digest(policy_view)
    except (TypeError, ValueError) as exc:
        return _fail_closed(
            request,
            reviewer_items,
            [f"policy digest could not be computed: {exc}"],
        )

    try:
        path_items = _policy_paths(paths)
    except ValueError as exc:
        return _fail_closed(request, reviewer_items, [str(exc)])

    if expected_digest != request.policy_digest:
        return _fail_closed(
            request,
            reviewer_items,
            ["policy digest does not match the canonical policy digest"],
        )

    try:
        report = classify(list(path_items), policy_view)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return _fail_closed(
            request,
            reviewer_items,
            [f"policy classification failed: {exc}"],
        )

    derived_risk = report.get("risk")
    if derived_risk not in RISKS:
        return _fail_closed(
            request,
            reviewer_items,
            [f"unknown risk derived from policy: {derived_risk!r}"],
        )

    if derived_risk != request.risk:
        return _fail_closed(
            request,
            reviewer_items,
            [
                "policy-derived risk "
                f"{derived_risk} does not match caller risk {request.risk}"
            ],
            risk=derived_risk,
        )

    return admit(
        replace(request, paths=tuple(path_items)),
        profile=profile,
        available_reviewers=reviewer_items,
        attestations=attestations,
        quorum_policy=quorum_policy,
        registry=registry,
        signature_verifier=signature_verifier,
        grant_verifier=grant_verifier,
        now=now,
        mode=mode,
    )


__all__ = [
    "AdmissionDecision",
    "AdmissionRequest",
    "admit",
    "admit_with_policy",
]
