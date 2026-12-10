"""Packaging and install-path guarantees.

These tests are dependency-free: they use ``tomllib`` from the standard library
and only import the package itself. They do not build a wheel or call the
network. Installed-distribution checks skip when the package has not been
installed into the running interpreter.
"""

from __future__ import annotations

import contextlib
import importlib.metadata
import importlib.resources
import io
import re
import subprocess
import sys
import sysconfig
import tomllib
import unittest
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
PYPROJECT = REPO / "pyproject.toml"
MAKEFILE = REPO / "Makefile"


def load_pyproject() -> dict:
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))


def installed_distribution() -> importlib.metadata.Distribution | None:
    try:
        return importlib.metadata.distribution("change-harness")
    except importlib.metadata.PackageNotFoundError:
        return None


class PackagingMetadataTests(unittest.TestCase):
    def test_project_requires_python_312_and_declares_ch(self) -> None:
        project = load_pyproject()["project"]
        self.assertEqual(project["requires-python"], ">=3.12")
        self.assertEqual(project["scripts"]["ch"], "change_harness.cli:main")
        self.assertIn("Programming Language :: Python :: 3.12", project["classifiers"])
        self.assertIn("Typing :: Typed", project["classifiers"])
        self.assertTrue(project["urls"])
        for extra in ("bootstrap", "dev", "test"):
            self.assertIn(extra, project["optional-dependencies"])

    def test_py_typed_is_declared_and_present(self) -> None:
        package_data = load_pyproject()["tool"]["setuptools"]["package-data"]
        self.assertIn("py.typed", package_data["change_harness"])
        marker = REPO / "src" / "change_harness" / "py.typed"
        self.assertTrue(marker.is_file())

    def test_policy_profile_and_spec_data_files_are_declared(self) -> None:
        data_files = load_pyproject()["tool"]["setuptools"]["data-files"]
        self.assertEqual(
            set(data_files),
            {
                "share/change-harness/policies",
                "share/change-harness/policies/parity",
                "share/change-harness/profiles",
                "share/change-harness/spec",
                "share/change-harness/spec/admission/schemas",
                "share/change-harness/spec/admission/conformance",
                "share/change-harness/spec/admission/conformance/fixtures",
                "share/change-harness/spec/admission/conformance/policy",
                "share/change-harness/spec/integrations",
                "share/change-harness/spec/runtime/schemas",
                "share/change-harness/spec/upstream",
                "share/change-harness/scripts",
                "share/change-harness/root",
            },
        )

        matched: set[str] = set()
        for target, patterns in data_files.items():
            self.assertFalse(
                target.startswith(("keys", "secrets")),
                f"refusing to package protected material: {target}",
            )
            for pattern in patterns:
                # ``root/`` ships only its ``.example.`` templates; a live root
                # authority file (``root/trust-policy.json``, ``root/gates.lock``,
                # keys) must never enter the wheel.
                if pattern.startswith("root/"):
                    self.assertIn(
                        ".example.",
                        pattern,
                        f"refusing to package live root material: {pattern}",
                    )
                else:
                    self.assertFalse(
                        pattern.startswith(("keys", "secrets")),
                        f"refusing to package protected material: {pattern}",
                    )
                self.assertNotIn("*.pem", pattern)
                self.assertNotIn("*.key", pattern)
                hits = list(REPO.glob(pattern))
                self.assertTrue(hits, f"data-files pattern matched nothing: {pattern}")
                matched.update(hit.relative_to(REPO).as_posix() for hit in hits)

        for required in (
            "policies/default.policy.json",
            "policies/change-harness.policy.json",
            "policies/parity/cases.json",
            "profiles/change-harness.json",
            "spec/admission/schemas/merge-permit.schema.json",
            "spec/admission/conformance/fixtures/dsse-envelope.json",
            "spec/admission/conformance/policy/conftest/c0.json",
            "spec/integrations/open-code-review/findings.json",
            "spec/runtime/schemas/consumer-config.schema.json",
            "spec/upstream/schema.json",
            "scripts/init_consumer_root.py",
            "scripts/doctor.py",
            "root/trust-policy.example.json",
            "root/lightweight-policy.example.json",
        ):
            self.assertIn(required, matched)

    def test_onboard_scripts_and_root_templates_are_shipped(self) -> None:
        """An installed ``ch onboard`` has no checkout to read ``scripts/`` from.

        It loads these scripts by path and copies these templates, so every file
        it reads must be in the data-files set or ``pip install`` (non-editable)
        leaves ``ch onboard --apply`` blocked. The pin is the set onboard reads,
        not the whole ``scripts/`` tree, so a new gate script never silently
        joins the wheel.
        """
        data_files = load_pyproject()["tool"]["setuptools"]["data-files"]
        scripts = data_files["share/change-harness/scripts"]

        # Derive the expected set from the code rather than restating it: every
        # name the CLI loads through ``_load_script`` is a file ``ch`` reads at
        # run time, so each one must ship. Restating the set here is how
        # ``consumer_init.py`` was missed while the test stayed green. Scan
        # recursively because the command implementation now lives in the
        # ``cli`` package and the local UI also loads scripts.
        loaded = set()
        pattern = re.compile(r'_load_script\(\s*["\']([a-z0-9_]+)["\']\s*\)')
        for source in (REPO / "src" / "change_harness").rglob("*.py"):
            loaded.update(pattern.findall(source.read_text(encoding="utf-8")))
        self.assertTrue(loaded, "no _load_script call found; the probe itself is broken")

        shipped = {Path(relative).name.removesuffix(".py") for relative in scripts}
        self.assertEqual(
            shipped,
            loaded,
            "every script the CLI loads by path must ship in the wheel; "
            f"loaded={sorted(loaded)} shipped={sorted(shipped)}",
        )
        for relative in scripts:
            self.assertTrue((REPO / relative).is_file(), relative)

        # The templates ``onboard`` copies: full + lightweight scaffold files
        # (from init_consumer_root) and the root policy template.
        root = set(data_files["share/change-harness/root"])
        for relative in (
            "root/trustees.example.yaml",
            "root/apps.example.yaml",
            "root/authority.example.yaml",
            "root/gates.example.yaml",
            "root/seat-registry.example.json",
            "root/standing-grants.example.json",
            "root/lightweight-policy.example.json",
            "root/trust-policy.example.json",
        ):
            self.assertIn(relative, root)
            self.assertTrue((REPO / relative).is_file(), relative)

    def test_makefile_installs_the_package_without_pythonpath(self) -> None:
        text = MAKEFILE.read_text(encoding="utf-8")
        self.assertNotIn("PYTHONPATH", text)
        self.assertIn("PYTHON ?= python3", text)
        self.assertIn("install:", text)
        # `make install` must install this checkout in editable mode *with the
        # test extra*: the suite gates 26 cases behind skipUnless(HAVE_NACL), so
        # a bare `-e .` leaves `make test` at 26 skips - the same unevaluable
        # state the gate rejects. Keep this strict: no `-e .` without `[test]`.
        self.assertIn('$(PIP) install -e ".[test]"', text)
        self.assertNotIn("$(PIP) install -e . ", text)
        self.assertRegex(text, r"(?m)^test: install$")
        for target in ("lint:", "type:"):
            self.assertIn(target, text)
        for target in ("runtime:", "validate:"):
            self.assertIn(f"{target} install", text)


class CliEntrypointTests(unittest.TestCase):
    def test_cli_module_is_importable(self) -> None:
        from change_harness.cli import build_parser, main

        parser = build_parser()
        self.assertEqual(parser.prog, "ch")
        self.assertTrue(callable(main))

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(["version"]), 0)
        self.assertTrue(output.getvalue().strip())

    def test_cli_help_runs_without_pythonpath(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "change_harness.cli", "--help"],
            cwd=REPO,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: ch", result.stdout)

    @staticmethod
    def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "change_harness.cli", *args],
            cwd=REPO,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )

    def test_subcommand_help_exits_zero(self) -> None:
        for command in ("bootstrap", "verify-profile"):
            with self.subTest(command=command):
                result = self._run_cli(command, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage: ch", result.stdout)

    def test_usage_error_exits_two(self) -> None:
        result = self._run_cli("--definitely-not-a-flag")
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage: ch", result.stderr)

    def test_usage_error_keeps_the_try_hint(self) -> None:
        result = self._run_cli("--definitely-not-a-flag")
        self.assertEqual(result.returncode, 2)
        self.assertIn("try:", result.stderr)
        self.assertIn("ch verify-profile", result.stderr)

    def test_installed_ch_console_script_help(self) -> None:
        scripts_dir = Path(sysconfig.get_path("scripts"))
        script = next(
            (
                candidate
                for candidate in (
                    scripts_dir / "ch",
                    scripts_dir / "ch.exe",
                    scripts_dir / "ch-script.py",
                )
                if candidate.exists()
            ),
            None,
        )
        if script is None:
            declared = load_pyproject()["project"]["scripts"]["ch"]
            self.assertEqual(declared, "change_harness.cli:main")
            return

        result = subprocess.run(
            [str(script), "--help"],
            cwd=REPO,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: ch", result.stdout)

    def test_installed_console_script_metadata(self) -> None:
        if installed_distribution() is None:
            declared = load_pyproject()["project"]["scripts"]["ch"]
            self.assertEqual(declared, "change_harness.cli:main")
            return
        entry_points = importlib.metadata.entry_points(group="console_scripts")
        values = {entry.name: entry.value for entry in entry_points}
        self.assertEqual(values.get("ch"), "change_harness.cli:main")

    def test_py_typed_is_available_as_package_data(self) -> None:
        marker = importlib.resources.files("change_harness").joinpath("py.typed")
        self.assertTrue(marker.is_file())


class InstalledDataTests(unittest.TestCase):
    def test_share_data_files_exist_in_the_repository(self) -> None:
        for relative in (
            "policies/default.policy.json",
            "profiles/change-harness.json",
            "spec/admission/schemas/merge-permit.schema.json",
        ):
            self.assertTrue((REPO / relative).is_file(), relative)
        share = Path(sysconfig.get_path("data")) / "share" / "change-harness"
        if installed_distribution() is None or not share.is_dir():
            return
        for relative in (
            "policies/default.policy.json",
            "profiles/change-harness.json",
            "spec/admission/schemas/merge-permit.schema.json",
        ):
            self.assertTrue((share / relative).is_file(), relative)


if __name__ == "__main__":
    unittest.main()