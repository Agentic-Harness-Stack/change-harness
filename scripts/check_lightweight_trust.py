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
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

POLICY_SCHEMA = "change-harness/lightweight-policy/v0.1"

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
    ``scripts/root_keygen.mjs`` so the value a root ceremony prints is the value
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

    checks["reuse-sha"] = document.get("reuse", {}).get("ref") == workflow_sha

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
    )
    stream = sys.stdout if result["ok"] else sys.stderr
    print(json.dumps(result, indent=2, sort_keys=True), file=stream)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
