#!/usr/bin/env python3
"""Read-only readiness report for the OSS integration backlog.

This tool answers one question: which P0 third-party components are named in
the design but still lack the three things that make them real -- a pin, an
integration manifest, and a conformance path? It also reports workflow action
references that are not pinned to a 40-hex commit.

It never edits a workflow, a pin, or an integration manifest, and it never
authorises a merge. Use it before opening the C0/root-owned change that wires a
tool into the trusted path.

Examples::

    python3 tools/integration_readiness.py --root .
    python3 tools/integration_readiness.py --root . --json
    python3 tools/integration_readiness.py --root . --fail-on-p0
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

DEFAULT_CANDIDATES = Path(__file__).resolve().parents[1] / "tools" / "oss_candidates.json"
REPORT_SCHEMA = "change-harness/integration-readiness/v0.1"

_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_USES = re.compile(r"^\s*(?:-\s*)?uses:\s*([^\s#]+)")
_DOCKER_SHA = re.compile(r"@sha256:[0-9a-f]{64}$")
_WORKFLOW_SUFFIXES = (".yml", ".yaml")


@dataclass(frozen=True)
class WorkflowFinding:
    path: str
    line: int
    uses: str
    kind: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "line": self.line,
            "uses": self.uses,
            "kind": self.kind,
            "message": self.message,
        }


@dataclass(frozen=True)
class IntegrationGap:
    id: str
    repo: str
    decision: str
    pin_required: bool
    missing: tuple[str, ...]
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "repo": self.repo,
            "decision": self.decision,
            "pin_required": self.pin_required,
            "missing": list(self.missing),
            "note": self.note,
        }


def _as_text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _workflow_files(root: Path) -> list[Path]:
    workflows = root / ".github" / "workflows"
    actions = root / ".github" / "actions"
    files: list[Path] = []
    if workflows.is_dir():
        files.extend(
            path
            for path in sorted(workflows.iterdir())
            if path.is_file() and path.suffix in _WORKFLOW_SUFFIXES
        )
    if actions.is_dir():
        files.extend(
            path
            for path in sorted(actions.rglob("action.y*ml"))
            if path.is_file() and path.suffix in _WORKFLOW_SUFFIXES
        )
    return files


def scan_workflows(root: Path) -> list[WorkflowFinding]:
    findings: list[WorkflowFinding] = []
    for path in _workflow_files(root):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        relative = path.relative_to(root).as_posix()
        is_action_metadata = relative.startswith(".github/actions/")
        has_permissions = any(
            line.lstrip().startswith("permissions:") and not line.lstrip().startswith("#")
            for line in lines
        )
        for number, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if "pull_request_target" in stripped:
                findings.append(
                    WorkflowFinding(
                        path=relative,
                        line=number,
                        uses="pull_request_target",
                        kind="pull-request-target",
                        message="pull_request_target runs with repository credentials; do not use it for untrusted PR code",
                    )
                )
            match = _USES.match(line)
            if match is None:
                continue
            uses = match.group(1).strip().strip("\"'")
            if not uses or uses.startswith("./") or uses.startswith("${{"):
                if uses.startswith("${{"):
                    findings.append(
                        WorkflowFinding(
                            path=relative,
                            line=number,
                            uses=uses,
                            kind="dynamic-action",
                            message="action reference is an expression, so its pin cannot be verified statically",
                        )
                    )
                continue
            if uses.startswith("docker://"):
                if _DOCKER_SHA.search(uses) is None:
                    findings.append(
                        WorkflowFinding(
                            path=relative,
                            line=number,
                            uses=uses,
                            kind="mutable-image",
                            message="container image is not pinned by digest",
                        )
                    )
                continue
            if "@" not in uses:
                findings.append(
                    WorkflowFinding(
                        path=relative,
                        line=number,
                        uses=uses,
                        kind="missing-ref",
                        message="action has no ref; pin a 40-hex commit",
                    )
                )
                continue
            ref = uses.rsplit("@", 1)[1]
            if _SHA40.fullmatch(ref) is None:
                findings.append(
                    WorkflowFinding(
                        path=relative,
                        line=number,
                        uses=uses,
                        kind="mutable-action",
                        message=f"action ref {ref!r} is mutable; pin a 40-hex commit",
                    )
                )
        if not is_action_metadata and not has_permissions:
            findings.append(
                WorkflowFinding(
                    path=relative,
                    line=1,
                    uses="permissions",
                    kind="missing-permissions",
                    message="workflow has no permissions block; default token permissions may be too broad",
                )
            )
    return findings


def _load_p0_candidates(path: Path) -> list[Mapping[str, Any]]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SystemExit(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{path} is not valid JSON: {exc}") from exc
    candidates = document.get("candidates")
    if not isinstance(candidates, list):
        raise SystemExit(f"{path} has no candidates list")
    result: list[Mapping[str, Any]] = []
    for item in candidates:
        if not isinstance(item, Mapping):
            continue
        if item.get("priority") != "P0" or item.get("decision") not in ("adopt", "adapt"):
            continue
        if not isinstance(item.get("id"), str) or not isinstance(item.get("repo"), str):
            continue
        result.append(item)
    return result


def _integration_manifests(root: Path) -> list[Mapping[str, Any]]:
    directory = root / "integrations"
    if not directory.is_dir():
        return []
    manifests: list[Mapping[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(document, Mapping):
            manifests.append(document)
    return manifests


def _manifest_for(
    candidate: Mapping[str, Any], manifests: Sequence[Mapping[str, Any]]
) -> Mapping[str, Any] | None:
    repo = candidate["repo"]
    identifier = candidate["id"]
    for manifest in manifests:
        upstream = manifest.get("upstream")
        if isinstance(upstream, Mapping) and upstream.get("repo") == repo:
            return manifest
        if manifest.get("id") == identifier:
            return manifest
    return None


def _pins_text(root: Path) -> str:
    path = root / "upstream" / "pins.yaml"
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _is_pinned(repo: str, pins: str) -> bool:
    if not pins:
        return False
    pattern = re.compile(
        r"(?m)^\s*repo:\s*[\"']?" + re.escape(repo) + r"[\"']?\s*$"
    )
    return pattern.search(pins) is not None


def _has_conformance(root: Path, candidate: Mapping[str, Any], manifest: Mapping[str, Any] | None) -> bool:
    if manifest is not None:
        value = manifest.get("conformance")
        if isinstance(value, str) and value.strip():
            return (root / value).exists()
    repo_name = candidate["repo"].split("/", 1)[-1]
    for name in (candidate["id"], repo_name):
        directory = root / "spec" / "conformance" / name
        if directory.is_dir():
            return True
    return False


def integration_gaps(
    root: Path, candidates: Sequence[Mapping[str, Any]]
) -> list[IntegrationGap]:
    manifests = _integration_manifests(root)
    pins = _pins_text(root)
    gaps: list[IntegrationGap] = []
    for candidate in candidates:
        manifest = _manifest_for(candidate, manifests)
        missing: list[str] = []
        if bool(candidate.get("pin_required", False)) and not _is_pinned(
            candidate["repo"], pins
        ):
            missing.append("pin")
        if manifest is None:
            missing.append("manifest")
        if not _has_conformance(root, candidate, manifest):
            missing.append("conformance")
        if missing:
            gaps.append(
                IntegrationGap(
                    id=candidate["id"],
                    repo=candidate["repo"],
                    decision=str(candidate.get("decision", "")),
                    pin_required=bool(candidate.get("pin_required", False)),
                    missing=tuple(missing),
                    note=_as_text(candidate.get("why")),
                )
            )
    gaps.sort(key=lambda gap: (gap.decision, gap.id))
    return gaps


def summarise(
    findings: Sequence[WorkflowFinding], gaps: Sequence[IntegrationGap], p0_count: int
) -> dict[str, Any]:
    kinds: dict[str, int] = {}
    for finding in findings:
        kinds[finding.kind] = kinds.get(finding.kind, 0) + 1
    missing: dict[str, int] = {}
    for gap in gaps:
        for item in gap.missing:
            missing[item] = missing.get(item, 0) + 1
    return {
        "p0_candidates": p0_count,
        "p0_gaps": len(gaps),
        "missing": missing,
        "workflow_findings": kinds,
        "workflow_findings_total": len(findings),
    }


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render_markdown(
    findings: Sequence[WorkflowFinding],
    gaps: Sequence[IntegrationGap],
    summary: Mapping[str, Any],
    root: Path,
) -> str:
    lines: list[str] = [
        "# OSS integration readiness",
        "",
        f"- Root: `{root}`",
        f"- P0 candidates: {summary['p0_candidates']}",
        f"- P0 gaps: {summary['p0_gaps']}",
        "- Missing: "
        + (", ".join(f"{key} {value}" for key, value in sorted(summary["missing"].items())) or "none"),
        "- Workflow findings: "
        + (
            ", ".join(
                f"{key} {value}"
                for key, value in sorted(summary["workflow_findings"].items())
            )
            or "none"
        ),
        "",
    ]
    if findings:
        lines.extend(
            [
                "## Workflow pin findings",
                "",
                "| File:line | Uses | Kind | Why |",
                "|---|---|---|---|",
            ]
        )
        for finding in findings:
            lines.append(
                f"| {_cell(finding.path)}:{finding.line} | {_cell(finding.uses)} | {_cell(finding.kind)} | {_cell(finding.message)} |"
            )
        lines.append("")
    if gaps:
        lines.extend(
            [
                "## P0 integration gaps",
                "",
                "| ID | Repo | Decision | Missing | Why |",
                "|---|---|---|---|---|",
            ]
        )
        for gap in gaps:
            lines.append(
                f"| {_cell(gap.id)} | {_cell(gap.repo)} | {_cell(gap.decision)} | {_cell(', '.join(gap.missing))} | {_cell(gap.note)} |"
            )
        lines.append("")
    if not findings and not gaps:
        lines.append("No P0 gaps or workflow pin findings.")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def report_json(
    findings: Sequence[WorkflowFinding],
    gaps: Sequence[IntegrationGap],
    summary: Mapping[str, Any],
    root: Path,
) -> dict[str, Any]:
    return {
        "schema": REPORT_SCHEMA,
        "root": str(root),
        "summary": summary,
        "workflow_findings": [finding.as_dict() for finding in findings],
        "p0_gaps": [gap.as_dict() for gap in gaps],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root")
    parser.add_argument(
        "--candidates",
        type=Path,
        default=None,
        help="candidate registry (default: <root>/tools/oss_candidates.json)",
    )
    parser.add_argument("--out", type=Path, help="write the report to this path")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    parser.add_argument(
        "--fail-on-p0",
        action="store_true",
        help="exit 1 when a P0 gap or a mutable/dynamic action or image is found",
    )
    parser.add_argument(
        "--fail-on-workflow",
        action="store_true",
        help="exit 1 only when a mutable/dynamic action, missing ref, mutable image, or pull_request_target is found",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    candidates_path = args.candidates or (root / "tools" / "oss_candidates.json")
    candidates = _load_p0_candidates(candidates_path)
    findings = scan_workflows(root)
    gaps = integration_gaps(root, candidates)
    summary = summarise(findings, gaps, len(candidates))
    if args.json:
        output = json.dumps(
            report_json(findings, gaps, summary, root), indent=2, sort_keys=True
        ) + "\n"
    else:
        output = render_markdown(findings, gaps, summary, root)
    if args.out is not None:
        args.out.write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)
    blocking_kinds = {
        "mutable-action",
        "dynamic-action",
        "mutable-image",
        "missing-ref",
        "pull-request-target",
    }
    blocking_findings = any(finding.kind in blocking_kinds for finding in findings)
    if args.fail_on_workflow and blocking_findings:
        sys.stderr.write("integration readiness: blocking workflow pin findings\n")
        return 1
    if args.fail_on_p0 and (gaps or blocking_findings):
        sys.stderr.write("integration readiness: P0 gaps or blocking workflow findings\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
