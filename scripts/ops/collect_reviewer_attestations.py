#!/usr/bin/env python3
"""Collect signed reviewer attestation artifacts for one exact PR head.

Shared by self-hosted verdict.yml and reusable change-harness-enforce.yml so
both trust paths parse and bind reviewer artifacts the same way. The collector
only downloads artifacts from a successful ``reviewer-evidence`` workflow run
for the exact repository/head SHA, extracts JSON attestations/findings, and
fails closed when required inputs are missing or malformed.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

DEFAULT_WORKFLOW = "reviewer-evidence.yml"
DEFAULT_ARTIFACT_PREFIX = "reviewer-evidence-"
DSSE_PAYLOAD_TYPE = "application/vnd.in-toto+json"
ALLOWED_JSON_NAMES = frozenset({"attestation.json", "attestations.json", "findings.json"})
MAX_ARTIFACT_BYTES = 50 * 1024 * 1024
MAX_ATTESTATION_BYTES = 10 * 1024 * 1024


class CollectorError(RuntimeError):
    """A reviewer artifact could not be verified or parsed."""


class _StripAuthorizationRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Do not forward GitHub bearer credentials to signed storage redirects."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is None:
            return None
        old = urllib.parse.urlsplit(req.full_url)
        new = urllib.parse.urlsplit(newurl)
        if (old.scheme, old.netloc) != (new.scheme, new.netloc):
            redirected.remove_header("Authorization")
        return redirected


class GitHubActionsClient:
    """Minimal read-only GitHub Actions API client using stdlib HTTP."""

    def __init__(
        self,
        *,
        repo: str,
        token: str,
        api_url: str | None = None,
    ) -> None:
        if not repo or "/" not in repo:
            raise CollectorError(f"invalid repository: {repo!r}")
        if not token:
            raise CollectorError("GH_TOKEN/GITHUB_TOKEN is required")
        self.repo = repo
        self.token = token
        self.api_url = (api_url or os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
        self._opener = urllib.request.build_opener(_StripAuthorizationRedirectHandler())

    def _request(self, path: str, *, accept: str = "application/vnd.github+json") -> urllib.response.addinfourl:
        url = path if path.startswith("http") else f"{self.api_url}{path}"
        request = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": accept,
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            return self._opener.open(request, timeout=60)
        except urllib.error.HTTPError as exc:
            raise CollectorError(
                f"GitHub API {exc.code} for {path}"
            ) from exc
        except urllib.error.URLError as exc:
            raise CollectorError(f"GitHub API request failed for {path}: {exc.reason}") from exc

    def get_json(self, path: str) -> Any:
        with self._request(path) as response:
            return json.loads(response.read().decode("utf-8"))

    def list_workflow_runs(self, workflow: str, head_sha: str) -> list[dict[str, Any]]:
        workflow_ref = urllib.parse.quote(workflow, safe="")
        head_ref = urllib.parse.quote(head_sha, safe="")
        data = self.get_json(
            f"/repos/{self.repo}/actions/workflows/{workflow_ref}/runs"
            f"?head_sha={head_ref}&per_page=100"
        )
        runs = data.get("workflow_runs") if isinstance(data, dict) else None
        if not isinstance(runs, list):
            raise CollectorError("workflow runs response is malformed")
        return [run for run in runs if isinstance(run, dict)]

    def list_artifacts(self, run_id: int) -> list[dict[str, Any]]:
        data = self.get_json(f"/repos/{self.repo}/actions/runs/{run_id}/artifacts?per_page=100")
        artifacts = data.get("artifacts") if isinstance(data, dict) else None
        if not isinstance(artifacts, list):
            raise CollectorError("artifact list response is malformed")
        return [item for item in artifacts if isinstance(item, dict)]

    def download_artifact_zip(self, artifact_id: int, dest_dir: Path) -> None:
        # GitHub Actions artifact download redirects to a signed URL only for
        # the API JSON media type; application/zip now returns HTTP 415.
        with self._request(
            f"/repos/{self.repo}/actions/artifacts/{artifact_id}/zip",
            accept="application/vnd.github+json",
        ) as response:
            payload = response.read(MAX_ARTIFACT_BYTES + 1)
        if len(payload) > MAX_ARTIFACT_BYTES:
            raise CollectorError(f"artifact {artifact_id} exceeds size limit")
        dest_dir.mkdir(parents=True, exist_ok=True)
        try:
            archive = zipfile.ZipFile(io.BytesIO(payload))
        except zipfile.BadZipFile as exc:
            raise CollectorError(f"artifact {artifact_id} is not a valid zip") from exc
        with archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                member = Path(info.filename)
                if member.is_absolute() or ".." in member.parts:
                    raise CollectorError(f"artifact {artifact_id} contains an unsafe path: {info.filename!r}")
                target = dest_dir / member
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(info))


def _is_full_sha(value: object) -> bool:
    return isinstance(value, str) and len(value) == 40 and all(char in "0123456789abcdef" for char in value)


def select_latest_run(
    runs: Iterable[Mapping[str, Any]],
    *,
    head_sha: str,
    repo: str,
    workflow: str = DEFAULT_WORKFLOW,
) -> dict[str, Any] | None:
    """Return the newest workflow run for this repo + exact head SHA."""

    if not _is_full_sha(head_sha):
        raise CollectorError(f"head SHA is not a 40-character lowercase hex digest: {head_sha!r}")
    candidates: list[dict[str, Any]] = []
    for run in runs:
        if not isinstance(run, Mapping):
            continue
        if run.get("head_sha") != head_sha:
            continue
        repository = run.get("repository")
        if isinstance(repository, Mapping) and repository.get("full_name") not in (None, repo):
            continue
        head_repository = run.get("head_repository")
        if isinstance(head_repository, Mapping) and head_repository.get("full_name") not in (None, repo):
            continue
        event = run.get("event")
        if event is not None and event != "pull_request":
            continue
        path = run.get("path")
        name = run.get("name")
        if path is not None and Path(str(path)).name != workflow:
            continue
        if path is None and name is not None and str(name) != Path(workflow).stem:
            continue
        candidates.append(dict(run))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (str(item.get("created_at") or ""), int(item.get("id") or 0)))
    return candidates[-1]


def _parse_json_file(path: Path) -> Any:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise CollectorError(f"cannot read reviewer artifact file {path.name}: {exc}") from exc
    if len(raw) > MAX_ATTESTATION_BYTES:
        raise CollectorError(f"reviewer artifact file {path.name} exceeds size limit")
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CollectorError(f"reviewer artifact file {path.name} is not valid JSON: {exc}") from exc


def _normalize_attestation_item(item: dict[str, Any], *, source: str) -> dict[str, Any]:
    if "payloadType" not in item and "payload" not in item:
        return item
    if item.get("payloadType") != DSSE_PAYLOAD_TYPE:
        raise CollectorError(f"reviewer attestation file {source} has unsupported DSSE payloadType")
    payload = item.get("payload")
    if not isinstance(payload, str):
        raise CollectorError(f"reviewer attestation file {source} has no DSSE payload")
    try:
        decoded = base64.b64decode(payload, validate=True)
        document = json.loads(decoded)
    except (ValueError, TypeError) as exc:
        raise CollectorError(f"reviewer attestation file {source} has an invalid DSSE payload: {exc}") from exc
    if not isinstance(document, dict):
        raise CollectorError(f"reviewer attestation file {source} DSSE payload must be an object")
    signatures = item.get("signatures")
    if not isinstance(signatures, list) or len(signatures) != 1:
        raise CollectorError(f"reviewer attestation file {source} DSSE envelope must carry exactly one signature")
    signature = signatures[0]
    if not isinstance(signature, dict):
        raise CollectorError(f"reviewer attestation file {source} DSSE signature must be an object")
    sig = signature.get("sig")
    if not isinstance(sig, str) or not sig:
        raise CollectorError(f"reviewer attestation file {source} DSSE signature is empty")
    document = dict(document)
    document["signature"] = sig
    keyid = signature.get("keyid")
    if isinstance(keyid, str) and keyid:
        document["key_id"] = keyid
    if document.get("schema") == "change-harness/attestation/v0.1":
        document.pop("schema")
    return document


def _extract_attestations(data: Any, *, source: str) -> list[dict[str, Any]]:
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict) and isinstance(data.get("attestations"), list):
        items = data["attestations"]
    elif isinstance(data, dict) and (
        "payloadType" in data
        or data.get("schema") == "change-harness/attestation/v0.1"
    ):
        items = [data]
    else:
        raise CollectorError(f"reviewer attestation file {source} has an unsupported shape")
    attestations: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            raise CollectorError(f"reviewer attestation file {source} contains a non-object attestation")
        attestations.append(_normalize_attestation_item(item, source=source))
    return attestations


def _seat_from_path(path: Path, root: Path) -> str:
    relative = path.relative_to(root)
    parts = relative.parts
    if len(parts) >= 2 and parts[0].startswith(DEFAULT_ARTIFACT_PREFIX):
        return parts[0].removeprefix(DEFAULT_ARTIFACT_PREFIX)
    if path.parent.name.startswith(DEFAULT_ARTIFACT_PREFIX):
        return path.parent.name.removeprefix(DEFAULT_ARTIFACT_PREFIX)
    return path.parent.name or "unknown"


def parse_artifact_tree(root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse downloaded reviewer artifact files into attestations and findings."""

    attestations: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    if not root.is_dir():
        return attestations, findings
    for path in sorted(root.rglob("*.json")):
        if not path.is_file():
            continue
        if path.name not in ALLOWED_JSON_NAMES:
            continue
        data = _parse_json_file(path)
        seat = _seat_from_path(path, root)
        if path.name == "findings.json":
            if not isinstance(data, dict):
                raise CollectorError(f"reviewer findings file {path.name} must be a JSON object")
            raw_findings = data.get("findings", [])
            if not isinstance(raw_findings, list):
                raise CollectorError(f"reviewer findings file {path.name} has non-list findings")
            findings.append(
                {
                    "seat": seat,
                    "verdict": data.get("verdict"),
                    "findings": raw_findings,
                }
            )
            continue
        attestations.extend(_extract_attestations(data, source=path.name))
    return attestations, findings


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def collect_attestations(
    client: Any,
    *,
    repo: str,
    head_sha: str,
    out_dir: Path,
    attestations_out: Path,
    findings_out: Path,
    workflow: str = DEFAULT_WORKFLOW,
    artifact_prefix: str = DEFAULT_ARTIFACT_PREFIX,
    wait_attempts: int = 0,
    wait_seconds: int = 10,
    allow_missing: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Look up, download, and parse reviewer artifacts for the exact head."""

    attempts = max(1, wait_attempts + 1)
    run: dict[str, Any] | None = None
    conclusion = ""
    for attempt in range(attempts):
        runs = client.list_workflow_runs(workflow, head_sha)
        selected = select_latest_run(runs, head_sha=head_sha, repo=repo, workflow=workflow)
        if selected is not None:
            conclusion = str(selected.get("conclusion") or "")
            if conclusion == "success":
                run = selected
                break
            if conclusion in {"failure", "cancelled", "timed_out", "action_required", "startup_failure"}:
                if allow_missing:
                    run = None
                    break
                raise CollectorError(
                    f"latest {workflow} run for {head_sha} concluded {conclusion!r}; refusing reviewer evidence"
                )
        if attempt + 1 < attempts:
            sleep_fn(wait_seconds)
    if run is None:
        if allow_missing:
            return {"ok": False, "reason": "no successful reviewer-evidence run", "conclusion": conclusion}
        detail = f" (latest conclusion: {conclusion})" if conclusion else ""
        raise CollectorError(f"no successful {workflow} run found for head {head_sha}{detail}")
    run_id = int(run["id"])
    artifacts = client.list_artifacts(run_id)
    selected_artifacts = [
        artifact
        for artifact in artifacts
        if str(artifact.get("name") or "").startswith(artifact_prefix)
    ]
    if not selected_artifacts:
        if allow_missing:
            return {"ok": False, "reason": "no reviewer artifacts", "run_id": run_id}
        raise CollectorError(
            f"{workflow} run {run_id} has no {artifact_prefix}* artifacts"
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[str] = []
    for artifact in selected_artifacts:
        if artifact.get("expired") is True:
            if allow_missing:
                continue
            raise CollectorError(f"reviewer artifact {artifact.get('name')!r} is expired")
        artifact_id = artifact.get("id")
        artifact_name = str(artifact.get("name") or "")
        if not isinstance(artifact_id, int):
            raise CollectorError(f"reviewer artifact {artifact_name!r} has no numeric id")
        dest = out_dir / artifact_name
        client.download_artifact_zip(artifact_id, dest)
        downloaded.append(artifact_name)
    if not downloaded:
        if allow_missing:
            return {"ok": False, "reason": "no usable reviewer artifacts", "run_id": run_id}
        raise CollectorError(f"{workflow} run {run_id} artifacts are all expired or unusable")
    attestations, findings = parse_artifact_tree(out_dir)
    if not attestations:
        if allow_missing:
            return {"ok": False, "reason": "no attestations in reviewer artifacts", "run_id": run_id, "artifacts": downloaded}
        raise CollectorError(f"{workflow} run {run_id} produced no attestations")
    _write_json(attestations_out, attestations)
    _write_json(findings_out, findings)
    return {
        "ok": True,
        "run_id": run_id,
        "artifacts": downloaded,
        "attestations": len(attestations),
        "findings": len(findings),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Collect reviewer attestation artifacts for one exact PR head")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--head-sha", required=True)
    parser.add_argument("--workflow", default=DEFAULT_WORKFLOW)
    parser.add_argument("--artifact-prefix", default=DEFAULT_ARTIFACT_PREFIX)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--attestations-out", required=True, type=Path)
    parser.add_argument("--findings-out", required=True, type=Path)
    parser.add_argument("--wait-attempts", type=int, default=0)
    parser.add_argument("--wait-seconds", type=int, default=10)
    parser.add_argument("--allow-missing", action="store_true")
    parser.add_argument("--api-url", default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    try:
        client = GitHubActionsClient(repo=args.repo, token=token, api_url=args.api_url)
        result = collect_attestations(
            client,
            repo=args.repo,
            head_sha=args.head_sha,
            out_dir=args.out_dir,
            attestations_out=args.attestations_out,
            findings_out=args.findings_out,
            workflow=args.workflow,
            artifact_prefix=args.artifact_prefix,
            wait_attempts=max(0, args.wait_attempts),
            wait_seconds=max(0, args.wait_seconds),
            allow_missing=args.allow_missing,
        )
    except CollectorError as exc:
        print(f"collect_reviewer_attestations: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
