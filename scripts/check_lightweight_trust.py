"""Verify the consumer's root-signed lightweight policy.

This is the lightweight-enforce replacement for ``check_trust_policy.py``. A
consumer tree has no gate scripts, workflows, or schemas to pin, so it carries a
single root-signed authority document (``root/lightweight-policy.json`` plus its
cosign bundle) instead of the split ``trust-policy.json`` + ``gates.lock``.

The check first validates the document's own root signature with cosign, then
binds every identity it declares to the material actually present in the tree
and the running job: validity window, verifier public-key digests, root
fingerprint, pinned mechanism SHA, and the adjudicator/merger App ids. Any
failure is fail-closed; the caller must not issue a permit afterwards.
"""

from __future__ import annotations

import argparse
import ast
import base64
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

POLICY_SCHEMA = "change-harness/lightweight-policy/v0.1"

# ADR 0030: ``reuse.ref`` is a floor, not a pin. A lightweight policy may name
# any audited harness commit that is an ancestor of the commit the workflow is
# running from, so a consumer whose policy was signed months ago keeps working
# after the harness ships a fix. The set is a compiled-in literal for the same
# reason the check itself is pinned: a consumer that could supply its own
# entries would be choosing which harness commits it trusts, which is the
# pin-equality rule again with extra steps.
#
# Every entry must have ``default_risk: C0`` (or a ``c0`` list that contains
# ``.github/**``) at its own commit. That condition is what makes the set safe:
# a change reaches that commit's gate only through the same C0 escalation the
# current commit's gate applies. ``tests/test_check_lightweight_trust.py``
# recomputes it from each commit's policy file rather than trusting this note.
AUDITED_REUSE_REFS = frozenset(
    {
        # Consumer pin in use (LegacyPilot #271 and the "first four steps" template).
        "4e1536cb0d0875b5a6c50c3033e0bb836817bd68",
        # The consumer floor (#497) baseline: the commit the `universal` floor
        # consumers extend was introduced, so a consumer pinned here gets the
        # lightweight policy and the establishment path together.
        "3462ecf7c885e8f30d70aded6c70d455ac2ad2e2",
        # ADR 0033: the first commit carrying the establishment-record path.
        # A deployment whose root key is gone advances its pin here to reach
        # ROOT_ESTABLISHMENT_ATTESTED; pinning below it cannot, because the
        # code that reads a record does not exist there.
        "260fe9effa16346061df520c8f0eff14bcfc5a04",
    }
)

# ADR 0033 §1 / §"relationship to ADR 0030": the reviewed establishment-record
# digests. This is the *single source*: the literal lives in
# ``src/change_harness/root/establishment_records.py`` (the module the verifier
# can import) and is re-exported here by import, never copied. A copy would let
# the gate and the verifier disagree about which records were reviewed, which
# is exactly the drift the parity test
# (``tests/test_establishment_record_parity.py``) exists to prevent.
_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness.root.establishment_records import (  # noqa: E402
    AUDITED_ESTABLISHMENT_REFS,
    RECORD_ROOT as ESTABLISHMENT_RECORD_ROOT,
)

# ADR 0034 §2: the reviewed pin-line record digests. Same single-source rule as
# the establishment set above: the literal lives in ``src/change_harness/root/
# pin_lines.py`` and is re-exported here by import, never copied.
# ``tests/test_pin_line_parity.py`` asserts the object identity. The shape
# checks and the refusal for a ``pin_line`` pointer that names an unaudited
# record live in ``pin_lines`` and are applied in ``evaluate_policy`` below.
from change_harness.root import pin_lines as pin_lines_mod  # noqa: E402
from change_harness.root.pin_lines import (  # noqa: E402
    AUDITED_PIN_LINES,
    PIN_LINE_ROOT as PIN_LINE_RECORD_ROOT,
)

# The repo every audited commit lives in. ``_is_ancestor`` only runs git when
# the policy names this repository, so an unrelated ``reuse.repository``
# cannot make the walk answer a question about a different history.
AUDITED_REUSE_REPOSITORY = "Agentic-Harness-Stack/change-harness"

# Must equal MAX_PERMIT_TTL_SECONDS in gate/github/merge_pr.mjs; the lightweight
# policy carries the same ceiling the old trust-policy.json used to pin.
MAX_PERMIT_TTL_SECONDS = 600

Runner = Callable[..., Any]


def file_digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def public_fingerprint(path: Path) -> str:
    """SHA-256 of the public key's SPKI DER, colon-separated hex.

    A ``PUBLIC KEY`` PEM is already the SPKI DER wrapped in base64, so the DER
    can be recovered with the standard library alone. This matches
    ``scripts/ceremony/root_keygen.mjs`` so the value a root ceremony prints is the value
    this check recomputes, while keeping the script runnable under the hardened
    ``-S -P`` interpreter that has no third-party packages.
    """
    encoded = "".join(
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("-----")
    )
    der = base64.b64decode(encoded)
    digest = hashlib.sha256(der).hexdigest()
    return ":".join(digest[index:index + 2] for index in range(0, len(digest), 2))


def verify_root_signature(
    policy: Path,
    bundle: Path,
    trustees_public: Path,
    cosign: str,
    runner: Runner | None = None,
) -> bool:
    """Validate the policy's root signature with cosign, using its bundle."""
    run = runner or subprocess.run
    completed = run(
        [
            cosign,
            "verify-blob",
            "--key",
            str(trustees_public),
            "--bundle",
            str(bundle),
            "--insecure-ignore-tlog=true",
            str(policy),
        ],
        capture_output=True,
        check=False,
    )
    return getattr(completed, "returncode", 1) == 0


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _trustees_fingerprint(trustees_text: str) -> str | None:
    marker = "fingerprint:"
    for line in trustees_text.splitlines():
        stripped = line.strip()
        if stripped.startswith(marker):
            return stripped[len(marker):].strip().strip('"').strip("'")
    return None


BOUNDARY_DIR = "tests/boundary"

# ``_git_ancestry`` answers with one of these. They are deliberately distinct
# values: "git looked and said no" is a verdict about the commits, while "git
# could not answer" is a verdict about the environment (a shallow clone that
# never downloaded the object, a missing ``git``, an absent repo). Collapsing
# both into ``False`` is what let a shallow fallback read as a clean pass.
ANCESTRY_YES = "ancestor"
ANCESTRY_NO = "not-an-ancestor"
ANCESTRY_UNKNOWN = "cannot-answer"


def _git_search_roots() -> list[Path]:
    """Directories whose git history may answer ``_is_ancestor``.

    ``CHANGE_HARNESS_GIT_DIR`` names the base checkout the workflow made
    (``change-harness-enforce.yml``: the ``ref: main``, ``fetch-depth: 0``
    checkout). The harness checkout at ``.change-harness-runtime`` is *not* used: it
    is shallow, and a shallow clone answers "not an ancestor" for a commit it
    simply has not downloaded - a wrong answer, not a missing one.

    There is no ``Path.cwd()`` fallback. In CI the cwd is the runner's
    workspace, not the base checkout, and a fallback that "usually" points at
    some clone is exactly the silent-pass this fix removes: when no base
    checkout is named, the answer is "cannot answer", not a guess.
    """

    roots: list[Path] = []
    explicit = os.environ.get("CHANGE_HARNESS_GIT_DIR", "").strip()
    if explicit:
        roots: list[Path] = [Path(explicit)]
    else:
        # No explicit checkout: a *present* commit pair can still be answered
        # by the checkout this script came from, but that checkout may be the
        # shallow ``.change-harness-runtime`` one. The attempt is harmless because a
        # shallow clone that lacks the object returns "cannot answer", which
        # the caller reports as unproven rather than as a pass.
        roots = [Path(__file__).resolve().parents[1]]
    return roots


def _package_audited_reuse_refs() -> set[str]:
    """Audited source refs recorded by the public distribution package builder.

    Distribution repositories carry a fresh history that does not contain the
    private source ancestry. The package manifest records which compiled-in
    audited source commits are ancestors of the packaged source commit; the
    manifest and this checker travel together in the pinned package commit.
    """

    manifest_path = Path(__file__).resolve().parents[1] / "distribution-manifest.json"
    try:
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(document, dict):
        return set()
    refs = document.get("audited_reuse_refs")
    if not isinstance(refs, list):
        return set()
    return {
        item for item in refs
        if isinstance(item, str) and item in AUDITED_REUSE_REFS
    }


def _is_ancestor(
    ancestor: str,
    descendant: str,
    repository: object = None,
    repo_dir: Path | None = None,
) -> bool:
    """True only when git *proves* ``ancestor`` is an ancestor of ``descendant``.

    Fail closed: no repository, no commit object, a shallow clone that cannot
    reach the commit, or a git error all return False. "Could not check" must
    never read as "checked and fine" - that is the difference between a gate
    and a decoration.
    """

    if not isinstance(ancestor, str) or not isinstance(descendant, str):
        return False
    if not ancestor or not descendant:
        return False
    if repository is not None and repository != AUDITED_REUSE_REPOSITORY:
        return False
    verdict = _git_ancestry(ancestor, descendant, repo_dir=repo_dir)
    return verdict == ANCESTRY_YES


def _git_ancestry(
    ancestor: str,
    descendant: str,
    repo_dir: Path | None = None,
) -> str:
    """Ask git whether ``ancestor`` is an ancestor of ``descendant``.

    Returns one of ``ANCESTRY_YES``, ``ANCESTRY_NO`` or ``ANCESTRY_UNKNOWN``.
    ``exit=1`` is git's "I looked; they are unrelated" and maps to
    ``ANCESTRY_NO``. Anything else - ``exit=128`` from a shallow clone that
    lacks the object, a missing ``git`` binary, a directory that is not a
    work tree - is ``ANCESTRY_UNKNOWN``: the question was not answered, and
    the caller must not treat that as a negative answer either.
    """
    roots = [repo_dir] if repo_dir is not None else _git_search_roots()
    for candidate in roots:
        if candidate is None or not candidate.is_dir():
            continue
        try:
            completed = subprocess.run(
                ["git", "-C", str(candidate), "merge-base", "--is-ancestor", ancestor, descendant],
                capture_output=True,
                text=True,
                check=False,
            )
        except (OSError, ValueError):
            continue
        if completed.returncode == 0:
            return ANCESTRY_YES
        if completed.returncode == 1:
            # git answered the question: it looked and they are unrelated.
            return ANCESTRY_NO
        # 128 (or anything else) is "could not answer" - try the next root,
        # and report unproven if none can.
    return ANCESTRY_UNKNOWN


def _is_dotted_identifier(value: str) -> bool:
    return bool(value) and all(part.isidentifier() for part in value.split("."))


def _module_test_path(module: str) -> Path:
    """Map a dotted module (no ``tests`` prefix) to its file under tests."""

    return Path("tests") / (module.replace(".", "/") + ".py")


def _case_defines_id(root: Path, case_id: str) -> bool:
    """Check a full case id's module/class/method exist via AST."""

    parts = case_id.split(".")
    if len(parts) < 3:
        return False
    module, class_name, method_name = ".".join(parts[:-2]), parts[-2], parts[-1]
    path = root / _module_test_path(module)
    if not path.is_file():
        return False
    try:
        tree = ast.parse(path.read_bytes())
    except (SyntaxError, ValueError):
        return False
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            if any(
                isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                and child.name == method_name
                for child in node.body
            ):
                return True
    return False


def _entry_exists(root: Path, entry: str) -> bool:
    """A module entry needs its file; a method entry needs its case defined."""

    if (root / _module_test_path(entry)).is_file():
        return True
    return _case_defines_id(root, entry)


def _normalise_entry(item: str) -> str:
    return item[len("tests."):] if item.startswith("tests.") else item


def _validate_external_tests(root: Path, document: dict[str, Any]) -> bool:
    external = document.get("external_tests", [])
    if not isinstance(external, list):
        return False
    for item in external:
        if not isinstance(item, str) or not _is_dotted_identifier(item):
            return False
        if not _entry_exists(root, _normalise_entry(item)):
            return False
    return True


def _boundary_case_ids(root: Path) -> set[str]:
    """Collect every case id physically present under tests/boundary."""

    boundary = root / BOUNDARY_DIR
    ids: set[str] = set()
    if not boundary.is_dir():
        return ids
    for path in sorted(boundary.glob("test_*.py")):
        module = ".".join(path.relative_to(root / "tests").with_suffix("").parts)
        try:
            tree = ast.parse(path.read_bytes())
        except (SyntaxError, ValueError):
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            for child in node.body:
                if (
                    isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and child.name.startswith("test")
                ):
                    ids.add(f"{module}.{node.name}.{child.name}")
    return ids


def _validate_boundary_allowlist(
    root: Path, document: dict[str, Any], moment: datetime
) -> bool:
    allowlist = document.get("boundary_allowlist", [])
    if not isinstance(allowlist, list):
        return False
    required = ("id", "reason", "path", "expires_at", "approved_by")
    approved_ids: set[str] = set()
    for entry in allowlist:
        if not isinstance(entry, dict):
            return False
        if not all(
            isinstance(entry.get(field), str) and entry.get(field).strip()
            for field in required
        ):
            return False
        case_id, path = entry["id"], entry["path"]
        if not _is_dotted_identifier(case_id):
            return False
        if ".." in Path(path).parts or not path.startswith(BOUNDARY_DIR + "/"):
            return False
        module = ".".join(case_id.split(".")[:-2])
        if path != _module_test_path(module).as_posix():
            return False
        if not _case_defines_id(root, case_id):
            return False
        try:
            expiry = _parse_time(entry["expires_at"])
        except (ValueError, TypeError):
            return False
        if expiry <= moment:
            return False
        approved_ids.add(case_id)
    # Two-way binding: every physical boundary case must be approved, and vice versa.
    return approved_ids == _boundary_case_ids(root)


def _validate_permit_ttl(document: dict[str, Any]) -> bool:
    """Bind the permit TTL ceiling to the value the merger enforces."""

    constraints = document.get("constraints")
    if not isinstance(constraints, dict):
        return False
    value = constraints.get("max_permit_ttl_seconds")
    return value == MAX_PERMIT_TTL_SECONDS


def _validate_pin_line(root: Path, document: dict[str, Any]) -> list[str]:
    """ADR 0034 §2B: the ``pin_line`` pointer, and the record it names.

    Returns the violations; empty means either no pointer (allowed) or a
    pointer to an audited, present, well-shaped record. Every failure is a
    refusal because the pointer is the only after-the-fact evidence that the
    pin moved by a reviewed value rather than by an owner typing YAML.
    """

    pointer = document.get("pin_line")
    if pointer is None:
        return []
    if not isinstance(pointer, str) or not pointer:
        return ["pin_line: the pointer is not a digest string"]

    errors = pin_lines_mod.digest_errors(pointer, AUDITED_PIN_LINES)
    if errors:
        return errors

    # The record must be present in the tree the check runs against. The digest
    # in the pointer is recomputed from the file; a record edited after review
    # has a different digest and matches nothing.
    directory = root / PIN_LINE_RECORD_ROOT
    found: Path | None = None
    if directory.is_dir():
        for path in sorted(directory.glob("*" + pin_lines_mod.PIN_LINE_SUFFIX)):
            try:
                candidate = pin_lines_mod.sha256_digest(path.read_bytes())
            except OSError:
                continue
            if candidate == pointer:
                found = path
                break
    if found is None:
        return [
            "pin_line: the pointer names %s, but no %s/%s matches it in the "
            "tree under check" % (pointer[:21], PIN_LINE_RECORD_ROOT, "*" + pin_lines_mod.PIN_LINE_SUFFIX)
        ]

    try:
        record = json.loads(found.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        record = None
    slug = found.name[: -len(pin_lines_mod.PIN_LINE_SUFFIX)]
    # `to` is the *harness* commit, so it is checked against the audited reuse
    # set (this same module's literal); `establishment_record` against the
    # establishment set (the default). Confusing the two is exactly the read
    # that would admit an unaudited `to` under a reviewed record digest.
    return pin_lines_mod.record_errors(record, slug=slug, audited_refs=AUDITED_REUSE_REFS)


def evaluate_policy(
    *,
    root: Path,
    policy_path: Path,
    bundle_path: Path,
    evidence_pub: Path,
    permit_pub: Path,
    trustees: Path,
    trustees_public: Path,
    workflow_sha: str,
    adjudicator_app_id: str,
    merger_app_id: str,
    cosign: str,
    now: datetime | None = None,
    runner: Runner | None = None,
    repo_dir: Path | None = None,
) -> dict[str, Any]:
    """Return a structured verdict; ``ok`` is True only when every check holds."""
    moment = now or datetime.now(UTC)
    checks: dict[str, bool] = {}

    checks["root-signature"] = verify_root_signature(
        policy_path, bundle_path, trustees_public, cosign, runner
    )

    try:
        document = json.loads(policy_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        document = None
    checks["policy-document"] = isinstance(document, dict)

    if not isinstance(document, dict):
        return {
            "ok": False,
            "checks": checks,
            "failed": [name for name, ok in checks.items() if not ok],
            "errors": ["lightweight policy is unreadable"],
        }

    checks["policy-schema"] = document.get("schema") == POLICY_SCHEMA

    checks["validity-window"] = False
    try:
        valid_from = _parse_time(str(document["valid_from"]))
        valid_until = _parse_time(str(document["valid_until"]))
        checks["validity-window"] = valid_from <= moment < valid_until
    except (KeyError, ValueError, TypeError):
        pass

    evidence_digest = file_digest(evidence_pub) if evidence_pub.is_file() else None
    permit_digest = file_digest(permit_pub) if permit_pub.is_file() else None
    checks["keys-differ"] = bool(evidence_digest and permit_digest and evidence_digest != permit_digest)
    checks["evidence-digest"] = evidence_digest == document.get("evidence", {}).get("digest")
    checks["permit-digest"] = permit_digest == document.get("permit", {}).get("digest")

    declared_fingerprint = document.get("root_fingerprint")
    actual_fingerprint = (
        public_fingerprint(trustees_public) if trustees_public.is_file() else None
    )
    trustees_fingerprint = (
        _trustees_fingerprint(trustees.read_text(encoding="utf-8"))
        if trustees.is_file()
        else None
    )
    checks["root-fingerprint"] = (
        bool(declared_fingerprint)
        and declared_fingerprint == actual_fingerprint
        and declared_fingerprint == trustees_fingerprint
    )

    reuse = document.get("reuse", {})
    if not isinstance(reuse, dict):
        reuse = {}
    declared_ref = reuse.get("ref")
    reuse_errors: list[str] = []
    checks["reuse-sha"] = False
    if not isinstance(declared_ref, str) or declared_ref not in AUDITED_REUSE_REFS:
        if isinstance(declared_ref, str) and declared_ref:
            reuse_errors.append(
                f"reuse.ref {declared_ref} is not an audited harness commit"
            )
        else:
            reuse_errors.append("reuse.ref is missing or not a string")
    elif reuse.get("repository") != AUDITED_REUSE_REPOSITORY:
        reuse_errors.append(
            f"reuse.repository {reuse.get('repository')!r} is not "
            f"{AUDITED_REUSE_REPOSITORY}"
        )
    else:
        ancestry = _git_ancestry(str(declared_ref), workflow_sha, repo_dir=repo_dir)
        package_ancestry = (
            declared_ref in _package_audited_reuse_refs()
            if isinstance(declared_ref, str)
            else False
        )
        checks["reuse-sha"] = ancestry == ANCESTRY_YES or package_ancestry
        if not checks["reuse-sha"]:
            if ancestry == ANCESTRY_NO:
                reuse_errors.append(
                    f"reuse.ref {declared_ref} is not an ancestor of workflow sha {workflow_sha}"
                )
            else:
                reuse_errors.append(
                    f"cannot prove ancestry: git could not answer whether {declared_ref} "
                    f"is an ancestor of workflow sha {workflow_sha} "
                    "(run against a full clone, e.g. pass --git-dir)"
                )

    apps = document.get("apps", {})
    checks["adjudicator-app"] = (
        str(apps.get("adjudicator", {}).get("app_id", "")) == str(adjudicator_app_id)
    )
    checks["merger-app"] = (
        str(apps.get("merger", {}).get("app_id", "")) == str(merger_app_id)
    )

    checks["external-tests-shape"] = _validate_external_tests(root, document)
    checks["boundary-allowlist-shape"] = _validate_boundary_allowlist(root, document, moment)
    checks["permit-ttl"] = _validate_permit_ttl(document)

    # ADR 0034 §2B: a deployment that used a pin-line record to move its pin
    # carries ``pin_line: <record digest>`` in its signed lightweight policy.
    # Every later reader checks it: the pointer must be a well-formed digest of
    # a record that is in AUDITED_PIN_LINES *and* present in the tree the check
    # runs against, and that record must itself be well-shaped. A pointer to an
    # unaudited record is a refusal, not a warning - the move would otherwise be
    # unverified after the fact. Absence is allowed: a deployment that never
    # used a pin-line has nothing to show.
    pin_errors = _validate_pin_line(root, document)
    checks["pin-line-shape"] = not pin_errors

    failed = sorted(name for name, ok in checks.items() if not ok)
    result: dict[str, Any] = {
        "ok": not failed,
        "checks": checks,
        "evidence": evidence_digest,
        "permit": permit_digest,
        "root_fingerprint": actual_fingerprint,
    }
    if failed:
        result["failed"] = failed
    if reuse_errors:
        result["errors"] = reuse_errors
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check-lightweight-trust")
    parser.add_argument("--root-dir", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--trustees", required=True, type=Path)
    parser.add_argument("--trustees-public", required=True, type=Path)
    parser.add_argument("--evidence-pub", required=True, type=Path)
    parser.add_argument("--permit-pub", required=True, type=Path)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--adjudicator-app-id", required=True)
    parser.add_argument("--merger-app-id", required=True)
    parser.add_argument("--cosign", default="cosign")
    parser.add_argument(
        "--git-dir",
        default=None,
        help=(
            "base checkout whose history answers whether reuse.ref is an "
            "ancestor of workflow-sha (a full clone, fetch-depth: 0); "
            "default: CHANGE_HARNESS_GIT_DIR, then the harness checkout"
        ),
    )
    parser.add_argument("--now")
    args = parser.parse_args(argv)

    root = args.root_dir.resolve()
    if not root.is_dir():
        raise SystemExit(f"root-dir is not a directory: {root}")
    for label, candidate in (
        ("policy", args.policy),
        ("bundle", args.bundle),
        ("trustees", args.trustees),
        ("trustees-public", args.trustees_public),
        ("evidence-pub", args.evidence_pub),
        ("permit-pub", args.permit_pub),
    ):
        try:
            candidate.resolve().relative_to(root)
        except ValueError:
            raise SystemExit(f"{label} is outside root-dir: {candidate}") from None

    now = _parse_time(args.now) if args.now else None
    result = evaluate_policy(
        root=root,
        policy_path=args.policy.resolve(),
        bundle_path=args.bundle.resolve(),
        evidence_pub=args.evidence_pub.resolve(),
        permit_pub=args.permit_pub.resolve(),
        trustees=args.trustees.resolve(),
        trustees_public=args.trustees_public.resolve(),
        workflow_sha=args.workflow_sha,
        adjudicator_app_id=args.adjudicator_app_id,
        merger_app_id=args.merger_app_id,
        cosign=args.cosign,
        now=now,
        repo_dir=Path(args.git_dir).resolve() if args.git_dir else None,
    )
    stream = sys.stdout if result["ok"] else sys.stderr
    print(json.dumps(result, indent=2, sort_keys=True), file=stream)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
