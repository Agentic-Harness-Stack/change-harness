"""Provider-neutral root signer port and a fixture-only adapter.

The port signs canonical registry or trust-policy bytes with an injected
detached-signature signer. This module performs no cryptography and never
reads, derives, seals, or logs private key material.

Managed custody is deliberately absent. ADR 0042 treats same-user keychain
storage as convenience, not a production boundary, and the first R1 supply
slice only needs a fixture/test signer that can exercise the existing registry
signing and verification path.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable


class RootSignerError(ValueError):
    """The root signer configuration or signature is invalid."""


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RootSignerError(f"{name} must be a non-empty string")
    return value


def _public_key(value: object) -> bytes:
    if not isinstance(value, (bytes, bytearray, memoryview)):
        raise RootSignerError("public_key must be bytes")
    data = bytes(value)
    if not data:
        raise RootSignerError("public_key must not be empty")
    if b"PRIVATE KEY" in data.upper():
        raise RootSignerError("public_key must not contain private key material")
    return data


def _signature(value: object) -> str:
    text = _text(value, "signature")
    upper = text.upper()
    if "PRIVATE" in upper or "BEGIN " in upper:
        raise RootSignerError("signature must not contain private key material")
    return text


@runtime_checkable
class RootSigner(Protocol):
    """The provider-neutral root signing port.

    ``sign`` receives the exact canonical bytes the existing registry or
    trust-policy path will verify and returns a detached signature string.
    ``public_key`` returns public bytes only.
    """

    def key_id(self) -> str:
        ...

    def public_key(self) -> bytes:
        ...

    def sign(self, canonical_bytes: bytes) -> str:
        ...


class FixtureRootSigner:
    """A root signer over an injected test signer; it holds no private key.

    The adapter is structural with :class:`RootSigner` and is accepted directly
    by :func:`change_harness.custody.registry.sign_registry`. The injected
    callable is a test/fixture signer, not a managed root implementation.
    """

    def __init__(
        self,
        *,
        key_id: str,
        public_key: bytes,
        signer: Callable[[bytes], str],
    ) -> None:
        if not callable(signer):
            raise RootSignerError("signer must be callable")
        key_id_text = _text(key_id, "key_id")
        if "PRIVATE" in key_id_text.upper() or "BEGIN " in key_id_text.upper():
            raise RootSignerError("key_id must not contain private key material")
        self._key_id = key_id_text
        self._public_key = _public_key(public_key)
        self._signer = signer

    def __repr__(self) -> str:
        return f"{type(self).__name__}(key_id={self._key_id!r})"

    def key_id(self) -> str:
        return self._key_id

    def public_key(self) -> bytes:
        return self._public_key

    def sign(self, canonical_bytes: bytes) -> str:
        if not isinstance(canonical_bytes, (bytes, bytearray, memoryview)):
            raise RootSignerError("canonical_bytes must be bytes")
        return _signature(self._signer(bytes(canonical_bytes)))


__all__ = [
    "FixtureRootSigner",
    "RootSigner",
    "RootSignerError",
]
