from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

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

REPO = repo_root()
REPO_SLUG = "owner/repo"
REPO_URL = f"{DEFAULT_API_BASE}/repos/{REPO_SLUG}"
ENV_URL = f"{REPO_URL}/environments/{DEFAULT_ENVIRONMENT}"
POLICIES_URL = f"{ENV_URL}/deployment-branch-policies"
RULESETS_URL = f"{REPO_URL}/rulesets?per_page=100"
RULESETS_BASE = f"{REPO_URL}/rulesets"
PROTECTION_URL = f"{REPO_URL}/branches/main/protection"
INSTALLATION_URL = f"{REPO_URL}/installation"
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
        "app:\n"
        "  slug: change-harness-app\n"
        "  app_id: 123\n"
        "  installation_id: 9001\n"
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
        if method == "GET" and url == INSTALLATION_URL:
            return HttpResponse(
                200,
                {"id": 9001, "app_id": 123, "app_slug": "change-harness-app"},
            )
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
                "change_harness.hosts.github_settings.UrllibHttpTransport",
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
                "change_harness.hosts.github_settings.UrllibHttpTransport",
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
        created = fake.rulesets[1]
        status = next(
            rule
            for rule in created["rules"]
            if rule["type"] == "required_status_checks"
        )
        entries = {
            entry["context"]: entry
            for entry in status["parameters"]["required_status_checks"]
        }
        self.assertEqual(entries["change-harness/verdict"]["integration_id"], 123)

        writes_after_first = fake.writes()
        with mock.patch.dict(os.environ, {"CH_TOKEN": TOKEN}, clear=False):
            with mock.patch(
                "change_harness.hosts.github_settings.UrllibHttpTransport",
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
        self._doctor_missing_token_invalid_repo_and_missing_profile()

    def _doctor_missing_token_invalid_repo_and_missing_profile(self) -> None:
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
        # bootstrap writes no root/, so template-identity no longer WARNs for
        # an empty root: the local layer passes cleanly. (It read WARN when the
        # absent-template case could not tell "nothing to check" from "checked
        # and clean".) The property this test is about -- a usable tree with no
        # token concludes locally and skips the remote layer -- is unchanged.
        self.assertIn("LAYERS: local=PASS remote=SKIP", out.getvalue())
        self.assertNotIn("token:", out.getvalue())
        self.assertEqual(snapshot(self.root), before)

        with contextlib.chdir(self.root):
            with mock.patch.dict(os.environ, {}, clear=True):
                out = io.StringIO()
                err = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = cli.main(
                        ["doctor", "--repo", "not-a-slug", "--token-env", "CH_ABSENT"]
                    )
        # A malformed (non-path, non-slug) value is a usage error the command
        # refuses to resolve: exit 2 with a named message, not a mislabelled
        # layer failure and never a silent cwd fallback.
        self.assertEqual(code, 2)
        self.assertIn("repository must be owner/name", err.getvalue())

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
        (self.target / "change-harness.yaml").write_text(
            "layout: full\n", encoding="utf-8"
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

    def test_repo_markerless_directory_is_its_own_root_not_the_cwd(self) -> None:
        # A directory ``--repo`` is an instruction about which tree to touch.
        # A missing marker (no .git, no change-harness.yaml) does not license a
        # walk up into the cwd; the named directory is scaffolded in place and
        # the cwd stays untouched. #485: an explicit root needs no marker.
        bare = self.cwd.parent / "bare-tree"
        bare.mkdir()
        (bare / "change-harness.yaml").write_text("layout: full\n", encoding="utf-8")
        result = cli_in(
            self.cwd, ["onboard", "--repo", str(bare), "--apply", "--json"],
            env=script_env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(Path(data["root"]).resolve(), bare.resolve())
        self.assertTrue((bare / "root" / "trustees.yaml").is_file())
        self.assertEqual(self.listdir(self.cwd), [])

    def test_repo_file_path_is_an_error_not_the_cwd(self) -> None:
        # An existing non-directory path cannot be a tree. It must be rejected
        # as a path, not silently re-read as an owner/name slug.
        regular = self.cwd.parent / "regular.txt"
        regular.write_text("x\n", encoding="utf-8")
        result = cli_in(
            self.cwd, ["onboard", "--repo", str(regular), "--apply"], env=script_env()
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("exists but is not a directory", result.stderr)
        self.assertEqual(self.listdir(self.cwd), [])

    def test_missing_repo_directory_is_an_error(self) -> None:
        missing = self.cwd.parent / "does-not-exist"
        result = cli_in(
            self.cwd, ["onboard", "--repo", str(missing), "--apply"], env=script_env()
        )
        # A missing directory is a bad directory argument, not a repository
        # name. The branch must come from the shape of the argument, never
        # from whether the platform's absolute path happens to contain a slash.
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("does not exist", result.stderr)
        self.assertEqual(self.listdir(self.cwd), [])

    def test_missing_relative_path_is_an_error_not_an_owner_name(self) -> None:
        result = cli_in(
            self.cwd,
            ["onboard", "--repo", "./nope/widgets", "--apply"],
            env=script_env(),
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("does not exist", result.stderr)
        self.assertEqual(self.listdir(self.cwd), [])

    def test_platform_separator_does_not_change_the_branch(self) -> None:
        # The original defect: an absolute OS path carries a separator on POSIX
        # but not on Windows, so the same argument exited 2 on one platform and
        # 1 on the other, failing CI only on Linux.
        missing = self.cwd.parent / "still-missing"
        forms = (str(missing), str(missing).replace(os.sep, "/"))
        for form in forms:
            with self.subTest(form=form):
                result = cli_in(
                    self.cwd, ["onboard", "--repo", form, "--apply"],
                    env=script_env(),
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("does not exist", result.stderr)
        self.assertEqual(self.listdir(self.cwd), [])

    def test_owner_name_missing_directory_is_still_an_owner_name(self) -> None:
        # A value that is already a valid owner/name must keep the historical
        # meaning even though no such directory exists -- it must not be
        # re-classified as a missing path. It still needs a tree to onboard,
        # so the cwd carries a marker.
        subprocess.run(["git", "init", "-q"], cwd=self.cwd, check=True)
        (self.cwd / "change-harness.yaml").write_text(
            "layout: full\n", encoding="utf-8"
        )
        result = cli_in(
            self.cwd, ["onboard", "--repo", "acme/widgets", "--apply"],
            env=script_env(),
        )
        self.assertNotIn("does not exist", result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_without_repo_flag_the_cwd_is_still_the_tree(self) -> None:
        subprocess.run(
            ["git", "init", "-q"], cwd=self.cwd, check=True
        )
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/acme/cwdtree.git"],
            cwd=self.cwd,
            check=True,
        )
        (self.cwd / "change-harness.yaml").write_text(
            "layout: full\n", encoding="utf-8"
        )
        result = cli_in(self.cwd, ["onboard", "--apply", "--json"], env=script_env())
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(Path(data["root"]).resolve(), self.cwd.resolve())
        self.assertTrue((self.cwd / "root" / "trustees.yaml").is_file())
        # The other tree, ``self.target``, is untouched by a cwd onboarding: it
        # gains no root/ and no profiles/ (only what setUp gave it).
        self.assertFalse((self.target / "root").exists())
        self.assertFalse((self.target / "profiles").exists())


class RepoPathInsideCallerCheckoutTests(unittest.TestCase):
    """E: ``--repo <subdir of a checkout>`` must not reach the caller's tree.

    The directory argument is an instruction about which tree to touch. When it
    is a vendored/dropped directory inside somebody's own git checkout, the
    command must write *there* and leave the enclosing checkout byte-identical.
    Nothing may be found by walking up from the named directory.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.outer = base / "caller-checkout"
        self.outer.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.outer, check=True)
        self.target = self.outer / "some-vendor-drop"
        (self.target / "src").mkdir(parents=True)
        (self.target / "change-harness.yaml").write_text(
            "layout: full\n", encoding="utf-8"
        )
        write(self.target / "src" / "app.py", "print(1)\n")
        subprocess.run(["git", "add", "-A"], cwd=self.outer, check=True)
        subprocess.run(
            [
                "git", "-c", "user.email=a@b", "-c", "user.name=a",
                "commit", "-qm", "init",
            ],
            cwd=self.outer,
            check=True,
        )

    def snapshot(self, root: Path, *, exclude: Path | None = None) -> dict[str, bytes]:
        # The target is *inside* the outer tree, so a whole-tree compare would
        # count the intended writes as outer changes. The E claim is "the
        # enclosing checkout outside the named directory is unchanged", so the
        # named directory is subtracted from both snapshots.
        skip = exclude.resolve() if exclude is not None else None
        result: dict[str, bytes] = {}
        for path in root.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
                continue
            if skip is not None and skip in path.resolve().parents:
                continue
            result[path.relative_to(root).as_posix()] = path.read_bytes()
        return result

    def test_onboard_repo_subdir_writes_there_and_leaves_outer_untouched(self) -> None:
        outer_before = self.snapshot(self.outer, exclude=self.target)
        result = cli_in(
            self.outer,
            ["onboard", "--repo", str(self.target), "--apply", "--json"],
            env=script_env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(Path(data["root"]).resolve(), self.target.resolve())
        # The named directory was written...
        self.assertTrue((self.target / "root" / "trustees.yaml").is_file())
        self.assertTrue((self.target / "profiles" / "change-harness.json").is_file())
        # ...and the enclosing checkout, outside the named directory, is
        # byte-identical for every outer file; volatile .git maintenance files
        # are excluded, just like the module-level snapshot helper.
        self.assertEqual(self.snapshot(self.outer, exclude=self.target), outer_before)
        self.assertFalse((self.outer / "root").exists())
        self.assertFalse((self.outer / "profiles").exists())

    def test_doctor_repo_subdir_inspects_that_tree_not_the_caller(self) -> None:
        result = cli_in(
            self.outer,
            ["doctor", "--repo", str(self.target), "--token-env", "CH_ABSENT"],
            env=script_env(),
        )
        out = result.stdout + result.stderr
        # The path is the tree, not an owner/name slug. The pre-fix bug printed
        # "repository must be owner/name, got '<path>'" and exited 1.
        self.assertNotIn("repository must be owner/name", out)
        # The name could not be inferred from a remote-less drop, so the loud
        # placeholder warning is expected and names the drop, not the caller.
        self.assertIn("repository not inferable", out)
        self.assertIn("some-vendor-drop", out)
        # The inspected repository name is the drop's placeholder, never the
        # enclosing checkout's directory name.
        self.assertIn("repository=local/some-vendor-drop", out)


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
        (self.target / "change-harness.yaml").write_text(
            "layout: full\n", encoding="utf-8"
        )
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
        (self.target / "change-harness.yaml").write_text(
            "layout: full\n", encoding="utf-8"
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
        subprocess.run(["git", "init", "-q"], cwd=self.cwd, check=True)
        (self.cwd / "change-harness.yaml").write_text(
            "layout: full\n", encoding="utf-8"
        )
        result = cli_in(
            self.cwd,
            ["onboard", "--repo", "acme/widgets", "--apply", "--json"],
            env=script_env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("repository not inferable", result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["repo"], "acme/widgets")
        # owner/name keeps the historical cwd-as-root behaviour, but only when
        # the cwd is itself a checkout.
        self.assertEqual(Path(data["root"]).resolve(), self.cwd.resolve())
        self.assertEqual(self.listdir(self.target), [".git"])


if __name__ == "__main__":
    unittest.main()
