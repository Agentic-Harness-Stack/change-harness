"""Single-command C0 root approval flow and pending-approval discovery.

This module keeps the authority boundary intact: it builds unsigned approval
documents, reads local root layout metadata and discovers C0 pull requests. It
never reads a private key, never signs, and never treats a dashboard row or a
GitHub notice as admission. Signing stays in ``root.root_sign`` and upload stays
in ``custody.root_approval_upload``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from ..verification.root_approval import (
    MAX_TTL,
    load_policy_from_path,
    c0_paths_digest,
    default_classifier,
    policy_digest,
)


class FlowError(RuntimeError):
    """The approval flow cannot proceed; nothing was signed or uploaded."""


@dataclass(frozen=True)
class ApprovalLayout:
    kind: str
    policy: Path
    key_id: str
    epoch: int
    ttl: int
    public_key: Path | None = None
    gates: Path | None = None
    revocations: Path | None = None
    base_repo: Path | None = None


@dataclass(frozen=True)
class PullSnapshot:
    repo: str
    number: int
    title: str
    base_sha: str
    head_sha: str
    state: str
    head_repo: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class Forge(Protocol):
    def pull(self, repo: str, pr: int) -> PullSnapshot: ...
    def changed_files(self, repo: str, pr: int) -> list[str]: ...
    def open_pulls(self, repo: str) -> list[PullSnapshot]: ...


def _yaml_load(path: Path) -> dict[str, Any]:
    from ..hosts.consumer_config import ConsumerConfigError, parse_yaml

    try:
        data = parse_yaml(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, ConsumerConfigError) as exc:
        raise FlowError(f"{path} is unreadable: {exc}") from exc
    if not isinstance(data, dict):
        raise FlowError(f"{path} must be a mapping")
    return data


def _positive_int(value: object, name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise FlowError(f"{name} must be an integer >= {minimum}")
    return value


def _ttl_value(raw: object | None) -> int | None:
    if raw is None:
        return None
    ttl = _positive_int(raw, "approval_ttl_seconds", minimum=1)
    if timedelta(seconds=ttl) > MAX_TTL:
        raise FlowError(
            f"approval_ttl_seconds exceeds the 72 hour ceiling "
            f"({int(MAX_TTL.total_seconds())}s)"
        )
    return ttl


def _trustee_choice(root: Path, roles: set[str], *, fingerprint: str | None = None) -> tuple[str, Path | None, int | None]:
    path = root / "root" / "trustees.yaml"
    if not path.is_file():
        raise FlowError(f"{path} is missing; root layout is incomplete")
    data = _yaml_load(path)
    trustees = data.get("trustees")
    if not isinstance(trustees, list) or not trustees:
        raise FlowError(f"{path} has no trustees")
    candidates: list[dict[str, Any]] = []
    for item in trustees:
        if not isinstance(item, dict):
            continue
        item_roles = item.get("roles")
        if not isinstance(item_roles, list) or not roles.intersection(str(r) for r in item_roles):
            continue
        if fingerprint is not None and str(item.get("fingerprint", "")).lower() != fingerprint.lower():
            continue
        candidates.append(item)
    if fingerprint is None and len(candidates) > 1:
        # Prefer a single root role if multiple roles match; otherwise ambiguous.
        root_roles = {"root"}
        narrowed = [item for item in candidates if root_roles.intersection(str(r) for r in item.get("roles", []))]
        if len(narrowed) == 1:
            candidates = narrowed
    if len(candidates) != 1:
        raise FlowError(
            f"{path} must identify exactly one root/c0-approver trustee"
            + (" matching root_fingerprint" if fingerprint else "")
            + f" (found {len(candidates)})"
        )
    trustee = candidates[0]
    key_id = trustee.get("key_id")
    if not isinstance(key_id, str) or not key_id.strip():
        raise FlowError(f"{path} trustee has no key_id")
    public_key = trustee.get("public_key_file")
    public_path = root / str(public_key) if isinstance(public_key, str) and public_key else None
    ttl = _ttl_value(trustee.get("approval_ttl_seconds"))
    return key_id.strip(), public_path, ttl


def detect_layout(
    root: Path,
    *,
    policy: Path | None = None,
    key_id: str | None = None,
    epoch: int | None = None,
    ttl: int | None = None,
    base_repo: Path | None = None,
) -> ApprovalLayout:
    """Resolve lightweight/full root layout without relying on manual flags."""
    root = root.resolve()
    lightweight = root / "root" / "lightweight-policy.json"
    gates = root / "root" / "gates.lock"
    revocations = root / "root" / "revocations.json"
    has_light = lightweight.is_file()
    has_full = gates.is_file() or revocations.is_file()
    if has_light and has_full:
        raise FlowError(
            "ambiguous root layout: root/lightweight-policy.json and "
            "root/gates.lock/revocations.json both exist"
        )
    if not has_light and not has_full:
        raise FlowError(
            "no recognisable root layout: expected root/lightweight-policy.json "
            "or root/gates.lock + root/revocations.json"
        )

    if has_light:
        try:
            light = json.loads(lightweight.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise FlowError(f"{lightweight} is unreadable: {exc}") from exc
        if not isinstance(light, dict):
            raise FlowError(f"{lightweight} must be a JSON object")
        root_fp = light.get("root_fingerprint")
        key, public_key, trustee_ttl = _trustee_choice(
            root, {"root", "c0-approver"}, fingerprint=str(root_fp) if isinstance(root_fp, str) else None
        )
        if key_id is not None and key_id != key:
            raise FlowError(
                f"key_id {key_id!r} does not match root trustee {key!r}"
            )
        policy_path = Path(policy).resolve() if policy is not None else (root / "policies" / "consumer.policy.json")
        if not policy_path.is_file():
            raise FlowError(f"consumer risk policy is missing: {policy_path}")
        file_epoch = _positive_int(light.get("epoch"), "lightweight-policy epoch")
        if epoch is not None and epoch != file_epoch:
            raise FlowError(
                f"epoch {epoch} does not match root/lightweight-policy.json epoch {file_epoch}"
            )
        chosen_ttl = ttl if ttl is not None else _ttl_value(light.get("approval_ttl_seconds")) or trustee_ttl or 86400
        return ApprovalLayout(
            kind="lightweight",
            policy=policy_path,
            key_id=key,
            epoch=file_epoch,
            ttl=chosen_ttl,
            public_key=public_key,
            gates=None,
            revocations=None,
            base_repo=None,
        )

    if not gates.is_file() or not revocations.is_file():
        raise FlowError(
            "full root layout must carry both root/gates.lock and root/revocations.json"
        )
    key, public_key, trustee_ttl = _trustee_choice(root, {"root", "c0-approver"})
    if key_id is not None and key_id != key:
        raise FlowError(f"key_id {key_id!r} does not match root trustee {key!r}")
    base = base_repo.resolve() if base_repo is not None else root
    if policy is not None:
        policy_path = Path(policy).resolve()
    else:
        candidate = root / "policies" / "change-harness.policy.json"
        policy_path = candidate if candidate.is_file() else base / "policies" / "change-harness.policy.json"
    if not policy_path.is_file():
        raise FlowError(
            f"full-layout risk policy is missing: {policy_path}; "
            "pass --base-repo <change-harness checkout> or --policy <policy>"
        )
    file_epoch = _read_gates_epoch(gates)
    if epoch is not None and epoch != file_epoch:
        raise FlowError(f"epoch {epoch} does not match gates.lock epoch {file_epoch}")
    chosen_ttl = ttl if ttl is not None else trustee_ttl or 86400
    return ApprovalLayout(
        kind="full",
        policy=policy_path,
        key_id=key,
        epoch=file_epoch,
        ttl=chosen_ttl,
        public_key=public_key,
        gates=gates,
        revocations=revocations,
        base_repo=base,
    )


def _read_gates_epoch(path: Path) -> int:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise FlowError(f"{path} is unreadable: {exc}") from exc
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == "epoch":
            try:
                return _positive_int(int(value.strip()), "gates.lock epoch")
            except ValueError as exc:
                raise FlowError("gates.lock epoch is not an integer") from exc
    raise FlowError("gates.lock has no epoch")


def detect_workflow(root: Path, *, override: str | None = None) -> str:
    """Return the consumer verdict workflow that accepts root approval upload."""
    workflows = root / ".github" / "workflows"
    if override is not None:
        name = Path(override).name
        if not (workflows / name).is_file():
            raise FlowError(f"workflow {name!r} does not exist under {workflows}")
        return name
    candidates: list[str] = []
    if workflows.is_dir():
        for path in sorted(workflows.iterdir()):
            if path.suffix not in {".yml", ".yaml"} or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "root_approval_b64" in text and "root_approval_bundle_b64" in text:
                candidates.append(path.name)
    if not candidates:
        raise FlowError(
            f"no root-approval upload workflow found under {workflows}; "
            "expected a verdict workflow with root_approval_b64 inputs"
        )
    for preferred in ("change-harness-verdict.yml", "verdict.yml"):
        if preferred in candidates:
            return preferred
    if len(candidates) == 1:
        return candidates[0]
    raise FlowError(
        "multiple root-approval upload workflows found: " + ", ".join(candidates)
    )


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        raise FlowError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def changed_paths(repo: Path, base: str, head: str) -> list[str]:
    out = _git(repo, "diff", "--name-only", "-z", "--no-renames", base, head)
    return [item for item in out.split("\0") if item]


def build_document(
    *,
    repo: str,
    base: str,
    head: str,
    repo_dir: Path,
    layout: ApprovalLayout,
    main_ref: str = "origin/main",
    now: datetime | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build the unsigned root-approval document and a display summary."""
    actual_head = _git(repo_dir, "rev-parse", "HEAD")
    if actual_head != head:
        raise FlowError(
            f"--head {head} is not HEAD ({actual_head}); check out the exact PR head"
        )
    merge_base = _git(repo_dir, "merge-base", head, main_ref)
    if merge_base != base:
        raise FlowError(
            f"base {base} is not the merge base of {head} with {main_ref} ({merge_base})"
        )
    tree = _git(repo_dir, "rev-parse", f"{head}^{{tree}}")
    policy = load_policy_from_path(layout.policy)
    classify = default_classifier(policy)
    paths = changed_paths(repo_dir, base, head)
    c0_paths = [path for path in paths if classify(path) == "C0"]
    moment = now or datetime.now(UTC).replace(microsecond=0)
    document = {
        "schema": "change-harness/root-approval/v0.1",
        "repo": repo,
        "base_sha": base,
        "head_sha": head,
        "result_tree_sha": tree,
        "c0_paths_digest": c0_paths_digest(policy, classify, paths),
        "policy_digest": policy_digest(policy),
        "epoch": layout.epoch,
        "nonce": secrets.token_hex(16),
        "approved_at": moment.isoformat().replace("+00:00", "Z"),
        "expires_at": (moment + timedelta(seconds=layout.ttl)).isoformat().replace("+00:00", "Z"),
        "root_key_id": layout.key_id,
        "signature": {"alg": "cosign-ecdsa-sha2-384", "sig": "UNSIGNED"},
    }
    summary = {
        "kind": layout.kind,
        "policy": str(layout.policy),
        "policy_digest": document["policy_digest"],
        "epoch": layout.epoch,
        "key_id": layout.key_id,
        "ttl_seconds": layout.ttl,
        "expires_at": document["expires_at"],
        "changed_paths": len(paths),
        "c0_paths": c0_paths,
    }
    return document, summary


def pending_approvals(root: Path, *, repo: str, forge: Forge) -> list[dict[str, Any]]:
    """Return C0 PRs currently awaiting a root approval (advisory, read-only)."""
    layout = detect_layout(root)
    policy = load_policy_from_path(layout.policy)
    classify = default_classifier(policy)
    pending: list[dict[str, Any]] = []
    for pull in forge.open_pulls(repo):
        if pull.state != "open":
            continue
        files = forge.changed_files(repo, pull.number)
        c0 = [path for path in files if classify(path) == "C0"]
        if not c0:
            continue
        pending.append(
            {
                "repo": repo,
                "pr": pull.number,
                "title": pull.title,
                "state": "awaiting-root-approval",
                "base_sha": pull.base_sha,
                "head_sha": pull.head_sha,
                "c0_paths": c0,
                "created_at": pull.created_at,
                "updated_at": pull.updated_at,
                "next_action": f"ch root approve {pull.number}",
            }
        )
    return pending


def approval_history_path() -> Path:
    """Local advisory record of successful root approvals (no secret material)."""

    override = os.environ.get("CHANGE_HARNESS_ROOT_APPROVAL_STATE")
    if override:
        return Path(override).expanduser()
    from .. import resources

    return resources.state_home() / "root-approval-history.json"


def _history_key(repo: str, pr: int) -> str:
    return f"{repo}#{pr}"


def load_approval_history(path: Path | None = None) -> dict[str, dict[str, Any]]:
    history_path = path or approval_history_path()
    try:
        raw = json.loads(history_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def record_approval(
    repo: str,
    pr: int,
    *,
    base_sha: str,
    head_sha: str,
    approved_at: str,
    expires_at: str,
    workflow: str,
    approval_sha256: str,
    path: Path | None = None,
) -> dict[str, Any]:
    history_path = path or approval_history_path()
    record = {
        "repo": repo,
        "pr": int(pr),
        "base_sha": base_sha,
        "head_sha": head_sha,
        "approved_at": approved_at,
        "expires_at": expires_at,
        "workflow": workflow,
        "approval_sha256": approval_sha256,
    }
    history = load_approval_history(history_path)
    history[_history_key(repo, pr)] = record
    try:
        history_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = history_path.with_name(f".{history_path.name}.tmp")
        tmp.write_text(json.dumps(history, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(history_path)
    except OSError:
        pass
    return record


def approval_state(
    repo: str,
    pr: int,
    *,
    head_sha: str,
    now: datetime | None = None,
    path: Path | None = None,
) -> dict[str, Any] | None:
    record = load_approval_history(path).get(_history_key(repo, pr))
    if record is None:
        return None
    moment = now or datetime.now(UTC)
    if str(record.get("head_sha") or "") != head_sha:
        return {**record, "state": "head-moved", "next_action": f"ch root approve {pr}"}
    expires_raw = str(record.get("expires_at") or "")
    try:
        expires = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
    except ValueError:
        return {**record, "state": "expired", "next_action": f"ch root approve {pr}"}
    if expires <= moment:
        return {**record, "state": "expired", "next_action": f"ch root approve {pr}"}
    return {**record, "state": "approved-awaiting-verdict", "next_action": "wait for verdict rerun"}


class GhForge:
    """GitHub REST adapter using the owner's existing ``gh`` authentication."""

    def __init__(self, *, timeout: float = 60.0) -> None:
        self._gh = _which_gh()
        self._timeout = timeout

    def _api(self, *args: str) -> str:
        try:
            proc = subprocess.run(
                [self._gh, "api", *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=self._timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise FlowError(f"gh api timed out after {self._timeout}s") from exc
        if proc.returncode != 0:
            raise FlowError(f"gh api {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc.stdout

    def pull(self, repo: str, pr: int) -> PullSnapshot:
        raw = self._api(f"repos/{repo}/pulls/{pr}")
        data: Any = json.loads(raw)
        if not isinstance(data, dict):
            raise FlowError(f"PR #{pr} metadata is not an object")
        base_data = data.get("base")
        base: dict[str, Any] = base_data if isinstance(base_data, dict) else {}
        head_data = data.get("head")
        head: dict[str, Any] = head_data if isinstance(head_data, dict) else {}
        head_repo_data = head.get("repo")
        head_repo: dict[str, Any] = head_repo_data if isinstance(head_repo_data, dict) else {}
        return PullSnapshot(
            repo=repo,
            number=int(data.get("number", pr)),
            title=str(data.get("title", "")),
            base_sha=str(base.get("sha", "")),
            head_sha=str(head.get("sha", "")),
            state=str(data.get("state", "")),
            head_repo=head_repo.get("full_name"),
        )

    def changed_files(self, repo: str, pr: int) -> list[str]:
        raw = self._api(
            "--paginate",
            f"repos/{repo}/pulls/{pr}/files?per_page=100",
            "--jq",
            ".[].filename",
        )
        return [line.strip() for line in raw.splitlines() if line.strip()]

    def open_pulls(self, repo: str) -> list[PullSnapshot]:
        raw = self._api(
            "--paginate",
            f"repos/{repo}/pulls?state=open&per_page=100",
            "--jq",
            '.[] | [.number, .title, .base.sha, .head.sha, .state, (.head.repo.full_name // ""), (.created_at // ""), (.updated_at // "")] | @tsv',
        )
        pulls: list[PullSnapshot] = []
        for line in raw.splitlines():
            parts = line.split("	")
            if len(parts) == 6:
                parts = parts + ["", ""]
            if len(parts) != 8:
                continue
            number, title, base_sha, head_sha, state, head_repo, created_at, updated_at = parts
            pulls.append(
                PullSnapshot(
                    repo=repo,
                    number=int(number),
                    title=title,
                    base_sha=base_sha,
                    head_sha=head_sha,
                    state=state,
                    head_repo=head_repo or None,
                    created_at=created_at or None,
                    updated_at=updated_at or None,
                )
            )
        return pulls


def _which_gh() -> str:
    import shutil
    gh = shutil.which("gh")
    if gh is None:
        raise FlowError("gh is not on PATH; root approval requires GitHub CLI authentication")
    return gh


def infer_repo(root: Path) -> str:
    """Resolve owner/name from change-harness.yaml, then origin remote."""
    root = root.resolve()
    config = root / "change-harness.yaml"
    if config.is_file():
        data = _yaml_load(config)
        repo = data.get("repo")
        if isinstance(repo, str) and "/" in repo:
            return repo.strip()
    proc = subprocess.run(
        ["git", "-C", str(root), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode == 0:
        url = proc.stdout.strip()
        match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
        if match:
            return match.group(1)
    raise FlowError("cannot infer repository; pass --repo owner/name")


def approve_pr(
    pr: int,
    *,
    repo: str,
    root: Path,
    key: Path,
    cosign: str = "cosign",
    workflow: str | None = None,
    dry_run: bool = False,
    forge: Forge | None = None,
    confirm: Callable[[str], bool] | None = None,
    out: Any = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Prepare, confirm, sign, verify, upload and re-trigger one C0 approval.

    The caller owns the offline key. This function never reads a key except
    through ``root_sign.cosign_signer`` and never prints the key material. An
    injected ``confirm`` is used by tests; the CLI omits it so
    ``root_sign.operator_confirmed`` enforces an interactive TTY.
    """
    import sys
    from ..root import root_sign
    from ..verification import root_approval as approval_module
    from . import root_approval_upload as upload_module

    stream = out or sys.stdout
    root = root.resolve()
    active_forge = forge or GhForge()
    pull = active_forge.pull(repo, pr)
    if pull.state != "open":
        raise FlowError(f"PR #{pr} is not open (state={pull.state!r}); refusing to approve")
    if pull.head_repo and pull.head_repo.lower() != repo.lower():
        raise FlowError(
            f"PR #{pr} head is from {pull.head_repo!r}, not {repo!r}; refusing a fork approval"
        )
    if not key.is_file():
        raise FlowError(f"root signing key is missing: {key}")
    gh = _which_gh()
    with tempfile.TemporaryDirectory(prefix="ch-root-approve-") as tmp:
        work = Path(tmp) / "work"
        _git(root, "fetch", "origin", "main")
        try:
            _git(root, "fetch", "origin", f"refs/pull/{pr}/head")
        except FlowError:
            # A local repository may already have the PR commit; confirm it
            # before creating the disposable worktree.
            _git(root, "cat-file", "-e", f"{pull.head_sha}^{{commit}}")
        _git(root, "worktree", "add", "--detach", str(work), pull.head_sha)
        try:
            actual = _git(work, "rev-parse", "HEAD")
            if actual != pull.head_sha:
                raise FlowError(f"checked-out head {actual} != live PR head {pull.head_sha}")
            base = _git(work, "merge-base", pull.head_sha, "origin/main")
            layout = detect_layout(work)
            selected = detect_workflow(work, override=workflow)
            document, summary = build_document(
                repo=repo,
                base=base,
                head=pull.head_sha,
                repo_dir=work,
                layout=layout,
                now=now,
            )
            summary = {"pr": pr, "title": pull.title, **summary, "workflow": selected}
            stream.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")
            stream.flush()
            if dry_run:
                return {"ok": True, "dry_run": True, "summary": summary}
            prompt = f"Approve PR #{pr} at {pull.head_sha} with root key {layout.key_id}? [y/N] "
            if confirm is not None:
                accepted = confirm(prompt)
            else:
                accepted = root_sign.operator_confirmed(prompt)
            if not accepted:
                raise FlowError("approval was not confirmed; nothing was signed or uploaded")
            approval_dir = Path(tmp) / "approval"
            approval_dir.mkdir(mode=0o700)
            document_path = approval_dir / approval_module.DOCUMENT_NAME
            document_path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            bundle_path = root_sign.default_bundle_path(document_path)
            root_sign.sign_document(
                document_path,
                key_id=layout.key_id,
                signer=root_sign.cosign_signer(cosign, key),
                out=bundle_path,
                payload_binder=approval_module.bind_approval_payload,
            )
            if layout.public_key is None or not layout.public_key.is_file():
                raise FlowError("root public key is missing from the detected trustee layout")
            verifier = root_sign.cosign_verifier(cosign, layout.public_key)
            result = root_sign.verify_root_document(
                document_path,
                bundle_path,
                verifier=verifier,
                known_key_ids={layout.key_id},
                signed_payload=approval_module.bind_approval_payload,
            )
            if result.verdict != root_sign.VERDICT_OK:
                raise FlowError(f"freshly signed approval did not verify: {result.detail}")
            dispatch_started = datetime.now(UTC)

            def dispatch(name: str, body: Mapping[str, Any]) -> None:
                proc = subprocess.run(
                    [
                        gh,
                        "api",
                        "--method",
                        "POST",
                        f"repos/{repo}/actions/workflows/{name}/dispatches",
                        "--input",
                        "-",
                    ],
                    input=json.dumps(body).encode("utf-8"),
                    capture_output=True,
                    check=False,
                )
                if proc.returncode != 0:
                    raise upload_module.UploadError(
                        f"gh api dispatch failed: {proc.stderr.decode('utf-8', 'replace').strip()}"
                    )

            upload_module.upload(
                document_path,
                bundle_path,
                pr=pr,
                dispatch=dispatch,
                workflow=selected,
                repo=repo,
                live_head=pull.head_sha,
            )
            trigger = _trigger_verdict_rerun(
                repo=repo,
                head=pull.head_sha,
                workflow=selected,
                gh=gh,
                after=dispatch_started,
                timeout_seconds=180,
                work=work,
            )
            approval_sha = "sha256:" + hashlib.sha256(document_path.read_bytes()).hexdigest()
            record_approval(
                repo,
                pr,
                base_sha=pull.base_sha,
                head_sha=pull.head_sha,
                approved_at=str(document.get("approved_at") or ""),
                expires_at=str(document.get("expires_at") or ""),
                workflow=selected,
                approval_sha256=approval_sha,
            )
            return {
                "ok": True,
                "pr": pr,
                "head_sha": pull.head_sha,
                "workflow": selected,
                "approval_sha256": approval_sha,
                "verdict_rerun": trigger,
            }
        finally:
            subprocess.run(
                ["git", "-C", str(root), "worktree", "remove", "--force", str(work)],
                capture_output=True,
                check=False,
            )


def _triggering_workflow_names(work: Path, workflow: str) -> list[str]:
    workflow_path = work / ".github" / "workflows" / workflow
    try:
        text = workflow_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    match = re.search(r"(?m)^\s*workflows:\s*\[([^\]]*)\]", text)
    if not match:
        return []
    return [
        item.strip().strip('"').strip("'")
        for item in match.group(1).split(",")
        if item.strip().strip('"').strip("'")
    ]


def _trigger_verdict_rerun(
    *,
    repo: str,
    head: str,
    workflow: str,
    gh: str,
    after: datetime,
    timeout_seconds: int,
    work: Path | None = None,
) -> dict[str, Any]:
    """Wait for the upload dispatch run, then rerun the PR workflow that triggers verdict."""
    deadline = time.monotonic() + timeout_seconds
    upload_run: int | None = None
    while time.monotonic() < deadline:
        proc = subprocess.run(
            [gh, "run", "list", "--repo", repo, "--workflow", workflow, "--event", "workflow_dispatch", "--limit", "10", "--json", "databaseId,createdAt,status,conclusion"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if proc.returncode == 0:
            try:
                runs = json.loads(proc.stdout)
            except ValueError:
                runs = []
            for run in runs:
                created = str(run.get("createdAt", ""))
                try:
                    created_at = datetime.fromisoformat(created.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if created_at >= after.replace(microsecond=0) and run.get("status") == "completed":
                    upload_run = int(run["databaseId"])
                    if run.get("conclusion") != "success":
                        raise FlowError(
                            f"root-approval upload run {upload_run} failed ({run.get('conclusion')}); "
                            "inspect it before approving again"
                        )
                    break
            if upload_run is not None:
                break
        time.sleep(2)
    if upload_run is None:
        raise FlowError(
            f"root-approval upload dispatch did not complete within {timeout_seconds}s; "
            f"inspect `gh run list --repo {repo} --workflow {workflow}` and rerun verdict manually"
        )
    names = _triggering_workflow_names(work, workflow) if work is not None else []
    if not names:
        names = ["evidence"]
    proc = subprocess.run(
        [gh, "api", f"repos/{repo}/actions/runs?head_sha={head}&event=pull_request&per_page=100"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        raise FlowError(f"cannot list PR verification runs: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    lowered = {name.casefold() for name in names}
    runs = [
        run for run in data.get("workflow_runs", [])
        if str(run.get("name") or "").casefold() in lowered
        and str(run.get("status")) == "completed"
        and str(run.get("conclusion")) == "success"
    ]
    if not runs:
        raise FlowError(
            f"approval uploaded in run {upload_run}, but no completed successful "
            f"{', '.join(names)} run exists for PR head {head}; "
            "push a no-op commit or rerun the PR verification workflow"
        )
    latest = max(runs, key=lambda run: str(run.get("updated_at") or run.get("created_at") or ""))
    rerun_id = int(latest["id"])
    proc = subprocess.run(
        [gh, "run", "rerun", str(rerun_id), "--repo", repo],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        raise FlowError(f"verification rerun {rerun_id} failed: {proc.stderr.strip()}")
    return {"upload_run_id": upload_run, "trigger_run_id": rerun_id, "trigger_workflows": names}
