from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "tools" / "supply_chain_audit.py"


def load_module():
    spec = importlib.util.spec_from_file_location("supply_chain_audit_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(spec.name, None)
    return module


def fake_tools(root: Path, severity: str = "8.1", license_id: str = "MIT") -> tuple[Path, Path]:
    syft = root / "syft"
    syft.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = version ]; then echo 'syft 1.57.2'; exit 0; fi\n"
        "for arg in \"$@\"; do\n"
        "  case \"$arg\" in cyclonedx-json=*) out=\"${arg#cyclonedx-json=}\" ;; esac\n"
        "done\n"
        "printf '{\"bomFormat\":\"CycloneDX\",\"components\":[{\"type\":\"library\",\"name\":\"pkg\",\"version\":\"1.0.0\",\"purl\":\"pkg:npm/pkg@1.0.0\",\"licenses\":[{\"license\":{\"id\":\"" + license_id + "\"}}]}]}' > \"$out\"\n",
        encoding="utf-8",
    )
    osv = root / "osv-scanner"
    osv.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = version ] || [ \"$1\" = --version ]; then echo 'osv-scanner version: 2.7.1'; exit 0; fi\n"
        "out=''\n"
        "while [ $# -gt 0 ]; do\n"
        "  if [ \"$1\" = --output-file ]; then out=\"$2\"; shift 2; else shift; fi\n"
        "done\n"
        "cat > \"$out\" <<JSON\n"
        '{"results":[{"packages":[{"package":{"name":"pkg","version":"1.0.0","ecosystem":"npm"},"groups":[{"ids":["GHSA-test"],"max_severity":"' + severity + '"}]}]}]}\n'
        "JSON\n"
        "exit 1\n",
        encoding="utf-8",
    )
    for path in (syft, osv):
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return syft, osv


class ParseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_parse_and_sort(self) -> None:
        document = {
            "results": [
                {
                    "packages": [
                        {
                            "package": {"name": "a", "version": "1", "ecosystem": "npm"},
                            "groups": [
                                {"ids": ["LOW"], "max_severity": "4.0"},
                                {"ids": ["HIGH"], "max_severity": "8.1"},
                            ],
                        },
                        {
                            "package": {"name": "b", "version": "2", "ecosystem": "pypi"},
                            "groups": [{"ids": ["CRIT"], "max_severity": "9.8"}],
                        },
                    ]
                }
            ]
        }
        findings = self.module.parse_findings(document)
        self.assertEqual([finding.package for finding in findings], ["b", "a", "a"])
        self.assertEqual(findings[0].severity, 9.8)

    def test_missing_results_fails_closed(self) -> None:
        with self.assertRaises(self.module.AuditError):
            self.module.parse_findings({})

    def test_missing_groups_uses_vulnerability_severity(self) -> None:
        document = {
            "results": [
                {
                    "packages": [
                        {
                            "package": {"name": "pkg", "version": "1", "ecosystem": "npm"},
                            "vulnerabilities": [
                                {
                                    "id": "GHSA-high",
                                    "database_specific": {"severity": "HIGH"},
                                }
                            ],
                        }
                    ]
                }
            ]
        }
        findings = self.module.parse_findings(document)
        self.assertEqual(findings[0].severity, 8.0)
        self.assertEqual(findings[0].ids, ("GHSA-high",))

    def test_missing_max_severity_fails_closed(self) -> None:
        document = {
            "results": [
                {
                    "packages": [
                        {
                            "package": {"name": "pkg", "version": "1", "ecosystem": "npm"},
                            "groups": [{"ids": ["GHSA-unknown"]}],
                        }
                    ]
                }
            ]
        }
        findings = self.module.parse_findings(document)
        self.assertEqual(findings[0].severity, 10.0)

    def test_missing_license_policy_fails_closed(self) -> None:
        with self.assertRaises(self.module.AuditError):
            self.module.load_license_policy(Path("/definitely-missing-policy.json"))


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_high_finding_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            syft, osv = fake_tools(root, "8.1")
            out = root / "audit.json"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = self.module.main(
                    [
                        "--root",
                        str(root),
                        "--syft",
                        str(syft),
                        "--osv",
                        str(osv),
                        "--out-dir",
                        str(root / "out"),
                        "--json",
                        "--out",
                        str(out),
                    ]
                )
            report = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(code, 1)
        self.assertEqual(report["schema"], "change-harness/supply-chain-audit/v0.1")
        self.assertEqual(len(report["blocking"]), 1)
        self.assertEqual(report["blocking"][0]["package"], "pkg")

    def test_critical_threshold_allows_high(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            syft, osv = fake_tools(root, "8.1")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = self.module.main(
                    [
                        "--root",
                        str(root),
                        "--syft",
                        str(syft),
                        "--osv",
                        str(osv),
                        "--out-dir",
                        str(root / "out"),
                        "--fail-on",
                        "critical",
                    ]
                )
        self.assertEqual(code, 0)

    def test_low_severity_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            syft, osv = fake_tools(root, "5.3")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = self.module.main(
                    [
                        "--root",
                        str(root),
                        "--syft",
                        str(syft),
                        "--osv",
                        str(osv),
                        "--out-dir",
                        str(root / "out"),
                    ]
                )
        self.assertEqual(code, 0)

    def test_blocked_license_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            syft, osv = fake_tools(root, "5.3", "SSPL-1.0")
            out = root / "audit.json"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = self.module.main(
                    [
                        "--root",
                        str(root),
                        "--syft",
                        str(syft),
                        "--osv",
                        str(osv),
                        "--out-dir",
                        str(root / "out"),
                        "--json",
                        "--out",
                        str(out),
                    ]
                )
            report = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(code, 1)
        self.assertEqual(report["license_blocking"][0]["license"], "SSPL-1.0")

    def test_no_license_policy_allows_blocked_license(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            syft, osv = fake_tools(root, "5.3", "SSPL-1.0")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = self.module.main(
                    [
                        "--root",
                        str(root),
                        "--syft",
                        str(syft),
                        "--osv",
                        str(osv),
                        "--out-dir",
                        str(root / "out"),
                        "--no-license-policy",
                    ]
                )
        self.assertEqual(code, 0)

    def test_missing_binary_returns_2(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            code = self.module.main(["--syft", "/definitely-not-syft"])
        self.assertEqual(code, 2)


class OsvCommandTests(unittest.TestCase):
    def test_empty_package_sources_are_allowed(self) -> None:
        module = load_module()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            syft, osv = fake_tools(root, "5.3")
            sbom = root / "sbom.cdx.json"
            report = root / "osv.json"
            sbom.write_text("{}", encoding="utf-8")
            module.scan_sbom(str(osv), sbom, report)
            self.assertTrue(report.is_file())


if __name__ == "__main__":
    unittest.main()
