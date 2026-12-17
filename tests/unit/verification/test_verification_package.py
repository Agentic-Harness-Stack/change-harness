"""Contract for the ``verification`` domain package.

The verifier, admission composition, attestation, signature, receipt, ledger,
permit, runtime, hidden-test/evidence, verification-report, and root-approval
evaluation modules moved from the flat ``change_harness`` package into
``change_harness.verification``. This test keeps the properties that made the
move safe:

* the canonical modules live in the package and import only lower domains
  (``evidence``, ``policy``, ``root``), never custody, the CLI, the local UI,
  the control-plane service, FastAPI, or a forge SDK;
* the historical flat import paths keep returning the canonical objects,
  including private helpers other modules imported;
* the grant barrier protects both the canonical verifier and its flat shim.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import ast
import importlib
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = repo_root()
PACKAGE = REPO / "src" / "change_harness"
VERIFICATION = PACKAGE / "verification"

PUBLIC = {
    "admission": (
        "AdmissionDecision",
        "AdmissionRequest",
        "admit",
        "admit_with_policy",
    ),
    "attestation": (
        "APPROVE",
        "REJECT",
        "Attestation",
        "QuorumPolicy",
        "SeatBinding",
        "SeatRegistry",
        "VERDICTS",
        "verify_quorum",
    ),
    "hidden_evidence": (
        "binding_digest",
        "load_binding_and_results",
        "verify_evidence",
    ),
    "hidden_tests": (
        "REPORT_SCHEMA",
        "PASS_STATUS",
        "binding_digest",
        "compare_results",
        "validate_binding",
    ),
    "keyless": (
        "KeylessError",
        "KeylessSigner",
        "KeylessVerifier",
        "certificate_san_uris",
    ),
    "ledger": (
        "LocalLedger",
        "LedgerResult",
        "check_ledger_text",
        "parse_events",
        "root_authorization",
    ),
    "permit": (
        "build_permit",
    ),
    "publisher": (
        "EVIDENCE_SCHEMA",
        "PERMIT_SCHEMA",
        "PUBLISHER_SCHEMA",
        "STATUS_ACTION_REQUIRED",
        "STATUS_BLOCKING",
        "STATUS_SUCCESS",
        "TrustAnchor",
        "TrustAnchorError",
        "PublisherRequest",
        "PublisherResult",
        "gate_signing_payload",
        "select_trust_anchor",
        "verify_publisher_input",
    ),
    "receipt": (
        "SCHEMA_ID",
        "build_receipt",
        "chain_errors",
        "shape_errors",
    ),
    "root_approval": (
        "RootApprovalError",
        "approval_errors",
        "c0_paths_digest",
        "policy_digest",
    ),
    "runtime": (
        "PLACEHOLDER_PREFIXES",
        "is_placeholder_command",
        "run_runtime",
    ),
    "signature": (
        "CosignVerifier",
        "SignatureResult",
        "public_key_digest",
    ),
    "trust_policy": (
        "ROOT_SIGNATURE_SCHEMA",
        "TRUST_POLICY_ROTATION_SCHEMA",
        "TRUST_POLICY_SCHEMA",
        "RootSignature",
        "TrustPolicy",
        "TrustPolicyError",
        "TrustPolicyKey",
        "TrustPolicyRotation",
        "TrustPolicyRotationState",
        "TrustPolicySource",
        "canonical_trust_policy_bytes",
        "canonical_trust_policy_rotation_bytes",
        "load_trust_policy",
        "load_trust_policy_rotation",
        "trust_policy_rotation_digest",
        "validate_trust_policy_rotation",
    ),
    "verification": (
        "CEILINGS",
        "Plan",
        "Phase",
        "PhaseResult",
        "VerificationProfile",
        "evaluate",
        "load_profile",
        "plan",
    ),
    "verification_report": (
        "REPORT_SCHEMA",
        "load_report",
        "validate_report",
        "verify_report_signature",
    ),
    "verify": (
        "C0_APPROVAL_ERROR",
        "canonical_bytes",
        "digest",
        "verify_documents",
    ),
    "verify_profile": (
        "failure_errors",
        "run_profile",
    ),
}

FORBIDDEN = (
    "change_harness.admission_cli",
    "change_harness.cli",
    "change_harness.custody",
    "change_harness.hosts",
    "change_harness.local_ui",
    "change_harness.review",
    "control_plane",
    "fastapi",
    "starlette",
    "uvicorn",
    "githubkit",
    "gitlab",
    "jwt",
    "requests",
)

FLAT_VERIFICATION_MODULES = tuple(name for name in PUBLIC if name != "verification")

PROBE = """
import change_harness.verification
import change_harness.verification.admission
import change_harness.verification.attestation
import change_harness.verification.hidden_evidence
import change_harness.verification.hidden_tests
import change_harness.verification.keyless
import change_harness.verification.ledger
import change_harness.verification.permit
import change_harness.verification.publisher
import change_harness.verification.receipt
import change_harness.verification.root_approval
import change_harness.verification.runtime
import change_harness.verification.signature
import change_harness.verification.trust_policy
import change_harness.verification.verification
import change_harness.verification.verification_report
import change_harness.verification.verify
import change_harness.verification.verify_profile
import change_harness.custody.registry
import change_harness.custody.root_approval_upload
import change_harness.custody.root_policy

import sys
forbidden = (
    "control_plane", "fastapi", "starlette", "uvicorn", "githubkit",
    "gitlab", "jwt", "requests",
)
loaded = sorted(
    name for name in sys.modules
    if any(name == item or name.startswith(item + ".") for item in forbidden)
)
if loaded:
    print("forbidden modules imported: " + ",".join(loaded))
    raise SystemExit(1)
print("verification import closure is hermetic")
"""


def _module_name(path: Path) -> str:
    relative = path.resolve().relative_to(PACKAGE.parent)
    return ".".join(relative.with_suffix("").parts)


def _resolve(path: Path, level: int, module: str | None) -> str:
    base = path.parent
    for _ in range(max(0, level - 1)):
        base = base.parent
    package = _module_name(base / "__init__.py")
    return package if module is None else f"{package}.{module}"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                target = _resolve(path, node.level, node.module)
            else:
                target = node.module or ""
            if node.module is None:
                names.update(f"{target}.{alias.name}" for alias in node.names)
            else:
                names.add(target)
                names.update(f"{target}.{alias.name}" for alias in node.names)
    return names


def _matches(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == prefix or name.startswith(prefix + ".") for prefix in prefixes)


class VerificationPackageTests(unittest.TestCase):
    def test_canonical_modules_live_in_the_verification_package(self) -> None:
        for name in PUBLIC:
            module = importlib.import_module(f"change_harness.verification.{name}")
            with self.subTest(module=name):
                self.assertEqual(Path(module.__file__).resolve().parent, VERIFICATION)

    def test_package_reexports_the_verification_profile_surface(self) -> None:
        canonical = importlib.import_module("change_harness.verification.verification")
        package = importlib.import_module("change_harness.verification")
        for symbol in PUBLIC["verification"]:
            with self.subTest(symbol=symbol):
                self.assertIs(getattr(package, symbol), getattr(canonical, symbol))

    def test_legacy_import_paths_reuse_the_canonical_objects(self) -> None:
        for name in FLAT_VERIFICATION_MODULES:
            canonical = importlib.import_module(f"change_harness.verification.{name}")
            legacy = importlib.import_module(f"change_harness.{name}")
            for symbol in PUBLIC[name]:
                with self.subTest(module=name, symbol=symbol):
                    self.assertIs(getattr(legacy, symbol), getattr(canonical, symbol))

    def test_removed_c0_delegation_helper_is_not_reintroduced(self) -> None:
        legacy = importlib.import_module("change_harness.verify")
        canonical = importlib.import_module("change_harness.verification.verify")
        self.assertFalse(hasattr(canonical, "_NON_DELEGABLE_PREFIXES"))
        with self.assertRaises(AttributeError):
            _ = legacy._NON_DELEGABLE_PREFIXES

    def test_verification_modules_do_not_import_custody_cli_or_the_service(self) -> None:
        for path in sorted(VERIFICATION.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(
                        _matches(imported, FORBIDDEN),
                        f"{path.name} imports {imported}",
                    )

    def test_verification_modules_do_not_import_their_flat_shims(self) -> None:
        flat = tuple(f"change_harness.{name}" for name in FLAT_VERIFICATION_MODULES)
        for path in sorted(VERIFICATION.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(_matches(imported, flat), f"{path.name} imports {imported}")

    def test_verification_import_closure_stays_hermetic(self) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(REPO / "src")
        result = subprocess.run(
            [sys.executable, "-c", PROBE],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"stdout={result.stdout!r} stderr={result.stderr!r}",
        )
        self.assertIn("hermetic", result.stdout)

    def test_grant_barrier_protects_canonical_and_shim_verifier_paths(self) -> None:
        grants = importlib.import_module("change_harness.root.grants")
        for path in (
            "src/change_harness/verification/verify.py",
            "src/change_harness/verify.py",
            "src/change_harness/verification/hidden_tests.py",
            "src/change_harness/hidden_tests.py",
        ):
            with self.subTest(path=path):
                self.assertIsNotNone(grants.hard_protected_reason(path), path)


if __name__ == "__main__":
    unittest.main()
