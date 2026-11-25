"""Offline fake reviewer used by tests and demos.

It never calls a network or a model. It writes structured JSON findings or a
SARIF document to the path supplied by the orchestrator and prints a human
comment to stdout. The orchestrator must ignore the prose comment for
authority; only the structured file (or a structured stdout document) counts.

Environment:
    CH_REVIEW_FINDINGS_PATH   JSON findings output path
    CH_REVIEW_SARIF_PATH      SARIF output path
    CH_REVIEW_SEAT            seat name
    CH_REVIEW_PRINCIPAL       principal name
    FAKE_REVIEW_FORMAT        "json" (default) or "sarif"
    FAKE_REVIEW_VERDICT       optional APPROVE/REJECT override
    FAKE_REVIEW_SEVERITY      optional one finding severity (error/warning/note)
    FAKE_REVIEW_COMMENT       optional human comment (UX only)
    FAKE_REVIEW_EXIT          optional nonzero exit code for failure tests
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_RULE = "fake-reviewer/example"
_MESSAGE = "offline fixture finding"


def _finding(severity: str) -> dict[str, object]:
    return {
        "rule_id": _RULE,
        "severity": severity,
        "message": _MESSAGE,
        "path": "README.md",
        "line": 1,
    }


def _json_document(severity: str | None, verdict: str | None, comment: str) -> dict[str, object]:
    document: dict[str, object] = {"findings": [_finding(severity)] if severity else []}
    if verdict:
        document["verdict"] = verdict
    if comment:
        document["comment"] = comment
    return document


def _sarif_document(severity: str | None, comment: str) -> dict[str, object]:
    results: list[dict[str, object]] = []
    if severity:
        results.append(
            {
                "ruleId": _RULE,
                "level": "warning" if severity == "warning" else severity,
                "message": {"text": _MESSAGE},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": "README.md"},
                            "region": {"startLine": 1},
                        }
                    }
                ],
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {"driver": {"name": "fake-reviewer"}},
                "results": results,
                "properties": {"comment": comment},
            }
        ],
    }


def main() -> int:
    exit_code = os.environ.get("FAKE_REVIEW_EXIT", "").strip()
    if exit_code:
        print("fake reviewer failed", file=sys.stderr)
        return int(exit_code)
    severity = os.environ.get("FAKE_REVIEW_SEVERITY", "").strip() or None
    verdict = os.environ.get("FAKE_REVIEW_VERDICT", "").strip() or None
    comment = os.environ.get("FAKE_REVIEW_COMMENT", "").strip()
    output_format = os.environ.get("FAKE_REVIEW_FORMAT", "json").strip().lower()
    seat = os.environ.get("CH_REVIEW_SEAT", "unknown")
    print(f"fake reviewer {seat}: {comment or 'no comment'}")
    if output_format == "sarif":
        document = _sarif_document(severity, comment)
        target = os.environ.get("CH_REVIEW_SARIF_PATH", "").strip()
    else:
        document = _json_document(severity, verdict, comment)
        target = os.environ.get("CH_REVIEW_FINDINGS_PATH", "").strip()
    if not target:
        print(json.dumps(document, sort_keys=True))
        return 0
    Path(target).write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())