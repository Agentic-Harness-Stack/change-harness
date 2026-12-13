"""Contract tests for the non-publishing release artifact freeze tool.

The tool is exercised in-process for its checksum and manifest logic and
through its real CLI for one refusal path. It must list missing or blocked
artifacts instead of reporting a complete freeze, and its source must not carry
a publishing command that would make the workflow more than an evidence step.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
TOOL = REPO / "tools" / "artifact_freeze.py"
MANIFEST = "freeze-manifest.json"
SUMS = "SHA256SUMS"
MANIFEST_SUM = "freeze-manifest.json.sha256"
COMMIT = "a" * 40
GENERATED_AT = "2026-01-01T00:00:00Z"


def load_tool():
    spec = importlib.util.spec_from_file_location(
        "artifact_freeze_under_test", TOOL
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


freeze = load_tool()


def write(path: Path, data: bytes = b"artifact\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def artifact_paths(version: str = "1.0") -> list[str]:
    packages = (
        "change_harness",
        "change_harness_control_plane",
        "change_harness_signer",
        "change_harness_publisher",
        "change_harness_merger",
    )
    paths = []
    for package in packages:
        paths.append(f"dist/{package}-{version}-py3-none-any.whl")
        paths.append(f"dist/{package}-{version}.tar.gz")
    return paths + [
        f"native/change-harness-{version}-windows-x64.zip",
        f"native/change-harness-{version}-windows-x64.zip.sha256",
        f"native/change-harness_{version}_amd64.deb",
        f"native/change-harness-{version}-1.x86_64.rpm",
        "control-plane-image.tar",
        f"chart/change-harness-control-plane-{version}.tgz",
        "chart/values.freeze.yaml",
        "sbom/image.sbom.cdx.json",
        "sbom/native.sbom.cdx.json",
    ]


def finalize(output: Path, **overrides):
    values = {
        "release": "v0.2",
        "version": "1.0",
        "commit": COMMIT,
        "commit_verified": True,
        "generated_at": GENERATED_AT,
        "tools": {},
    }
    values.update(overrides)
    return freeze.finalize(output, **values)


class ChecksumTests(unittest.TestCase):
    def test_sha256_matches_hashlib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write(Path(tmp) / "payload.bin", b"abc")
            self.assertEqual(
                freeze.sha256_file(path),
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            )

    def test_sha256sums_are_sorted_relative_and_parseable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            first = write(output / "z.txt", b"z")
            second = write(output / "a" / "b.txt", b"b")
            target = freeze.write_sha256sums(output, [first, second])
            lines = target.read_text(encoding="utf-8").splitlines()
            self.assertEqual(
                [line.split("  ", 1)[1] for line in lines],
                ["a/b.txt", "z.txt"],
            )
            parsed = freeze.parse_sha256sums(target)
            self.assertEqual(
                parsed,
                [
                    (freeze.sha256_file(second), "a/b.txt"),
                    (freeze.sha256_file(first), "z.txt"),
                ],
            )

    def test_sha256sums_keeps_spaces_in_the_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            spaced = write(output / "artifact with space.bin", b"x")
            target = freeze.write_sha256sums(output, [spaced])
            self.assertIn("  artifact with space.bin", target.read_text(encoding="utf-8"))
            self.assertEqual(
                freeze.parse_sha256sums(target),
                [(freeze.sha256_file(spaced), "artifact with space.bin")],
            )

    def test_parse_rejects_parent_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / SUMS
            target.write_text(
                "0" * 64 + "  ../escape.bin\n", encoding="utf-8"
            )
            with self.assertRaises(freeze.FreezeError):
                freeze.parse_sha256sums(target)


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.output = Path(self._temporary.name) / "freeze"

    def test_missing_artifacts_are_explicit_and_not_complete(self) -> None:
        write(self.output / "dist/change_harness-1.0-py3-none-any.whl")
        manifest = finalize(self.output)
        summary = manifest["summary"]
        self.assertFalse(summary["complete"])
        self.assertIn("native:windows-zip", summary["missing"])
        self.assertIn("image:tar", summary["missing"])
        self.assertIn("helm:chart", summary["missing"])
        self.assertTrue((self.output / SUMS).is_file())
        self.assertTrue((self.output / MANIFEST).is_file())
        self.assertTrue((self.output / MANIFEST_SUM).is_file())
        for entry in manifest["artifacts"]:
            if entry["status"] in {"missing", "blocked"}:
                self.assertTrue(entry["reason"], entry)
        self.assertEqual(
            manifest["publishing"],
            {
                "authorized": False,
                "tag_created": False,
                "registry_pushed": False,
                "pypi_published": False,
                "github_release_created": False,
            },
        )

    def test_complete_manifest_when_every_expected_artifact_is_present(self) -> None:
        for relative in artifact_paths():
            write(self.output / relative)
        manifest = finalize(self.output)
        self.assertTrue(manifest["summary"]["complete"], manifest["summary"])
        self.assertEqual(manifest["summary"]["present"], 19)
        self.assertEqual(manifest["summary"]["files"], 19)
        self.assertEqual(manifest["summary"]["ambiguous"], [])
        self.assertEqual(freeze.verify_freeze(
            self.output, release="v0.2", commit=COMMIT, require_complete=True
        ), [])

    def test_syft_absence_is_blocked_not_success(self) -> None:
        for relative in artifact_paths():
            if not relative.startswith("sbom/"):
                write(self.output / relative)
        manifest = finalize(self.output, syft=None)
        self.assertFalse(manifest["summary"]["complete"])
        self.assertIn("sbom:image", manifest["summary"]["blocked"])
        self.assertIn("sbom:native", manifest["summary"]["blocked"])
        reasons = {
            entry["id"]: entry["reason"]
            for entry in manifest["artifacts"]
            if entry["id"].startswith("sbom:")
        }
        self.assertIn("syft", reasons["sbom:image"])
        self.assertIn("syft", reasons["sbom:native"])

    def test_disabled_scope_entries_are_skipped(self) -> None:
        for relative in artifact_paths():
            if relative.startswith("dist/"):
                write(self.output / relative)
        manifest = finalize(
            self.output,
            scope={
                "python": True,
                "native": False,
                "image": False,
                "helm": False,
                "sbom": False,
            },
        )
        summary = manifest["summary"]
        self.assertTrue(summary["complete"], summary)
        self.assertIn("native:windows-zip", summary["skipped"])
        self.assertIn("image:tar", summary["skipped"])
        self.assertIn("helm:chart", summary["skipped"])
        self.assertIn("sbom:image", summary["skipped"])

    def test_tampering_is_detected(self) -> None:
        for relative in artifact_paths():
            write(self.output / relative)
        finalize(self.output)
        write(self.output / "dist/change_harness-1.0-py3-none-any.whl", b"changed")
        errors = freeze.verify_freeze(self.output)
        self.assertTrue(any("checksum mismatch" in error for error in errors), errors)

    def test_verify_requires_completeness_only_when_asked(self) -> None:
        write(self.output / "dist/change_harness-1.0-py3-none-any.whl")
        finalize(self.output)
        self.assertEqual(freeze.verify_freeze(self.output), [])
        self.assertIn(
            "freeze is not complete",
            freeze.verify_freeze(self.output, require_complete=True),
        )

    def test_non_required_entries_do_not_block_completeness(self) -> None:
        for relative in artifact_paths():
            write(self.output / relative)
        manifest = finalize(
            self.output,
            scope={
                "python": True,
                "native": True,
                "image": True,
                "helm": True,
                "sbom": False,
            },
        )
        self.assertTrue(manifest["summary"]["complete"])
        self.assertIn("sbom:image", manifest["summary"]["skipped"])

    def test_manifest_is_json_and_names_the_source(self) -> None:
        write(self.output / "dist/change_harness-1.0-py3-none-any.whl")
        finalize(self.output)
        manifest = json.loads((self.output / MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], freeze.SCHEMA)
        self.assertEqual(manifest["release"], "v0.2")
        self.assertEqual(manifest["source"]["commit"], COMMIT)
        self.assertTrue(manifest["source"]["commit_verified"])
        self.assertFalse(manifest["source"]["dirty"])


class WorktreeCleanlinessTests(unittest.TestCase):
    """A freeze must not claim a clean source when cleanliness is unproven."""

    def test_missing_git_is_reported_dirty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(freeze.shutil, "which", return_value=None):
                self.assertTrue(freeze.worktree_dirty(Path(tmp)))

    def test_unusable_git_result_is_reported_dirty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(freeze, "_git", return_value=None):
                self.assertTrue(freeze.worktree_dirty(Path(tmp)))

    def test_nonzero_git_status_is_reported_dirty(self) -> None:
        failed = subprocess.CompletedProcess(
            args=["git", "status"], returncode=128, stdout="", stderr="fatal"
        )
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(freeze, "_git", return_value=failed):
                self.assertTrue(freeze.worktree_dirty(Path(tmp)))

    def test_require_clean_refuses_an_unverifiable_checkout(self) -> None:
        failed = subprocess.CompletedProcess(
            args=["git", "status"], returncode=128, stdout="", stderr="fatal"
        )
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(freeze, "_git", return_value=failed):
                with self.assertRaises(freeze.FreezeError):
                    freeze.require_clean(Path(tmp), allow_dirty=False)
                self.assertTrue(freeze.require_clean(Path(tmp), allow_dirty=True))

    def test_clean_git_status_still_reports_clean(self) -> None:
        clean = subprocess.CompletedProcess(
            args=["git", "status"], returncode=0, stdout="", stderr=""
        )
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(freeze, "_git", return_value=clean):
                self.assertFalse(freeze.worktree_dirty(Path(tmp)))


class RefusalTests(unittest.TestCase):
    def test_commit_mismatch_is_rejected(self) -> None:
        with self.assertRaises(freeze.FreezeError):
            freeze.resolve_commit(REPO, "0" * 40)

    def test_build_refuses_a_non_empty_output_without_force(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "freeze"
            write(output / "stale.bin")
            completed = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    "build",
                    "--root",
                    str(REPO),
                    "--output",
                    str(output),
                    "--skip-python",
                    "--skip-native",
                    "--skip-image",
                    "--skip-helm",
                    "--skip-sbom",
                    "--allow-dirty",
                ],
                cwd=REPO,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 2, completed.stderr)
            self.assertIn("not empty", completed.stderr)


class SourceHasNoPublishingCommandTests(unittest.TestCase):
    def test_tool_has_no_push_tag_release_or_upload_command(self) -> None:
        text = TOOL.read_text(encoding="utf-8")
        for forbidden in (
            "git tag ",
            "git push",
            "docker push",
            "docker login",
            "docker buildx build --push",
            "helm push",
            "oras push",
            "twine upload",
            "pypa/gh-action-pypi-publish",
            "gh release",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, text)

    def test_tool_does_not_write_to_git(self) -> None:
        text = TOOL.read_text(encoding="utf-8")
        self.assertNotIn("git commit", text)
        self.assertNotIn("git checkout", text)


if __name__ == "__main__":
    unittest.main()
