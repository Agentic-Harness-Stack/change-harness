"""Local custody primitives for a consumer root key.

The root private key is generated, stored, and used locally. It never appears
in a bundle, an error message, or a ``repr``. Storage backends share one small
interface: :class:`EncryptedFileStore` for an offline machine,
:class:`KeychainStore` for an OS keychain that is present, and
:class:`MemoryStore` for tests.

PyNaCl is optional. Importing this module works without it; every operation
that needs cryptography raises :class:`CustodyError` with an install hint.
``keyring`` is likewise optional and is never a hard dependency.
"""

from __future__ import annotations

import base64
import binascii
import errno
import hashlib
import json
import os
import secrets
import stat
import tempfile
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

try:
    import nacl.exceptions
    import nacl.pwhash
    import nacl.secret
    import nacl.signing

    HAVE_NACL = True
except ImportError:
    HAVE_NACL = False

STORE_VERSION = 1
SALT_SIZE = 32
_PRIVATE_KEY_SIZES = frozenset({32, 64})
_NACL_INSTALL_HINT = (
    "PyNaCl is required for local root-key custody; install it with "
    "`pip install 'change-harness[bootstrap]'` or `pip install 'PyNaCl>=1.5'`"
)
_KEYRING_INSTALL_HINT = (
    "the optional keyring package is not installed; install it with "
    "`pip install keyring` to use the OS keychain backend"
)


class CustodyError(RuntimeError):
    """Root key material cannot be generated, stored, loaded, or used."""


def _require_nacl() -> None:
    if not HAVE_NACL:
        raise CustodyError(_NACL_INSTALL_HINT)


def _b64encode(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _b64decode(value: object, name: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise CustodyError(f"{name} must be a non-empty base64 string")
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise CustodyError(f"{name} is not valid base64") from None


def key_id_for_public_key(public_key_b64: str) -> str:
    """Return the SHA-256 fingerprint of a base64 Ed25519 public key."""

    public = _b64decode(public_key_b64, "public key")
    if len(public) != 32:
        raise CustodyError("public key must be 32 bytes")
    return hashlib.sha256(public).hexdigest()


def _payload_bytes(payload: object) -> bytes:
    if isinstance(payload, str):
        return payload.encode("utf-8")
    if isinstance(payload, (bytes, bytearray, memoryview)):
        return bytes(payload)
    raise CustodyError("payload must be bytes or text")


class RootKeyMaterial:
    """An Ed25519 root key pair with the private half kept internal.

    ``public_key_b64`` is the base64 raw public key and ``key_id`` is the
    SHA-256 fingerprint of those raw bytes. The private seed is stored in a
    private slot and is deliberately absent from ``repr`` and ``str``.
    """

    __slots__ = ("public_key_b64", "key_id", "_private_bytes")

    def __init__(
        self,
        public_key_b64: str,
        key_id: str | None = None,
        private_bytes: bytes | bytearray | memoryview = b"",
        *,
        private_key: bytes | bytearray | memoryview | None = None,
    ) -> None:
        if private_key is not None:
            if private_bytes:
                raise CustodyError("supply private key material only once")
            private_bytes = private_key
        public = _b64decode(public_key_b64, "public key")
        if len(public) != 32:
            raise CustodyError("public key must be 32 bytes")
        if key_id is None:
            key_id = hashlib.sha256(public).hexdigest()
        elif not isinstance(key_id, str) or not key_id:
            raise CustodyError("key_id must be a non-empty string")
        if not isinstance(private_bytes, (bytes, bytearray, memoryview)):
            raise CustodyError("private key material must be bytes")
        private = bytes(private_bytes)
        if private and len(private) not in _PRIVATE_KEY_SIZES:
            raise CustodyError("private key material must be 32 or 64 bytes")
        self.public_key_b64 = public_key_b64
        self.key_id = key_id
        self._private_bytes = private

    @property
    def public_key(self) -> str:
        """Alias for :attr:`public_key_b64`."""

        return self.public_key_b64

    @property
    def fingerprint(self) -> str:
        """Alias for :attr:`key_id`."""

        return self.key_id

    @property
    def has_private_key(self) -> bool:
        return bool(self._private_bytes)

    def _public_bytes(self) -> bytes:
        return _b64decode(self.public_key_b64, "public key")

    def _signing_seed(self) -> bytes:
        if not self._private_bytes:
            raise CustodyError("root key material does not include a private key")
        return self._private_bytes[:32]

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, RootKeyMaterial):
            return NotImplemented
        return (
            self.public_key_b64,
            self.key_id,
            self._private_bytes,
        ) == (
            other.public_key_b64,
            other.key_id,
            other._private_bytes,
        )

    def __hash__(self) -> int:
        return hash((self.public_key_b64, self.key_id))

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(public_key_b64={self.public_key_b64!r}, "
            f"key_id={self.key_id!r})"
        )

    def __str__(self) -> str:
        return self.__repr__()


def generate_root_key() -> RootKeyMaterial:
    """Generate a fresh Ed25519 root key with PyNaCl."""

    _require_nacl()
    signing_key = nacl.signing.SigningKey.generate()
    seed = bytes(signing_key.encode())
    public = bytes(signing_key.verify_key.encode())
    public_b64 = _b64encode(public)
    return RootKeyMaterial(
        public_b64,
        hashlib.sha256(public).hexdigest(),
        seed,
    )


def sign_payload(root_key: RootKeyMaterial, payload: object) -> str:
    """Sign ``payload`` and return the base64 Ed25519 signature."""

    _require_nacl()
    if not isinstance(root_key, RootKeyMaterial):
        raise CustodyError("root key must be RootKeyMaterial")
    data = _payload_bytes(payload)
    signing_key = nacl.signing.SigningKey(root_key._signing_seed())
    if bytes(signing_key.verify_key.encode()) != root_key._public_bytes():
        raise CustodyError("root key material is inconsistent")
    signature = signing_key.sign(data).signature
    return _b64encode(bytes(signature))


def verify_payload(public_key_b64: str, payload: object, signature_b64: str) -> bool:
    """Return True only when ``signature_b64`` verifies ``payload``."""

    _require_nacl()
    try:
        public = _b64decode(public_key_b64, "public key")
        signature = _b64decode(signature_b64, "signature")
        data = _payload_bytes(payload)
    except CustodyError:
        return False
    if len(public) != 32 or len(signature) != 64:
        return False
    try:
        nacl.signing.VerifyKey(public).verify(data, signature)
    except (nacl.exceptions.BadSignatureError, ValueError):
        return False
    return True


def _key_document(key: RootKeyMaterial) -> bytes:
    private = key._private_bytes
    if not private:
        raise CustodyError("cannot store root key material without a private key")
    document = {
        "private_key": _b64encode(private),
        "public_key": key.public_key_b64,
        "key_id": key.key_id,
    }
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _document_field(document: dict[str, Any], name: str) -> str:
    value = document.get(name)
    if not isinstance(value, str) or not value:
        raise CustodyError(f"stored root key material is missing {name}")
    return value


def _key_from_document(document: bytes | str) -> RootKeyMaterial:
    try:
        text = document.decode("utf-8") if isinstance(document, bytes) else document
        parsed = json.loads(text)
    except (UnicodeDecodeError, ValueError, TypeError):
        raise CustodyError("stored root key material is not valid JSON") from None
    if not isinstance(parsed, dict):
        raise CustodyError("stored root key material must be a JSON object")
    private = _b64decode(_document_field(parsed, "private_key"), "stored private key")
    public_b64 = _document_field(parsed, "public_key")
    key_id = _document_field(parsed, "key_id")
    public = _b64decode(public_b64, "stored public key")
    if len(public) != 32:
        raise CustodyError("stored public key is not a valid Ed25519 key")
    if hashlib.sha256(public).hexdigest() != key_id:
        raise CustodyError("stored root key fingerprint does not match its public key")
    if len(private) not in _PRIVATE_KEY_SIZES:
        raise CustodyError("stored private key material has an unexpected size")
    if HAVE_NACL:
        try:
            derived = bytes(nacl.signing.SigningKey(private[:32]).verify_key.encode())
        except (TypeError, ValueError):
            raise CustodyError("stored private key material is not usable") from None
        if derived != public:
            raise CustodyError("stored private key does not match its public key")
    return RootKeyMaterial(public_b64, key_id, private)


def _passphrase_bytes(passphrase: object) -> bytes:
    if isinstance(passphrase, str):
        return passphrase.encode("utf-8")
    if isinstance(passphrase, (bytes, bytearray, memoryview)):
        return bytes(passphrase)
    raise CustodyError("passphrase must be text or bytes")


def _derive_key(passphrase: bytes, salt: bytes) -> bytes:
    _require_nacl()
    try:
        return bytes(
            nacl.pwhash.scrypt.kdf(
                size=nacl.secret.SecretBox.KEY_SIZE,
                password=passphrase,
                salt=salt,
                opslimit=nacl.pwhash.scrypt.OPSLIMIT_MODERATE,
                memlimit=nacl.pwhash.scrypt.MEMLIMIT_MODERATE,
            )
        )
    except (TypeError, ValueError):
        raise CustodyError("cannot derive a root key encryption key") from None


@runtime_checkable
class RootKeyStore(Protocol):
    """The small storage interface shared by every custody backend."""

    def save(self, key: RootKeyMaterial) -> None: ...

    def load(self) -> RootKeyMaterial: ...

    def exists(self) -> bool: ...

    def delete(self) -> None: ...


class EncryptedFileStore:
    """A passphrase-encrypted root key file with atomic replacement.

    The file is a JSON envelope with a version, a scrypt salt, a SecretBox
    nonce, and the ciphertext. The private key exists in plaintext only inside
    the encrypted payload. Writes go to a 0600 temporary file in the same
    directory and are committed with ``os.replace``. Symlinks and non-regular
    paths are refused, and error messages never include a path or key material.
    """

    def __init__(self, path: str | os.PathLike[str], passphrase: object) -> None:
        self.path = Path(path)
        self._passphrase = _passphrase_bytes(passphrase)

    def __repr__(self) -> str:
        return f"{type(self).__name__}(path={self.path.name!r})"

    def _target_stat(self) -> os.stat_result | None:
        try:
            return self.path.lstat()
        except FileNotFoundError:
            return None
        except OSError:
            raise CustodyError("cannot inspect the root key file path") from None

    @staticmethod
    def _refuse_unsafe(info: os.stat_result | None) -> None:
        if info is None:
            return
        if stat.S_ISLNK(info.st_mode):
            raise CustodyError("refusing to use a symlink as a root key file")
        if not stat.S_ISREG(info.st_mode):
            raise CustodyError("refusing to use a non-regular root key file")

    def exists(self) -> bool:
        info = self._target_stat()
        self._refuse_unsafe(info)
        return info is not None

    def _seal(self, key: RootKeyMaterial) -> dict[str, Any]:
        _require_nacl()
        salt = secrets.token_bytes(SALT_SIZE)
        nonce = secrets.token_bytes(nacl.secret.SecretBox.NONCE_SIZE)
        derived = _derive_key(self._passphrase, salt)
        box = nacl.secret.SecretBox(derived)
        encrypted = box.encrypt(_key_document(key), nonce)
        return {
            "version": STORE_VERSION,
            "salt": _b64encode(salt),
            "nonce": _b64encode(nonce),
            "ciphertext": _b64encode(bytes(encrypted.ciphertext)),
        }

    def _open(self, envelope: dict[str, Any]) -> RootKeyMaterial:
        _require_nacl()
        version = envelope.get("version")
        if isinstance(version, bool) or version != STORE_VERSION:
            raise CustodyError("unsupported root key file version")
        salt = _b64decode(envelope.get("salt"), "root key salt")
        nonce = _b64decode(envelope.get("nonce"), "root key nonce")
        ciphertext = _b64decode(envelope.get("ciphertext"), "root key ciphertext")
        if len(salt) != SALT_SIZE:
            raise CustodyError("root key salt has an unexpected size")
        if len(nonce) != nacl.secret.SecretBox.NONCE_SIZE:
            raise CustodyError("root key nonce has an unexpected size")
        if not ciphertext:
            raise CustodyError("root key ciphertext is empty")
        box = nacl.secret.SecretBox(_derive_key(self._passphrase, salt))
        try:
            plaintext = box.decrypt(ciphertext, nonce)
        except (nacl.exceptions.CryptoError, ValueError):
            raise CustodyError("root key file could not be authenticated") from None
        return _key_from_document(plaintext)

    def _read_envelope(self) -> dict[str, Any]:
        info = self._target_stat()
        if info is None:
            raise CustodyError("no root key file exists")
        self._refuse_unsafe(info)
        descriptor = -1
        try:
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            descriptor = os.open(self.path, flags)
        except FileNotFoundError:
            raise CustodyError("no root key file exists") from None
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise CustodyError("refusing to follow a symlink as a root key file") from None
            raise CustodyError("cannot open the root key file") from None
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode):
                raise CustodyError("refusing to read a non-regular root key file")
            with os.fdopen(descriptor, "rb") as handle:
                descriptor = -1
                raw = handle.read()
        finally:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise CustodyError("root key file is not valid UTF-8") from None
        try:
            envelope = json.loads(text)
        except ValueError:
            raise CustodyError("root key file is not valid JSON") from None
        if not isinstance(envelope, dict):
            raise CustodyError("root key file must contain a JSON object")
        return envelope

    def save(self, key: RootKeyMaterial) -> None:
        if not isinstance(key, RootKeyMaterial):
            raise CustodyError("root key must be RootKeyMaterial")
        info = self._target_stat()
        self._refuse_unsafe(info)
        text = json.dumps(self._seal(key), indent=2, sort_keys=True) + "\n"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise CustodyError("cannot create the directory for the root key file") from None
        descriptor = -1
        temporary: str | None = None
        try:
            descriptor, temporary = tempfile.mkstemp(
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
            )
            # Lock the temporary file to 0600 before any secret is written.
            # ``mkstemp`` already asks for 0600, but the mode is subject to the
            # process umask, so it is tightened by descriptor on POSIX.
            # ``os.fchmod`` only exists on POSIX. On Windows there are no mode
            # bits to set: the file keeps the ACL that ``mkstemp`` inherits, so
            # this guard does NOT by itself make the temporary file private to
            # the current user. The bytes written below are the sealed
            # (passphrase-encrypted) envelope, not the raw key, so the window
            # is bounded by the passphrase, not by a mode bit.
            # Do not inject a path-based ``os.chmod`` here: on some platforms it
            # raises on temporary paths and would mask the write, and Windows
            # ignores the mode argument anyway.
            if hasattr(os, "fchmod"):
                os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                descriptor = -1
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
            temporary = None
        except OSError:
            raise CustodyError("cannot write the root key file atomically") from None
        finally:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def load(self) -> RootKeyMaterial:
        return self._open(self._read_envelope())

    def delete(self) -> None:
        info = self._target_stat()
        self._refuse_unsafe(info)
        if info is None:
            return
        try:
            self.path.unlink()
        except OSError:
            raise CustodyError("cannot delete the root key file") from None


def _load_keyring() -> Any:
    try:
        import keyring
    except ImportError:
        raise CustodyError(_KEYRING_INSTALL_HINT) from None
    return keyring


class KeychainStore:
    """An optional OS keychain backend powered by ``keyring``.

    Constructing this store without ``keyring`` installed raises
    :class:`CustodyError`; ``keyring`` is never a hard dependency.
    """

    def __init__(
        self,
        service: str = "change-harness-root-key",
        account: str = "default",
        *,
        keyring_module: Any | None = None,
    ) -> None:
        if not isinstance(service, str) or not service.strip():
            raise CustodyError("keychain service name must be a non-empty string")
        if not isinstance(account, str) or not account.strip():
            raise CustodyError("keychain account name must be a non-empty string")
        self.service = service
        self.account = account
        self._keyring = _load_keyring() if keyring_module is None else keyring_module

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(service={self.service!r}, "
            f"account={self.account!r})"
        )

    def save(self, key: RootKeyMaterial) -> None:
        if not isinstance(key, RootKeyMaterial):
            raise CustodyError("root key must be RootKeyMaterial")
        document = _key_document(key).decode("utf-8")
        try:
            self._keyring.set_password(self.service, self.account, document)
        except Exception:
            raise CustodyError("cannot store the root key in the OS keychain") from None

    def load(self) -> RootKeyMaterial:
        try:
            value = self._keyring.get_password(self.service, self.account)
        except Exception:
            raise CustodyError("cannot read the root key from the OS keychain") from None
        if not isinstance(value, str) or not value:
            raise CustodyError("no root key is stored in the OS keychain")
        return _key_from_document(value)

    def exists(self) -> bool:
        try:
            value = self._keyring.get_password(self.service, self.account)
        except Exception:
            raise CustodyError("cannot read the root key from the OS keychain") from None
        return isinstance(value, str) and bool(value)

    def delete(self) -> None:
        errors = getattr(self._keyring, "errors", None)
        missing = getattr(errors, "PasswordDeleteError", ())
        try:
            self._keyring.delete_password(self.service, self.account)
        except missing:
            return
        except Exception:
            raise CustodyError("cannot delete the root key from the OS keychain") from None


class MemoryStore:
    """An in-memory root key store for tests."""

    __slots__ = ("_document",)

    def __init__(self) -> None:
        self._document: bytes | None = None

    def __repr__(self) -> str:
        return f"{type(self).__name__}()"

    def save(self, key: RootKeyMaterial) -> None:
        if not isinstance(key, RootKeyMaterial):
            raise CustodyError("root key must be RootKeyMaterial")
        self._document = _key_document(key)

    def load(self) -> RootKeyMaterial:
        if self._document is None:
            raise CustodyError("no root key is stored in memory")
        return _key_from_document(self._document)

    def exists(self) -> bool:
        return self._document is not None

    def delete(self) -> None:
        self._document = None
