"""C0 delegation through a signed standing grant.

The C0 branch has two legitimate, mutually exclusive paths: a root approval
(first, final when supplied) and a standing grant plus an independent quorum.
These tests pin the second path, including the structural prohibition that
survives any edit to the grant document itself.
"""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import change_harness.verification.verify as verify_module
from change_harness.root import grants as grants_module
from change_harness.verification.verify import C0_APPROVAL_ERROR, verify_documents

#: ``verify_documents`` may record a delegation on the permit; the callable
#: form of the signature port must never be reachable from on-disk policy
#: data. Tests that need it call ``_c0_delegation_errors`` directly.
_delegation_errors = verify_module._c0_delegation_errors

NOW = datetime(2026, 11, 23, tzinfo=UTC)
BASE_SHA = "a" * 40
HEAD_SHA = "b" * 40


def _policy(**overrides: object) -> dict[str, object]:
    policy: dict[str, object] = {
        "schema": "change-harness/policy/v0.1",
        "profile": "test",
        "c0": ["docs/design/**", "templates/hosts/**"],
        "r3": [],
        "r2": [],
        "r1": [],
        "r0": ["**/*.md"],
        "default_risk": "C1",
    }
    policy.update(overrides)
    return policy


def _grant(**overrides: object) -> dict[str, object]:
    grant: dict[str, object] = {
        "schema": "change-harness/standing-grant/v0.1",
        "grant_id": "delegated-docs",
        "valid_from": "2026-11-01T00:00:00Z",
        "valid_until": "2027-02-28T23:59:59Z",
        "scopes": [
            {"paths": ["docs/design/**", "templates/hosts/**"], "risk": "C0-scoped"},
        ],
        "forbidden_paths": ["root/**", ".github/**", "scripts/**"],
        "signature": "detached",
        "required_seats": ["qianwen", "workbuddy"],
    }
    grant.update(overrides)
    return grant


def _seats(principals: tuple[str, ...] = ("agent-a", "agent-b")) -> list[dict[str, str]]:
    return [
        {"seat": seat, "principal": principal, "key_id": f"key-{principal}"}
        for seat, principal in zip(("qianwen", "workbuddy"), principals, strict=True)
    ]


def _delegation(
    *,
    grant: dict[str, object] | None = None,
    seats: list[dict[str, str]] | None = None,
    quorum_ok: bool = True,
    signature_ok: bool = True,
) -> dict[str, object]:
    return {
        "grant": grant if grant is not None else _grant(),
        "seats": seats if seats is not None else _seats(),
        "quorum_ok": quorum_ok,
        # A plain bool keeps the policy JSON-serialisable; the verifier also
        # accepts a callable for embedders that verify elsewhere.
        "signature_valid": signature_ok,
    }


def _bundle() -> dict[str, object]:
    return {
        "schema": "change-harness/evidence-bundle/v0.1",
        "verdict": "PASS",
        "gate_verdict": {"verdict": "PASS"},
        "repo": "example/repo",
        "change_id": "change-1",
        "subject": {"base_sha": BASE_SHA, "head_sha": HEAD_SHA, "tree_sha": "c" * 40},
        "contract_digest": "sha256:" + "1" * 64,
        "policy": {
            "bundle_digest": "sha256:" + "2" * 64,
            "risk_class": "C0",
        },
        "ci_oidc": {},
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "failed": 0,
            "skipped": 0,
            "collected": 1,
            "passed": 1,
        },
    }


def _permit(bundle: dict[str, object]) -> dict[str, object]:
    from change_harness.verification.verify import digest

    ci_oidc = {
        "verified": True,
        "issuer": "https://token.actions.githubusercontent.com",
        "repository": "example/repo",
        "event_name": "workflow_run",
        "ref": "refs/heads/main",
        "workflow_ref": "example/repo/.github/workflows/verdict.yml@refs/heads/main",
    }
    bundle["ci_oidc"] = dict(ci_oidc)
    return {
        "schema": "change-harness/merge-permit/v0.1",
        "repo": "example/repo",
        "change_id": "change-1",
        "base_sha": BASE_SHA,
        "head_sha": HEAD_SHA,
        "head_tree_sha": "c" * 40,
        "result_tree_sha": "c" * 40,
        "contract_digest": "sha256:" + "1" * 64,
        "policy_digest": "sha256:" + "2" * 64,
        "risk_class": "C0",
        "ci_oidc": dict(ci_oidc),
        "phase": "consumption",
        "evidence_bundle_digest": digest(bundle),
        "expires_at": "2027-01-01T00:00:00Z",
    }


def _run(
    *,
    paths: list[str],
    policy: dict[str, object] | None = None,
    root_approval: dict[str, object] | None = None,
    supply_policy_with_root: bool = False,
    now: datetime = NOW,
) -> tuple[list[str], dict[str, object]]:
    """Run the verifier with the delegation policy on disk.

    The policy is written to a file and passed by path because that is how the
    CLI supplies it: ``load_policy_from_path`` is the real entry point, and it
    keeps the policy JSON-serialisable rather than carrying callables.

    ``supply_policy_with_root`` also hands the policy to the root-approval path.
    It defaults to off so the common "root approval decides alone" case stays
    free of a policy it does not need; the fail-open regression test turns it
    on, because a policy *is* present there and the grant could therefore be
    driven by it.
    """

    bundle = _bundle()
    permit = _permit(bundle)
    with TemporaryDirectory() as tmp:
        policy_path = Path(tmp) / "change-harness.policy.json"
        policy_path.write_text(
            json.dumps(policy if policy is not None else _policy()),
            encoding="utf-8",
        )
        errors = verify_documents(
            bundle,
            permit,
            now=now,
            root_approval=root_approval,
            root_approval_paths=paths,
            base_tree=None,
            root_approval_epoch=1 if root_approval is not None else None,
            root_key_id="root-key" if root_approval is not None else None,
            root_approval_policy_path=(
                policy_path
                if root_approval is None or supply_policy_with_root
                else None
            ),
        )
    return errors, permit


class DelegationAdmitsTests(unittest.TestCase):
    def test_grant_covers_change(self) -> None:
        errors, permit = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation()),
        )
        self.assertEqual(errors, [])
        self.assertEqual(permit["delegation"]["path"], "standing-grant")
        self.assertEqual(permit["delegation"]["grant_id"], "delegated-docs")

    def test_every_path_must_be_covered(self) -> None:
        errors, _ = _run(
            paths=["docs/design/a.md", "templates/hosts/b.py"],
            policy=_policy(c0_delegation=_delegation()),
        )
        self.assertEqual(errors, [])

    def test_grant_alone_when_not_declared_by_policy(self) -> None:
        errors, permit = _run(paths=["docs/design/a.md"], policy=_policy())
        self.assertEqual(errors[0], C0_APPROVAL_ERROR)
        self.assertIn("not declared", " ".join(errors))
        self.assertNotIn("delegation", permit)


class DelegationRefusesTests(unittest.TestCase):
    def _assert_refused(self, errors: list[str], needle: str) -> None:
        self.assertEqual(errors[0], C0_APPROVAL_ERROR)
        self.assertIn(needle, " ".join(errors))

    def test_uncovered_path_is_refused_with_c0_error(self) -> None:
        errors, _ = _run(
            paths=["src/change_harness/audit.py"],
            policy=_policy(c0_delegation=_delegation()),
        )
        self._assert_refused(errors, "not covered")

    def test_partial_coverage_is_refused(self) -> None:
        errors, _ = _run(
            paths=["docs/design/a.md", "src/change_harness/audit.py"],
            policy=_policy(c0_delegation=_delegation()),
        )
        self._assert_refused(errors, "not covered")

    def test_same_principal_in_two_seats_is_refused(self) -> None:
        errors, _ = _run(
            paths=["docs/design/a.md"],
            policy=_policy(
                c0_delegation=_delegation(seats=_seats(("agent-a", "agent-a"))),
            ),
        )
        self._assert_refused(errors, "distinct principals")

    def test_same_key_id_in_two_seats_is_refused(self) -> None:
        seats = _seats()
        seats[1]["key_id"] = seats[0]["key_id"]
        errors, _ = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation(seats=seats)),
        )
        self._assert_refused(errors, "distinct key ids")

    def test_missing_seat_attestation_is_refused(self) -> None:
        errors, _ = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation(seats=_seats()[:1])),
        )
        self._assert_refused(errors, "has no attestation")

    def test_expired_grant_is_refused(self) -> None:
        errors, _ = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation()),
            now=datetime(2027, 3, 1, tzinfo=UTC),
        )
        self._assert_refused(errors, "validity window")

    def test_bad_signature_is_refused(self) -> None:
        errors, _ = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation(signature_ok=False)),
        )
        self._assert_refused(errors, "signature")

    def test_missing_quorum_is_refused(self) -> None:
        errors, _ = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation(quorum_ok=False)),
        )
        self._assert_refused(errors, "quorum")

    def test_grant_listing_protected_path_is_still_refused(self) -> None:
        grant = _grant(scopes=[{"paths": ["spec/**"], "risk": "C0-scoped"}])
        errors, _ = _run(
            paths=["spec/admission/schemas/root-approval.schema.json"],
            policy=_policy(c0_delegation=_delegation(grant=grant)),
        )
        self._assert_refused(errors, "protected C0 path is not delegable")

    def test_no_paths_supplied_is_refused(self) -> None:
        errors, _ = _run(
            paths=[],
            policy=_policy(c0_delegation=_delegation()),
        )
        self._assert_refused(errors, "no changed paths")


class RootApprovalWinsTests(unittest.TestCase):
    def test_root_approval_present_ignores_grant(self) -> None:
        # The root approval is empty, so it fails. The grant is fully valid and
        # would admit the same paths; it must not be consulted.
        errors, permit = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation()),
            root_approval={},
        )
        self.assertEqual(errors[0], C0_APPROVAL_ERROR)
        self.assertNotIn("delegation", permit)
        self.assertNotIn("standing grant", " ".join(errors))

    def test_a_failed_root_approval_is_not_rescued_by_a_grant(self) -> None:
        # A grant that *would* admit this exact change must not be reached
        # when a root approval was supplied and refused. The two paths are
        # exclusive, so the failure is not "no path applied" but a refusal.
        errors, permit = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation()),
            root_approval={"schema": "change-harness/root-approval/v0.1"},
        )
        self.assertIn(C0_APPROVAL_ERROR, errors)
        # Nothing admitted it: the delegation metadata must be absent ...
        self.assertNotIn("delegation", permit)
        # ... and no delegation verdict was reported, because the grant path
        # was never consulted.
        self.assertNotIn("C0 delegation", " ".join(errors))

    def test_failed_root_approval_never_reaches_the_grant_path(self) -> None:
        # The decisive check: the grant here is fully valid for this path, so
        # if the root branch ever fell through to it, ``delegation`` would be
        # written and the change would pass. A supplied root approval is
        # final; the grant path must not even run.
        #
        # The policy *must* be supplied alongside the root approval, or the
        # grant has nothing to be driven by and this test cannot see the
        # difference. With both present, falling through to the grant would
        # turn a refusal into a pass -- so this is the fail-open this test
        # exists to prevent.
        errors, permit = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation()),
            root_approval={"schema": "change-harness/root-approval/v0.1"},
            supply_policy_with_root=True,
        )
        self.assertNotEqual(errors, [], "a failed root approval must fail")
        self.assertNotIn("delegation", permit, "grant path ran despite a root approval")
        self.assertIn(C0_APPROVAL_ERROR, errors)

    def test_delegation_metadata_appears_only_via_the_grant_path(self) -> None:
        # Mirror of the above, stated as a positive: the grant path alone does
        # write the metadata. A change that made the metadata unconditional (or
        # made the root branch also try the grant) would break one of these two.
        granted, granted_permit = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation()),
        )
        self.assertEqual(granted, [])
        self.assertEqual(granted_permit["delegation"]["path"], "standing-grant")


class NoDelegationDeclaredTests(unittest.TestCase):
    """A policy without c0_delegation admits nothing, and says nothing new."""

    def test_a_policy_without_a_delegation_refuses_and_records_nothing(self) -> None:
        # The policy loads but declares no c0_delegation, so the refusal comes from
        # `_c0_delegation_errors` ("C0 delegation is not declared by policy"), not
        # from the caller's `else` arm - that arm is only reached when no policy
        # could be loaded at all. The change must be refused with the unchanged
        # sentinel, and the permit must not gain a delegation record, or a later
        # reader could mistake "never examined" for "examined and admitted".
        errors, permit = _run(paths=["root/trustees.yaml"], policy=_policy())
        self.assertEqual(errors[0], C0_APPROVAL_ERROR)
        self.assertNotIn("delegation", permit)

    def test_an_admitted_grant_does_record_a_delegation(self) -> None:
        # The mirror image: when the grant does admit it, the permit must carry
        # the record. Without both halves, neither state is pinned.
        grant = _grant(scopes=[{"paths": ["docs/**"], "risk": "C0-scoped"}])
        errors, permit = _run(
            paths=["docs/design/a.md"],
            policy=_policy(c0_delegation=_delegation(grant=grant)),
        )
        self.assertEqual(errors, [])
        self.assertIsInstance(permit.get("delegation"), dict)


class HardProtectedPathTests(unittest.TestCase):
    """The six structural barriers, independent of the grant document."""

    PROTECTED = (
        "root/trustees.yaml",
        ".github/workflows/verdict.yml",
        "spec/admission/schemas/standing-grant.schema.json",
        "policies/change-harness.policy.json",
        "src/change_harness/verify.py",
        "src/change_harness/verification/verify.py",
        "src/change_harness/grants.py",
        "src/change_harness/root/grants.py",
        "src/change_harness/r3_seats.py",
        "src/change_harness/review/r3_seats.py",
        "src/change_harness/hidden_tests.py",
        "src/change_harness/verification/hidden_tests.py",
        "src/change_harness/review_policy.py",
        "src/change_harness/review/review_policy.py",
        "gate/github/merge_pr.mjs",
        "scripts/ops/build_action_bundle.py",
    )

    def test_each_protected_path_has_a_reason(self) -> None:
        for path in self.PROTECTED:
            self.assertIsNotNone(
                grants_module.hard_protected_reason(path), path
            )

    def test_delegable_paths_have_no_reason(self) -> None:
        for path in ("docs/design/a.md", "templates/hosts/b.py", "README.md",
                     "src/change_harness/audit.py"):
            self.assertIsNone(grants_module.hard_protected_reason(path), path)

    def test_grant_claiming_every_protected_path_is_refused(self) -> None:
        # The grant lists all six in scopes and leaves forbidden_paths empty:
        # nothing but the code constant can stop it.
        grant = _grant(
            scopes=[{"paths": [f"{p.rstrip('/')}/**" for p in self.PROTECTED]
                     + list(self.PROTECTED), "risk": "C0-scoped"}],
            forbidden_paths=[],
        )
        for path in self.PROTECTED:
            errors, _ = _run(
                paths=[path],
                policy=_policy(c0_delegation=_delegation(grant=grant)),
            )
            self.assertEqual(errors[0], C0_APPROVAL_ERROR, path)
            self.assertIn("protected C0 path", " ".join(errors), path)

    def test_a_policy_json_outside_policies_is_still_refused(self) -> None:
        # The prefix barrier covers `policies/`; a second barrier covers any
        # `*.policy.json` anywhere else. Without this case, deleting the second
        # barrier left the suite green, because every existing test used a path
        # the prefix table already caught.
        grant = _grant(
            scopes=[{"paths": ["**"], "risk": "C0-scoped"}],
            forbidden_paths=[],
        )
        for path in (
            "templates/hosts/consumer.policy.json",
            "nested/deep/thing.policy.json",
            "change-harness.policy.json",
        ):
            errors, _ = _run(
                paths=[path],
                policy=_policy(c0_delegation=_delegation(grant=grant)),
            )
            self.assertEqual(errors[0], C0_APPROVAL_ERROR, path)
            self.assertIn(".policy.json", " ".join(errors), path)

    def test_the_grant_module_refuses_a_policy_json_too(self) -> None:
        grant = _grant(
            scopes=[{"paths": ["**"], "risk": "C0-scoped"}],
            forbidden_paths=[],
        )
        ok, reason = grants_module.authorize_c0(
            grant,
            ["templates/hosts/consumer.policy.json"],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=_seats(),
        )
        self.assertFalse(ok)
        self.assertIn("protected C0 path", reason)

    def test_grant_authorize_refuses_protected_directly(self) -> None:
        grant = _grant(
            scopes=[{"paths": ["**"], "risk": "C0-scoped"}],
            forbidden_paths=[],
        )
        for path in self.PROTECTED:
            ok, reason = grants_module.authorize_c0(
                grant,
                [path],
                now=NOW,
                signature_verified=True,
                quorum_ok=True,
                seats=_seats(),
            )
            self.assertFalse(ok, path)
            self.assertIn("protected C0 path", reason, path)

    def test_grants_module_refuses_even_without_its_own_forbidden_list(self) -> None:
        # Same forged grant, module NOT neutered: forbidden_paths is empty and
        # scopes claim ``**``. Only the code constant stands between this grant
        # and every protected path.
        grant = _grant(
            scopes=[{"paths": ["**"], "risk": "C0-scoped"}],
            forbidden_paths=[],
        )
        for path in self.PROTECTED:
            ok, reason = grants_module.authorize_c0(
                grant,
                [path],
                now=NOW,
                signature_verified=True,
                quorum_ok=True,
                seats=_seats(),
            )
            self.assertFalse(ok, path)
            self.assertIn("not delegable", reason, path)

    def test_verifier_barrier_is_independent_of_the_grant_module(self) -> None:
        # The verifier keeps its own check with its own table. Blinding the
        # grant module's checker entirely must still leave the verifier
        # refusing a protected path -- i.e. the verifier is not merely relaying
        # the module's verdict.
        import sys

        shared = sys.modules[grants_module.__name__]
        original = shared.hard_protected_reason
        shared.hard_protected_reason = lambda _path: None
        try:
            for path in self.PROTECTED:
                self.assertIsNone(shared.hard_protected_reason(path), path)
                bundle = _bundle()
                permit = _permit(bundle)
                grant = _grant(
                    scopes=[{"paths": ["**"], "risk": "C0-scoped"}],
                    forbidden_paths=[],
                )
                errors = verify_module._c0_delegation_errors(
                    bundle,
                    permit,
                    now=NOW,
                    base_policy=_policy(c0_delegation=_delegation(grant=grant)),
                    changed_paths=[path],
                    base_tree=None,
                    root_approval_paths=[path],
                )
                self.assertIn(C0_APPROVAL_ERROR, errors, path)
                self.assertIn("not delegable", " ".join(errors), path)
        finally:
            shared.hard_protected_reason = original

    def test_verifier_copy_also_resolves_traversal(self) -> None:
        # The verifier's table is a second, independent copy - it is what runs
        # when the grant module's own guard is the thing that broke. That
        # backup must not be weaker on spelling: with the module blinded, a
        # path that only *resolves* to a protected file would otherwise walk
        # straight through the copy that exists to catch exactly this.
        import sys

        shared = sys.modules[grants_module.__name__]
        original = shared.hard_protected_reason
        shared.hard_protected_reason = lambda _path: None
        try:
            cases = (
                "templates/hosts/../../root/trustees.yaml",
                "docs/design/../../.github/workflows/ci.yml",
                "./spec/admission/schemas/standing-grant.schema.json",
                "src/x/../../src/change_harness/verify.py",
            )
            for path in cases:
                bundle = _bundle()
                permit = _permit(bundle)
                grant = _grant(
                    scopes=[{"paths": ["**"], "risk": "C0-scoped"}],
                    forbidden_paths=[],
                )
                errors = verify_module._c0_delegation_errors(
                    bundle,
                    permit,
                    now=NOW,
                    base_policy=_policy(c0_delegation=_delegation(grant=grant)),
                    changed_paths=[path],
                    base_tree=None,
                    root_approval_paths=[path],
                )
                self.assertIn(C0_APPROVAL_ERROR, errors, path)
                self.assertIn("not delegable", " ".join(errors), path)
        finally:
            shared.hard_protected_reason = original

    def test_protection_cannot_be_removed_by_editing_the_document(self) -> None:
        # No field in the grant or the policy can add a protected path back.
        grant = _grant(
            scopes=[{"paths": ["src/change_harness/verify.py"], "risk": "C0-scoped"}],
            forbidden_paths=[],
        )
        policy = _policy(
            c0_delegation=_delegation(grant=grant),
            c0=["src/change_harness/verify.py", "docs/design/**"],
        )
        errors, _ = _run(paths=["src/change_harness/verify.py"], policy=policy)
        self.assertEqual(errors[0], C0_APPROVAL_ERROR)
        self.assertIn("protected C0 path", " ".join(errors))


class PolicyPathTests(unittest.TestCase):
    def test_callable_verifier_is_honoured(self) -> None:
        delegation = _delegation()
        del delegation["signature_valid"]
        delegation["signature_verifier"] = lambda _candidate: True
        bundle = _bundle()
        permit = _permit(bundle)
        errors = _delegation_errors(
            bundle,
            permit,
            now=NOW,
            base_policy=_policy(c0_delegation=delegation),
            changed_paths=["docs/design/a.md"],
            base_tree=None,
            root_approval_paths=["docs/design/a.md"],
        )
        self.assertEqual(errors, [])
        self.assertEqual(permit["delegation"]["path"], "standing-grant")

    def test_policy_file_on_disk_declares_delegation(self) -> None:
        with TemporaryDirectory() as tmp:
            policy_path = Path(tmp) / "consumer.policy.json"
            policy_path.write_text(
                json.dumps(_policy(c0_delegation=_delegation())),
                encoding="utf-8",
            )
            bundle = _bundle()
            permit = _permit(bundle)
            errors = verify_documents(
                bundle,
                permit,
                now=NOW,
                root_approval_paths=["docs/design/a.md"],
                base_tree=None,
                root_approval_policy_path=policy_path,
            )
        self.assertEqual(errors, [])


class MutationAnchorTests(unittest.TestCase):
    """These tests exist so that the following mutations turn the suite red."""

    def test_protected_patterns_are_not_empty(self) -> None:
        self.assertTrue(grants_module.PROTECTED_PATH_PATTERNS)
        labels = {label for label, _ in grants_module.PROTECTED_PATH_PATTERNS}
        for required in ("root/", ".github/", "spec/", "policies/"):
            self.assertIn(required, labels)
        joined = " ".join(label for label, _ in grants_module.PROTECTED_PATH_PATTERNS)
        self.assertIn("verify.py", joined)
        self.assertIn("grants.py", joined)

    def test_verifier_calls_hard_protected_reason(self) -> None:
        # If the verifier-side re-check is deleted, a perfectly valid grant
        # that names ``root/**`` must stop admitting the change. The grant here
        # is otherwise fully acceptable; nothing but the barrier refuses it.
        grant = _grant(
            scopes=[{"paths": ["root/**"], "risk": "C0-scoped"}],
            forbidden_paths=[],  # deliberately empty: only the barrier remains
        )
        bundle = _bundle()
        permit = _permit(bundle)
        errors = verify_module._c0_delegation_errors(
            bundle,
            permit,
            now=NOW,
            base_policy=_policy(c0_delegation=_delegation(grant=grant)),
            changed_paths=["root/trustees.yaml"],
            base_tree=None,
            root_approval_paths=["root/trustees.yaml"],
        )
        self.assertEqual(errors[0], C0_APPROVAL_ERROR)
        self.assertIn("not delegable", " ".join(errors))


if __name__ == "__main__":
    unittest.main()
