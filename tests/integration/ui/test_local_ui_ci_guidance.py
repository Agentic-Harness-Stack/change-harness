from __future__ import annotations

import http.client
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.local_ui import server as ui_server

TOKEN = "ci-guidance-test-token-value"
REPO_SLUG = "acme/demo"
SECRET_REMOTE_TOKEN = "SECRET-CI-GUIDANCE-REMOTE"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class CiGuidanceServerTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "demo"
        self.root.mkdir(parents=True)
        write(
            self.root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            f"repo: {REPO_SLUG}\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "branch: main\n",
        )
        self.git_root = self.root
        self._servers: list[tuple[ui_server.UiServer, threading.Thread]] = []
        self.addCleanup(self._stop_servers)

    def _stop_servers(self) -> None:
        for server, thread in self._servers:
            server.server_close()
            server.shutdown()
            thread.join(timeout=3)

    def init_repo(self, remote: str) -> None:
        git(self.root, "init", "-q")
        git(self.root, "checkout", "-q", "-b", "main")
        git(self.root, "config", "user.email", "ui@example.com")
        git(self.root, "config", "user.name", "UI Test")
        git(self.root, "remote", "add", "origin", remote)
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "init")

    def start_server(self) -> tuple[int, str]:
        state_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(state_tmp.cleanup)
        server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=Path(state_tmp.name) / "workspace.json",
        )
        self.addCleanup(server.server_close)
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
        token: str | None = TOKEN,
        method: str = "GET",
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        headers: dict[str, str] = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        body = response.read()
        response_headers = dict(response.getheaders())
        connection.close()
        return response.status, response_headers, body

    def guidance(self, *, token: str | None = TOKEN) -> tuple[int, dict]:
        port, repo_id = self.start_server()
        status, _headers, body = self.request(
            port, f"/api/v1/repos/{repo_id}/ci-guidance", token=token
        )
        return status, json.loads(body)


class CiGuidanceExistingTests(CiGuidanceServerTestCase):
    def setUp(self) -> None:
        super().setUp()
        write(
            self.root / ".github" / "workflows" / "ci.yml",
            "name: CI\n"
            "on: [push, pull_request]\n"
            "jobs:\n"
            "  quality:\n"
            "    runs-on: ubuntu-latest\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python: ["3.11", "3.12"]\n'
            "    steps:\n"
            "      - run: python -m pytest\n"
            "  render-preview:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - run: echo render\n",
        )
        self.init_repo(
            "https://x-access-token:SECRET-REMOTE@github.com/acme/demo.git"
        )

    def test_existing_pptforge_like_workflows_need_no_candidate(self) -> None:
        status, document = self.guidance()
        self.assertEqual(status, 200)
        self.assertEqual(document["schema"], "change-harness/ci-guidance/v0.1")
        self.assertEqual(document["platform"], "github")
        self.assertEqual(document["status"], "existing")
        self.assertEqual(document["existing_checks"], ["quality", "render-preview"])
        self.assertIsNone(document["candidate"])
        self.assertNotIn(
            "generate_ci", {action["id"] for action in document["actions"]}
        )
        self.assertIsNone(document["reason"])

    def test_existing_ci_response_has_no_remote_secret_or_absolute_path(self) -> None:
        port, repo_id = self.start_server()
        status, _headers, body = self.request(
            port, f"/api/v1/repos/{repo_id}/ci-guidance"
        )
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertNotIn("SECRET-REMOTE", text)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(str(Path.home()), text)

    def test_guidance_requires_bearer_token_and_known_repo(self) -> None:
        port, repo_id = self.start_server()
        status, _headers, body = self.request(
            port, f"/api/v1/repos/{repo_id}/ci-guidance", token=None
        )
        self.assertEqual(status, 401)
        self.assertEqual(json.loads(body)["schema"], "change-harness/ui-error/v0.1")
        status, _headers, body = self.request(
            port, "/api/v1/repos/r-missing/ci-guidance"
        )
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.repo.not_found")
        status, _headers, _body = self.request(
            port,
            f"/api/v1/repos/{repo_id}/ci-guidance",
            method="POST",
        )
        self.assertEqual(status, 405)


class CiGuidanceMissingTests(CiGuidanceServerTestCase):
    def add_python_tests(self) -> None:
        write(
            self.root / "pyproject.toml",
            '[project]\nrequires-python = ">=3.11"\n',
        )
        write(
            self.root / "tests" / "test_app.py",
            "def test_ok():\n    assert True\n",
        )

    def test_github_missing_ci_with_tests_offers_safe_workflow(self) -> None:
        self.add_python_tests()
        self.init_repo("https://github.com/acme/demo.git")
        status, document = self.guidance()
        self.assertEqual(status, 200)
        self.assertEqual(document["platform"], "github")
        self.assertEqual(document["status"], "missing")
        self.assertEqual(document["existing_checks"], [])
        self.assertIsNone(document["reason"])
        candidate = document["candidate"]
        self.assertIsInstance(candidate, dict)
        assert isinstance(candidate, dict)
        self.assertEqual(candidate["id"], "github-verify")
        self.assertEqual(
            candidate["path"], ".github/workflows/change-harness-verify.yml"
        )
        self.assertTrue(candidate["write_supported"])
        self.assertEqual(candidate["requires"], ["test command", "runner"])
        self.assertTrue(candidate["prerequisites"])
        content = candidate["content"]
        self.assertIn("python -m pytest", content)
        self.assertIn('"3.11"', content)
        self.assertIn("contents: read", content)
        self.assertIn("pull_request:", content)
        self.assertNotIn("pull_request_target", content)
        self.assertNotIn("write", content)
        generate = [
            action for action in document["actions"] if action["id"] == "generate_ci"
        ]
        self.assertEqual(len(generate), 1)
        self.assertTrue(generate[0]["enabled"])
        self.assertNotIn(str(self.root), json.dumps(document))
        self.assertNotIn("/usr/bin", json.dumps(document))

    def test_github_missing_ci_without_tests_withholds_candidate(self) -> None:
        write(
            self.root / "pyproject.toml",
            '[project]\nrequires-python = ">=3.11"\n',
        )
        write(self.root / "src" / "app.py", "VALUE = 1\n")
        self.init_repo("https://github.com/acme/demo.git")
        status, document = self.guidance()
        self.assertEqual(status, 200)
        self.assertEqual(document["platform"], "github")
        self.assertEqual(document["status"], "missing")
        self.assertIsNone(document["candidate"])
        self.assertEqual(document["existing_checks"], [])
        reason = document["reason"]
        self.assertIsInstance(reason, str)
        assert isinstance(reason, str)
        self.assertIn("test command", reason)
        self.assertIn("R0/shadow", reason)
        self.assertIn("R2", reason)
        self.assertIn("not ready", reason)
        action_ids = {action["id"] for action in document["actions"]}
        self.assertNotIn("generate_ci", action_ids)
        self.assertIn("bind_external_ci", action_ids)
        self.assertIn("later", action_ids)

    def test_github_candidate_uses_detected_profile_commands(self) -> None:
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "phases": {
                        "static": {"command": "ruff check .", "timeout": 30},
                        "tests": {"command": "python -m pytest", "timeout": 30},
                    },
                }
            ),
        )
        write(self.root / "change-harness.yaml", "schema: change-harness/consumer/v0.1\nrepo: acme/demo\nprofile: profiles/change-harness.json\n")
        write(self.root / "pyproject.toml", '[project]\nrequires-python = ">=3.12"\n')
        write(self.root / "tests" / "test_app.py", "def test_ok():\n    assert True\n")
        self.init_repo("https://github.com/acme/demo.git")
        _status, document = self.guidance()
        candidate = document["candidate"]
        self.assertIsNotNone(candidate)
        assert isinstance(candidate, dict)
        content = candidate["content"]
        self.assertIn("ruff check .", content)
        self.assertIn("python -m pytest", content)
        self.assertIn('"3.12"', content)

    def test_no_absolute_path_or_secret_reaches_candidate_or_response(self) -> None:
        write(
            self.root / "pyproject.toml",
            '[project]\nrequires-python = ">=3.11"\n',
        )
        write(self.root / "tests" / "test_app.py", "def test_ok():\n    assert True\n")
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(
                {
                    "phases": {
                        "tests": {
                            "command": "pytest --token=SECRET-PROFILE-TOKEN",
                            "timeout": 30,
                        }
                    }
                }
            ),
        )
        write(
            self.root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/demo\n"
            "profile: profiles/change-harness.json\n",
        )
        self.init_repo(
            f"https://x-access-token:{SECRET_REMOTE_TOKEN}@github.com/acme/demo.git"
        )
        port, repo_id = self.start_server()
        status, _headers, body = self.request(
            port, f"/api/v1/repos/{repo_id}/ci-guidance"
        )
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        document = json.loads(body)
        candidate = document["candidate"]
        self.assertIsInstance(candidate, dict)
        assert isinstance(candidate, dict)
        self.assertIn("python -m pytest", candidate["content"])
        self.assertNotIn("SECRET-PROFILE-TOKEN", candidate["content"])
        self.assertNotIn(SECRET_REMOTE_TOKEN, text)
        self.assertNotIn("SECRET-PROFILE-TOKEN", text)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(str(Path.home()), text)
        self.assertNotIn("/usr/bin", text)
        self.assertNotIn("PRIVATE KEY", text)


class CiGuidancePlatformTests(CiGuidanceServerTestCase):
    def add_python_tests(self) -> None:
        write(
            self.root / "pyproject.toml",
            '[project]\nrequires-python = ">=3.11"\n',
        )
        write(self.root / "tests" / "test_app.py", "def test_ok():\n    assert True\n")

    def test_gitlab_missing_ci_has_gated_candidate_and_prerequisites(self) -> None:
        self.add_python_tests()
        self.init_repo("https://gitlab.example/team/demo.git")
        status, document = self.guidance()
        self.assertEqual(status, 200)
        self.assertEqual(document["platform"], "gitlab")
        self.assertEqual(document["status"], "missing")
        candidate = document["candidate"]
        self.assertIsInstance(candidate, dict)
        assert isinstance(candidate, dict)
        self.assertEqual(candidate["id"], "gitlab-ci")
        self.assertEqual(candidate["path"], ".gitlab-ci.yml")
        self.assertFalse(candidate["write_supported"])
        self.assertIn("python -m pytest", candidate["content"])
        prerequisites = " ".join(candidate["prerequisites"]).lower()
        self.assertIn("protected runner", prerequisites)
        self.assertIn("protected and masked variables", prerequisites)
        self.assertIn("external status bot", prerequisites)
        action_ids = {action["id"] for action in document["actions"]}
        self.assertIn("generate_ci", action_ids)

    def test_gerrit_missing_ci_is_unsupported_and_binds_external_ci(self) -> None:
        self.add_python_tests()
        self.init_repo("ssh://git@gerrit.example:29418/team/demo")
        status, document = self.guidance()
        self.assertEqual(status, 200)
        self.assertEqual(document["platform"], "gerrit")
        self.assertEqual(document["status"], "unsupported")
        self.assertIsNone(document["candidate"])
        self.assertEqual(document["existing_checks"], [])
        reason = document["reason"]
        self.assertIsInstance(reason, str)
        assert isinstance(reason, str)
        self.assertIn("external", reason.lower())
        action = next(
            item for item in document["actions"] if item["id"] == "bind_external_ci"
        )
        self.assertTrue(action["enabled"])
        action_ids = {action["id"] for action in document["actions"]}
        self.assertNotIn("generate_ci", action_ids)

    def test_platform_comes_from_sanitized_config_when_remote_is_absent(self) -> None:
        write(self.root / "pyproject.toml", '[project]\nrequires-python = ">=3.11"\n')
        write(self.root / "tests" / "test_app.py", "def test_ok():\n    assert True\n")
        write(
            self.root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/demo\n"
            "detected:\n"
            "  platform: gitlab\n",
        )
        (self.root / ".git").mkdir()
        status, document = self.guidance()
        self.assertEqual(status, 200)
        self.assertEqual(document["platform"], "gitlab")


if __name__ == "__main__":
    unittest.main()
