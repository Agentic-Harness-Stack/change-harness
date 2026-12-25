"""Secret-free consumer setup plan and candidate generator.

``ch setup`` turns a small deployment plan into the non-secret files a consumer
repo needs for R0/R1/R2 admission. It deliberately does not create root or
reviewer keys, install GitHub Apps, sign a registry, or apply a ruleset.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NoReturn

from .policy import PolicyError, normalize_c0_profile
from .policy.calibration import calibrate
from .review import reviewer_onboarding

SETUP_SCHEMA = "change-harness/setup/v0.1"
PLAN_SCHEMA = "change-harness/setup-plan/v0.1"
APP_BOUND_CHECKS = frozenset(
    {
        "change-harness/verdict",
        "change-harness/root-approval",
        "root-approval",
    }
)
_REQUIRED_PLAN_KEYS = frozenset(
    {"schema", "repo", "root_principal", "reviewers", "harness_sha"}
)
_OPTIONAL_PLAN_KEYS = frozenset(
    {
        "branch",
        "profile",
        "c0_profile",
        "apps",
        "base_ref_check",
        "required_checks",
        "test_command",
        "target_risk",
        "assurance",
        "reviewer_count",
        "seat_count",
    }
)
_SECRET_KEYS = (
    "private",
    "secret",
    "token",
    "password",
    "credential",
    "api_key",
    "api-key",
    "apikey",
)
class SetupError(ValueError):
    """The setup plan is invalid or cannot be written."""


def _fail(message: str) -> NoReturn:
    raise SetupError(message)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{name} must be a non-empty string")
    text = value.strip()
    if any(char in text for char in "\r\n\0"):
        _fail(f"{name} must not contain newlines or NUL")
    return text


def _check_no_secrets(value: Any, path: str = "plan") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if isinstance(key, str) and any(part in key.lower() for part in _SECRET_KEYS):
                _fail(f"{path}.{key} must not contain secret material")
            _check_no_secrets(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_no_secrets(item, f"{path}[{index}]")
    elif isinstance(value, str):
        upper = value.upper()
        if (
            "PRIVATE KEY" in upper
            or "BEGIN " in upper
            or "GHP_" in upper
            or re.search(r"\b(?:sk|ck)_[A-Za-z0-9_-]{8,}", value) is not None
        ):
            _fail(f"{path} must not contain secret material")


def _reviewer_plan(plan: Mapping[str, Any]) -> dict[str, Any]:
    raw = plan.get("reviewers")
    try:
        assurance, expected = reviewer_onboarding.plan_assurance(plan)
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        _fail(str(exc))
    if not isinstance(raw, list) or len(raw) != expected:
        _fail(
            f"setup plan assurance {assurance} requires exactly {expected} "
            "reviewers"
        )
    seats: list[dict[str, Any]] = []
    provider_fields = (
        "provider",
        "runner_location",
        "provider_config",
        "enterprise_id",
        "agent_id",
        "session_id",
        "workspace_id",
        "internet_environment",
    )
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            _fail(f"reviewers[{index}] must be an object")
        seat = _text(item.get("seat"), f"reviewers[{index}].seat")
        has_provider = item.get("provider") is not None
        entry: dict[str, Any] = {"seat": seat}
        metadata = (
            "owner",
            "agent",
            "principal",
            "vendor",
            "model_family",
            "framework",
            "context",
            "execution",
            "signing",
        )
        for field in metadata:
            value = item.get(field)
            if value is None:
                if has_provider:
                    if field == "owner":
                        entry[field] = "reviewer-owner"
                    continue
                if field == "owner":
                    entry[field] = "reviewer-owner"
                elif field == "agent":
                    entry[field] = f"reviewer-{index}"
                elif field == "execution":
                    entry[field] = "command"
                elif field == "signing":
                    entry[field] = "runtime"
                else:
                    _fail(
                        f"reviewers[{index}].{field} must be a non-empty string"
                    )
            else:
                entry[field] = _text(value, f"reviewers[{index}].{field}")
        for field in provider_fields:
            if field not in item or item.get(field) is None:
                continue
            if field == "provider_config":
                if not isinstance(item.get(field), Mapping):
                    _fail(f"reviewers[{index}].provider_config must be an object")
                entry[field] = dict(item[field])
            else:
                entry[field] = _text(
                    item.get(field), f"reviewers[{index}].{field}"
                )
        seats.append(entry)
    try:
        return reviewer_onboarding.build_reviewer_plan(
            {
                "schema": "change-harness/reviewer-plan/v0.1",
                "assurance": assurance,
                "target_risk": "R2",
                "seats": seats,
            }
        )
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        _fail(str(exc))


def _c0_profile(plan: Mapping[str, Any]) -> str:
    try:
        return normalize_c0_profile(plan.get("c0_profile", "multi-custodian"))
    except PolicyError as exc:
        _fail(str(exc))


def _policy_plan(plan: Mapping[str, Any]) -> dict[str, Any]:
    _text(plan.get("repo"), "repo")
    return {
        "profile": _text(plan.get("profile", "consumer-r2"), "profile"),
        "risk_overrides": {
            "README.md": "R0",
            "docs/**": "R0",
            "src/**": "R2",
            "scripts/**": "R2",
            "profiles/**": "R2",
            "pyproject.toml": "R2",
            "Makefile": "R2",
            "tests/**": "R1",
            ".change-harness/**": "R1",
        },
        "demotions": [
            "risk_overrides[README.md]",
            "risk_overrides[docs/**]",
        ],
        "risk_ceiling": "R2",
        "default_risk": "C0",
        "c0": [".github/workflows/**", "root/**", "policies/**"],
    }


def _profile() -> dict[str, Any]:
    return {
        "schema": "change-harness/verification-profile/v0.1",
        "project": "consumer",
        "phases": {
            "static": {"command": "python -m ruff check src tests", "timeout": 600},
            "format": {"command": "python -m ruff format --check src tests", "timeout": 300},
            "build": {"command": "python -m build", "timeout": 900},
            "tests": {"command": "python -m pytest", "timeout": 1800},
        },
        "cadences": {
            "verify": ["static", "format", "build", "tests"],
            "merge": ["static", "format", "build", "tests"],
            "daily": ["static", "format", "build", "tests"],
            "weekly": ["merge"],
        },
        "risks": {
            "R0": ["static", "format"],
            "R1": ["tests"],
            "R2": ["static", "format", "build", "tests"],
        },
        "capability": {"build": True, "tests": True, "docs": False, "e2e": False, "nonfunctional": False},
        "autonomy_ceiling": "R2",
    }


def branch_name(value: Any, *, default: str = "main") -> str:
    """Return the one protected branch name, or fail closed.

    ``None`` (an omitted field) uses ``default``; an explicit empty or
    malformed value is rejected. The same rule is used by the candidate
    generator, the primary scaffold, and the local console so one branch value
    cannot be interpreted differently by each writer.
    """

    branch = _text(default if value is None else value, "branch")
    if len(branch) > 255 or not re.fullmatch(r"[A-Za-z0-9._/-]+", branch):
        _fail("branch must be a URL-safe branch name")
    if (
        branch.startswith(("-", "/", "."))
        or branch.endswith(("/", "."))
        or ".." in branch
        or "//" in branch
    ):
        _fail("branch must be a simple URL-safe branch name")
    return branch


def _branch(plan: Mapping[str, Any]) -> str:
    return branch_name(plan.get("branch"))


def _positive_app_id(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        _fail(f"{label} must be a positive integer")
    return value


def _adjudicator_app_id(plan: Mapping[str, Any]) -> int | None:
    apps = plan.get("apps")
    if apps is None:
        return None
    if isinstance(apps, Mapping):
        if "adjudicator_app_id" in apps:
            return _positive_app_id(
                apps.get("adjudicator_app_id"), "apps.adjudicator_app_id"
            )
        if "adjudicator" not in apps:
            _fail("apps must define the adjudicator app_id")
        value = apps.get("adjudicator")
        if isinstance(value, Mapping):
            if "app_id" not in value:
                _fail("apps.adjudicator.app_id must be a positive integer")
            return _positive_app_id(
                value.get("app_id"), "apps.adjudicator.app_id"
            )
        return _positive_app_id(value, "apps.adjudicator")
    if isinstance(apps, list):
        for index, item in enumerate(apps):
            if not isinstance(item, Mapping):
                _fail(f"apps[{index}] must be an object")
            if item.get("role") == "adjudicator":
                return _positive_app_id(
                    item.get("app_id"), f"apps[{index}].app_id"
                )
        _fail("apps must include an adjudicator entry")
    _fail("apps must be an object or a list")


def _merger_app_id(plan: Mapping[str, Any]) -> int | None:
    apps = plan.get("apps")
    if apps is None:
        return None
    if isinstance(apps, Mapping):
        if "merger_app_id" in apps:
            return _positive_app_id(apps.get("merger_app_id"), "apps.merger_app_id")
        if "merger" not in apps:
            return None
        value = apps.get("merger")
        if isinstance(value, Mapping):
            if "app_id" not in value:
                _fail("apps.merger.app_id must be a positive integer")
            return _positive_app_id(value.get("app_id"), "apps.merger.app_id")
        return _positive_app_id(value, "apps.merger")
    if isinstance(apps, list):
        for index, item in enumerate(apps):
            if not isinstance(item, Mapping):
                _fail(f"apps[{index}] must be an object")
            if item.get("role") == "merger":
                return _positive_app_id(item.get("app_id"), f"apps[{index}].app_id")
    return None


def _ledger_ruleset(merger_app_id: int) -> dict[str, Any]:
    return {
        "name": "ledger protection",
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {"include": ["refs/heads/ledger"], "exclude": []}
        },
        "bypass_actors": [
            {
                "actor_id": merger_app_id,
                "actor_type": "Integration",
                "bypass_mode": "always",
            }
        ],
        "rules": [
            {
                "type": "update",
                "parameters": {"update_allows_fetch_and_merge": False},
            },
            {"type": "deletion"},
            {"type": "non_fast_forward"},
        ],
    }


def _required_checks(plan: Mapping[str, Any]) -> list[str]:
    profile = _c0_profile(plan)
    root_approval = {"change-harness/root-approval", "root-approval"}
    raw = plan.get("required_checks")
    if raw is None:
        checks = [
            _text(plan.get("base_ref_check", "base-ref"), "base_ref_check"),
            "change-harness/verdict",
        ]
        if profile == "multi-custodian":
            checks.append("change-harness/root-approval")
        return checks
    if not isinstance(raw, list) or not raw:
        _fail("required_checks must be a non-empty list")
    checks = [_text(item, "required_checks[]") for item in raw]
    if "change-harness/verdict" not in checks:
        _fail("required_checks must include change-harness/verdict")
    if profile == "single-owner":
        # The single-owner profile has no root-approval artifact; a stale
        # root-approval context would block every C0 change forever.
        checks = [check for check in checks if check not in root_approval]
    elif "change-harness/root-approval" not in checks:
        _fail("multi-custodian required_checks must include change-harness/root-approval")
    return list(dict.fromkeys(checks))


def _config(plan: Mapping[str, Any], reviewer_plan: Mapping[str, Any]) -> str:
    repo = _text(plan.get("repo"), "repo")
    test_command = _text(plan.get("test_command", "python -m pytest"), "test_command")
    checks = _required_checks(plan)
    branch = _branch(plan)
    app_id = _adjudicator_app_id(plan)
    lines = [
        "schema: change-harness/consumer/v0.1",
        f"repo: {repo}",
        "mode: enforce",
        "autonomy: R2",
        f"assurance: {reviewer_plan['assurance']}",
        f"branch: {branch}",
        "profile: profiles/r2.json",
    ]
    if app_id is not None:
        lines.extend(
            [
                "app:",
                "  mode: existing",
                f"  app_id: {app_id}",
            ]
        )
    else:
        lines.append(
            "# Set app.app_id to the adjudicator App ID before consumer-apply; "
            "the verdict binding is required."
        )
    lines.append("reviewers:")
    for seat in reviewer_plan["seats"]:
        lines.append(f"  {seat['seat']}:")
        lines.append(f"    principal: {seat['principal']}")
    lines.extend(
        [
            "required_checks:",
            *[f"  - {check}" for check in checks],
            "merge_queue:",
            "  enabled: true",
            "  merge_method: SQUASH",
            "protections:",
            "  block_force_push: true",
            "  block_deletion: true",
            "  require_linear_history: true",
            "environment:",
            "  name: admission",
            f"  deployment_branch: {branch}",
            "  can_admins_bypass: false",
            f"test_command: {json.dumps(test_command)}",
            "",
        ]
    )
    return "\n".join(lines)


def _ruleset(plan: Mapping[str, Any]) -> dict[str, Any]:
    checks = _required_checks(plan)
    branch = _branch(plan)
    app_id = _adjudicator_app_id(plan)
    entries: list[dict[str, Any]] = []
    for check in checks:
        entry: dict[str, Any] = {"context": check}
        if app_id is not None and check in APP_BOUND_CHECKS:
            entry["integration_id"] = app_id
        entries.append(entry)
    return {
        "name": f"{branch} protection",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": [f"refs/heads/{branch}"], "exclude": []}},
        "rules": [
            {"type": "required_status_checks", "parameters": {"required_status_checks": entries, "strict_required_status_checks_policy": True, "do_not_enforce_on_create": False}},
            {"type": "pull_request", "parameters": {"required_approving_review_count": 0, "dismiss_stale_reviews_on_push": True, "require_last_push_approval": False, "required_review_thread_resolution": True}},
            {"type": "merge_queue", "parameters": {"check_response_timeout_minutes": 60, "grouping_strategy": "ALLGREEN", "max_entries_to_build": 5, "max_entries_to_merge": 5, "merge_method": "SQUASH", "min_entries_to_merge": 1, "min_entries_to_merge_wait_minutes": 0}},
            {"type": "required_linear_history"},
            {"type": "non_fast_forward"},
            {"type": "deletion"},
        ],
    }


def _caller(plan: Mapping[str, Any]) -> str:
    sha = _text(plan.get("harness_sha"), "harness_sha")
    if len(sha) != 40 or any(char not in "0123456789abcdef" for char in sha):
        _fail("harness_sha must be a full 40-character lowercase commit SHA")
    return f"""name: base-ref
on:
  pull_request:
    branches: [{json.dumps(_branch(plan))}]
permissions:
  contents: read
jobs:
  base-ref:
    uses: Agentic-Harness-Stack/change-harness/.github/workflows/base-ref.yml@{sha}
    with:
      base-ref: ${{{{ github.event.pull_request.base.sha }}}}
      head-sha: ${{{{ github.event.pull_request.head.sha }}}}
      test-command: {json.dumps(_text(plan.get("test_command", "python -m pytest"), "test_command"))}
"""


def _setup_markdown(
    plan: Mapping[str, Any], reviewer_plan: Mapping[str, Any]
) -> str:
    repo = _text(plan.get("repo"), "repo")
    root_principal = _text(plan.get("root_principal"), "root_principal")
    app_id = _adjudicator_app_id(plan)
    binding = (
        f"the adjudicator App (`integration_id: {app_id}`)"
        if app_id is not None
        else "the adjudicator App ID (set `apps.adjudicator.app_id` and regenerate)"
    )
    seats = [str(item["seat"]) for item in reviewer_plan["seats"]]
    seat_notes = "\n".join(
        f"- `{seat}`: register the public key (`.pub` PEM or base64 only; never a "
        "private key) in the local console at Setup > Identity > Reviewer 公钥与席位."
        for seat in seats
    )
    fixture_seat = seats[-1] if seats else "primary_reviewer"
    merger_app_id = _merger_app_id(plan)
    ledger_generated = (
        "- `ledger-ruleset.candidate.json` (refs/heads/ledger protection; merger App bypass only)"
        if merger_app_id is not None
        else "- Ledger protection is not generated here; run `python3 tools/ruleset_plan.py "
        "--ledger-merger-app <merger_app_id>` and apply it as a second ruleset."
    )
    return f"""# Change Harness setup handoff

Repository: `{repo}`
Protected branch: `{_branch(plan)}`
Root principal: `{root_principal}`
Assurance: `{reviewer_plan['assurance']}` ({len(seats)} reviewer seats)

Generated by `ch setup`. This is a **candidate** handoff, not live enforcement.

## Already generated

- `policies/consumer.policy.json` (R2, no effective R3)
- `profiles/r2.json`
- `change-harness.candidate.yaml`
- `.change-harness/reviewer-plan.json`
- `base-ref-caller.candidate.yml`
- `ruleset.candidate.json`
{ledger_generated}

## External actions (only these should be manual)

1. Root owner: create/retain an offline root key and record the public key.
2. Reviewer owners: each returns only a public key and runner command.
3. Install the adjudicator and merger Apps.
4. Root owner: sign the seat registry and standing grant offline.
5. Apply the main ruleset with root/C0 approval. Bind the required checks to {binding};
   never apply a context-only or merger-App-bound verdict check.
6. Apply the ledger protection ruleset for `refs/heads/ledger` (create if absent):
   no deletion, no non-fast-forward, `update` restricted to the merger App Integration.

## Reviewer public-key registration (local console, no CLI)

Open `ch ui` → repository → 接入 → 步骤 2 身份与凭据 → `Reviewer 公钥与席位`.
Select `assurance` (`triple` default, 3 seats; or `dual`, 2 automated seats),
choose a Provider/adapter and runner/key ownership per seat, then fill required
seat fields. For a local/self-hosted runner, click "生成本机 reviewer 密钥" to
generate and auto-fill only the public key (the private key stays in the local
SecretStore, never in the repository/browser/logs). For a remote runner /
vendor-managed provider, use the invite/join flow where the remote side
generates the key and returns only the public key; paste or load only a public
key as a fallback. Preview, then confirm. Human/import seats are never created
automatically in dual mode. C0 still requires 3 reviewer seats plus the
configured C0 approval path; under dual assurance C0 stays blocked.

{seat_notes}

## Remaining commands

```bash
ch reviewer test --root . --seat {fixture_seat} --command ./review.sh
ch reviewer status --root . --write-registry
ch root sign-registry --registry root/seat-registry.json --out root/seat-registry.signed.json
ch root sign-bundle --document root/standing-grants.json
```

Do not copy a private key into this repository or the local console.
"""


def build_setup(
    plan: Mapping[str, Any],
    *,
    root: Path | str | None = None,
    write: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Validate a setup plan and optionally write its non-secret candidates."""

    if not isinstance(plan, Mapping):
        _fail("setup plan must be a JSON object")
    if plan.get("schema") != PLAN_SCHEMA:
        _fail(f"setup plan schema must be {PLAN_SCHEMA}")
    _check_no_secrets(plan)
    _text(plan.get("root_principal"), "root_principal")
    unknown = sorted(set(plan) - _REQUIRED_PLAN_KEYS - _OPTIONAL_PLAN_KEYS)
    if unknown:
        _fail("setup plan has unsupported keys: " + ", ".join(unknown))
    reviewers = _reviewer_plan(plan)
    base = Path(root).expanduser().resolve() if root is not None else Path.cwd()
    policy = calibrate(_policy_plan(plan), write=False)
    policy["overlay"]["c0_profile"] = _c0_profile(plan)
    profile = _profile()
    config = _config(plan, reviewers)
    ruleset = _ruleset(plan)
    merger_app_id = _merger_app_id(plan)
    ledger_ruleset = _ledger_ruleset(merger_app_id) if merger_app_id is not None else None
    caller = _caller(plan)
    targets = [
        base / "policies" / "consumer.policy.json",
        base / "profiles" / "r2.json",
        base / "change-harness.candidate.yaml",
        base / "base-ref-caller.candidate.yml",
        base / "ruleset.candidate.json",
        *(
            [base / "ledger-ruleset.candidate.json"]
            if ledger_ruleset is not None
            else []
        ),
        base / ".change-harness" / "reviewer-plan.json",
        base / "SETUP.md",
    ]
    if write and not force:
        existing = [str(path) for path in targets if path.exists()]
        if existing:
            _fail("refusing to overwrite existing files: " + ", ".join(existing) + "; pass --force")
    if write:
        (base / "policies").mkdir(parents=True, exist_ok=True)
        (base / "policies" / "consumer.policy.json").write_text(
            json.dumps(policy["overlay"], indent=2) + "\n", encoding="utf-8"
        )
        (base / "profiles").mkdir(parents=True, exist_ok=True)
        (base / "profiles" / "r2.json").write_text(
            json.dumps(profile, indent=2) + "\n", encoding="utf-8"
        )
        (base / "change-harness.candidate.yaml").write_text(config, encoding="utf-8")
        (base / "base-ref-caller.candidate.yml").write_text(caller, encoding="utf-8")
        (base / "ruleset.candidate.json").write_text(
            json.dumps(ruleset, indent=2) + "\n", encoding="utf-8"
        )
        if ledger_ruleset is not None:
            (base / "ledger-ruleset.candidate.json").write_text(
                json.dumps(ledger_ruleset, indent=2) + "\n", encoding="utf-8"
            )
        reviewer_onboarding.reviewer_setup(base, plan=reviewers | {"schema": "change-harness/reviewer-plan/v0.1"}, write_plan=True)
        (base / "SETUP.md").write_text(
            _setup_markdown(plan, reviewers), encoding="utf-8"
        )
    return {
        "schema": SETUP_SCHEMA,
        "ok": True,
        "repo": plan["repo"],
        "root": str(base),
        "written": write,
        "files": [
            "policies/consumer.policy.json",
            "profiles/r2.json",
            "change-harness.candidate.yaml",
            "base-ref-caller.candidate.yml",
            "ruleset.candidate.json",
            *(
                ["ledger-ruleset.candidate.json"]
                if ledger_ruleset is not None
                else []
            ),
            ".change-harness/reviewer-plan.json",
            "SETUP.md",
        ],
        "reviewers": reviewers,
        "c0_profile": _c0_profile(plan),
        "assurance": reviewers["assurance"],
        "reviewer_count": reviewers["reviewer_count"],
        "policy": policy,
        "external_actions": [
            "root key custody/public key",
            (
                f"{ {2: 'two', 3: 'three'}.get(reviewers['reviewer_count'], str(reviewers['reviewer_count'])) } "
                "reviewer public keys and runner owners"
            ),
            "adjudicator/merger App installation",
            "root signature on registry and grant",
            (
                "ruleset apply with the trusted verdict enforcing single-owner "
                "human trustee approval and the adjudicator App integration_id"
                if _c0_profile(plan) == "single-owner"
                else "ruleset apply with root C0 approval and the verdict bound to "
                "the adjudicator App integration_id"
            ),
            (
                "apply ledger-ruleset.candidate.json (create if absent) for "
                "refs/heads/ledger with only the merger App Integration bypass"
                if ledger_ruleset is not None
                else "generate/apply ledger protection with tools/ruleset_plan.py "
                "--ledger-merger-app <merger_app_id>"
            ),
        ],
    }


__all__ = ["PLAN_SCHEMA", "SETUP_SCHEMA", "SetupError", "build_setup"]
