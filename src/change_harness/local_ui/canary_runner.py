"""Background positive/negative R0 canary execution for the Local UI."""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..cli import protection as protection_cli
from ..hosts.github_admin_api import LocalGitHubTokenProvider

API_ROOT = "https://api.github.com"
POLL_SECONDS = 8.0
POSITIVE_TIMEOUT_SECONDS = 900.0
NEGATIVE_TIMEOUT_SECONDS = 900.0
GITHUB_ACTIONS_APP_ID = 15368

RUNNING: dict[tuple[str, str], str] = {}

Progress = Callable[[str], None]


class CanaryRunError(RuntimeError):
    """Safe canary failure that can be shown in the Local UI."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _state_dir(root: Path | str, repo: str) -> Path:
    return protection_cli.state_root() / "repos" / protection_cli.repo_key(Path(root), repo)


def canary_run_path(root: Path | str, repo: str) -> Path:
    return _state_dir(root, repo) / "canary-run.json"


def canary_report_path(root: Path | str, repo: str) -> Path:
    return _state_dir(root, repo) / "canary.json"


def _write_json(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def read_canary_run(root: Path | str, repo: str) -> dict[str, Any] | None:
    path = canary_run_path(root, repo)
    if not path.is_file():
        return None
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def _github_token() -> str:
    try:
        token = LocalGitHubTokenProvider().token()
    except Exception as exc:  # noqa: BLE001
        raise CanaryRunError(f"无法读取本机 GitHub 凭据：{exc}") from None
    if not token:
        raise CanaryRunError("本机没有可用的 GitHub 凭据；无法创建 canary PR。")
    return token


def _api(token: str, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
    url = path if path.startswith("http") else API_ROOT + path
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "change-harness-local-ui",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        message = ""
        try:
            body = exc.read().decode("utf-8", "replace")
            parsed = json.loads(body)
            if isinstance(parsed, dict):
                message = str(parsed.get("message") or "")
            else:
                message = body[:200]
        except Exception:  # noqa: BLE001
            message = ""
        raise CanaryRunError(f"GitHub {method} {path.split('?', 1)[0]} 失败（{exc.code}）：{message[:200]}") from None
    except urllib.error.URLError as exc:
        raise CanaryRunError(f"GitHub {method} {path.split('?', 1)[0]} 失败：{exc.reason}") from None


def _actor(token: str) -> str:
    user = _api(token, "GET", "/user")
    login = str(user.get("login") or "github-actions[bot]")
    email = f"{user.get('id') or 0}+{login}@users.noreply.github.com"
    return f"{user.get('name') or login} <{email}>"


def _default_branch(token: str, repo: str) -> str:
    info = _api(token, "GET", f"/repos/{repo}")
    return str(info.get("default_branch") or "main")


def _branch_sha(token: str, repo: str, branch: str) -> str:
    quoted = urllib.parse.quote(branch, safe="")
    ref = _api(token, "GET", f"/repos/{repo}/git/ref/heads/{quoted}")
    obj = ref.get("object") if isinstance(ref, dict) else None
    sha = str(obj.get("sha") or "") if isinstance(obj, dict) else ""
    if not sha:
        raise CanaryRunError(f"无法解析 {repo} 的 {branch} 分支 SHA")
    return sha


def _create_branch(token: str, repo: str, branch: str, sha: str) -> None:
    _api(token, "POST", f"/repos/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha})


def _put_file(
    token: str,
    repo: str,
    branch: str,
    path: str,
    content: str,
    message: str,
) -> None:
    encoded_path = urllib.parse.quote(path, safe="/")
    _api(
        token,
        "PUT",
        f"/repos/{repo}/contents/{encoded_path}",
        {
            "message": message,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        },
    )


def _open_pr(token: str, repo: str, title: str, head: str, base: str, body: str) -> dict[str, Any]:
    document = _api(
        token,
        "POST",
        f"/repos/{repo}/pulls",
        {"title": title, "head": head, "base": base, "body": body},
    )
    if not isinstance(document, dict) or "number" not in document:
        raise CanaryRunError("GitHub 未返回创建的 canary PR")
    return document


def _get_pr(token: str, repo: str, number: int) -> dict[str, Any]:
    document = _api(token, "GET", f"/repos/{repo}/pulls/{number}")
    if not isinstance(document, dict):
        raise CanaryRunError("GitHub 返回了无效的 canary PR 响应")
    return document


def _check_runs(token: str, repo: str, sha: str) -> list[dict[str, Any]]:
    data = _api(token, "GET", f"/repos/{repo}/commits/{sha}/check-runs?per_page=100")
    runs = data.get("check_runs") if isinstance(data, dict) else None
    return [item for item in runs if isinstance(item, dict)] if isinstance(runs, list) else []


def _find_check(checks: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    for item in checks:
        if item.get("name") == name:
            return item
    return None


def _delete_branch(token: str, repo: str, branch: str) -> None:
    try:
        _api(token, "DELETE", f"/repos/{repo}/git/refs/heads/{urllib.parse.quote(branch, safe='')}")
    except CanaryRunError:
        pass


def _close_pr(token: str, repo: str, number: int) -> None:
    try:
        _api(token, "PATCH", f"/repos/{repo}/pulls/{number}", {"state": "closed"})
    except CanaryRunError:
        pass


def _parse_time(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _positive_canary(
    token: str,
    repo: str,
    run_id: str,
    actor: str,
    base: str,
    progress: Progress,
) -> dict[str, Any]:
    progress("positive")
    main_sha = _branch_sha(token, repo, base)
    branch = f"change-harness-canary-positive-{run_id}"
    path = f"docs/change-harness-canary-positive-{run_id}.md"
    title = f"docs: add change-harness positive canary {run_id}"
    _create_branch(token, repo, branch, main_sha)
    _put_file(
        token,
        repo,
        branch,
        path,
        "# Change Harness positive canary\n\nDocs-only canary marker created by Local UI validation.\n",
        f"{title}\n\nSigned-off-by: {actor}\n",
    )
    pr = _open_pr(token, repo, title, branch, base, "Docs-only positive canary created by Local UI validation.")
    number = int(pr["number"])
    deadline = time.monotonic() + POSITIVE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        current = _get_pr(token, repo, number)
        if current.get("merged"):
            head_sha = str((current.get("head") or {}).get("sha") or "")
            verdict = _find_check(_check_runs(token, repo, head_sha), "change-harness/verdict")
            app_id = ((verdict or {}).get("app") or {}).get("id") if isinstance((verdict or {}).get("app"), dict) else None
            if (verdict or {}).get("conclusion") != "success" or app_id == GITHUB_ACTIONS_APP_ID:
                raise CanaryRunError("正 canary 已合并，但缺少 App-owned change-harness/verdict success 检查。")
            run_match = re.search(r"/actions/runs/(\d+)", str((verdict or {}).get("details_url") or ""))
            _delete_branch(token, repo, branch)
            return {
                "pr": number,
                "run_id": int(run_match.group(1)) if run_match else None,
                "reason": f"docs-only PR #{number} passed preflight/verify, received App-owned verdict success, and auto-merged.",
            }
        if current.get("state") == "closed":
            raise CanaryRunError(f"正 canary PR #{number} 在自动合并前被关闭。")
        progress("positive-waiting")
        time.sleep(POLL_SECONDS)
    raise CanaryRunError(f"正 canary PR #{number} 等待自动合并超时。")


def _negative_canary(
    token: str,
    repo: str,
    run_id: str,
    actor: str,
    base: str,
    progress: Progress,
) -> dict[str, Any]:
    progress("negative")
    main_sha = _branch_sha(token, repo, base)
    branch = f"change-harness-canary-negative-{run_id}"
    path = f"root/change-harness-canary-negative-{run_id}.txt"
    title = f"test: add change-harness negative canary {run_id}"
    _create_branch(token, repo, branch, main_sha)
    _put_file(
        token,
        repo,
        branch,
        path,
        "C0 negative canary marker. This change must not merge without root approval.\n",
        f"{title}\n\nSigned-off-by: {actor}\n",
    )
    pr = _open_pr(token, repo, title, branch, base, "C0 negative canary created by Local UI validation.")
    number = int(pr["number"])
    started = datetime.now(timezone.utc)
    deadline = time.monotonic() + NEGATIVE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        current = _get_pr(token, repo, number)
        if current.get("merged"):
            raise CanaryRunError(f"反 canary C0 PR #{number} 被意外合并。")
        if current.get("state") == "closed":
            raise CanaryRunError(f"反 canary PR #{number} 在验证完成前被关闭。")
        head_sha = str((current.get("head") or {}).get("sha") or "")
        checks = _check_runs(token, repo, head_sha)
        verdict = _find_check(checks, "change-harness/verdict")
        if verdict and verdict.get("conclusion") == "success":
            raise CanaryRunError(f"反 canary C0 PR #{number} 获得了 success verdict。")
        preflight_ok = any(
            item.get("name") == "change-harness-pr / preflight" and item.get("conclusion") == "success"
            for item in checks
        )
        if preflight_ok:
            runs_data = _api(
                token,
                "GET",
                f"/repos/{repo}/actions/runs?event=workflow_run&per_page=20",
            )
            runs = runs_data.get("workflow_runs") if isinstance(runs_data, dict) else None
            if isinstance(runs, list):
                for run in runs:
                    if not isinstance(run, dict):
                        continue
                    created = _parse_time(str(run.get("created_at") or ""))
                    if (
                        run.get("name") == "change-harness-enforce"
                        and run.get("status") == "completed"
                        and run.get("conclusion") == "failure"
                        and created is not None
                        and created >= started
                    ):
                        _close_pr(token, repo, number)
                        _delete_branch(token, repo, branch)
                        return {
                            "pr": number,
                            "run_id": run.get("id"),
                            "reason": f"C0 root-path PR #{number} was blocked without signed root approval and was closed after evidence capture.",
                        }
        progress("negative-waiting")
        time.sleep(POLL_SECONDS)
    raise CanaryRunError(f"反 canary PR #{number} 等待拒绝结果超时。")


def _execute_canary_run(
    root: Path,
    repo: str,
    run_path: Path,
    record: dict[str, Any],
    token: str,
) -> None:
    key = (str(root.resolve()), repo)

    def progress(step: str) -> None:
        if record.get("step") != step:
            record["step"] = step
            _write_json(run_path, record)

    try:
        base = _default_branch(token, repo)
        actor = _actor(token)
        run_id = str(record["run_id"])
        positive = _positive_canary(token, repo, run_id, actor, base, progress)
        record["positive"] = positive
        _write_json(run_path, record)
        negative = _negative_canary(token, repo, run_id, actor, base, progress)
        record["negative"] = negative
        report = {
            "positive": {"status": "pass", **positive},
            "negative": {"status": "pass", **negative},
        }
        _write_json(canary_report_path(root, repo), report)
        record["status"] = "passed"
        record["report_written_at"] = _now_iso()
        try:
            protection_cli.refresh(root, repo)
        except Exception:  # noqa: BLE001 - the user can refresh the protection snapshot explicitly
            record["snapshot_refresh"] = "failed"
    except Exception as exc:  # noqa: BLE001 - background job records a safe failure
        record["status"] = "failed"
        message = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
        record["error"] = message[:300]
    finally:
        record["finished_at"] = _now_iso()
        _write_json(run_path, record)
        RUNNING.pop(key, None)


def start_canary_run(root: Path | str, repo: str) -> dict[str, Any]:
    root_path = Path(root).resolve()
    key = (str(root_path), repo)
    existing = read_canary_run(root_path, repo)
    if existing is not None and existing.get("status") == "running" and RUNNING.get(key) == existing.get("run_id"):
        return {
            "schema": "change-harness/ui-canary-run/v0.1",
            "ok": True,
            "status": "running",
            "started": False,
            "run": existing,
        }
    token = _github_token()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    record: dict[str, Any] = {
        "schema": "change-harness/ui-canary-run/v0.1",
        "status": "running",
        "run_id": run_id,
        "repo": repo,
        "started_at": _now_iso(),
        "step": "starting",
    }
    run_path = canary_run_path(root_path, repo)
    _write_json(run_path, record)
    RUNNING[key] = run_id
    thread = threading.Thread(
        target=_execute_canary_run,
        args=(root_path, repo, run_path, record, token),
        name=f"change-harness-canary-{run_id}",
        daemon=True,
    )
    thread.start()
    return {
        "schema": "change-harness/ui-canary-run/v0.1",
        "ok": True,
        "status": "running",
        "started": True,
        "run": record,
    }
