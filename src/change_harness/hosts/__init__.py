"""Provider-neutral host adapters shared by the core and the control plane.

Each adapter verifies or accepts a host event, normalizes it to the
provider-neutral :class:`~change_harness.hosts.host_contract.HostEvent`, and builds a
provider-specific status request from
:class:`~change_harness.hosts.host_contract.Decision`.  Every adapter requires an
explicit expected repository/project binding and rejects events from any other
host target.  Adapters are pure: they never call the host API, and this package
imports only the standard library and :mod:`change_harness.hosts.host_contract`; it
never imports the control-plane service, FastAPI, or a forge SDK.  The pure
forge ports and the GitHub/GitLab forge adapters also live here, next to the
event adapters.  Publishing a check, commit status, or label vote is a separate
service action that is not implemented yet.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from .host_contract import Decision, HostEvent

from .gerrit import GerritHostAdapter, GerritWebhookError
from .github import GitHubHostAdapter, GitHubWebhookError
from .gitlab import GitLabHostAdapter, GitLabWebhookError
from .webhook import WebhookVerificationError

__all__ = [
    "GerritHostAdapter",
    "GerritWebhookError",
    "GitHubHostAdapter",
    "GitHubWebhookError",
    "GitLabHostAdapter",
    "GitLabWebhookError",
    "HostAdapter",
    "WebhookVerificationError",
]


class HostAdapter(Protocol):
    """The small surface the service needs from every host adapter."""

    provider: str

    def parse_event(
        self, headers: Mapping[str, str], body: Any
    ) -> HostEvent:
        ...

    def build_status(
        self, event: HostEvent, decision: Decision
    ) -> dict[str, Any]:
        ...
