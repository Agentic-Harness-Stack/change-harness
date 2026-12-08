#!/usr/bin/env python3
"""Generate a CycloneDX SBOM and gate high/critical OSV findings.

This is a read-only evidence producer. It runs Syft and OSV-Scanner as pinned
external binaries; it never becomes the admission authority. The SBOM and the
raw OSV report are retained next to the summary for replay.

Examples::

    python3 tools/supply_chain_audit.py --root . --out-dir /tmp/ch-audit
    python3 tools/supply_chain_audit.py --fail-on critical --json
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

REPORT_SCHEMA = "change-harness/supply-chain-audit/v0.1"
THRESHOLDS = {"none": 100.0, "high": 7.0, "critical": 9.0}
DEFAULT_LICENSE_POLICY = Path(__file__).resolve().parents[1] / "tools" / "oss_candidates.json"


class AuditError(RuntimeError):
    """The audit could not be completed."""


@dataclass(frozen=True)
class LicenseFinding:
    component: str
    version: str
    license: str
    status: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "component": self.component,
            "version": self.version,
            "license": self.license,
            "status": self.status,
        }


@dataclass(frozen=True)
class Finding:
    package: str
    version: str
    ecosystem: str
    severity: float
    ids: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "package": self.package,
            "version": self.version,
            "ecosystem": self.ecosystem,
            "severity": self.severity,
            "ids": list(self.ids),
        }


def _binary(path: str) -> str:
    found = shutil.which(path)
    if found is not None:
        return found
    candidate = Path(path)
    if candidate.is_file():
        return str(candidate)
    raise AuditError(f"binary not found: {path}")


def _version(binary: str, *args: str) -> str:
    completed = subprocess.run(
        [binary, *args], capture_output=True, text=True, check=False, timeout=30
    )
    text = (completed.stdout or completed.stderr or "").strip()
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Version:") or stripped.startswith("osv-scanner version:"):
            return stripped[:200]
    return text.splitlines()[0][:200] if text else "unknown"


def _run(command: Sequence[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        command, capture_output=True, text=True, check=False, timeout=timeout
    )
    return completed


def generate_sbom(syft: str, root: Path, sbom: Path) -> None:
    completed = _run(
        [syft, "scan", f"dir:{root}", "-o", f"cyclonedx-json={sbom}", "-q"]
    )
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout or "syft failed").strip()
        raise AuditError(message.splitlines()[0][:500])
    if not sbom.is_file():
        raise AuditError("syft did not write the SBOM")


def scan_sbom(osv: str, sbom: Path, report: Path) -> None:
    completed = _run(
        [
            osv,
            "scan",
            "source",
            "--sbom",
            str(sbom),
            "--allow-no-lockfiles",
            "--format",
            "json",
            "--output-file",
            str(report),
        ]
    )
    # OSV exits 1 when it found vulnerabilities; that is still a valid report.
    if completed.returncode not in (0, 1):
        message = (completed.stderr or completed.stdout or "osv-scanner failed").strip()
        raise AuditError(message.splitlines()[0][:500])
    if not report.is_file():
        raise AuditError("osv-scanner did not write the report")


def _severity(value: object) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        number = 10.0
    return number if number > 0 else 10.0


def _vulnerability_severity(vulnerability: Mapping[str, Any]) -> float:
    database = vulnerability.get("database_specific")
    if isinstance(database, Mapping):
        label = str(database.get("severity") or "").upper()
        mapping = {"CRITICAL": 9.5, "HIGH": 8.0, "MODERATE": 5.5, "MEDIUM": 5.5, "LOW": 2.0}
        if label in mapping:
            return mapping[label]
    return 10.0


def parse_findings(document: Mapping[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    results = document.get("results")
    if not isinstance(results, list):
        raise AuditError("OSV report has no results list")
    for result in results:
        if not isinstance(result, Mapping):
            continue
        packages = result.get("packages")
        if not isinstance(packages, list):
            continue
        for entry in packages:
            if not isinstance(entry, Mapping):
                continue
            package = entry.get("package")
            if not isinstance(package, Mapping):
                continue
            name = str(package.get("name") or "unknown")
            version = str(package.get("version") or "")
            ecosystem = str(package.get("ecosystem") or "")
            groups = entry.get("groups")
            vulnerabilities = entry.get("vulnerabilities")
            groups = groups if isinstance(groups, list) else []
            vulnerabilities = vulnerabilities if isinstance(vulnerabilities, list) else []
            if not groups and not vulnerabilities:
                continue
            if not groups:
                for vulnerability in vulnerabilities:
                    if not isinstance(vulnerability, Mapping):
                        continue
                    identifier = str(vulnerability.get("id") or "UNKNOWN")
                    findings.append(
                        Finding(
                            name,
                            version,
                            ecosystem,
                            _vulnerability_severity(vulnerability),
                            (identifier,),
                        )
                    )
                continue
            for group in groups:
                if not isinstance(group, Mapping):
                    continue
                severity = _severity(group.get("max_severity"))
                ids = tuple(str(item) for item in group.get("ids", []) if item)
                if not ids:
                    ids = tuple(
                        str(vulnerability.get("id"))
                        for vulnerability in vulnerabilities
                        if isinstance(vulnerability, Mapping) and vulnerability.get("id")
                    )
                if not ids:
                    ids = ("UNKNOWN",)
                findings.append(Finding(name, version, ecosystem, severity, ids))
    findings.sort(key=lambda finding: (-finding.severity, finding.package))
    return findings


def load_license_policy(path: Path | None) -> tuple[frozenset[str], frozenset[str], frozenset[str]] | None:
    if path is None:
        return None
    if not path.is_file():
        raise AuditError(f"license policy not found: {path}")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuditError(f"cannot read license policy {path}: {exc}") from exc
    policy = document.get("license_policy") if isinstance(document, Mapping) else None
    if not isinstance(policy, Mapping):
        raise AuditError(f"license policy {path} has no license_policy object")
    allow = frozenset(str(item) for item in policy.get("allow", []) if item)
    review = frozenset(str(item) for item in policy.get("review", []) if item)
    block = frozenset(str(item) for item in policy.get("block", []) if item)
    return allow, review, block


def parse_licenses(
    document: Mapping[str, Any],
    policy: tuple[frozenset[str], frozenset[str], frozenset[str]] | None,
) -> list[LicenseFinding]:
    if policy is None:
        return []
    allow, review, block = policy
    findings: list[LicenseFinding] = []
    components = document.get("components")
    if not isinstance(components, list):
        return findings
    for component in components:
        if not isinstance(component, Mapping):
            continue
        component_type = str(component.get("type") or "")
        if component_type not in ("application", "container", "framework", "library"):
            continue
        if not component.get("purl"):
            continue
        name = str(component.get("name") or "unknown")
        version = str(component.get("version") or "")
        licenses: list[str] = []
        raw = component.get("licenses")
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, Mapping):
                    continue
                license_value = item.get("license")
                if isinstance(license_value, Mapping):
                    value = license_value.get("id") or license_value.get("name")
                    if value:
                        licenses.append(str(value))
                expression = item.get("expression")
                if expression:
                    licenses.append(str(expression))
        if not licenses:
            licenses = ["NOASSERTION"]
        for value in licenses:
            if value in block:
                status = "block"
            elif value in allow:
                status = "allow"
            else:
                status = "review"
            findings.append(LicenseFinding(name, version, value, status))
    findings.sort(key=lambda finding: (0 if finding.status == "block" else 1 if finding.status == "review" else 2, finding.component, finding.license))
    return findings


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render_markdown(
    syft_version: str,
    osv_version: str,
    sbom: Path,
    report: Path,
    findings: Sequence[Finding],
    licenses: Sequence[LicenseFinding],
    threshold: float,
    fail_on: str,
) -> str:
    blocking = [finding for finding in findings if finding.severity >= threshold]
    license_blocking = [finding for finding in licenses if finding.status == "block"]
    lines = [
        "# Supply-chain audit",
        "",
        f"- Syft: {syft_version}",
        f"- OSV: {osv_version}",
        f"- SBOM: `{sbom}`",
        f"- OSV report: `{report}`",
        f"- Fail on: {fail_on} (CVSS >= {threshold:g})",
        f"- Findings: {len(findings)}",
        f"- Blocking: {len(blocking)}",
        f"- License findings: {len(licenses)}",
        f"- License blocking: {len(license_blocking)}",
        "",
    ]
    if findings:
        lines.extend(
            [
                "| Package | Version | Ecosystem | CVSS | IDs |",
                "|---|---|---|---|---|",
            ]
        )
        for finding in findings:
            lines.append(
                "| {package} | {version} | {ecosystem} | {severity:g} | {ids} |".format(
                    package=_cell(finding.package),
                    version=_cell(finding.version),
                    ecosystem=_cell(finding.ecosystem),
                    severity=finding.severity,
                    ids=_cell(", ".join(finding.ids)),
                )
            )
    else:
        lines.append("No known vulnerabilities reported.")
    if licenses:
        lines.extend(
            [
                "",
                "| Component | Version | License | Status |",
                "|---|---|---|---|",
            ]
        )
        for finding in licenses:
            lines.append(
                "| {component} | {version} | {license} | {status} |".format(
                    component=_cell(finding.component),
                    version=_cell(finding.version),
                    license=_cell(finding.license),
                    status=_cell(finding.status),
                )
            )
    return "\n".join(lines).rstrip() + "\n"


def report_json(
    syft_version: str,
    osv_version: str,
    sbom: Path,
    report: Path,
    findings: Sequence[Finding],
    licenses: Sequence[LicenseFinding],
    threshold: float,
    fail_on: str,
) -> dict[str, Any]:
    blocking = [finding for finding in findings if finding.severity >= threshold]
    license_blocking = [finding for finding in licenses if finding.status == "block"]
    return {
        "schema": REPORT_SCHEMA,
        "syft": syft_version,
        "osv": osv_version,
        "sbom": str(sbom),
        "osv_report": str(report),
        "fail_on": fail_on,
        "threshold": threshold,
        "findings": [finding.as_dict() for finding in findings],
        "blocking": [finding.as_dict() for finding in blocking],
        "licenses": [finding.as_dict() for finding in licenses],
        "license_blocking": [finding.as_dict() for finding in license_blocking],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--syft", default="syft")
    parser.add_argument("--osv", default="osv-scanner")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--fail-on", choices=("none", "high", "critical"), default="high")
    parser.add_argument("--license-policy", type=Path, default=DEFAULT_LICENSE_POLICY)
    parser.add_argument("--no-license-policy", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)

    root = args.root.resolve()
    out_dir = args.out_dir or Path(tempfile.mkdtemp(prefix="change-harness-supply-chain-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    sbom = out_dir / "sbom.cdx.json"
    report = out_dir / "osv.json"
    try:
        syft = _binary(args.syft)
        osv = _binary(args.osv)
        syft_version = _version(syft, "version")
        osv_version = _version(osv, "--version")
        generate_sbom(syft, root, sbom)
        scan_sbom(osv, sbom, report)
        sbom_document = json.loads(sbom.read_text(encoding="utf-8"))
        findings = parse_findings(json.loads(report.read_text(encoding="utf-8")))
        license_policy = None if args.no_license_policy else load_license_policy(args.license_policy)
        licenses = parse_licenses(sbom_document, license_policy)
        threshold = THRESHOLDS[args.fail_on]
        output = (
            json.dumps(
                report_json(
                    syft_version, osv_version, sbom, report, findings, licenses, threshold, args.fail_on
                ),
                indent=2,
                sort_keys=True,
            )
            + "\n"
            if args.json
            else render_markdown(
                syft_version, osv_version, sbom, report, findings, licenses, threshold, args.fail_on
            )
        )
        if args.out is not None:
            args.out.write_text(output, encoding="utf-8")
        else:
            sys.stdout.write(output)
        blocking = [finding for finding in findings if finding.severity >= threshold]
        license_blocking = [finding for finding in licenses if finding.status == "block"]
        if blocking or license_blocking:
            sys.stderr.write(
                f"supply chain: {len(blocking)} CVE finding(s) at or above {args.fail_on}, "
                f"{len(license_blocking)} blocked license(s)\n"
            )
            return 1
        return 0
    except (AuditError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        sys.stderr.write(f"supply chain: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
