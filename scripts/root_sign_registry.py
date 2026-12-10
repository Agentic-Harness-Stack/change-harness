"""Attach a root signature to a seat registry, or verify one.

Signing runs on the machine that holds the offline root key; the tool never reads
that key itself, it asks cosign to sign the registry's canonical bytes. Verifying
uses only the public key.

Envelope shape (see ``change_harness.registry``): ``key_id``, base64 ``payload``
of the canonical bytes, hex ``digest`` of those bytes, and base64 ``value``.
"""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

_HERE = Path(__file__).resolve().parent
_REPO_SRC = _HERE.parent / "src"
for entry in (str(_HERE), str(_REPO_SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import root_registry  # noqa: E402
from change_harness.custody import registry as registry_mod  # noqa: E402

Signer = Callable[[bytes], str]


class SignError(RuntimeError):
    """The registry cannot be signed or verified."""


def cosign_signer(
    cosign: str,
    key: Path,
    runner: Callable[..., object] | None = None,
) -> Signer:
    """Sign canonical bytes with cosign, using the bundle format cosign v3 requires."""

    def sign(payload: bytes) -> str:
        run = runner or subprocess.run
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload"
            bundle_path = Path(tmp) / "signature.bundle"
            payload_path.write_bytes(payload)
            completed = run(
                [
                    cosign,
                    "sign-blob",
                    "--key",
                    str(key),
                    "--yes",
                    "--bundle",
                    str(bundle_path),
                    str(payload_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode != 0 or not bundle_path.is_file():
                raise SignError(f"cosign sign-blob failed: {completed.stderr.strip()}")
            try:
                bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
                signature = bundle["messageSignature"]["signature"]
            except (ValueError, KeyError, TypeError) as exc:
                raise SignError(f"cosign bundle is not usable: {exc}") from exc
            if not isinstance(signature, str) or not signature:
                raise SignError("cosign bundle carries no signature")
            return signature

    return sign


def cosign_verifier(cosign: str, public_key: Path):
    def verify(payload: bytes, signature: str) -> bool:
        try:
            raw = base64.b64decode(signature, validate=True)
        except ValueError:
            return False
        if not raw:
            return False
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload"
            signature_path = Path(tmp) / "signature"
            payload_path.write_bytes(payload)
            signature_path.write_bytes(raw)
            completed = subprocess.run(
                [
                    cosign,
                    "verify-blob",
                    "--key",
                    str(public_key),
                    "--signature",
                    str(signature_path),
                    "--insecure-ignore-tlog=true",
                    str(payload_path),
                ],
                capture_output=True,
                check=False,
            )
        return completed.returncode == 0

    return verify


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="root-sign-registry")
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--key", type=Path, help="offline cosign private key (sign mode)")
    parser.add_argument("--key-id", help="root key id recorded in the envelope")
    parser.add_argument("--public-key", type=Path, help="root public key (verify mode)")
    parser.add_argument("--verify", action="store_true", help="verify instead of sign")
    parser.add_argument(
        "--known-key-id",
        action="append",
        default=[],
        help="acceptable signing key id (repeatable); verification fails otherwise",
    )
    parser.add_argument("--cosign", default="cosign")
    args = parser.parse_args(argv)

    try:
        document = json.loads(args.registry.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": f"cannot read registry: {exc}"}, indent=2), file=sys.stderr)
        return 2
    if not isinstance(document, dict):
        print(json.dumps({"ok": False, "error": "registry must be a JSON object"}, indent=2), file=sys.stderr)
        return 2

    if args.verify:
        if args.public_key is None:
            print(json.dumps({"ok": False, "error": "--public-key is required to verify"}, indent=2), file=sys.stderr)
            return 2
        try:
            loaded = registry_mod.verify_registry(
                document,
                cosign_verifier(args.cosign, args.public_key),
                known_key_ids=set(args.known_key_id) if args.known_key_id else None,
            )
        except registry_mod.SeatRegistryError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            return 1
        print(
            json.dumps(
                {
                    "ok": True,
                    "digest": root_registry.registry_digest(document),
                    "version": loaded.version,
                    "epoch": loaded.epoch,
                    "signature_key_id": loaded.signature_key_id,
                    "key_ids": sorted(set(loaded.key_ids.values())),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    if args.key is None or args.key_id is None or args.out is None:
        print(
            json.dumps(
                {"ok": False, "error": "--key, --key-id and --out are required to sign"},
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2
    try:
        signed = registry_mod.sign_registry(
            document,
            key_id=args.key_id,
            signer=cosign_signer(args.cosign, args.key),
        )
        root_registry.write_registry(signed, args.out, args.key.resolve().parent)
    except (SignError, registry_mod.SeatRegistryError, root_registry.RootRegistryError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "out": str(args.out),
                "digest": root_registry.registry_digest(signed),
                "signature_key_id": args.key_id,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
