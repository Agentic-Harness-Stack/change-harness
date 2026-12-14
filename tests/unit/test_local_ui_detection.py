from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from change_harness.local_ui import detection

from change_harness.local_ui.detection import _GitState


def state(**overrides: object) -> _GitState:
    values = {
        "host": None,
        "remote_full_name": None,
        "default_branch": None,
        "current_branch": None,
        "dirty": None,
    }
    values.update(overrides)
    return _GitState(**values)  # type: ignore[arg-type]


class RemoteIdentityTests(unittest.TestCase):
    def test_https_remote_strips_credentials(self) -> None:
        self.assertEqual(
            detection._remote_identity(
                "https://user:token@github.com/acme/demo.git"
            ),
            ("github.com", "acme/demo"),
        )

    def test_scp_and_ssh_remotes(self) -> None:
        self.assertEqual(
            detection._remote_identity("git@github.com:acme/demo.git"),
            ("github.com", "acme/demo"),
        )
        self.assertEqual(
            detection._remote_identity(
                "ssh://git@gitlab.example:2222/group/sub/repo.git"
            ),
            ("gitlab.example", "group/sub/repo"),
        )

    def test_local_and_invalid_remotes_have_no_host(self) -> None:
        for value in (
            None,
            "",
            "file:///tmp/repo.git",
            "/tmp/repo.git",
            "C:\\repo",
            "ftp://github.com/acme/demo",
            "https://github.com/acme/de\nmo",
        ):
            with self.subTest(value=value):
                self.assertEqual(detection._remote_identity(value), (None, None))

    def test_host_without_owner_keeps_the_host(self) -> None:
        self.assertEqual(
            detection._remote_identity("https://github.com/acme"),
            ("github.com", None),
        )


class ValueCleaningTests(unittest.TestCase):
    def test_branch_names(self) -> None:
        self.assertEqual(detection._branch_name("main"), "main")
        self.assertEqual(detection._branch_name("feature/x"), "feature/x")
        for value in (
            None,
            "",
            "HEAD",
            "a..b",
            "/x",
            "-x",
            "x/",
            "x.",
            "bad branch",
            "REPLACE_WITH_BRANCH",
            "x" * 201,
        ):
            with self.subTest(value=value):
                self.assertIsNone(detection._branch_name(value))

    def test_full_names(self) -> None:
        self.assertEqual(detection._clean_full_name("acme/demo"), "acme/demo")
        self.assertEqual(
            detection._clean_full_name("group/sub/repo/"), "group/sub/repo"
        )
        for value in (
            None,
            "acme",
            "/acme/demo",
            "../demo",
            "acme/..",
            "acme/-demo",
            "acme/demo\n",
            "REPLACE_WITH_OWNER/REPLACE_WITH_REPO",
            "a" * 300 + "/b",
        ):
            with self.subTest(value=value):
                self.assertIsNone(detection._clean_full_name(value))

    def test_safe_display_name(self) -> None:
        self.assertEqual(detection._safe_name("/"), "repo")
        self.assertEqual(detection._safe_name("/a/b"), "b")
        self.assertEqual(detection._safe_name("C:\\Users\\me\\repo"), "repo")
        self.assertEqual(detection._safe_name("bad\nname"), "badname")
        self.assertEqual(detection._safe_name(None), "repo")
        self.assertEqual(len(detection._safe_name("x" * 200)), 100)

    def test_test_commands(self) -> None:
        self.assertEqual(
            detection._safe_command("  python -m pytest  "), "python -m pytest"
        )
        for value in (
            None,
            "",
            "pytest\nrm -rf /",
            "/usr/bin/python -m pytest",
            "pytest --token=SECRET",
            "REPLACE_WITH_TEST_COMMAND",
            "REPLACE_WITH",
            "x" * 300,
        ):
            with self.subTest(value=value):
                self.assertIsNone(detection._safe_command(value))
        self.assertEqual(
            detection._safe_command(
                "pptforge build examples/sample_spec.yaml -o /tmp/sample.pptx"
            ),
            "pptforge build examples/sample_spec.yaml",
        )

    def test_check_names(self) -> None:
        self.assertEqual(detection._safe_check_name(" quality (3.12) "), "quality (3.12)")
        for value in (
            None,
            "",
            "${{ matrix.python }}",
            "/absolute/check",
            "pytest --token=SECRET",
            "REPLACE_WITH_CHECK",
            "x" * 201,
        ):
            with self.subTest(value=value):
                self.assertIsNone(detection._safe_check_name(value))

    def test_package_dependency_lookup(self) -> None:
        package = {"devDependencies": {"typescript": "5"}}
        self.assertTrue(detection._package_has_dependency(package, "typescript"))
        self.assertFalse(detection._package_has_dependency(package, "jest"))
        self.assertFalse(detection._package_has_dependency({"x": 1}, "typescript"))


class LocalMetadataTests(unittest.TestCase):
    def test_visibility_uses_only_public_config_values(self) -> None:
        private = SimpleNamespace(detected={"visibility": "private"})
        unknown = SimpleNamespace(detected={"visibility": "internal"})
        self.assertEqual(
            detection._visibility(SimpleNamespace(config=private)), "private"
        )
        self.assertEqual(
            detection._visibility(SimpleNamespace(config=unknown)), "unknown"
        )
        self.assertEqual(detection._visibility(SimpleNamespace(config=None)), "unknown")

    def test_configured_branch_prefers_an_explicit_config_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "change-harness.yaml").write_text(
                "schema: change-harness/consumer/v0.1\n"
                "branch: release\n",
                encoding="utf-8",
            )
            self.assertEqual(
                detection._configured_branch(
                    SimpleNamespace(root=root, config=None),
                    state(default_branch="main"),
                ),
                "release",
            )

    def test_absent_config_branch_follows_detected_then_main(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "change-harness.yaml").write_text(
                "schema: change-harness/consumer/v0.1\n", encoding="utf-8"
            )
            self.assertEqual(
                detection._configured_branch(
                    SimpleNamespace(root=root, config=None),
                    state(default_branch="main"),
                ),
                "main",
            )
            self.assertEqual(
                detection._configured_branch(
                    SimpleNamespace(root=root, config=None),
                    state(current_branch="develop"),
                ),
                "develop",
            )
            self.assertEqual(
                detection._configured_branch(
                    SimpleNamespace(root=root, config=None), state()
                ),
                "main",
            )

    def test_protected_branch_reads_refs_without_running_git(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git_dir = root / ".git"
            (git_dir / "refs" / "heads").mkdir(parents=True)
            (git_dir / "HEAD").write_text(
                "ref: refs/heads/trunk\n", encoding="utf-8"
            )
            self.assertEqual(
                detection.protected_branch(SimpleNamespace(root=root)), "trunk"
            )
            (git_dir / "refs" / "remotes" / "origin").mkdir(parents=True)
            (git_dir / "refs" / "remotes" / "origin" / "HEAD").write_text(
                "ref: refs/remotes/origin/release\n", encoding="utf-8"
            )
            self.assertEqual(
                detection.protected_branch(SimpleNamespace(root=root)), "release"
            )

    def test_repository_full_name_falls_back_to_the_checkout(self) -> None:
        entry = SimpleNamespace(full_name="local/demo", path="/tmp/demo")
        config = SimpleNamespace(repository="acme/configured")
        self.assertEqual(
            detection._repository_full_name(
                SimpleNamespace(config=config), entry, state()
            ),
            "acme/configured",
        )
        self.assertEqual(
            detection._repository_full_name(
                SimpleNamespace(config=None),
                entry,
                state(remote_full_name="acme/remote"),
            ),
            "acme/remote",
        )
        self.assertEqual(
            detection._repository_full_name(
                SimpleNamespace(config=None), entry, state()
            ),
            "local/demo",
        )
        broken = SimpleNamespace(full_name="not-a-full-name", path="/tmp/demo")
        self.assertEqual(
            detection._repository_full_name(
                SimpleNamespace(config=None), broken, state()
            ),
            "local/demo",
        )


class FileDetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, relative: str, text: str = "") -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_language_detection(self) -> None:
        self.write("main.py")
        self.assertEqual(detection._detect_language(self.root, None), "Python")
        (self.root / "main.py").unlink()

        package = {"devDependencies": {"typescript": "5"}}
        self.write("package.json", json.dumps(package))
        self.write("tsconfig.json", "{}")
        self.assertEqual(
            detection._detect_language(self.root, package), "TypeScript"
        )
        (self.root / "tsconfig.json").unlink()
        self.assertEqual(
            detection._detect_language(self.root, {"dependencies": {}}),
            "JavaScript",
        )

        self.write("go.mod")
        self.assertEqual(detection._detect_language(self.root, None), "Go")
        (self.root / "go.mod").unlink()

        self.write("Cargo.toml")
        self.assertEqual(detection._detect_language(self.root, None), "Rust")
        (self.root / "Cargo.toml").unlink()

        self.write("Gemfile")
        self.assertEqual(detection._detect_language(self.root, None), "Ruby")
        (self.root / "Gemfile").unlink()

        self.write("pom.xml")
        self.assertEqual(detection._detect_language(self.root, None), "Java")
        (self.root / "pom.xml").unlink()

        self.write("composer.json")
        self.assertEqual(detection._detect_language(self.root, None), "PHP")
        (self.root / "composer.json").unlink()

        self.write("App.csproj")
        self.assertEqual(detection._detect_language(self.root, None), "C#")
        (self.root / "App.csproj").unlink()

        self.assertIsNone(detection._detect_language(self.root, None))

    def test_apps_and_root_policy_require_readable_documents(self) -> None:
        self.assertEqual(detection._apps(self.root), [])
        self.write(
            "root/apps.yaml",
            "apps:\n"
            "  - slug: adjudicator\n"
            "  - slug: bad slug\n"
            "  - slug: adjudicator\n"
            "  - slug: merger\n",
        )
        self.assertEqual(detection._apps(self.root), ["adjudicator", "merger"])

        self.assertFalse(detection._root_present(self.root))
        self.write("root/lightweight-policy.json", "{not json")
        self.assertFalse(detection._root_present(self.root))
        self.write("root/lightweight-policy.json", "{}")
        self.assertTrue(detection._root_present(self.root))

    def test_placeholder_apps_and_root_policy_are_not_valid(self) -> None:
        self.write(
            "root/apps.yaml",
            "apps:\n"
            "  - slug: REPLACE_WITH_YOUR_ADJUDICATOR_SLUG\n"
            "    app_id: 0\n"
            "  - slug: REPLACE_WITH_YOUR_MERGER_SLUG\n"
            "    app_id: 0\n",
        )
        self.assertEqual(detection._apps(self.root), [])
        self.write(
            "root/lightweight-policy.json",
            json.dumps({"root_fingerprint": "REPLACE_WITH_ROOT_FINGERPRINT"}),
        )
        self.assertFalse(detection._root_present(self.root))

    def test_profile_test_command_is_bounded_and_root_relative(self) -> None:
        context = SimpleNamespace(
            root=self.root,
            config=SimpleNamespace(profile="profiles/change-harness.json"),
        )
        self.assertIsNone(detection._profile_test_command(context))
        self.write(
            "profiles/change-harness.json",
            json.dumps({"phases": {"tests": {"command": "python -m pytest"}}}),
        )
        self.assertEqual(
            detection._profile_test_command(context), "python -m pytest"
        )
        self.write(
            "profiles/change-harness.json",
            json.dumps({"phases": {"tests": {"command": "REPLACE_WITH_TEST_COMMAND"}}}),
        )
        self.assertIsNone(detection._profile_test_command(context))

        escaped = SimpleNamespace(
            root=self.root,
            config=SimpleNamespace(profile="../outside.json"),
        )
        self.assertIsNone(detection._profile_path(escaped))

    def test_package_document_rejects_invalid_json(self) -> None:
        self.write("package.json", "{not json")
        self.assertIsNone(detection._package_document(self.root))
        self.write("package.json", "[]")
        self.assertIsNone(detection._package_document(self.root))
        self.write("package.json", '{"scripts": {"test": "vitest"}}')
        self.assertIsInstance(detection._package_document(self.root), dict)


class VerificationRequirementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, relative: str, text: str = "") -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def build(self) -> dict:
        context = SimpleNamespace(root=self.root, config=None)
        package = detection._package_document(self.root)
        language = detection._detect_language(self.root, package)
        return detection._verification_requirements(
            self.root, context, language, package
        )

    def test_pyproject_version_pytest_and_uv_lockfile(self) -> None:
        self.write("pyproject.toml", '[project]\nrequires-python = ">=3.11"\n')
        self.write("tests/test_app.py", "def test_ok():\n    assert True\n")
        self.write("uv.lock", "version = 1\n")

        document = self.build()

        self.assertEqual(
            detection.VERIFICATION_SCHEMA,
            "change-harness/verification-requirements/v0.1",
        )
        self.assertEqual(
            document["runtime"],
            {"language": "python", "versions": ["3.11"], "source": "pyproject"},
        )
        self.assertEqual(document["dependency_manager"], "uv")
        self.assertEqual(
            document["lockfiles"],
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
        self.assertEqual(document["commands"]["test"], "python -m pytest")
        self.assertTrue(document["ready"])
        self.assertIsNone(document["reason"])
        self.assertNotIn(str(self.root), json.dumps(document))

    def test_dot_python_version_is_a_version_source(self) -> None:
        self.write(".python-version", "3.12.1\n")
        self.write("pytest.ini", "[pytest]\n")

        document = self.build()

        self.assertEqual(
            document["runtime"],
            {"language": "python", "versions": ["3.12"], "source": "python-version"},
        )
        self.assertEqual(document["commands"]["test"], "python -m pytest")

    def test_ci_matrix_sets_versions_and_expands_checks(self) -> None:
        self.write(
            ".github/workflows/ci.yml",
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
            "      - run: ruff check .\n"
            "  docs:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - run: echo docs\n",
        )
        self.write("main.py", "print('fixture')\n")

        document = self.build()

        self.assertEqual(
            document["runtime"],
            {
                "language": "python",
                "versions": ["3.11", "3.12"],
                "source": "ci-matrix",
            },
        )
        self.assertEqual(
            document["matrix"], [{"python": "3.11"}, {"python": "3.12"}]
        )
        self.assertEqual(
            document["ci_checks"], ["quality (3.11)", "quality (3.12)", "docs"]
        )
        self.assertEqual(document["commands"]["test"], "python -m pytest")
        self.assertEqual(document["commands"]["static"], "ruff check .")
        self.assertTrue(document["ready"])

    def test_project_without_tests_is_not_ready(self) -> None:
        self.write("pyproject.toml", '[project]\nrequires-python = ">=3.11"\n')
        self.write("src/app.py", "VALUE = 1\n")

        document = self.build()

        self.assertIsNone(document["commands"]["test"])
        self.assertFalse(document["ready"])
        self.assertIn("test command", document["reason"])
        self.assertEqual(document["runtime"]["versions"], ["3.11"])

    def test_unknown_project_is_not_ready(self) -> None:
        document = self.build()

        self.assertEqual(
            document["runtime"],
            {"language": "unknown", "versions": [], "source": "unknown"},
        )
        self.assertEqual(document["dependency_manager"], "unknown")
        self.assertEqual(document["lockfiles"], [])
        self.assertEqual(
            document["commands"], {"test": None, "build": None, "static": None}
        )
        self.assertEqual(document["matrix"], [])
        self.assertFalse(document["ready"])
        self.assertIn("unknown project language", document["reason"])

    def test_absolute_and_secret_like_ci_commands_are_dropped(self) -> None:
        self.write(
            ".github/workflows/ci.yml",
            "name: CI\n"
            "on: [push]\n"
            "jobs:\n"
            "  test:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - run: /usr/bin/python -m pytest\n"
            "      - run: python -m pytest --token=SECRET-CI-TOKEN\n",
        )
        self.write("main.py", "print('fixture')\n")

        document = self.build()

        self.assertIsNone(document["commands"]["test"])
        text = json.dumps(document)
        self.assertNotIn("/usr/bin/python", text)
        self.assertNotIn("SECRET-CI-TOKEN", text)
        self.assertNotIn(str(self.root), text)

    def context(self) -> SimpleNamespace:
        config = SimpleNamespace(
            profile="profiles/change-harness.json",
            required_checks=(),
            reviewers=(),
            repository=None,
            detected=None,
            policy=None,
            overlay=None,
            ownership=None,
        )
        return SimpleNamespace(root=self.root, config=config, warnings=[])

    def write_placeholder_setup(self) -> None:
        self.write(
            "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/pptforge\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "profile: profiles/change-harness.json\n",
        )
        self.write(
            "profiles/change-harness.json",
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
        self.write(
            "root/lightweight-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/lightweight-policy/v0.1",
                    "root_fingerprint": "REPLACE_WITH_ROOT_FINGERPRINT",
                    "valid_from": "REPLACE_WITH_ISO8601_TIMESTAMP",
                },
                indent=2,
            )
            + "\n",
        )
        self.write(
            "root/apps.yaml",
            "schema: change-harness/apps/v0.1\n"
            "apps:\n"
            "  - slug: REPLACE_WITH_YOUR_ADJUDICATOR_SLUG\n"
            "    app_id: 0\n"
            "    client_id: REPLACE_WITH_YOUR_CLIENT_ID\n"
            "  - slug: REPLACE_WITH_YOUR_MERGER_SLUG\n"
            "    app_id: 0\n"
            "    client_id: REPLACE_WITH_YOUR_CLIENT_ID\n",
        )
        self.write(
            "root/authority.yaml",
            "seats:\n"
            "  author:\n"
            "    principals: [agent:REPLACE_WITH_YOUR_AUTHOR]\n",
        )
        self.write(
            "root/trustees.yaml",
            "trustees:\n"
            "  - id: REPLACE_WITH_YOUR_TRUSTEE_ID\n"
            "    key_id: REPLACE_WITH_YOUR_KEY_ID\n",
        )

    def write_pptforge_ci(self) -> None:
        self.write(
            "pyproject.toml",
            "[project]\n"
            'name = "pptforge"\n'
            'requires-python = ">=3.11"\n'
            "[tool.pytest.ini_options]\n"
            'testpaths = ["tests"]\n',
        )
        self.write("src/pptforge/__init__.py", "VERSION = '0.1.0'\n")
        self.write("tests/test_sample.py", "def test_sample():\n    assert True\n")
        self.write("examples/sample_spec.yaml", "pages: []\n")
        self.write(
            ".github/workflows/ci.yml",
            "name: CI\n"
            "on:\n"
            "  pull_request:\n"
            "jobs:\n"
            "  quality:\n"
            "    runs-on: ubuntu-latest\n"
            "    strategy:\n"
            "      fail-fast: false\n"
            "      matrix:\n"
            '        python-version: ["3.11", "3.12", "3.13"]\n'
            "    steps:\n"
            "      - run: python -m ruff check src tests\n"
            "      - run: python -m mypy src\n"
            "      - run: python -m pytest\n"
            "      - run: pptforge build examples/sample_spec.yaml -o /tmp/sample.pptx\n"
            "      - run: /usr/bin/python -m pytest\n"
            "      - run: python -m pytest --token=SECRET-PPTFORGE-TOKEN\n",
        )

    def test_placeholder_profile_root_apps_are_reported_not_ready(self) -> None:
        self.write_placeholder_setup()
        self.write("main.py", "print('fixture')\n")
        context = self.context()
        entry = SimpleNamespace(
            repo_id="r1", full_name="acme/pptforge", path=str(self.root)
        )

        document = detection.build_detection(context, entry)

        change_harness = document["change_harness"]
        self.assertFalse(change_harness["configured"])
        self.assertFalse(change_harness["root"])
        self.assertEqual(change_harness["apps"], [])
        issues = change_harness["template_issues"]
        issue_paths = {issue["path"] for issue in issues}
        self.assertTrue(
            {
                "profiles/change-harness.json",
                "root/lightweight-policy.json",
                "root/apps.yaml",
                "root/authority.yaml",
                "root/trustees.yaml",
            }
            <= issue_paths
        )
        profile_issue = next(
            issue
            for issue in issues
            if issue["path"] == "profiles/change-harness.json"
        )
        self.assertEqual(
            profile_issue["tokens"],
            ["REPLACE_WITH_STATIC_COMMAND", "REPLACE_WITH_TEST_COMMAND"],
        )
        self.assertEqual(document["next_action"], "start_setup")
        self.assertIsNone(document["test_command"])

        verification = document["verification"]
        self.assertFalse(verification["ready"])
        self.assertEqual(
            verification["commands"],
            {"test": None, "build": None, "static": None},
        )
        missing_pairs = {
            (entry["code"], entry["field"]) for entry in verification["missing"]
        }
        self.assertIn(("placeholder_command", "commands.static"), missing_pairs)
        self.assertIn(("placeholder_command", "commands.test"), missing_pairs)
        self.assertIn(
            ("template_placeholder", "root/apps.yaml"), missing_pairs
        )
        self.assertIn(
            ("template_placeholder", "profiles/change-harness.json"),
            missing_pairs,
        )
        self.assertIn(
            ("runner_requirements_unresolved", "runtime"), missing_pairs
        )
        self.assertIn(("missing_test_command", "commands.test"), missing_pairs)
        self.assertTrue(verification["reason"])
        self.assertIn("placeholder", verification["reason"])
        self.assertNotIn(str(self.root), json.dumps(document))

    def test_pptforge_ci_provides_suggestions_without_absolute_paths(self) -> None:
        self.write_placeholder_setup()
        self.write_pptforge_ci()
        context = self.context()
        entry = SimpleNamespace(
            repo_id="r1", full_name="acme/pptforge", path=str(self.root)
        )

        document = detection.build_detection(context, entry)

        verification = document["verification"]
        self.assertFalse(verification["ready"])
        self.assertEqual(verification["commands"]["test"], "python -m pytest")
        self.assertEqual(
            verification["commands"]["static"],
            "python -m ruff check src tests",
        )
        self.assertEqual(
            verification["commands"]["build"],
            "pptforge build examples/sample_spec.yaml",
        )
        suggestions = verification["suggestions"]
        self.assertEqual(
            suggestions["static"],
            [
                "python -m ruff check src tests",
                "python -m mypy src",
            ],
        )
        self.assertEqual(suggestions["test"], ["python -m pytest"])
        self.assertEqual(
            suggestions["build"],
            ["pptforge build examples/sample_spec.yaml"],
        )
        self.assertIn("src", suggestions["source"])
        self.assertIn("tests", suggestions["source"])
        missing_pairs = {
            (entry["code"], entry["field"]) for entry in verification["missing"]
        }
        self.assertIn(("placeholder_command", "commands.static"), missing_pairs)
        self.assertIn(("placeholder_command", "commands.test"), missing_pairs)
        self.assertFalse(document["change_harness"]["configured"])
        self.assertEqual(document["change_harness"]["apps"], [])
        self.assertFalse(document["change_harness"]["root"])

        text = json.dumps(document)
        self.assertNotIn("/tmp/sample.pptx", text)
        self.assertNotIn("/usr/bin/python", text)
        self.assertNotIn("SECRET-PPTFORGE-TOKEN", text)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(str(Path.home()), text)

    def test_valid_setup_without_placeholders_is_clean(self) -> None:
        self.write(
            "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/pptforge\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "profile: profiles/change-harness.json\n",
        )
        self.write(
            "profiles/change-harness.json",
            json.dumps(
                {
                    "schema": "change-harness/verification-profile/v0.1",
                    "project": "pptforge",
                    "phases": {
                        "static": {
                            "command": "python -m ruff check src tests",
                            "timeout": 300,
                        },
                        "tests": {
                            "command": "python -m pytest",
                            "timeout": 900,
                        },
                        "build": {
                            "command": "pptforge build examples/sample_spec.yaml",
                            "timeout": 900,
                        },
                    },
                    "cadences": {
                        "verify": ["static", "tests"],
                        "merge": ["static", "tests", "build"],
                    },
                    "risks": {
                        "R0": ["static"],
                        "R1": ["static", "tests"],
                        "R2": ["static", "tests", "build"],
                    },
                    "capability": {},
                    "autonomy_ceiling": "R2",
                },
                indent=2,
            )
            + "\n",
        )
        self.write(
            "root/lightweight-policy.json",
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1", "epoch": 1})
            + "\n",
        )
        self.write(
            "root/apps.yaml",
            "apps:\n"
            "  - slug: adjudicator\n"
            "    app_id: 101\n"
            "  - slug: merger\n"
            "    app_id: 202\n",
        )
        self.write_pptforge_ci()
        context = self.context()
        entry = SimpleNamespace(
            repo_id="r1", full_name="acme/pptforge", path=str(self.root)
        )

        document = detection.build_detection(context, entry)

        change_harness = document["change_harness"]
        self.assertEqual(change_harness["template_issues"], [])
        self.assertTrue(change_harness["configured"])
        self.assertTrue(change_harness["root"])
        self.assertEqual(change_harness["apps"], ["adjudicator", "merger"])
        verification = document["verification"]
        self.assertTrue(verification["ready"])
        self.assertIsNone(verification["reason"])
        self.assertEqual(verification["missing"], [])

    def test_no_ci_reports_missing_guidance(self) -> None:
        self.write(
            "pyproject.toml",
            '[project]\nrequires-python = ">=3.11"\n',
        )
        self.write("src/app.py", "VALUE = 1\n")
        context = SimpleNamespace(root=self.root, config=None)

        document = detection._verification_requirements(
            self.root, context, "Python", None
        )

        self.assertFalse(document["ready"])
        self.assertIn("test command", document["reason"])
        self.assertEqual(
            document["suggestions"],
            {"static": [], "test": [], "build": [], "source": []},
        )
        missing = {entry["code"]: entry for entry in document["missing"]}
        self.assertIn("missing_test_command", missing)
        self.assertIn("missing_build_command", missing)
        self.assertIn("no_ci_commands", missing)
        self.assertIn("warning", missing["missing_build_command"]["message"])
        self.assertIn(".github/workflows", missing["no_ci_commands"]["message"])

    def test_config_linked_file_placeholders_are_scanned(self) -> None:
        self.write(
            "policies/consumer.policy.json",
            json.dumps({"profile": "REPLACE_WITH_PROFILE"}),
        )
        config = SimpleNamespace(
            profile="profiles/change-harness.json",
            required_checks=(),
            reviewers=(),
            repository=None,
            detected=None,
            policy=None,
            overlay="policies/consumer.policy.json",
            ownership=None,
        )
        context = SimpleNamespace(root=self.root, config=config)

        issues = detection._template_issues(self.root, context)

        linked = [issue for issue in issues if issue["path"] == "policies/consumer.policy.json"]
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["tokens"], ["REPLACE_WITH_PROFILE"])

    def test_config_identity_placeholders_are_not_claimed(self) -> None:
        self.write(
            "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: REPLACE_WITH_OWNER/REPLACE_WITH_REPO\n"
            "branch: REPLACE_WITH_BRANCH\n"
            "profile: profiles/change-harness.json\n"
            "required_checks:\n"
            "  - REPLACE_WITH_CHECK\n"
            "  - quality\n",
        )
        self.write(
            "profiles/change-harness.json",
            json.dumps(
                {
                    "phases": {
                        "static": {"command": "python -m ruff check ."},
                        "tests": {"command": "python -m pytest"},
                    }
                }
            ),
        )
        self.write("main.py", "print('fixture')\n")
        config = SimpleNamespace(
            profile="profiles/change-harness.json",
            required_checks=("REPLACE_WITH_CHECK", "quality"),
            reviewers=(),
            repository="REPLACE_WITH_OWNER/REPLACE_WITH_REPO",
            detected=None,
            policy=None,
            overlay=None,
            ownership=None,
        )
        context = SimpleNamespace(root=self.root, config=config)
        entry = SimpleNamespace(
            repo_id="r1", full_name="acme/pptforge", path=str(self.root)
        )

        document = detection.build_detection(context, entry)

        self.assertEqual(document["repo"]["full_name"], "acme/pptforge")
        self.assertNotIn("REPLACE_WITH", document["change_harness"]["protected_branch"])
        self.assertFalse(document["change_harness"]["configured"])
        issue_paths = {
            issue["path"] for issue in document["change_harness"]["template_issues"]
        }
        self.assertIn("change-harness.yaml", issue_paths)
        self.assertNotIn("REPLACE_WITH_CHECK", document["ci_checks"])
        self.assertIn("quality", document["ci_checks"])


if __name__ == "__main__":
    unittest.main()
