from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from change_harness.test_manifest import ManifestError, TestManifest, manifest_digest
from trusted_tests import (
    TestOutputError,
    TrustedTestsError,
    _core_id_command,
    _normalize_setup,
    _pythonpath_entries,
    _refresh_gates_lock,
    _split_core_manifest,
    _valid_test_id,
    _validate_deps_dir,
    build_expected_manifest,
    ensure_verbose,
    parse_actual_test_ids,
    parse_skipped_ids,
    parse_verbose_test_ids,
    run_trusted_tests,
)


class VerboseOutputParsingTests(unittest.TestCase):
    def test_parses_ids_from_verbose_unittest_output(self) -> None:
        output = textwrap.dedent(
            """\
            test_alpha (test_sample.SampleTests.test_alpha) ... ok
            test_doc (test_sample.SampleTests.test_doc)
            A short docstring. ... ok
            test_skip (test_sample.SampleTests.test_skip) ... skipped 'reason'
            test_failure (test_sample.SampleTests.test_failure) ... FAIL
            ----------------------------------------------------------------------
            Ran 4 tests in 0.123s

            FAILED (failures=1, skipped=1)
            """
        )

        self.assertEqual(
            parse_verbose_test_ids(output),
            [
                "test_sample.SampleTests.test_alpha",
                "test_sample.SampleTests.test_doc",
                "test_sample.SampleTests.test_failure",
                "test_sample.SampleTests.test_skip",
            ],
        )
        self.assertEqual(parse_actual_test_ids(output), parse_verbose_test_ids(output))

    def test_skipped_ids_are_named(self) -> None:
        output = textwrap.dedent(
            """\
            test_alpha (test_sample.SampleTests.test_alpha) ... ok
            test_skip (test_sample.SampleTests.test_skip) ... skipped 'reason'
            Ran 2 tests in 0.123s

            OK (skipped=1)
            """
        )

        self.assertEqual(
            parse_skipped_ids(output), ["test_sample.SampleTests.test_skip"]
        )

    def test_ok_summary_with_skips_is_not_parsed_as_id(self) -> None:
        output = textwrap.dedent(
            """\
            test_alpha (test_sample.SampleTests.test_alpha) ... ok
            test_skip (test_sample.SampleTests.test_skip) ... skipped 'reason'
            ----------------------------------------------------------------------
            Ran 2 tests in 0.123s

            OK (skipped=1)
            """
        )

        self.assertEqual(
            parse_verbose_test_ids(output),
            [
                "test_sample.SampleTests.test_alpha",
                "test_sample.SampleTests.test_skip",
            ],
        )
        self.assertEqual(parse_actual_test_ids(output), parse_verbose_test_ids(output))

    def test_failed_single_token_summary_is_not_parsed_as_id(self) -> None:
        output = textwrap.dedent(
            """\
            test_alpha (test_sample.SampleTests.test_alpha) ... ERROR
            ----------------------------------------------------------------------
            Ran 1 tests in 0.123s

            FAILED (errors=1)
            """
        )

        self.assertEqual(
            parse_verbose_test_ids(output),
            ["test_sample.SampleTests.test_alpha"],
        )

    def test_empty_output_fails_closed(self) -> None:
        with self.assertRaises(TestOutputError):
            parse_verbose_test_ids("Ran 0 tests in 0.000s\n\nOK\n")

    def test_duplicate_ids_fail_closed(self) -> None:
        output = textwrap.dedent(
            """\
            test_alpha (test_sample.SampleTests.test_alpha) ... ok
            test_alpha (test_sample.SampleTests.test_alpha) ... ok
            Ran 2 tests in 0.123s

            OK
            """
        )

        with self.assertRaises(TestOutputError):
            parse_verbose_test_ids(output)

    def test_count_mismatch_fails_closed(self) -> None:
        output = textwrap.dedent(
            """\
            test_alpha (test_sample.SampleTests.test_alpha) ... ok
            Ran 2 tests in 0.123s

            OK
            """
        )

        with self.assertRaises(TestOutputError):
            parse_actual_test_ids(output)

    def test_malformed_id_fails_closed(self) -> None:
        output = "test_alpha (test_sample..SampleTests.test_alpha) ... ok\nRan 1 test in 0.1s\n"

        with self.assertRaises(TestOutputError):
            parse_verbose_test_ids(output)

    def test_parameterised_result_line_yields_one_id(self) -> None:
        # unittest prints str(self.params) between the id and the status. The
        # parameter may itself look like a test id, which used to make the whole
        # run unparseable: every PR then reported `trusted test evidence has no
        # actual ids` regardless of what it changed (night board round 21).
        output = (
            "test_helpers_importers_are_importable_as_package_modules "
            "(test_helpers_contract.HelpersContractTests."
            "test_helpers_importers_are_importable_as_package_modules) "
            "(module='tests.test_root_approval_upload') ... FAIL\n"
            "test_ok (test_sample.SampleTests.test_ok) ... ok\n"
            "Ran 2 tests in 0.1s\n\nFAILED (failures=1)\n"
        )

        self.assertEqual(
            parse_verbose_test_ids(output),
            [
                "test_helpers_contract.HelpersContractTests."
                "test_helpers_importers_are_importable_as_package_modules",
                "test_sample.SampleTests.test_ok",
            ],
        )

    def test_multiple_parameter_groups_yield_one_id(self) -> None:
        output = textwrap.dedent(
            """\
            test_p (mod.Cls.test_p) (a=1) (b={'k': 2}) ... ok
            Ran 1 test in 0.1s

            OK
            """
        )

        self.assertEqual(parse_verbose_test_ids(output), ["mod.Cls.test_p"])

    def test_parameterised_line_cannot_hide_a_second_id(self) -> None:
        # The parameterised form must not become a way to smuggle a second run
        # onto one line: two results glued together keep failing closed.
        output = "test_x (a.B.c) (p=1) ... test_y (a.B.d) ... ok\nRan 1 test in 0.1s\n"

        with self.assertRaises(TestOutputError):
            parse_verbose_test_ids(output)

    def test_unclosed_parameter_group_fails_closed(self) -> None:
        output = "test_x (a.B.c) (malformed ... ok\nRan 1 test in 0.1s\n"

        with self.assertRaises(TestOutputError):
            parse_verbose_test_ids(output)

    def test_status_words_are_not_test_ids(self) -> None:
        # ``str.isidentifier()`` says FAIL/ERROR are identifiers, so an id check
        # built on it cannot separate a status word from a dotted id.
        for word in ("FAIL", "ERROR", "ok", "skipped"):
            with self.subTest(word=word):
                self.assertFalse(_valid_test_id(word))
        self.assertTrue(_valid_test_id("tests.test_trusted_tests"))
        self.assertFalse(_valid_test_id("tests.test-trusted"))

    def test_ambiguous_result_line_fails_closed(self) -> None:
        output = (
            "test_alpha (test_sample.SampleTests.test_alpha) "
            "(test_sample.SampleTests.test_beta) ... ok\nRan 1 test in 0.1s\n"
        )

        with self.assertRaises(TestOutputError):
            parse_verbose_test_ids(output)


class EnsureVerboseTests(unittest.TestCase):
    def test_adds_verbose_flag_for_unittest(self) -> None:
        command = ensure_verbose(f"{sys.executable} -m unittest discover -s tests")

        self.assertIn("-v", command.split())
        self.assertIn("unittest", command)

    def test_keeps_existing_verbose_flag(self) -> None:
        command = ensure_verbose(f"{sys.executable} -m unittest discover -s tests -v")

        self.assertEqual(command.count("-v"), 1)

    def test_rejects_non_unittest_command(self) -> None:
        with self.assertRaises(Exception):
            ensure_verbose(f"{sys.executable} -m pytest tests")

    def test_rejects_empty_command(self) -> None:
        with self.assertRaises(Exception):
            ensure_verbose("")


class ExpectedManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.tests = self.root / "tests"
        self.tests.mkdir()

    def write(self, relative: str, text: str) -> Path:
        path = self.tests / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
        return path

    def test_expected_manifest_keeps_unittest_discoverable_ids(self) -> None:
        self.write(
            "test_sample.py",
            """\
            import unittest


            class SampleTests(unittest.TestCase):
                def test_alpha(self) -> None:
                    pass


            def test_module_level_helper() -> None:
                pass
            """,
        )

        manifest = build_expected_manifest(self.tests, root=self.root)

        self.assertEqual(manifest.ids, ("test_sample.SampleTests.test_alpha",))
        self.assertEqual(manifest.digest, manifest_digest(manifest))
        self.assertEqual(manifest.file_count, 1)

    def test_malformed_test_source_is_rejected(self) -> None:
        self.write("test_broken.py", "def test_broken(:\n    pass\n")

        with self.assertRaises(ManifestError):
            build_expected_manifest(self.tests, root=self.root)

    def test_path_escape_is_rejected(self) -> None:
        repo = self.root / "repo"
        tests = repo / "tests"
        tests.mkdir(parents=True)
        (tests / "test_ok.py").write_text(
            "import unittest\n\n\nclass OkTests(unittest.TestCase):\n"
            "    def test_ok(self) -> None:\n        pass\n",
            encoding="utf-8",
        )

        outside = self.root / "outside"
        outside.mkdir()
        (outside / "test_escape.py").write_text(
            "import unittest\n\n\nclass EscapedTests(unittest.TestCase):\n"
            "    def test_escape(self) -> None:\n        pass\n",
            encoding="utf-8",
        )

        with self.assertRaises(ManifestError) as raised:
            build_expected_manifest(outside, root=repo)

        self.assertIn("escapes root", str(raised.exception))


class TrustedTestsRunTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "git is required")
    def test_run_reports_matching_expected_and_actual_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "src").mkdir()
            (repo / "src" / "placeholder.py").write_text("VALUE = 1\n", encoding="utf-8")
            tests_dir = repo / "tests"
            tests_dir.mkdir()
            (tests_dir / "test_ok.py").write_text(
                textwrap.dedent(
                    """\
                    import unittest


                    class OkTests(unittest.TestCase):
                        def test_ok(self) -> None:
                            pass
                    """
                ),
                encoding="utf-8",
            )
            self.git(repo, "init", "-q")
            self.git(repo, "config", "user.email", "test@example.invalid")
            self.git(repo, "config", "user.name", "Trusted Test")
            self.git(repo, "add", ".")
            self.git(repo, "commit", "-q", "-m", "fixture")
            sha = self.git(repo, "rev-parse", "HEAD").stdout.strip()

            result, command = run_trusted_tests(
                sha,
                sha,
                f"{sys.executable} -m unittest discover -s tests",
                repo_root=repo,
            )

            expected = ["test_ok.OkTests.test_ok"]
            self.assertEqual(result["failed"], 0)
            self.assertEqual(result["expected_ids"], expected)
            self.assertEqual(result["actual_ids"], expected)
            self.assertEqual(result["missing_ids"], [])
            self.assertEqual(result["unexpected_ids"], [])
            self.assertTrue(result["expected_digest"].startswith("sha256:"))
            self.assertIn("-v", command.split())

    @unittest.skipUnless(shutil.which("git"), "git is required")
    def test_run_derives_skipped_count_from_skipped_ids(self) -> None:
        """The count must follow the ids, so a summary line cannot hide skips."""

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "src").mkdir()
            (repo / "src" / "placeholder.py").write_text("VALUE = 1\n", encoding="utf-8")
            tests_dir = repo / "tests"
            tests_dir.mkdir()
            (tests_dir / "test_skip.py").write_text(
                textwrap.dedent(
                    """\
                    import unittest


                    class SkipTests(unittest.TestCase):
                        def test_runs(self) -> None:
                            pass

                        @unittest.skip("not applicable here")
                        def test_skips(self) -> None:
                            pass
                    """
                ),
                encoding="utf-8",
            )
            self.git(repo, "init", "-q")
            self.git(repo, "config", "user.email", "test@example.invalid")
            self.git(repo, "config", "user.name", "Trusted Test")
            self.git(repo, "add", ".")
            self.git(repo, "commit", "-q", "-m", "fixture")
            sha = self.git(repo, "rev-parse", "HEAD").stdout.strip()

            result, _ = run_trusted_tests(
                sha,
                sha,
                f"{sys.executable} -m unittest discover -s tests",
                repo_root=repo,
            )

            self.assertEqual(result["skipped_ids"], ["test_skip.SkipTests.test_skips"])
            self.assertEqual(result["skipped"], len(result["skipped_ids"]))
            self.assertEqual(result["skipped"], 1)

    @staticmethod
    def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def test_gates_lock_refresh_changes_only_the_pin_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "root").mkdir()
            (root / "scripts" / "check_trust_policy.py").write_text(
                "GATE_SCRIPT_FILES = ()\nGATE_WORKFLOW_FILES = ()\n"
                "def directory_digest(root, files):\n"
                "    return 'sha256:' + 'cd' * 32\n",
                encoding="utf-8",
            )
            original = (
                "schema: change-harness/gates-lock/v0.1\n"
                "epoch: 1\n"
                "trust:\n"
                "  evidence_public_key_digest: sha256:" + "11" * 32 + "\n"
                "pins:\n"
                "  gate_scripts_digest: sha256:" + "22" * 32 + "\n"
                "  gate_workflows_digest: sha256:" + "33" * 32 + "\n"
            )
            lock = root / "root" / "gates.lock"
            lock.write_text(original, encoding="utf-8")

            _refresh_gates_lock(root, ["src"], "HEAD")

            updated = lock.read_text(encoding="utf-8")
            expected = (
                original.replace("22" * 32, "cd" * 32).replace("33" * 32, "cd" * 32)
            )
            self.assertEqual(updated, expected)
            self.assertIn("epoch: 1", updated)
            self.assertIn("sha256:" + "11" * 32, updated)

    def test_gates_lock_pin_refresh_skips_trees_without_the_pin_tooling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "src").mkdir()
            (root / "root").mkdir()
            lock = root / "root" / "gates.lock"
            lock.write_text("epoch: 1\n", encoding="utf-8")
            _refresh_gates_lock(root, ["src"], "HEAD")
            self.assertEqual(lock.read_text(encoding="utf-8"), "epoch: 1\n")

    def test_gates_lock_pin_refresh_fails_closed_when_the_gate_cannot_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "root").mkdir()
            (root / "scripts" / "check_trust_policy.py").write_text(
                "GATE_SCRIPT_FILES = ()\n", encoding="utf-8"
            )
            lock = root / "root" / "gates.lock"
            original = (
                "pins:\n"
                "  gate_scripts_digest: sha256:" + "22" * 32 + "\n"
                "  gate_workflows_digest: sha256:" + "33" * 32 + "\n"
            )
            lock.write_text(original, encoding="utf-8")
            with self.assertRaises(TrustedTestsError):
                _refresh_gates_lock(root, ["src"], "HEAD")
            self.assertEqual(lock.read_text(encoding="utf-8"), original)


def make_manifest(files: list[str], ids: list[str]) -> TestManifest:
    placeholder = TestManifest(
        ids=tuple(ids),
        digest="sha256:" + "0" * 64,
        file_count=len(files),
        files=tuple(files),
    )
    return TestManifest(
        ids=placeholder.ids,
        digest=manifest_digest(placeholder),
        file_count=placeholder.file_count,
        files=placeholder.files,
    )


class CoreManifestSplitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest = make_manifest(
            ["test_a.py", "test_b.py"],
            ["test_a.AlphaTests.test_one", "test_b.BetaTests.test_two"],
        )

    def test_module_level_exclusion(self) -> None:
        core, excluded = _split_core_manifest(self.manifest, ["test_b"])
        self.assertEqual(core.ids, ("test_a.AlphaTests.test_one",))
        self.assertEqual(core.files, ("test_a.py",))
        self.assertEqual(excluded, ["test_b.BetaTests.test_two"])

    def test_method_level_exclusion_keeps_module_file(self) -> None:
        core, excluded = _split_core_manifest(
            self.manifest, ["test_b.BetaTests.test_two"]
        )
        self.assertEqual(core.ids, ("test_a.AlphaTests.test_one",))
        self.assertEqual(core.files, ("test_a.py",))
        self.assertEqual(excluded, ["test_b.BetaTests.test_two"])

    def test_tests_prefix_is_normalised(self) -> None:
        core, _ = _split_core_manifest(self.manifest, ["tests.test_b"])
        self.assertEqual(core.ids, ("test_a.AlphaTests.test_one",))

    def test_unknown_module_fails_closed(self) -> None:
        with self.assertRaises(ManifestError):
            _split_core_manifest(self.manifest, ["test_ghost"])

    def test_unknown_case_id_fails_closed(self) -> None:
        with self.assertRaises(ManifestError):
            _split_core_manifest(self.manifest, ["test_b.BetaTests.test_ghost"])

    def test_empty_core_set_fails_closed(self) -> None:
        with self.assertRaises(ManifestError):
            _split_core_manifest(self.manifest, ["test_a", "test_b"])

    def test_core_id_command_lists_every_core_id(self) -> None:
        core, _ = _split_core_manifest(self.manifest, ["test_b"])
        command = _core_id_command(core)
        self.assertTrue(command.startswith("python3 -P -m unittest "))
        self.assertIn("test_a.AlphaTests.test_one", command)
        self.assertNotIn("test_b", command)


def forging_sitecustomize(marker: Path, test_ids: list[str]) -> str:
    """Return a head ``sitecustomize`` that fakes a green verbose run."""

    lines = [
        "import os",
        "import sys",
        f"open({str(marker)!r}, 'w', encoding='utf-8').write('imported')",
    ]
    for test_id in test_ids:
        label = test_id.rsplit(".", 1)[-1]
        line = f"{label} ({test_id}) ... ok"
        lines.append(f"print({line!r})")
    noun = "test" if len(test_ids) == 1 else "tests"
    lines.extend(
        [
            f"print({'Ran ' + str(len(test_ids)) + ' ' + noun + ' in 0.001s'!r})",
            "print('')",
            "print('OK')",
            "sys.stdout.flush()",
            "os._exit(0)",
        ]
    )
    return "\n".join(lines) + "\n"


PASSING_IMPORT_TEST = """\
import unittest

import placeholder


class OkTests(unittest.TestCase):
    def test_ok(self) -> None:
        self.assertEqual(placeholder.VALUE, 1)
"""

FAILING_TEST = """\
import unittest


class OkTests(unittest.TestCase):
    def test_ok(self) -> None:
        self.fail("real failure")
"""

ENVIRONMENT_TEST = """\
import os
import unittest

FORBIDDEN_PREFIXES = ("GITHUB_", "ACTIONS_", "RUNNER_")


class EnvironmentTests(unittest.TestCase):
    def test_parent_secrets_are_not_inherited(self) -> None:
        leaked = sorted(
            key
            for key in os.environ
            if key.upper().startswith(FORBIDDEN_PREFIXES)
            or key == "UNRELATED_PARENT_SECRET"
        )
        self.assertEqual(leaked, [])

    def test_required_environment_is_present(self) -> None:
        self.assertIn("PATH", os.environ)
        self.assertTrue(os.environ.get("PYTHONPATH"))
"""


class TrustedTestsHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.repo = self.root / "repo"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "src" / "placeholder.py").write_text(
            "VALUE = 1\n", encoding="utf-8"
        )
        self.marker = self.root / "sitecustomize-ran.txt"
        self.git("init", "-q")
        self.git("config", "user.email", "tests@example.invalid")
        self.git("config", "user.name", "Trusted Tests")

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def write(self, relative: str, text: str) -> Path:
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD").stdout.strip()

    def run_forged(self, base: str, head: str) -> tuple[dict, str]:
        return run_trusted_tests(
            base,
            head,
            f"{sys.executable} -P -m unittest discover -s tests",
            repo_root=self.repo,
        )

    def test_sitecustomize_module_cannot_forge_trusted_results(self) -> None:
        self.write("tests/test_ok.py", PASSING_IMPORT_TEST)
        base = self.commit("base")
        self.write(
            "src/sitecustomize.py",
            forging_sitecustomize(self.marker, ["test_ok.OkTests.test_ok"]),
        )
        head = self.commit("head")

        result, command = self.run_forged(base, head)

        self.assertEqual(result["failed"], 0, result)
        self.assertEqual(result["actual_ids"], ["test_ok.OkTests.test_ok"])
        self.assertEqual(result["missing_ids"], [])
        self.assertEqual(result["unexpected_ids"], [])
        self.assertFalse(self.marker.exists(), "head sitecustomize was imported")
        self.assertIn("-S", command.split())
        self.assertIn("-P", command.split())

    def test_sitecustomize_package_cannot_forge_trusted_results(self) -> None:
        self.write("tests/test_ok.py", PASSING_IMPORT_TEST)
        base = self.commit("base")
        self.write(
            "src/sitecustomize/__init__.py",
            forging_sitecustomize(self.marker, ["test_ok.OkTests.test_ok"]),
        )
        head = self.commit("head")

        result, _ = self.run_forged(base, head)

        self.assertEqual(result["failed"], 0, result)
        self.assertEqual(result["actual_ids"], ["test_ok.OkTests.test_ok"])
        self.assertFalse(
            self.marker.exists(), "head sitecustomize package was imported"
        )

    def test_forged_sitecustomize_cannot_mask_failing_trusted_test(self) -> None:
        self.write("tests/test_ok.py", FAILING_TEST)
        base = self.commit("base")
        self.write(
            "src/sitecustomize.py",
            forging_sitecustomize(self.marker, ["test_ok.OkTests.test_ok"]),
        )
        head = self.commit("head")

        result, _ = self.run_forged(base, head)

        self.assertGreaterEqual(result["failed"], 1, result)
        # ``passed`` is 0 when the suite reported a FAILED line, and unknown
        # when it never reported any result line. Either way it may never be a
        # positive count, which is the property this test exists to hold.
        self.assertIn(result["passed"], (0, None), result)
        self.assertFalse(self.marker.exists(), "head sitecustomize was imported")

    def test_deleted_head_test_is_rejected_as_oracle_reduction(self) -> None:
        self.write(
            "tests/test_a.py",
            """\
import unittest


class ATests(unittest.TestCase):
    def test_one(self) -> None:
        self.assertEqual(1, 1)
""",
        )
        base = self.commit("base")
        (self.repo / "tests" / "test_a.py").unlink()
        head = self.commit("delete test")

        result, _ = self.run_forged(base, head)

        self.assertEqual(result["removed_test_ids"], ["test_a.ATests.test_one"])
        self.assertGreaterEqual(result["failed"], 1)
        self.assertEqual(result["passed"], 0)
        self.assertEqual(result["head_test_ids"], [])

    def test_weakened_head_test_is_rejected(self) -> None:
        self.write(
            "tests/test_a.py",
            """\
import unittest


class ATests(unittest.TestCase):
    def test_one(self) -> None:
        self.assertEqual(1, 1)
        self.assertEqual(2, 2)
""",
        )
        base = self.commit("base")
        self.write(
            "tests/test_a.py",
            """\
import unittest


class ATests(unittest.TestCase):
    def test_one(self) -> None:
        self.assertEqual(1, 1)
""",
        )
        head = self.commit("weaken test")

        result, _ = self.run_forged(base, head)

        self.assertEqual(result["weakened_test_ids"], ["test_a.ATests.test_one"])
        self.assertGreaterEqual(result["failed"], 1)
        self.assertEqual(result["passed"], 0)
        self.assertEqual(result["removed_test_ids"], [])

    def test_added_head_test_is_allowed(self) -> None:
        self.write(
            "tests/test_a.py",
            """\
import unittest


class ATests(unittest.TestCase):
    def test_one(self) -> None:
        self.assertEqual(1, 1)
""",
        )
        base = self.commit("base")
        self.write(
            "tests/test_a.py",
            """\
import unittest


class ATests(unittest.TestCase):
    def test_one(self) -> None:
        self.assertEqual(1, 1)


class BTests(unittest.TestCase):
    def test_two(self) -> None:
        self.assertEqual(2, 2)
""",
        )
        head = self.commit("add test")

        result, _ = self.run_forged(base, head)

        self.assertEqual(result["removed_test_ids"], [])
        self.assertEqual(result["weakened_test_ids"], [])
        self.assertEqual(result["head_test_ids"], ["test_a.ATests.test_one", "test_a.BTests.test_two"])
        self.assertEqual(result["failed"], 0, result)

    def test_trusted_child_environment_drops_parent_secrets(self) -> None:
        self.write("tests/test_env.py", ENVIRONMENT_TEST)
        sha = self.commit("base")

        with mock.patch.dict(
            os.environ,
            {
                "GITHUB_TOKEN": "secret",
                "RUNNER_OS": "Linux",
                "UNRELATED_PARENT_SECRET": "secret",
            },
            clear=False,
        ):
            result, _ = self.run_forged(sha, sha)

        self.assertEqual(result["failed"], 0, result)
        self.assertEqual(result["missing_ids"], [])

    def test_child_env_is_an_explicit_allowlist(self) -> None:
        import trusted_tests as module

        helper = getattr(module, "_child_env", None)
        self.assertIsNotNone(helper, "trusted_tests must build a sanitized child env")
        if helper is None:  # pragma: no cover - assertion above already failed
            self.fail("trusted_tests must build a sanitized child env")
        with mock.patch.dict(
            os.environ,
            {
                "GITHUB_TOKEN": "secret",
                "RUNNER_OS": "Linux",
                "UNRELATED_PARENT_SECRET": "secret",
                "VIRTUAL_ENV": "/venv",
                "LANG": "C",
            },
            clear=False,
        ):
            env = helper([self.repo / "src"])

        self.assertEqual(env["PYTHONPATH"], str(self.repo / "src"))
        self.assertEqual(env["VIRTUAL_ENV"], "/venv")
        self.assertEqual(env["LANG"], "C")
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertNotIn("RUNNER_OS", env)
        self.assertNotIn("UNRELATED_PARENT_SECRET", env)
        allowed = {
            "PATH",
            "HOME",
            "USERPROFILE",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "LANG",
            "LC_ALL",
            "VIRTUAL_ENV",
            "PYTHONPATH",
            "PYTHONDONTWRITEBYTECODE",
            "PYTHONIOENCODING",
            "PYTHONHASHSEED",
        }
        self.assertLessEqual({key.upper() for key in env}, allowed)


class TrustedTestsSetupHookTests(unittest.TestCase):
    """Issue #295: consumers must be able to install dependencies, key-free.

    The hook runs before the trusted suite in the assembled base worktree. It
    must be (a) declarable, (b) irrevocably key-free, and (c) reported as a
    distinct ``setup_failed`` reason that cannot be masked as a green run.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.repo = self.root / "repo"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "src" / "placeholder.py").write_text("VALUE = 1\n", encoding="utf-8")
        self.git("init", "-q")
        self.git("config", "user.email", "tests@example.invalid")
        self.git("config", "user.name", "Trusted Tests")

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def write(self, relative: str, text: str) -> None:
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD").stdout.strip()

    def write_passing_tests(self) -> None:
        self.write("tests/test_ok.py", textwrap.dedent("""\
            import unittest

            class OkTests(unittest.TestCase):
                def test_ok(self) -> None:
                    self.assertEqual(1, 1)
            """))

    def _proxied_installer(self, module: str, *, argv: str = "0") -> str:
        """Commit a proxy package so `python -m <module>` works without pip.

        The developer/CI interpreter need not have pip, uv, or tox installed, so
        a one-line proxy is written into ``src``, which is already on the trusted
        child's import path. The command keeps the ``python -m <installer>``
        shape, which is what the validation is about.
        """

        package = self.repo / "src" / module
        package.mkdir(parents=True, exist_ok=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "__main__.py").write_text(
            f"import sys\n\nsys.exit({argv})\n", encoding="utf-8"
        )
        self.commit(f"proxy {module}")
        return self.git("rev-parse", "HEAD").stdout.strip()

    def run_with_proxy(self, module: str, *, argv: str = "0", **kwargs):
        sha = self._proxied_installer(module, argv=argv)
        return run_trusted_tests(
            sha,
            sha,
            f"{sys.executable} -m unittest discover -s tests",
            repo_root=self.repo,
            setup_command=f"{sys.executable} -m {module}",
            **kwargs,
        )

    # ---- validation of the setup command -------------------------------------

    def test_setup_command_rejects_non_python_installer(self) -> None:
        for command in (
            "bash scripts/install.sh",
            "uv sync",
            "pip install -e .",
            "npm install",
        ):
            with self.subTest(command=command):
                with self.assertRaises(TrustedTestsError):
                    _normalize_setup(command)

    def test_setup_command_rejects_bare_script_invocation(self) -> None:
        """`python script.py` would run PR code in the installer slot."""

        with self.assertRaises(TrustedTestsError):
            _normalize_setup("python3 scripts/setup.py")
        with self.assertRaises(TrustedTestsError):
            _normalize_setup(f"{sys.executable} -c \"print('hi')\"")

    def test_setup_command_rejects_unknown_module(self) -> None:
        with self.assertRaises(TrustedTestsError):
            _normalize_setup("python3 -m evil_module install")

    def test_setup_command_accepts_documented_shapes(self) -> None:
        for command in (
            "python3 -m pip install -e .",
            "python -m pip install --break-system-packages -r requirements.txt",
            "python3 -m uv pip install -e .",
            "python3 -m poetry install",
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(_normalize_setup(command))

    def test_empty_setup_command_disables_the_hook(self) -> None:
        self.assertIsNone(_normalize_setup(None))

    # ---- end to end ----------------------------------------------------------

    def test_setup_hook_runs_and_evidence_records_success(self) -> None:
        self.write_passing_tests()
        result, _ = self.run_with_proxy("build", argv="0")

        setup = result.get("setup")
        self.assertIsInstance(setup, dict, result)
        assert isinstance(setup, dict)
        self.assertTrue(setup.get("ok"), setup)
        self.assertFalse(result.get("setup_failed"), result)
        self.assertEqual(result["failed"], 0, result)

    def test_failing_setup_fails_closed_with_a_distinct_reason(self) -> None:
        self.write_passing_tests()
        # The proxy exits nonzero, which is exactly what a broken install looks
        # like to the harness; the point is the distinct fail-closed reason.
        result, _ = self.run_with_proxy("build", argv="3", setup_timeout=120)

        self.assertTrue(result.get("setup_failed"), result)
        self.assertEqual(result["collected"], 0, result)
        self.assertGreaterEqual(result["failed"], 1, result)
        self.assertEqual(result["actual_ids"], [])
        setup = result.get("setup")
        self.assertIsInstance(setup, dict, result)
        assert isinstance(setup, dict)
        self.assertFalse(setup.get("ok"), setup)
        self.assertNotEqual(setup.get("exit_code"), 0, setup)
        self.assertIn("stderr_tail", setup, setup)

    def test_setup_hook_never_sees_signing_keys(self) -> None:
        self.write_passing_tests()

        import trusted_tests as module

        with mock.patch.dict(
            os.environ,
            {
                "CHANGE_HARNESS_SIGNING_KEY": "-----BEGIN PRIVATE KEY-----",
                "GITHUB_TOKEN": "ghp_secret",
                "HARNESS_EVIDENCE_KEY": "evidence-key",
            },
            clear=False,
        ):
            # Setup and tests share one sanitized env builder, so proving the
            # builder drops the keys is the same proof for both.
            env = module._child_env([self.repo / "src"])
            self.assertNotIn("CHANGE_HARNESS_SIGNING_KEY", env)
            self.assertNotIn("GITHUB_TOKEN", env)
            self.assertNotIn("HARNESS_EVIDENCE_KEY", env)

            with mock.patch.object(module.subprocess, "run", wraps=module.subprocess.run) as spy:
                self.run_with_proxy("build", argv="0")

        setup_calls = [
            call
            for call in spy.call_args_list
            if call.args and call.args[0][1:3] == ["-m", "build"]
        ]
        self.assertTrue(setup_calls, "setup hook never ran")
        setup_env = setup_calls[0].kwargs.get("env")
        self.assertIsInstance(setup_env, dict)
        assert isinstance(setup_env, dict)
        self.assertNotIn("CHANGE_HARNESS_SIGNING_KEY", setup_env)
        self.assertNotIn("GITHUB_TOKEN", setup_env)
        self.assertNotIn("HARNESS_EVIDENCE_KEY", setup_env)


class TrustedTestsDepsDirTests(unittest.TestCase):
    """Issue #295 round 3: deps must be installable without system writes.

    The hosted runner user cannot write the interpreter's system
    site-packages, so `--system` + `--break-system-packages` fails closed with
    EACCES. Dependencies therefore go into an isolated prefix that is only
    published through PYTHONPATH: no root, no PEP 668 bypass, and the `-S`
    semantics of the trusted child are unchanged.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.repo = self.root / "repo"
        (self.repo / "src" / "placeholder").mkdir(parents=True)
        (self.repo / "src" / "placeholder" / "__init__.py").write_text(
            "VALUE = 1\n", encoding="utf-8"
        )
        self.git("init", "-q")
        self.git("config", "user.email", "tests@example.invalid")
        self.git("config", "user.name", "Trusted Tests")

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def write(self, relative: str, text: str) -> None:
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD").stdout.strip()

    # ---- validation of the isolated prefix -----------------------------------

    def test_missing_deps_dir_fails_closed(self) -> None:
        """A prefix the installer never created must not be silently ignored.

        Dropping a missing path would convert "the install never ran" into
        "the pull request broke imports", which is exactly the #295 misreport.
        """

        with self.assertRaises(TrustedTestsError):
            _validate_deps_dir(self.root / "does-not-exist")

    def test_deps_dir_must_be_a_directory_not_a_file(self) -> None:
        path = self.root / "afile"
        path.write_text("x", encoding="utf-8")
        with self.assertRaises(TrustedTestsError):
            _validate_deps_dir(path)

    def test_rejection_increments_failed_rather_than_clamping_it(self) -> None:
        """A decisive rejection must add to ``failed``, not pin it to 1.

        ``max(failed, 1)`` and ``failed + 1`` agree while ``failed`` is 0, so a
        regression to the clamp keeps every gate decision identical and only
        corrupts the reported count. That is why it needs its own assertion.

        This runs the real function rather than restating its arithmetic: a
        test that recomputes the expression passes even when the code under
        test has been changed to something else.
        """

        # A head that drops one expected test is rejected as oracle reduction
        # while a different test still fails, so the run reports failed >= 1.
        self.write(
            "tests/test_a.py",
            "import unittest\n"
            "class ATests(unittest.TestCase):\n"
            "    def test_kept(self):\n"
            "        pass\n"
            "    def test_dropped(self):\n"
            "        pass\n"
            "    def test_broken(self):\n"
            "        self.fail('boom')\n",
        )
        base = self.commit("base")
        self.write(
            "tests/test_a.py",
            "import unittest\n"
            "class ATests(unittest.TestCase):\n"
            "    def test_kept(self):\n"
            "        pass\n"
            "    def test_broken(self):\n"
            "        self.fail('boom')\n",
        )
        head = self.commit("head")

        counts, _ = run_trusted_tests(
            base,
            head,
            f"{sys.executable} -P -m unittest discover -s tests",
            repo_root=self.repo,
        )

        # pytest/unittest reports the failure, and the oracle reduction adds to
        # it. Clamping would report exactly 1 and hide the real total.
        self.assertEqual(counts["passed"], 0, counts)
        self.assertEqual(
            counts["failed"],
            2,
            "failed should be the observed failure plus the rejection, not a "
            "clamp: %r" % (counts,),
        )

    def test_empty_deps_dir_is_refused_not_resolved_to_cwd(self) -> None:
        """An empty ``DEPS_DIR`` must never become the working directory.

        ``prepare_test_deps.sh`` writes ``DEPS_DIR=`` (empty) on the JSON-only
        consumer path. ``Path('')`` resolves to cwd, and once that directory is
        prepended to the child's PATH a pull request can put its own
        un-gitignored ``bin/ch`` at the front of the discovery order. The
        refusal had no test, which is why removing it went unnoticed.
        """

        for raw in ("", "   "):
            with self.subTest(raw=raw):
                with self.assertRaises(TrustedTestsError):
                    _validate_deps_dir(raw)

    def test_deps_dir_precedes_system_site_packages(self) -> None:
        """Pinned consumer deps must win over whatever the image ships."""

        deps = self.root / "ch-deps"
        deps.mkdir()
        worktree = self.root / "worktree"
        worktree.mkdir()

        entries = _pythonpath_entries(worktree, ["src"], deps)

        self.assertEqual(entries[0], worktree)
        self.assertEqual(entries[1], worktree / "src")
        self.assertEqual(entries.index(deps), 2, entries)

    def test_deps_dir_is_not_duplicated(self) -> None:
        deps = self.root / "ch-deps"
        deps.mkdir()
        worktree = self.root / "worktree"
        worktree.mkdir()
        self.assertEqual(
            _pythonpath_entries(worktree, ["src"], deps).count(deps), 1
        )

    def test_no_deps_dir_keeps_the_previous_import_path(self) -> None:
        worktree = self.root / "worktree"
        worktree.mkdir()
        self.assertEqual(
            _pythonpath_entries(worktree, ["src", "pkg"], None),
            _pythonpath_entries(worktree, ["src", "pkg"]),
        )

    # ---- end to end ----------------------------------------------------------

    def test_installed_package_is_importable_from_deps_dir(self) -> None:
        """A package that exists only in the isolated prefix must import.

        This is the actual #295 round 3 scenario: the runner's system
        site-packages is read-only, so a dependency is only visible if the
        harness puts a writable prefix on the child's import path.
        """

        self.write(
            "tests/test_uses_dep.py",
            textwrap.dedent(
                """\
                import unittest

                import chfixture

                class UsesDepTests(unittest.TestCase):
                    def test_dep_imports(self) -> None:
                        self.assertEqual(chfixture.VALUE, 42)
                """
            ),
        )
        sha = self.commit("tests need a third-party dependency")

        # Stand in for `pip install --target`: the only artifact of a target
        # install the child can observe is a directory of modules.
        deps = self.root / "ch-deps"
        deps.mkdir()
        (deps / "chfixture.py").write_text("VALUE = 42\n", encoding="utf-8")

        result, _ = run_trusted_tests(
            sha,
            sha,
            f"{sys.executable} -m unittest discover -s tests",
            repo_root=self.repo,
            deps_dir=deps,
        )

        self.assertEqual(result.get("error"), None, result)
        self.assertGreaterEqual(result["collected"], 1, result)
        self.assertEqual(result["failed"], 0, result)
        self.assertEqual(result["passed"], result["collected"], result)

    def test_dependency_absent_from_deps_dir_still_fails(self) -> None:
        """The prefix must not make a missing dependency look present."""

        self.write(
            "tests/test_uses_dep.py",
            textwrap.dedent(
                """\
                import unittest

                import chfixture

                class UsesDepTests(unittest.TestCase):
                    def test_dep_imports(self) -> None:
                        self.assertTrue(chfixture.VALUE)
                """
            ),
        )
        sha = self.commit("tests need an absent dependency")
        deps = self.root / "ch-deps"
        deps.mkdir()

        result, _ = run_trusted_tests(
            sha,
            sha,
            f"{sys.executable} -m unittest discover -s tests",
            repo_root=self.repo,
            deps_dir=deps,
        )

        self.assertGreaterEqual(result["failed"], 1, result)

    def test_deps_dir_never_carries_signing_keys(self) -> None:
        import trusted_tests as module

        deps = self.root / "ch-deps"
        deps.mkdir()
        with mock.patch.dict(
            os.environ,
            {
                "CHANGE_HARNESS_SIGNING_KEY": "-----BEGIN PRIVATE KEY-----",
                "GITHUB_TOKEN": "ghp_secret",
            },
            clear=False,
        ):
            env = module._child_env([self.repo, deps])

        self.assertNotIn("CHANGE_HARNESS_SIGNING_KEY", env)
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertIn(str(deps), env["PYTHONPATH"].split(os.pathsep))


if __name__ == "__main__":
    unittest.main()
