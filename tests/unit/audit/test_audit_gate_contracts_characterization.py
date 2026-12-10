"""Behaviour-level output contracts for the audit gate documents.

Part of #321 (and its stated goal: *behaviour-preserving refactors, one
function per PR*). The earlier #374 file pins helper-level edges by module
coverage; THIS file pins the two remaining hotspot functions --
``observe_repo`` (240L / CC~30) and ``explain_decision`` (208L / CC~30) -- at
the level a refactor actually needs: exact document field sets, the reason
ordering contract, and the fail-closed reason chains that the module-coverage
net left uncovered (``git.base_missing``, ``profile.unavailable``,
``profile.plan_missing``, unknown-severity rejection).

Every expected value below was captured from the current implementation on a
clean tree; a refactor that changes any of them must update these tests
consciously. Nothing here writes outside ``TemporaryDirectory`` and no test
depends on another test file.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from change_harness.audit import (
    _reason,
    _sorted_reasons,
    explain_decision,
    observe_repo,
)

ROOT = repo_root()
POLICY = ROOT / "policies" / "change-harness.policy.json"

GIT_ENV = {
    "PATH": os.environ.get("PATH", ""),
    "GIT_AUTHOR_NAME": "Audit Contract Test",
    "GIT_AUTHOR_EMAIL": "audit-contract@example.com",
    "GIT_COMMITTER_NAME": "Audit Contract Test",
    "GIT_COMMITTER_EMAIL": "audit-contract@example.com",
}


def minimal_profile_document(**overrides: object) -> dict:
    data = {
        "schema": "change-harness/verification-profile/v0.1",
        "project": "fixture",
        "phases": {
            name: {"command": "true", "timeout": 30} for name in ("static", "docs", "tests")
        },
        "cadences": {
            "verify": ["static", "docs", "tests"],
            "merge": ["static", "docs", "tests"],
        },
        "risks": {"R1": ["static", "docs", "tests"]},
        "capability": {},
        "autonomy_ceiling": "R1",
    }
    data.update(overrides)
    return data


def minimal_policy_document(**overrides: object) -> dict:
    data = {
        "schema": "change-harness/policy/v0.1",
        "default_risk": "R1",
        "c0": ["secrets/**"],
        "r0": ["docs/**"],
        "r1": [],
        "r2": [],
        "r3": [],
    }
    data.update(overrides)
    return data


class AuditContractTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def write(self, name: str, text: str) -> Path:
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def git(self, repo: Path, *args: str) -> None:
        subprocess.run(
            ["git", "-C", str(repo), *args],
            env=GIT_ENV,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def init_repo(self, branch: str = "main") -> Path:
        repo = self.directory / f"repo-{branch}"
        repo.mkdir()
        self.git(repo, "init", "-q", "-b", branch)
        (repo / "README.md").write_text("base\n", encoding="utf-8")
        self.git(repo, "add", ".")
        self.git(repo, "commit", "-q", "-m", "base")
        return repo


class ReasonContractTests(AuditContractTestCase):
    """_reason/_sorted_reasons are the shared vocabulary of both documents."""

    def test_unknown_severity_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown reason severity: fatal"):
            _reason("some.code", "fatal", "message")

    def test_reason_document_is_exactly_three_fields(self) -> None:
        self.assertEqual(
            _reason("some.code", "error", "message"),
            {"code": "some.code", "severity": "error", "message": "message"},
        )

    def test_sorted_reasons_order_by_severity_then_code(self) -> None:
        reasons = [
            {"code": "z.last", "severity": "info", "message": "m3"},
            {"code": "b.second", "severity": "warning", "message": "m2"},
            {"code": "m.mid", "severity": "info", "message": "m1"},
            {"code": "a.first", "severity": "error", "message": "m0"},
        ]
        ordered = _sorted_reasons(reasons)
        self.assertEqual(
            [(item["severity"], item["code"]) for item in ordered],
            [
                ("error", "a.first"),
                ("warning", "b.second"),
                ("info", "m.mid"),
                ("info", "z.last"),
            ],
        )


class ObserveDocumentShapeTests(AuditContractTestCase):
    """The observe document's field sets are part of the CLI contract."""

    def setUp(self) -> None:
        super().setUp()
        self.repo = self.init_repo()
        self.result = observe_repo(self.repo, policy_path=POLICY)

    def test_observe_document_has_exact_top_level_fields(self) -> None:
        self.assertEqual(
            sorted(self.result.keys()),
            [
                "authorizes_merge",
                "executes_merge",
                "exit_code",
                "external_actions",
                "gate",
                "git",
                "mode",
                "policy",
                "profile",
                "read_only",
                "repo",
                "schema",
                "status",
                "status_reasons",
            ],
        )

    def test_observe_git_section_has_exact_fields(self) -> None:
        self.assertEqual(
            sorted(self.result["git"].keys()),
            [
                "base_ref",
                "base_sha",
                "branch",
                "changed_count",
                "changed_paths",
                "diff_checked",
                "dirty",
                "head_sha",
            ],
        )

    def test_observe_gate_section_has_exact_fields(self) -> None:
        self.assertEqual(
            sorted(self.result["gate"].keys()),
            [
                "authorizes_merge",
                "executes_merge",
                "over_ceiling",
                "policy_decision",
                "policy_risk",
                "profile_ok",
                "requires_root",
                "risk_ceiling",
            ],
        )

    def test_observe_read_only_flags_can_never_flip(self) -> None:
        self.assertTrue(self.result["read_only"])
        self.assertFalse(self.result["authorizes_merge"])
        self.assertFalse(self.result["executes_merge"])
        self.assertFalse(self.result["external_actions"])
        self.assertFalse(self.result["gate"]["authorizes_merge"])
        self.assertFalse(self.result["gate"]["executes_merge"])


class ObserveWithoutResolvableBaseTests(AuditContractTestCase):
    """No origin/main and no main: the empty diff still fails closed to C0."""

    def setUp(self) -> None:
        super().setUp()
        self.repo = self.init_repo(branch="topic")
        self.result = observe_repo(self.repo, policy_path=POLICY)

    def test_base_is_unresolved_and_diff_is_unchecked(self) -> None:
        self.assertIsNone(self.result["git"]["base_ref"])
        self.assertIsNone(self.result["git"]["base_sha"])
        self.assertFalse(self.result["git"]["diff_checked"])
        self.assertEqual(self.result["git"]["changed_paths"], [])
        self.assertEqual(self.result["git"]["changed_count"], 0)

    def test_empty_diff_still_fails_closed_to_c0(self) -> None:
        self.assertEqual(self.result["status"], "BLOCKED")
        self.assertEqual(self.result["exit_code"], 1)
        self.assertEqual(self.result["gate"]["policy_risk"], "C0")
        self.assertTrue(self.result["gate"]["requires_root"])
        self.assertTrue(self.result["gate"]["over_ceiling"])

    def test_reason_chain_is_complete_and_severity_sorted(self) -> None:
        self.assertEqual(
            [(reason["severity"], reason["code"]) for reason in self.result["status_reasons"]],
            [
                ("error", "policy.c0"),
                ("error", "policy.risk_over_ceiling"),
                ("warning", "git.base_missing"),
                ("warning", "profile.missing"),
                ("info", "merge.not_performed"),
                ("info", "policy.recomputed"),
            ],
        )


class ObserveProfileWithoutPolicyTests(AuditContractTestCase):
    """A discovered profile with no policy anywhere degrades, not crashes."""

    def test_discovered_profile_without_policy_reports_unavailable(self) -> None:
        repo = self.init_repo(branch="nopolicy")
        profiles = repo / "profiles"
        profiles.mkdir()
        (profiles / "change-harness.json").write_text(
            json.dumps(minimal_profile_document()), encoding="utf-8"
        )
        result = observe_repo(repo)
        self.assertEqual(result["status"], "ATTENTION")
        self.assertEqual(result["exit_code"], 0)
        self.assertIsNone(result["policy"])
        self.assertIsNone(result["profile"])
        self.assertIsNone(result["gate"]["policy_risk"])
        self.assertEqual(
            [(reason["severity"], reason["code"]) for reason in result["status_reasons"]],
            [
                ("warning", "git.base_missing"),
                ("warning", "policy.missing"),
                ("warning", "profile.unavailable"),
                ("info", "merge.not_performed"),
            ],
        )


class ObservePlanMissingTests(AuditContractTestCase):
    """A phase required by the risk but unselected by the cadence blocks."""

    def test_required_but_unselected_phase_blocks_observe(self) -> None:
        repo = self.init_repo()
        policy_path = self.write("policy.json", json.dumps(minimal_policy_document()))
        profile = minimal_profile_document(
            phases={
                name: {"command": "true", "timeout": 30}
                for name in ("static", "docs", "tests", "ghost-phase")
            },
            cadences={"merge": ["static"]},
            risks={"R1": ["static", "ghost-phase"]},
        )
        profile_path = self.write("profile.json", json.dumps(profile))
        result = observe_repo(repo, policy_path=policy_path, profile_path=profile_path)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["exit_code"], 1)
        self.assertEqual(result["gate"]["policy_risk"], "R1")
        self.assertFalse(result["gate"]["requires_root"])
        self.assertFalse(result["gate"]["profile_ok"])
        summary = result["profile"]
        assert summary is not None
        self.assertTrue(summary["available"])
        self.assertFalse(summary["blocked"])
        self.assertEqual(summary["missing"], ["ghost-phase"])
        self.assertEqual(summary["required"], ["static", "ghost-phase"])
        self.assertEqual(summary["selected"], ["static"])
        self.assertEqual(
            [
                (reason["severity"], reason["code"], reason["message"])
                for reason in result["status_reasons"]
            ],
            [
                (
                    "error",
                    "profile.plan_missing",
                    "missing required phases: ghost-phase",
                ),
                (
                    "info",
                    "merge.not_performed",
                    "observe mode does not execute a merge or external action",
                ),
                (
                    "info",
                    "policy.recomputed",
                    "recomputed R1: ALLOW_POLICY_ONLY",
                ),
            ],
        )


class ExplainDocumentShapeTests(AuditContractTestCase):
    """The why document's field sets are part of the CLI contract."""

    def setUp(self) -> None:
        super().setUp()
        self.result = explain_decision("change-1", policy_path=POLICY, paths=["docs/notes.md"])

    def test_policy_only_explain_is_explained_and_read_only(self) -> None:
        self.assertEqual(self.result["result"], "EXPLAINED")
        self.assertTrue(self.result["ok"])
        self.assertEqual(self.result["exit_code"], 0)
        self.assertTrue(self.result["read_only"])
        self.assertFalse(self.result["authorizes_merge"])
        self.assertEqual(self.result["policy"]["risk"], "R0")
        self.assertFalse(self.result["policy"]["risk_matches_declared"])

    def test_explain_document_has_exact_top_level_fields(self) -> None:
        self.assertEqual(
            sorted(self.result.keys()),
            [
                "authorizes_merge",
                "change",
                "declared",
                "exit_code",
                "inputs",
                "mode",
                "ok",
                "policy",
                "profile",
                "read_only",
                "reasons",
                "result",
                "schema",
                "verification",
            ],
        )

    def test_explain_sub_documents_have_exact_fields(self) -> None:
        self.assertEqual(
            sorted(self.result["inputs"].keys()),
            [
                "bundle",
                "bundle_digest",
                "permit",
                "permit_digest",
                "policy",
                "policy_digest",
                "profile",
            ],
        )
        self.assertEqual(
            sorted(self.result["declared"].keys()),
            ["bundle_risk", "permit_risk"],
        )
        self.assertEqual(
            sorted(self.result["policy"].keys()),
            [
                "autonomy",
                "c0",
                "decision",
                "matched_paths",
                "paths",
                "policy_digest",
                "profile",
                "risk",
                "risk_matches_declared",
            ],
        )
        self.assertEqual(
            sorted(self.result["verification"].keys()),
            ["errors", "structural_checked", "structural_ok"],
        )

    def test_reason_chain_reports_declared_missing_and_not_authorized(self) -> None:
        self.assertEqual(
            [(reason["severity"], reason["code"]) for reason in self.result["reasons"]],
            [
                ("warning", "policy.declared_missing"),
                ("info", "merge.not_authorized"),
                ("info", "policy.decision"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
