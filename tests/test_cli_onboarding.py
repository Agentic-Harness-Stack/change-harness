from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import cli
from change_harness.github_settings import (
    DEFAULT_API_BASE,
    DEFAULT_ENVIRONMENT,
    HttpResponse,
)

REPO = Path(__file__).resolve().parents[1]
REPO_SLUG = "owner/repo"
REPO_URL = f"{DEFAULT_API_BASE}/repos/{REPO_SLUG}"
ENV_URL = f"{REPO_URL}/environments/{DEFAULT_ENVIRONMENT}"
POLICIES_URL = f"{ENV_URL}/deployment-branch-policies"
RULESETS_URL = f"{REPO_URL}/rulesets?per_page=100"
RULESETS_BASE = f"{REPO_URL}/rulesets"
PROTECTION_URL = f"{REPO_URL}/branches/main/protection"
TOKEN = "test-token-value"
VALID_PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "fixture",
    "phases": {
        name: {"command": "true", "timeout": 30}
        for name in ("static", "docs", "tests")
    },
    "cadences": {
        "verify": ["static", "docs", "tests"],
        "merge": ["static", "docs", "tests"],
    },
    "risks": {"R0": ["docs"], "R1": ["static", "docs", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R0",
}


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_consumer_config(root: Path, *, repo: str = REPO_SLUG) -> Path:
    path = root / "change-harness.yaml"
    write(
        path,
        "schema: change-harness/consumer/v0.1\n"
        f"repo: {repo}\n"
        "mode: shadow\n"
        "autonomy: R0\n"
        "reviewers: []\n"
        "runner: github-hosted\n"
        "profile: profiles/change-harness.json\n"
        "reuse:\n"
        "  repo: Agentic-Harness-Stack/change-harness\n"
        "  ref: 0123456789abcdef0123456789abcdef01234567\n",
    )
    return path


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts
    }


def cli_in(root: Path, argv: list[str], *, env: dict[str, str] | None = None):
    process = subprocess.run(
        [sys.executable, "-m", "change_harness.cli", *argv],
        cwd=root,
        capture_output=True,
        text=True,
        env=env,
    )
    return process


def script_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO / "src")
    env.pop("CHANGE_HARNESS_REF", None)
    return env


class FakeSettingsServer:
    def __init__(self) -> None:
        self.environment: dict | None = None
        self.policies: list[dict] = []
        self.rulesets: dict[int, dict] = {}
        self.calls: list[tuple[str, str, str | None, object]] = []

    def writes(self) -> list[tuple[str, str]]:
        return [
            (method, url)
            for method, url, _token, _payload in self.calls
            if method != "GET"
        ]

    def request(self, method, url, token, payload=None):
        self.calls.append((method, url, token, payload))
        if method == "GET" and url == REPO_URL:
            return HttpResponse(200, {})
        if method == "GET" and url == ENV_URL:
            if self.environment is None:
                return HttpResponse(404, None)
            return HttpResponse(200, dict(self.environment))
        if method == "PUT" and url == ENV_URL:
            self.environment = dict(payload or {})
            return HttpResponse(200, {})
        if url == POLICIES_URL:
            if method == "GET":
                return HttpResponse(
                    200,
                    {
                        "total_count": len(self.policies),
                        "branch_policies": list(self.policies),
                    },
                )
            if method == "POST":
                entry = {
                    "id": len(self.policies) + 1,
                    "name": payload["name"],
                    "type": payload["type"],
                }
                self.policies.append(entry)
                return HttpResponse(201, {})
        if method == "GET" and url == RULESETS_URL:
            return HttpResponse(
                200,
                [
                    {
                        "id": ruleset_id,
                        "name": ruleset["name"],
                        "target": ruleset["target"],
                        "source_type": "Repository",
                    }
                    for ruleset_id, ruleset in self.rulesets.items()
                ],
            )
        if method == "POST" and url == RULESETS_BASE:
            ruleset_id = len(self.rulesets) + 1
            self.rulesets[ruleset_id] = dict(payload or {})
            return HttpResponse(201, {})
        if method == "GET" and url.startswith(f"{REPO_URL}/rulesets/"):
            ruleset_id = int(url.rsplit("/", 1)[1])
            payload = dict(self.rulesets[ruleset_id])
            payload["id"] = ruleset_id
            return HttpResponse(200, payload)
        if method == "GET" and url == PROTECTION_URL:
            return HttpResponse(404, None)
        raise AssertionError(f"unexpected request: {method} {url}")


class OnboardingCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def init_git(self, origin: str = "https://github.com/acme/doc-harness.git") -> None:
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(
            ["git", "remote", "add", "origin", origin],
            cwd=self.root,
            check=True,
        )

    def test_bootstrap_works_with_zero_flags(self) -> None:
        self.init_git()
        write(self.root / "pyproject.toml", "[project]\nname='fixture'\nversion='0.0.0'\n")
        write(self.root / "src" / "app.py", "print('ok')\n")
        result = cli_in(self.root, ["bootstrap"], env=script_env())
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["repo"], "acme/doc-harness")
        self.assertEqual(data["repo_source"], "git")
        self.assertEqual(data["mode"], "shadow")
        self.assertEqual(data["autonomy"], "R0")
        self.assertIsNone(data["author"])
        self.assertEqual(data["reviewers"], [])
        self.assertEqual(data["profile"], "profiles/change-harness.json")
        self.assertRegex(data["ref"], r"^[A-Za-z0-9._/-]+$")
        self.assertNotIn("REPLACE_WITH_PINNED_COMMIT_SHA", json.dumps(data))
        for relative in (
            "change-harness.yaml",
            "change-harness.ownership.yaml",
            ".github/workflows/change-harness-pr.yml",
            ".github/workflows/change-harness-verdict.yml",
            "profiles/change-harness.json",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((self.root / relative).is_file(), relative)
        caller = (self.root / ".github/workflows/change-harness-pr.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn(f"@{data['ref']}", caller)
        self.assertIn('runner: \'["ubuntu-latest"]\'', caller)

    def test_bootstrap_explicit_ref_is_pinned(self) -> None:
        ref = "0123456789abcdef0123456789abcdef01234567"
        result = cli_in(
            self.root,
            ["bootstrap", "--repo", REPO_SLUG, "--ref", ref],
            env=script_env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("change-harness-pr.yml", "change-harness-verdict.yml"):
            text = (self.root / ".github/workflows" / name).read_text(encoding="utf-8")
            self.assertIn(f"@{ref}", text)
            self.assertNotIn("REPLACE_WITH_PINNED_COMMIT_SHA", text)

    def test_plan_is_read_only_and_apply_is_explicit_and_idempotent(self) -> None:
        config = write_consumer_config(self.root)
        fake = FakeSettingsServer()
        with mock.patch.dict(os.environ, {"CH_TOKEN": TOKEN}, clear=False):
            with mock.patch(
                "change_harness.github_settings.UrllibHttpTransport",
                return_value=fake,
            ):
                plan_out = io.StringIO()
                with contextlib.redirect_stdout(plan_out):
                    code = cli.main(
                        ["plan", "--config", str(config), "--token-env", "CH_TOKEN"]
                    )
        self.assertEqual(code, 1)
        self.assertEqual(fake.writes(), [])
        self.assertIn("plan: create environment", plan_out.getvalue())

        before = len(fake.writes())
        with mock.patch.dict(os.environ, {"CH_TOKEN": TOKEN}, clear=False):
            with mock.patch(
                "change_harness.github_settings.UrllibHttpTransport",
                return_value=fake,
            ):
                apply_out = io.StringIO()
                with contextlib.redirect_stdout(apply_out):
                    code = cli.main(
                        ["apply", "--config", str(config), "--token-env", "CH_TOKEN"]
                    )
        self.assertEqual(code, 0)
        self.assertGreater(len(fake.writes()), before)
        self.assertIn("applied: settings verified", apply_out.getvalue())

        writes_after_first = fake.writes()
        with mock.patch.dict(os.environ, {"CH_TOKEN": TOKEN}, clear=False):
            with mock.patch(
                "change_harness.github_settings.UrllibHttpTransport",
                return_value=fake,
            ):
                second_out = io.StringIO()
                with contextlib.redirect_stdout(second_out):
                    code = cli.main(
                        ["apply", "--config", str(config), "--token-env", "CH_TOKEN"]
                    )
        self.assertEqual(code, 0)
        self.assertEqual(fake.writes(), writes_after_first)
        self.assertIn("settings verified", second_out.getvalue())

    def test_doctor_missing_token_invalid_repo_and_missing_profile(self) -> None:
        write_consumer_config(self.root)
        write(self.root / "profiles" / "change-harness.json", json.dumps(VALID_PROFILE))
        before = snapshot(self.root)
        with contextlib.chdir(self.root):
            with mock.patch.dict(os.environ, {}, clear=True):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = cli.main(
                        ["doctor", "--repo", REPO_SLUG, "--token-env", "CH_ABSENT"]
                    )
        # The tree is clean and no token was supplied: this is the new-person
        # success case, so the local layer decides and the remote one is skipped.
        self.assertEqual(code, 0)
        # No token: the remote layer is skipped, so nothing is printed as a
        # passed or failed token check, and the run reports the layers.
        self.assertIn("LAYERS: local=WARN remote=SKIP", out.getvalue())
        self.assertNotIn("token:", out.getvalue())
        self.assertEqual(snapshot(self.root), before)

        with contextlib.chdir(self.root):
            with mock.patch.dict(os.environ, {}, clear=True):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = cli.main(
                        ["doctor", "--repo", "not-a-slug", "--token-env", "CH_ABSENT"]
                    )
        # A malformed slug is a local failure even with no token, so the run
        # fails on the local layer while the remote layer is skipped.
        self.assertEqual(code, 1)
        self.assertIn("repository must be owner/name", out.getvalue())
        self.assertIn("LAYERS: local=FAIL remote=SKIP", out.getvalue())

        (self.root / "profiles" / "change-harness.json").unlink()
        with contextlib.chdir(self.root):
            with mock.patch.dict(os.environ, {}, clear=True):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = cli.main(
                        ["doctor", "--repo", REPO_SLUG, "--token-env", "CH_ABSENT"]
                    )
        self.assertEqual(code, 1)
        self.assertIn("FAIL profile", out.getvalue())


class ReusableWorkflowTests(unittest.TestCase):
    def test_reusable_workflows_are_callable_and_cover_inputs(self) -> None:
        for name in ("change-harness-pr.yml", "change-harness-verdict.yml", "change-harness-enforce.yml"):
            path = REPO / ".github/workflows" / name
            with self.subTest(name=name):
                self.assertTrue(path.is_file())
                text = path.read_text(encoding="utf-8")
                self.assertIn("workflow_call:", text)
                for field in ("mode:", "autonomy:", "profile:", "runner:"):
                    self.assertIn(field, text)
                self.assertIn("runs-on: ${{ fromJSON(inputs.runner) }}", text)
                self.assertNotIn("@REPLACE_WITH_PINNED_COMMIT_SHA", text)

    def test_generated_callers_target_existing_reusable_workflows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = cli_in(
                root,
                ["bootstrap", "--repo", REPO_SLUG, "--ref", "main"],
                env=script_env(),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            # The verdict caller keeps its historical file name but now targets
            # the reusable enforce workflow, which also owns the ADR 0013
            # upload half.
            expected = {
                "change-harness-pr.yml": "change-harness-pr.yml",
                "change-harness-verdict.yml": "change-harness-enforce.yml",
            }
            for name, target_name in expected.items():
                caller = root / ".github/workflows" / name
                text = caller.read_text(encoding="utf-8")
                target = (
                    "Agentic-Harness-Stack/change-harness/.github/workflows/"
                    f"{target_name}@main"
                )
                self.assertIn(target, text)
                self.assertTrue((REPO / ".github/workflows" / name).is_file())


class OnboardRepoFlagTests(unittest.TestCase):
    """``ch onboard --repo <path>`` onboards that tree, never the cwd.

    A new adopter's first command must not depend on having already found the
    directory: a path ``--repo`` is the tree to onboard, and the cwd must stay
    untouched so a wrong path cannot silently scaffold the caller's checkout.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.target = base / "target"
        self.cwd = base / "elsewhere"
        self.target.mkdir()
        self.cwd.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.target, check=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/acme/widgets.git"],
            cwd=self.target,
            check=True,
        )

    def listdir(self, path: Path) -> list[str]:
        return sorted(item.name for item in path.iterdir())

    def test_repo_path_onboards_that_tree_and_leaves_cwd_alone(self) -> None:
        before = self.listdir(self.cwd)
        result = cli_in(
            self.cwd, ["onboard", "--repo", str(self.target), "--apply", "--json"],
            env=script_env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(Path(data["root"]).resolve(), self.target.resolve())
        self.assertEqual(data["repo"], "acme/widgets")
        self.assertTrue((self.target / "root" / "trustees.yaml").is_file())
        self.assertTrue((self.target / "profiles" / "change-harness.json").is_file())
        self.assertEqual(self.listdir(self.cwd), before)

    def test_repo_directory_without_marker_is_an_error_not_the_cwd(self) -> None:
        bare = self.cwd.parent / "bare"
        bare.mkdir()
        result = cli_in(
            self.cwd, ["onboard", "--repo", str(bare), "--apply"], env=script_env()
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("no repository marker", result.stderr)
        # PathLike repr() escapes Windows separators; match the directory name
        # instead of the separator-rendered path.
        self.assertIn(bare.name, result.stderr)
        self.assertEqual(self.listdir(bare), [])
        self.assertEqual(self.listdir(self.cwd), [])

    def test_missing_repo_directory_is_an_error(self) -> None:
        missing = self.cwd.parent / "does-not-exist"
        result = cli_in(
            self.cwd, ["onboard", "--repo", str(missing), "--apply"], env=script_env()
        )
        # A non-existent path without a slash-separated owner stays the
        # historical owner/name form, so it fails the slug check, not the tree.
        self.assertEqual(result.returncode, 2)
        self.assertIn("repository must be owner/name", result.stderr)
        self.assertEqual(self.listdir(self.cwd), [])

    def test_without_repo_flag_the_cwd_is_still_the_tree(self) -> None:
        subprocess.run(
            ["git", "init", "-q"], cwd=self.cwd, check=True
        )
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/acme/cwdtree.git"],
            cwd=self.cwd,
            check=True,
        )
        result = cli_in(self.cwd, ["onboard", "--apply", "--json"], env=script_env())
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(Path(data["root"]).resolve(), self.cwd.resolve())
        self.assertTrue((self.cwd / "root" / "trustees.yaml").is_file())
        self.assertEqual(self.listdir(self.target), [".git"])


class OnboardRepoDirectoryTests(unittest.TestCase):
    """A directory ``--repo`` names the root; it never doubles as the repo name.

    A freshly ``git init``-ed tree has no remote to read ``owner/name`` from.
    Failing the whole command there would make ``ch onboard --repo <dir>``
    useless for exactly the new-user case it exists for, so the name resolves
    from the tree's own config/remote and falls back to a loud placeholder.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.target = base / "acme-widgets"
        self.cwd = base / "elsewhere"
        self.target.mkdir()
        self.cwd.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.target, check=True)

    def listdir(self, path: Path) -> list[str]:
        return sorted(item.name for item in path.iterdir())

    def test_directory_without_remote_uses_placeholder_and_warns(self) -> None:
        result = cli_in(
            self.cwd,
            ["onboard", "--repo", str(self.target), "--apply", "--json"],
            env=script_env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("repository not inferable", result.stderr)
        self.assertIn("acme-widgets", result.stderr)
        self.assertIn("set repo in change-harness.yaml", result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(Path(data["root"]).resolve(), self.target.resolve())
        self.assertTrue(data["repo"].endswith("/acme-widgets"), data["repo"])
        # The tree is scaffolded; the caller's cwd is untouched.
        self.assertTrue((self.target / "root" / "trustees.yaml").is_file())
        self.assertTrue((self.target / "profiles" / "change-harness.json").is_file())
        self.assertEqual(self.listdir(self.cwd), [])

    def test_directory_with_remote_uses_that_remote_and_no_warning(self) -> None:
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/acme/widgets.git"],
            cwd=self.target,
            check=True,
        )
        result = cli_in(
            self.cwd,
            ["onboard", "--repo", str(self.target), "--apply", "--json"],
            env=script_env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("repository not inferable", result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["repo"], "acme/widgets")
        self.assertEqual(Path(data["root"]).resolve(), self.target.resolve())
        self.assertEqual(self.listdir(self.cwd), [])

    def test_owner_name_form_is_unchanged(self) -> None:
        result = cli_in(
            self.cwd,
            ["onboard", "--repo", "acme/widgets", "--apply", "--json"],
            env=script_env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("repository not inferable", result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["repo"], "acme/widgets")
        # owner/name keeps the historical cwd-as-root behaviour.
        self.assertEqual(Path(data["root"]).resolve(), self.cwd.resolve())
        self.assertEqual(self.listdir(self.target), [".git"])


if __name__ == "__main__":
    unittest.main()
