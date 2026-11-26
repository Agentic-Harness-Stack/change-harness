"""Self-review detection for deployments that share one forge account.

ADR-0009 keeps author identity out of admission: the gate must not read it, and
self-review prevention is explicitly out of scope for the gate. That decision
holds for admission and this module does not change it.

What this module is for is the case ADR-0009 decision 4 leaves open: a
deployment where several agents share one forge account still wants to know
when the same agent wrote a change and then reviewed it. That is an
organisational policy over commit metadata, so it lives here as a standalone,
non-blocking report rather than as an admission input.

Two facts bound how much this can ever prove:

1. ``git commit --author="someone <else@example>"`` forges the author field, and
   ``GIT_COMMITTER_*`` forges the committer field. Nothing validates either.
   This check therefore detects the common case -- an agent that did not bother
   to set its own identity -- and does not detect deliberate impersonation.
2. A shared forge account means the forge-level identity is identical for every
   agent. Any signal has to come from commit metadata, which is self-asserted.

Treat the output as a prompt to look, not as a verdict.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

__all__ = [
    "AgentEmailMap",
    "Finding",
    "SelfReviewReport",
    "check_self_review",
    "load_agent_email_map",
]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+$")


@dataclass(frozen=True)
class AgentEmailMap:
    """Principal-to-email bindings used to attribute commits to agents.

    The map is C0 because it is the only thing that makes the check meaningful:
    an agent that can edit its own row can also erase the finding.
    """

    by_email: Mapping[str, str]

    def principal_for(self, email: str) -> str | None:
        return self.by_email.get(email.strip().lower())

    def emails(self) -> frozenset[str]:
        return frozenset(self.by_email)


@dataclass(frozen=True)
class Finding:
    code: str
    detail: str
    commit_sha: str = ""
    email: str = ""
    principal: str = ""

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "detail": self.detail}
        if self.commit_sha:
            out["commit_sha"] = self.commit_sha
        if self.email:
            out["commit_email"] = self.email
        if self.principal:
            out["principal"] = self.principal
        return out


@dataclass(frozen=True)
class SelfReviewReport:
    ok: bool
    checked_commits: int
    findings: tuple[Finding, ...]
    unattributed_emails: tuple[str, ...]
    note: str = (
        "Detects same-agent author/reviewer pairs from commit metadata. "
        "Does not detect forged --author or GIT_COMMITTER_* values."
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": "change-harness/self-review-report/v0.1",
            "ok": self.ok,
            "checked_commits": self.checked_commits,
            "findings": [f.as_dict() for f in self.findings],
            "unattributed_emails": list(self.unattributed_emails),
            "note": self.note,
        }


def load_agent_email_map(path: Path | str) -> AgentEmailMap:
    """Load ``root/agent-emails.json``.

    Accepted shape::

        {"agents": {"agent:kilo": "kilo@agents.local", ...}}

    A list of ``{"principal": ..., "email": ...}`` objects is also accepted so a
    deployment can keep the file sorted and readable.
    """

    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    entries = data.get("agents")
    if entries is None:
        raise ValueError("agent email map requires an 'agents' key")

    pairs: list[tuple[str, str]] = []
    if isinstance(entries, dict):
        pairs = [(str(k), str(v)) for k, v in entries.items()]
    elif isinstance(entries, list):
        for item in entries:
            if not isinstance(item, dict):
                raise ValueError("agents list entries must be objects")
            principal = item.get("principal")
            email = item.get("email")
            if not isinstance(principal, str) or not isinstance(email, str):
                raise ValueError("agents list entries need principal and email")
            pairs.append((principal, email))
    else:
        raise ValueError("'agents' must be an object or a list")

    by_email: dict[str, str] = {}
    for principal, email in pairs:
        if not principal.strip():
            raise ValueError("principal must not be empty")
        email_norm = email.strip().lower()
        if not _EMAIL_RE.fullmatch(email_norm):
            raise ValueError(f"not an email address: {email!r}")
        existing = by_email.get(email_norm)
        if existing is not None and existing != principal:
            raise ValueError(
                f"email {email_norm} is bound to both {existing} and {principal}"
            )
        by_email[email_norm] = principal

    if not by_email:
        raise ValueError("agent email map is empty")
    return AgentEmailMap(by_email=by_email)


def check_self_review(
    commits: Iterable[Mapping[str, Any]],
    reviewers: Iterable[str],
    agent_map: AgentEmailMap,
) -> SelfReviewReport:
    """Report commits whose author is also among the reviewers.

    ``commits`` entries need ``sha`` and ``email`` (the values a caller reads
    from the forge's commits API; this module does no network I/O). ``reviewers``
    are principals such as ``agent:kilo``.

    The report is advisory: ``ok`` is False when a finding exists, but callers
    are expected to surface it rather than block on it. See the module docstring
    for why blocking on this signal would overstate what it proves.
    """

    reviewer_set = {r.strip() for r in reviewers if isinstance(r, str) and r.strip()}
    findings: list[Finding] = []
    unattributed: list[str] = []
    seen_unattributed: set[str] = set()
    checked = 0

    for commit in commits:
        if not isinstance(commit, Mapping):
            continue
        sha = commit.get("sha")
        email = commit.get("email")
        if not isinstance(sha, str) or not sha:
            continue
        checked += 1
        if not isinstance(email, str) or not email.strip():
            continue
        email_norm = email.strip().lower()
        principal = agent_map.principal_for(email_norm)
        if principal is None:
            if email_norm not in seen_unattributed:
                seen_unattributed.add(email_norm)
                unattributed.append(email_norm)
            continue
        if principal in reviewer_set:
            findings.append(
                Finding(
                    code="self-review",
                    detail=(
                        f"commit {sha[:12]} was authored by {principal} "
                        f"({email_norm}), who also reviewed this change"
                    ),
                    commit_sha=sha,
                    email=email_norm,
                    principal=principal,
                )
            )

    return SelfReviewReport(
        ok=not findings,
        checked_commits=checked,
        findings=tuple(findings),
        unattributed_emails=tuple(unattributed),
    )
