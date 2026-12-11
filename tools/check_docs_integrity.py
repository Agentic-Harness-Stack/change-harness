"""Read-only documentation integrity preflight for change-harness.

Four structural smells are easy to reintroduce and are not covered by
``tests/test_docs_layout.py`` (which owns relative Markdown link checks):

1. loose files directly under ``docs/`` (canary drills, status snapshots,
   plan.json) - a flat root that grows silently;
2. the same Markdown basename living in two docs directories (for example,
   a smoke drill kept beside a design note with the same name);
3. ``evidence`` entries in ``docs/plan.json`` that name repository paths which
   do not exist (zero tolerance since the two v0.1 retired snapshots were
   rewritten as descriptive, catalogued notes);
4. unreferenced Markdown documents (reported, not blocking - many ADRs are
   legitimately standalone).

The first three are held to a **declared baseline**. A baseline is technical
debt to shrink, not an allowlist to grow: adding a file, a duplicate name or a
dangling plan reference fails closed, and so does silently removing one (the
baseline must then be tightened in this file). This is a ratchet, not a lint.
An empty baseline for a class is the intended end state - it means the debt
was actually paid off, and any new occurrence now fails closed immediately.

This tool never writes anything and never authorizes a merge.

Usage:
    python3 tools/check_docs_integrity.py --root .
    python3 tools/check_docs_integrity.py --root . --json
    python3 tools/check_docs_integrity.py --list-baseline --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------
# Declared baseline. Every entry here is known debt or a known layout fact.
# Shrinking it is a deliberate, reviewed change; growing it is a regression.
# --------------------------------------------------------------------------

DOCS_ROOT_BASELINE: tuple[str, ...] = (
    "README.md",
    # Deliberate top-level navigation doc (glossary), linked from README.
    "glossary.md",
    "plan.json",
    "program-status.md",
    "roadmap.md",
    "status.md",
    # Deliberate task-oriented top-level navigation doc (user guide), linked
    # from both READMEs and this index.
    "user-guide.md",
)

# No Markdown basename is intentionally duplicated across docs directories.
# An empty baseline is zero tolerance: a new duplicate must be renamed.
DUPLICATE_BASENAME_BASELINE: tuple[str, ...] = ()

# plan.json "evidence" paths that do not exist on disk. The two historical
# 2026-11-22 review snapshots were rewritten in the v0.1 plan as descriptive,
# catalogued notes (see docs/reports/README.md), so this debt is now zero.
# An EMPTY baseline here means zero tolerance: any new dangling path reference
# fails closed, including "./"-prefixed and "#fragment" spellings.
PLAN_MISSING_REF_BASELINE: tuple[str, ...] = ()

BASELINE_KEYS = ("docs_root_files", "duplicate_basenames", "plan_missing_refs")

BASELINE: dict[str, tuple[str, ...]] = {
    "docs_root_files": DOCS_ROOT_BASELINE,
    "duplicate_basenames": DUPLICATE_BASENAME_BASELINE,
    "plan_missing_refs": PLAN_MISSING_REF_BASELINE,
}

_REPO_PATH = re.compile(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.*-]+)+\.[A-Za-z0-9]+$")
_SKIP_DIRS = {
    ".git", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache",
    "node_modules", ".venv", "venv",
}
_TEXT_SUFFIXES = {
    ".md", ".py", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".mjs", ".js", ".ps1", ".sh", ".txt", ".lock", ".service", ".typed",
    "",
}


def docs_root_files(root: Path) -> list[str]:
    docs = root / "docs"
    if not docs.is_dir():
        return []
    return sorted(p.name for p in docs.iterdir() if p.is_file())


def duplicate_basenames(root: Path) -> list[str]:
    docs = root / "docs"
    if not docs.is_dir():
        return []
    # A README in every directory is the intended convention, not a smell.
    generic = {"readme.md", "index.md"}
    seen: dict[str, set[str]] = {}
    for path in docs.rglob("*.md"):
        if path.is_file() and path.name.lower() not in generic:
            seen.setdefault(path.name, set()).add(
                path.parent.relative_to(docs).as_posix()
            )
    return sorted(name for name, dirs in seen.items() if len(dirs) > 1)


def _evidence_strings(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "evidence" and isinstance(value, list):
                found.extend(item for item in value if isinstance(item, str))
            else:
                found.extend(_evidence_strings(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_evidence_strings(value))
    return found


def _evidence_path(item: str) -> str | None:
    """Return a normalised repo path when an evidence string names one.

    Descriptive evidence (tags, PR numbers, retired-snapshot notes) is left
    alone. A leading ``./`` and a trailing ``#fragment`` are stripped so those
    spellings cannot smuggle a dangling path past the zero-tolerance ratchet.
    """
    candidate = item.strip()
    if candidate.startswith("http"):
        return None
    if candidate.startswith("./"):
        candidate = candidate[2:]
    candidate = candidate.split("#", 1)[0]
    if not _REPO_PATH.fullmatch(candidate):
        return None
    return candidate


def plan_missing_refs(root: Path) -> list[str]:
    plan = root / "docs" / "plan.json"
    if not plan.is_file():
        raise ValueError("docs/plan.json is missing")
    try:
        data = json.loads(plan.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("docs/plan.json is not valid JSON: %s" % exc) from exc
    # Report the original evidence string, not the normalised path, so drift
    # points straight at the line that has to be fixed in docs/plan.json.
    dangling = {
        item
        for item in _evidence_strings(data)
        if (path := _evidence_path(item)) is not None
        and not (root / path).exists()
    }
    return sorted(dangling)


def unreferenced_docs(root: Path) -> list[str]:
    """Report-only: docs whose filename appears nowhere else in text files."""
    docs = root / "docs"
    if not docs.is_dir():
        return []
    targets = sorted(
        p.relative_to(root).as_posix()
        for p in docs.rglob("*.md")
        if p.is_file() and p.name.lower() not in {"readme.md"}
    )
    chunks: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for name in filenames:
            path = Path(dirpath) / name
            if path.suffix not in _TEXT_SUFFIXES:
                continue
            try:
                chunks.append(path.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                continue
    blob = "\n".join(chunks)
    return [t for t in targets if blob.count(Path(t).name) <= 1]


def observe(root: Path) -> dict[str, list[str]]:
    return {
        "docs_root_files": docs_root_files(root),
        "duplicate_basenames": duplicate_basenames(root),
        "plan_missing_refs": plan_missing_refs(root),
    }


def diff(observed: dict[str, list[str]]) -> dict[str, dict[str, list[str]]]:
    drift: dict[str, dict[str, list[str]]] = {}
    for key in BASELINE_KEYS:
        declared = set(BASELINE[key])
        actual = set(observed[key])
        added = sorted(actual - declared)
        removed = sorted(declared - actual)
        if added or removed:
            drift[key] = {"added": added, "removed": removed}
    return drift


def build_report(root: Path) -> dict[str, object]:
    observed = observe(root)
    return {
        "root": str(root),
        "ok": not diff(observed),
        "observed": observed,
        "baseline": {key: list(BASELINE[key]) for key in BASELINE_KEYS},
        "drift": diff(observed),
        "unreferenced_docs": unreferenced_docs(root),
        "counts": {
            "docs_root_files": len(observed["docs_root_files"]),
            "duplicate_basenames": len(observed["duplicate_basenames"]),
            "plan_missing_refs": len(observed["plan_missing_refs"]),
            "unreferenced_docs": len(unreferenced_docs(root)),
        },
        "note": (
            "Baselines are technical debt to shrink, not allowlists to grow. "
            "This tool is read-only and never authorizes a merge."
        ),
    }


def human(report: dict[str, object]) -> str:
    lines = ["docs integrity: %s" % ("OK" if report["ok"] else "DRIFT")]
    counts = report["counts"]
    assert isinstance(counts, dict)
    for key in BASELINE_KEYS:
        lines.append(
            "  %-22s observed=%-3s baseline=%s"
            % (key, counts[key], len(BASELINE[key]))
        )
    lines.append(
        "  %-22s %s (report only)"
        % ("unreferenced_docs", counts["unreferenced_docs"])
    )
    drift = report["drift"]
    assert isinstance(drift, dict)
    if drift:
        lines.append("")
        lines.append("Drift detail:")
        for key, detail in sorted(drift.items()):
            lines.append("  %s:" % key)
            if detail["added"]:
                lines.append("    + added:   %s" % ", ".join(detail["added"]))
            if detail["removed"]:
                lines.append("    - removed: %s" % ", ".join(detail["removed"]))
        lines.append("")
        lines.append(
            "Fix: restore the declared layout, or deliberately tighten the "
            "baseline in tools/check_docs_integrity.py."
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only documentation integrity ratchet."
    )
    parser.add_argument("--root", default=".", help="repository tree to inspect")
    parser.add_argument("--json", action="store_true", help="emit a JSON report")
    parser.add_argument(
        "--list-baseline", action="store_true",
        help="print the declared baseline and exit (requires --json)",
    )
    args = parser.parse_args(argv)

    if args.list_baseline:
        if not args.json:
            parser.error("--list-baseline requires --json")
        print(json.dumps(
            {key: list(BASELINE[key]) for key in BASELINE_KEYS},
            indent=2, sort_keys=True,
        ))
        return 0

    root = Path(args.root).resolve()
    if not (root / "docs").is_dir():
        print("not a usable tree: %s has no docs/ directory" % root, file=sys.stderr)
        return 2
    try:
        report = build_report(root)
    except ValueError as exc:
        print("structural error: %s" % exc, file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(human(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
