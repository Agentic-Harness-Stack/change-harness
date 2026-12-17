"""Root-signed standing-grant authority for gate admission."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from . import root_sign
from .grants import GrantError, authorize_r3_grant, load_grants


class GrantAuthorityError(ValueError):
    """The signed standing-grant document cannot be trusted."""


class GrantAuthority:
    """Verify one root-signed grant bundle and authorize its scopes.

    The verifier is supplied by the caller (cosign in CI, a local verifier in
    tests). The class never reads a private key and never signs.
    """

    def __init__(
        self,
        grants_path: Path | str,
        bundle_path: Path | str,
        *,
        verifier: Callable[[bytes, str], bool],
        known_key_ids: Iterable[str] | None = None,
    ) -> None:
        if not callable(verifier):
            raise GrantAuthorityError("a grant signature verifier is required")
        document_path = Path(grants_path)
        bundle = Path(bundle_path)
        try:
            grants = load_grants(document_path)
        except (OSError, ValueError, GrantError) as exc:
            raise GrantAuthorityError(f"standing grant is unreadable: {exc}") from exc
        result = root_sign.verify_root_document(
            document_path,
            bundle,
            verifier=verifier,
            known_key_ids=set(known_key_ids) if known_key_ids is not None else None,
        )
        if result.verdict != root_sign.VERDICT_OK:
            raise GrantAuthorityError(
                f"standing grant signature is not trusted: {result.detail}"
            )
        # authorize_r3_grant consumes the inline signature marker; the actual root
        # signature is the verified sidecar above.
        grants["signature"] = {
            "bundle": str(bundle),
            "key_id": result.key_id,
            "fingerprint": result.fingerprint,
        }
        self.document = grants

    @property
    def grant_id(self) -> str:
        return str(self.document["grant_id"])

    def __call__(self, grant_id: str, context: Mapping[str, Any] | None = None) -> bool:
        if not isinstance(grant_id, str) or grant_id != self.grant_id:
            return False
        if not isinstance(context, Mapping):
            return False
        if str(context.get("risk", "")).upper() != "R3":
            return False
        paths = context.get("paths")
        if not isinstance(paths, (list, tuple)) or not all(
            isinstance(path, str) for path in paths
        ):
            return False
        seats = context.get("seats")
        if not isinstance(seats, (list, tuple)) or not all(
            isinstance(seat, Mapping) for seat in seats
        ):
            return False
        now = context.get("now")
        if isinstance(now, str):
            try:
                now = datetime.fromisoformat(now.replace("Z", "+00:00"))
            except ValueError:
                return False
        if not isinstance(now, datetime):
            return False
        quorum_ok = context.get("quorum_ok")
        if not isinstance(quorum_ok, bool):
            return False
        try:
            allowed, _ = authorize_r3_grant(
                self.document,
                list(paths),
                now=now,
                signature_verified=True,
                quorum_ok=quorum_ok,
                seats=[dict(seat) for seat in seats],
            )
        except (GrantError, TypeError, ValueError):
            return False
        return allowed is True


def load_grant_authority(
    grants_path: Path | str,
    bundle_path: Path | str,
    *,
    public_key_path: Path | str,
    cosign: str = "cosign",
    known_key_ids: Iterable[str] | None = None,
) -> GrantAuthority:
    """Build a cosign-backed authority for a production/CI grant bundle."""

    return GrantAuthority(
        grants_path,
        bundle_path,
        verifier=root_sign.cosign_verifier(cosign, Path(public_key_path)),
        known_key_ids=known_key_ids,
    )


__all__ = [
    "GrantAuthority",
    "GrantAuthorityError",
    "load_grant_authority",
]
