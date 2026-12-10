#!/usr/bin/env python3
"""Offline validation for the PPTForge Phase B R2 deployment kit.

The validator reads only files in this directory (plus the shipped universal
policy), never calls the network, never reads key material, and never applies a
ruleset. It fails closed on:

* secret-shaped values or secret-named fields;
* a policy ceiling other than R2;
* an accidental effective R3 path;
* a lowering override that is not declared in ``demotions``;
* a caller that is not pinned to the recorded full 40-character harness SHA,
  has write permissions, or declares a secret;
* a ruleset plan with guessed App IDs or a guessed base-ref check name;
* a reviewer plan that is not three seats, does not have exactly one WorkBuddy
  seat plus two independent seats, or carries key/token material.

Pass ``--allow-r3`` only when the deployment has an explicit, reviewed R3
request. Without it, any R3 value or effective R3 path is a failure.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterator

try:
    import yaml
except ImportError:  # pragma: no cover - the test extra installs PyYAML.
    yaml = None

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

POLICY = HERE / "consumer.policy.json"
CALLER = HERE / "base-ref-caller.yml"
RULESET = HERE / "ruleset-plan.json"
REVIEWERS = HERE / "reviewer-plan.example.json"
README = HERE / "README.md"

AUDITED_MAIN_SHA = "eddc44e128dff17d5c0395ea603ee2ae1fea2a2d"
BASE_REF_PLACEHOLDER = "DEPLOYMENT_INPUT_BASE_REF_OBSERVED_CHECK_NAME"
APP_ID_PLACEHOLDER = "DEPLOYMENT_INPUT_ADJUDICATOR_APP_ID"
QUALITY_CHECKS = ("quality (3.11)", "quality (3.12)", "quality (3.13)")
VERDICT_CHECK = "change-harness/verdict"
ROOT_APPROVAL_CHECK = "change-harness/root-approval"
CANONICAL_SEATS = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")
UNIVERSAL_R3 = (
    "README.md",
    "docs/design/**",
    "docs/reviews/**",
    "docs/status.md",
    "docs/plan.json",
    "docs/roadmap.md",
)
C0_PATHS = (
    ".github/workflows/**",
    "root/**",
    "policies/**",
    "ops/**",
)
SECRET_TEXT_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
)
SECRET_KEY_MARKERS = (
    "private_key",
    "private-key",
    "privatekey",
    "api_key",
    "api-key",
    "apikey",
    "token",
    "password",
    "secret",
    "credential",
)
FORBIDDEN_REVIEWER_FIELDS = frozenset(
    {
        "key",
        "key_id",
        "public_key",
        "private_key",
        "token",
        "password",
        "secret",
        "api_key",
        "credential",
    }
)
APP_ID_FIELDS = frozenset({"app_id", "integration_id", "installation_id"})


class ValidationError(RuntimeError):
    """A kit file violates the R2 deployment contract."""


def _fail(message: str) -> None:
    raise ValidationError(message)


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        _fail(f"cannot read {path.name}: {exc.__class__.__name__}")


def _json(path: Path) -> dict[str, Any]:
    try:
        document = json.loads(_text(path))
    except json.JSONDecodeError as exc:
        _fail(f"{path.name} is not valid JSON: {exc.msg} at line {exc.lineno}")
    if not isinstance(document, dict):
        _fail(f"{path.name} must be a JSON object")
    return document


def _yaml(path: Path) -> dict[str, Any]:
    if yaml is None:
        _fail("PyYAML is required to validate base-ref-caller.yml")
    try:
        document = yaml.safe_load(_text(path))
    except yaml.YAMLError as exc:
        _fail(f"{path.name} is not valid YAML: {exc}")
    if not isinstance(document, dict):
        _fail(f"{path.name} must be a YAML mapping")
    return document


def _walk(value: Any, path: str = "document") -> Iterator[tuple[str, Any, Any]]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key), item, f"{path}.{key}"
            yield from _walk(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk(item, f"{path}[{index}]")


def _scan_secret_shapes(label: str, text: str) -> None:
    for pattern in SECRET_TEXT_PATTERNS:
        match = pattern.search(text)
        if match is not None:
            _fail(f"{label} contains secret-shaped text ({pattern.pattern})")


def _scan_secret_fields(label: str, document: dict[str, Any]) -> None:
    for key, value, where in _walk(document):
        lower = key.lower()
        if any(marker in lower for marker in SECRET_KEY_MARKERS):
            if value not in (None, "") and not (
                isinstance(value, str) and value.startswith("DEPLOYMENT_INPUT_")
            ):
                _fail(f"{label} has a secret-named field at {where}")
        if lower in APP_ID_FIELDS and not (
            isinstance(value, str) and value.startswith("DEPLOYMENT_INPUT_")
        ):
            _fail(f"{label} must not contain a live App id at {where}")


def _scan_directory() -> None:
    for path in sorted(HERE.rglob("*")):
        if (
            not path.is_file()
            or path.resolve() == Path(__file__).resolve()
            or "__pycache__" in path.parts
            or path.suffix.lower() == ".pyc"
        ):
            continue
        if path.suffix.lower() in {".pem", ".key", ".p12", ".pfx"}:
            _fail(f"{path.name} looks like key material")
        if path.name == ".env" or path.name.startswith(".env."):
            _fail(f"{path.name} looks like an environment secret file")
        text = _text(path)
        _scan_secret_shapes(path.name, text)
        placeholder_marker = "REPLACE" + "_WITH"
        if placeholder_marker in text:
            _fail(f"{path.name} still contains a {placeholder_marker} placeholder")


def _probe(pattern: str) -> str:
    if pattern.endswith("/**"):
        return pattern[:-3] + "/probe.txt"
    return pattern


def _validate_policy(allow_r3: bool) -> None:
    from change_harness.policy import RISK_RANK, classify, load_policy

    overlay = _json(POLICY)
    if overlay.get("schema") != "change-harness/policy-overlay/v0.1":
        _fail("consumer.policy.json must declare the policy-overlay schema")
    if overlay.get("extends") != "universal":
        _fail("consumer.policy.json must extend universal")
    if overlay.get("default_risk") != "C0":
        _fail("consumer.policy.json must keep default_risk C0")
    if overlay.get("risk_ceiling") != "R2":
        _fail("consumer.policy.json must declare risk_ceiling R2")
    if not allow_r3 and overlay.get("r3"):
        _fail("consumer.policy.json must not add an r3 list in the R2 kit")

    c0 = overlay.get("c0")
    if not isinstance(c0, list) or not all(isinstance(item, str) for item in c0):
        _fail("consumer.policy.json c0 must be a list of strings")
    for path in C0_PATHS:
        if path not in c0:
            _fail(f"consumer.policy.json must name {path} in c0")

    overrides = overlay.get("risk_overrides")
    if not isinstance(overrides, dict):
        _fail("consumer.policy.json risk_overrides must be an object")
    demotions = overlay.get("demotions")
    if not isinstance(demotions, list) or not all(isinstance(item, str) for item in demotions):
        _fail("consumer.policy.json demotions must be a list of strings")

    universal = load_policy(REPO / "policies" / "universal.policy.json")
    merged = load_policy(POLICY)
    if merged.get("risk_ceiling") != "R2":
        _fail("merged policy ceiling is not R2")
    if merged.get("default_risk") != "C0":
        _fail("merged policy default_risk is not C0")

    expected = {
        "src/pptforge/app.py": "R2",
        "tests/test_app.py": "R1",
        ".github/workflows/ci.yml": "C0",
        "root/authority.yaml": "C0",
        "policies/consumer.policy.json": "C0",
        "ops/deploy.sh": "C0",
        "unknown/path.bin": "C0",
        "README.md": "R0",
        "docs/design/example.md": "R0",
        "docs/reviews/example.md": "R0",
        "docs/status.md": "R0",
        "docs/plan.json": "R0",
        "docs/roadmap.md": "R0",
    }
    for path, want in expected.items():
        got = classify([path], merged)["risk"]
        if got != want:
            _fail(f"merged policy classifies {path} as {got}, expected {want}")

    for pattern, risk in overrides.items():
        if not isinstance(risk, str) or risk not in RISK_RANK:
            _fail(f"risk_overrides[{pattern}] is not a risk label")
        if not allow_r3 and risk == "R3":
            _fail(f"risk_overrides[{pattern}] is an accidental R3 override")
        sample = _probe(str(pattern))
        base = classify([sample], universal)
        effective = classify([sample], merged)["risk"]
        if RISK_RANK[effective] < RISK_RANK[base["risk"]]:
            # default_risk C0 is a fallback, not a listed statement. A path the
            # base actually names must be explicitly demoted.
            if base["matched_paths"]:
                key = f"risk_overrides[{pattern}]"
                if key not in demotions:
                    _fail(f"{pattern} lowers a base path without {key} in demotions")
        if not allow_r3 and effective == "R3":
            _fail(f"{pattern} still classifies its probe as R3")

    for pattern in UNIVERSAL_R3:
        if pattern not in overrides:
            _fail(f"universal R3 entry {pattern} is not explicitly overridden")
        if f"risk_overrides[{pattern}]" not in demotions:
            _fail(f"universal R3 entry {pattern} is not explicitly demoted")
        effective = classify([_probe(pattern)], merged)["risk"]
        if not allow_r3 and effective == "R3":
            _fail(f"universal R3 entry {pattern} is still R3")

    for key in demotions:
        if not key.startswith("risk_overrides[") or not key.endswith("]"):
            _fail(f"demotion {key!r} is not a risk_overrides demotion")
        pattern = key[len("risk_overrides[") : -1]
        if pattern not in overrides:
            _fail(f"demotion {key!r} has no matching risk_overrides entry")

    if not allow_r3:
        for path in UNIVERSAL_R3:
            if classify([_probe(path)], merged)["risk"] == "R3":
                _fail(f"effective R3 path remains: {path}")


def _validate_caller(expected_sha: str) -> None:
    document = _yaml(CALLER)
    _scan_secret_fields(CALLER.name, document)

    events = document.get("on")
    if events is None:
        events = document.get(True)
    if not isinstance(events, dict) or "pull_request_target" not in events:
        _fail("base-ref-caller.yml must use pull_request_target")

    permissions = document.get("permissions")
    if permissions != {"contents": "read"}:
        _fail("base-ref-caller.yml permissions must be exactly contents: read")

    jobs = document.get("jobs")
    if not isinstance(jobs, dict) or "base-ref" not in jobs:
        _fail("base-ref-caller.yml must define the base-ref job")
    job = jobs["base-ref"]
    if not isinstance(job, dict):
        _fail("base-ref-caller.yml base-ref job must be a mapping")

    uses = job.get("uses")
    if not isinstance(uses, str):
        _fail("base-ref-caller.yml base-ref job must have a uses line")
    match = re.fullmatch(
        r"Agentic-Harness-Stack/change-harness/\.github/workflows/base-ref\.yml@([0-9a-f]{40})",
        uses,
    )
    if match is None:
        _fail("base-ref-caller.yml must pin the reusable workflow to a full SHA")
    if match.group(1) != expected_sha:
        _fail(f"base-ref-caller.yml pin does not match the recorded audited SHA {expected_sha}")

    inputs = job.get("with")
    if not isinstance(inputs, dict):
        _fail("base-ref-caller.yml base-ref job must pass with: inputs")
    expected_inputs = {
        "base-ref": "${{ github.event.pull_request.base.sha }}",
        "head-sha": "${{ github.event.pull_request.head.sha }}",
        "test-command": "python -m pytest",
    }
    for key, value in expected_inputs.items():
        if inputs.get(key) != value:
            _fail(f"base-ref-caller.yml input {key} must be the literal {value!r}")

    text = _text(CALLER)
    if re.search(r"(?m)^\s*secrets\s*:", text) or "${{ secrets." in text:
        _fail("base-ref-caller.yml must not declare or read secret values")
    if "secrets: inherit" in text:
        _fail("base-ref-caller.yml must not use secrets: inherit")
    lower = text.lower()
    for phrase in ("observed", "check name"):
        if phrase not in lower:
            _fail(f"base-ref-caller.yml is missing {phrase!r} guidance")


def _validate_ruleset() -> None:
    plan = _json(RULESET)
    _scan_secret_fields(RULESET.name, plan)
    expected_keys = {
        "name",
        "branch",
        "required_checks",
        "required_apps",
        "remove_bypass_actors",
        "merge_queue",
        "strict",
        "bypass_actors",
    }
    if set(plan) != expected_keys:
        _fail("ruleset-plan.json must be a clean ruleset_plan.py input spec")

    checks = plan.get("required_checks")
    if not isinstance(checks, list) or not all(isinstance(item, str) for item in checks):
        _fail("ruleset-plan.json required_checks must be a list of strings")
    required = set(checks)
    for check in QUALITY_CHECKS:
        if check not in required:
            _fail(f"ruleset-plan.json must require {check}")
    if BASE_REF_PLACEHOLDER not in required:
        _fail("ruleset-plan.json must mark the observed base-ref name as a deployment input")
    if "base-ref" in required:
        _fail("ruleset-plan.json must not guess the base-ref check name")
    for check in (VERDICT_CHECK, ROOT_APPROVAL_CHECK):
        if check not in required:
            _fail(f"ruleset-plan.json must require {check}")

    apps = plan.get("required_apps")
    if not isinstance(apps, dict):
        _fail("ruleset-plan.json required_apps must be an object")
    for check in (VERDICT_CHECK, ROOT_APPROVAL_CHECK):
        if apps.get(check) != APP_ID_PLACEHOLDER:
            _fail(f"ruleset-plan.json must mark {check} App id as a deployment input")
    if set(apps) != {VERDICT_CHECK, ROOT_APPROVAL_CHECK}:
        _fail("ruleset-plan.json required_apps must bind only the two App checks")
    for check, value in apps.items():
        if not isinstance(value, str) or not value.startswith("DEPLOYMENT_INPUT_"):
            _fail(f"ruleset-plan.json must not invent an App id for {check}")

    if plan.get("remove_bypass_actors") is not True:
        _fail("ruleset-plan.json must remove bypass actors")
    if plan.get("merge_queue") is not True:
        _fail("ruleset-plan.json must enable the merge queue")
    if plan.get("strict") is not True:
        _fail("ruleset-plan.json must enable strict required checks")
    if plan.get("bypass_actors") != []:
        _fail("ruleset-plan.json bypass_actors must be empty")
    if plan.get("branch") != "main":
        _fail("ruleset-plan.json branch must be main")
    if not isinstance(plan.get("name"), str) or not plan["name"].strip():
        _fail("ruleset-plan.json name must be a non-empty string")


def _validate_reviewers(allow_r3: bool) -> None:
    plan = _json(REVIEWERS)
    _scan_secret_fields(REVIEWERS.name, plan)
    if plan.get("schema") != "change-harness/reviewer-plan/v0.1":
        _fail("reviewer-plan.example.json must use the reviewer-plan schema")
    target = plan.get("target_risk")
    if allow_r3:
        if target not in {"R2", "R3"}:
            _fail("reviewer-plan.example.json target_risk must be R2 or R3")
    elif target != "R2":
        _fail("reviewer-plan.example.json must target R2 in the R2 kit")

    seats = plan.get("seats")
    if not isinstance(seats, list) or len(seats) != 3:
        _fail("reviewer-plan.example.json must contain exactly three seats")
    normalized: list[dict[str, Any]] = []
    for index, seat in enumerate(seats):
        if not isinstance(seat, dict):
            _fail(f"reviewer plan seat {index} must be an object")
        for field in (
            "seat",
            "owner",
            "agent",
            "principal",
            "vendor",
            "model_family",
            "framework",
            "context",
            "execution",
            "signing",
        ):
            value = seat.get(field)
            if not isinstance(value, str) or not value.strip():
                _fail(f"reviewer plan seat {index} is missing {field}")
        forbidden = FORBIDDEN_REVIEWER_FIELDS & set(seat)
        if forbidden:
            _fail(f"reviewer plan seat {index} carries key/token fields: {sorted(forbidden)}")
        if seat.get("execution") not in {"http-json", "command", "human", "import-attestation"}:
            _fail(f"reviewer plan seat {index} has an unknown execution")
        if seat.get("signing") not in {"runtime", "external-signer", "tool-held", "advisory"}:
            _fail(f"reviewer plan seat {index} has an unknown signing mode")
        normalized.append(seat)

    names = [seat["seat"] for seat in normalized]
    if sorted(names) != sorted(CANONICAL_SEATS) or len(set(names)) != 3:
        _fail("reviewer plan must contain the three canonical seats exactly once")

    workbuddy = [
        seat
        for seat in normalized
        if str(seat["vendor"]).lower() == "workbuddy" or str(seat["principal"]) == "agent:workbuddy"
    ]
    if len(workbuddy) != 1:
        _fail("reviewer plan must contain exactly one WorkBuddy seat")
    if workbuddy[0].get("execution") != "http-json":
        _fail("the WorkBuddy seat must use the HTTP/JSON adapter")
    if workbuddy[0].get("signing") != "external-signer":
        _fail("the WorkBuddy seat must use an external signer")
    others = [seat for seat in normalized if seat is not workbuddy[0]]
    for seat in others:
        if str(seat["vendor"]).lower() == "workbuddy":
            _fail("only one reviewer seat may be owned by WorkBuddy")
        if str(seat["principal"]) == "agent:workbuddy":
            _fail("only one reviewer seat may use the WorkBuddy principal")

    for dimension in (
        "seat",
        "principal",
        "vendor",
        "model_family",
        "framework",
        "context",
    ):
        values = [str(seat[dimension]) for seat in normalized]
        if len(set(values)) != len(values):
            _fail(f"reviewer plan reuses the {dimension} dimension across seats")

    try:
        from change_harness.review.reviewer_onboarding import (
            ReviewerOnboardingError,
            build_reviewer_plan,
        )

        build_reviewer_plan(plan)
    except ReviewerOnboardingError as exc:
        _fail(f"reviewer-plan.example.json is rejected by ch reviewer setup: {exc}")
    except ImportError as exc:
        _fail(f"cannot load the reviewer-plan validator: {exc}")


def _validate_readme() -> None:
    text = _text(README)
    lower = text.lower()
    for marker in ("b1", "b2", "b3", "b4", "b5", "no r3", "no-release"):
        if marker not in lower:
            _fail(f"README.md is missing the {marker!r} statement")
    if "r2" not in lower:
        _fail("README.md is missing the R2 claim")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-r3",
        action="store_true",
        help="allow an explicitly requested and reviewed R3 value/path",
    )
    parser.add_argument(
        "--expected-sha",
        default=AUDITED_MAIN_SHA,
        help="full 40-character harness main SHA the caller must pin",
    )
    args = parser.parse_args(argv)

    checks = (
        ("directory secrets", _scan_directory),
        ("policy", lambda: _validate_policy(args.allow_r3)),
        ("base-ref caller", lambda: _validate_caller(args.expected_sha)),
        ("ruleset plan", _validate_ruleset),
        ("reviewer plan", lambda: _validate_reviewers(args.allow_r3)),
        ("README", _validate_readme),
    )
    try:
        for name, check in checks:
            check()
            print(f"PASS {name}")
    except ValidationError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - the CLI reports, never hides.
        print(f"ERROR {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 2

    print(
        "OK PPTForge Phase B kit: R2 ceiling, no effective R3 path, "
        "no secret/App-id material, no release claim"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
