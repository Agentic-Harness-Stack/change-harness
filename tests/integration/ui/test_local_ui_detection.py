from __future__ import annotations

import hashlib
import http.client
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from change_harness.local_ui import detection as detection_module
from change_harness.local_ui import server as ui_server

TOKEN = "detection-test-token-value"
REPO_SLUG = "acme/demo"
REMOTE_TOKEN = "SECRET-REMOTE-TOKEN"
REMOTE_URL = f"https://x-access-token:{REMOTE_TOKEN}@github.com/acme/demo.git"
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "fixture",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "python -m pytest", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R0",
}
DETECTION_KEYS = {
    "schema",
    "repo",
    "host",
    "visibility",
    "default_branch",
    "current_branch",
    "dirty",
    "language",
    "test_command",
    "verification",
    "ci_checks",
    "change_harness",
    "next_action",
}
VERIFICATION_KEYS = {
    "runtime",
    "dependency_manager",
    "lockfiles",
    "commands",
    "missing",
    "suggestions",
    "matrix",
    "ci_checks",
    "ready",
    "reason",
}
RUNTIME_KEYS = {"language", "versions", "source"}
COMMAND_KEYS = {"test", "build", "static"}
REPO_KEYS = {"id", "full_name", "path", "source"}
CHANGE_HARNESS_KEYS = {
    "configured",
    "root",
    "reviewer_count",
    "apps",
    "protected_branch",
    "template_issues",
    "workflow_drift",
}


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


class RepoDetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "demo"
        write(
            self.root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            f"repo: {REPO_SLUG}\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "branch: main\n"
            "profile: profiles/change-harness.json\n"
            "required_checks:\n"
            "  - quality (3.12)\n"
            "  - change-harness/verdict\n"
            "reviewers:\n"
            "  - seat: primary_reviewer\n"
            "  - seat: adversarial_reviewer\n",
        )
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
        )
        write(
            self.root / "root" / "apps.yaml",
            "apps:\n"
            "  - slug: adjudicator\n"
            "    app_id: 101\n"
            "  - slug: merger\n"
            "    app_id: 202\n",
        )
        write(self.root / "root" / "lightweight-policy.json", "{}\n")
        write(self.root / "main.py", "print('fixture')\n")
        git(self.root, "init", "-q")
        git(self.root, "checkout", "-q", "-b", "main")
        git(self.root, "config", "user.email", "ui@example.com")
        git(self.root, "config", "user.name", "UI Test")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "init")
        git(self.root, "remote", "add", "origin", REMOTE_URL)

        self.state_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.state_tmp.cleanup)
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=Path(self.state_tmp.name) / "workspace.json",
        )
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]
        self.entry = self.server.workspace.entries()[0]
        self.path = f"/api/v1/repos/{self.entry.repo_id}/detection"

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def request(
        self, path: str | None = None, *, token: str | None = TOKEN
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        connection.request("GET", path or self.path, headers=headers)
        response = connection.getresponse()
        body = response.read()
        response_headers = dict(response.getheaders())
        connection.close()
        return response.status, response_headers, body

    def document(
        self, path: str | None = None, *, token: str | None = TOKEN
    ) -> tuple[int, dict]:
        status, _headers, body = self.request(path, token=token)
        return status, json.loads(body)

    def test_detection_contract_is_read_only_and_local(self) -> None:
        status, headers, body = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        document = json.loads(body)
        self.assertEqual(document["schema"], "change-harness/repo-detection/v0.1")
        self.assertEqual(set(document), DETECTION_KEYS)
        self.assertEqual(set(document["repo"]), REPO_KEYS)
        self.assertEqual(set(document["change_harness"]), CHANGE_HARNESS_KEYS)
        verification = document["verification"]
        self.assertEqual(set(verification), VERIFICATION_KEYS)
        self.assertEqual(set(verification["runtime"]), RUNTIME_KEYS)
        self.assertEqual(set(verification["commands"]), COMMAND_KEYS)
        self.assertEqual(
            set(verification["suggestions"]),
            {"static", "test", "build", "source"},
        )
        self.assertEqual(verification["runtime"]["language"], "python")
        self.assertEqual(verification["runtime"]["versions"], [])
        self.assertEqual(verification["runtime"]["source"], "unknown")
        self.assertEqual(verification["commands"]["test"], "python -m pytest")
        self.assertFalse(verification["ready"])
        self.assertIn("Python version", verification["reason"])
        missing_codes = {item["code"] for item in verification["missing"]}
        self.assertIn("runner_requirements_unresolved", missing_codes)

        self.assertEqual(document["repo"]["id"], self.entry.repo_id)
        self.assertEqual(document["repo"]["full_name"], REPO_SLUG)
        self.assertEqual(document["repo"]["path"], "demo")
        self.assertEqual(document["repo"]["source"], "hosted")
        self.assertEqual(document["host"], "github.com")
        self.assertEqual(document["visibility"], "unknown")
        self.assertEqual(document["default_branch"], "main")
        self.assertEqual(document["current_branch"], "main")
        self.assertIs(document["dirty"], False)
        self.assertEqual(document["language"], "Python")
        self.assertEqual(document["test_command"], "python -m pytest")
        self.assertEqual(
            document["ci_checks"], ["quality (3.12)", "change-harness/verdict"]
        )
        self.assertTrue(document["change_harness"]["configured"])
        self.assertTrue(document["change_harness"]["root"])
        self.assertEqual(document["change_harness"]["reviewer_count"], 2)
        self.assertEqual(
            document["change_harness"]["apps"], ["adjudicator", "merger"]
        )
        self.assertEqual(document["change_harness"]["protected_branch"], "main")
        self.assertEqual(document["next_action"], "view_status")

        text = body.decode("utf-8")
        self.assertNotIn(REMOTE_TOKEN, text)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(str(Path.home()), text)
        self.assertNotIn("PRIVATE KEY", text)
        self.assertNotIn("Bearer", text)

    def test_dirty_reports_tracked_and_untracked_changes(self) -> None:
        _status, before = self.document()
        self.assertIs(before["dirty"], False)
        write(self.root / "untracked.txt", "pending\n")
        _status, after = self.document()
        self.assertIs(after["dirty"], True)
        git(self.root, "add", "untracked.txt")
        git(self.root, "commit", "-qm", "track changes")
        write(self.root / "untracked.txt", "modified\n")
        _status, tracked = self.document()
        self.assertIs(tracked["dirty"], True)

    def test_git_failure_degrades_to_nulls(self) -> None:
        with mock.patch.object(
            detection_module.subprocess, "run", side_effect=OSError("git missing")
        ):
            status, document = self.document()
        self.assertEqual(status, 200)
        self.assertIsNone(document["host"])
        self.assertIsNone(document["default_branch"])
        self.assertIsNone(document["current_branch"])
        self.assertIsNone(document["dirty"])
        self.assertEqual(document["repo"]["source"], "local")
        self.assertEqual(document["repo"]["full_name"], REPO_SLUG)
        self.assertEqual(document["language"], "Python")

    def test_git_error_status_degrades_to_nulls(self) -> None:
        failed = subprocess.CompletedProcess(
            args=["git"],
            returncode=128,
            stdout="",
            stderr="fatal: not a git repository",
        )
        with mock.patch.object(
            detection_module.subprocess, "run", return_value=failed
        ):
            status, document = self.document()
        self.assertEqual(status, 200)
        self.assertIsNone(document["host"])
        self.assertIsNone(document["default_branch"])
        self.assertIsNone(document["current_branch"])
        self.assertIsNone(document["dirty"])

    def test_local_checkout_without_remote_is_local_source(self) -> None:
        git(self.root, "remote", "remove", "origin")
        _status, document = self.document()
        self.assertEqual(document["repo"]["source"], "local")
        self.assertIsNone(document["host"])

    def test_profile_failure_falls_back_to_conservative_detection(self) -> None:
        write(self.root / "profiles" / "change-harness.json", "{not json")
        write(self.root / "pyproject.toml", "[tool.pytest.ini_options]\n")
        _status, document = self.document()
        self.assertEqual(document["test_command"], "python -m pytest")

    def test_absolute_path_command_is_not_returned(self) -> None:
        profile = dict(PROFILE)
        profile["phases"] = {
            "static": {"command": "true", "timeout": 30},
            "tests": {"command": f"{sys.executable} -m pytest", "timeout": 30},
        }
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(profile, indent=2, sort_keys=True) + "\n",
        )
        _status, document = self.document()
        self.assertIsNone(document["test_command"])
        _status, _headers, body = self.request()
        self.assertNotIn(sys.executable.encode("utf-8"), body)

    def test_secret_like_test_command_is_not_returned(self) -> None:
        profile = dict(PROFILE)
        profile["phases"] = {
            "static": {"command": "true", "timeout": 30},
            "tests": {
                "command": "pytest --token=SECRET-PROFILE-TOKEN",
                "timeout": 30,
            },
        }
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(profile, indent=2, sort_keys=True) + "\n",
        )
        _status, document = self.document()
        self.assertIsNone(document["test_command"])
        _status, _headers, body = self.request()
        self.assertNotIn(b"SECRET-PROFILE-TOKEN", body)

    def test_workflow_scanning_failure_keeps_configured_checks(self) -> None:
        with mock.patch.object(
            detection_module.adoption_module,
            "scan_repository",
            side_effect=RuntimeError("unreadable workflow"),
        ):
            status, document = self.document()
        self.assertEqual(status, 200)
        self.assertEqual(
            document["ci_checks"], ["quality (3.12)", "change-harness/verdict"]
        )

    def test_detection_requires_the_bearer_token(self) -> None:
        status, document = self.document(token=None)
        self.assertEqual(status, 401)
        self.assertEqual(document["schema"], "change-harness/ui-error/v0.1")

    def test_unknown_repo_is_404(self) -> None:
        status, document = self.document("/api/v1/repos/r-missing/detection")
        self.assertEqual(status, 404)
        self.assertEqual(document["schema"], "change-harness/ui-error/v0.1")

    def test_invalid_config_is_reported_as_unconfigured(self) -> None:
        write(self.root / "change-harness.yaml", "not: [valid\n")
        _status, document = self.document()
        self.assertFalse(document["change_harness"]["configured"])
        self.assertEqual(document["next_action"], "start_setup")
        self.assertEqual(document["ci_checks"], [])

    def test_origin_head_sets_the_default_branch(self) -> None:
        git(self.root, "branch", "release")
        git(
            self.root,
            "symbolic-ref",
            "refs/remotes/origin/HEAD",
            "refs/remotes/origin/release",
        )
        _status, document = self.document()
        self.assertEqual(document["default_branch"], "release")
        self.assertEqual(document["current_branch"], "main")

    def test_absent_config_branch_follows_the_detected_default_branch(self) -> None:
        config = self.root / "change-harness.yaml"
        config.write_text(
            config.read_text(encoding="utf-8").replace("branch: main\n", ""),
            encoding="utf-8",
        )
        git(self.root, "branch", "release")
        git(
            self.root,
            "symbolic-ref",
            "refs/remotes/origin/HEAD",
            "refs/remotes/origin/release",
        )
        _status, document = self.document()
        self.assertEqual(document["default_branch"], "release")
        self.assertEqual(document["change_harness"]["protected_branch"], "release")

    def test_workflow_jobs_are_reported_as_ci_checks(self) -> None:
        write(
            self.root / ".github" / "workflows" / "ci.yml",
            "name: CI\n"
            "on: [push]\n"
            "jobs:\n"
            "  quality:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - run: echo quality\n"
            "  render:\n"
            "    name: render-preview\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - run: echo render\n",
        )
        _status, document = self.document()
        self.assertEqual(
            document["ci_checks"],
            [
                "quality (3.12)",
                "change-harness/verdict",
                "quality",
                "render-preview",
            ],
        )

    def test_visibility_comes_from_public_local_config(self) -> None:
        write(
            self.root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            f"repo: {REPO_SLUG}\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "branch: main\n"
            "profile: profiles/change-harness.json\n"
            "detected:\n"
            "  visibility: private\n",
        )
        _status, document = self.document()
        self.assertEqual(document["visibility"], "private")

    def test_typescript_repo_without_profile_uses_npm_test(self) -> None:
        (self.root / "main.py").unlink()
        (self.root / "profiles" / "change-harness.json").unlink()
        write(
            self.root / "package.json",
            json.dumps(
                {
                    "scripts": {"test": "vitest"},
                    "devDependencies": {"typescript": "5"},
                }
            ),
        )
        write(self.root / "tsconfig.json", "{}\n")
        _status, document = self.document()
        self.assertEqual(document["language"], "TypeScript")
        self.assertEqual(document["test_command"], "npm test")

    def test_verification_reports_python_version_and_lockfile(self) -> None:
        write(
            self.root / "pyproject.toml",
            '[project]\nrequires-python = ">=3.11"\n',
        )
        write(self.root / "uv.lock", "version = 1\n")
        _status, document = self.document()
        verification = document["verification"]
        self.assertEqual(
            verification["runtime"],
            {"language": "python", "versions": ["3.11"], "source": "pyproject"},
        )
        self.assertEqual(verification["dependency_manager"], "uv")
        self.assertEqual(
            verification["lockfiles"],
            [
                {
                    "path": "uv.lock",
                    "digest": (
                        "sha256:"
                        + hashlib.sha256(b"version = 1\n").hexdigest()
                    ),
                }
            ],
        )
        self.assertTrue(verification["ready"])
        self.assertIsNone(verification["reason"])

    def test_verification_without_tests_is_not_ready(self) -> None:
        (self.root / "profiles" / "change-harness.json").unlink()
        write(
            self.root / "pyproject.toml",
            '[project]\nrequires-python = ">=3.11"\n',
        )
        _status, document = self.document()
        verification = document["verification"]
        self.assertEqual(verification["runtime"]["versions"], ["3.11"])
        self.assertIsNone(document["test_command"])
        self.assertIsNone(verification["commands"]["test"])
        self.assertFalse(verification["ready"])
        self.assertIn("test command", verification["reason"])

    def test_verification_ci_matrix_and_commands(self) -> None:
        write(
            self.root / ".github" / "workflows" / "ci.yml",
            "name: CI\n"
            "on: [push]\n"
            "jobs:\n"
            "  quality:\n"
            "    runs-on: ubuntu-latest\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python: ["3.11", "3.12"]\n'
            "    steps:\n"
            "      - run: python -m pytest\n"
            "      - run: ruff check .\n",
        )
        _status, document = self.document()
        verification = document["verification"]
        self.assertEqual(
            verification["runtime"],
            {
                "language": "python",
                "versions": ["3.11", "3.12"],
                "source": "ci-matrix",
            },
        )
        self.assertEqual(
            verification["matrix"], [{"python": "3.11"}, {"python": "3.12"}]
        )
        self.assertEqual(
            verification["ci_checks"],
            ["quality (3.12)", "change-harness/verdict", "quality (3.11)"],
        )
        self.assertEqual(verification["commands"]["test"], "python -m pytest")
        self.assertEqual(verification["commands"]["static"], "true")

    def test_verification_drops_absolute_and_secret_like_ci_commands(self) -> None:
        (self.root / "profiles" / "change-harness.json").unlink()
        write(
            self.root / ".github" / "workflows" / "ci.yml",
            "name: CI\n"
            "on: [push]\n"
            "jobs:\n"
            "  test:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - run: /usr/bin/python -m pytest\n"
            "      - run: python -m pytest --token=SECRET-CI-TOKEN\n",
        )
        _status, _headers, body = self.request()
        document = json.loads(body)
        self.assertIsNone(document["verification"]["commands"]["test"])
        text = body.decode("utf-8")
        self.assertNotIn("/usr/bin/python", text)
        self.assertNotIn("SECRET-CI-TOKEN", text)
        self.assertNotIn(str(self.root), text)

    def test_unparseable_root_policy_keeps_setup_open(self) -> None:
        write(self.root / "root" / "lightweight-policy.json", "{not json")
        _status, document = self.document()
        self.assertFalse(document["change_harness"]["root"])
        self.assertEqual(document["next_action"], "start_setup")

    def test_placeholder_templates_are_reported_not_configured(self) -> None:
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "project": "pptforge",
                    "phases": {
                        "static": {
                            "command": "REPLACE_WITH_STATIC_COMMAND",
                            "timeout": 300,
                        },
                        "tests": {
                            "command": "REPLACE_WITH_TEST_COMMAND",
                            "timeout": 900,
                        },
                    },
                    "cadences": {
                        "verify": ["static", "tests"],
                        "merge": ["static", "tests"],
                    },
                    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
                    "capability": {},
                    "autonomy_ceiling": "R0",
                },
                indent=2,
            )
            + "\n",
        )
        write(
            self.root / "root" / "lightweight-policy.json",
            json.dumps({"root_fingerprint": "REPLACE_WITH_ROOT_FINGERPRINT"}) + "\n",
        )
        write(
            self.root / "root" / "apps.yaml",
            "apps:\n"
            "  - slug: REPLACE_WITH_YOUR_ADJUDICATOR_SLUG\n"
            "    app_id: 0\n"
            "  - slug: REPLACE_WITH_YOUR_MERGER_SLUG\n"
            "    app_id: 0\n",
        )
        write(
            self.root / "root" / "authority.yaml",
            "seats:\n  author:\n    principals: [agent:REPLACE_WITH_YOUR_AUTHOR]\n",
        )
        write(
            self.root / "root" / "trustees.yaml",
            "trustees:\n  - id: REPLACE_WITH_YOUR_TRUSTEE_ID\n",
        )
        _status, _headers, body = self.request()
        document = json.loads(body)

        change_harness = document["change_harness"]
        self.assertFalse(change_harness["configured"])
        self.assertFalse(change_harness["root"])
        self.assertEqual(change_harness["apps"], [])
        issue_paths = {item["path"] for item in change_harness["template_issues"]}
        for relative in (
            "profiles/change-harness.json",
            "root/lightweight-policy.json",
            "root/apps.yaml",
            "root/authority.yaml",
            "root/trustees.yaml",
        ):
            self.assertIn(relative, issue_paths)
        self.assertEqual(document["next_action"], "start_setup")

        verification = document["verification"]
        self.assertFalse(verification["ready"])
        missing_pairs = {
            (item["code"], item["field"]) for item in verification["missing"]
        }
        self.assertIn(("placeholder_command", "commands.static"), missing_pairs)
        self.assertIn(("placeholder_command", "commands.test"), missing_pairs)
        self.assertIn(("template_placeholder", "root/apps.yaml"), missing_pairs)
        self.assertIn(
            ("runner_requirements_unresolved", "runtime"), missing_pairs
        )
        self.assertNotIn(str(self.root).encode(), body)
        self.assertNotIn(str(Path.home()).encode(), body)

    def test_pptforge_ci_suggestions_are_sanitized_over_http(self) -> None:
        write(
            self.root / "pyproject.toml",
            "[project]\n"
            'requires-python = ">=3.11"\n'
            "[tool.pytest.ini_options]\n"
            'testpaths = ["tests"]\n',
        )
        write(self.root / "src" / "pptforge" / "__init__.py", "VERSION = '0.1.0'\n")
        write(
            self.root / "tests" / "test_sample.py",
            "def test_sample():\n    assert True\n",
        )
        write(self.root / "examples" / "sample_spec.yaml", "pages: []\n")
        write(
            self.root / ".github" / "workflows" / "ci.yml",
            "name: CI\n"
            "on:\n  pull_request:\n"
            "jobs:\n"
            "  quality:\n"
            "    runs-on: ubuntu-latest\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python-version: ["3.11", "3.12"]\n'
            "    steps:\n"
            "      - run: python -m ruff check src tests\n"
            "      - run: python -m mypy src\n"
            "      - run: python -m pytest\n"
            "      - run: pptforge build examples/sample_spec.yaml -o /tmp/sample.pptx\n"
            "      - run: /usr/bin/python -m pytest\n"
            "      - run: python -m pytest --token=SECRET-CI-TOKEN\n",
        )
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "project": "pptforge",
                    "phases": {
                        "static": {"command": "REPLACE_WITH_STATIC_COMMAND"},
                        "tests": {"command": "REPLACE_WITH_TEST_COMMAND"},
                    },
                    "cadences": {"verify": ["static", "tests"]},
                    "risks": {"R0": ["static"]},
                }
            )
            + "\n",
        )
        _status, _headers, body = self.request()
        document = json.loads(body)
        suggestions = document["verification"]["suggestions"]
        self.assertEqual(
            suggestions["static"],
            ["python -m ruff check src tests", "python -m mypy src"],
        )
        self.assertEqual(suggestions["test"], ["python -m pytest"])
        self.assertEqual(
            suggestions["build"],
            ["pptforge build examples/sample_spec.yaml"],
        )
        self.assertIn("src", suggestions["source"])
        self.assertIn("tests", suggestions["source"])
        self.assertFalse(document["verification"]["ready"])
        self.assertNotIn(b"/tmp/sample.pptx", body)
        self.assertNotIn(b"/usr/bin/python", body)
        self.assertNotIn(b"SECRET-CI-TOKEN", body)
        self.assertNotIn(str(self.root).encode(), body)


if __name__ == "__main__":
    unittest.main()
