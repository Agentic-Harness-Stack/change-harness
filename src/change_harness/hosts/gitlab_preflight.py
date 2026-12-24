"""Read-only GitLab capability preflight for private/self-hosted deployments."""

from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlsplit

SCHEMA = "change-harness/gitlab-preflight/v0.1"
DEFAULT_API_BASE = "https://gitlab.com/api/v4"


@dataclass(frozen=True)
class GitLabCapabilityReport:
    project: str
    api_base: str
    account_id: int | None
    username: str | None
    access_level: int | None
    can_publish_commit_status: bool
    can_merge: bool
    pipeline_must_succeed: bool
    discussions_must_resolve: bool
    protected_branches: tuple[str, ...]
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]
    recommended_surface: str

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": SCHEMA,
            "project": self.project,
            "api_base": self.api_base,
            "account_id": self.account_id,
            "username": self.username,
            "access_level": self.access_level,
            "can_publish_commit_status": self.can_publish_commit_status,
            "can_merge": self.can_merge,
            "pipeline_must_succeed": self.pipeline_must_succeed,
            "discussions_must_resolve": self.discussions_must_resolve,
            "protected_branches": list(self.protected_branches),
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
            "recommended_surface": self.recommended_surface,
        }


class GitLabPreflightError(ValueError):
    pass


class UrllibGitLabTransport:
    """HTTPS-only loopback-permitting stdlib transport for read-only probes."""

    def __init__(self, *, timeout: float = 10.0, ca_bundle: str | None = None) -> None:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be positive")
        self._timeout = float(timeout)
        self._ssl_context: ssl.SSLContext | None = None
        if ca_bundle is not None:
            path = __import__("pathlib").Path(ca_bundle)
            if not path.is_file():
                raise ValueError("ca bundle must point to a file")
            self._ssl_context = ssl.create_default_context(cafile=str(path))

    def get_json(self, url: str, token: str | None) -> Any:
        try:
            parts = urlsplit(url)
        except ValueError:
            raise GitLabPreflightError("GitLab URL is invalid") from None
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" and not (
            parts.scheme == "http" and host in {"127.0.0.1", "::1", "localhost"}
        ):
            raise GitLabPreflightError("GitLab requests must use HTTPS")
        if parts.username is not None or parts.password is not None:
            raise GitLabPreflightError("GitLab URL must not embed credentials")
        headers = {"Accept": "application/json", "User-Agent": "change-harness-gitlab-preflight"}
        if token:
            headers["PRIVATE-TOKEN"] = token
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout, context=self._ssl_context) as raw:
                body = raw.read()
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            exc.close()
            raise GitLabPreflightError(f"GitLab request failed with HTTP {status}",) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise GitLabPreflightError("GitLab request failed in transport") from None
        try:
            value = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise GitLabPreflightError("GitLab response is not valid JSON") from None
        return value


def normalize_api_base(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GitLabPreflightError("api_base must be a non-empty URL")
    text = value.strip().rstrip("/")
    parts = urlsplit(text)
    if parts.scheme not in {"http", "https"} or not parts.netloc or parts.username or parts.password:
        raise GitLabPreflightError("api_base must be an HTTP(S) origin")
    if parts.path.rstrip("/") not in {"", "/api/v4"}:
        raise GitLabPreflightError("api_base must be origin or /api/v4")
    return text if text.endswith("/api/v4") else text + "/api/v4"


def probe(
    transport: Any,
    *,
    api_base: str,
    project: str,
    token: str | None,
    role: str = "adjudicator",
) -> GitLabCapabilityReport:
    base = normalize_api_base(api_base)
    project_path = project.strip().strip("/")
    if not project_path or "/" not in project_path:
        raise GitLabPreflightError("project must be namespace/project")
    if role not in {"adjudicator", "merger"}:
        raise GitLabPreflightError("role must be adjudicator or merger")
    blockers: list[str] = []
    warnings: list[str] = []
    try:
        user = transport.get_json(f"{base}/user", token)
        if not isinstance(user, Mapping) or not isinstance(user.get("id"), int):
            raise GitLabPreflightError("user response is invalid")
        account_id = user["id"]
        username = user.get("username") if isinstance(user.get("username"), str) else None
    except GitLabPreflightError as exc:
        blockers.append(f"authenticated GitLab account is unavailable: {exc}")
        account_id = None
        username = None
    try:
        project_info = transport.get_json(
            f"{base}/projects/{quote(project_path, safe='')}", token
        )
        if not isinstance(project_info, Mapping):
            raise GitLabPreflightError("project response is invalid")
    except GitLabPreflightError as exc:
        blockers.append(f"project is unreadable: {exc}")
        project_info = {}
    pid = project_info.get("id")
    access_level = None
    if isinstance(account_id, int) and isinstance(pid, int):
        try:
            member = transport.get_json(
                f"{base}/projects/{pid}/members/all/{account_id}", token
            )
            if isinstance(member, Mapping) and isinstance(member.get("access_level"), int):
                access_level = member["access_level"]
        except GitLabPreflightError:
            warnings.append("project membership lookup failed")
    can_publish = access_level is not None and access_level >= 30
    can_merge = access_level is not None and access_level >= 40
    if access_level is not None:
        if role == "adjudicator" and not can_publish:
            blockers.append("token account needs Developer+ to publish commit statuses")
        if role == "merger" and not can_merge:
            blockers.append("token account needs Maintainer+ for merge")
    pipeline_must = bool(project_info.get("only_allow_merge_if_pipeline_succeeds"))
    discussions = bool(project_info.get("only_allow_merge_if_all_discussions_are_resolved"))
    protected: list[str] = []
    if isinstance(pid, int):
        try:
            branches = transport.get_json(
                f"{base}/projects/{pid}/protected_branches", token
            )
            if isinstance(branches, list):
                protected = [
                    str(item.get("name"))
                    for item in branches
                    if isinstance(item, Mapping) and item.get("name")
                ]
        except GitLabPreflightError as exc:
            warnings.append(f"protected branch probe failed: {exc}")
        if not protected:
            warnings.append("no protected branch rule was observed")
        if not pipeline_must:
            warnings.append(
                "only_allow_merge_if_pipeline_succeeds is disabled; commit status is not enforced"
            )
    if not can_publish:
        recommended = "none"
    elif pipeline_must:
        recommended = "commit_status_required_pipeline"
    else:
        recommended = "commit_status_advisory"
    if not blockers and role == "adjudicator" and recommended == "commit_status_advisory":
        blockers.append("pipeline gate enforcement is not proven")
    return GitLabCapabilityReport(
        project=project_path,
        api_base=base,
        account_id=account_id,
        username=username,
        access_level=access_level,
        can_publish_commit_status=can_publish,
        can_merge=can_merge,
        pipeline_must_succeed=pipeline_must,
        discussions_must_resolve=discussions,
        protected_branches=tuple(protected),
        blockers=tuple(blockers),
        warnings=tuple(warnings),
        recommended_surface=recommended,
    )


def _env_value(name: str) -> str | None:
    value = os.environ.get(name)
    return value.strip() if isinstance(value, str) and value.strip() else None


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Read-only GitLab capability preflight")
    parser.add_argument("--url", required=True, help="GitLab HTTPS origin or /api/v4 URL")
    parser.add_argument("--project", required=True, help="namespace/project")
    parser.add_argument("--role", choices=("adjudicator", "merger"), default="adjudicator")
    parser.add_argument("--token-env", default="CHANGE_HARNESS_GITLAB_API_TOKEN")
    parser.add_argument("--ca-bundle")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        transport = UrllibGitLabTransport(timeout=args.timeout, ca_bundle=args.ca_bundle)
        report = probe(
            transport,
            api_base=args.url,
            project=args.project,
            token=_env_value(args.token_env),
            role=args.role,
        )
    except Exception as exc:
        print(json.dumps({"schema": SCHEMA, "ok": False, "error": {"code": "preflight_failed", "message": str(exc)}}, sort_keys=True))
        return 2
    document = {"schema": SCHEMA, "ok": not report.blockers, "read_only": True, **report.to_dict()}
    print(json.dumps(document, sort_keys=True))
    return 0 if not report.blockers else 1


__all__ = [
    "DEFAULT_API_BASE",
    "GitLabCapabilityReport",
    "GitLabPreflightError",
    "SCHEMA",
    "UrllibGitLabTransport",
    "normalize_api_base",
    "probe",
]
