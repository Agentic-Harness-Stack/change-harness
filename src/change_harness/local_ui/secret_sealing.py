"""GitHub environment-secret sealing for the Local UI backend."""

from __future__ import annotations

import base64


def seal_github_secret(public_key: str, value: str) -> str:
    """Encrypt a value with GitHub's base64 libsodium sealed-box public key."""

    from nacl import public

    key = public.PublicKey(base64.b64decode(public_key))
    sealed = public.SealedBox(key).encrypt(value.encode("utf-8"))
    return base64.b64encode(sealed).decode("ascii")
