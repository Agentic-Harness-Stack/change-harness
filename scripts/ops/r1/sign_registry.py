"""Sign or verify a seat-registry candidate with an injected signer.

The registry envelope is the one in ``change_harness.registry``: a base64
canonical payload, its sha256 digest, the signer key id, and an opaque base64
signature value. Signing is an injected port, so this tool never reads a private
key itself: cosign signs the canonical bytes, or the Node-backed ephemeral port
does for the test path.

Production root signing stays on the offline host that holds the root key.
``scripts/ops/r1/r1_e2e.py`` uses the same functions with an ephemeral test root key.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parents[2]
for _entry in (str(_HERE), str(_REPO / "src"), str(_REPO / "scripts")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import node_keys  # noqa: E402
import root_registry  # noqa: E402
from change_harness.custody import registry as registry_mod  # noqa: E402


class SignRegistryError(RuntimeError):
    """The registry file, signer, or output path is unsafe or invalid."""


def sign_document(
    document: object, *, signer: Callable[[bytes], str], key_id: str
) -> dict:
    try:
        return root_registry.sign_registry(document, key_id=key_id, signer=signer)
    except root_registry.RootRegistryError as exc:
        raise SignRegistryError(str(exc)) from exc


def verify_document(document: object, verifier: Callable[[bytes, str], bool]):
    """Verify with the library API so callers see ``SeatRegistryError``."""

    return registry_mod.verify_registry(document, verifier)


def cosign_signer(cosign: str, key: Path, password: str) -> Callable[[bytes], str]:
    def sign(payload: bytes) -> str:
        with tempfile.TemporaryDirectory(prefix="ch-registry-sign-") as tmp:
            payload_path = Path(tmp) / "payload"
            signature_path = Path(tmp) / "signature"
            payload_path.write_bytes(payload)
            env = dict(os.environ)
            env["COSIGN_PASSWORD"] = password
            completed = subprocess.run(
                [
                    cosign,
                    "sign-blob",
                    "--key",
                    str(key),
                    "--yes",
                    "--output-signature",
                    str(signature_path),
                    str(payload_path),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode != 0 or not signature_path.is_file():
                detail = (completed.stderr or "").strip()
                raise SignRegistryError(f"cosign sign-blob failed: {detail[:400]}")
            return signature_path.read_text(encoding="utf-8").strip()

    return sign


def _inside_repo(path: Path) -> bool:
    try:
        Path(path).resolve().relative_to(_REPO.resolve())
    except (OSError, ValueError):
        return False
    return True


def _read_document(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise SignRegistryError(f"cannot read registry {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise SignRegistryError("registry must be a JSON object")
    return data


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sign-registry",
        description="Sign or verify a candidate change-harness seat registry.",
    )
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--key", type=Path, help="private key for sign mode")
    parser.add_argument("--key-id", help="signer key id recorded in the envelope")
    parser.add_argument("--public-key", type=Path, help="public key for verify mode")
    parser.add_argument("--backend", choices=("auto", "cosign", "node"), default="auto")
    parser.add_argument("--password-env", default=node_keys.DEFAULT_PASSWORD_ENV)
    parser.add_argument("--password-file", type=Path)
    parser.add_argument("--cosign", default="cosign")
    parser.add_argument("--node", default="node")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        document = _read_document(args.registry)
    except SignRegistryError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 2

    if args.verify:
        if args.public_key is None:
            print(
                json.dumps({"ok": False, "error": "--public-key is required"}),
                file=sys.stderr,
            )
            return 2
        if args.backend == "cosign" or (
            args.backend == "auto" and shutil.which(args.cosign)
        ):
            from check_admission_inputs import cosign_verifier

            verifier = cosign_verifier(args.cosign, args.public_key)
        else:
            verifier = node_keys.verifier_for(args.public_key, node=args.node)
        try:
            loaded = verify_document(document, verifier)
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
                {"ok": False, "error": "--key, --key-id and --out are required to sign"}
            ),
            file=sys.stderr,
        )
        return 2
    if args.out.resolve() == args.registry.resolve():
        print(
            json.dumps({"ok": False, "error": "--out must differ from --registry"}),
            file=sys.stderr,
        )
        return 2
    try:
        if args.password_file is not None and _inside_repo(args.password_file):
            raise SignRegistryError("password file must be outside the repository")
        password = node_keys.read_password(
            password_env=args.password_env, password_file=args.password_file
        )
        if args.backend == "cosign" or (
            args.backend == "auto" and shutil.which(args.cosign)
        ):
            signer = cosign_signer(args.cosign, args.key, password)
        else:
            signer = node_keys.NodeSigner(
                args.key,
                args.public_key or args.key.with_suffix(".pub"),
                password,
                node=args.node,
            ).sign_bytes
        signed = sign_document(document, signer=signer, key_id=args.key_id)
    except (SignRegistryError, node_keys.NodeKeyError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    try:
        args.out.write_text(
            json.dumps(signed, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"cannot write --out: {exc}"}), file=sys.stderr)
        return 2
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