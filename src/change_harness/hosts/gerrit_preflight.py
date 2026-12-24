"""Read-only Gerrit preflight primitives shared by the CLI and tool.

The code performs only ``GET`` requests, strips Gerrit's XSSI prefix through
:mod:`gerrit_forge`, and never logs or returns credentials.  It resolves a
gitweb URL or clone remote through :mod:`gerrit_remote` and reports a
deterministic capability document that callers can use before enabling writes.
"""

from __future__ import annotations

import base64
import ssl
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .gerrit_forge import (
    GerritForge,
    GerritForgeError,
    decode_json_response,
)
from .gerrit_remote import GerritRemoteError, resolve_gerrit_remote

REPORT_SCHEMA = "change-harness/gerrit-preflight/v0.1"
USER_AGENT = "change-harness-gerrit-preflight"


class UrllibGerritTransport:
    """HTTPS-only stdlib transport for read-only Gerrit probes."""

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        ca_bundle: str | None = None,
    ) -> None:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be positive")
        self._timeout = float(timeout)
        self._ssl_context: ssl.SSLContext | None = None
        if ca_bundle is not None:
            path = Path(ca_bundle)
            if not path.is_file():
                raise ValueError("ca bundle must point to a file")
            self._ssl_context = ssl.create_default_context(cafile=str(path))

    def get_json(
        self,
        url: str,
        username: str | None,
        http_password: str | None,
    ) -> Any:
        try:
            parts = urlsplit(url)
        except ValueError:
            raise GerritForgeError("Gerrit URL is invalid") from None
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" and not (
            parts.scheme == "http" and host in {"127.0.0.1", "::1", "localhost"}
        ):
            raise GerritForgeError("Gerrit requests must use HTTPS")
        if parts.username is not None or parts.password is not None:
            raise GerritForgeError("Gerrit URL must not embed credentials")
        headers = {
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if username is not None and http_password is not None:
            token = base64.b64encode(
                f"{username}:{http_password}".encode("utf-8")
            ).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        request = urllib.request.Request(
            url, headers=headers, method="GET"
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=self._timeout,
                context=self._ssl_context,
            ) as raw:
                body = raw.read()
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            exc.close()
            raise GerritForgeError(
                f"Gerrit request failed with HTTP {status}", status=status
            ) from None
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, TimeoutError):
                raise GerritForgeError("Gerrit request timed out") from None
            raise GerritForgeError("Gerrit request failed in transport") from None
        except (OSError, ValueError):
            raise GerritForgeError("Gerrit request failed in transport") from None
        return decode_json_response(body)


def preflight_document(
    *,
    remote_value: str | None,
    root: Path | str | None,
    project: str | None,
    web_base_url: str | None,
    transport: UrllibGerritTransport,
    username: str | None,
    http_password: str | None,
    label: str = "Verified",
    checker_uuid: str | None = None,
    change_id: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Resolve one Gerrit deployment and probe it read-only."""

    if (username is None) != (http_password is None):
        return 2, _error(
            "incomplete_credentials",
            "set both the Gerrit username and HTTP password, or neither for public reads",
        )
    try:
        remote = resolve_gerrit_remote(
            remote_value,
            root=root,
            project=project,
            web_base_url=web_base_url,
        )
    except GerritRemoteError as exc:
        return 2, _error("invalid_remote", str(exc))
    if not remote.web_base_url:
        return 2, _error(
            "missing_base_url",
            "Gerrit web base URL is required; pass --base-url or a web/gitweb URL",
        )
    try:
        forge = GerritForge(
            transport,
            remote.project,
            remote.web_base_url,
            username=username,
            http_password=http_password,
            label=label,
            checker_uuid=checker_uuid,
        )
        report = forge.probe_capabilities(change_id=change_id)
    except (GerritForgeError, ValueError) as exc:
        return 2, _error("preflight_failed", str(exc))
    document: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "remote": remote.to_dict(),
        "capabilities": report.to_dict(),
        "read_only": True,
    }
    return (0 if not report.blockers else 1), document


def _error(code: str, message: str) -> dict[str, Any]:
    return {
        "schema": REPORT_SCHEMA,
        "read_only": True,
        "ok": False,
        "error": {"code": code, "message": message},
    }


__all__ = [
    "REPORT_SCHEMA",
    "USER_AGENT",
    "UrllibGerritTransport",
    "preflight_document",
]
