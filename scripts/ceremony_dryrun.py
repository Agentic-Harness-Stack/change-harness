"""Rehearse the R1 ceremony without touching a real key.

Generates three throwaway cosign key pairs in a temporary directory (a stand-in
root, and two reviewers), builds and signs a seat registry, signs two
attestations over the exact bytes the gate verifies, and runs the quorum verdict.

It answers one question on the operator's own machine: does this cosign version
produce artifacts this gate accepts? Nothing outside the temporary directory is
written, and the temporary directory is removed unless --keep is passed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_REPO_SRC = _HERE.parent / "src"
for entry in (str(_HERE), str(_REPO_SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import check_admission_inputs as inputs  # noqa: E402
import root_registry  # noqa: E402
from change_harness.custody import registry as registry_mod  # noqa: E402
from change_harness.verification.attestation import Attestation  # noqa: E402

REPO = "owner/repo"
CHANGE = "7"
BASE = "a" * 40
HEAD = "b" * 40


class DryRunError(RuntimeError):
    """A step of the rehearsal failed."""


#: Seconds any single cosign invocation may take. cosign verifies against the
#: online transparency log by default; when the log is unreachable the call
#: blocks until the TCP connection times out, which on a busy CI runner has
#: lasted over an hour and kept the only runner occupied. A rehearsal is local
#: or network-bound, never legitimately this slow.
COSIGN_TIMEOUT_SECONDS = 120


def _run(argv: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            argv,
            capture_output=True,
            text=True,
            check=False,
            env=env,
            timeout=COSIGN_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise DryRunError(
            f"{Path(argv[0]).name} did not finish within {COSIGN_TIMEOUT_SECONDS}s "
            f"(network-bound cosign call hung): {exc}"
        ) from exc


def generate_key(cosign: str, prefix: Path, password: str) -> Path:
    env = dict(os.environ)
    env["COSIGN_PASSWORD"] = password
    result = _run(
        [cosign, "generate-key-pair", "--output-key-prefix", str(prefix)], env=env
    )
    private = prefix.with_suffix(".key")
    public = prefix.with_suffix(".pub")
    if result.returncode != 0 or not private.is_file() or not public.is_file():
        raise DryRunError(f"cosign generate-key-pair failed: {result.stderr.strip()}")
    return private


def sign_bytes(cosign: str, key: Path, payload: bytes, *, password: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        payload_path = Path(tmp) / "payload"
        bundle_path = Path(tmp) / "bundle"
        signing_config = Path(tmp) / "signing-config.json"
        payload_path.write_bytes(payload)
        env = dict(os.environ)
        env["COSIGN_PASSWORD"] = password
        # Offline rehearsal: cosign 3.x removed --tlog-upload=false, so build a
        # signing config with every transparency-log service disabled (the same
        # flow the CI signing steps use). Nothing is published, and the gate
        # verifies with --insecure-ignore-tlog, so no log entry is needed.
        config_result = _run(
            [
                cosign,
                "signing-config",
                "create",
                "--no-default-fulcio",
                "--no-default-oidc",
                "--no-default-rekor",
                "--no-default-tsa",
                "--out",
                str(signing_config),
            ]
        )
        if config_result.returncode != 0 or not signing_config.is_file():
            raise DryRunError(
                f"cosign signing-config create failed: {config_result.stderr.strip()}"
            )
        result = _run(
            [
                cosign,
                "sign-blob",
                "--key",
                str(key),
                "--yes",
                "--signing-config",
                str(signing_config),
                "--bundle",
                str(bundle_path),
                str(payload_path),
            ],
            env=env,
        )
        if result.returncode != 0 or not bundle_path.is_file():
            raise DryRunError(f"cosign sign-blob failed: {result.stderr.strip()}")
        try:
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
            signature = bundle["messageSignature"]["signature"]
        except (ValueError, KeyError, TypeError) as exc:
            raise DryRunError(f"cosign bundle is unusable: {exc}") from exc
    if not isinstance(signature, str) or not signature:
        raise DryRunError("cosign produced no signature")
    return signature


def verify_bytes(cosign: str, public_key: Path, payload: bytes, signature: str) -> bool:
    try:
        raw = base64.b64decode(signature, validate=True)
    except ValueError:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        payload_path = Path(tmp) / "payload"
        signature_path = Path(tmp) / "signature"
        payload_path.write_bytes(payload)
        signature_path.write_bytes(raw)
        result = _run(
            [
                cosign,
                "verify-blob",
                "--key",
                str(public_key),
                "--signature",
                str(signature_path),
                "--insecure-ignore-tlog=true",
                str(payload_path),
            ]
        )
    return result.returncode == 0


def _key_id(public_key: Path) -> str:
    return hashlib.sha256(public_key.read_bytes()).hexdigest()


def rehearse(cosign: str, *, keep: bool = False) -> dict[str, Any]:
    password = secrets.token_urlsafe(24)
    workdir = Path(tempfile.mkdtemp(prefix="ch-ceremony-dryrun-"))
    steps: list[str] = []
    try:
        root_key = generate_key(cosign, workdir / "root", password)
        reviewer_a = generate_key(cosign, workdir / "reviewer-a", password)
        reviewer_b = generate_key(cosign, workdir / "reviewer-b", password)
        steps.append("generated three throwaway key pairs")

        keys_dir = workdir / "agent-keys"
        keys_dir.mkdir()
        shutil.copyfile(reviewer_a.with_suffix(".pub"), keys_dir / "reviewer-a.pub")
        shutil.copyfile(reviewer_b.with_suffix(".pub"), keys_dir / "reviewer-b.pub")
        roster = workdir / "roster.json"
        roster.write_text(
            json.dumps(
                {
                    "reviewer-a": {
                        "seat": "primary_reviewer",
                        "principal": "agent:reviewer-a",
                        "vendor": "vendor-a",
                        "model_family": "model-a",
                        "framework": "framework-a",
                        "context": "ctx-a",
                    },
                    "reviewer-b": {
                        "seat": "adversarial_reviewer",
                        "principal": "agent:reviewer-b",
                        "vendor": "vendor-b",
                        "model_family": "model-b",
                        "framework": "framework-b",
                        "context": "ctx-b",
                    },
                }
            ),
            encoding="utf-8",
        )
        document = root_registry.build_registry(keys_dir, roster, version=1, epoch=1)
        steps.append("built an unsigned seat registry")

        signed = registry_mod.sign_registry(
            document,
            key_id="dryrun-root",
            signer=lambda payload: sign_bytes(
                cosign, root_key, payload, password=password
            ),
        )
        registry_path = workdir / "seat-registry.json"
        registry_path.write_text(json.dumps(signed), encoding="utf-8")
        loaded = registry_mod.verify_registry(
            signed,
            lambda payload, signature: verify_bytes(
                cosign, root_key.with_suffix(".pub"), payload, signature
            ),
        )
        steps.append(f"signed and verified the registry (key id {loaded.signature_key_id})")

        now = datetime.now(UTC)
        attestations = []
        for name, seat, principal, vendor, model, framework, context, key in (
            (
                "reviewer-a",
                "primary_reviewer",
                "agent:reviewer-a",
                "vendor-a",
                "model-a",
                "framework-a",
                "ctx-a",
                reviewer_a,
            ),
            (
                "reviewer-b",
                "adversarial_reviewer",
                "agent:reviewer-b",
                "vendor-b",
                "model-b",
                "framework-b",
                "ctx-b",
                reviewer_b,
            ),
        ):
            values = {
                "attestation_id": f"dryrun-{name}",
                "change_id": CHANGE,
                "repo": REPO,
                "base_sha": BASE,
                "head_sha": HEAD,
                "seat": seat,
                "principal": principal,
                "vendor": vendor,
                "model_family": model,
                "framework": framework,
                "context": context,
                "verdict": "APPROVE",
                "issued_at": now.isoformat().replace("+00:00", "Z"),
                "expires_at": (now + timedelta(hours=2)).isoformat().replace("+00:00", "Z"),
                "signature": "pending",
                "key_id": _key_id(key.with_suffix(".pub")),
            }
            attestation = Attestation(**values)
            payload = inputs.signed_attestation_bytes(attestation)
            signed_attestation = Attestation(
                **{**values, "signature": sign_bytes(cosign, key, payload, password=password)}
            )
            attestations.append(signed_attestation)
        attestations_path = workdir / "attestations.json"
        attestations_path.write_text(
            json.dumps([item.__dict__ for item in attestations]), encoding="utf-8"
        )
        steps.append("signed two attestations over the verified bytes")

        keyring = {
            _key_id(reviewer_a.with_suffix(".pub")): reviewer_a.with_suffix(".pub"),
            _key_id(reviewer_b.with_suffix(".pub")): reviewer_b.with_suffix(".pub"),
        }
        verdict = inputs.evaluate(
            registry_path=registry_path,
            attestations_path=attestations_path,
            repo=REPO,
            change_id=CHANGE,
            base_sha=BASE,
            head_sha=HEAD,
            required_seats=2,
            registry_verifier=lambda payload, signature: verify_bytes(
                cosign, root_key.with_suffix(".pub"), payload, signature
            ),
            keyring=keyring,
            verifier_for_key=lambda path: (
                lambda payload, signature: verify_bytes(cosign, path, payload, signature)
            ),
            now=now,
        )
        steps.append("ran the quorum verdict")
        return {
            "ok": bool(verdict["ok"]),
            "steps": steps,
            "accepted_principals": verdict["accepted_principals"],
            "authority_set_hash": verdict["authority_set_hash"],
            "workdir": str(workdir) if keep else None,
        }
    finally:
        if not keep:
            shutil.rmtree(workdir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ceremony-dryrun")
    parser.add_argument("--cosign", default="cosign")
    parser.add_argument("--keep", action="store_true", help="keep the temporary directory")
    args = parser.parse_args(argv)
    try:
        report = rehearse(args.cosign, keep=args.keep)
    except (
        DryRunError,
        OSError,
        root_registry.RootRegistryError,
        registry_mod.SeatRegistryError,
        inputs.InputError,
    ) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
