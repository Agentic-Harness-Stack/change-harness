"""Read-only C0 root-approval inbox for the local console.

The local console may tell the owner which open pull requests touch C0 paths
and show the one command that starts the guarded approval flow.  It never
receives a root key or passphrase, never signs, and never uploads an approval:
those steps remain in the terminal-owned ``ch root approve`` flow.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..custody import root_approval_flow as flow

ROOT_APPROVALS_SCHEMA = "change-harness/root-approvals/v0.1"
ROOT_APPROVAL_SIGNING_NOTE = (
    "UI 只读列出待 root 审批的 C0 PR，不接收 root 密钥或口令，也不在页面内签名或上传。"
    "请在终端使用 ch root approve <PR> 完成交互式确认、签名、上传和重跑 verdict。"
)


def _safe_error(exc: Exception) -> str:
    text = str(exc).strip()
    first = text.splitlines()[0] if text else exc.__class__.__name__
    return first[:240]


def _empty_document(repo_id: str, full_name: str) -> dict[str, Any]:
    return {
        "schema": ROOT_APPROVALS_SCHEMA,
        "repo": {"repo_id": repo_id, "full_name": full_name},
        "state": "unavailable",
        "available": False,
        "pending": [],
        "layout": None,
        "next_action": None,
        "note": ROOT_APPROVAL_SIGNING_NOTE,
        "errors": [],
        "api": (
            f"/api/v1/repos/{repo_id}/root-approvals" if repo_id else None
        ),
    }


def build_root_approvals(
    entry: Any,
    *,
    forge: Any = None,
) -> dict[str, Any]:
    """Return the local C0 pending-approval inbox without performing writes."""

    repo_id = str(getattr(entry, "repo_id", "") or "")
    full_name = str(getattr(entry, "full_name", "") or "")
    raw_path = str(getattr(entry, "path", "") or "").strip()
    document = _empty_document(repo_id, full_name)
    if not raw_path:
        document["state"] = "blocked"
        document["errors"] = ["仓库检出路径不可用"]
        return document
    root = Path(raw_path).expanduser()
    if not root.is_dir():
        document["state"] = "blocked"
        document["errors"] = ["仓库检出目录不存在"]
        return document

    try:
        layout = flow.detect_layout(root)
        active_forge = forge if forge is not None else flow.GhForge()
        repo = full_name or flow.infer_repo(root)
        rows = flow.pending_approvals(root, repo=repo, forge=active_forge)
    except flow.FlowError as exc:
        message = _safe_error(exc)
        if "gh is not on PATH" in message:
            document["errors"] = [
                "未找到本机 gh；待 root 审批列表需要已登录的 gh CLI。"
            ]
        else:
            document["state"] = "blocked"
            document["errors"] = [message]
        return document
    except Exception as exc:  # noqa: BLE001 - safe browser-facing boundary
        document["state"] = "blocked"
        document["errors"] = [_safe_error(exc)]
        return document

    pending: list[dict[str, Any]] = []
    for row in rows:
        pr = row.get("pr")
        if isinstance(pr, bool) or not isinstance(pr, int):
            continue
        command = f"ch root approve {pr}"
        pending.append(
            {
                "pr": pr,
                "title": str(row.get("title") or ""),
                "state": str(row.get("state") or "awaiting-root-approval"),
                "base_sha": str(row.get("base_sha") or ""),
                "head_sha": str(row.get("head_sha") or ""),
                "c0_paths": [str(path) for path in row.get("c0_paths") or []],
                "approve_command": command,
                "preview_command": f"{command} --dry-run",
                "pr_url": f"https://github.com/{repo}/pull/{pr}",
            }
        )
    pending.sort(key=lambda item: item["pr"])
    document.update(
        {
            "state": "pending" if pending else "empty",
            "available": True,
            "pending": pending,
            "layout": {
                "kind": layout.kind,
                "key_id": layout.key_id,
                "epoch": layout.epoch,
                "ttl_seconds": layout.ttl,
            },
        }
    )
    if pending:
        first = pending[0]
        document["next_action"] = {
            "kind": "terminal",
            "label": "在终端确认并签名",
            "command": first["approve_command"],
            "note": (
                "需要本机离线 root 私钥、cosign、gh 登录和交互式终端确认；"
                "页面不会执行签名或上传。"
            ),
        }
    return document


__all__ = [
    "ROOT_APPROVALS_SCHEMA",
    "ROOT_APPROVAL_SIGNING_NOTE",
    "build_root_approvals",
]
