"""Static and tool-level guards for the native distribution.

These tests do not build the Windows/Linux artifacts; the workflows do that on
their own runners. They pin the contract a native build would otherwise break
silently: one-folder output, frozen data collection, the FHS package layout, a
no-Python dependency, and the hardened unit. The build tool itself is exercised
through its real CLI for the ZIP path, because that is host-independent.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
NATIVE = REPO / "deploy" / "native"
SPEC = NATIVE / "change-harness.spec"
ENTRY = NATIVE / "ch_entry.py"
BUILD_TOOL = REPO / "tools" / "build_native.py"
NFPM = NATIVE / "nfpm.yaml"
UNIT = NATIVE / "change-harness.service"
README = NATIVE / "README.md"
INSTALL_DOC = REPO / "docs" / "operations" / "start" / "install.md"
DEPLOY_INDEX = REPO / "deploy" / "README.md"
LAYOUT = REPO / "docs" / "design" / "architecture" / "repository-layout.md"
NATIVE_WORKFLOW = REPO / ".github" / "workflows" / "native-build.yml"
RELEASE_WORKFLOW = REPO / ".github" / "workflows" / "release.yml"
GATE = REPO / "scripts" / "check_trust_policy.py"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def version() -> str:
    document = tomllib.loads(read(REPO / "pyproject.toml"))
    return document["project"]["version"]


class PyInstallerSpecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(SPEC)

    def test_is_one_folder_with_a_console_entry(self) -> None:
        self.assertIn("COLLECT(", self.text)
        self.assertIn("exclude_binaries=True", self.text)
        self.assertIn("console=True", self.text)
        self.assertNotIn("onefile", self.text.lower())
        self.assertIn("ch_entry.py", self.text)

    def test_collects_the_service_through_lazy_imports(self) -> None:
        self.assertIn('collect_submodules("control_plane")', self.text)
        self.assertIn('collect_submodules("uvicorn")', self.text)

    def test_collects_every_reference_data_directory(self) -> None:
        self.assertIn(
            'DATA_DIRECTORIES = ("policies", "profiles", "spec", "scripts", "root")',
            self.text,
        )
        self.assertIn('collect_data_files("change_harness")', self.text)

    def test_excludes_tests_and_developer_tools(self) -> None:
        for name in ("tests", "pytest", "ruff", "mypy"):
            self.assertIn(f'"{name}"', self.text)
        self.assertNotIn("private", self.text.lower())
        self.assertNotIn(".pem", self.text)

    def test_entry_module_exists_and_calls_the_cli(self) -> None:
        entry = read(ENTRY)
        self.assertIn("from change_harness.cli import main", entry)
        self.assertIn("freeze_support()", entry)
        self.assertIn("raise SystemExit(main())", entry)


class BuildToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(BUILD_TOOL)

    def test_version_comes_from_pyproject(self) -> None:
        self.assertIn("tomllib", self.text)
        self.assertIn('root / "pyproject.toml"', self.text)
        self.assertNotIn('VERSION = "', self.text)

    def test_artifact_names_embed_the_repository_version(self) -> None:
        expected = version()
        self.assertIn('f"{NAME}-{version}-windows-x64"', self.text)
        self.assertIn('f"{NAME}_{version}_amd64.deb"', self.text)
        self.assertIn('f"{NAME}-{version}-1.x86_64.rpm"', self.text)
        self.assertTrue(expected)
        self.assertNotIn("--onefile", self.text)

    def test_windows_zip_is_staged_and_checksummed(self) -> None:
        self.assertIn("ZipFile", self.text)
        self.assertIn("README.txt", self.text)
        self.assertIn("LICENSES", self.text)
        self.assertIn("SHA256SUMS", self.text)

    def test_linux_packages_use_nfpm_and_no_python_dependency(self) -> None:
        self.assertIn('"nfpm"', self.text)
        self.assertIn("linux-packages", self.text)
        self.assertIn("/lib/systemd/system/change-harness.service", read(NFPM))

    def test_windows_zip_cli_produces_the_documented_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = root / "payload" / "change-harness"
            (payload / "_internal").mkdir(parents=True)
            (payload / "_internal" / "runtime.txt").write_text("runtime\n")
            binary = "ch.exe" if os.name == "nt" else "ch"
            (payload / binary).write_text("binary\n")
            output = root / "out"
            completed = subprocess.run(
                [
                    sys.executable,
                    str(BUILD_TOOL),
                    "--dist",
                    str(payload.parent),
                    "--out",
                    str(output),
                    "windows-zip",
                ],
                cwd=REPO,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            archive = output / f"change-harness-{version()}-windows-x64.zip"
            self.assertTrue(archive.is_file())
            with zipfile.ZipFile(archive) as bundle:
                names = set(bundle.namelist())
            binary = "ch.exe" if os.name == "nt" else "ch"
            self.assertIn(
                f"change-harness-{version()}-windows-x64/{binary}", names
            )
            self.assertIn(
                f"change-harness-{version()}-windows-x64/_internal/runtime.txt",
                names,
            )
            self.assertIn(
                f"change-harness-{version()}-windows-x64/README.txt", names
            )
            self.assertIn(
                f"change-harness-{version()}-windows-x64/LICENSES/LICENSE", names
            )
            sums = output / f"{archive.name}.sha256"
            self.assertTrue(sums.is_file())
            self.assertIn(archive.name, sums.read_text())


class LinuxPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(NFPM)

    def test_fhs_layout_and_no_python_dependency(self) -> None:
        for needle in (
            "dst: /usr/lib/change-harness",
            "dst: /usr/bin/ch",
            "type: symlink",
            "dst: /etc/change-harness",
            "dst: /var/lib/change-harness",
            "/lib/systemd/system/change-harness.service",
        ):
            self.assertIn(needle, self.text)
        # No Python is declared as a package dependency; the description may
        # still explain that the bundle carries its own runtime.
        self.assertNotIn("depends:", self.text)

    def test_version_is_a_build_time_substitution(self) -> None:
        self.assertIn("version: ${CH_VERSION}", self.text)
        self.assertNotIn(version(), self.text)

    def test_maintainer_scripts_are_present_and_safe(self) -> None:
        for name in ("postinstall.sh", "preremove.sh", "postremove.sh"):
            self.assertTrue((NATIVE / "scripts" / name).is_file(), name)
        post = read(NATIVE / "scripts" / "postinstall.sh")
        self.assertIn("useradd", post)
        self.assertIn("change-harness", post)
        self.assertIn("systemctl daemon-reload", post)


class SystemdUnitTests(unittest.TestCase):
    def test_unit_matches_the_hardened_control_plane_unit(self) -> None:
        text = read(UNIT)
        for needle in (
            "User=change-harness",
            "Group=change-harness",
            "ExecStart=/usr/lib/change-harness/ch server --host 127.0.0.1 --port 8765",
            "StateDirectory=change-harness",
            "Environment=CHANGE_HARNESS_STATE=/var/lib/change-harness",
            "NoNewPrivileges=true",
            "PrivateTmp=true",
            "ProtectSystem=strict",
            "ProtectHome=true",
            "CapabilityBoundingSet=",
            "SystemCallArchitectures=native",
        ):
            self.assertIn(needle, text)
        self.assertNotIn("0.0.0.0", text)


class NativeWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(NATIVE_WORKFLOW)

    def test_runs_on_github_hosted_windows_and_linux(self) -> None:
        self.assertIn("windows-latest", self.text)
        self.assertIn("ubuntu-latest", self.text)
        self.assertNotIn("self-hosted", self.text)
        self.assertIn("pyinstaller==6.20.0", self.text)

    def test_smokes_without_system_python(self) -> None:
        self.assertIn("$git = (Get-Command git).Source", self.text)
        self.assertIn(
            '$env:PATH = "$env:SystemRoot\\System32;$env:SystemRoot;$(Split-Path $git)"',
            self.text,
        )
        self.assertIn("python3 is unexpectedly present", self.text)
        self.assertIn("ubuntu:24.04", self.text)
        self.assertIn("fedora:41", self.text)
        self.assertIn("ch server --check", self.text)
        self.assertIn("/healthz", self.text)

    def test_is_gate_pinned(self) -> None:
        self.assertIn(".github/workflows/native-build.yml", read(GATE))


class ReleaseEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = read(RELEASE_WORKFLOW)

    def test_builds_and_attaches_native_artifacts(self) -> None:
        for job in ("native-windows:", "native-linux:", "native-evidence:"):
            self.assertIn(job, self.text)
        for needle in (
            "windows-zip",
            "linux-packages",
            "change-harness_*.deb",
            "change-harness-*.x86_64.rpm",
            "SHA256SUMS",
            "gh release upload",
        ):
            self.assertIn(needle, self.text)

    def test_records_sbom_and_signature_for_native_artifacts(self) -> None:
        for needle in (
            "syft",
            "native.sbom.cdx.json",
            "cosign\" sign-blob",
            "cosign\" verify-blob",
            "SHA256SUMS.sigstore.json",
        ):
            self.assertIn(needle, self.text)

    def test_version_parity_with_pyproject(self) -> None:
        self.assertIn("tag/version mismatch", self.text)
        self.assertIn("pyproject.toml", self.text)


class DocumentationTests(unittest.TestCase):
    def test_install_doc_documents_native_paths(self) -> None:
        text = read(INSTALL_DOC)
        for needle in (
            "## Native install (no Python, pip, or Docker)",
            "change-harness-<ver>-windows-x64.zip",
            "change-harness_<ver>_amd64.deb",
            "change-harness-<ver>-1.x86_64.rpm",
            "%LOCALAPPDATA%\\change-harness",
            "/usr/lib/change-harness",
            "/var/lib/change-harness",
            "deploy/native/README.md",
        ):
            self.assertIn(needle, text)
        self.assertIn(
            "deploy/native/README.md",
            read(LAYOUT) + read(DEPLOY_INDEX) + text,
        )

    def test_deploy_matrix_lists_native_profiles(self) -> None:
        text = read(DEPLOY_INDEX)
        self.assertIn("Windows portable", text)
        self.assertIn("Linux package", text)
        self.assertIn("native/README.md", text)
        self.assertTrue(README.is_file())
        self.assertIn("no system python", README.read_text().lower())


if __name__ == "__main__":
    unittest.main()
