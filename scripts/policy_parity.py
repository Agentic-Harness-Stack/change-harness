"""OPA/Conftest migration parity baseline for change-harness policy classification.

This script does not replace the current classifier. It pins the observable
behaviour of ``change_harness.policy.classify`` against a deterministic corpus
so a future OPA or Conftest implementation can be compared to the same
expectations.

Expected values in the corpus are ``risk``, ``c0``, ``match`` (whether at least
one path matched a classification rule rather than the default), and the exact
``matched_paths`` list returned by the classifier.

``--opa`` and ``--conftest`` are optional, clearly labelled experimental
external hooks. They only check that an external command is available. If the
command is unavailable the script fails closed with exit code 3; it never falls
back to the built-in classifier to claim success.
"""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import sys
from pathlib import Path
from typing import Any

from change_harness.policy import PolicyError, classify, load_policy
from change_harness.verification.verify import digest

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY = REPO_ROOT / "policies" / "change-harness.policy.json"
DEFAULT_CASES = REPO_ROOT / "policies" / "parity" / "cases.json"
CORPUS_SCHEMA = "change-harness/policy-parity-cases/v0.1"
REPORT_SCHEMA = "change-harness/policy-parity-report/v0.1"
RISK_VALUES = ("R0", "R1", "R2", "R3", "C0")


class ParityError(RuntimeError):
    """A parity baseline failure that must stop the run."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _invalid(case_id: str, field: str, detail: str) -> ParityError:
    return ParityError("case-invalid", f"case {case_id!r} field {field!r} {detail}")


def _validate_case(case: Any, index: int, seen: set[str]) -> None:
    where = f"cases[{index}]"
    if not isinstance(case, dict):
        raise ParityError("case-invalid", f"{where} must be an object")
    case_id = case.get("id")
    if not isinstance(case_id, str) or not case_id:
        raise ParityError("case-invalid", f"{where}.id must be a non-empty string")
    if case_id in seen:
        raise ParityError("case-invalid", f"{where}.id duplicates {case_id!r}")
    seen.add(case_id)
    paths = case.get("paths")
    if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
        raise _invalid(case_id, "paths", "must be a list of strings")
    expected = case.get("expected")
    if not isinstance(expected, dict):
        raise _invalid(case_id, "expected", "must be an object")
    if expected.get("risk") not in RISK_VALUES:
        raise _invalid(case_id, "expected.risk", f"must be one of {list(RISK_VALUES)}")
    for field in ("c0", "match"):
        if not isinstance(expected.get(field), bool):
            raise _invalid(case_id, f"expected.{field}", "must be a boolean")
    matched = expected.get("matched_paths")
    if not isinstance(matched, list) or not all(isinstance(item, str) for item in matched):
        raise _invalid(case_id, "expected.matched_paths", "must be a list of strings")


def validate_corpus(corpus: Any) -> None:
    """Reject malformed corpora instead of silently scoring zero cases."""
    if not isinstance(corpus, dict):
        raise ParityError("corpus-invalid", "corpus root must be an object")
    if corpus.get("schema") != CORPUS_SCHEMA:
        raise ParityError("corpus-schema", f"corpus schema must be {CORPUS_SCHEMA!r}")
    cases = corpus.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ParityError("corpus-cases", "corpus cases must be a non-empty list")
    seen: set[str] = set()
    for index, case in enumerate(cases):
        _validate_case(case, index, seen)


def load_corpus(path: Path | str) -> dict[str, Any]:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError as exc:
        raise ParityError("corpus-missing", f"corpus not found: {path}") from exc
    except OSError as exc:
        raise ParityError("corpus-unreadable", f"cannot read corpus {path}: {exc}") from exc
    try:
        corpus = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParityError("corpus-invalid-json", f"corpus is not valid JSON: {exc}") from exc
    validate_corpus(corpus)
    return corpus


_C0_PATTERN_KEYS = ("c0", "protected_paths", "truth_paths")


def c0_patterns(policy: dict[str, Any]) -> list[str]:
    """Every pattern the policy files under C0, in declaration order.

    Mirrors ``change_harness.policy._c0_patterns``; duplicated on purpose so a
    change to that private helper cannot make the corpus's own coverage check
    quietly stop looking at a key.
    """
    patterns: list[str] = []
    for key in _C0_PATTERN_KEYS:
        value = policy.get(key) or []
        if isinstance(value, (list, tuple)):
            patterns.extend(str(item) for item in value)
    return patterns


def sample_path(pattern: str) -> str | None:
    """A concrete path the C0 glob matches, or ``None`` when none can be built.

    `**` becomes one directory, a single `*` becomes one extra character and a
    trailing `/` becomes a prefix, which is how the classifier reads a bare
    directory entry. An extension is kept so `**/*.md` samples a `.md` file.
    """
    text = pattern.strip()
    if not text:
        return None
    text = text.rstrip("/") + "/**" if text.endswith("/") else text
    out: list[str] = []
    depth = 0
    index = 0
    while index < len(text):
        if text.startswith("**/", index):
            out.append(f"s{depth}")
            depth += 1
            index += 3
            continue
        if text.startswith("**", index):
            out.append(f"s{depth}")
            depth += 1
            index += 2
            continue
        if text[index] == "*":
            out.append("x")
            index += 1
            continue
        out.append(text[index])
        index += 1
    sample = "".join(out)
    return sample or None


def matched_by(path: str, patterns: list[str]) -> list[str]:
    """The patterns that name ``path``.

    This is the rule level, not the outcome level. It deliberately does NOT
    call ``classify``: "the path is C0" is not evidence that the C0 entry is
    what made it C0. This repository's policy sets ``default_risk`` to C0, so a
    path whose explicit entry was deleted classifies C0 anyway, by falling
    through to the fail-closed default - a check built on the outcome would
    report every demotion as healthy.
    """
    from change_harness.policy import _matches

    return [pattern for pattern in patterns if _matches(path, [pattern])]


def observe(paths: list[str], policy: dict[str, Any]) -> dict[str, Any]:
    result = classify(paths, policy)
    matched = list(result["matched_paths"])
    return {
        "risk": result["risk"],
        "c0": result["c0"],
        "match": bool(matched),
        "matched_paths": matched,
    }


def diff_case(case: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any] | None:
    expected = case["expected"]
    observed = observe(case["paths"], policy)
    diffs = [
        {"field": field, "expected": expected[field], "observed": observed[field]}
        for field in ("risk", "c0", "match", "matched_paths")
        if expected[field] != observed[field]
    ]
    if not diffs:
        return None
    return {
        "id": case["id"],
        "description": case.get("description", ""),
        "paths": list(case["paths"]),
        "expected": expected,
        "observed": observed,
        "diff": diffs,
    }


def run_corpus(corpus: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    validate_corpus(corpus)
    failures = [
        failure
        for case in corpus["cases"]
        if (failure := diff_case(case, policy)) is not None
    ]
    total = len(corpus["cases"])
    return {
        "schema": REPORT_SCHEMA,
        "ok": not failures,
        "cases": total,
        "passed": total - len(failures),
        "failed": len(failures),
        "profile": policy.get("profile"),
        "default_risk": policy.get("default_risk"),
        "risk_ceiling": policy.get("risk_ceiling"),
        "policy_digest": digest(policy),
        "failures": failures,
    }


def _split_command(command: str) -> list[str]:
    if sys.platform == "win32":
        tokens = shlex.split(command, posix=False)
        return [
            token[1:-1]
            if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'"
            else token
            for token in tokens
        ]
    return shlex.split(command)


def probe_external(tool: str, command: str) -> dict[str, Any]:
    """Check an experimental external command; never fall back to the classifier."""
    argv = _split_command(command)
    if not argv:
        raise ParityError("external-unavailable", f"{tool} command is empty")
    candidate = Path(argv[0])
    resolved = str(candidate) if candidate.is_file() else shutil.which(argv[0])
    if resolved is None:
        raise ParityError("external-unavailable", f"{tool} executable not found: {argv[0]}")
    return {
        "tool": tool,
        "command": command,
        "argv": argv,
        "executable": resolved,
        "available": True,
        "experimental": True,
        "authoritative": False,
        "note": (
            "Experimental external hook only. It is not run as a fallback and is not "
            "parity evidence; change_harness.policy.classify remains authoritative."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="policy-parity",
        description=(
            "Pin change_harness.policy.classify against the OPA/Conftest migration "
            "parity corpus. This is a baseline only and does not replace the "
            "current classifier."
        ),
        epilog=(
            "Exit codes: 0 parity, 1 mismatch, 2 invalid corpus/policy, "
            "3 external hook unavailable. --opa/--conftest are experimental "
            "external hooks and fail closed instead of falling back."
        ),
    )
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument(
        "--opa",
        metavar="COMMAND",
        help="EXPERIMENTAL external OPA command availability hook; fail closed if missing",
    )
    parser.add_argument(
        "--conftest",
        metavar="COMMAND",
        help="EXPERIMENTAL external Conftest command availability hook; fail closed if missing",
    )
    args = parser.parse_args(argv)

    try:
        if args.opa and args.conftest:
            raise ParityError(
                "external-conflict",
                "choose at most one external hook: --opa or --conftest",
            )
        hook = None
        if args.opa:
            hook = probe_external("opa", args.opa)
        elif args.conftest:
            hook = probe_external("conftest", args.conftest)
        corpus = load_corpus(args.cases)
        policy = load_policy(args.policy)
        report = run_corpus(corpus, policy)
    except ParityError as exc:
        print(
            json.dumps(
                {"ok": False, "error": {"code": exc.code, "message": exc.message}},
                indent=2,
                sort_keys=True,
            )
        )
        print(f"policy-parity: {exc.code}: {exc.message}", file=sys.stderr)
        return 3 if exc.code.startswith("external") else 2
    except PolicyError as exc:
        print(
            json.dumps(
                {"ok": False, "error": {"code": "policy-invalid", "message": str(exc)}},
                indent=2,
                sort_keys=True,
            )
        )
        print(f"policy-parity: policy-invalid: {exc}", file=sys.stderr)
        return 2

    report["cases_path"] = str(args.cases)
    report["policy_path"] = str(args.policy)
    if hook is not None:
        report["external_hook"] = hook
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
