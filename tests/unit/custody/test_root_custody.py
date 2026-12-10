"""Custody primitives: an unencrypted private key must never touch disk."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import hashlib
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(repo_root() / "src"))

from change_harness import root_custody  # noqa: E402
from change_harness.root_custody import (  # noqa: E402
    CustodyError,
    EncryptedFileStore,
    KeychainStore,
    MemoryStore,
    RootKeyMaterial,
    generate_root_key,
    sign_payload,
    verify_payload,
)

HAVE_NACL = root_custody.HAVE_NACL
PASSPHRASE = "correct horse battery staple"
WRONG_PASSPHRASE = "incorrect horse battery staple"
PAYLOAD = b"root custody test payload\n"


class _FakeKeyring:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, account: str, value: str) -> None:
        self.values[(service, account)] = value

    def get_password(self, service: str, account: str) -> str | None:
        return self.values.get((service, account))

    def delete_password(self, service: str, account: str) -> None:
        del self.values[(service, account)]


@unittest.skipUnless(HAVE_NACL, "PyNaCl is an optional signer dependency")
class RootKeyMaterialTests(unittest.TestCase):
    def test_generate_has_public_key_and_sha256_fingerprint(self) -> None:
        key = generate_root_key()
        public = base64.b64decode(key.public_key_b64)
        self.assertEqual(len(public), 32)
        self.assertEqual(key.public_key, key.public_key_b64)
        self.assertEqual(key.key_id, hashlib.sha256(public).hexdigest())
        self.assertEqual(key.key_id, root_custody.key_id_for_public_key(key.public_key_b64))
        self.assertTrue(key.has_private_key)

    def test_sign_and_verify_roundtrip(self) -> None:
        key = generate_root_key()
        signature = sign_payload(key, PAYLOAD)
        self.assertEqual(len(base64.b64decode(signature)), 64)
        self.assertTrue(verify_payload(key.public_key_b64, PAYLOAD, signature))
        self.assertTrue(verify_payload(key.public_key_b64, PAYLOAD.decode(), signature))
        self.assertFalse(verify_payload(key.public_key_b64, PAYLOAD + b"x", signature))
        self.assertFalse(verify_payload(generate_root_key().public_key_b64, PAYLOAD, signature))
        self.assertFalse(verify_payload(key.public_key_b64, PAYLOAD, "not base64"))
        self.assertFalse(verify_payload("not base64", PAYLOAD, signature))

    def test_private_material_is_not_in_repr_or_str(self) -> None:
        key = generate_root_key()
        private = key._private_bytes
        rendered = repr(key) + str(key)
        self.assertNotIn(base64.b64encode(private).decode("ascii"), rendered)
        self.assertNotIn(private.hex(), rendered)
        self.assertNotIn("private", rendered.lower())
        self.assertFalse(hasattr(key, "private_bytes"))

    def test_public_only_material_cannot_sign(self) -> None:
        key = generate_root_key()
        public_only = RootKeyMaterial(key.public_key_b64)
        self.assertFalse(public_only.has_private_key)
        with self.assertRaises(CustodyError):
            sign_payload(public_only, PAYLOAD)


@unittest.skipUnless(HAVE_NACL, "PyNaCl is an optional signer dependency")
class EncryptedFileStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.directory = Path(self._temporary.name)
        self.path = self.directory / "root.key"

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def test_save_load_sign_verify_roundtrip(self) -> None:
        key = generate_root_key()
        store = EncryptedFileStore(self.path, PASSPHRASE)
        self.assertFalse(store.exists())
        store.save(key)
        self.assertTrue(store.exists())
        loaded = store.load()
        self.assertEqual(loaded.key_id, key.key_id)
        self.assertEqual(loaded.public_key_b64, key.public_key_b64)
        self.assertTrue(verify_payload(loaded.public_key_b64, PAYLOAD, sign_payload(loaded, PAYLOAD)))

    def test_file_is_a_versioned_scrypt_secretbox_envelope(self) -> None:
        store = EncryptedFileStore(self.path, PASSPHRASE)
        store.save(generate_root_key())
        envelope = json.loads(self.path.read_text(encoding="utf-8"))
        for field in ("version", "salt", "nonce", "ciphertext"):
            self.assertIn(field, envelope)
        self.assertEqual(envelope["version"], root_custody.STORE_VERSION)
        self.assertEqual(len(base64.b64decode(envelope["salt"])), root_custody.SALT_SIZE)
        self.assertEqual(len(base64.b64decode(envelope["nonce"])), 24)
        self.assertTrue(envelope["ciphertext"])

    def test_file_contains_no_private_key_plaintext(self) -> None:
        key = generate_root_key()
        private = key._private_bytes
        EncryptedFileStore(self.path, PASSPHRASE).save(key)
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn(base64.b64encode(private).decode("ascii"), text)
        self.assertNotIn(private.hex(), text)
        self.assertNotIn("private_key", text)

    def test_file_mode_is_0600(self) -> None:
        store = EncryptedFileStore(self.path, PASSPHRASE)
        store.save(generate_root_key())
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        os.chmod(self.path, 0o644)
        store.save(generate_root_key())
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_wrong_passphrase_is_refused_without_leaking_it(self) -> None:
        EncryptedFileStore(self.path, PASSPHRASE).save(generate_root_key())
        with self.assertRaises(CustodyError) as caught:
            EncryptedFileStore(self.path, WRONG_PASSPHRASE).load()
        message = str(caught.exception)
        self.assertNotIn(WRONG_PASSPHRASE, message)
        self.assertNotIn(PASSPHRASE, message)
        self.assertNotIn(str(self.path), message)

    def test_atomic_replace_keeps_the_previous_key_on_failure(self) -> None:
        first = generate_root_key()
        second = generate_root_key()
        store = EncryptedFileStore(self.path, PASSPHRASE)
        store.save(first)
        before = self.path.read_bytes()
        with mock.patch.object(
            root_custody.os, "replace", side_effect=OSError("replace failed")
        ):
            with self.assertRaises(CustodyError) as caught:
                store.save(second)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertNotIn("replace failed", str(caught.exception))
        self.assertNotIn(str(self.path), str(caught.exception))
        self.assertEqual(store.load().key_id, first.key_id)
        self.assertEqual(sorted(entry.name for entry in self.directory.iterdir()), ["root.key"])

    def test_atomic_replace_commits_the_new_key(self) -> None:
        first = generate_root_key()
        second = generate_root_key()
        store = EncryptedFileStore(self.path, PASSPHRASE)
        store.save(first)
        store.save(second)
        self.assertEqual(store.load().key_id, second.key_id)
        self.assertEqual(sorted(entry.name for entry in self.directory.iterdir()), ["root.key"])

    def test_symlink_path_is_refused(self) -> None:
        target = self.directory / "target.key"
        target.write_bytes(b"not a root key\n")
        link = self.directory / "link.key"
        os.symlink(target, link)
        store = EncryptedFileStore(link, PASSPHRASE)
        key = generate_root_key()
        for operation in (store.load, store.delete, lambda: store.save(key), store.exists):
            with self.assertRaises(CustodyError) as caught:
                operation()
            self.assertIn("symlink", str(caught.exception))
            self.assertNotIn(str(link), str(caught.exception))

    def test_broken_symlink_is_refused(self) -> None:
        link = self.directory / "link.key"
        os.symlink(self.directory / "missing.key", link)
        store = EncryptedFileStore(link, PASSPHRASE)
        self.assertFalse(link.exists())
        with self.assertRaises(CustodyError):
            store.load()
        with self.assertRaises(CustodyError):
            store.save(generate_root_key())

    def test_non_regular_path_is_refused(self) -> None:
        directory = self.directory / "as-directory"
        directory.mkdir()
        store = EncryptedFileStore(directory, PASSPHRASE)
        with self.assertRaises(CustodyError):
            store.load()
        with self.assertRaises(CustodyError):
            store.save(generate_root_key())

    def test_missing_file_operations(self) -> None:
        store = EncryptedFileStore(self.path, PASSPHRASE)
        self.assertFalse(store.exists())
        with self.assertRaises(CustodyError):
            store.load()
        store.delete()
        self.assertFalse(store.exists())

    def test_delete_removes_the_file(self) -> None:
        store = EncryptedFileStore(self.path, PASSPHRASE)
        store.save(generate_root_key())
        store.delete()
        self.assertFalse(store.exists())


@unittest.skipUnless(HAVE_NACL, "PyNaCl is an optional signer dependency")
class MemoryStoreTests(unittest.TestCase):
    def test_roundtrip_and_delete(self) -> None:
        key = generate_root_key()
        store = MemoryStore()
        self.assertFalse(store.exists())
        with self.assertRaises(CustodyError):
            store.load()
        store.save(key)
        self.assertTrue(store.exists())
        loaded = store.load()
        self.assertEqual(loaded.key_id, key.key_id)
        self.assertTrue(verify_payload(loaded.public_key_b64, PAYLOAD, sign_payload(loaded, PAYLOAD)))
        store.delete()
        self.assertFalse(store.exists())


class KeychainStoreTests(unittest.TestCase):
    def test_missing_keyring_raises_a_clear_custody_error(self) -> None:
        with mock.patch.dict(sys.modules, {"keyring": None}):
            with self.assertRaises(CustodyError) as caught:
                KeychainStore("change-harness-test", "root")
        message = str(caught.exception)
        self.assertIn("keyring", message)
        self.assertIn("pip install", message)
        self.assertNotIn(os.getcwd(), message)

    @unittest.skipUnless(HAVE_NACL, "PyNaCl is an optional signer dependency")
    def test_injected_keyring_roundtrip(self) -> None:
        fake = _FakeKeyring()
        store = KeychainStore("change-harness-test", "root", keyring_module=fake)
        key = generate_root_key()
        self.assertFalse(store.exists())
        store.save(key)
        self.assertTrue(store.exists())
        loaded = store.load()
        self.assertEqual(loaded.key_id, key.key_id)
        self.assertTrue(verify_payload(loaded.public_key_b64, PAYLOAD, sign_payload(loaded, PAYLOAD)))
        store.delete()
        self.assertFalse(store.exists())

    def test_store_repr_does_not_include_secrets(self) -> None:
        fake = _FakeKeyring()
        store = KeychainStore("change-harness-test", "root", keyring_module=fake)
        self.assertNotIn(PASSPHRASE, repr(store))
        file_store = EncryptedFileStore("root.key", PASSPHRASE)
        self.assertNotIn(PASSPHRASE, repr(file_store))
        self.assertEqual(repr(MemoryStore()), "MemoryStore()")


if __name__ == "__main__":
    unittest.main()
