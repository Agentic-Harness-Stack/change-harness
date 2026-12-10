from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import REPO_ROOT, TESTS_ROOT
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import REPO_ROOT, TESTS_ROOT

from change_harness.evidence.test_manifest import (
    ManifestError,
    TestManifest,
    build_manifest,
    manifest_digest,
    missing_expected,
    unexpected_ids,
)


class ManifestFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.tests = self.root / "tests"
        self.tests.mkdir()

    def write(self, relative: str, text: str) -> Path:
        path = self.tests / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def build(self) -> TestManifest:
        return build_manifest(self.tests, root=self.root)

    def test_collects_testcase_classes_and_module_functions(self) -> None:
        self.write(
            "test_sample.py",
            """
import unittest


class SampleTests(unittest.TestCase):
    def test_alpha(self) -> None:
        pass

    def helper(self) -> None:
        pass


class NotATest:
    def test_ignored(self) -> None:
        pass


def test_beta() -> None:
    pass


def test_gamma(value: int) -> None:
    pass
""",
        )

        manifest = self.build()

        self.assertEqual(
            manifest.ids,
            (
                "test_sample.SampleTests.test_alpha",
                "test_sample.test_beta",
                "test_sample.test_gamma",
            ),
        )
        self.assertEqual(manifest.file_count, 1)
        self.assertEqual(manifest.files, ("test_sample.py",))
        self.assertEqual(manifest.id_count, 3)
        self.assertEqual(manifest.digest, manifest_digest(manifest))
        self.assertRegex(manifest.digest, r"^sha256:[0-9a-f]{64}$")

    def test_source_is_never_imported_or_executed(self) -> None:
        marker = self.root / "executed.txt"
        self.write(
            "test_side_effect.py",
            f"""
from pathlib import Path

Path({str(marker)!r}).write_text("ran", encoding="utf-8")


def test_present() -> None:
    pass
""",
        )

        manifest = self.build()

        self.assertIn("test_side_effect.test_present", manifest.ids)
        self.assertFalse(marker.exists())

    def test_digest_is_deterministic_and_canonical(self) -> None:
        self.write("test_one.py", "def test_a() -> None:\n    pass\n")
        self.write("test_two.py", "def test_b() -> None:\n    pass\n")

        first = self.build()
        second = self.build()

        self.assertEqual(first, second)
        self.assertEqual(first.digest, manifest_digest(first))
        self.assertNotEqual(first.digest, "sha256:" + "0" * 64)

        self.write("test_three.py", "def test_c() -> None:\n    pass\n")
        self.assertNotEqual(first.digest, self.build().digest)

    def test_missing_and_unexpected_helpers(self) -> None:
        self.write(
            "test_sample.py",
            "def test_alpha() -> None:\n    pass\n\n\ndef test_beta() -> None:\n    pass\n",
        )
        manifest = self.build()

        actual = ["test_sample.test_alpha", "test_sample.test_extra"]

        self.assertEqual(missing_expected(actual, manifest), ("test_sample.test_beta",))
        self.assertEqual(unexpected_ids(actual, manifest), ("test_sample.test_extra",))
        self.assertEqual(
            missing_expected(["test_sample.test_alpha", "test_sample.test_beta"], manifest),
            (),
        )
        self.assertEqual(unexpected_ids([], manifest), ())

    def test_duplicate_ids_are_rejected(self) -> None:
        self.write(
            "test_dupe.py",
            "def test_same() -> None:\n    pass\n\n\ndef test_same() -> None:\n    pass\n",
        )

        with self.assertRaises(ManifestError) as raised:
            self.build()

        self.assertIn("duplicate", str(raised.exception))
        self.assertEqual(raised.exception.duplicates, ("test_dupe.test_same",))

    def test_syntax_error_is_rejected(self) -> None:
        self.write("test_broken.py", "def test_broken(:\n    pass\n")

        with self.assertRaises(ManifestError) as raised:
            self.build()

        self.assertIn("malformed", str(raised.exception))
        self.assertEqual(raised.exception.malformed, ("test_broken.py",))

    def test_empty_manifest_is_rejected(self) -> None:
        self.write("test_blank.py", "VALUE = 1\n")

        with self.assertRaises(ManifestError) as raised:
            self.build()

        self.assertIn("empty", str(raised.exception))

        empty_dir = self.root / "empty_tests"
        empty_dir.mkdir()
        with self.assertRaises(ManifestError):
            build_manifest(empty_dir, root=self.root)

    def test_path_escape_is_rejected(self) -> None:
        repo = self.root / "repo"
        tests = repo / "tests"
        tests.mkdir(parents=True)
        (tests / "test_ok.py").write_text("def test_ok() -> None:\n    pass\n", encoding="utf-8")

        outside = self.root / "outside"
        outside.mkdir()
        (outside / "test_escape.py").write_text(
            "def test_escape() -> None:\n    pass\n", encoding="utf-8"
        )

        with self.assertRaises(ManifestError) as raised:
            build_manifest(outside, root=repo)

        self.assertIn("escapes root", str(raised.exception))

    def test_inherited_contract_tests_are_collected_per_subclass(self) -> None:
        self.write(
            "test_contract.py",
            """
import unittest


class _Contract:
    def test_shared(self) -> None:
        pass

    def test_other(self) -> None:
        pass


class MemoryContractTests(_Contract, unittest.TestCase):
    pass


class SqliteContractTests(_Contract, unittest.TestCase):
    pass
""",
        )

        manifest = self.build()

        self.assertEqual(
            manifest.ids,
            (
                "test_contract.MemoryContractTests.test_other",
                "test_contract.MemoryContractTests.test_shared",
                "test_contract.SqliteContractTests.test_other",
                "test_contract.SqliteContractTests.test_shared",
            ),
        )

    def test_subclass_override_replaces_inherited_method(self) -> None:
        self.write(
            "test_override.py",
            """
import unittest


class _Contract:
    def test_shared(self) -> None:
        pass


class ConcreteContractTests(_Contract, unittest.TestCase):
    def test_shared(self) -> None:
        pass
""",
        )

        manifest = self.build()

        self.assertEqual(
            manifest.ids,
            ("test_override.ConcreteContractTests.test_shared",),
        )


class CurrentTestsManifestTests(unittest.TestCase):
    def test_collects_current_tests_deterministically(self) -> None:
        manifest = build_manifest(TESTS_ROOT, root=REPO_ROOT)

        self.assertIn(
            "unit.admission.test_verification.VerificationProfileTests.test_load_and_plan",
            manifest.ids,
        )
        self.assertIn("contract/test_test_manifest.py", manifest.files)
        self.assertEqual(manifest.ids, tuple(sorted(manifest.ids)))
        self.assertEqual(len(set(manifest.ids)), len(manifest.ids))
        self.assertEqual(manifest.file_count, len(manifest.files))
        self.assertGreaterEqual(manifest.file_count, 20)
        self.assertEqual(manifest.digest, manifest_digest(manifest))

        self.assertEqual(manifest, build_manifest(TESTS_ROOT, root=REPO_ROOT))


if __name__ == "__main__":
    unittest.main()
