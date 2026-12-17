from __future__ import annotations

import http.client
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.local_ui import server as ui_server

TOKEN = "ui-ci-binding-test-token"
SECRET_TOKEN = "ghs_ciBindingSecretInstallationToken1234567890"
HEAD = "a" * 40
OTHER_HEAD = "b" * 40
REPO_SLUG = "acme/demo"


class FakeResponse:
    def __init__(self, status: int, payload: object = None) -> None:
        self.status = status
        self.payload = payload


class FakeTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str | None]] = []
        self.response: object = FakeResponse(200, {"check_runs": []})
        self.error: Exception | None = None

    def set_runs(self, *runs: dict[str, object]) -> None:
        self.error = None
        self.response = FakeResponse(
            200, {"total_count": len(runs), "check_runs": list(runs)}
        )

    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: object = None,
    ) -> object:
        self.calls.append((method, url, token))
        if self.error is not None:
            raise self.error
        return self.response


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def make_check_run(
    *,
    name: str = "quality",
    head_sha: str | None = None,
    status: str = "completed",
    conclusion: str | None = "success",
    app_id: int | None = 15368,
    installation_id: int | None = 42,
    repo: str | None = REPO_SLUG,
    run_id: int = 101,
) -> dict[str, object]:
    run: dict[str, object] = {
        "id": run_id,
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "head_sha": head_sha or HEAD,
        "app": {"id": app_id, "slug": "github-actions"} if app_id is not None else None,
        "installation_id": installation_id,
        "repository": {"full_name": repo},
        "output": {"text": f"log {SECRET_TOKEN}"},
    }
    return run


class CiBindingHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.make_repo(
            "repo",
            "https://github.com/acme/demo.git",
            {
                ".github/workflows/ci.yml": (
                    "name: CI\n"
                    "on: [pull_request]\n"
                    "jobs:\n"
                    "  quality:\n"
                    "    name: quality\n"
                    "    runs-on: ubuntu-latest\n"
                    "    steps:\n"
                    "      - run: python -m pytest\n"
                )
            },
        )
        self.head = self.git_head(self.root)
        self.ci_state_dir = self.base / "ci-state"
        self.workspace_path = self.base / "workspace.json"
        self._servers: list[tuple[ui_server.UiServer, threading.Thread]] = []

    def tearDown(self) -> None:
        for server, thread in self._servers:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def make_repo(
        self, name: str, remote: str, files: dict[str, str]
    ) -> Path:
        root = self.base / name
        root.mkdir(parents=True, exist_ok=True)
        for relative, text in files.items():
            write(root / relative, text)
        git(root, "init", "-q")
        git(root, "checkout", "-q", "-b", "main")
        git(root, "config", "user.email", "ci-binding@example.com")
        git(root, "config", "user.name", "CI Binding Test")
        git(root, "add", ".")
        git(root, "commit", "-qm", "init")
        git(root, "remote", "add", "origin", remote)
        return root

    def git_head(self, root: Path) -> str:
        completed = git(root, "rev-parse", "HEAD")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return completed.stdout.strip().lower()

    def start_server(
        self,
        root: Path,
        slug: str,
        *,
        transport: FakeTransport | None = None,
        token_provider: object = None,
        workspace_path: Path | None = None,
    ) -> tuple[int, str]:
        server = ui_server.create_server(
            root,
            slug,
            port=0,
            token=TOKEN,
            workspace_path=workspace_path or self.workspace_path,
            ci_state_dir=self.ci_state_dir,
            ci_transport=transport,
            ci_token_provider=token_provider,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self._servers.append((server, thread))
        entry = server.workspace.active()
        assert entry is not None
        return server.server_address[1], entry.repo_id

    def request(
        self,
        port: int,
        path: str,
        *,
        method: str = "GET",
        body: dict[str, object] | None = None,
    ) -> tuple[int, dict[str, object]]:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        raw: bytes | None = None
        if body is not None:
            raw = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
            headers["Origin"] = f"http://127.0.0.1:{port}"
        connection.request(method, path, body=raw, headers=headers)
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        document = json.loads(payload.decode("utf-8"))
        return response.status, document

    def get_binding(
        self, port: int, repo_id: str, *, query: str = ""
    ) -> tuple[int, dict[str, object]]:
        return self.request(
            port, f"/api/v1/repos/{repo_id}/ci-binding{query}"
        )

    def action(
        self,
        port: int,
        repo_id: str,
        body: dict[str, object],
    ) -> tuple[int, dict[str, object]]:
        return self.request(
            port,
            f"/api/v1/repos/{repo_id}/actions/ci-binding",
            method="POST",
            body=body,
        )

    def preview_and_confirm(
        self,
        port: int,
        repo_id: str,
        payload: dict[str, object],
    ) -> dict[str, object]:
        status, preview = self.action(
            port, repo_id, {"preview": True, **payload}
        )
        self.assertEqual(status, 200, preview)
        confirm_body = {
            "preview": False,
            **payload,
            "preview_token": preview["preview_token"],
        }
        status, confirmed = self.action(port, repo_id, confirm_body)
        self.assertEqual(status, 200, confirmed)
        return confirmed

    def test_unbound_github_is_candidates_only_and_never_calls_transport(self) -> None:
        transport = FakeTransport()
        transport.error = AssertionError("unbound must not observe")
        port, repo_id = self.start_server(
            self.root,
            REPO_SLUG,
            transport=transport,
            token_provider=lambda: SECRET_TOKEN,
        )
        status, document = self.get_binding(port, repo_id)
        self.assertEqual(status, 200)
        self.assertEqual(document["schema"], "change-harness/ci-binding/v0.1")
        self.assertEqual(document["host"], "github")
        self.assertEqual(document["status"], "unbound")
        self.assertEqual(document["evidence_obs"], "unobserved")
        self.assertIsNone(document["binding"])
        self.assertIn("quality", document["candidate_check_names"])
        self.assertEqual(document["observed_check_names"], [])
        self.assertEqual(
            document["candidates"][0]["workflow"], ".github/workflows/ci.yml"
        )
        self.assertEqual(document["candidates"][0]["job"], "quality")
        self.assertFalse(document["protected"])
        self.assertFalse(document["passing"])
        self.assertFalse(document["authorizes_merge"])
        self.assertFalse(document["claims_protection"])
        self.assertFalse(document["claims_passing_verdict"])
        self.assertIsNone(document["head_sha"])
        self.assertEqual(document["local_head_sha"], self.head)
        self.assertTrue(document["supported"])
        self.assertEqual(document["live_support"], "implemented_unverified")
        self.assertEqual(transport.calls, [])
        self.assertNotIn(SECRET_TOKEN, json.dumps(document))

    def test_preview_confirm_store_is_non_secret_and_observation_needs_real_check_run(self) -> None:
        port1, repo_id = self.start_server(self.root, REPO_SLUG)
        payload = {
            "workflow": ".github/workflows/ci.yml",
            "job": "quality",
        }
        status, preview = self.action(
            port1, repo_id, {"preview": True, **payload}
        )
        self.assertEqual(status, 200, preview)
        self.assertTrue(preview["preview"])
        self.assertEqual(preview["repo"], REPO_SLUG)
        self.assertEqual(preview["protected_branch"], "main")
        self.assertEqual(preview["workflow"], ".github/workflows/ci.yml")
        self.assertEqual(preview["job"], "quality")
        self.assertEqual(preview["expected_check_names"], ["quality"])
        self.assertEqual(preview["local_head_sha"], self.head)
        self.assertEqual(preview["binding"]["branch"], "main")
        self.assertEqual(preview["binding"]["repo"], REPO_SLUG)
        self.assertFalse(preview["writes_repository"])
        self.assertFalse(preview["protected"])
        self.assertFalse(preview["passing"])
        token = preview["preview_token"]
        self.assertIsInstance(token, str)
        self.assertTrue(token)
        self.assertNotIn(str(self.root), json.dumps(preview))
        status, still_unbound = self.get_binding(port1, repo_id)
        self.assertEqual(still_unbound["status"], "unbound")

        status, error = self.action(
            port1, repo_id, {"preview": False, **payload}
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_required")

        status, error = self.action(
            port1,
            repo_id,
            {
                "preview": False,
                "workflow": ".github/workflows/ci.yml",
                "job": "quality",
                "expected_check_names": ["other"],
                "preview_token": token,
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")

        status, confirmed = self.action(
            port1,
            repo_id,
            {
                "preview": False,
                **payload,
                "preview_token": token,
            },
        )
        self.assertEqual(status, 200, confirmed)
        self.assertTrue(confirmed["bound"])
        self.assertEqual(confirmed["status"], "bound")
        self.assertEqual(confirmed["evidence_obs"], "unobserved")
        self.assertFalse(confirmed["protected"])
        self.assertFalse(confirmed["passing"])

        state_files = sorted(self.ci_state_dir.glob("ci-binding-*.json"))
        self.assertEqual(len(state_files), 1)
        state_text = state_files[0].read_text(encoding="utf-8")
        saved = json.loads(state_text)
        self.assertEqual(saved["binding"]["repo"], REPO_SLUG)
        self.assertEqual(saved["binding"]["branch"], "main")
        self.assertEqual(saved["binding"]["workflow"], ".github/workflows/ci.yml")
        self.assertEqual(saved["binding"]["job"], "quality")
        self.assertNotIn(SECRET_TOKEN, state_text)
        self.assertNotIn(str(self.root), state_text)
        if os.name != "nt":
            self.assertEqual(state_files[0].stat().st_mode & 0o777, 0o600)

        status, awaiting = self.get_binding(port1, repo_id)
        self.assertEqual(status, 200)
        self.assertEqual(awaiting["status"], "awaiting_auth")
        self.assertEqual(awaiting["evidence_obs"], "unobserved")
        self.assertEqual(awaiting["observed_check_names"], [])
        self.assertEqual(awaiting["binding"]["observed_check_names"], [])
        self.assertEqual(awaiting["reason_code"], "auth_required")
        self.assertFalse(awaiting["protected"])
        self.assertFalse(awaiting["passing"])

        transport = FakeTransport()
        transport.set_runs(make_check_run(head_sha=self.head))
        port2, repo_id2 = self.start_server(
            self.root,
            REPO_SLUG,
            transport=transport,
            token_provider=lambda: SECRET_TOKEN,
        )
        self.assertEqual(repo_id2, repo_id)
        status, observed = self.get_binding(port2, repo_id)
        self.assertEqual(status, 200)
        self.assertEqual(observed["status"], "observed")
        self.assertEqual(observed["evidence_obs"], "observed")
        self.assertEqual(observed["observed_check_names"], ["quality"])
        self.assertEqual(
            observed["binding"]["observed_check_names"], ["quality"]
        )
        self.assertIn("quality", observed["candidate_check_names"])
        self.assertEqual(observed["observed_checks"][0]["app_id"], 15368)
        self.assertEqual(observed["observed_checks"][0]["conclusion"], "success")
        self.assertEqual(observed["head_sha"], self.head)
        self.assertFalse(observed["protected"])
        self.assertFalse(observed["passing"])
        self.assertFalse(observed["authorizes_merge"])
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(transport.calls[0][0], "GET")
        self.assertIn(
            f"/repos/{REPO_SLUG}/commits/{self.head}/check-runs",
            transport.calls[0][1],
        )
        self.assertEqual(transport.calls[0][2], SECRET_TOKEN)
        body_text = json.dumps(observed)
        self.assertNotIn(SECRET_TOKEN, body_text)
        self.assertNotIn("log ", body_text)
        self.assertNotIn(SECRET_TOKEN, state_files[0].read_text(encoding="utf-8"))

    def test_mismatch_api_error_and_specific_head_sha_observation(self) -> None:
        transport = FakeTransport()
        port, repo_id = self.start_server(
            self.root,
            REPO_SLUG,
            transport=transport,
            token_provider=lambda: SECRET_TOKEN,
        )
        self.preview_and_confirm(
            port,
            repo_id,
            {
                "workflow": ".github/workflows/ci.yml",
                "job": "quality",
                "expected_check_names": ["quality"],
                "expected_app_id": 15368,
                "expected_installation_id": 42,
            },
        )

        cases = [
            (
                "wrong_app",
                make_check_run(head_sha=self.head, app_id=999),
                "mismatch",
                "mismatch",
            ),
            (
                "wrong_installation",
                make_check_run(head_sha=self.head, installation_id=77),
                "mismatch",
                "mismatch",
            ),
            (
                "head_mismatch",
                make_check_run(head_sha=OTHER_HEAD),
                "mismatch",
                "mismatch",
            ),
            (
                "repository_mismatch",
                make_check_run(head_sha=self.head, repo="other/repo"),
                "mismatch",
                "mismatch",
            ),
            (
                "failure_conclusion",
                make_check_run(head_sha=self.head, conclusion="failure"),
                "mismatch",
                "mismatch",
            ),
            (
                "pending",
                make_check_run(
                    head_sha=self.head, status="in_progress", conclusion=None
                ),
                "bound",
                "unobserved",
            ),
        ]
        for label, run, expected_status, expected_obs in cases:
            with self.subTest(case=label):
                transport.set_runs(run)
                status, document = self.get_binding(port, repo_id)
                self.assertEqual(status, 200)
                self.assertEqual(document["status"], expected_status)
                self.assertEqual(document["evidence_obs"], expected_obs)
                self.assertEqual(document["observed_check_names"], [])
                self.assertFalse(document["protected"])
                self.assertFalse(document["passing"])
                self.assertNotIn(SECRET_TOKEN, json.dumps(document))

        transport.set_runs(make_check_run(name="lint", head_sha=self.head))
        status, document = self.get_binding(port, repo_id)
        self.assertEqual(status, 200)
        self.assertEqual(document["status"], "mismatch")
        self.assertEqual(document["evidence_obs"], "mismatch")
        self.assertEqual(document["missing_check_names"], ["quality"])
        self.assertEqual(document["observed_check_names"], [])

        transport.error = None
        transport.response = FakeResponse(500, {"message": SECRET_TOKEN})
        status, document = self.get_binding(port, repo_id)
        self.assertEqual(status, 200)
        self.assertEqual(document["status"], "error")
        self.assertEqual(document["evidence_obs"], "error")
        self.assertEqual(document["reason_code"], "api_http_error")
        self.assertIn("HTTP 500", document["reason"])
        self.assertNotIn(SECRET_TOKEN, json.dumps(document))

        transport.error = RuntimeError(f"network exploded {SECRET_TOKEN}")
        status, document = self.get_binding(port, repo_id)
        self.assertEqual(status, 200)
        self.assertEqual(document["status"], "error")
        self.assertEqual(document["evidence_obs"], "error")
        self.assertEqual(document["reason_code"], "api_request_failed")
        self.assertNotIn(SECRET_TOKEN, json.dumps(document))
        self.assertNotIn("network exploded", json.dumps(document))

        transport.error = None
        transport.set_runs(make_check_run(head_sha=OTHER_HEAD))
        status, queried = self.get_binding(
            port, repo_id, query=f"?head_sha={OTHER_HEAD}"
        )
        self.assertEqual(status, 200)
        self.assertEqual(queried["status"], "observed")
        self.assertEqual(queried["evidence_obs"], "observed")
        self.assertEqual(queried["head_sha"], OTHER_HEAD)
        self.assertEqual(queried["observed_check_names"], ["quality"])

    def test_adjudicator_app_identity_is_resolved_from_root_apps_yaml(self) -> None:
        root = self.make_repo(
            "gate-repo",
            "https://github.com/acme/gate-demo.git",
            {
                ".github/workflows/gate.yml": (
                    "name: Gate\n"
                    "on: [pull_request]\n"
                    "jobs:\n"
                    "  verdict:\n"
                    "    name: change-harness/verdict\n"
                    "    runs-on: ubuntu-latest\n"
                    "    steps:\n"
                    "      - run: echo verdict\n"
                ),
                "root/apps.yaml": (
                    "apps:\n"
                    "  - slug: acme-adjudicator\n"
                    "    app_id: 111\n"
                    "    installation_id: 222\n"
                    "    role: adjudicator\n"
                ),
            },
        )
        transport = FakeTransport()
        port, repo_id = self.start_server(
            root,
            "acme/gate-demo",
            transport=transport,
            token_provider=lambda: SECRET_TOKEN,
        )
        self.preview_and_confirm(
            port,
            repo_id,
            {
                "workflow": ".github/workflows/gate.yml",
                "job": "verdict",
                "expected_check_names": ["change-harness/verdict"],
            },
        )
        transport.set_runs(
            make_check_run(
                name="change-harness/verdict",
                head_sha=self.git_head(root),
                app_id=999,
                installation_id=222,
                repo="acme/gate-demo",
            )
        )
        status, wrong = self.get_binding(port, repo_id)
        self.assertEqual(status, 200)
        self.assertEqual(wrong["status"], "mismatch")
        self.assertEqual(wrong["evidence_obs"], "mismatch")
        self.assertEqual(wrong["observed_check_names"], [])

        transport.set_runs(
            make_check_run(
                name="change-harness/verdict",
                head_sha=self.git_head(root),
                app_id=111,
                installation_id=222,
                repo="acme/gate-demo",
            )
        )
        status, observed = self.get_binding(port, repo_id)
        self.assertEqual(status, 200)
        self.assertEqual(observed["status"], "observed")
        self.assertEqual(observed["evidence_obs"], "observed")
        self.assertEqual(observed["observed_check_names"], ["change-harness/verdict"])
        self.assertFalse(observed["protected"])
        self.assertFalse(observed["passing"])

    def test_preview_rejects_secrets_branch_mismatch_and_unauthorized_hosts(self) -> None:
        port, repo_id = self.start_server(self.root, REPO_SLUG)
        status, error = self.action(
            port,
            repo_id,
            {
                "preview": True,
                "workflow": ".github/workflows/ci.yml",
                "job": "quality",
                "token": SECRET_TOKEN,
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.ci_binding.secret_material")
        self.assertNotIn(SECRET_TOKEN, json.dumps(error))

        status, error = self.action(
            port,
            repo_id,
            {
                "preview": True,
                "branch": "not-protected",
                "workflow": ".github/workflows/ci.yml",
                "job": "quality",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.ci_binding.branch_mismatch")

        status, error = self.action(
            port,
            repo_id,
            {
                "preview": True,
                "workflow": ".github/workflows/ci.yml",
                "job": "quality",
                "expected_check_names": ["quality", "/absolute/path"],
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.ci_binding.invalid_check_names")
        self.assertNotIn(SECRET_TOKEN, json.dumps(error))

    def test_gitlab_and_gerrit_claim_no_check_run_observation(self) -> None:
        gitlab_root = self.make_repo(
            "gitlab-repo",
            "https://gitlab.com/acme/demo.git",
            {
                ".gitlab-ci.yml": (
                    "stages:\n"
                    "  - test\n"
                    "quality:\n"
                    "  stage: test\n"
                    "  script:\n"
                    "    - echo ok\n"
                )
            },
        )
        gerrit_root = self.make_repo(
            "gerrit-repo",
            "https://gerrit.example.com/acme/demo",
            {"Jenkinsfile": "pipeline { agent any }\n"},
        )
        transport = FakeTransport()
        gitlab_port, gitlab_id = self.start_server(
            gitlab_root,
            "acme/gitlab-demo",
            transport=transport,
            token_provider=lambda: SECRET_TOKEN,
        )
        status, gitlab = self.get_binding(gitlab_port, gitlab_id)
        self.assertEqual(status, 200)
        self.assertEqual(gitlab["host"], "gitlab")
        self.assertEqual(gitlab["status"], "unbound")
        self.assertEqual(gitlab["evidence_obs"], "unobserved")
        self.assertFalse(gitlab["supported"])
        self.assertEqual(gitlab["live_support"], "contract_only")
        self.assertEqual(gitlab["capability"]["status"], "contract_only")
        self.assertFalse(
            gitlab["capability"]["check_run_observation_supported"]
        )
        self.assertIn("quality", gitlab["candidate_check_names"])
        self.assertEqual(gitlab["observed_check_names"], [])
        self.assertIsNone(gitlab["binding"])
        self.assertIn("not GitHub check-runs", gitlab["reason"])
        status, error = self.action(
            gitlab_port,
            gitlab_id,
            {
                "preview": True,
                "workflow": ".gitlab-ci.yml",
                "job": "quality",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.ci_binding.unsupported_host")
        self.assertNotIn(SECRET_TOKEN, json.dumps(gitlab))

        gerrit_port, gerrit_id = self.start_server(
            gerrit_root,
            "acme/gerrit-demo",
            transport=transport,
            token_provider=lambda: SECRET_TOKEN,
        )
        status, gerrit = self.get_binding(gerrit_port, gerrit_id)
        self.assertEqual(status, 200)
        self.assertEqual(gerrit["host"], "gerrit")
        self.assertEqual(gerrit["status"], "unbound")
        self.assertEqual(gerrit["evidence_obs"], "unobserved")
        self.assertFalse(gerrit["supported"])
        self.assertEqual(gerrit["live_support"], "unsupported")
        self.assertEqual(gerrit["capability"]["status"], "unsupported")
        self.assertEqual(gerrit["observed_check_names"], [])
        self.assertIsNone(gerrit["binding"])
        self.assertIn("no check-run API", gerrit["reason"])
        status, error = self.action(
            gerrit_port,
            gerrit_id,
            {
                "preview": True,
                "workflow": ".github/workflows/ci.yml",
                "job": "quality",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.ci_binding.unsupported_host")
        self.assertEqual(transport.calls, [])
        self.assertFalse(list(self.ci_state_dir.glob("ci-binding-*.json")) if self.ci_state_dir.exists() else [])


if __name__ == "__main__":
    unittest.main()
