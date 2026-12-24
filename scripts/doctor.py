"""Read-only readiness doctor for the privileged environment and R1 prerequisites.

The doctor only issues GET requests against the GitHub REST API and only reads a
local verification profile. It never requests secret values and never writes to
the repository or the environment.

The result is split into two layers so one value never carries two meanings:

* ``local`` -- checks that need no token: the profile, the root checks, and the
  ``owner/name`` slug shape.
* ``remote`` -- checks that need a token: the token itself, the environment, the
  branch policy, and the secret names.

When no token is present the remote layer is *not applicable*: it emits no
checks at all and its status is ``SKIP``, never ``PASS``. A skip is visibly
"not checked", so a person with a correct profile and no token reads
``RESULT: PASS (local) / SKIP (remote)`` instead of a blocking ``FAIL`` that is
indistinguishable from a broken tree.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

API_BASE = "https://api.github.com"
SCHEMA = "change-harness/doctor/v0.1"
DEFAULT_ENVIRONMENT = "admission"
DEFAULT_TOKEN_ENV = "GITHUB_TOKEN"
# Repository-relative default profile. It is resolved against the tree under
# inspection (--root-dir), not against this tool's own repository.
DEFAULT_PROFILE_REL = Path("profiles") / "change-harness.json"

REQUIRED_ENVIRONMENT_SECRETS = (
    "CHANGE_HARNESS_APP_ID",
    "CHANGE_HARNESS_INSTALLATION_ID",
    "CHANGE_HARNESS_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_EVIDENCE_KEY",
    "CHANGE_HARNESS_EVIDENCE_PASSWORD",
    "CHANGE_HARNESS_PERMIT_KEY",
    "CHANGE_HARNESS_PERMIT_PASSWORD",
    "CHANGE_HARNESS_MERGER_APP_ID",
    "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
    "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY",
)
# Phases every generated profile must define. `docs` is deliberately not here:
# bootstrap builds it only when a docs command is detected, so requiring it would
# fail the profile that bootstrap just produced for a project without a docs
# step. Any phase that *is* present must be reachable from a risk class; that
# check lives below.
REQUIRED_PHASES = ("static", "tests")
REQUIRED_CADENCES = ("verify", "merge")
REQUIRED_RISKS = ("R0", "R1")
SELF_HOSTED_SCHEMA = "change-harness/self-hosted-root/v0.1"
TEMPLATE_GLOB = "*.example.*"
FACTORY_IDENTITY_TOKENS = ("5871655", "5875157", "ralf003", "c6:6f:23", "Agentic-Harness-Stack")
PLACEHOLDER_TOKENS = ("REPLACE_WITH_",)
PLACEHOLDER_PATTERN = re.compile(
    # `sha256:REPLACE_WITH_COMPUTED_DIGEST` must name the whole placeholder, or
    # a filled consumer would still be reported as unfilled.
    r"(?:sha256:)?(?:"
    + "|".join(re.escape(marker) for marker in PLACEHOLDER_TOKENS)
    + r")[A-Za-z0-9_.-]*"
)

PASS = "PASS"
WARN = "WARN"
FAIL = "FAIL"
SKIP = "SKIP"

# Layer names. Every check carries exactly one of these, and the result carries
# one status per layer. A token-gated check is the only thing that can put a
# layer at SKIP: it means the layer could not run, never that it passed.
LOCAL = "local"
REMOTE = "remote"
# The check whose absence makes the remote layer inapplicable.
TOKEN_CHECK = "token"

Transport = Callable[[str, str, dict[str, str]], tuple[int, str]]


class TransportError(RuntimeError):
    """Raised when an API request cannot be completed or decoded."""


def urllib_transport(method: str, url: str, headers: dict[str, str]) -> tuple[int, str]:
    """Production transport: a single urllib request with a bounded timeout."""
    request = urllib.request.Request(url, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except urllib.error.URLError as exc:
        raise TransportError(f"request failed: {exc.reason}") from exc
    except TimeoutError as exc:
        raise TransportError("request timed out") from exc


def _headers(token: str) -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "change-harness-doctor",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _api_url(*parts: str) -> str:
    encoded = "/".join(urllib.parse.quote(part, safe="") for part in parts)
    return f"{API_BASE}/{encoded}"


def _repo_url(repo: str, *parts: str) -> str:
    owner, name = repo.split("/", 1)
    return _api_url("repos", owner, name, *parts)


def _fetch(transport: Transport, url: str, token: str) -> tuple[int, dict[str, Any]]:
    try:
        status, text = transport("GET", url, _headers(token))
    except TransportError:
        raise
    except OSError as exc:
        raise TransportError(str(exc)) from exc
    try:
        body = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as exc:
        raise TransportError(f"invalid JSON response from {url}") from exc
    return status, body if isinstance(body, dict) else {}


def _fetch_any(transport: Transport, url: str, token: str) -> tuple[int, Any]:
    try:
        status, text = transport("GET", url, _headers(token))
    except TransportError:
        raise
    except OSError as exc:
        raise TransportError(str(exc)) from exc
    try:
        body = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as exc:
        raise TransportError(f"invalid JSON response from {url}") from exc
    return status, body


def _message(body: dict[str, Any]) -> str:
    text = body.get("message")
    return text[:160] if isinstance(text, str) else ""


def _http_reason(status: int, body: dict[str, Any]) -> str:
    detail = _message(body)
    return f"HTTP {status}: {detail}" if detail else f"HTTP {status}"


def _secret_names(body: dict[str, Any]) -> tuple[set[str], str | None]:
    """Return lower-cased secret names, or a problem for a malformed response.

    GitHub secret names are case-insensitive, so comparisons normalize to lower
    case. A missing/mismatched total_count or a malformed entry fails closed
    instead of reading as an empty list.
    """
    entries = body.get("secrets")
    if not isinstance(entries, list):
        return set(), "unexpected secret list response; expected a JSON array"
    total = body.get("total_count")
    if isinstance(total, bool) or not isinstance(total, int):
        return set(), "unexpected secret list response; total_count is missing or not an integer"
    if total != len(entries):
        return set(), (
            f"unexpected secret list response; total_count {total} does not match "
            f"{len(entries)} entries"
        )
    names: set[str] = set()
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("name"), str)
            or not entry["name"]
        ):
            return set(), "unexpected secret list entry; expected a non-empty name"
        names.add(entry["name"].lower())
    return names, None


def _add(checks: list[dict[str, str]], name: str, status: str, reason: str) -> None:
    layer = REMOTE if name in _REMOTE_CHECK_NAMES else LOCAL
    checks.append({"name": name, "status": status, "reason": reason, "layer": layer})


# Every check a token makes possible. Everything else is local, so a new local
# check is layered correctly without touching this table.
_REMOTE_CHECK_NAMES = frozenset(
    {
        TOKEN_CHECK,
        "remote-unaddressed",
        "environment",
        "environment-admin-bypass",
        "transport",
        "branch-policy",
        "environment-secrets",
        "repository-secrets",
        "ledger-protection",
    }
)


def _layer_status(checks: list[dict[str, str]]) -> str:
    """Status of one layer: FAIL > WARN > PASS, and SKIP when it has no checks.

    An empty layer means the layer could not run, which is exactly what a
    missing token means for the remote layer. Reporting PASS for it would be the
    false pass this split exists to prevent; the local layer always has checks,
    so it can never be empty.
    """
    if not checks:
        return SKIP
    if any(check["status"] == FAIL for check in checks):
        return FAIL
    if any(check["status"] == WARN for check in checks):
        return WARN
    return PASS


def _profile_display(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def check_profile(path: Path) -> tuple[str, str]:
    try:
        from change_harness.verification import load_profile
    except Exception as exc:  # pragma: no cover - only when src is missing
        return FAIL, f"cannot import the verification profile loader: {exc}"

    try:
        profile = load_profile(path)
    except FileNotFoundError:
        return FAIL, f"profile not found: {path}"
    except Exception as exc:
        return FAIL, f"profile does not load: {exc}"

    issues: list[str] = []
    for name in REQUIRED_PHASES:
        if name not in profile.phases:
            issues.append(f"missing phase {name!r}")
    for cadence in REQUIRED_CADENCES:
        if cadence not in profile.cadences:
            issues.append(f"missing cadence {cadence!r}")
    for risk in REQUIRED_RISKS:
        if risk not in profile.risks:
            issues.append(f"missing risk {risk!r}")
    if "tests" in profile.phases and "tests" not in profile.risks.get("R1", ()):
        issues.append("risk 'R1' does not require the 'tests' phase")
    # A phase nobody references is dead weight; a risk referencing a phase that
    # does not exist is the failure that `ch verify-profile` reports at run time.
    # Catch both here so bootstrap -> doctor does not disagree with
    # bootstrap -> verify-profile.
    declared = set(profile.phases)
    referenced = {name for names in profile.risks.values() for name in names}
    for name in sorted(referenced - declared):
        issues.append(f"risk class references unknown phase {name!r}")
    if issues:
        return FAIL, "profile is incomplete: " + "; ".join(issues)
    phase_list = "/".join(sorted(declared))
    return PASS, (
        f"profile loads and defines {phase_list} phases, "
        "verify/merge cadences, and R0/R1 risks"
    )


def check_root_instance(root: Path) -> tuple[str, str]:
    """A factory tree is marked; an unmarked tree is read as a consumer deployment."""
    marker_path = root / "root" / "self-hosted.json"
    if not marker_path.is_file():
        return PASS, "no self-hosted marker; treating this tree as a consumer deployment"
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return FAIL, f"self-hosted marker is unreadable: {exc}"
    if not isinstance(marker, dict):
        return FAIL, "self-hosted marker must be a JSON object"
    if marker.get("schema") != SELF_HOSTED_SCHEMA:
        return FAIL, f"self-hosted marker schema must be {SELF_HOSTED_SCHEMA}"
    if marker.get("kind") != "self-hosting":
        return FAIL, "self-hosted marker kind must be 'self-hosting'"
    broken = [
        key
        for key in ("decision", "onboarding")
        if not isinstance(marker.get(key), str) or not (root / str(marker[key])).is_file()
    ]
    if broken:
        return FAIL, "self-hosted marker references missing file(s): " + ", ".join(broken)
    return PASS, "this tree is marked as a self-hosting deployment instance"


def check_template_identity(root: Path) -> tuple[str, str]:
    root_dir = root / "root"
    templates = sorted(root_dir.glob(TEMPLATE_GLOB)) if root_dir.is_dir() else []
    if not templates:
        # A consumer tree that ran the scaffold carries the templates it was
        # built from; a tree with an empty root/ never adopted one, so there is
        # nothing to inherit from and nothing to check. Treating that as WARN
        # made every correctly onboarded consumer report "not clean" for a
        # condition it cannot fix. A tree that already carries live root files
        # but no templates is the opposite case: it cannot be checked, and
        # silence there would be a checker that never fails.
        live_root = [name for name in LIVE_ROOT_NAMES if (root_dir / name).is_file()]
        if not live_root:
            return PASS, "root/ carries nothing to inherit: no templates and no root files"
        return WARN, (
            "no root/*.example.* templates found to check while root/ carries "
            + ", ".join(live_root)
        )
    offenders = []
    for path in templates:
        text = path.read_text(encoding="utf-8", errors="replace")
        offenders.extend(f"{path.name}: {token}" for token in FACTORY_IDENTITY_TOKENS if token in text)
    if offenders:
        return FAIL, "templates carry deployment identity; use placeholders: " + "; ".join(offenders)
    return PASS, f"{len(templates)} template(s) carry no factory App ids, trustee ids, or fingerprints"


# Every file under root/ that the scaffold ships with placeholders for the
# consumer to fill. It must be a superset of onboard.PLACEHOLDER_FILES and of
# scripts/init_consumer_root.py's copy targets; a file that is copied but not
# audited is a tree that reports healthy while still holding the scaffold.
LIVE_ROOT_NAMES = (
    "trustees.yaml",
    "apps.yaml",
    "authority.yaml",
    "gates.lock",
    "trust-policy.json",
    "seat-registry.example.json",
    "standing-grants.example.json",
    # Either policy document: a tree carries one of them depending on mode.
    "lightweight-policy.json",
)


def _workflow_caller_text(root: Path, filename: str) -> str | None:
    path = root / ".github" / "workflows" / filename
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    # Reusable workflow definitions (including the harness repository's own
    # change-harness-verdict.yml/change-harness-pr.yml) declare workflow_call.
    # They are not generated consumer callers and carry no runner selection.
    if "workflow_call:" in text:
        return None
    return text


def _strip_yaml_comment(value: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    i = 0
    while i < len(value):
        ch = value[i]
        if in_double:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                if i + 1 < len(value) and value[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        elif ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "#" and (i == 0 or value[i - 1].isspace()):
            return value[:i].rstrip()
        i += 1
    return value.rstrip()


def _parse_caller_jobs(text: str) -> dict[str, dict[str, str]]:
    """Extract each job's ``with:`` scalar inputs from a thin generated caller."""
    jobs: dict[str, dict[str, str]] = {}
    in_jobs = False
    current: str | None = None
    in_with = False
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = _strip_yaml_comment(raw).strip()
        if not stripped:
            continue
        if not in_jobs:
            if indent == 0 and stripped == "jobs:":
                in_jobs = True
            continue
        if indent == 0:
            break
        if indent == 2 and stripped.endswith(":") and not stripped.startswith("-"):
            current = stripped[:-1].strip()
            jobs[current] = {}
            in_with = False
            continue
        if current is None:
            continue
        if indent == 4:
            if stripped == "with:":
                in_with = True
            elif stripped.endswith(":") and not stripped.startswith("with:"):
                in_with = False
            else:
                in_with = False
            continue
        if in_with and indent == 6 and ":" in stripped:
            key, value = stripped.split(":", 1)
            key = key.strip()
            if key and not key.startswith("#"):
                jobs[current][key] = value.strip()
    return jobs


def _decode_runner_scalar(raw: str | None) -> tuple[list[str] | None, str]:
    """Decode a YAML scalar carrying a JSON runner-label array.

    Returns (labels, state) where state is ``ok``, ``absent``, ``empty`` or
    ``invalid``. CLI aliases such as ``github-hosted`` are not valid here:
    the reusable workflow feeds the input to ``fromJSON``.
    """
    if raw is None:
        return None, "absent"
    text = _strip_yaml_comment(raw).strip()
    if not text:
        return None, "empty"
    if text.startswith("'"):
        if len(text) < 2 or not text.endswith("'"):
            return None, "invalid"
        inner = text[1:-1].replace("''", "'")
    elif text.startswith('"'):
        if len(text) < 2 or not text.endswith('"'):
            return None, "invalid"
        try:
            inner = json.loads(text)
        except ValueError:
            return None, "invalid"
    else:
        inner = text
    if not inner.strip():
        return None, "empty"
    try:
        labels = json.loads(inner)
    except ValueError:
        return None, "invalid"
    if (
        isinstance(labels, list)
        and labels
        and all(isinstance(item, str) and item for item in labels)
    ):
        return labels, "ok"
    return None, "invalid"


_HOSTED_LABEL = re.compile(
    r"^(?:ubuntu-(?:latest|\d{2}\.\d{2})|windows-(?:latest|\d{4})|macos-(?:latest|\d{1,2}))$"
)


def _is_known_hosted(labels: list[str]) -> bool:
    return len(labels) == 1 and _HOSTED_LABEL.fullmatch(labels[0].lower()) is not None


def _label_set(labels: list[str]) -> frozenset[str]:
    return frozenset(label.lower() for label in labels)


def _pools_overlap_by_containment(a: list[str], b: list[str]) -> bool:
    left = _label_set(a)
    right = _label_set(b)
    return left <= right or right <= left


def _runner_selector(raw: str | None) -> tuple[list[str] | None, str]:
    labels, state = _decode_runner_scalar(raw)
    if state == "absent":
        return ["ubuntu-latest"], "ok"
    return labels, state


def check_runner_split(root: Path) -> tuple[str, str]:
    """Validate that generated verdict callers separate trusted and untrusted runners."""
    if (root / "root" / "self-hosted.json").is_file():
        return SKIP, "self-hosting tree; the consumer runner-split check does not apply"
    verdict_text = _workflow_caller_text(root, "change-harness-verdict.yml")
    pr_text = _workflow_caller_text(root, "change-harness-pr.yml")
    if verdict_text is None and pr_text is None:
        return SKIP, "change-harness consumer caller workflows are not present"
    if verdict_text is None:
        return SKIP, "verdict caller is not present; trusted/untrusted separation cannot be checked"
    verdict_jobs = _parse_caller_jobs(verdict_text)
    enforce = verdict_jobs.get("change-harness-enforce")
    if not isinstance(enforce, dict):
        return SKIP, "verdict caller has no change-harness-enforce job to inspect"
    problems: list[str] = []
    r_labels, r_state = _runner_selector(enforce.get("runner"))
    t_labels, t_state = _decode_runner_scalar(enforce.get("trusted_runner"))
    if r_state != "ok" or r_labels is None:
        problems.append("verdict caller has no valid runner input")
    if t_state == "invalid":
        problems.append("verdict caller has a malformed trusted_runner input")
    if r_labels is not None and t_state != "invalid":
        if t_labels is None:
            if not _is_known_hosted(r_labels):
                problems.append(
                    "verdict caller has no trusted_runner; trusted jobs fall back to the "
                    f"untrusted runner {json.dumps(r_labels)}"
                )
        elif not (_is_known_hosted(r_labels) and _is_known_hosted(t_labels)):
            if _pools_overlap_by_containment(t_labels, r_labels):
                problems.append(
                    f"trusted_runner {json.dumps(t_labels)} and untrusted runner "
                    f"{json.dumps(r_labels)} overlap by label containment"
                )
    effective_trusted = t_labels if t_labels is not None else r_labels
    pr_selectors: list[tuple[str, list[str]]] = []
    if pr_text is not None:
        pr_jobs = _parse_caller_jobs(pr_text)
        for pr_job_name in ("change-harness-pr", "change-harness-verify"):
            pr_job = pr_jobs.get(pr_job_name)
            if not isinstance(pr_job, dict):
                continue
            labels, state = _runner_selector(pr_job.get("runner"))
            if state != "ok" or labels is None:
                problems.append(f"{pr_job_name} has no valid runner input")
            else:
                pr_selectors.append((pr_job_name, labels))
        if not pr_selectors and "change-harness-pr" not in pr_jobs and "change-harness-verify" not in pr_jobs:
            problems.append("PR caller has no change-harness-pr or change-harness-verify job with runner input")
    if effective_trusted is not None:
        for pr_job_name, pr_labels in pr_selectors:
            if _is_known_hosted(pr_labels) and _is_known_hosted(effective_trusted):
                continue
            if _pools_overlap_by_containment(pr_labels, effective_trusted):
                problems.append(
                    f"{pr_job_name} runner {json.dumps(pr_labels)} overlaps trusted pool "
                    f"{json.dumps(effective_trusted)}"
                )
    upload = verdict_jobs.get("root-approval-upload")
    upload_labels: list[str] | None = None
    if isinstance(upload, dict):
        ur_labels, ur_state = _decode_runner_scalar(upload.get("runner"))
        ut_labels, ut_state = _decode_runner_scalar(upload.get("trusted_runner"))
        if ur_state in ("invalid", "empty"):
            problems.append("root-approval-upload has an invalid or empty runner input")
        if ut_state == "invalid":
            problems.append("root-approval-upload has a malformed trusted_runner input")
        if ur_state != "invalid" and ut_state != "invalid":
            if ut_labels is not None:
                upload_labels = ut_labels
            elif ur_labels is not None:
                upload_labels = ur_labels
            else:
                upload_labels = None
            if upload_labels is not None and not _is_known_hosted(upload_labels):
                if ut_labels is None:
                    problems.append(
                        "root-approval-upload selects self-hosted/custom runner "
                        f"{json.dumps(upload_labels)} without trusted_runner; keep it on "
                        "the hosted default or pass trusted_runner"
                    )
                else:
                    if r_labels is not None and _pools_overlap_by_containment(
                        upload_labels, r_labels
                    ):
                        problems.append(
                            f"root-approval-upload selector {json.dumps(upload_labels)} "
                            f"overlaps untrusted runner {json.dumps(r_labels)}"
                        )
                    for pr_job_name, pr_labels in pr_selectors:
                        if _is_known_hosted(pr_labels):
                            continue
                        if _pools_overlap_by_containment(pr_labels, upload_labels):
                            problems.append(
                                f"{pr_job_name} runner {json.dumps(pr_labels)} overlaps "
                                f"root-approval-upload selector {json.dumps(upload_labels)}"
                            )
    if not problems and effective_trusted is not None and not _is_known_hosted(effective_trusted):
        problems.append(
            "self-hosted trusted-runner separation is unverified from labels alone; "
            "require runner inventory and runner-group scheduling restrictions"
        )
    if not problems and upload_labels is not None and not _is_known_hosted(upload_labels):
        problems.append(
            "root-approval-upload runner separation is unverified from labels alone; "
            "require runner inventory and runner-group scheduling restrictions"
        )
    if problems:
        return WARN, "; ".join(problems)
    if r_labels is not None:
        trusted_desc = (
            json.dumps(t_labels)
            if t_labels is not None
            else "unset (hosted default)"
        )
        return PASS, (
            f"verdict caller separates trusted_runner={trusted_desc} from runner={json.dumps(r_labels)}"
        )
    return PASS, "verdict caller runner split is valid"


def check_live_root_identity(root: Path) -> tuple[str, str]:
    if (root / "root" / "self-hosted.json").is_file():
        return PASS, "self-hosting instance; live root identity is expected here"
    live = [path for path in (root / "root" / name for name in LIVE_ROOT_NAMES) if path.is_file()]
    if not live:
        return PASS, "no live root artifacts to check"
    offenders = []
    for path in live:
        text = path.read_text(encoding="utf-8", errors="replace")
        # ``reuse.repository`` and ``reuse.ref`` name the *harness source* the
        # consumer borrows from, which is the harness repository by design
        # (root/lightweight-policy.example.json asks for exactly that in
        # REPLACE_WITH_CHANGE_HARNESS_REPOSITORY). Matching the raw text made
        # every correctly-filled consumer look like it had inherited the
        # factory's identity: a new adopter following the scaffold got a FAIL
        # they could not fix without editing a field that is supposed to say
        # this. The reuse block is therefore dropped before the identity tokens
        # are looked for; whether it points at the right ref is a separate
        # check, not an identity question.
        # ``boundary_allowlist[].approved_by`` records *who approved a policy*,
        # not which deployment the tree came from: every adopter that filled a
        # real reviewer name carries the harness maintainer's handle there, and
        # matching it made a correct tree FAIL for a fact it could not change
        # without lying about its own approval trail. Only the value of that one
        # key is dropped; every other field is still searched verbatim.
        scanned = _without_person_fields(_without_reuse_block(text))
        offenders.extend(f"{path.name}: {token}" for token in FACTORY_IDENTITY_TOKENS if token in scanned)
    if offenders:
        return FAIL, "live root inherits another deployment's identity: " + "; ".join(offenders)
    # A tree that only ran `ch onboard --apply` and filled nothing in is not
    # deployable: gates.lock carries every gate digest and trust-policy.json the
    # root fingerprint as REPLACE_WITH_ markers, and a consumer that fills just
    # the three yaml roots would otherwise be told it is healthy.
    placeholders = []
    for path in live:
        text = path.read_text(encoding="utf-8", errors="replace")
        found = [" ".join(token.split()) for token in sorted(set(_placeholder_tokens(text)))]
        placeholders.extend(f"{path.name}: {token}" for token in found)
    if placeholders:
        return FAIL, (
            "live root still has unfilled scaffold placeholders (fill or remove them "
            "before deploying): " + "; ".join(placeholders)
        )
    return PASS, (
        f"{len(live)} live root file(s) carry no factory App ids, trustee ids, "
        "fingerprints, or REPLACE_WITH_ placeholders"
    )


_REUSE_BLOCK = re.compile(
    r'"reuse"\s*:\s*\{(?:[^{}]|\{[^{}]*\})*\}', re.DOTALL)


def _without_reuse_block(text: str) -> str:
    """``text`` with the policy's ``reuse`` object removed.

    Only JSON documents carry it (``root/lightweight-policy.json``); for a YAML
    file there is no such key and the text comes back unchanged, which keeps
    this a cheap no-op for the files that never had the problem.
    """

    return _REUSE_BLOCK.sub('"reuse": {}', text)


_PERSON_FIELD = re.compile(r'("approved_by"\s*:\s*)"[^"]*"')


def _without_person_fields(text: str) -> str:
    """``text`` with the *value* of ``approved_by`` blanked out.

    ``approved_by`` names the person or handle that approved a policy entry
    (``boundary_allowlist`` in ``root/lightweight-policy.json``); it says nothing
    about which deployment the tree descended from, so its value must not be
    read as a deployment identity. The key is kept and only the string is
    emptied, which leaves the document shape intact for the remaining checks.
    Only this one field is touched: a factory App id, fingerprint, or org name
    anywhere else in the file is still an offender. Text that is not JSON (the
    yaml roots) simply does not match and comes back unchanged, so this is a
    safe no-op there.
    """

    return _PERSON_FIELD.sub(r'\1""', text)


def _placeholder_tokens(text: str) -> list[str]:
    """Return every scaffold placeholder in ``text``, one spelling each.

    A digest placeholder reads ``sha256:REPLACE_WITH_COMPUTED_DIGEST`` so the
    reader can grep for exactly what the file says.
    """
    return re.findall(PLACEHOLDER_PATTERN, text)


def _check_branch_policy(
    checks: list[dict[str, str]],
    transport: Transport,
    repo: str,
    environment: str,
    environment_body: dict[str, Any],
    token: str,
) -> None:
    policy = environment_body.get("deployment_branch_policy")
    if not isinstance(policy, dict):
        _add(
            checks,
            "branch-policy",
            FAIL,
            "environment has no deployment branch policy; any branch can deploy. Restrict it to an explicit custom policy for 'main'.",
        )
        return

    if policy.get("protected_branches") is True:
        _add(
            checks,
            "branch-policy",
            FAIL,
            "deployment uses protected branches, which does not prove that only 'main' can deploy; replace it with an explicit custom branch policy for 'main'.",
        )
        return

    if policy.get("custom_branch_policies") is not True:
        _add(
            checks,
            "branch-policy",
            FAIL,
            "deployment branch policy is not an explicit custom policy; restrict deployments to 'main'.",
        )
        return

    url = _repo_url(repo, "environments", environment, "deployment-branch-policies")
    status, body = _fetch(transport, url, token)
    if status != 200:
        _add(
            checks,
            "branch-policy",
            FAIL,
            f"could not list deployment branch policies ({_http_reason(status, body)}); grant environment read access",
        )
        return
    policies = body.get("branch_policies")
    if not isinstance(policies, list):
        _add(
            checks,
            "branch-policy",
            FAIL,
            "unexpected deployment branch policy response; cannot verify that only 'main' can deploy",
        )
        return
    total = body.get("total_count")
    if isinstance(total, bool) or not isinstance(total, int) or total != len(policies):
        _add(
            checks,
            "branch-policy",
            FAIL,
            "unexpected deployment branch policy response; total_count does not match the returned policy list",
        )
        return

    labels: list[str] = []
    for item in policies:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            _add(
                checks,
                "branch-policy",
                FAIL,
                "unexpected deployment branch policy entry; cannot verify that only 'main' can deploy",
            )
            return
        entry_type = item.get("type")
        type_label = entry_type if isinstance(entry_type, str) and entry_type else "unknown"
        labels.append(f"{item['name']} ({type_label})")

    exactly_main = (
        len(policies) == 1
        and policies[0].get("name") == "main"
        and policies[0].get("type") == "branch"
    )
    if exactly_main:
        _add(checks, "branch-policy", PASS, "deployment branch policy allows exactly 'main'")
        return

    allowed = ", ".join(labels) if labels else "none"
    _add(
        checks,
        "branch-policy",
        FAIL,
        f"deployment branch policy must allow exactly 'main' (type 'branch'); found: {allowed}",
    )


def _check_environment_secrets(
    checks: list[dict[str, str]],
    transport: Transport,
    repo: str,
    environment: str,
    token: str,
) -> None:
    url = _repo_url(repo, "environments", environment, "secrets")
    status, body = _fetch(transport, url, token)
    if status != 200:
        _add(
            checks,
            "environment-secrets",
            FAIL,
            f"could not list environment secret names ({_http_reason(status, body)}); grant environment/secrets read access",
        )
        return
    present, problem = _secret_names(body)
    if problem is not None:
        _add(
            checks,
            "environment-secrets",
            FAIL,
            "cannot verify environment secret names: " + problem,
        )
        return
    missing = [
        name for name in REQUIRED_ENVIRONMENT_SECRETS if name.lower() not in present
    ]
    if missing:
        _add(
            checks,
            "environment-secrets",
            FAIL,
            "missing environment secret name(s): " + ", ".join(missing),
        )
        return
    _add(
        checks,
        "environment-secrets",
        PASS,
        f"all {len(REQUIRED_ENVIRONMENT_SECRETS)} required environment secret names are present (values were not read)",
    )


def _check_repository_secrets(
    checks: list[dict[str, str]],
    transport: Transport,
    repo: str,
    token: str,
) -> None:
    url = _repo_url(repo, "actions", "secrets")
    status, body = _fetch(transport, url, token)
    if status != 200:
        _add(
            checks,
            "repository-secrets",
            FAIL,
            f"could not list repository-level secret names ({_http_reason(status, body)}); cannot confirm no privileged repository-scoped copies",
        )
        return
    present, problem = _secret_names(body)
    if problem is not None:
        _add(
            checks,
            "repository-secrets",
            FAIL,
            "cannot confirm that repository-scoped copies are absent: " + problem,
        )
        return
    overlap = [
        name for name in REQUIRED_ENVIRONMENT_SECRETS if name.lower() in present
    ]
    if overlap:
        _add(
            checks,
            "repository-secrets",
            FAIL,
            "repository-level secrets with the same required names still exist; remove them: "
            + ", ".join(overlap),
        )
        return
    _add(
        checks,
        "repository-secrets",
        PASS,
        "no repository-level copies of the required environment secret names were found",
    )


def _ledger_audit_module():
    import importlib.util

    path = REPO_ROOT / "tools" / "required_check_audit.py"
    spec = importlib.util.spec_from_file_location("change_harness_ledger_audit_doctor", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("ledger audit tool is unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    return module


def _ledger_ruleset_ref(document: dict[str, Any]) -> bool:
    conditions = document.get("conditions")
    ref_name = conditions.get("ref_name") if isinstance(conditions, dict) else None
    include = ref_name.get("include") if isinstance(ref_name, dict) else None
    return isinstance(include, list) and "refs/heads/ledger" in include


def _check_ledger_protection(
    checks: list[dict[str, str]],
    transport: Transport,
    repo: str,
    token: str,
    expected_merger_app: int | None = None,
) -> None:
    url = _repo_url(repo, "rulesets")
    status, body = _fetch_any(transport, url, token)
    if status != 200 or not isinstance(body, list):
        detail = _message(body) if isinstance(body, dict) else ""
        reason = f"HTTP {status}: {detail}" if detail else f"HTTP {status}"
        _add(
            checks,
            "ledger-protection",
            FAIL,
            f"could not read repository rulesets ({reason}); "
            "the token needs administration/rulesets read access",
        )
        return
    ledger_rulesets: list[dict[str, Any]] = []
    for entry in body:
        if not isinstance(entry, dict):
            continue
        ruleset_id = entry.get("id")
        if isinstance(ruleset_id, bool) or not isinstance(ruleset_id, int) or ruleset_id <= 0:
            continue
        detail_url = _repo_url(repo, "rulesets", str(ruleset_id))
        detail_status, detail = _fetch_any(transport, detail_url, token)
        if detail_status != 200 or not isinstance(detail, dict):
            detail_message = _message(detail) if isinstance(detail, dict) else ""
            reason = f"HTTP {detail_status}: {detail_message}" if detail_message else f"HTTP {detail_status}"
            _add(
                checks,
                "ledger-protection",
                FAIL,
                f"could not read ruleset {ruleset_id} ({reason})",
            )
            return
        if _ledger_ruleset_ref(detail):
            ledger_rulesets.append(detail)
    if not ledger_rulesets:
        _add(
            checks,
            "ledger-protection",
            FAIL,
            "ledger branch is unprotected: no ruleset targets refs/heads/ledger; "
            "create the dedicated ledger protection ruleset",
        )
        return
    if len(ledger_rulesets) > 1:
        _add(
            checks,
            "ledger-protection",
            FAIL,
            "multiple rulesets target refs/heads/ledger; keep exactly one ledger ruleset",
        )
        return
    try:
        audit = _ledger_audit_module()
        report = audit.audit_ledger_document(
            ledger_rulesets[0],
            expected_merger_app_id=expected_merger_app,
            branch="ledger",
        )
    except Exception as exc:  # pragma: no cover - defensive
        _add(checks, "ledger-protection", FAIL, f"ledger audit failed: {exc}")
        return
    if not report.ok:
        detail = "; ".join(f"{item.code}: {item.message}" for item in report.errors)
        _add(checks, "ledger-protection", FAIL, detail)
        return
    actor = report.bypass_actors[0] if report.bypass_actors else {}
    _add(
        checks,
        "ledger-protection",
        PASS,
        f"ledger protected by ruleset {ledger_rulesets[0].get('name')!r} "
        f"with merger App Integration {actor.get('actor_id')}; no user/admin bypass",
    )


def run_doctor(
    repo: str,
    environment: str,
    profile_path: Path | str,
    *,
    token: str | None,
    token_env: str = DEFAULT_TOKEN_ENV,
    transport: Transport | None = None,
    root_dir: Path | str | None = None,
    ledger_merger_app: int | None = None,
) -> dict[str, Any]:
    checks: list[dict[str, str]] = []
    profile = Path(profile_path)
    # The local tree checks target the tree under inspection. Defaulting to
    # REPO_ROOT keeps the historical behavior when no --root-dir is supplied.
    root = Path(root_dir).resolve() if root_dir is not None else REPO_ROOT

    status, reason = check_profile(profile)
    _add(checks, "profile", status, reason)

    for name, check in (
        ("root-instance", check_root_instance),
        ("template-identity", check_template_identity),
        ("live-root-identity", check_live_root_identity),
    ):
        status, reason = check(root)
        _add(checks, name, status, reason)

    if _workflow_caller_text(root, "change-harness-verdict.yml") is not None or _workflow_caller_text(
        root, "change-harness-pr.yml"
    ) is not None:
        status, reason = check_runner_split(root)
        _add(checks, "runner-split", status, reason)

    owner, separator, name = repo.partition("/")
    repository_ok = bool(separator and owner and name and "/" not in name)
    if repository_ok:
        _add(checks, "repository", PASS, f"repository is {repo}")
    else:
        _add(
            checks,
            "repository",
            FAIL,
            f"repository must be owner/name, got {repo!r}",
        )

    def finish() -> dict[str, Any]:
        local = [check for check in checks if check["layer"] == LOCAL]
        remote = [check for check in checks if check["layer"] == REMOTE]
        local_status = _layer_status(local)
        remote_status = _layer_status(remote)
        failed = [check for check in checks if check["status"] == FAIL]
        warned = [check for check in checks if check["status"] == WARN]
        # The overall status is the worst of the layers that ran. SKIP is not a
        # failure -- an unrun layer says nothing about the tree -- but it is
        # also never folded into PASS, which is why it has its own field.
        overall = FAIL if failed else WARN if warned else PASS
        return {
            "schema": SCHEMA,
            "repository": repo,
            "environment": environment,
            "profile": _profile_display(profile, root),
            "status": overall,
            "ok": not failed,
            "local_status": local_status,
            "remote_status": remote_status,
            "local_ok": local_status != FAIL,
            "remote_ok": remote_status in {PASS, WARN},
            "counts": {
                "pass": len(checks) - len(failed) - len(warned),
                "warn": len(warned),
                "fail": len(failed),
            },
            "checks": checks,
        }

    if not token:
        # No token means the remote layer is not applicable. It contributes no
        # checks and reads as SKIP, not as a FAIL and not as a PASS.
        return finish()

    if not repository_ok:
        # A token is present, so the remote layer applies, but a malformed slug
        # means no remote check can be addressed. The token is still reported
        # for what it is, and the empty remote layer must not read as PASS, so
        # it is failed closed here.
        _add(checks, TOKEN_CHECK, PASS, f"token loaded from {token_env} (value not printed)")
        _add(
            checks,
            "remote-unaddressed",
            FAIL,
            f"no remote check can run without a valid owner/name repository, got {repo!r}",
        )
        return finish()

    _add(checks, TOKEN_CHECK, PASS, f"token loaded from {token_env} (value not printed)")

    transport = transport or urllib_transport
    environment_url = _repo_url(repo, "environments", environment)
    try:
        status, environment_body = _fetch(transport, environment_url, token)
    except TransportError as exc:
        _add(checks, "transport", FAIL, f"GitHub API request failed: {exc}")
        return finish()

    if status == 404:
        _add(
            checks,
            "environment",
            FAIL,
            f"environment {environment!r} does not exist in {repo}; create it and restrict deployment to 'main'",
        )
        return finish()
    if status != 200:
        _add(
            checks,
            "environment",
            FAIL,
            f"could not read environment {environment!r} ({_http_reason(status, environment_body)}); the token needs environment read access",
        )
        return finish()
    _add(checks, "environment", PASS, f"environment {environment!r} exists")
    if environment_body.get("can_admins_bypass") is not False:
        _add(
            checks,
            "environment-admin-bypass",
            FAIL,
            "environment admins can bypass protection rules; disable admin bypass",
        )

    try:
        _check_branch_policy(checks, transport, repo, environment, environment_body, token)
        _check_environment_secrets(checks, transport, repo, environment, token)
        _check_repository_secrets(checks, transport, repo, token)
        _check_ledger_protection(checks, transport, repo, token, ledger_merger_app)
    except TransportError as exc:
        _add(checks, "transport", FAIL, f"GitHub API request failed: {exc}")
    return finish()


def render_human(result: dict[str, Any]) -> str:
    lines = [
        f"change-harness doctor: repository={result['repository']} environment={result['environment']}",
    ]
    for check in result["checks"]:
        lines.append(f"{check['status']:<4} {check['name']}: {check['reason']}")
    counts = result["counts"]
    lines.append(
        f"RESULT: {result['status']} (pass={counts['pass']} warn={counts['warn']} fail={counts['fail']})"
    )
    # The per-layer line is not a duplicate of RESULT: RESULT is the worst
    # status that ran, and SKIP is invisible there. Without this line a person
    # with a clean local layer and no token has no way to tell that the remote
    # layer was never checked.
    lines.append(f"LAYERS: local={result['local_status']} remote={result['remote_status']}")
    if result["remote_status"] == SKIP:
        lines.append(
            "NOTE: remote checks were not run (no token); they did not pass. "
            "Set a read-only token and re-run to check the environment."
        )
    return "\n".join(lines)


def _resolve_profile(value: str | None, root: Path) -> Path:
    if value is None:
        return root / DEFAULT_PROFILE_REL
    path = Path(value)
    if path.is_absolute():
        return path
    # A relative profile is part of the tree under inspection, so resolve it
    # against that root rather than the caller's current working directory.
    candidate = root / path
    if candidate.exists():
        return candidate
    return path


def exit_code(result: dict[str, Any]) -> int:
    """0 when no layer that ran failed, 1 when any check failed.

    A SKIP layer is not a failure: it did not run, so it neither passes nor
    fails the run. Callers must not read exit 0 as "remote verified" -- the
    ``remote_status`` field is where that is stated.
    """
    return 0 if result["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="change-harness-doctor",
        description="Read-only readiness check for the privileged environment and R1 prerequisites.",
    )
    parser.add_argument("--repo", required=True, help="GitHub repository as owner/name")
    parser.add_argument(
        "--environment",
        default=DEFAULT_ENVIRONMENT,
        help=f"protected environment name (default: {DEFAULT_ENVIRONMENT})",
    )
    parser.add_argument(
        "--profile",
        help=f"verification profile path (default: {DEFAULT_PROFILE_REL.as_posix()})",
    )
    parser.add_argument(
        "--root-dir",
        type=Path,
        help=(
            "root of the consumer tree to inspect; local root checks and relative "
            "profile paths resolve against it (default: this tool's own repository)"
        ),
    )
    parser.add_argument(
        "--token-env",
        default=DEFAULT_TOKEN_ENV,
        help=f"environment variable holding a read-only GitHub token (default: {DEFAULT_TOKEN_ENV})",
    )
    parser.add_argument(
        "--ledger-merger-app",
        type=int,
        help="expected merger App integration id for ledger protection bypass",
    )
    parser.add_argument("--json", action="store_true", dest="json_output", help="emit deterministic JSON")
    args = parser.parse_args(argv)

    root = args.root_dir.resolve() if args.root_dir is not None else REPO_ROOT
    token = os.environ.get(args.token_env)
    result = run_doctor(
        args.repo,
        args.environment,
        _resolve_profile(args.profile, root),
        token=token,
        token_env=args.token_env,
        root_dir=root,
        ledger_merger_app=args.ledger_merger_app,
    )
    if args.json_output:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(render_human(result))
    return exit_code(result)


if __name__ == "__main__":
    raise SystemExit(main())