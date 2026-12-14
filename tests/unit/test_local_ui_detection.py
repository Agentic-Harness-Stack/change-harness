from __future__ import annotations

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
            "x" * 300,
        ):
            with self.subTest(value=value):
                self.assertIsNone(detection._safe_command(value))

    def test_check_names(self) -> None:
        self.assertEqual(detection._safe_check_name(" quality (3.12) "), "quality (3.12)")
        for value in (
            None,
            "",
            "${{ matrix.python }}",
            "/absolute/check",
            "pytest --token=SECRET",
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


if __name__ == "__main__":
    unittest.main()
