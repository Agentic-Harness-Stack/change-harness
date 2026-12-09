"""Behavior tests for ``tools/trust_policy_pin.py`` (pin/rotation preparation).

The tool is exercised in-process for the build/verify contract and through its
real CLI for the preview/no-write JSON surface. Fixtures use an injected root
verifier so the suite does not need a private key or an HSM ceremony.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from change_harness.trust_policy import canonical_trust_policy_bytes

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "trust_policy_pin.py"

ROOT_PUBLIC_KEY = "root-public-key"
ROOT_FINGERPRINT = hashlib.sha256(ROOT_PUBLIC_KEY.encode("utf-8")).hexdigest()
ROOT_SIGNATURE = "root-signature"
ANCHOR_PUBLIC_KEY = "anchor-public-key"
ANCHOR_KEY_ID = "gate-key"
REPO_NAME = "acme/widgets"
TENANT = "tenant-a"
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
VALID_UNTIL = "2030-01-01T00:00:00Z"
PIN_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def load_tool():
    spec = importlib.util.spec_from_file_location(
        "trust_policy_pin_under_test", TOOL
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


tool = load_tool()


def root_verifier(payload: bytes, signature: str, public_key: str) -> bool:
    return signature == ROOT_SIGNATURE and public_key == ROOT_PUBLIC_KEY


def anchor_key(**overrides: object) -> dict[str, object]:
    key: dict[str, object] = {
        "key_id": ANCHOR_KEY_ID,
        "public_key": ANCHOR_PUBLIC_KEY,
        "epoch": 2,
        "valid_until": VALID_UNTIL,
    }
    key.update(overrides)
    return key


def policy_document(*, keys: object = None, **overrides: object) -> dict[str, object]:
    document: dict[str, object] = {
        "schema": "change-harness/publisher-trust-policy/v0.1",
        "epoch": 2,
        "epoch_floor": 2,
        "issued_at": "2026-01-01T00:00:00Z",
        "expires_at": VALID_UNTIL,
        "repo": REPO_NAME,
        "tenant": TENANT,
        "keys": [anchor_key()] if keys is None else keys,
        "root_signature": {
            "schema": "change-harness/root-signature/v0.1",
            "key_id": "root-key",
            "public_key": ROOT_PUBLIC_KEY,
            "signature": ROOT_SIGNATURE,
        },
    }
    document.update(overrides)
    return document


def canonical_policy_digest(document: object) -> str:
    body = canonical_trust_policy_bytes(document)
    return "sha256:" + hashlib.sha256(body).hexdigest()


def raw_digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def snapshot(root: Path) -> dict[str, tuple[int, str]]:
    return {
        path.relative_to(root).as_posix(): (
            path.stat().st_mtime_ns,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


class PinTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write_policy(
        self, document: object = None, *, name: str = "trust-policy.json"
    ) -> Path:
        path = self.root / name
        path.write_text(
            json.dumps(document if document is not None else policy_document(), indent=2),
            encoding="utf-8",
        )
        return path

    def build(self, path: Path, **overrides: object):
        fields: dict[str, object] = {
            "root_public_key": ROOT_PUBLIC_KEY,
            "root_fingerprint": ROOT_FINGERPRINT,
            "expected_epoch": 2,
            "repo": REPO_NAME,
            "tenant": TENANT,
            "source_digest": "",
        }
        fields.update(overrides)
        return tool.build_pin(path, **fields)  # type: ignore[arg-type]

    def rehash(self, pin):
        return replace(pin, digest=tool.canonical_pin_digest(pin))


class BuildPinTests(PinTestCase):
    def test_build_pin_is_deterministic_and_canonical(self) -> None:
        path = self.write_policy()

        first = self.build(path)
        second = self.build(path)

        self.assertEqual(first.to_dict(), second.to_dict())
        self.assertEqual(first.digest, second.digest)
        self.assertEqual(first.digest, tool.canonical_pin_digest(first))
        self.assertRegex(first.digest, PIN_DIGEST_RE)
        self.assertEqual(first.schema, tool.PIN_SCHEMA)
        self.assertEqual(first.policy_digest, canonical_policy_digest(policy_document()))
        self.assertEqual(first.source_digest, raw_digest(path.read_bytes()))
        self.assertEqual(first.expected_epoch, 2)
        self.assertEqual(first.repo, REPO_NAME)
        self.assertEqual(first.tenant, TENANT)
        self.assertEqual(first["pin_digest"], first.digest)

    def test_canonical_policy_digest_is_stable_across_signature_and_formatting(
        self,
    ) -> None:
        signed = self.write_policy()
        unsigned_document = policy_document()
        unsigned_document.pop("root_signature")
        unsigned = self.write_policy(unsigned_document, name="unsigned.json")

        signed_pin = self.build(signed)
        unsigned_pin = self.build(unsigned)

        self.assertEqual(signed_pin.policy_digest, unsigned_pin.policy_digest)
        self.assertNotEqual(signed_pin.source_digest, unsigned_pin.source_digest)

    def test_build_pin_does_not_write_or_sign(self) -> None:
        path = self.write_policy()
        before = snapshot(self.root)

        pin = self.build(path)
        tool.verify_pin(pin, path, now=NOW)

        self.assertEqual(snapshot(self.root), before)

    def test_build_pin_accepts_explicit_source_digest(self) -> None:
        path = self.write_policy()
        data = path.read_bytes()

        pin = self.build(path, source_digest=raw_digest(data))

        self.assertEqual(pin.source_digest, raw_digest(data))

    def test_build_pin_rejects_source_digest_mismatch(self) -> None:
        path = self.write_policy()

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(path, source_digest="sha256:" + "0" * 64)

        self.assertIn("source digest", str(caught.exception))

    def test_build_pin_rejects_expected_epoch_mismatch(self) -> None:
        path = self.write_policy()

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(path, expected_epoch=3)

        self.assertIn("epoch", str(caught.exception))

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(path, expected_epoch=1)

        self.assertIn("epoch", str(caught.exception))

    def test_build_pin_rejects_repo_and_tenant_mismatch(self) -> None:
        path = self.write_policy()

        with self.assertRaises(tool.TrustPolicyPinError):
            self.build(path, repo="other/repo")
        with self.assertRaises(tool.TrustPolicyPinError):
            self.build(path, tenant="tenant-b")

    def test_build_pin_rejects_epoch_below_floor(self) -> None:
        path = self.write_policy(policy_document(epoch=1, epoch_floor=2))

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(path, expected_epoch=1)

        self.assertIn("epoch floor", str(caught.exception))

    def test_build_pin_rejects_missing_policy_expiry(self) -> None:
        document = policy_document()
        document.pop("expires_at")
        path = self.write_policy(document)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(path)

        self.assertIn("expiry", str(caught.exception))

    def test_build_pin_rejects_root_fingerprint_mismatch(self) -> None:
        path = self.write_policy()

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(path, root_fingerprint="0" * 64)

        self.assertIn("fingerprint", str(caught.exception))

    def test_build_pin_rejects_private_root_material(self) -> None:
        path = self.write_policy()
        private_key = "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----"

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(path, root_public_key=private_key)

        self.assertNotIn("BEGIN PRIVATE KEY", str(caught.exception))

    def test_build_pin_rejects_path_shaped_root_key(self) -> None:
        path = self.write_policy()
        relative_key = "root/trusted-evidence.pub"
        fingerprint = hashlib.sha256(relative_key.encode("utf-8")).hexdigest()

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(
                path,
                root_public_key=relative_key,
                root_fingerprint=fingerprint,
            )

        self.assertIn("root public key", str(caught.exception))

    def test_build_pin_accepts_base64_root_key_starting_with_slash(self) -> None:
        document = policy_document()
        document.pop("root_signature")
        path = self.write_policy(document, name="unsigned.json")
        root_key = "////" + "A" * 40
        decoded = base64.b64decode(root_key, validate=True)
        fingerprint = hashlib.sha256(decoded).hexdigest()

        pin = self.build(
            path,
            root_public_key=root_key,
            root_fingerprint=fingerprint,
        )

        self.assertEqual(pin.root_public_key, root_key)
        self.assertEqual(pin.root_fingerprint, fingerprint)

    def test_build_pin_rejects_secret_and_path_policy_values(self) -> None:
        token = "ghp_" + "a" * 30
        secret_document = policy_document(deploy_token=token)
        secret_path = self.write_policy(secret_document, name="secret.json")
        path_document = policy_document(path="/home/owner/policy.json")
        traversal_path = self.write_policy(path_document, name="path.json")

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(secret_path)
        self.assertIn("secret", str(caught.exception))
        self.assertNotIn(token, str(caught.exception))

        with self.assertRaises(tool.TrustPolicyPinError):
            self.build(traversal_path)

    def test_build_pin_rejects_private_key_in_policy_key(self) -> None:
        document = policy_document(
            keys=[
                anchor_key(
                    public_key=(
                        "-----BEGIN PRIVATE KEY-----\nAAAA\n"
                        "-----END PRIVATE KEY-----"
                    )
                )
            ]
        )
        path = self.write_policy(document)

        with self.assertRaises(tool.TrustPolicyPinError):
            self.build(path)

    def test_build_pin_rejects_unsupported_schema(self) -> None:
        path = self.write_policy(policy_document(schema="unknown/schema"))

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.build(path)

        self.assertIn("schema", str(caught.exception))


class VerifyPinTests(PinTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.write_policy()
        self.pin = self.build(self.path)

    def verify(self, pin=None, policy=None, **overrides: object):
        fields: dict[str, object] = {
            "now": NOW,
            "repo": REPO_NAME,
            "tenant": TENANT,
        }
        fields.update(overrides)
        return tool.verify_pin(
            self.pin if pin is None else pin,
            self.path if policy is None else policy,
            **fields,  # type: ignore[arg-type]
        )

    def test_valid_pin_structural_preview(self) -> None:
        result = self.verify()

        self.assertTrue(result.ok)
        self.assertEqual(result.pin_digest, self.pin.digest)
        self.assertEqual(result.policy_digest, self.pin.policy_digest)
        self.assertEqual(result.epoch, 2)
        self.assertEqual(result.epoch_floor, 2)
        self.assertEqual(result.key_id, ANCHOR_KEY_ID)
        self.assertEqual(result.repo, REPO_NAME)
        self.assertEqual(result.tenant, TENANT)
        self.assertFalse(result.signature_verified)

    def test_valid_pin_with_injected_root_verifier(self) -> None:
        result = self.verify(verifier=root_verifier)

        self.assertTrue(result.signature_verified)
        self.assertEqual(result.key_id, ANCHOR_KEY_ID)

    def test_verify_accepts_policy_document_without_raw_bytes(self) -> None:
        result = self.verify(policy=policy_document())

        self.assertTrue(result.ok)

    def test_verify_accepts_json_round_tripped_pin(self) -> None:
        result = self.verify(pin=self.pin.to_json())

        self.assertTrue(result.ok)
        self.assertEqual(result.pin_digest, self.pin.digest)

    def test_pin_self_digest_mismatch_fails(self) -> None:
        stale = replace(self.pin, tenant="tenant-b")

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=stale)

        self.assertIn("pin digest", str(caught.exception))

    def test_policy_digest_mismatch_fails(self) -> None:
        bad = replace(self.pin, policy_digest="sha256:" + "0" * 64)
        bad = self.rehash(bad)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=bad)

        self.assertIn("policy digest", str(caught.exception))

    def test_source_digest_mismatch_fails(self) -> None:
        bad = replace(self.pin, source_digest="sha256:" + "1" * 64)
        bad = self.rehash(bad)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=bad)

        self.assertIn("source digest", str(caught.exception))

    def test_repo_and_tenant_mismatches_fail(self) -> None:
        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(repo="other/repo")
        self.assertIn("repo", str(caught.exception))

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(tenant="tenant-b")
        self.assertIn("tenant", str(caught.exception))

    def test_recomputed_repo_pin_mismatch_fails(self) -> None:
        bad = replace(self.pin, repo="other/repo")
        bad = self.rehash(bad)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=bad)

        self.assertIn("repo", str(caught.exception))

    def test_root_fingerprint_mismatch_fails(self) -> None:
        other_key = "other-root-key"
        other_fingerprint = hashlib.sha256(other_key.encode("utf-8")).hexdigest()
        bad = replace(
            self.pin,
            root_public_key=other_key,
            root_fingerprint=other_fingerprint,
        )
        bad = self.rehash(bad)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=bad)

        self.assertIn("root public key", str(caught.exception))

    def test_expected_epoch_mismatch_fails(self) -> None:
        bad = self.rehash(replace(self.pin, expected_epoch=3))

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=bad)

        self.assertIn("epoch", str(caught.exception))

    def test_key_epoch_below_floor_is_stale(self) -> None:
        document = policy_document(epoch_floor=1, keys=[anchor_key(epoch=1)])
        path = self.write_policy(document, name="stale-key.json")
        pin = self.build(path)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=pin, policy=path)

        self.assertIn("stale", str(caught.exception))

    def test_expired_policy_and_key_fail(self) -> None:
        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(now="2030-01-01T00:00:00Z")
        self.assertIn("expired", str(caught.exception))

        document = policy_document(
            keys=[anchor_key(valid_until="2027-01-01T00:00:00Z")]
        )
        path = self.write_policy(document, name="short-key.json")
        pin = self.build(path)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=pin, policy=path, now="2028-01-01T00:00:00Z")
        self.assertIn("expired", str(caught.exception))

    def test_not_yet_valid_policy_fails(self) -> None:
        document = policy_document(issued_at="2027-01-01T00:00:00Z")
        path = self.write_policy(document, name="future.json")
        pin = self.build(path)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=pin, policy=path)

        self.assertIn("not yet valid", str(caught.exception))

    def test_revoked_key_fails(self) -> None:
        document = policy_document(keys=[anchor_key(revoked=True)])
        path = self.write_policy(document, name="revoked.json")
        pin = self.build(path)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=pin, policy=path)

        self.assertIn("revoked", str(caught.exception))

    def test_revocation_list_by_key_id_fails(self) -> None:
        document = policy_document(revoked_key_ids=[ANCHOR_KEY_ID])
        path = self.write_policy(document, name="revoked-list.json")
        pin = self.build(path)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=pin, policy=path)

        self.assertIn("revoked", str(caught.exception))

    def test_multiple_active_keys_are_ambiguous(self) -> None:
        document = policy_document(
            keys=[
                anchor_key(),
                anchor_key(key_id="gate-key-2", public_key="anchor-public-key-2"),
            ]
        )
        path = self.write_policy(document, name="two-keys.json")
        pin = self.build(path)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=pin, policy=path)
        self.assertIn("ambiguous", str(caught.exception))

        result = self.verify(pin=pin, policy=path, key_id="gate-key-2")
        self.assertEqual(result.key_id, "gate-key-2")

    def test_self_asserted_root_key_is_rejected(self) -> None:
        document = policy_document()
        signature = dict(cast(dict[str, object], document["root_signature"]))
        signature["public_key"] = "self-asserted-root-key"
        document["root_signature"] = signature

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(policy=document)

        self.assertIn("root public key", str(caught.exception))

    def test_verify_rejects_private_secret_and_path_policy_values(self) -> None:
        token = "ghp_" + "a" * 30
        private = "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----"

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(policy=policy_document(private_key=private))
        self.assertNotIn("BEGIN PRIVATE KEY", str(caught.exception))

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(policy=policy_document(deploy_token=token))
        self.assertIn("secret", str(caught.exception))
        self.assertNotIn(token, str(caught.exception))

        with self.assertRaises(tool.TrustPolicyPinError):
            self.verify(policy=policy_document(path="/home/owner/policy.json"))

    def test_pin_mapping_unknown_or_private_fields_are_rejected(self) -> None:
        data = self.pin.to_dict()

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            tool.TrustPolicyPin.from_mapping({**data, "private_key": "abc"})
        self.assertIn("secret", str(caught.exception))

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            tool.TrustPolicyPin.from_mapping({**data, "note": "extra"})
        self.assertIn("unsupported", str(caught.exception))

    def test_verify_requires_signature_when_requested(self) -> None:
        document = policy_document()
        document.pop("root_signature")
        path = self.write_policy(document, name="unsigned.json")
        pin = self.build(path)

        with self.assertRaises(tool.TrustPolicyPinError) as caught:
            self.verify(pin=pin, policy=path, require_signature=True)

        self.assertIn("signature", str(caught.exception))


class CliTests(PinTestCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO / "src")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(
            [sys.executable, str(TOOL), *args],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def cli_args(self, path: Path, **overrides: str) -> list[str]:
        fields: dict[str, str] = {
            "--policy": str(path),
            "--root-public-key": ROOT_PUBLIC_KEY,
            "--root-fingerprint": ROOT_FINGERPRINT,
            "--expected-epoch": "2",
            "--repo": REPO_NAME,
            "--tenant": TENANT,
            "--json": "",
        }
        fields.update(overrides)
        args: list[str] = []
        for name, value in fields.items():
            args.append(name)
            if value:
                args.append(value)
        return args

    def test_cli_preview_is_json_and_read_only(self) -> None:
        path = self.write_policy()
        before = snapshot(self.root)

        completed = self.run_cli(*self.cli_args(path))

        self.assertEqual(completed.returncode, 0, completed.stderr)
        data = json.loads(completed.stdout)
        self.assertTrue(data["ok"])
        self.assertTrue(data["preview"])
        self.assertFalse(data["writes"])
        self.assertEqual(data["digest"], data["pin"]["digest"])
        self.assertRegex(data["digest"], PIN_DIGEST_RE)
        self.assertEqual(data["repo"], REPO_NAME)
        self.assertEqual(data["tenant"], TENANT)
        self.assertNotIn(str(path), completed.stdout)
        self.assertEqual(snapshot(self.root), before)

    def test_cli_fails_closed_on_mismatch(self) -> None:
        path = self.write_policy()

        completed = self.run_cli(*self.cli_args(path, **{"--repo": "other/repo"}))

        self.assertNotEqual(completed.returncode, 0)
        data = json.loads(completed.stdout)
        self.assertFalse(data["ok"])
        self.assertFalse(data["writes"])
        self.assertTrue(data["errors"])
        self.assertNotIn("Traceback", completed.stdout + completed.stderr)

    def test_cli_rejects_private_key_without_echoing_it(self) -> None:
        path = self.write_policy()
        private_key = "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----"

        completed = self.run_cli(
            *self.cli_args(path, **{"--root-public-key": private_key})
        )

        self.assertNotEqual(completed.returncode, 0)
        data = json.loads(completed.stdout)
        self.assertFalse(data["ok"])
        self.assertNotIn("BEGIN PRIVATE KEY", completed.stdout + completed.stderr)

    def test_cli_missing_required_option_fails(self) -> None:
        path = self.write_policy()
        args = self.cli_args(path)
        index = args.index("--tenant")
        del args[index : index + 2]

        completed = self.run_cli(*args)

        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("--tenant", completed.stderr)


if __name__ == "__main__":
    unittest.main()
