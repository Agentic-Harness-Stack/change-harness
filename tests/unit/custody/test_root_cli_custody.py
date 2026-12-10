"""Local root-key custody wired into ``ch root`` (keygen, sign-doc, verify-doc).

Every secret here is generated into a ``TemporaryDirectory`` and the passphrase
comes from an environment variable, so no test can prompt, and no test prints a
private key. The assertions cover the CLI contract: JSON never carries private
material, an existing key or signature is refused without ``--force``, a
symlink is never written through, a wrong passphrase fails closed, and
``verify-doc`` is three-valued on the process exit code (0/1/2).
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(repo_root() / "src"))

from change_harness import cli, root_custody  # noqa: E402
from change_harness.root_custody import EncryptedFileStore  # noqa: E402

HAVE_NACL = root_custody.HAVE_NACL
PASSPHRASE_ENV = "CHANGE_HARNESS_TEST_ROOT_PASSPHRASE"
PASSPHRASE = "correct horse battery staple"
WRONG_PASSPHRASE = "incorrect horse battery staple"
DOCUMENT = {"schema": "change-harness/trust-policy/v0.1", "root": "root:alice"}


def write_document(path: Path, payload: dict | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload or DOCUMENT, indent=2), encoding="utf-8")
    return path


@unittest.skipUnless(HAVE_NACL, "PyNaCl is an optional signer dependency")
class RootCustodyCliCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.key_path = self.root / "root.key"
        self.document = write_document(self.root / "trust-policy.json")
        self.env = mock.patch.dict(
            os.environ, {PASSPHRASE_ENV: PASSPHRASE}, clear=False
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def keygen(self, *extra: str) -> tuple[int, str, str]:
        return self.run_cli(
            [
                "root",
                "keygen",
                "--store",
                "file",
                "--path",
                str(self.key_path),
                "--passphrase-env",
                PASSPHRASE_ENV,
                *extra,
            ]
        )

    def sign_doc(self, *extra: str) -> tuple[int, str, str]:
        # ADR 0006: sign-doc is an interactive ceremony. A real terminal is
        # simulated with a yes on stdin plus isatty() forced True; a test that
        # wants the refusal path overrides isatty instead.
        with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch.object(
            sys.stdin, "readline", return_value="y\n"
        ):
            return self.run_cli(
                [
                    "root",
                    "sign-doc",
                    "--store",
                    "file",
                    "--path",
                    str(self.key_path),
                    "--passphrase-env",
                    PASSPHRASE_ENV,
                    "--document",
                    str(self.document),
                    *extra,
                ]
            )

    def test_sign_doc_refuses_without_a_terminal(self) -> None:
        # Non-interactive callers (agents, scripts with the env var exported)
        # must not be able to mint a root signature: the human gate is the
        # decision, not the passphrase presence.
        with mock.patch.object(sys.stdin, "isatty", return_value=False):
            code, out, err = self.run_cli(
                [
                    "root",
                    "sign-doc",
                    "--store",
                    "file",
                    "--path",
                    str(self.key_path),
                    "--passphrase-env",
                    PASSPHRASE_ENV,
                    "--document",
                    str(self.document),
                ]
            )
        self.assertEqual(code, 3)  # VERDICT_UNAVAILABLE, same code as `root sign`
        self.assertIn("not a terminal", err)
        self.assertEqual(out, "")
        self.assertNotIn(PASSPHRASE, err)

    def test_sign_doc_refuses_when_the_answer_is_not_yes(self) -> None:
        # The prompt is [y/N]: a bare newline and an explicit n must both stop.
        # Asking for consent and then signing anyway would be a gate in name only.
        for answer in ("n\n", "\n", "no\n"):
            with self.subTest(answer=answer):
                out_path = self.root / "sig-should-not-exist.json"
                with mock.patch.object(
                    sys.stdin, "isatty", return_value=True
                ), mock.patch.object(sys.stdin, "readline", return_value=answer):
                    code, out, err = self.run_cli(
                        [
                            "root",
                            "sign-doc",
                            "--store",
                            "file",
                            "--path",
                            str(self.key_path),
                            "--passphrase-env",
                            PASSPHRASE_ENV,
                            "--document",
                            str(self.document),
                            "--out",
                            str(out_path),
                        ]
                    )
                self.assertEqual(code, 3)
                self.assertIn("no confirmation", err)
                # stdout holds only the prompt: no signature, digest or key.
                for field in ("signature", "digest", "public_key", "fingerprint"):
                    self.assertNotIn(field, out)
                self.assertFalse(out_path.exists())

    def verify_doc(
        self, public_key: str, signature: Path, *extra: str
    ) -> tuple[int, str, str]:
        return self.run_cli(
            [
                "root",
                "verify-doc",
                "--public-key",
                public_key,
                "--document",
                str(self.document),
                "--signature",
                str(signature),
                *extra,
            ]
        )

    def load_stored_key(self, path: Path | None = None):
        return EncryptedFileStore(path or self.key_path, PASSPHRASE).load()


class _FakeKeyring:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, account: str, value: str) -> None:
        self.values[(service, account)] = value

    def get_password(self, service: str, account: str) -> str | None:
        return self.values.get((service, account))

    def delete_password(self, service: str, account: str) -> None:
        del self.values[(service, account)]


class KeygenTests(RootCustodyCliCase):
    def test_keygen_prints_public_identity_only(self) -> None:
        code, out, err = self.keygen()
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        for field in ("public_key", "key_id", "fingerprint", "store"):
            self.assertIn(field, payload)
        self.assertEqual(payload["store"], "file")
        self.assertEqual(payload["key_id"], payload["fingerprint"])
        self.assertEqual(
            payload["key_id"],
            root_custody.key_id_for_public_key(payload["public_key"]),
        )
        self.assertTrue(self.key_path.is_file())

        key = self.load_stored_key()
        private_b64 = base64.b64encode(key._private_bytes).decode("ascii")
        self.assertNotIn(private_b64, out)
        self.assertNotIn(key._private_bytes.hex(), out)
        self.assertNotIn("private_key", out)
        self.assertNotIn("private", out.lower())

        stored = self.key_path.read_text(encoding="utf-8")
        self.assertNotIn(private_b64, stored)
        self.assertNotIn("private_key", stored)

    def test_existing_key_is_refused_without_force(self) -> None:
        self.assertEqual(self.keygen()[0], 0)
        first = self.load_stored_key().key_id

        code, _out, err = self.keygen()
        self.assertEqual(code, 2)
        self.assertIn("already exists", err)
        self.assertIn("--force", err)
        self.assertEqual(self.load_stored_key().key_id, first)

    def test_keygen_succeeds_where_fchmod_is_unavailable(self) -> None:
        # Windows Python has no ``os.fchmod``: the root key file must still be
        # written. Deleting the attribute (rather than branching on the host
        # OS) reproduces that environment on any platform, so this test fails
        # on the old ``os.fchmod(descriptor, 0o600)`` line everywhere, not just
        # on a Windows runner.
        self.assertTrue(hasattr(os, "fchmod") or os.name == "nt")
        real_fchmod = getattr(os, "fchmod", None)
        if real_fchmod is not None:
            self.addCleanup(setattr, os, "fchmod", real_fchmod)
            del os.fchmod
        try:
            code, out, err = self.keygen()
            self.assertEqual(code, 0, err)
            self.assertTrue(self.key_path.is_file())
            self.assertEqual(json.loads(out)["store"], "file")
            self.load_stored_key()
        finally:
            if real_fchmod is not None:
                os.fchmod = real_fchmod

    def test_force_replaces_the_existing_key(self) -> None:
        self.assertEqual(self.keygen()[0], 0)
        first = self.load_stored_key().key_id
        code, out, err = self.keygen("--force")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["store"], "file")
        self.assertNotEqual(self.load_stored_key().key_id, first)

    def test_missing_passphrase_environment_fails_closed(self) -> None:
        with mock.patch.dict(os.environ, {PASSPHRASE_ENV: ""}, clear=False):
            code, _out, err = self.keygen()
        self.assertEqual(code, 2)
        self.assertIn(PASSPHRASE_ENV, err)
        self.assertIn("not set", err)
        self.assertFalse(self.key_path.exists())
        self.assertNotIn(PASSPHRASE, err)

    def test_missing_path_for_file_store_is_a_usage_error(self) -> None:
        code, _out, err = self.run_cli(
            ["root", "keygen", "--store", "file", "--passphrase-env", PASSPHRASE_ENV]
        )
        self.assertEqual(code, 2)
        self.assertIn("--path", err)

    def test_keygen_refuses_a_symlink_store_path(self) -> None:
        real = self.root / "real.key"
        real.write_text("not a root key\n", encoding="utf-8")
        link = self.root / "link.key"
        os.symlink(real, link)

        code, _out, err = self.run_cli(
            [
                "root",
                "keygen",
                "--store",
                "file",
                "--path",
                str(link),
                "--passphrase-env",
                PASSPHRASE_ENV,
            ]
        )
        self.assertEqual(code, 2)
        self.assertIn("symlink", err)
        self.assertEqual(real.read_text(encoding="utf-8"), "not a root key\n")

    def test_keychain_without_backend_exits_2_with_install_hint(self) -> None:
        with mock.patch.dict(sys.modules, {"keyring": None}):
            code, _out, err = self.run_cli(["root", "keygen", "--store", "keychain"])
        self.assertEqual(code, 2)
        self.assertIn("keyring", err)
        self.assertIn("pip install", err)
        self.assertNotIn("Traceback", err)


class KeychainCliTests(RootCustodyCliCase):
    def test_keychain_keygen_sign_and_verify_roundtrip(self) -> None:
        fake = _FakeKeyring()
        store = ["--store", "keychain", "--service", "test-service", "--account", "root"]
        with mock.patch.dict(sys.modules, {"keyring": fake}):
            code, out, err = self.run_cli(["root", "keygen", *store])
            self.assertEqual(code, 0, err)
            keygen = json.loads(out)
            self.assertEqual(keygen["store"], "keychain")
            self.assertEqual(keygen["service"], "test-service")
            self.assertEqual(keygen["account"], "root")
            self.assertNotIn("path", keygen)

            code, out, err = self.run_cli(
                ["root", "keygen", *store]
            )
            self.assertEqual(code, 2)
            self.assertIn("already exists", err)

            code, out, err = self.run_cli(
                ["root", "keygen", *store, "--force"]
            )
            self.assertEqual(code, 0, err)
            public_key = json.loads(out)["public_key"]

            signature_path = self.root / "sig.json"
            with mock.patch.object(
                sys.stdin, "isatty", return_value=True
            ), mock.patch.object(sys.stdin, "readline", return_value="y\n"):
                code, out, err = self.run_cli(
                    [
                        "root",
                        "sign-doc",
                        *store,
                        "--document",
                        str(self.document),
                        "--out",
                        str(signature_path),
                    ]
                )
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["public_key"], public_key)

            code, out, err = self.verify_doc(public_key, signature_path)
            self.assertEqual(code, 0, err)
            self.assertIs(json.loads(out)["valid"], True)

        private_documents = list(fake.values.values())
        self.assertTrue(private_documents)
        self.assertIn("private_key", private_documents[0])


class SignAndVerifyDocTests(RootCustodyCliCase):
    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.keygen()[0], 0)
        self.public_key = self.load_stored_key().public_key_b64

    def test_sign_and_verify_roundtrip_with_out_file(self) -> None:
        signature_path = self.root / "trust-policy.sig.json"
        code, out, err = self.sign_doc("--out", str(signature_path))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        for field in ("signature", "digest", "public_key", "key_id"):
            self.assertIn(field, payload)
        self.assertEqual(payload["public_key"], self.public_key)
        self.assertEqual(payload["digest"], json.loads(signature_path.read_text())["digest"])
        self.assertTrue(payload["digest"].startswith("sha256:"))

        code, verdict_out, err = self.verify_doc(self.public_key, signature_path)
        self.assertEqual(code, 0, err)
        verdict = json.loads(verdict_out)
        self.assertIs(verdict["valid"], True)
        self.assertEqual(verdict["digest"], payload["digest"])

    def test_signing_never_leaks_the_private_key(self) -> None:
        code, out, err = self.sign_doc()
        self.assertEqual(code, 0, err)
        key = self.load_stored_key()
        private_b64 = base64.b64encode(key._private_bytes).decode("ascii")
        self.assertNotIn(private_b64, out)
        self.assertNotIn(private_b64, err)
        self.assertNotIn(key._private_bytes.hex(), out)
        self.assertNotIn("private", out.lower())

    def test_canonical_bytes_survive_reformatting_but_not_content_change(self) -> None:
        signature_path = self.root / "sig.json"
        self.assertEqual(self.sign_doc("--out", str(signature_path))[0], 0)

        self.document.write_text(
            '{"root": "root:alice", "schema": "change-harness/trust-policy/v0.1"}\n',
            encoding="utf-8",
        )
        self.assertEqual(self.verify_doc(self.public_key, signature_path)[0], 0)

        write_document(self.document, {**DOCUMENT, "root": "root:mallory"})
        code, out, _err = self.verify_doc(self.public_key, signature_path)
        self.assertEqual(code, 1)
        self.assertIs(json.loads(out)["valid"], False)

    def test_wrong_public_key_is_invalid(self) -> None:
        other = self.root / "other.key"
        code, _out, err = self.run_cli(
            [
                "root",
                "keygen",
                "--store",
                "file",
                "--path",
                str(other),
                "--passphrase-env",
                PASSPHRASE_ENV,
            ]
        )
        self.assertEqual(code, 0, err)
        other_public = self.load_stored_key(other).public_key_b64

        signature_path = self.root / "sig.json"
        self.assertEqual(self.sign_doc("--out", str(signature_path))[0], 0)
        code, out, _err = self.verify_doc(other_public, signature_path)
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertIs(payload["valid"], False)
        self.assertIn("different public key", payload["detail"])

    def test_tampered_signature_envelope_is_invalid(self) -> None:
        signature_path = self.root / "sig.json"
        self.assertEqual(self.sign_doc("--out", str(signature_path))[0], 0)
        envelope = json.loads(signature_path.read_text(encoding="utf-8"))
        envelope["digest"] = "sha256:" + "0" * 64
        signature_path.write_text(json.dumps(envelope), encoding="utf-8")

        code, out, _err = self.verify_doc(self.public_key, signature_path)
        self.assertEqual(code, 1)
        self.assertIn("does not match the signed", json.loads(out)["detail"])

    def test_raw_base64_signature_file_and_literal_public_key(self) -> None:
        signature_path = self.root / "sig.json"
        self.assertEqual(self.sign_doc("--out", str(signature_path))[0], 0)
        signature = json.loads(signature_path.read_text(encoding="utf-8"))["signature"]
        raw = self.root / "sig.b64"
        raw.write_text(signature + "\n", encoding="utf-8")

        code, out, err = self.verify_doc(self.public_key, raw)
        self.assertEqual(code, 0, err)
        self.assertIs(json.loads(out)["valid"], True)

    def test_literal_base64_signature_is_accepted(self) -> None:
        signature_path = self.root / "sig.json"
        self.assertEqual(self.sign_doc("--out", str(signature_path))[0], 0)
        signature = json.loads(signature_path.read_text(encoding="utf-8"))["signature"]

        code, out, err = self.run_cli(
            [
                "root",
                "verify-doc",
                "--public-key",
                self.public_key,
                "--document",
                str(self.document),
                "--signature",
                signature,
            ]
        )
        self.assertEqual(code, 0, err)
        self.assertIs(json.loads(out)["valid"], True)

    def test_keygen_json_can_be_the_public_key_input(self) -> None:
        keygen_path = self.root / "keygen.json"
        code, out, err = self.keygen("--force")
        self.assertEqual(code, 0, err)
        keygen_path.write_text(out, encoding="utf-8")
        self.public_key = self.load_stored_key().public_key_b64
        signature_path = self.root / "sig.json"
        self.assertEqual(self.sign_doc("--out", str(signature_path))[0], 0)
        code, _out, err = self.verify_doc(str(keygen_path), signature_path)
        self.assertEqual(code, 0, err)

    def test_existing_out_requires_force(self) -> None:
        signature_path = self.root / "sig.json"
        self.assertEqual(self.sign_doc("--out", str(signature_path))[0], 0)
        first = signature_path.read_text(encoding="utf-8")

        write_document(self.document, {**DOCUMENT, "epoch": 2})
        code, _out, err = self.sign_doc("--out", str(signature_path))
        self.assertEqual(code, 2)
        self.assertIn("--force", err)
        self.assertEqual(signature_path.read_text(encoding="utf-8"), first)

        code, out, err = self.sign_doc("--out", str(signature_path), "--force")
        self.assertEqual(code, 0, err)
        self.assertNotEqual(signature_path.read_text(encoding="utf-8"), first)
        self.assertEqual(
            json.loads(out)["digest"],
            json.loads(signature_path.read_text(encoding="utf-8"))["digest"],
        )

    def test_out_symlink_is_refused_even_with_force(self) -> None:
        real = self.root / "real.sig.json"
        real.write_text("keep me\n", encoding="utf-8")
        link = self.root / "link.sig.json"
        os.symlink(real, link)

        for extra in ((), ("--force",)):
            code, _out, err = self.sign_doc("--out", str(link), *extra)
            self.assertEqual(code, 2)
            self.assertIn("symlink", err)
            self.assertEqual(real.read_text(encoding="utf-8"), "keep me\n")

    def test_out_cannot_replace_the_document(self) -> None:
        before = self.document.read_bytes()
        code, _out, err = self.sign_doc("--out", str(self.document), "--force")
        self.assertEqual(code, 2)
        self.assertIn("overwrite the document", err)
        self.assertEqual(self.document.read_bytes(), before)

    def test_wrong_passphrase_fails_closed_and_writes_nothing(self) -> None:
        signature_path = self.root / "sig.json"
        with mock.patch.dict(os.environ, {PASSPHRASE_ENV: WRONG_PASSPHRASE}, clear=False):
            code, _out, err = self.sign_doc("--out", str(signature_path))
        self.assertEqual(code, 2)
        self.assertIn("could not be authenticated", err)
        self.assertNotIn(WRONG_PASSPHRASE, err)
        self.assertNotIn(PASSPHRASE, err)
        self.assertFalse(signature_path.exists())

    def test_missing_signature_argument_is_usage_exit_2(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_cli(
                [
                    "root",
                    "verify-doc",
                    "--public-key",
                    self.public_key,
                    "--document",
                    str(self.document),
                ]
            )
        self.assertEqual(caught.exception.code, 2)

    def test_missing_signature_file_is_usage_exit_2(self) -> None:
        code, out, err = self.verify_doc(
            self.public_key, self.root / "absent.json"
        )
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("error:", err)


class LocalRootSigningTests(RootCustodyCliCase):
    """Local-key signing for the two documents that do not use sign-doc."""

    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.keygen()[0], 0)
        self.public_key = self.load_stored_key().public_key_b64
        self.registry = self.root / "seat-registry.candidate.json"
        self.registry.write_text(
            json.dumps(
                {
                    "schema": "change-harness/seat-registry/v0.1",
                    "version": 1,
                    "epoch": 0,
                    "bindings": [
                        {
                            "seat": "primary_reviewer",
                            "principal": "agent:primary",
                            "vendor": "vendor-a",
                            "model_family": "model-a",
                            "framework": "framework-a",
                            "context": "context-a",
                            "key_id": "key-primary",
                        },
                        {
                            "seat": "adversarial_reviewer",
                            "principal": "agent:adversarial",
                            "vendor": "vendor-b",
                            "model_family": "model-b",
                            "framework": "framework-b",
                            "context": "context-b",
                            "key_id": "key-adversarial",
                        },
                        {
                            "seat": "contracts_reviewer",
                            "principal": "agent:contracts",
                            "vendor": "vendor-c",
                            "model_family": "model-c",
                            "framework": "framework-c",
                            "context": "context-c",
                            "key_id": "key-contracts",
                        },
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def sign_registry(self, out: Path, *extra: str) -> tuple[int, str, str]:
        with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch.object(
            sys.stdin, "readline", return_value="y\n"
        ):
            return self.run_cli(
                [
                    "root",
                    "sign-registry",
                    "--store",
                    "file",
                    "--path",
                    str(self.key_path),
                    "--passphrase-env",
                    PASSPHRASE_ENV,
                    "--registry",
                    str(self.registry),
                    "--out",
                    str(out),
                    *extra,
                ]
            )

    def sign_bundle(self, out: Path, *extra: str) -> tuple[int, str, str]:
        with mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch.object(
            sys.stdin, "readline", return_value="y\n"
        ):
            return self.run_cli(
                [
                    "root",
                    "sign-bundle",
                    "--store",
                    "file",
                    "--path",
                    str(self.key_path),
                    "--passphrase-env",
                    PASSPHRASE_ENV,
                    "--document",
                    str(self.document),
                    "--out",
                    str(out),
                    *extra,
                ]
            )

    def test_sign_registry_roundtrip(self) -> None:
        from change_harness.custody import registry as registry_mod

        out = self.root / "seat-registry.json"
        code, stdout, err = self.sign_registry(out)
        self.assertEqual(code, 0, err)
        payload = json.loads(stdout)
        self.assertEqual(payload["signature_key_id"], self.load_stored_key().key_id)
        signed = json.loads(out.read_text(encoding="utf-8"))
        self.assertIn("signature", signed)
        loaded = registry_mod.verify_registry(
            signed,
            lambda value, signature, key_id: root_custody.verify_payload(
                self.public_key, value, signature
            ),
        )
        self.assertTrue(loaded.signature_verified)
        self.assertEqual(loaded.signature_key_id, self.load_stored_key().key_id)

    def test_sign_registry_refuses_noninteractive(self) -> None:
        out = self.root / "seat-registry.json"
        with mock.patch.object(sys.stdin, "isatty", return_value=False):
            code, stdout, err = self.run_cli(
                [
                    "root",
                    "sign-registry",
                    "--store",
                    "file",
                    "--path",
                    str(self.key_path),
                    "--passphrase-env",
                    PASSPHRASE_ENV,
                    "--registry",
                    str(self.registry),
                    "--out",
                    str(out),
                ]
            )
        self.assertEqual(code, 3)
        self.assertIn("not a terminal", err)
        self.assertEqual(stdout, "")
        self.assertFalse(out.exists())

    def test_sign_registry_refuses_to_overwrite_the_candidate(self) -> None:
        before = self.registry.read_text(encoding="utf-8")
        code, _stdout, err = self.sign_registry(self.registry, "--force")
        self.assertEqual(code, 2)
        self.assertIn("overwrite the document", err)
        self.assertEqual(self.registry.read_text(encoding="utf-8"), before)

    def test_sign_bundle_writes_a_verifiable_sidecar(self) -> None:
        from change_harness import root_sign

        out = self.root / "trust-policy.bundle"
        code, stdout, err = self.sign_bundle(out)
        self.assertEqual(code, 0, err)
        payload = json.loads(stdout)
        self.assertEqual(payload["key_id"], self.load_stored_key().key_id)
        raw_bundle = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(raw_bundle["schema"], "change-harness/root-signature/v0.1")
        bundle = root_sign.parse_bundle(raw_bundle)
        self.assertEqual(bundle["document"], self.document.name)
        result = root_sign.verify_root_document(
            self.document,
            out,
            verifier=lambda value, signature: root_custody.verify_payload(
                self.public_key, value, signature
            ),
        )
        self.assertEqual(result.verdict, "ok")

    def test_sign_bundle_refuses_noninteractive(self) -> None:
        out = self.root / "trust-policy.bundle"
        with mock.patch.object(sys.stdin, "isatty", return_value=False):
            code, stdout, err = self.run_cli(
                [
                    "root",
                    "sign-bundle",
                    "--store",
                    "file",
                    "--path",
                    str(self.key_path),
                    "--passphrase-env",
                    PASSPHRASE_ENV,
                    "--document",
                    str(self.document),
                    "--out",
                    str(out),
                ]
            )
        self.assertEqual(code, 3)
        self.assertIn("not a terminal", err)
        self.assertEqual(stdout, "")
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
