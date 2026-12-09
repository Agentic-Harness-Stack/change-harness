#!/usr/bin/env python3
"""Build, sign, and verify the shadow OPA policy bundle.

This is the preparation path for an OPA authority switch. It does not switch
the gate: the Python classifier remains the authority until a signed bundle is
reviewed, pinned, and deliberately enabled. Signing uses cosign; the signing key
is supplied by the caller (root/operator), never generated here.

Examples::

    python3 scripts/ops/opa_bundle.py build --opa /tmp/opa --out /tmp/policy.tar.gz
    python3 scripts/ops/opa_bundle.py sign --cosign /tmp/cosign --key /tmp/key --bundle /tmp/policy.tar.gz --out /tmp/policy.tar.gz.bundle
    python3 scripts/ops/opa_bundle.py verify --cosign /tmp/cosign --key /tmp/key.pub --bundle /tmp/policy.tar.gz --signature /tmp/policy.tar.gz.bundle
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


class BundleError(RuntimeError):
    """The bundle operation could not be completed."""


@dataclass(frozen=True)
class BundleInfo:
    path: Path
    sha256: str
    revision: str


def _binary(path: str) -> str:
    found = shutil.which(path)
    if found is not None:
        return found
    candidate = Path(path)
    if candidate.is_file():
        return str(candidate)
    raise BundleError(f"binary not found: {path}")


def _run(command: Sequence[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        command, capture_output=True, text=True, check=False, timeout=timeout
    )
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout or "command failed").strip()
        raise BundleError(message.splitlines()[0][:500])
    return completed


def build_bundle(opa: str, rego: Path, out: Path, revision: str = "") -> BundleInfo:
    opa_bin = _binary(opa)
    if not rego.is_file():
        raise BundleError(f"policy source not found: {rego}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="change-harness-opa-bundle-") as tmp:
        source = Path(tmp) / "policy.rego"
        shutil.copyfile(rego, source)
        command = [opa_bin, "build", "-b", tmp, "-o", str(out)]
        if revision:
            command.extend(["--revision", revision])
        _run(command)
    if not out.is_file():
        raise BundleError("opa build did not write the bundle")
    return BundleInfo(path=out, sha256=hashlib.sha256(out.read_bytes()).hexdigest(), revision=revision)


def _signing_config(cosign: str, out: Path) -> None:
    _run(
        [
            cosign,
            "signing-config",
            "create",
            "--no-default-fulcio",
            "--no-default-oidc",
            "--no-default-rekor",
            "--no-default-tsa",
            "--out",
            str(out),
        ]
    )


def sign_bundle(cosign: str, bundle: Path, key: Path, out: Path, signing_config: Path | None = None) -> BundleInfo:
    cosign_bin = _binary(cosign)
    if not bundle.is_file():
        raise BundleError(f"bundle not found: {bundle}")
    if not key.is_file():
        raise BundleError(f"signing key not found: {key}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="change-harness-opa-sign-") as tmp:
        config = signing_config or Path(tmp) / "signing-config.json"
        if signing_config is None:
            _signing_config(cosign_bin, config)
        _run(
            [
                cosign_bin,
                "sign-blob",
                "--key",
                str(key),
                "--bundle",
                str(out),
                "--signing-config",
                str(config),
                str(bundle),
            ]
        )
    if not out.is_file():
        raise BundleError("cosign did not write the signature bundle")
    return BundleInfo(path=out, sha256=hashlib.sha256(bundle.read_bytes()).hexdigest(), revision="")


def verify_bundle(cosign: str, bundle: Path, public_key: Path, signature: Path) -> None:
    cosign_bin = _binary(cosign)
    for path, label in ((bundle, "bundle"), (public_key, "public key"), (signature, "signature")):
        if not path.is_file():
            raise BundleError(f"{label} not found: {path}")
    _run(
        [
            cosign_bin,
            "verify-blob",
            "--key",
            str(public_key),
            "--bundle",
            str(signature),
            "--insecure-ignore-tlog=true",
            str(bundle),
        ]
    )


def _emit(document: dict[str, object], as_json: bool) -> None:
    if as_json:
        sys.stdout.write(json.dumps(document, indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write(json.dumps(document, sort_keys=True) + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="build an OPA bundle from the shadow policy")
    build.add_argument("--opa", default="opa")
    build.add_argument("--rego", type=Path, default=Path("policies/parity/policy.rego"))
    build.add_argument("--out", type=Path, required=True)
    build.add_argument("--revision", default="")
    build.add_argument("--json", action="store_true")

    sign = sub.add_parser("sign", help="sign an OPA bundle with cosign")
    sign.add_argument("--cosign", default="cosign")
    sign.add_argument("--bundle", type=Path, required=True)
    sign.add_argument("--key", type=Path, required=True)
    sign.add_argument("--out", type=Path, required=True)
    sign.add_argument("--signing-config", type=Path)
    sign.add_argument("--json", action="store_true")

    verify = sub.add_parser("verify", help="verify a signed OPA bundle with cosign")
    verify.add_argument("--cosign", default="cosign")
    verify.add_argument("--bundle", type=Path, required=True)
    verify.add_argument("--key", type=Path, required=True)
    verify.add_argument("--signature", type=Path, required=True)
    verify.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            info = build_bundle(args.opa, args.rego, args.out, args.revision)
            _emit({"bundle": str(info.path), "sha256": info.sha256, "revision": info.revision}, args.json)
        elif args.command == "sign":
            info = sign_bundle(args.cosign, args.bundle, args.key, args.out, args.signing_config)
            _emit({"bundle": str(args.bundle), "signature": str(info.path), "sha256": info.sha256}, args.json)
        else:
            verify_bundle(args.cosign, args.bundle, args.key, args.signature)
            _emit({"bundle": str(args.bundle), "signature": str(args.signature), "verified": True}, args.json)
        return 0
    except (BundleError, OSError, subprocess.SubprocessError) as exc:
        sys.stderr.write(f"opa bundle: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
