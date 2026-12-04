"""Build a self-contained receipt that ``ch verify`` can judge offline.

This is the offline rehearsal of the receipt chain, in the spirit of
``scripts/ceremony_dryrun.py``: nothing here touches a real key, a GitHub App,
or the transparency log. The script

* generates two throwaway cosign key pairs (an evidence signer and a permit
  signer) in a temporary directory that is removed unless ``--keep-keys`` is
  passed,
* writes a frozen ``lightweight-policy.json`` -- the single live anchor the
  permit binds to, so the receipt never drifts with this repository's own
  ``root/gates.lock``,
* writes a synthetic R0 evidence bundle,
* issues the permit with the real ``scripts/permit_issue.py`` against that
  anchor,
* signs bundle and permit with ``cosign sign-blob`` under a signing config that
  disables every transparency-log service (the gate verifies with
  ``--insecure-ignore-tlog``), and
* writes ``digests.json`` with the trusted public-key digests a verifier must
  pass to ``ch verify``.

What this demonstrates is how the verifier judges a receipt, not a real trust
chain. Two fields are explicitly synthetic and are marked as such on the
bundle: the ``ci_oidc`` block is in the verified shape a GitHub-issued token
would produce, but no token was ever exchanged (``ci_evidence.py`` never marks
its own claims verified on purpose; only the real CI path can), and the test
counts declare one placeholder case. The signatures, however, are real cosign
signatures over the exact bytes on disk, so tampering with any file is caught
exactly as it would be in production.

Permits are short-lived by design (the ceiling is 600 seconds in the policy), so
a generated permit verifies ``PASS`` only for ten minutes. That is the
property being demonstrated, not a defect: run the script, verify immediately,
and a receipt left on disk for later re-verification correctly reports
``permit is expired``.
"""

from __future__ import annotations

import argparse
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

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parents[1]
for entry in (str(_REPO / "src"),):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from change_harness.signature import public_key_digest  # noqa: E402
from change_harness.verify import digest  # noqa: E402

REPO_SLUG = "Agentic-Harness-Stack/change-harness"
WORKFLOW_PATH = ".github/workflows/verdict.yml"
OIDC_ISSUER = "https://token.actions.githubusercontent.com"
# A fixed, public password: the private key is throwaway and never shipped.
KEY_PASSWORD = "change-harness-demo"
COSIGN_TIMEOUT_SECONDS = 120

EVIDENCE_KEY = "evidence-signer"
PERMIT_KEY = "permit-signer"
BUNDLE_NAME = "evidence.bundle.json"
PERMIT_NAME = "permit.json"
POLICY_NAME = "lightweight-policy.json"
EVIDENCE_SIG_NAME = "evidence.sig.json"
PERMIT_SIG_NAME = "permit.sig.json"
EVIDENCE_PUB_NAME = "evidence.pub"
PERMIT_PUB_NAME = "permit.pub"
DIGESTS_NAME = "digests.json"
KEYS_DIRNAME = "keys"

_OUTPUT_FILES = (
    BUNDLE_NAME,
    PERMIT_NAME,
    POLICY_NAME,
    EVIDENCE_SIG_NAME,
    PERMIT_SIG_NAME,
    EVIDENCE_PUB_NAME,
    PERMIT_PUB_NAME,
)


class DemoError(RuntimeError):
    """A step of the rehearsal failed; the message names the step."""


def _run(argv: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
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
        raise DemoError(
            f"{Path(argv[0]).name} did not finish within "
            f"{COSIGN_TIMEOUT_SECONDS}s (a network-bound cosign call hung): {exc}"
        ) from exc
    except OSError as exc:
        raise DemoError(f"{argv[0]} is not available: {exc}") from exc


def _generate_key(cosign: str, prefix: Path) -> Path:
    env = dict(os.environ)
    env["COSIGN_PASSWORD"] = KEY_PASSWORD
    result = _run([cosign, "generate-key-pair", "--output-key-prefix", str(prefix)], env=env)
    private = prefix.with_suffix(".key")
    if result.returncode != 0 or not private.is_file() or not prefix.with_suffix(".pub").is_file():
        raise DemoError(f"cosign generate-key-pair failed: {result.stderr.strip()}")
    return private


def _has_signing_config(cosign: str) -> bool:
    """cosign 3.x replaced ``--tlog-upload=false`` with ``signing-config``."""
    return _run([cosign, "signing-config", "create", "--help"]).returncode == 0


def _sign_file(cosign: str, key: Path, payload: Path, bundle: Path, *, modern: bool) -> None:
    """Sign ``payload`` offline; mirror the CI signing flow with no tlog."""
    env = dict(os.environ)
    env["COSIGN_PASSWORD"] = KEY_PASSWORD
    argv = [cosign, "sign-blob", "--key", str(key), "--yes", "--bundle", str(bundle)]
    with tempfile.TemporaryDirectory() as tmp:
        if modern:
            # Every transparency-log service disabled in a signing config:
            # nothing is published, and the gate verifies with
            # --insecure-ignore-tlog, so no log entry is needed.
            signing_config = Path(tmp) / "signing-config.json"
            config_result = _run(
                [
                    cosign, "signing-config", "create",
                    "--no-default-fulcio", "--no-default-oidc", "--no-default-rekor",
                    "--no-default-tsa", "--out", str(signing_config),
                ]
            )
            if config_result.returncode != 0 or not signing_config.is_file():
                raise DemoError(f"cosign signing-config create failed: {config_result.stderr.strip()}")
            argv += ["--signing-config", str(signing_config)]
        else:
            # cosign 2.x: the flag the 3.x line removed.
            argv += ["--tlog-upload=false"]
        result = _run([*argv, str(payload)], env=env)
        if result.returncode != 0 or not bundle.is_file():
            raise DemoError(f"cosign sign-blob failed for {payload.name}: {result.stderr.strip()}")


def _cosign_version(cosign: str) -> str:
    """The ``GitVersion`` line; recorded because a v3-signed bundle does not
    verify under a cosign v2 verifier (the ECDSA encoding changed)."""
    result = _run([cosign, "version"])
    for line in (result.stdout or "").splitlines():
        if line.startswith("GitVersion:"):
            return line.split(":", 1)[1].strip()
    return "unknown"


def _file_digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _demo_sha(label: str) -> str:
    return hashlib.sha256(f"change-harness-demo:{label}".encode()).hexdigest()


def _write_json(path: Path, document: dict) -> None:
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def lightweight_policy(now: datetime, evidence_pub_digest: str, permit_pub_digest: str) -> dict:
    """A frozen ``lightweight-policy/v0.1`` anchor in the template's shape."""
    return {
        "schema": "change-harness/lightweight-policy/v0.1",
        "epoch": 1,
        "root_fingerprint": "DEMO-NO-ROOT-KEY (see examples/offline-receipt/README.md)",
        "valid_from": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "valid_until": (now + timedelta(days=3650)).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "reuse": {"repository": REPO_SLUG, "ref": "demo"},
        "apps": {
            "adjudicator": {"app_id": 0, "installation_id": 0},
            "merger": {"app_id": 0, "installation_id": 0},
        },
        "evidence": {"public_key": EVIDENCE_PUB_NAME, "digest": evidence_pub_digest},
        "permit": {"public_key": PERMIT_PUB_NAME, "digest": permit_pub_digest},
        "constraints": {"max_permit_ttl_seconds": 600},
        "external_tests": [],
        "boundary_allowlist": [],
    }


def evidence_bundle(now: datetime, gate_digest: str) -> dict:
    """A synthetic R0 bundle that carries every field the verifier binds."""
    stamp = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    head_sha = _demo_sha("head")
    return {
        "schema": "change-harness/evidence-bundle/v0.1",
        "bundle_id": "demo-bundle-0001",
        "repo": REPO_SLUG,
        "change_id": "1",
        "contract_digest": "sha256:" + _demo_sha("contract"),
        "nonce": secrets.token_hex(8),
        "subject": {
            "base_sha": _demo_sha("base"),
            "head_sha": head_sha,
            "tree_sha": _demo_sha("tree"),
            "patch_digest": "sha256:" + _demo_sha("patch"),
        },
        "policy": {"bundle_digest": gate_digest, "engine_version": "demo", "risk_class": "R0"},
        "producer": {"seat": "demo_author", "principal": "agent:demo", "vendor": "demo", "model": "demo", "framework": "demo"},
        "verifier": {"id": "demo-verifier", "version": "0", "kind": "demo", "independence": "demo"},
        "execution": {
            "runner_id": "demo-runner",
            "started_at": stamp,
            "ended_at": stamp,
            "commands": [{"argv": ["python3", "examples/offline-receipt/make_demo.py"], "exit_code": 0}],
        },
        "ci_oidc": {
            "issuer": OIDC_ISSUER,
            "subject": f"repo:{REPO_SLUG}:workflow_run:verdict.yml:ref:refs/heads/main",
            "repo_id": "demo",
            "run_id": "demo",
            "attempt": 1,
            "workflow_ref": f"{REPO_SLUG}/{WORKFLOW_PATH}@refs/heads/main",
            "ref": "refs/heads/main",
            "sha": head_sha,
            "repository": REPO_SLUG,
            "event_name": "workflow_run",
            "verified": True,
        },
        "gate_verdict": {"verdict": "PASS", "computed_at": stamp},
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "collected": 1,
            "passed": 1,
            "failed": 0,
            "skipped": 0,
            "skipped_ids": [],
            "test_files_changed": False,
        },
        "verdict": "PASS",
        "signatures": [],
        "created_at": stamp,
        "demo": {
            "synthetic": True,
            "ci_oidc": "synthesized verified shape; no GitHub token was exchanged",
            "tests": "one placeholder case; no test was executed",
            "note": "built by examples/offline-receipt/make_demo.py to demonstrate ch verify",
        },
    }


def _issue_permit(out: Path, gate_digest: str) -> None:
    """Issue the permit with the real issuer, bound to the frozen anchor."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_REPO / "src")
    empty_revocations = digest({"revoked": []})
    result = subprocess.run(
        [
            sys.executable, "-P", str(_REPO / "scripts" / "permit_issue.py"),
            "--bundle", str(out / BUNDLE_NAME),
            "--out", str(out / PERMIT_NAME),
            "--trust-policy", str(out / POLICY_NAME),
            "--epoch", "1",
            "--gate-digest", gate_digest,
            "--revocation-digest", empty_revocations,
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        timeout=COSIGN_TIMEOUT_SECONDS,
    )
    if result.returncode != 0 or not (out / PERMIT_NAME).is_file():
        raise DemoError(f"permit_issue.py refused the bundle: {(result.stdout or result.stderr).strip()[:600]}")


def build(out: Path, *, cosign: str, keep_keys: bool) -> dict:
    taken = [name for name in (*_OUTPUT_FILES, DIGESTS_NAME, KEYS_DIRNAME) if (out / name).exists()]
    if taken:
        raise DemoError(f"refusing to overwrite an existing receipt file: {', '.join(taken)} in {out}")
    now = datetime.now(UTC)
    modern = _has_signing_config(cosign)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        # Keys first: an unusable cosign fails here, before anything is written.
        evidence_key = _generate_key(cosign, scratch / EVIDENCE_KEY)
        permit_key = _generate_key(cosign, scratch / PERMIT_KEY)
        out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(scratch / f"{EVIDENCE_KEY}.pub", out / EVIDENCE_PUB_NAME)
        shutil.copyfile(scratch / f"{PERMIT_KEY}.pub", out / PERMIT_PUB_NAME)
        if keep_keys:
            (out / KEYS_DIRNAME).mkdir()
            shutil.copyfile(evidence_key, out / KEYS_DIRNAME / f"{EVIDENCE_KEY}.key")
            shutil.copyfile(permit_key, out / KEYS_DIRNAME / f"{PERMIT_KEY}.key")

        _write_json(out / POLICY_NAME, lightweight_policy(now, public_key_digest(out / EVIDENCE_PUB_NAME), public_key_digest(out / PERMIT_PUB_NAME)))
        gate_digest = _file_digest(out / POLICY_NAME)
        _write_json(out / BUNDLE_NAME, evidence_bundle(now, gate_digest))
        _issue_permit(out, gate_digest)
        _sign_file(cosign, evidence_key, out / BUNDLE_NAME, out / EVIDENCE_SIG_NAME, modern=modern)
        _sign_file(cosign, permit_key, out / PERMIT_NAME, out / PERMIT_SIG_NAME, modern=modern)

    digests = {
        "generated_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "cosign": _cosign_version(cosign),
        "lightweight_policy_digest": _file_digest(out / POLICY_NAME),
        "evidence": {
            "public_key": EVIDENCE_PUB_NAME,
            "public_key_digest": public_key_digest(out / EVIDENCE_PUB_NAME),
            "signature_bundle": EVIDENCE_SIG_NAME,
        },
        "permit": {
            "public_key": PERMIT_PUB_NAME,
            "public_key_digest": public_key_digest(out / PERMIT_PUB_NAME),
            "signature_bundle": PERMIT_SIG_NAME,
        },
        "files": {name: _file_digest(out / name) for name in _OUTPUT_FILES},
    }
    _write_json(out / DIGESTS_NAME, digests)
    return digests


def print_commands(out: Path, digests: dict) -> None:
    common = [
        f"--bundle {out / BUNDLE_NAME}",
        f"--permit {out / PERMIT_NAME}",
        f"--lightweight-policy {out / POLICY_NAME}",
    ]
    signed = [
        *common,
        f"--signature-bundle {out / EVIDENCE_SIG_NAME}",
        f"--public-key {out / EVIDENCE_PUB_NAME}",
        f"--public-key-digest {digests['evidence']['public_key_digest']}",
        f"--permit-signature-bundle {out / PERMIT_SIG_NAME}",
        f"--permit-public-key {out / PERMIT_PUB_NAME}",
        f"--permit-public-key-digest {digests['permit']['public_key_digest']}",
    ]
    print("Receipt written. Every command below is read-only.")
    print()
    print("# 1. Documents and anchor agree, but nobody has proven a signature: INCOMPLETE (exit 3)")
    print("ch verify " + " ".join(common))
    print()
    print("# 2. Signatures verify; PASS but not yet consumed: exit 4")
    print("ch verify " + " ".join(signed))
    print()
    print("# 3. Consume it once through a local ledger: exit 0; again: REFUSED")
    print(f"ch consume {' '.join(signed)} --ledger-dir {out / 'ledger'} --request-id demo-1")
    print(f"ch consume {' '.join(signed)} --ledger-dir {out / 'ledger'} --request-id demo-2")
    print()
    print("# 4. Tamper with one byte of the bundle and verify again: FAIL (exit 1)")
    print(f"sed 's/\"passed\": 1/\"passed\": 0/' {out / BUNDLE_NAME} > /tmp/tampered.bundle.json")
    print(f"ch verify {' '.join(signed).replace(str(out / BUNDLE_NAME), '/tmp/tampered.bundle.json')}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="make_demo")
    parser.add_argument("--out", required=True, type=Path, help="directory to write the receipt into (existing receipt files are never overwritten)")
    parser.add_argument("--cosign", default="cosign")
    parser.add_argument("--keep-keys", action="store_true", help="also copy the throwaway private keys into <out>/keys/")
    args = parser.parse_args(argv)
    try:
        digests = build(args.out, cosign=args.cosign, keep_keys=args.keep_keys)
    except DemoError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps({"ok": True, "out": str(args.out), "permit_public_key_digest": digests["permit"]["public_key_digest"]}, indent=2))
    print_commands(args.out, digests)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
