"""Characterization tests for the read-only audit layer (audit.py).

Part of #321: the audit module is a complexity hotspot (explain_decision and
observe_repo are >150 lines each) and its helper layer had the weakest branch
coverage of the fail-closed core. Before any behaviour-preserving refactor,
these tests pin CURRENT behaviour on purpose:

* every error message text below is deliberate - refactors that change a
  message, a discovery rule, or a severity must update these tests
  consciously instead of silently changing `ch why` / `ch observe` output;
* nothing here touches a permit, a ledger, or the network: everything the
  audit layer does is read-only, and these tests keep it that way.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded bootstrap
# keeps the shared `helpers` module importable in BOTH discovery and
# package-style runs (same pattern as tests/test_cli_why_observe.py).
sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_bundle, make_permit  # noqa: E402

from change_harness.audit import (  # noqa: E402
    AuditError,
    _as_datetime,
    _bundle_risk,
    _collect_paths,
    _discover_policy,
    _discover_profile,
    _load_json,
    _load_policy,
    _load_profile,
    _permit_risk,
    _working_tree_changed,
    explain_decision,
    observe_repo,
)
from change_harness.verification import load_profile  # noqa: E402

ROOT = repo_root()
POLICY = ROOT / "policies" / "change-harness.policy.json"
PROFILE = ROOT / "profiles" / "change-harness.json"


def minimal_profile_document(**overrides: object) -> dict:
    data = {
        "schema": "change-harness/verification-profile/v0.1",
        "project": "fixture",
        "phases": {
            name: {"command": "true", "timeout": 30}
            for name in ("static", "docs", "tests")
        },
        "cadences": {
            "verify": ["static", "docs", "tests"],
            "merge": ["static", "docs", "tests"],
        },
        "risks": {"R0": ["docs"], "R1": ["static", "docs", "tests"]},
        "capability": {},
        "autonomy_ceiling": "R1",
    }
    data.update(overrides)
    return data


class AuditCharacterizationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def write(self, name: str, text: str) -> Path:
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return path


class LoadJsonCharacterizationTests(AuditCharacterizationTestCase):
    """_load_json is the entry point for bundle/permit documents."""

    def test_missing_file_names_the_label_and_path(self) -> None:
        with self.assertRaisesRegex(AuditError, "evidence bundle not found: "):
            _load_json(self.directory / "absent.json", "evidence bundle")

    def test_directory_raises_the_read_error_branch(self) -> None:
        # A directory triggers OSError (IsADirectoryError), not FileNotFoundError.
        with self.assertRaisesRegex(AuditError, "evidence bundle cannot be read:"):
            _load_json(self.directory, "evidence bundle")

    def test_invalid_json_is_an_error_not_a_crash(self) -> None:
        path = self.write("bundle.json", "{not json")
        with self.assertRaisesRegex(AuditError, "evidence bundle is not valid JSON:"):
            _load_json(path, "evidence bundle")

    def test_json_array_is_rejected_as_non_object(self) -> None:
        path = self.write("bundle.json", "[]")
        with self.assertRaisesRegex(AuditError, "must be a JSON object"):
            _load_json(path, "evidence bundle")

    def test_utf8_bom_is_tolerated(self) -> None:
        # Documented exception: some Windows editors write a BOM, so the
        # loader reads utf-8-sig. This pins that tolerance.
        path = self.directory / "bundle.json"
        path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"ok": True}).encode("ascii"))
        self.assertEqual(_load_json(path, "evidence bundle"), {"ok": True})


class LoadPolicyCharacterizationTests(AuditCharacterizationTestCase):
    def test_missing_policy(self) -> None:
        with self.assertRaisesRegex(AuditError, "policy not found: "):
            _load_policy(self.directory / "absent.json")

    def test_directory_policy(self) -> None:
        with self.assertRaisesRegex(AuditError, "policy cannot be read: "):
            _load_policy(self.directory)

    def test_invalid_json_policy(self) -> None:
        path = self.write("policy.json", "[")
        with self.assertRaisesRegex(AuditError, "policy is not valid JSON: "):
            _load_policy(path)

    def test_policy_error_is_wrapped(self) -> None:
        # An empty `extends` list violates the policy schema and surfaces as
        # PolicyError inside load_policy; the audit layer wraps it as invalid.
        path = self.write(
            "policy.json",
            json.dumps({"schema": "change-harness/policy/v0.1", "extends": []}),
        )
        with self.assertRaisesRegex(AuditError, "policy is invalid: "):
            _load_policy(path)

    def test_valid_policy_round_trips(self) -> None:
        self.assertIsInstance(_load_policy(POLICY), dict)


class LoadProfileCharacterizationTests(AuditCharacterizationTestCase):
    def test_missing_profile(self) -> None:
        with self.assertRaisesRegex(AuditError, "verification profile not found: "):
            _load_profile(self.directory / "absent.json")

    def test_directory_profile(self) -> None:
        with self.assertRaisesRegex(AuditError, "verification profile cannot be read: "):
            _load_profile(self.directory)

    def test_invalid_json_profile(self) -> None:
        path = self.write("profile.json", "{")
        with self.assertRaisesRegex(
            AuditError, "verification profile is not valid JSON:"
        ):
            _load_profile(path)

    def test_wrong_schema_is_invalid(self) -> None:
        path = self.write(
            "profile.json", json.dumps(minimal_profile_document(schema="other/v1"))
        )
        with self.assertRaisesRegex(AuditError, "verification profile is invalid:"):
            _load_profile(path)

    def test_empty_phases_is_invalid(self) -> None:
        path = self.write(
            "profile.json", json.dumps(minimal_profile_document(phases={}))
        )
        with self.assertRaisesRegex(AuditError, "verification profile is invalid:"):
            _load_profile(path)

    def test_valid_profile_round_trips(self) -> None:
        path = self.write("profile.json", json.dumps(minimal_profile_document()))
        profile = _load_profile(path)
        self.assertEqual(
            profile.cadences["merge"], ("static", "docs", "tests")
        )
        self.assertEqual(profile.autonomy_ceiling, "R1")


class AsDatetimeCharacterizationTests(unittest.TestCase):
    def test_none_passes_through(self) -> None:
        self.assertIsNone(_as_datetime(None))

    def test_datetime_identity(self) -> None:
        value = datetime(2026, 1, 1, tzinfo=UTC)
        self.assertIs(_as_datetime(value), value)

    def test_z_suffix_becomes_utc(self) -> None:
        parsed = _as_datetime("2026-01-01T00:00:00Z")
        self.assertEqual(parsed, datetime(2026, 1, 1, tzinfo=UTC))

    def test_naive_timestamp_gets_utc_attached(self) -> None:
        parsed = _as_datetime("2026-01-01T00:00:00")
        self.assertIsNotNone(parsed)
        if parsed is not None:  # narrow for type checkers only
            self.assertEqual(parsed.tzinfo, UTC)

    def test_invalid_timestamp_is_an_audit_error(self) -> None:
        with self.assertRaisesRegex(
            AuditError, "now is not a valid ISO-8601 timestamp: nope"
        ):
            _as_datetime("nope")


class BundlePermitRiskCharacterizationTests(unittest.TestCase):
    def test_none_documents_have_no_risk(self) -> None:
        self.assertIsNone(_bundle_risk(None))
        self.assertIsNone(_permit_risk(None))

    def test_bundle_without_policy_dict(self) -> None:
        self.assertIsNone(_bundle_risk({"policy": "R0"}))
        self.assertIsNone(_bundle_risk({}))

    def test_whitespace_only_risk_is_not_a_risk(self) -> None:
        self.assertIsNone(_bundle_risk({"policy": {"risk_class": "   "}}))
        self.assertIsNone(_permit_risk({"risk_class": ""}))

    def test_non_string_risk_is_rejected(self) -> None:
        self.assertIsNone(_bundle_risk({"policy": {"risk_class": 3}}))
        self.assertIsNone(_permit_risk({"risk_class": ["R0"]}))

    def test_risk_is_stripped_and_uppercased(self) -> None:
        self.assertEqual(
            _bundle_risk({"policy": {"risk_class": "  r1 "}}), "R1"
        )
        self.assertEqual(_permit_risk({"risk_class": " c0 "}), "C0")


class CollectPathsCharacterizationTests(AuditCharacterizationTestCase):
    def test_partial_repo_triple_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            AuditError, "--repo, --base and --head must be provided together"
        ):
            _collect_paths(["docs/x.md"], repo=None, base="main", head="HEAD",
                           policy={})

    def test_missing_repo_directory(self) -> None:
        with self.assertRaisesRegex(
            AuditError, "repository path not found: "
        ):
            _collect_paths(
                [], repo=self.directory / "absent", base="main", head="HEAD",
                policy={},
            )

    def test_no_paths_at_all(self) -> None:
        with self.assertRaisesRegex(
            AuditError, "no changed paths: pass --path or --repo/--base/--head"
        ):
            _collect_paths([], repo=None, base=None, head=None, policy={})

    def test_paths_are_deduplicated_and_sorted(self) -> None:
        self.assertEqual(
            _collect_paths(
                ["b.py", "a.py", "b.py"], repo=None, base=None, head=None,
                policy={},
            ),
            ["a.py", "b.py"],
        )


class DiscoverPolicyProfileCharacterizationTests(AuditCharacterizationTestCase):
    def _init_repo(self) -> Path:
        repo = self.directory / "repo"
        repo.mkdir()
        return repo

    def test_preferred_policy_name_wins(self) -> None:
        repo = self._init_repo()
        policies = repo / "policies"
        policies.mkdir()
        preferred = policies / "change-harness.policy.json"
        preferred.write_text("{}", encoding="utf-8")
        (policies / "other.policy.json").write_text("{}", encoding="utf-8")
        self.assertEqual(_discover_policy(repo), preferred)

    def test_single_candidate_policy_is_picked(self) -> None:
        repo = self._init_repo()
        policies = repo / "policies"
        policies.mkdir()
        only = policies / "custom.policy.json"
        only.write_text("{}", encoding="utf-8")
        self.assertEqual(_discover_policy(repo), only)

    def test_ambiguous_policy_candidates_return_none(self) -> None:
        repo = self._init_repo()
        policies = repo / "policies"
        policies.mkdir()
        (policies / "a.policy.json").write_text("{}", encoding="utf-8")
        (policies / "b.policy.json").write_text("{}", encoding="utf-8")
        self.assertIsNone(_discover_policy(repo))

    def test_missing_policies_directory_returns_none(self) -> None:
        self.assertIsNone(_discover_policy(self._init_repo()))

    def test_policy_named_profile_is_discovered(self) -> None:
        repo = self._init_repo()
        profiles = repo / "profiles"
        profiles.mkdir()
        named = profiles / "strict.json"
        named.write_text("{}", encoding="utf-8")
        (profiles / "change-harness.json").write_text("{}", encoding="utf-8")
        policy = {"profile": "strict"}
        self.assertEqual(_discover_profile(repo, policy), named)

    def test_preferred_profile_name_wins(self) -> None:
        repo = self._init_repo()
        profiles = repo / "profiles"
        profiles.mkdir()
        preferred = profiles / "change-harness.json"
        preferred.write_text("{}", encoding="utf-8")
        (profiles / "other.json").write_text("{}", encoding="utf-8")
        self.assertEqual(_discover_profile(repo, {}), preferred)

    def test_single_non_example_profile_is_picked(self) -> None:
        repo = self._init_repo()
        profiles = repo / "profiles"
        profiles.mkdir()
        only = profiles / "custom.json"
        only.write_text("{}", encoding="utf-8")
        (profiles / "custom.example.json").write_text("{}", encoding="utf-8")
        self.assertEqual(_discover_profile(repo, {}), only)

    def test_example_only_profiles_return_none(self) -> None:
        repo = self._init_repo()
        profiles = repo / "profiles"
        profiles.mkdir()
        (profiles / "custom.example.json").write_text("{}", encoding="utf-8")
        self.assertIsNone(_discover_profile(repo, {}))

    def test_missing_profiles_directory_returns_none(self) -> None:
        self.assertIsNone(_discover_profile(self._init_repo(), {}))


class WorkingTreeChangedCharacterizationTests(AuditCharacterizationTestCase):
    def test_git_failure_outside_a_repository_is_an_error(self) -> None:
        with self.assertRaisesRegex(AuditError, "git diff --quiet -- failed:"):
            _working_tree_changed(self.directory, "diff", "--quiet", "--")


class ExplainDecisionEdgeCharacterizationTests(AuditCharacterizationTestCase):
    def test_blank_change_id_is_rejected(self) -> None:
        for blank in ("", "   "):
            with self.assertRaisesRegex(AuditError, "change id is required"):
                explain_decision(
                    blank, policy_path=POLICY, paths=["docs/x.md"]
                )

    def test_malformed_bundle_is_wrapped_as_audit_error(self) -> None:
        # gate_verdict as a string makes verify_documents raise AttributeError
        # on `.get`; the audit layer must convert that into a typed error.
        bundle_path = self.write(
            "bundle.json",
            json.dumps({"schema": "change-harness/evidence-bundle/v0.1",
                        "change_id": "1", "gate_verdict": "not-a-dict"}),
        )
        permit_path = self.write("permit.json", json.dumps({"change_id": "1"}))
        with self.assertRaisesRegex(
            AuditError, "evidence bundle or permit is malformed:"
        ):
            explain_decision(
                "1",
                policy_path=POLICY,
                bundle_path=bundle_path,
                permit_path=permit_path,
                paths=["docs/x.md"],
            )

    def test_plan_unavailable_keeps_result_explained_with_warning(self) -> None:
        # A profile whose cadence set lacks `merge` yields plan_unavailable
        # (a warning), which must NOT block the explanation result.
        profile_path = self.write(
            "profile.json",
            json.dumps(minimal_profile_document(cadences={"verify": ["docs"]})),
        )
        result = explain_decision("1", policy_path=POLICY, paths=["docs/x.md"],
                                  profile_path=profile_path)
        self.assertEqual(result["result"], "EXPLAINED")
        self.assertEqual(result["exit_code"], 0)
        profile_summary = result["profile"]
        if profile_summary is None:  # pragma: no cover - narrow only
            self.fail("profile summary expected")
        self.assertFalse(profile_summary["available"])
        codes = [reason["code"] for reason in result["reasons"]]
        self.assertIn("profile.plan_unavailable", codes)

    def test_plan_missing_phases_blocks_the_result(self) -> None:
        # R0 requires [docs] here and the merge cadence omits `docs`, while
        # the autonomy ceiling (R1) does not block R0: the plan is not
        # "blocked" by the ceiling but misses a required phase, which must
        # still block the result with the profile.plan_missing reason.
        document = minimal_profile_document(
            risks={"R0": ["docs"]},
            cadences={"merge": ["static", "tests"]},
            autonomy_ceiling="R1",
        )
        profile_path = self.write("profile.json", json.dumps(document))
        result = explain_decision("1", policy_path=POLICY, paths=["docs/x.md"],
                                  profile_path=profile_path)
        self.assertEqual(result["result"], "BLOCKED")
        self.assertEqual(result["exit_code"], 1)
        codes = [reason["code"] for reason in result["reasons"]]
        self.assertIn("profile.plan_missing", codes)
        self.assertNotIn("profile.plan_blocked", codes)

    def test_declared_risk_survives_even_when_documents_are_absent(self) -> None:
        result = explain_decision("1", policy_path=POLICY, paths=["docs/x.md"])
        self.assertEqual(result["declared"], {"bundle_risk": None,
                                              "permit_risk": None})
        self.assertFalse(result["policy"]["risk_matches_declared"])
        codes = [reason["code"] for reason in result["reasons"]]
        self.assertIn("policy.declared_missing", codes)
        self.assertEqual(result["result"], "EXPLAINED")

    def test_inputs_digests_are_none_without_documents(self) -> None:
        result = explain_decision("1", policy_path=POLICY, paths=["docs/x.md"])
        self.assertIsNone(result["inputs"]["bundle_digest"])
        self.assertIsNone(result["inputs"]["permit_digest"])
        self.assertIsNotNone(result["inputs"]["policy_digest"])
        self.assertFalse(result["authorizes_merge"])
        self.assertTrue(result["read_only"])


class ObserveRepoEdgeCharacterizationTests(AuditCharacterizationTestCase):
    def setUp(self) -> None:
        super().setUp()
        if shutil.which("git") is None:
            self.skipTest("git is not available")

    def git(self, repo: Path, *args: str) -> None:
        env = dict(os.environ)
        env.update(
            {
                "GIT_AUTHOR_NAME": "Audit Test",
                "GIT_AUTHOR_EMAIL": "audit@example.com",
                "GIT_COMMITTER_NAME": "Audit Test",
                "GIT_COMMITTER_EMAIL": "audit@example.com",
            }
        )
        subprocess.run(
            ["git", *args], cwd=repo, env=env, check=True,
            capture_output=True, text=True, encoding="utf-8",
        )

    def init_repo(self, commit: bool = True) -> Path:
        repo = self.directory / "repo"
        repo.mkdir()
        self.git(repo, "init", "-q", "-b", "main")
        if commit:
            (repo / "README.md").write_text("base\n", encoding="utf-8")
            self.git(repo, "add", ".")
            self.git(repo, "commit", "-q", "-m", "base")
        return repo

    def test_missing_repository_path(self) -> None:
        with self.assertRaisesRegex(AuditError, "repository path not found: "):
            observe_repo(self.directory / "absent")

    def test_non_git_directory_is_rejected(self) -> None:
        plain = self.directory / "plain"
        plain.mkdir()
        with self.assertRaisesRegex(AuditError, "not a git worktree: "):
            observe_repo(plain)

    def test_headless_repository_cannot_resolve_head(self) -> None:
        repo = self.init_repo(commit=False)
        with self.assertRaisesRegex(
            AuditError, "head ref cannot be resolved: HEAD"
        ):
            observe_repo(repo, policy_path=POLICY)

    def test_unresolvable_explicit_base_is_rejected(self) -> None:
        repo = self.init_repo()
        with self.assertRaisesRegex(
            AuditError, "base ref cannot be resolved: no-such-ref"
        ):
            observe_repo(repo, policy_path=POLICY, base="no-such-ref")

    def test_clean_repo_with_empty_diff_fails_closed_to_c0(self) -> None:
        # Characterization: with base == head the changed-path set is empty,
        # and the policy fails closed - an empty diff classifies as C0, so
        # observe must report BLOCKED (not an unchecked green light), even
        # though the worktree itself is clean.
        repo = self.init_repo()
        result = observe_repo(repo, policy_path=POLICY)
        self.assertFalse(result["git"]["dirty"])
        self.assertEqual(result["git"]["base_ref"], "main")
        self.assertEqual(result["git"]["changed_paths"], [])
        self.assertFalse(result["authorizes_merge"])
        self.assertFalse(result["executes_merge"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["exit_code"], 1)
        self.assertTrue(result["gate"]["requires_root"])
        codes = [reason["code"] for reason in result["status_reasons"]]
        self.assertIn("policy.c0", codes)
        self.assertIn("profile.missing", codes)

    def test_modified_tracked_file_marks_repo_dirty(self) -> None:
        repo = self.init_repo()
        (repo / "README.md").write_text("changed\n", encoding="utf-8")
        result = observe_repo(repo, policy_path=POLICY)
        self.assertTrue(result["git"]["dirty"])

    def test_untracked_file_marks_repo_dirty(self) -> None:
        repo = self.init_repo()
        (repo / "stray.txt").write_text("untracked\n", encoding="utf-8")
        result = observe_repo(repo, policy_path=POLICY)
        self.assertTrue(result["git"]["dirty"])

    def test_policy_named_profile_is_loaded_in_observe(self) -> None:
        repo = self.init_repo()
        profiles = repo / "profiles"
        profiles.mkdir()
        document = minimal_profile_document()
        (profiles / "change-harness.json").write_text(
            json.dumps(document), encoding="utf-8"
        )
        result = observe_repo(repo, policy_path=POLICY)
        profile_summary = result["profile"]
        if profile_summary is None:  # pragma: no cover - narrow only
            self.fail("profile summary expected")
        self.assertTrue(profile_summary["available"])
        # The empty diff still fails closed to C0: a discovered profile does
        # not soften the gate, the result stays BLOCKED with requires_root.
        self.assertTrue(result["gate"]["requires_root"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["exit_code"], 1)


if __name__ == "__main__":
    unittest.main()
