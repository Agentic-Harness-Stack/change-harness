"""Contract for the ``review`` domain package.

The review modules moved from the flat ``change_harness`` package into
``change_harness.review``. This test keeps the two properties that made the
move safe:

* the canonical modules live in the package, and the review domain never grows
  an edge into admission, verification, custody, CLI, or gate authority;
* the historical flat import paths keep returning the canonical objects.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import ast
import importlib
import unittest
from pathlib import Path

REPO = repo_root()
PACKAGE = REPO / "src" / "change_harness"
REVIEW = PACKAGE / "review"

PUBLIC = {
    "merge_queue": (
        "CandidateTreeCheck",
        "MergeQueuePort",
        "QueueDecision",
        "QueueEntry",
        "SerialMergeQueue",
        "verify_candidate_tree",
    ),
    "r3": (
        "HIDDEN_EVIDENCE_FILE",
        "HIDDEN_SCHEMA",
        "SCHEMA",
        "VERIFICATION_FILE",
        "VERIFICATION_PROVIDERS",
        "VERIFICATION_SCHEMA",
        "preflight",
    ),
    "r3_provision": (
        "DEFAULT_VERIFICATION",
        "KIT_FILES",
        "KIT_SCHEMA",
        "PREVIEW_SCHEMA",
        "REVIEW_POLICY_FILE",
        "SEAT_REGISTRY_FILE",
        "STANDING_GRANT_FILE",
        "VERIFICATION_FILE",
        "VERIFICATION_PROVIDERS",
        "VERIFICATION_SCHEMA",
        "WRITE_SCHEMA",
        "ProvisionError",
        "R3ProvisionError",
        "build_kit",
        "build_verification_provider",
        "preview_kit",
        "validate_kit",
        "validate_verification_provider",
        "write_kit",
    ),
    "r3_seats": (
        "BINDING_FIELDS",
        "DEFAULT_EPOCH",
        "DEFAULT_REVIEW_RULES",
        "DEFAULT_VERSION",
        "MINIMUM_SEATS",
        "R3SeatsError",
        "SEAT_REGISTRY_SCHEMA",
        "STANDING_GRANT_SCHEMA",
        "build_review_policy",
        "build_seat_registry_candidate",
        "build_standing_grant_candidate",
        "validate_review_policy",
        "validate_seat_registry_candidate",
        "validate_standing_grant_candidate",
    ),
    "review_policy": (
        "DIMENSIONS",
        "SCHEMA",
        "ReviewPolicy",
        "ReviewPolicyError",
        "ReviewRule",
        "load_policy",
        "parse_policy",
    ),
    "reviewer_config": (
        "INDEPENDENCE_DIMENSIONS",
        "Reviewer",
        "ReviewerConfig",
        "ReviewerConfigError",
        "ReviewersConfig",
        "ReviewerSpec",
        "load_reviewer_config",
        "load_reviewers_config",
    ),
    "reviewer_onboarding": (
        "ADD_SCHEMA",
        "BINDING_FIELDS",
        "DEFAULT_KEYS_DIR",
        "REGISTRY_RELATIVE",
        "ROSTER_RELATIVE",
        "SEATS",
        "STATUS_SCHEMA",
        "ReviewerOnboardingError",
        "ReviewerToolError",
        "add_reviewer",
        "key_id",
        "render_status",
        "reviewer_status",
    ),
    "reviewers": (
        "APPROVE",
        "REJECT",
        "AttestationCallback",
        "AttestationDraft",
        "AttestationVerifier",
        "CommandReviewerAdapter",
        "FakeReviewerAdapter",
        "Finding",
        "IndependenceResult",
        "REASON_CALLBACK_FAILED",
        "REASON_DUPLICATE_PRINCIPAL",
        "REASON_DUPLICATE_SEAT",
        "REASON_EXECUTION_FAILED",
        "REASON_NO_REVIEWERS",
        "REASON_SHARED_DIMENSION",
        "REASON_UNKNOWN_CLAIMS",
        "REASON_UNSIGNED_ATTESTATION",
        "ReviewRequest",
        "ReviewSession",
        "Reviewer",
        "ReviewerAdapter",
        "ReviewerConfig",
        "ReviewerError",
        "ReviewerExecutionError",
        "ReviewerOutcome",
        "ReviewerOutput",
        "ReviewerOutputError",
        "evaluate_independence",
        "orchestrate_review",
        "parse_reviewer_output",
    ),
    "self_review": (
        "AgentEmailMap",
        "Finding",
        "SelfReviewReport",
        "check_self_review",
        "load_agent_email_map",
    ),
}

FORBIDDEN = (
    "change_harness.admission",
    "change_harness.admission_cli",
    "change_harness.cli",
    "change_harness.pin",
    "change_harness.pin_lines",
    "change_harness.report",
    "change_harness.root_approval",
    "change_harness.root_approval_upload",
    "change_harness.root_custody",
    "change_harness.root_establishment",
    "change_harness.root_policy",
    "change_harness.root_sign",
    "change_harness.root",
    "change_harness.verification",
    "change_harness.custody",
    "change_harness.verification_report",
    "change_harness.verify",
    "change_harness.verify_profile",
)

FLAT_REVIEW_MODULES = tuple(PUBLIC)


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


class ReviewPackageTests(unittest.TestCase):
    def test_canonical_modules_live_in_the_review_package(self) -> None:
        for name in PUBLIC:
            module = importlib.import_module(f"change_harness.review.{name}")
            with self.subTest(module=name):
                self.assertEqual(Path(module.__file__).resolve().parent, REVIEW)

    def test_legacy_import_paths_reuse_the_canonical_objects(self) -> None:
        for name, symbols in PUBLIC.items():
            canonical = importlib.import_module(f"change_harness.review.{name}")
            legacy = importlib.import_module(f"change_harness.{name}")
            for symbol in symbols:
                with self.subTest(module=name, symbol=symbol):
                    self.assertIs(getattr(legacy, symbol), getattr(canonical, symbol))

    def test_review_modules_do_not_import_admission_cli_verification_or_custody(self) -> None:
        for path in sorted(REVIEW.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(
                        _matches(imported, FORBIDDEN),
                        f"{path.name} imports {imported}",
                    )

    def test_review_modules_do_not_import_their_flat_shims(self) -> None:
        flat = tuple(f"change_harness.{name}" for name in FLAT_REVIEW_MODULES)
        for path in sorted(REVIEW.glob("*.py")):
            for imported in sorted(_imports(path)):
                with self.subTest(path=path.relative_to(REPO).as_posix(), import_=imported):
                    self.assertFalse(_matches(imported, flat), f"{path.name} imports {imported}")


if __name__ == "__main__":
    unittest.main()
