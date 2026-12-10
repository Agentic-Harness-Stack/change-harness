"""Build a verification report from a profile and trusted-test evidence.

The command is intentionally passive: it never executes a profile phase and
never imports or executes pull-request code.  Phase results are supplied as
explicit ``--phase-result name=passed|failed`` arguments, except for the
``tests`` phase, whose result is derived from trusted-test evidence.  A missing
result fails closed, and the report can never authorize a merge.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness.verification import PhaseResult, evaluate, load_profile, plan
from change_harness.verification.verification_report import (
    REPORT_SCHEMA,
    load_report,
    profile_digest,
    validate_report,
    verify_report_signature,
)

SCHEMA = REPORT_SCHEMA
OUTCOMES = ("passed", "failed")


class ReportError(ValueError):
    """Raised when report arguments or a profile cannot produce a report."""


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReportError(f"{name} must be a non-empty string")
    return value


def parse_phase_result(value: str) -> tuple[str, bool]:
    """Parse ``name=passed`` or ``name=failed`` into a phase result pair."""

    name, sep, outcome = value.partition("=")
    if not sep:
        raise ReportError(f"phase result must use name=passed|failed: {value!r}")
    if not name.strip() or name != name.strip():
        raise ReportError(f"phase result has an invalid name: {value!r}")
    if outcome not in OUTCOMES:
        raise ReportError(f"phase result outcome must be passed or failed: {value!r}")
    return name, outcome == "passed"


def _string_list(tests: Mapping[str, Any], key: str) -> tuple[list[str] | None, str | None]:
    if key not in tests:
        return None, None
    value = tests[key]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None, f"trusted tests {key} must be a list of strings"
    return list(value), None


def _dedupe(reasons: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for reason in reasons:
        if reason not in seen:
            seen.add(reason)
            unique.append(reason)
    return unique


def map_trusted_tests(
    payload: object,
    *,
    base: str,
    head: str,
) -> PhaseResult:
    """Derive the ``tests`` phase result from trusted-test evidence.

    The phase passes only when the evidence reports zero failures, at least one
    collected test, zero skipped tests, and no missing or unexpected test IDs.
    Malformed or incomplete evidence fails closed.  Base/head binding is checked
    when the evidence carries it.
    """

    if not isinstance(payload, dict):
        return PhaseResult("tests", False, "trusted test evidence must be a JSON object")

    if "tests" in payload:
        tests = payload["tests"]
        if not isinstance(tests, dict):
            return PhaseResult("tests", False, "trusted test evidence tests block must be an object")
    else:
        tests = payload

    reasons: list[str] = []
    for key, expected in (("base_sha", base), ("head_sha", head)):
        if key in payload and payload[key] != expected:
            reasons.append(f"trusted test evidence {key} does not match the report binding")

    counts: dict[str, int] = {}
    for key in ("failed", "collected", "skipped"):
        if key not in tests:
            reasons.append(f"trusted test evidence is missing {key}")
            continue
        value = tests[key]
        if isinstance(value, bool) or not isinstance(value, int):
            reasons.append(f"trusted test evidence {key} must be an integer")
            continue
        counts[key] = value

    if "failed" in counts and counts["failed"] != 0:
        reasons.append(f"trusted tests reported {counts['failed']} failure(s)")
    if "collected" in counts and counts["collected"] <= 0:
        reasons.append("trusted tests collected no tests")
    # `skipped` and `skipped_ids` must agree; either one showing work is enough
    # to fail, and disagreement fails on its own. Reading the count alone is how
    # a bundle with `skipped: 0` next to 27 skipped ids was reported green.
    skipped_ids, skipped_error = _string_list(tests, "skipped_ids")
    if skipped_error is not None:
        reasons.append(skipped_error)
    elif skipped_ids:
        reasons.append(
            "trusted tests skipped cases: " + ", ".join(skipped_ids)
        )
    if "skipped" in counts and skipped_ids is not None and counts["skipped"] != len(skipped_ids):
        reasons.append(
            "trusted tests skipped count does not match skipped_ids "
            f"({counts['skipped']} vs {len(skipped_ids)})"
        )
    if "skipped" in counts and counts["skipped"] != 0 and not skipped_ids:
        reasons.append(f"trusted tests skipped {counts['skipped']} test(s)")

    missing_ids, missing_error = _string_list(tests, "missing_ids")
    if missing_error is not None:
        reasons.append(missing_error)
    elif missing_ids:
        reasons.append("trusted tests reported missing_ids: " + ", ".join(missing_ids))

    unexpected_ids, unexpected_error = _string_list(tests, "unexpected_ids")
    if unexpected_error is not None:
        reasons.append(unexpected_error)
    elif unexpected_ids:
        reasons.append("trusted tests reported unexpected_ids: " + ", ".join(unexpected_ids))

    expected_ids, expected_error = _string_list(tests, "expected_ids")
    if expected_error is not None:
        reasons.append(expected_error)
    actual_ids, actual_error = _string_list(tests, "actual_ids")
    if actual_error is not None:
        reasons.append(actual_error)
    if expected_ids is not None and actual_ids is not None:
        computed_missing = sorted(set(expected_ids) - set(actual_ids))
        computed_unexpected = sorted(set(actual_ids) - set(expected_ids))
        if computed_missing:
            reasons.append("trusted tests missing expected ids: " + ", ".join(computed_missing))
        if computed_unexpected:
            reasons.append("trusted tests reported unexpected_ids: " + ", ".join(computed_unexpected))

    reasons = _dedupe(reasons)
    if reasons:
        return PhaseResult("tests", False, "; ".join(reasons))
    return PhaseResult("tests", True)


def _load_profile(profile_path: Path | str):
    try:
        return load_profile(profile_path)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise ReportError(f"cannot load verification profile: {exc}") from exc


def build_report(
    *,
    profile_path: Path | str,
    cadence: str,
    risk: str,
    trusted_tests_path: Path | str,
    base: str,
    head: str,
    tree: str,
    artifact_digest: str,
    phase_results: Mapping[str, bool] | None = None,
) -> dict[str, Any]:
    """Build a deterministic, non-authorizing verification report."""

    base = _text(base, "base")
    head = _text(head, "head")
    tree = _text(tree, "tree")
    artifact_digest = _text(artifact_digest, "artifact-digest")

    profile = _load_profile(profile_path)
    try:
        planned = plan(profile, cadence, risk)
    except ValueError as exc:
        raise ReportError(str(exc)) from exc

    provided = dict(phase_results or {})
    for name in provided:
        if name not in profile.phases:
            raise ReportError(f"phase result references an unknown phase: {name}")
        if name == "tests":
            raise ReportError("the tests phase result must come from --trusted-tests")

    results: dict[str, PhaseResult] = {}
    if "tests" in planned.selected:
        try:
            raw = Path(trusted_tests_path).read_text(encoding="utf-8-sig")
            trusted = json.loads(raw)
        except (OSError, ValueError) as exc:
            results["tests"] = PhaseResult(
                "tests", False, f"trusted test evidence is invalid: {exc}"
            )
        else:
            results["tests"] = map_trusted_tests(trusted, base=base, head=head)

    for name, passed in provided.items():
        if name in planned.selected:
            results[name] = PhaseResult(name=name, passed=passed)

    report = evaluate(profile, planned, results)
    report["profile"] = profile.project
    report["profile_digest"] = profile_digest(profile)
    report["base"] = base
    report["head"] = head
    report["tree"] = tree
    report["base_sha"] = base
    report["head_sha"] = head
    report["tree_sha"] = tree
    report["artifact_digest"] = artifact_digest
    report["phase_results"] = {
        name: {"passed": result.passed, "detail": result.detail}
        for name, result in results.items()
        if name in planned.selected
    }
    report["authorizes_merge"] = False
    return report


def write_report(out: Path | str, report: Mapping[str, Any]) -> None:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="verification-report")
    parser.add_argument("--verify", action="store_true", help="validate a report instead of building one")
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--cadence", required=True)
    parser.add_argument("--risk", required=True)
    parser.add_argument("--trusted-tests", type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--artifact-digest")
    parser.add_argument("--phase-result", action="append", default=[], metavar="NAME=passed|failed")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--report", type=Path, help="report to validate with --verify")
    parser.add_argument("--require-artifact-digest", action="store_true")
    parser.add_argument("--require-signature", action="store_true")
    parser.add_argument("--signature-bundle", type=Path)
    parser.add_argument("--public-key", type=Path)
    parser.add_argument("--public-key-digest")
    parser.add_argument("--cosign", default="cosign")
    return parser


def _verify(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.report is None:
        parser.error("--report is required with --verify")
    report, errors = load_report(args.report)
    if report is not None:
        try:
            profile = _load_profile(args.profile)
        except ReportError as exc:
            errors.append(str(exc))
        else:
            errors.extend(
                validate_report(
                    report,
                    profile=profile,
                    cadence=args.cadence,
                    risk=args.risk,
                    base=args.base,
                    head=args.head,
                    tree=args.tree,
                    artifact_digest=args.artifact_digest,
                    require_artifact_digest=args.require_artifact_digest,
                )
            )
            if args.require_signature or args.signature_bundle:
                errors.extend(
                    verify_report_signature(
                        args.report,
                        signature_bundle=args.signature_bundle,
                        public_key=args.public_key,
                        public_key_digest=args.public_key_digest,
                        cosign=args.cosign,
                    )
                )
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2, sort_keys=True))
        return 1
    print(json.dumps({"ok": True, "report": str(args.report)}, indent=2, sort_keys=True))
    return 0


def _build(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.trusted_tests is None:
        parser.error("--trusted-tests is required")
    if args.artifact_digest is None:
        parser.error("--artifact-digest is required")
    if args.out is None:
        parser.error("--out is required")

    phase_results: dict[str, bool] = {}
    try:
        for value in args.phase_result:
            name, passed = parse_phase_result(value)
            if name in phase_results:
                raise ReportError(f"duplicate phase result: {name}")
            phase_results[name] = passed
        report = build_report(
            profile_path=args.profile,
            cadence=args.cadence,
            risk=args.risk,
            trusted_tests_path=args.trusted_tests,
            base=args.base,
            head=args.head,
            tree=args.tree,
            artifact_digest=args.artifact_digest,
            phase_results=phase_results,
        )
        write_report(args.out, report)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2

    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.verify:
        return _verify(args, parser)
    return _build(args, parser)


if __name__ == "__main__":
    raise SystemExit(main())