from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from change_harness.verification.signature import CosignVerifier, public_key_digest
from change_harness.verification.verify import adjudicator_identity_errors


def _refuse(message: str) -> int:
    """Report an unusable input or tool as exit 2, without a traceback.

    Exit 1 already means "the signature, payload, or digest is wrong"
    (docs/operations/r1/r1-root-agent.md). A missing key file, an unavailable
    cosign, or a cosign whose output cannot be decoded is a different class:
    the verifier could not run. Collapsing it into exit 1 makes an environment
    failure look like a forged permit. An unexpected exception (a programming
    error) still propagates; only the input/tooling boundary is translated.
    """

    print(json.dumps({"ok": False, "error": message}, indent=2), file=sys.stderr)
    return 2


def main() -> int:
    parser = argparse.ArgumentParser(prog="permit-verify")
    parser.add_argument("--permit", required=True, type=Path)
    parser.add_argument("--public-key", required=True, type=Path)
    parser.add_argument("--public-key-digest", required=True)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--cosign", default="cosign")
    parser.add_argument(
        "--expected-app-id",
        type=int,
        default=None,
        help="configured adjudicator App id the permit must name",
    )
    parser.add_argument(
        "--expected-installation-id",
        type=int,
        default=None,
        help="configured adjudicator App installation id the permit must name",
    )
    args = parser.parse_args()

    verifier = CosignVerifier(args.public_key, args.cosign, args.public_key_digest)
    if not verifier.available():
        return _refuse(f"cosign is not available: {args.cosign}")

    try:
        result = verifier.verify(args.permit, args.bundle)
        key_digest = public_key_digest(args.public_key)
    except (OSError, UnicodeError) as exc:
        # UnicodeError is not an OSError: subprocess.run decodes cosign's
        # stdout/stderr as UTF-8, so a binary or mis-encoded diagnostic raises
        # UnicodeDecodeError and used to escape as a traceback here.
        return _refuse(f"verification could not run: {exc}")

    identity_errors: list[str] = []
    if result.ok and (
        args.expected_app_id is not None
        or args.expected_installation_id is not None
    ):
        try:
            permit_document = json.loads(args.permit.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return _refuse("permit is not valid JSON")
        if not isinstance(permit_document, dict):
            return _refuse("permit must be a JSON object")
        identity_errors = adjudicator_identity_errors(
            permit_document,
            expected_app_id=args.expected_app_id,
            expected_installation_id=args.expected_installation_id,
        )

    ok = result.ok and not identity_errors
    detail = result.detail
    if identity_errors:
        detail = "; ".join(identity_errors)
    print(
        json.dumps(
            {"ok": ok, "detail": detail, "key_digest": key_digest},
            indent=2,
        )
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
