#!/usr/bin/env python3
"""Run the OPA shadow policy against the pinned parity corpus.

This is a read-only parity check. It never becomes the admission authority.
The Python classifier in ``src/change_harness/policy/policy.py`` remains the gate until
the OPA bundle is signed, pinned, and deliberately switched.

Examples::

    python3 tools/opa_shadow.py --opa /tmp/opa
    python3 tools/opa_shadow.py --opa /tmp/opa --json
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

try:
    from change_harness import policy as python_policy
except ModuleNotFoundError:  # pragma: no cover - source-tree fallback
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from change_harness import policy as python_policy

python_classify = python_policy.classify

DEFAULT_POLICY = Path(__file__).resolve().parents[1] / "policies" / "change-harness.policy.json"
DEFAULT_CORPUS = Path(__file__).resolve().parents[1] / "policies" / "parity" / "cases.json"
DEFAULT_REGO = Path(__file__).resolve().parents[1] / "policies" / "parity" / "policy.rego"
REPORT_SCHEMA = "change-harness/opa-shadow-report/v0.1"
CORPUS_SCHEMA = "change-harness/policy-parity-cases/v0.1"
RISK_VALUES = ("R0", "R1", "R2", "R3", "C0")


class ShadowError(RuntimeError):
    """A parity run could not be completed."""


@dataclass(frozen=True)
class CaseResult:
    id: str
    passed: bool
    expected: Mapping[str, Any]
    actual: Mapping[str, Any]
    python: Mapping[str, Any] | None = None
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "passed": self.passed,
            "expected": dict(self.expected),
            "actual": dict(self.actual),
            "python": dict(self.python) if self.python is not None else None,
            "error": self.error,
        }


def _load_json(path: Path, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ShadowError(f"cannot read {label} {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ShadowError(f"{label} {path} is not valid JSON: {exc}") from exc


def load_corpus(path: Path) -> dict[str, Any]:
    corpus = _load_json(path, "corpus")
    if not isinstance(corpus, dict) or corpus.get("schema") != CORPUS_SCHEMA:
        raise ShadowError(f"corpus schema must be {CORPUS_SCHEMA}")
    cases = corpus.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ShadowError("corpus cases must be a non-empty list")
    seen: set[str] = set()
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            raise ShadowError(f"cases[{index}] must be an object")
        identifier = case.get("id")
        if not isinstance(identifier, str) or not identifier:
            raise ShadowError(f"cases[{index}].id must be a non-empty string")
        if identifier in seen:
            raise ShadowError(f"duplicate case id: {identifier}")
        seen.add(identifier)
        paths = case.get("paths")
        if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
            raise ShadowError(f"case {identifier}: paths must be a list of strings")
        expected = case.get("expected")
        if not isinstance(expected, dict):
            raise ShadowError(f"case {identifier}: expected must be an object")
        if expected.get("risk") not in RISK_VALUES:
            raise ShadowError(f"case {identifier}: expected.risk is invalid")
        if not isinstance(expected.get("c0"), bool) or not isinstance(expected.get("match"), bool):
            raise ShadowError(f"case {identifier}: expected.c0/match must be booleans")
        matched = expected.get("matched_paths")
        if not isinstance(matched, list) or not all(isinstance(item, str) for item in matched):
            raise ShadowError(f"case {identifier}: expected.matched_paths must be strings")
    return corpus


def load_policy(path: Path) -> dict[str, Any]:
    raw = _load_json(path, "policy")
    if not isinstance(raw, dict):
        raise ShadowError("policy must be a JSON object")
    try:
        policy = python_policy.load_policy(path)
    except Exception as exc:  # noqa: BLE001 - policy loader errors are data
        raise ShadowError(f"cannot resolve policy {path}: {exc}") from exc
    for unsupported in ("packages", "risk_overrides"):
        if policy.get(unsupported):
            raise ShadowError(
                f"policy uses {unsupported!r}, which the shadow Rego does not model yet"
            )
    return policy


def run_opa(
    opa: str,
    rego: Path,
    payload: Mapping[str, Any],
    bundle: Path | None = None,
    timeout: int = 30,
) -> Mapping[str, Any]:
    source = ["-b", str(bundle)] if bundle is not None else ["-d", str(rego)]
    completed = subprocess.run(
        [opa, "eval", *source, "-I", "-f", "json", "data.change_harness.policy.decision"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout or "opa eval failed").strip()
        raise ShadowError(message.splitlines()[0][:500])
    try:
        document = json.loads(completed.stdout)
        return document["result"][0]["expressions"][0]["value"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ShadowError(f"opa eval returned an unexpected document: {exc}") from exc


def compare(expected: Mapping[str, Any], actual: Mapping[str, Any]) -> bool:
    return (
        actual.get("risk") == expected.get("risk")
        and actual.get("c0") == expected.get("c0")
        and actual.get("matched_paths") == expected.get("matched_paths")
    )


def evaluate(
    cases: Sequence[Mapping[str, Any]],
    policy: Mapping[str, Any],
    opa: str,
    rego: Path,
    bundle: Path | None = None,
    python_parity: bool = True,
    python_decider: Callable[[list[str], Mapping[str, Any]], Mapping[str, Any]] | None = None,
) -> list[CaseResult]:
    results: list[CaseResult] = []
    decider = python_decider or python_classify
    for case in cases:
        expected = dict(case["expected"])
        python_result: Mapping[str, Any] | None = None
        try:
            if python_parity:
                python_result = decider(list(case["paths"]), policy)
            actual = run_opa(opa, rego, {"paths": case["paths"], "policy": policy}, bundle)
            passed = compare(expected, actual)
            if python_parity and python_result is not None:
                passed = passed and compare(expected, python_result)
            results.append(
                CaseResult(
                    id=str(case["id"]),
                    passed=passed,
                    expected=expected,
                    actual=actual,
                    python=python_result,
                )
            )
        except (ShadowError, subprocess.SubprocessError, Exception) as exc:
            results.append(
                CaseResult(
                    id=str(case["id"]),
                    passed=False,
                    expected=expected,
                    actual={},
                    python=python_result,
                    error=str(exc),
                )
            )
    return results


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render_markdown(results: Sequence[CaseResult]) -> str:
    passed = sum(1 for result in results if result.passed)
    lines = [
        "# OPA shadow parity",
        "",
        f"- Cases: {len(results)}",
        f"- Passed: {passed}",
        f"- Failed: {len(results) - passed}",
        "",
    ]
    if passed != len(results):
        lines.extend(
            [
                "| Case | Risk | C0 | Matched paths | Error |",
                "|---|---|---|---|---|",
            ]
        )
        for result in results:
            if result.passed:
                continue
            actual = result.actual
            lines.append(
                "| {id} | {risk} | {c0} | {matched} | {error} |".format(
                    id=_cell(result.id),
                    risk=_cell(actual.get("risk", "-")),
                    c0=_cell(actual.get("c0", "-")),
                    matched=_cell(", ".join(actual.get("matched_paths", [])) or "-"),
                    error=_cell(result.error or "mismatch"),
                )
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def report_json(results: Sequence[CaseResult]) -> dict[str, Any]:
    passed = sum(1 for result in results if result.passed)
    return {
        "schema": REPORT_SCHEMA,
        "cases": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "results": [result.as_dict() for result in results],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opa", default="opa", help="OPA binary (default: opa)")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--rego", type=Path, default=DEFAULT_REGO)
    parser.add_argument("--bundle", type=Path, help="evaluate a built OPA bundle instead of the Rego source")
    parser.add_argument(
        "--no-python-parity",
        action="store_true",
        help="compare only against the corpus, not the Python authority",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)

    try:
        if shutil.which(args.opa) is None and not Path(args.opa).is_file():
            raise ShadowError(f"OPA binary not found: {args.opa}")
        corpus = load_corpus(args.corpus)
        policy = load_policy(args.policy)
        results = evaluate(
            corpus["cases"],
            policy,
            args.opa,
            args.rego,
            args.bundle,
            python_parity=not args.no_python_parity,
        )
        output = (
            json.dumps(report_json(results), indent=2, sort_keys=True) + "\n"
            if args.json
            else render_markdown(results)
        )
        if args.out is not None:
            args.out.write_text(output, encoding="utf-8")
        else:
            sys.stdout.write(output)
        return 0 if all(result.passed for result in results) else 1
    except ShadowError as exc:
        sys.stderr.write(f"opa shadow: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
