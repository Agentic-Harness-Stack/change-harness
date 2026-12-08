#!/usr/bin/env python3
"""Inspect the open-source candidates that the integration design depends on.

This is a developer tool, not gate code. It reads the curated candidate
registry (``tools/oss_candidates.json``), fetches public metadata from GitHub
through the ``gh`` CLI, validates the registry and the licence policy, and
renders a Markdown or JSON landscape report.

The candidate registry is design input. The authoritative pin registry remains
``upstream/pins.yaml``; nothing here authorizes a merge or promotes a pin.

Examples::

    python3 tools/oss_landscape.py --candidates tools/oss_candidates.json
    python3 tools/oss_landscape.py --write-metadata /tmp/oss-meta.json
    python3 tools/oss_landscape.py --metadata /tmp/oss-meta.json --json
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import date, datetime, UTC
from pathlib import Path
from typing import Any, Mapping, Sequence

CANDIDATE_SCHEMA = "change-harness/oss-candidates/v0.1"
REPORT_SCHEMA = "change-harness/oss-landscape-report/v0.1"
DEFAULT_CANDIDATES = Path(__file__).resolve().parents[1] / "tools" / "oss_candidates.json"

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

DECISIONS = ("adopt", "adapt", "evaluate", "defer", "reject")
PRIORITIES = ("P0", "P1", "P2", "none")
CATEGORIES = frozenset(
    {
        "agent-execution",
        "artifact",
        "code-review",
        "dependency-updates",
        "identity",
        "ledger",
        "license",
        "merge-queue",
        "observability",
        "policy",
        "provenance",
        "reproducible-builds",
        "root-trust",
        "sbom",
        "secrets",
        "static-analysis",
        "supply-chain",
        "test-evidence",
        "transparency",
        "vulnerability",
        "vex",
        "workflow-security",
    }
)

_CANDIDATE_FIELDS = frozenset(
    {
        "id",
        "repo",
        "category",
        "seam",
        "decision",
        "priority",
        "phase",
        "trusted_path",
        "pin_required",
        "expected_license",
        "why",
        "exit",
        "notes",
    }
)
_TOP_FIELDS = frozenset({"schema", "updated_at", "notes", "license_policy", "candidates"})
_POLICY_FIELDS = frozenset({"allow", "review", "block"})

_DECISION_ORDER = {name: index for index, name in enumerate(DECISIONS)}
_PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "none": 3}
_ISSUE_FLAGS = frozenset(
    {"missing-metadata", "license-review", "license-blocked", "archived", "stale"}
)


class CandidateError(ValueError):
    """The candidate registry is malformed or violates the licence policy."""


@dataclass(frozen=True)
class LicensePolicy:
    allow: frozenset[str]
    review: frozenset[str]
    block: frozenset[str]


@dataclass(frozen=True)
class Candidate:
    id: str
    repo: str
    category: str
    seam: str
    decision: str
    priority: str
    phase: str
    trusted_path: bool
    pin_required: bool
    expected_license: str
    why: str
    exit: str
    notes: str = ""


@dataclass(frozen=True)
class CandidateSet:
    updated_at: str
    policy: LicensePolicy
    candidates: tuple[Candidate, ...]


@dataclass(frozen=True)
class RepoMetadata:
    repo: str
    stars: int
    license: str
    archived: bool
    pushed_at: str
    description: str = ""
    error: str = ""


@dataclass(frozen=True)
class Row:
    candidate: Candidate
    metadata: RepoMetadata | None
    flags: tuple[str, ...]

    @property
    def stars(self) -> int | None:
        return None if self.metadata is None else self.metadata.stars

    @property
    def actual_license(self) -> str:
        if self.metadata is None:
            return "-"
        return self.metadata.license or "NOASSERTION"

    @property
    def archived(self) -> bool:
        return bool(self.metadata and self.metadata.archived)

    @property
    def has_issue(self) -> bool:
        return bool(_ISSUE_FLAGS.intersection(self.flags))

    def as_dict(self) -> dict[str, Any]:
        candidate = self.candidate
        return {
            "id": candidate.id,
            "repo": candidate.repo,
            "category": candidate.category,
            "seam": candidate.seam,
            "decision": candidate.decision,
            "priority": candidate.priority,
            "phase": candidate.phase,
            "trusted_path": candidate.trusted_path,
            "pin_required": candidate.pin_required,
            "expected_license": candidate.expected_license,
            "actual_license": self.actual_license,
            "stars": self.stars,
            "archived": self.archived,
            "pushed_at": "" if self.metadata is None else self.metadata.pushed_at,
            "flags": list(self.flags),
            "why": candidate.why,
            "exit": candidate.exit,
        }


def _require_str(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CandidateError(f"{name} must be a non-empty string")
    return value.strip()


def _require_bool(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise CandidateError(f"{name} must be a boolean")
    return value


def _require_mapping(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise CandidateError(f"{name} must be an object")
    return value


def _string_list(value: object, name: str) -> frozenset[str]:
    if not isinstance(value, list) or not value:
        raise CandidateError(f"{name} must be a non-empty list of strings")
    result: set[str] = set()
    for index, item in enumerate(value):
        result.add(_require_str(item, f"{name}[{index}]"))
    return frozenset(result)


def _parse_date(value: object, name: str) -> str:
    text = _require_str(value, name)
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise CandidateError(f"{name} must be YYYY-MM-DD") from exc
    return text


def _parse_policy(document: object) -> LicensePolicy:
    mapping = _require_mapping(document, "license_policy")
    unknown = set(mapping) - _POLICY_FIELDS
    if unknown:
        raise CandidateError(f"license_policy has unknown fields: {sorted(unknown)}")
    allow = _string_list(mapping.get("allow"), "license_policy.allow")
    review = _string_list(mapping.get("review"), "license_policy.review")
    block = _string_list(mapping.get("block"), "license_policy.block")
    overlap = (allow & review) | (allow & block) | (review & block)
    if overlap:
        raise CandidateError(f"license_policy lists overlap: {sorted(overlap)}")
    return LicensePolicy(allow=allow, review=review, block=block)


def _parse_candidate(document: object, index: int, policy: LicensePolicy) -> Candidate:
    mapping = _require_mapping(document, f"candidates[{index}]")
    unknown = set(mapping) - _CANDIDATE_FIELDS
    if unknown:
        raise CandidateError(f"candidates[{index}] has unknown fields: {sorted(unknown)}")
    for field in ("id", "repo", "category", "seam", "decision", "priority", "phase", "expected_license", "why", "exit"):
        if field not in mapping:
            raise CandidateError(f"candidates[{index}] is missing {field}")

    identifier = _require_str(mapping["id"], f"candidates[{index}].id")
    if _ID_RE.fullmatch(identifier) is None:
        raise CandidateError(f"candidates[{index}].id must be a lowercase slug")
    repo = _require_str(mapping["repo"], f"candidates[{index}].repo")
    if _REPO_RE.fullmatch(repo) is None:
        raise CandidateError(f"candidates[{index}].repo must be owner/name")
    category = _require_str(mapping["category"], f"candidates[{index}].category")
    if category not in CATEGORIES:
        raise CandidateError(f"candidates[{index}].category is not known: {category}")
    decision = _require_str(mapping["decision"], f"candidates[{index}].decision")
    if decision not in DECISIONS:
        raise CandidateError(f"candidates[{index}].decision is not known: {decision}")
    priority = _require_str(mapping["priority"], f"candidates[{index}].priority")
    if priority not in PRIORITIES:
        raise CandidateError(f"candidates[{index}].priority is not known: {priority}")
    expected_license = _require_str(
        mapping["expected_license"], f"candidates[{index}].expected_license"
    )
    if expected_license in policy.block:
        raise CandidateError(
            f"candidates[{index}] expects a blocked licence: {expected_license}"
        )
    if expected_license not in policy.allow and expected_license not in policy.review:
        raise CandidateError(
            f"candidates[{index}] licence is not classified by the policy: {expected_license}"
        )
    notes = mapping.get("notes", "")
    if not isinstance(notes, str):
        raise CandidateError(f"candidates[{index}].notes must be a string")
    return Candidate(
        id=identifier,
        repo=repo,
        category=category,
        seam=_require_str(mapping["seam"], f"candidates[{index}].seam"),
        decision=decision,
        priority=priority,
        phase=_require_str(mapping["phase"], f"candidates[{index}].phase"),
        trusted_path=_require_bool(
            mapping.get("trusted_path", False), f"candidates[{index}].trusted_path"
        ),
        pin_required=_require_bool(
            mapping.get("pin_required", False), f"candidates[{index}].pin_required"
        ),
        expected_license=expected_license,
        why=_require_str(mapping["why"], f"candidates[{index}].why"),
        exit=_require_str(mapping["exit"], f"candidates[{index}].exit"),
        notes=notes.strip(),
    )


def parse_candidates(document: object) -> CandidateSet:
    mapping = _require_mapping(document, "candidate registry")
    unknown = set(mapping) - _TOP_FIELDS
    if unknown:
        raise CandidateError(f"candidate registry has unknown fields: {sorted(unknown)}")
    if mapping.get("schema") != CANDIDATE_SCHEMA:
        raise CandidateError(f"schema must be {CANDIDATE_SCHEMA}")
    updated_at = _parse_date(mapping.get("updated_at"), "updated_at")
    policy = _parse_policy(mapping.get("license_policy"))
    raw_candidates = mapping.get("candidates")
    if not isinstance(raw_candidates, list) or not raw_candidates:
        raise CandidateError("candidates must be a non-empty list")
    candidates = tuple(
        _parse_candidate(item, index, policy)
        for index, item in enumerate(raw_candidates)
    )
    ids = [candidate.id for candidate in candidates]
    if len(set(ids)) != len(ids):
        raise CandidateError("candidate ids must be unique")
    repos = [candidate.repo for candidate in candidates]
    if len(set(repos)) != len(repos):
        raise CandidateError("candidate repos must be unique")
    return CandidateSet(updated_at=updated_at, policy=policy, candidates=candidates)


def load_candidates(path: Path) -> CandidateSet:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CandidateError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise CandidateError(f"{path} is not valid JSON: {exc}") from exc
    return parse_candidates(document)


def _metadata_from_mapping(repo: str, document: object) -> RepoMetadata:
    mapping = _require_mapping(document, f"metadata[{repo}]")
    full_name = mapping.get("full_name") or repo
    stars = mapping.get("stargazers_count", 0)
    if isinstance(stars, bool) or not isinstance(stars, int) or stars < 0:
        raise CandidateError(f"metadata[{repo}].stargazers_count must be a non-negative integer")
    lic = mapping.get("license") or "NOASSERTION"
    if isinstance(lic, Mapping):
        lic = lic.get("spdx_id") or "NOASSERTION"
    if not isinstance(lic, str) or not lic.strip():
        lic = "NOASSERTION"
    archived = mapping.get("archived", False)
    if not isinstance(archived, bool):
        raise CandidateError(f"metadata[{repo}].archived must be a boolean")
    pushed_at = mapping.get("pushed_at") or ""
    if not isinstance(pushed_at, str):
        raise CandidateError(f"metadata[{repo}].pushed_at must be a string")
    description = mapping.get("description") or ""
    if not isinstance(description, str):
        raise CandidateError(f"metadata[{repo}].description must be a string")
    error = mapping.get("error") or ""
    if not isinstance(error, str):
        raise CandidateError(f"metadata[{repo}].error must be a string")
    return RepoMetadata(
        repo=str(full_name),
        stars=stars,
        license=lic.strip(),
        archived=archived,
        pushed_at=pushed_at.strip(),
        description=description.strip(),
        error=error.strip(),
    )


def parse_metadata(document: object) -> dict[str, RepoMetadata]:
    mapping = _require_mapping(document, "metadata")
    entries = mapping.get("repos") if "repos" in mapping else mapping
    entries = _require_mapping(entries, "metadata.repos")
    result: dict[str, RepoMetadata] = {}
    for repo, entry in entries.items():
        if not isinstance(repo, str):
            raise CandidateError("metadata repo keys must be strings")
        result[repo] = _metadata_from_mapping(repo, entry)
    return result


def load_metadata(path: Path) -> dict[str, RepoMetadata]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CandidateError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise CandidateError(f"{path} is not valid JSON: {exc}") from exc
    return parse_metadata(document)


def _gh_api(repo: str, gh: str, timeout: int) -> RepoMetadata:
    completed = subprocess.run(
        [gh, "api", f"repos/{repo}"],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout or "gh api failed").strip()
        return RepoMetadata(
            repo=repo,
            stars=0,
            license="NOASSERTION",
            archived=False,
            pushed_at="",
            error=message.splitlines()[0][:300],
        )
    try:
        document = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        return RepoMetadata(
            repo=repo,
            stars=0,
            license="NOASSERTION",
            archived=False,
            pushed_at="",
            error=f"gh api returned non-JSON: {exc}",
        )
    if not isinstance(document, dict):
        return RepoMetadata(
            repo=repo,
            stars=0,
            license="NOASSERTION",
            archived=False,
            pushed_at="",
            error="gh api returned a non-object",
        )
    return _metadata_from_mapping(repo, document)


def fetch_metadata(
    candidates: Sequence[Candidate], gh: str = "gh", timeout: int = 30
) -> dict[str, RepoMetadata]:
    if shutil.which(gh) is None:
        raise CandidateError(
            f"{gh} is not available; install the GitHub CLI or pass --metadata with a snapshot"
        )
    result: dict[str, RepoMetadata] = {}
    for candidate in candidates:
        if candidate.repo in result:
            continue
        result[candidate.repo] = _gh_api(candidate.repo, gh, timeout)
    return result


def _parse_timestamp(value: str) -> date | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.date()


def _normalise_license(value: str) -> str:
    if value in ("", "Other", "none"):
        return "NOASSERTION"
    return value


def build_rows(
    candidates: CandidateSet,
    metadata: Mapping[str, RepoMetadata],
    today: date,
    stale_days: int = 365,
) -> list[Row]:
    rows: list[Row] = []
    for candidate in candidates.candidates:
        meta = metadata.get(candidate.repo)
        flags: list[str] = []
        if meta is None or meta.error:
            flags.append("missing-metadata")
        else:
            actual = _normalise_license(meta.license)
            if actual in candidates.policy.block:
                flags.append("license-blocked")
            elif actual not in candidates.policy.allow:
                flags.append("license-review")
            if meta.archived:
                flags.append("archived")
            pushed = _parse_timestamp(meta.pushed_at)
            if (
                pushed is not None
                and candidate.decision in ("adopt", "adapt")
                and (today - pushed).days > stale_days
            ):
                flags.append("stale")
        rows.append(Row(candidate=candidate, metadata=meta, flags=tuple(flags)))
    rows.sort(
        key=lambda row: (
            _DECISION_ORDER[row.candidate.decision],
            _PRIORITY_ORDER[row.candidate.priority],
            -(row.stars or 0),
            row.candidate.id,
        )
    )
    return rows


def summarise(rows: Sequence[Row]) -> dict[str, Any]:
    by_decision = {name: 0 for name in DECISIONS}
    by_priority = {name: 0 for name in PRIORITIES}
    issues = {
        "missing_metadata": 0,
        "license_review": 0,
        "license_blocked": 0,
        "archived": 0,
        "stale": 0,
    }
    p0_active = 0
    for row in rows:
        by_decision[row.candidate.decision] += 1
        by_priority[row.candidate.priority] += 1
        if row.candidate.priority == "P0" and row.candidate.decision in ("adopt", "adapt"):
            p0_active += 1
        if "missing-metadata" in row.flags:
            issues["missing_metadata"] += 1
        if "license-review" in row.flags:
            issues["license_review"] += 1
        if "license-blocked" in row.flags:
            issues["license_blocked"] += 1
        if "archived" in row.flags:
            issues["archived"] += 1
        if "stale" in row.flags:
            issues["stale"] += 1
    return {
        "candidates": len(rows),
        "by_decision": by_decision,
        "by_priority": by_priority,
        "p0_active": p0_active,
        "issues": issues,
    }


def _cell(value: object) -> str:
    text = str(value).replace("|", "\\|").replace("\n", " ")
    return text.strip()


def render_markdown(
    rows: Sequence[Row],
    summary: Mapping[str, Any],
    snapshot: date,
    source: str,
) -> str:
    lines: list[str] = [
        "# OSS landscape",
        "",
        f"- Snapshot: {snapshot.isoformat()}",
        f"- Source: {source}",
        f"- Candidates: {summary['candidates']}",
        "- Decisions: "
        + ", ".join(
            f"{name} {count}" for name, count in summary["by_decision"].items()
        ),
        "- Issues: "
        + ", ".join(
            f"{name} {count}"
            for name, count in summary["issues"].items()
            if count
        ),
        "",
    ]
    if not any(summary["issues"].values()):
        lines.append("No registry or licence issues found.")
        lines.append("")
    for decision in DECISIONS:
        group = [row for row in rows if row.candidate.decision == decision]
        if not group:
            continue
        lines.append(f"## {decision}")
        lines.append("")
        lines.append("| ID | Repo | Stars | Priority | Category / Seam | License | Flags | Why |")
        lines.append("|---|---|---:|---|---|---|---|---|")
        for row in group:
            candidate = row.candidate
            stars = "-" if row.stars is None else str(row.stars)
            flags = ", ".join(row.flags) if row.flags else "-"
            lines.append(
                "| {id} | {repo} | {stars} | {priority} | {category} / {seam} | {license} | {flags} | {why} |".format(
                    id=_cell(candidate.id),
                    repo=_cell(candidate.repo),
                    stars=stars,
                    priority=_cell(candidate.priority),
                    category=_cell(candidate.category),
                    seam=_cell(candidate.seam),
                    license=_cell(row.actual_license),
                    flags=_cell(flags),
                    why=_cell(candidate.why),
                )
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def report_json(
    rows: Sequence[Row],
    summary: Mapping[str, Any],
    snapshot: date,
    source: str,
) -> dict[str, Any]:
    return {
        "schema": REPORT_SCHEMA,
        "snapshot": snapshot.isoformat(),
        "source": source,
        "summary": summary,
        "rows": [row.as_dict() for row in rows],
    }


def _has_p0_issue(rows: Sequence[Row]) -> bool:
    return any(
        row.candidate.priority in ("P0", "P1")
        and row.candidate.decision in ("adopt", "adapt")
        and row.has_issue
        for row in rows
    )


def _metadata_document(metadata: Mapping[str, RepoMetadata]) -> dict[str, Any]:
    repos: dict[str, Any] = {}
    for repo, entry in metadata.items():
        repos[repo] = {
            "full_name": entry.repo,
            "stargazers_count": entry.stars,
            "license": entry.license,
            "archived": entry.archived,
            "pushed_at": entry.pushed_at,
            "description": entry.description,
            "error": entry.error,
        }
    return {"repos": repos}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--candidates",
        type=Path,
        default=DEFAULT_CANDIDATES,
        help="candidate registry JSON (default: tools/oss_candidates.json)",
    )
    parser.add_argument(
        "--metadata",
        type=Path,
        help="offline GitHub metadata snapshot; omit to fetch with gh",
    )
    parser.add_argument(
        "--write-metadata",
        type=Path,
        help="write the metadata snapshot used for this report",
    )
    parser.add_argument("--out", type=Path, help="write the report to this path")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of Markdown")
    parser.add_argument(
        "--today",
        type=date.fromisoformat,
        default=None,
        help="snapshot date for deterministic reports (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--stale-days",
        type=int,
        default=365,
        help="flag adopt/adapt candidates with no push in this many days",
    )
    parser.add_argument(
        "--fail-on-issues",
        action="store_true",
        help="exit 1 when a P0/P1 adopt/adapt row is missing, archived, stale, or has a licence issue",
    )
    args = parser.parse_args(argv)

    try:
        candidate_set = load_candidates(args.candidates)
        if args.metadata is not None:
            metadata = load_metadata(args.metadata)
            source = str(args.metadata)
        else:
            metadata = fetch_metadata(candidate_set.candidates)
            source = "gh api repos/<owner>/<repo>"
        if args.write_metadata is not None:
            args.write_metadata.write_text(
                json.dumps(_metadata_document(metadata), indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        snapshot = args.today or date.today()
        rows = build_rows(candidate_set, metadata, snapshot, args.stale_days)
        summary = summarise(rows)
        if args.json:
            output = json.dumps(
                report_json(rows, summary, snapshot, source), indent=2, sort_keys=True
            ) + "\n"
        else:
            output = render_markdown(rows, summary, snapshot, source)
        if args.out is not None:
            args.out.write_text(output, encoding="utf-8")
        else:
            sys.stdout.write(output)
        if args.fail_on_issues and _has_p0_issue(rows):
            sys.stderr.write(
                "oss landscape: P0/P1 adopt/adapt rows have issues; see the report\n"
            )
            return 1
        return 0
    except CandidateError as exc:
        sys.stderr.write(f"oss landscape: {exc}\n")
        return 2
    except OSError as exc:
        sys.stderr.write(f"oss landscape: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
