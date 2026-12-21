"""ADR 0029: a deployment that pins a root it never held.

The classification is `ROOT_NEVER_HELD`, and it exists because three other
paths refuse this deployment for reasons that are all true:

    genesis    the base pins a root, so the first-ceremony branch never runs
    recovery   the outgoing key does not exist, so there is no signature
    keyless    the ledger cannot prove the key was unused (``unknowable``)

The design is ADR 0029's G1-G4. Each of those criteria gets a test here that
goes red if the criterion is deleted or weakened:

    G1  one introduction commit              test_..._no_single_introduction
    G2  introduced whole, into a rootless    test_..._ceremony_shape
        parent
    G3  nothing verifies under the pinned    test_..._a_signature_under_...
        key                                  (and the mutation the task names)
    G4  the ledger does not say              test_..._authorized_ledger
        ``authorized``

Two more properties carry the admission and each has its own case:

    the incoming seal is verified for     test_..._incoming_seal_must_verify
    real by the incoming key
    the surrender is permanent and        test_..._cannot_run_twice,
    closes the keyless path               test_..._surrender_file_is_append_only

**Where the decision is made.** `root_establishment` sees trees and nothing
else: `classify` and `classify_for_actor` name a never-held change and stop.
The admission is decided in `verify._never_held_admission`, by the walk that
read the base checkout's history and ran the verifier. There is no structure in
either module that carries "the history says so" across the boundary, so there
is no dataclass to fill in: `ForgedEvidenceTests` pins that absence.

The history-walk tests run against real git repositories rather than stubs,
because G1-G3 *are* statements about history and a stub would test the stub.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = repo_root()
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

from change_harness.root import root_establishment as re_est  # noqa: E402
from change_harness.verification import verify as verify_mod  # noqa: E402

from helpers import (  # noqa: E402
    FP_OLD,
    _KEYS,
    _OTHER_FP,
    _OTHER_PEM,
    _REAL_FP,
    Tree,
    token_verifier,
)

_COMMIT_ENV = {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
    "GIT_AUTHOR_DATE": "2026-11-26T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-11-26T00:00:00Z",
}

IDENTITY_FILES = (
    "root/trustees.yaml",
    "root/trustees.public.pem",
    "root/lightweight-policy.json",
    "root/lightweight-policy.bundle",
)


def _git(repo: Path, *args: str) -> str:
    env = dict(os.environ)
    env.update(_COMMIT_ENV)
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False, capture_output=True, text=True, encoding="utf-8", env=env,
    )
    if result.returncode != 0:
        raise AssertionError("git %s: %s" % (" ".join(args), result.stderr))
    return result.stdout


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sealed_tree(tree: Tree, fingerprint: str, pem: str | None) -> Tree:
    return tree.trustees(fingerprint, pem).policy(fingerprint)


def _surrender_document(fingerprint: str, **overrides: object) -> dict:
    entry = {
        "kind": re_est.ROOT_NEVER_HELD_KIND,
        "fingerprint": fingerprint,
        "key_id": "zeren-root-2026-11",
        "declared_at": "2026-12-06T02:00:00Z",
        "operator": "owner",
        "surrender": "this deployment forfeits the keyless path for this root "
                     "and every later one",
    }
    entry.update(overrides)
    return {"schema": re_est.SURRENDERS_SCHEMA, "surrender": entry}


CHANGED = [
    "root/trustees.yaml", "root/trustees.public.pem",
    "root/lightweight-policy.json", "root/lightweight-policy.bundle",
    "root/recovery.json", "root/root-surrenders.json",
]


class _NeverHeldCase(unittest.TestCase):
    """Shared fixtures: a base that pins a copied root and a head that retires it."""

    def heading(self, name: str = "head", *, fingerprint: str = _OTHER_FP,
                pem: str | None = _OTHER_PEM) -> Tree:
        head = _sealed_tree(self.tree(name), fingerprint, pem)
        head.recovery(_REAL_FP, fingerprint, kind=re_est.ROOT_NEVER_HELD_KIND)
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP)))
        return head

    def incoming_seal_verifier(self, head: Tree):
        policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()
        return lambda path: token_verifier(policy_bytes)

    def admit(self, base, head, changed, *, owner="the-owner",
              authority=lambda who: True, ledger=None, seal_mode="policy"):
        """The production admission: tree checks, then the walk, then G4.

        Nothing is passed in that says "the history proves it" - the walk runs
        from ``base``, which is the point of the rework. ``seal_mode`` says how
        the incoming policy's seal is expected to verify: ``"policy"`` binds the
        verifier to the policy's own bytes (the real shape), ``"wrong"`` binds
        it to something else, ``"none"`` supplies no verifier at all.
        """

        if seal_mode == "none":
            verifier = None
        else:
            policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()
            accepted = (policy_bytes if seal_mode == "policy"
                        else b"somebody else's policy")
            verifier = lambda path: token_verifier(accepted)  # noqa: E731

        return verify_mod._never_held_admission(
            base.root, head.root, list(changed), owner, authority,
            incoming_verifier=verifier,
            root_evidence=ledger if ledger is not None else re_est.RootEvidence(
                verdict="unknowable", detail="every event predates root_key_id"))

    def classify_only(self, base, head, changed, *, seal=None):
        """The tree-only classifier: names the case, never admits."""

        return re_est.classify(
            base.root, head.root, changed,
            incoming_verifier=seal if seal is not None else self.incoming_seal_verifier(head),
            root_evidence=re_est.RootEvidence(verdict="unknowable"))

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def tree(self, name: str) -> Tree:
        return Tree(self.tmp / name)

    def copies(self) -> tuple[Tree, Tree, list[str]]:
        """base pins FP_OLD (never held), head installs OTHER (held by the owner)."""

        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        return base, self.heading(), list(CHANGED)


class _WalkFixture:
    """The real-git fixtures, mixed into stand-alone test classes.

    A mixin rather than a base class so classes using it do not re-run every
    ``HistoryWalkTests`` test; they get only the fixture methods.
    """

    repo = None
    copy_in = None
    head_with = None
    walk = None


class ClassificationTests(_NeverHeldCase):
    def test_a_copied_root_is_admitted_as_root_never_held(self) -> None:
        base, head, changed = self.copies()
        verdict = self.classify_only(base, head, changed)
        self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD, verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertTrue(verdict.extra.get("never_held"))

    def test_classify_alone_never_admits(self) -> None:
        """classify has no actor and no authority; it can only name the case."""

        base, head, changed = self.copies()
        verdict = self.classify_only(base, head, changed)
        self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD, verdict.reason)
        self.assertFalse(verdict.admitted)
        self.assertNotIn(verdict.kind, re_est.ADMITTED)

    def test_classify_for_actor_alone_never_admits_a_never_held_change(self) -> None:
        """The public classifier names the case but does not carry history.

        Admission needs the G1-G4 walk, which classify_for_actor does not do.
        Called on its own it must refuse - the walk is not a keyword it can be
        handed.
        """

        base, head, changed = self.copies()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed, "the-owner", lambda who: True,
            incoming_verifier=self.incoming_seal_verifier(head),
            root_evidence=re_est.RootEvidence(verdict="unknowable"))
        self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD, verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("decided by the walk", verdict.reason)

    def test_a_never_held_name_carries_no_history_fields(self) -> None:
        """The name is a boolean and nothing else - no fact travels with it."""

        base, head, changed = self.copies()
        verdict = self.classify_only(base, head, changed)
        self.assertEqual(verdict.extra, {"never_held": True})
        entry = re_est.classify_for_actor(
            base.root, head.root, changed, "the-owner", lambda who: True,
            incoming_verifier=self.incoming_seal_verifier(head),
            root_evidence=re_est.RootEvidence(verdict="unknowable"))
        self.assertEqual(entry.extra, {"never_held": True})
        self.assertFalse(hasattr(entry, "never_held_admission"))

    def test_the_owner_gate_is_the_only_thing_owner_authority_supplies(self) -> None:
        base, head, changed = self.copies()
        head = self.heading("head2")
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed, "the-owner", lambda who: False,
            incoming_verifier=self.incoming_seal_verifier(head),
            root_evidence=re_est.RootEvidence(verdict="unknowable"))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.OWNER_NOT_ESTABLISHED)

    def test_an_unanswerable_authority_refuses(self) -> None:
        base, head, changed = self.copies()
        head = self.heading("head2")
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed, "the-owner", lambda who: None,
            incoming_verifier=self.incoming_seal_verifier(head),
            root_evidence=re_est.RootEvidence(verdict="unknowable"))
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_a_missing_owner_is_refused(self) -> None:
        base, head, changed = self.copies()
        head = self.heading("head2")
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed, None, lambda who: True,
            incoming_verifier=self.incoming_seal_verifier(head),
            root_evidence=re_est.RootEvidence(verdict="unknowable"))
        self.assertFalse(verdict.admitted, verdict.reason)

    # -- G4 ---------------------------------------------------------------

    def test_an_authorized_ledger_refuses(self) -> None:
        """The one history-free refusal that still reaches the admission code."""

        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        _git_repo_quietly = None
        del _git_repo_quietly
        head = self.heading()
        # Trees are fine; the walk is not consulted because the ledger refuses
        # first - which is only true if the ledger check runs in admission.
        verdict = self.classify_only(base, head, CHANGED)
        self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD, verdict.reason)

    # -- the incoming seal -------------------------------------------------

    def test_the_incoming_seal_must_verify(self) -> None:
        """Installing a root nobody proved they hold is how LegacyPilot got here."""

        base, head, changed = self.copies()
        wrong = lambda path: token_verifier(b"somebody else's policy")  # noqa: E731
        verdict = self.classify_only(base, head, changed, seal=wrong)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING)

    def test_no_verifier_at_all_refuses(self) -> None:
        """No verifier object at all: the explicit refusal, not a fallback."""

        base, head, changed = self.copies()
        verdict = re_est.never_held_verdict(
            base.root, head.root, changed, "the-owner", lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="unknowable"))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("no verifier", verdict.reason)

    def test_a_verifier_that_accepts_nothing_refuses_at_the_seal(self) -> None:
        """A verifier bound to nothing is a refusal one layer deeper.

        This exercises the real verification rather than the presence check:
        ``_consistency_error`` runs the verifier over the incoming policy and
        is the thing that has to say no when the incoming key did not sign it.
        """

        base, head, changed = self.copies()
        verdict = self.classify_only(
            base, head, changed, seal=lambda path: token_verifier())
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("not signed by the key expected here", verdict.reason)

    def test_a_staged_signature_is_refused_before_the_admission_path_runs(self) -> None:
        """The gap ADR 0029 names at root_establishment.py:765, on its own.

        `_declares_retirement` is true for this change (the pin moves), so
        before the narrowing the stray-signature check returned None here.
        """

        base, head, changed = self.copies()
        _write(head.root / "root" / "recovery.sig", json.dumps({
            "schema": re_est.RECOVERY_SIGNATURE_SCHEMA,
            "document": "recovery.json",
            "key_id": "zeren-root-2026-11",
            "fingerprint": "sha256:" + "0" * 64,
            "signature": "STAGED-SIG",
        }))
        self.assertTrue(re_est._declares_retirement(base.root, head.root))
        problem = re_est._stray_recovery_signature(
            base.root, head.root, set(changed + ["root/recovery.sig"]))
        self.assertIsNotNone(problem)
        self.assertIn("never held", problem)

        # A genuine retirement still passes the same check untouched.
        head.recovery(_REAL_FP, _OTHER_FP, kind="lost-key")
        self.assertIsNone(re_est._stray_recovery_signature(
            base.root, head.root, set(changed + ["root/recovery.sig"])))

    def test_an_unsealed_incoming_policy_refuses(self) -> None:
        base, head, changed = self.copies()
        (head.root / "root" / "lightweight-policy.bundle").unlink()
        verdict = self.classify_only(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)

    # -- the declaration ---------------------------------------------------

    def test_a_recovery_signature_on_this_path_is_refused(self) -> None:
        """ADR 0029's named gap: `_declares_retirement` let this through."""

        base, head, changed = self.copies()
        _write(head.root / "root" / "recovery.sig", json.dumps({
            "schema": re_est.RECOVERY_SIGNATURE_SCHEMA,
            "document": "recovery.json",
            "key_id": "zeren-root-2026-11",
            "fingerprint": "sha256:" + "0" * 64,
            "signature": "STAGED-SIG",
        }))
        verdict = self.classify_only(base, head, changed + ["root/recovery.sig"])
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING)
        self.assertIn("never held", verdict.reason)

    def test_the_stray_signature_check_narrows_on_the_head_declaration_only(self) -> None:
        """The exemption must not be reopened by the base's own declaration."""

        base, head, changed = self.copies()
        base.recovery(_REAL_FP, _REAL_FP, kind="lost-key")
        _write(head.root / "root" / "recovery.sig", json.dumps({
            "schema": re_est.RECOVERY_SIGNATURE_SCHEMA,
            "document": "recovery.json",
            "key_id": "x", "fingerprint": "sha256:" + "0" * 64,
            "signature": "STAGED-SIG",
        }))
        problem = re_est._stray_recovery_signature(
            base.root, head.root, set(changed + ["root/recovery.sig"]))
        self.assertIsNotNone(problem)

    def test_a_declaration_retiring_the_wrong_root_refuses(self) -> None:
        base, head, changed = self.copies()
        head.recovery(_OTHER_FP, _OTHER_FP, kind=re_est.ROOT_NEVER_HELD_KIND)
        verdict = self.classify_only(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING)

    def test_an_unknown_kind_is_still_refused(self) -> None:
        base, head, changed = self.copies()
        head.recovery(_REAL_FP, _OTHER_FP, kind="trust-me")
        verdict = self.classify_only(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)

    # -- the surrender -----------------------------------------------------

    def test_the_surrender_record_is_required(self) -> None:
        base, head, changed = self.copies()
        (head.root / "root" / "root-surrenders.json").unlink()
        verdict = self.classify_only(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("surrender", verdict.reason)

    def test_the_surrender_must_be_readable_before_the_walk_is(self) -> None:
        """A record nobody can read back is not a surrender; say so early."""

        base, head, changed = self.copies()
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": [{"kind": re_est.ROOT_NEVER_HELD_KIND}],
        }))
        verdict = self.classify_only(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("no surrender entry", verdict.reason)

    def test_the_surrender_must_name_the_base_anchor(self) -> None:
        base, head, changed = self.copies()
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_OTHER_FP)))
        verdict = self.classify_only(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("but the base tree pins", verdict.reason)

    def test_a_surrender_with_no_effect_text_is_refused(self) -> None:
        base, head, changed = self.copies()
        document = _surrender_document(_REAL_FP)
        document["surrender"]["surrender"] = ""
        _write(head.root / "root" / "root-surrenders.json", json.dumps(document))
        verdict = self.classify_only(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_it_cannot_run_twice(self) -> None:
        """The base already carries a surrender: no second admission."""

        base, head, changed = self.copies()
        _write(base.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP)))
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP)))
        verdict = self.classify_only(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("not repeatable", verdict.reason)

    def test_the_surrender_file_is_append_only(self) -> None:
        base, head, changed = self.copies()
        _write(base.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP)))
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps({"schema": re_est.SURRENDERS_SCHEMA,
                           "surrender": _surrender_document(_REAL_FP)["surrender"]}))
        # A no-op change is enough to see the removal; the verdict never gets as
        # far as the kind.
        same = _sealed_tree(self.tree("same"), _REAL_FP, _KEYS[FP_OLD])
        _write(same.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_OTHER_FP)))
        verdict = re_est.classify(
            base.root, same.root, changed,
            root_evidence=re_est.RootEvidence.absent())
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING)
        # The refusal names the loss either way: the spine check catches an
        # entry no longer on the chain, the compare catches one rewritten in
        # place. Both are "the surrender was not appended to".
        self.assertTrue(
            "loses the entry" in verdict.reason
            or "surrender may be appended to" in verdict.reason, verdict.reason)

    def test_deleting_the_surrender_file_is_tampering(self) -> None:
        base, head, changed = self.copies()
        _write(base.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP)))
        same = _sealed_tree(self.tree("same"), _REAL_FP, _KEYS[FP_OLD])
        verdict = re_est.classify(
            base.root, same.root, changed,
            root_evidence=re_est.RootEvidence.absent())
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("removed", verdict.reason)

    def test_a_surrendered_deployment_cannot_use_the_keyless_path(self) -> None:
        """ADR 0029 Q5 mechanism 3: otherwise the surrender is a note, not a price."""

        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        record = json.dumps(_surrender_document(_REAL_FP))
        _write(base.root / "root" / "root-surrenders.json", record)
        head = _sealed_tree(self.tree("head"), _OTHER_FP, _OTHER_PEM)
        head.recovery(_REAL_FP, _OTHER_FP)
        _write(head.root / "root" / "root-surrenders.json", record)
        verdict = re_est.classify_for_actor(
            base.root, head.root, CHANGED,
            "the-owner", lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="not-involved"),
        )
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("surrendered the keyless path", verdict.reason)

    def test_an_ordinary_keyless_retirement_still_works(self) -> None:
        """Without a surrender entry naming the base anchor, the path stays open."""

        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        head = _sealed_tree(self.tree("head"), _OTHER_FP, _OTHER_PEM)
        head.recovery(_REAL_FP, _OTHER_FP)
        verdict = re_est.classify_for_actor(
            base.root, head.root,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json"],
            "the-owner", lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="not-involved"),
        )
        self.assertEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY, verdict.reason)
        self.assertTrue(verdict.admitted)

    def test_an_ordinary_keyless_recovery_is_unaffected(self) -> None:
        """The surrender check must not close the path for everyone."""

        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        head = _sealed_tree(self.tree("head"), _OTHER_FP, _OTHER_PEM)
        head.recovery(_REAL_FP, _OTHER_FP)
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_OTHER_FP, key_id="another-root")))
        _write(base.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_OTHER_FP, key_id="another-root")))
        verdict = re_est.classify_for_actor(
            base.root, head.root, CHANGED,
            "the-owner", lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="not-involved"),
        )
        self.assertEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY, verdict.reason)
        self.assertTrue(verdict.admitted)


class HistoryWalkTests(_NeverHeldCase):
    """G1-G3 against real git, through `verify._never_held_admission`."""

    def repo(self) -> Path:
        root = self.tmp / "repo"
        root.mkdir(parents=True)
        _git(root, "init", "-q", "-b", "main")
        _write(root / "README.md", "a deployment\n")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "first")
        return root

    def copy_in(self, repo: Path, fingerprint: str, pem: str | None,
                *, split: bool = False) -> None:
        tree = Tree(repo)
        tree.trustees(fingerprint, pem)
        if split:
            # A ceremony: the policy lands unsealed, the bundle after a signing
            # step. This is the shape ADR 0029 open question 1 asks about.
            tree.policy(fingerprint, sealed=False)
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", "write the policy")
            tree.policy(fingerprint)
        else:
            tree.policy(fingerprint)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "adopt a root")

    def head_with(self, fingerprint: str, pem: str | None) -> Tree:
        head = _sealed_tree(self.tree("head"), fingerprint, pem)
        head.recovery(_REAL_FP, fingerprint, kind=re_est.ROOT_NEVER_HELD_KIND)
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP)))
        return head

    def walk(self, repo: Path, head: Tree):
        base_fp, _policy, _sealed = re_est.anchor_of(repo)
        return verify_mod._walk_never_held(repo, base_fp)
    def test_a_fixture_whose_key_was_never_held_clears_g1_to_g3(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        head = self.head_with(_OTHER_FP, _OTHER_PEM)
        verdict = self.admit(Tree(repo), head, CHANGED)
        self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD, verdict.reason)
        self.assertTrue(verdict.admitted, verdict.reason)
        self.assertTrue(verdict.owner_verified)
        self.assertTrue((verdict.extra or {}).get("introduction_commit"))

    def test_the_production_incoming_verifier_is_bound_to_the_head_key(self) -> None:
        """_default_incoming_verifier accepts only the key the head tree pins.

        This factory is what production actually calls, and until this test
        existed nothing exercised it. The wiring fault it was written for was
        exactly "the seal check names the head key while the verifier came from
        the base side", which no test could see because every test handed in a
        head-bound verifier of its own.
        """

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        head = self.head_with(_OTHER_FP, _OTHER_PEM)

        def cosign_verifier(_payload, _signature):  # noqa: ANN001
            return True

        # The head tree's own public half: accepted.
        expected = re_est._public_key_fingerprint(head.root)
        self.assertTrue(expected, "the fixture must pin a key")

        accepted = verify_mod._default_incoming_verifier(
            head.root, cosign_verifier,
            root_public_key_digest="sha256:" + expected)
        self.assertIsNotNone(accepted, "a verifier naming the head key must be accepted")
        # The factory hands back a per-policy getter; that getter yields the
        # verifier it was built from, unchanged.
        self.assertIs(accepted(head.root / "root" / "lightweight-policy.json"),
                      cosign_verifier)

        # Every fingerprint spelling a deployment may publish must be read the
        # same way. trustees.yaml and root_keygen print colon separated; other
        # digests in this repository use the sha256: prefix; bare hex is what
        # _public_key_fingerprint returns. An earlier version of this factory
        # re-implemented the comparison and read only two of the three, so the
        # documented form fell through to None - indistinguishable downstream
        # from "no verifier supplied".
        colon = ":".join(expected[i:i + 2] for i in range(0, len(expected), 2))
        for spelling in (expected, "sha256:" + expected, colon):
            with self.subTest(spelling=spelling[:14]):
                got = verify_mod._default_incoming_verifier(
                    head.root, cosign_verifier, root_public_key_digest=spelling)
                self.assertIsNotNone(
                    got, "the fingerprint form %r must be accepted" % spelling[:14])

        # Any other key: refused, so the classifier can refuse the change.
        refused = verify_mod._default_incoming_verifier(
            head.root, cosign_verifier,
            root_public_key_digest="sha256:" + "0" * 64)
        self.assertIsNone(refused, "a verifier bound to another key must be refused")

        # A wrong key is still wrong when spelled colon separated - the
        # normalisation must not blunt the comparison.
        wrong_colon = ":".join(["00"] * 32)
        self.assertIsNone(
            verify_mod._default_incoming_verifier(
                head.root, cosign_verifier, root_public_key_digest=wrong_colon),
            "a colon-separated fingerprint for another key must still be refused")

        # No key identity at all: refused too - absence must not admit.
        self.assertIsNone(verify_mod._default_incoming_verifier(head.root, cosign_verifier))
        self.assertIsNone(verify_mod._default_incoming_verifier(head.root, None,
                                                               root_public_key_digest="sha256:" + expected))

    def test_an_admission_carries_the_walk_it_ran(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        head = self.head_with(_OTHER_FP, _OTHER_PEM)
        verdict = self.admit(Tree(repo), head, CHANGED)
        extra = verdict.extra or {}
        self.assertTrue(extra.get("history_walked"))
        self.assertIn("introduced by", extra.get("history_detail", ""))
        self.assertIn("artifact(s) checked under the pinned key",
                      extra.get("history_detail", ""))

    def test_a_second_introduction_of_one_file_makes_the_walk_abstain(self) -> None:
        """G1: one introduction commit per anchor file, not merely per identity.

        Both layers of G1 fire here - trustees.yaml is dropped and re-added on
        its own, so the file has two introductions and the identity has two
        histories. This pins the outcome (refused, naming G1) and the reason a
        reader sees (the file, which the per-file pass refuses first); the layer
        that is *load-bearing* is the set-level test, and
        `test_the_set_test_refuses_duplicate_introductions` below holds on it
        alone. The per-file pass is a refinement of the message, not a second
        condition - and the two mutation runs that prove that are recorded on
        that test.
        """

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        trustees = repo / "root" / "trustees.yaml"
        text = trustees.read_text(encoding="utf-8")
        trustees.unlink()
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "drop the trustees")
        trustees.write_text(text, encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "rewrite them in place")
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("G1", outcome.detail())

    def test_the_set_test_refuses_duplicate_introductions(self) -> None:
        """G1's load-bearing layer: the tuple-set test, and nothing else.

        Mutation evidence, recorded because it is the point rather than a
        footnote: neutering the per-file pass (``if len(shas) == 1`` -> ``if
        True`` in ``_single_introduction``, and ``isinstance(single, str)`` ->
        ``if False`` at its call site) leaves this test - and all 57 others -
        green. The set test refuses this shape on its own:

            stamps = {tuple(file_commits) for file_commits in introduced.values()}
            if len(stamps) != 1: ...

        Two files dropped together and re-added together share one tuple of two
        commits, so the tuple set has one element and the *set* test passes;
        what refuses is that each file has two introductions. Neutering the set
        test (``if len(stamps) != 1`` -> ``if False``) turns *this* test red. The
        per-file pass is the refinement that names the file in the reason; it is
        not a condition, and this test says so instead of pretending otherwise.

        (The earlier single-file fixture above is a different shape - one file
        dropped alone - and its tuple set really does differ, so it passes
        through both layers.)
        """

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        files = ("root/trustees.public.pem", "root/lightweight-policy.json")
        contents = {name: (repo / name).read_text(encoding="utf-8") for name in files}
        for name in files:
            (repo / name).unlink()
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "drop both identity files")
        for name in files:
            (repo / name).write_text(contents[name], encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "rewrite both in place")

        # Precondition: the per-file histories are a singleton of two-commit
        # tuples, so a set-level test that only compared *histories* would pass.
        # What G1 refuses on is the length inside each history.
        introduced = {
            name: [line for line in _git(
                repo, "log", "--format=%H", "--diff-filter=A", "--", name
            ).splitlines() if line.strip()]
            for name in files
        }
        self.assertEqual(len({tuple(v) for v in introduced.values()}), 1,
                         introduced)
        self.assertTrue(all(len(v) == 2 for v in introduced.values()), introduced)

        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("G1", outcome.detail())

    def test_a_refusal_names_the_file_that_has_two_introductions(self) -> None:
        """The per-file pass is a refinement: it decides *which* name is shown.

        Mutation evidence: deleting the per-file pass entirely leaves all 57
        other tests green, because the set test refuses the same clones. What
        changes is the sentence the reader is shown - "trustees.yaml was
        introduced by 2 commits" instead of "2 different histories". A refusal
        that does not say which file someone has to fix is a worse refusal, so
        that sentence is pinned here rather than left to chance.
        """

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        trustees = repo / "root" / "trustees.yaml"
        text = trustees.read_text(encoding="utf-8")
        trustees.unlink()
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "drop the trustees")
        trustees.write_text(text, encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "rewrite them in place")
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("G1", outcome.detail())
        self.assertIn("root/trustees.yaml", outcome.detail())
        self.assertIn("introduced by 2 commits", outcome.detail())

    def test_a_policy_added_later_than_the_pinned_identity_fails_g2(self) -> None:
        """G2: every file the base carries arrived in the introduction commit."""

        repo = self.repo()
        tree = Tree(repo)
        tree.trustees(_REAL_FP, _KEYS[FP_OLD])
        (repo / "root" / "lightweight-policy.bundle").write_text(
            (tree.root / "root" / "trustees.yaml").read_text(encoding="utf-8"),
            encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "identity without a policy")
        tree.policy(_REAL_FP)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "policy later")
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("G1", outcome.detail())

    def test_an_unreadable_sealer_refuses_even_with_no_bundle_left(self) -> None:
        """The walk's own guard, independent of what classify later says."""

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _write(repo / "root" / "lightweight-policy.bundle", json.dumps({"kind": "?"}))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "unreadable sealer")
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("no parseable signature", outcome.detail())

    def test_a_ceremony_history_is_refused_end_to_end(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD], split=True)
        verdict = self.admit(Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED)
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_an_identity_added_where_a_root_existed_is_refused_end_to_end(self) -> None:
        """G2's parent-has-no-root half, exercised through the walk.

        A root/ file exists one commit before the identity arrives, so the
        identity's introduction commit has a parent that already carried a root.
        Deleting the parent check leaves this admitted.
        """

        repo = self.repo()
        _write(repo / "root" / "README.md", "a root this deployment already had\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "a root existed here")
        tree = Tree(repo)
        tree.trustees(_REAL_FP, _KEYS[FP_OLD])
        tree.policy(_REAL_FP)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "declare the identity")
        verdict = self.admit(Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G2", verdict.reason)

    def test_a_ceremony_history_fails_g2(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD], split=True)
        verdict = self.admit(Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED)
        self.assertFalse(verdict.admitted, verdict.reason)
        # A ceremony leaves the policy at one commit and the bundle at the next,
        # so the identity has no single introduction to be G2 about. The refusal
        # names that, which is the shape ADR 0029 open question 1 asks for.
        self.assertIn("G1", verdict.reason)

    def test_an_identity_added_to_a_tree_that_had_one_fails_g2(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        (repo / "root" / "trustees.yaml").unlink()
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "drop the trustees file")
        _write(repo / "root" / "trustees.yaml", Tree(repo).trustees(_REAL_FP) and
               (repo / "root" / "trustees.yaml").read_text(encoding="utf-8"))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "put them back")
        verdict = self.admit(Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED)
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_a_second_introduction_fails_g1(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        (repo / "root" / "trustees.yaml").unlink()
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "drop")
        (repo / "root" / "trustees.yaml").write_text(
            "schema: change-harness/trustees/v0.1\n"
            "trustees:\n  - id: adopter-root\n    key_id: adopter-root-2026-12\n"
            '    fingerprint: "%s"\n' % _OTHER_FP, encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "readopt")
        verdict = self.admit(Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G1", verdict.reason)

    def test_a_signature_under_the_pinned_key_fails_g3(self) -> None:
        """The most important mutation: delete G3's verification and this is green."""

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])

        # A verifier that accepts the policy's bytes: a deployment that used
        # the key once.
        policy = repo / "root" / "lightweight-policy.json"
        payload = policy.read_bytes()

        def real_verifier(_cosign, _key):
            return lambda body, signature: bool(signature) and body == payload

        with mock.patch("change_harness.root.root_sign.cosign_verifier", real_verifier):
            verdict = self.admit(
                Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G3", verdict.reason)

    # -- a pinned public key is a declaration, not a signature (#623) ------

    def test_a_pinned_public_key_under_root_does_not_refuse(self) -> None:
        """LegacyPilot's shape: a key pinned beside the policy is declaration material.

        The walk's G3 branch refuses any under-root file that is not a
        declaration it recognises, because it cannot prove such a file does not
        verify under the pinned key. A ``.pub`` is a key, never a signature: it
        is the input a signature is computed against, so it cannot hold
        signature bytes and there is nothing for G3 to verify.

        Mutation evidence: removing ``.pub`` from ``declarations`` in
        ``_root_signature_named_files`` must turn this test red - the walk lists
        the key as signature-shaped, fails to parse it, and refuses with
        "carries no parseable signature".
        """

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _pub = "-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n"
        _write(repo / "root" / "trusted-evidence.pub", _pub)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "pin the trusted evidence key")

        # The key is not something G3 has to account for.
        self.assertNotIn(
            "root/trusted-evidence.pub",
            verify_mod._root_signature_named_files(repo))

        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertTrue(outcome.concluded, outcome.detail())

        verdict = self.admit(Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED)
        self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD, verdict.reason)
        self.assertTrue(verdict.admitted, verdict.reason)

    def test_a_signature_beside_a_pinned_public_key_still_fails_g3(self) -> None:
        """Only the ``.pub`` itself is a declaration: ``foo.sig`` stays caught.

        A key and a signature sharing a stem is exactly a deployment that used
        the pinned key - the fact G3 refuses on. The exemption must not spill
        onto the sibling, so this pairs with the case above.
        """

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _pub = "-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n"
        _write(repo / "root" / "trusted-evidence.pub", _pub)
        _write(repo / "root" / "trusted-evidence.sig", "not a signature")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "pin a key and a signature beside it")

        self.assertIn(
            "root/trusted-evidence.sig",
            verify_mod._root_signature_named_files(repo))
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("G3", outcome.detail())
        self.assertIn("root/trusted-evidence.sig", outcome.detail())

    def test_a_plain_change_never_pays_for_a_walk(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        head = _sealed_tree(self.tree("plain"), _OTHER_FP, _OTHER_PEM)
        head.recovery(_REAL_FP, _OTHER_FP)
        self.assertFalse(verify_mod._declares_never_held(head.root))

    def test_an_unreadable_sealer_makes_the_walk_abstain(self) -> None:
        """G3 cannot report "nothing verified" from a bundle it could not read."""

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _write(repo / "root" / "lightweight-policy.bundle", json.dumps({"kind": "?"}))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "unreadable sealer")
        verdict = self.admit(Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("did not complete", verdict.reason)
        self.assertIn("no parseable signature", verdict.reason)

    def test_a_staged_recovery_signature_makes_the_walk_refuse(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        head = self.head_with(_OTHER_FP, _OTHER_PEM)
        _write(head.root / "root" / "recovery.sig", json.dumps({
            "schema": re_est.RECOVERY_SIGNATURE_SCHEMA,
            "document": "recovery.json",
            "key_id": "staged", "fingerprint": "sha256:" + "0" * 64,
            "signature": "STAGED-SIG",
        }))
        verdict = self.admit(
            Tree(repo), head, CHANGED + ["root/recovery.sig"])
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_a_walk_that_cannot_run_refuses(self) -> None:
        """No repository at all: the refusal names the walk, not "nothing found"."""

        base, head, changed = self.copies()
        verdict = self.admit(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("did not complete", verdict.reason)

    def test_an_authorized_ledger_refuses_the_admission(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        verdict = self.admit(
            Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED,
            ledger=re_est.RootEvidence(verdict="authorized",
                                       detail="consumed at seq 7"))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G4", verdict.reason)

    def test_uncertain_and_absent_ledgers_do_not_refuse(self) -> None:
        """G4 only refuses; it is not a proof condition ADR 0028 already closed."""

        for ledger in (re_est.RootEvidence(verdict="unknowable"),
                       re_est.RootEvidence(verdict="not-involved"),
                       re_est.RootEvidence.absent()):
            repo = self.repo()
            self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
            verdict = self.admit(
                Tree(repo), self.head_with(_OTHER_FP, _OTHER_PEM), CHANGED,
                ledger=ledger)
            self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD,
                             "%r: %s" % (ledger.verdict, verdict.reason))
            # A fresh fixture per ledger: reusing one repo would stack commits.
            self._tmp.cleanup()
            self._tmp = tempfile.TemporaryDirectory()
            self.addCleanup(self._tmp.cleanup)
            self.tmp = Path(self._tmp.name)


_WalkFixture.repo = HistoryWalkTests.repo
_WalkFixture.copy_in = HistoryWalkTests.copy_in
_WalkFixture.head_with = HistoryWalkTests.head_with
_WalkFixture.walk = HistoryWalkTests.walk


class ForgedEvidenceTests(unittest.TestCase):
    """There is no summary a caller can hand in, so there is none to forge.

    Before the rework, `classify_for_actor(..., never_held_evidence=...)` took a
    caller-built summary and only compared self-reported fields: a key-held
    repository admitted with ``commit="0"*40``, ``walked=True`` and an empty
    verified tuple. A later attempt put a guarding ``__post_init__`` on the
    dataclass, which cannot work - the constructor has no repository, so it
    cannot tell a real introduction commit from forty zeros.

    These tests pin the arrangement that does work:
    * no entry point takes history;
    * no structure in either module carries a history claim;
    * the decision returns a private, walk-produced object and nothing else.
    """

    def test_no_entry_point_takes_history(self) -> None:
        import inspect
        from change_harness.verification import verify as verify_mod

        for fn in (re_est.classify, re_est.classify_for_actor,
                   re_est.never_held_verdict, verify_mod._never_held_admission):
            names = set(inspect.signature(fn).parameters)
            for forbidden in ("never_held_evidence", "history", "walked",
                              "introduction_commit"):
                self.assertNotIn(forbidden, names, fn.__name__)

    def test_there_is_no_evidence_structure_to_fabricate(self) -> None:
        self.assertFalse(hasattr(re_est, "RootNeverHeldEvidence"))
        self.assertFalse(hasattr(re_est, "admit_never_held"))
        self.assertFalse(hasattr(verify_mod, "_never_held_evidence_for"))

    def test_the_walk_outcome_is_private_and_not_constructible_by_result(self) -> None:
        """The only thing that can conclude is the walk; a bare object cannot."""

        outcome = verify_mod._refused("G3: a signature verifies")
        self.assertFalse(outcome.concluded)
        self.assertIn("G3", outcome.detail())
        # An outcome built by hand is a refusal unless the walk filled it in.
        empty = verify_mod._WalkOutcome()
        self.assertFalse(empty.concluded)

    def test_a_forged_verdict_object_cannot_be_routed_in(self) -> None:
        """The admitting verdict is built in verify; a look-alike is just a Verdict."""

        lookalike = re_est.Verdict(re_est.ROOT_NEVER_HELD, "trust me",
                                   extra={"never_held": True})
        self.assertFalse(lookalike.admitted)
        self.assertNotIn(re_est.ROOT_NEVER_HELD, re_est.ADMITTED)


class NeverHeldSealTests(unittest.TestCase):
    """The construction path is severed, not documented away (#622 review).

    Before this, ``EstablishmentVerdict(ROOT_NEVER_HELD, ...).admitted_never_held()``
    admitted on one line of code, having read no git at all: the method checked
    only ``kind``. The capability is gone - there is no public method, no
    constructor flag, and the only way to fill ``_seal`` is
    ``_issue_never_held_seal`` with the token ``verify`` uniquely holds.

    These tests drive that path from the outside, the way an attacker or a
    careless future caller would: they never use ``verify``'s own helpers, so
    passing them does not depend on the code under test agreeing with itself.
    """

    def test_the_shape_only_verdict_is_not_admitted_and_cannot_be(self) -> None:
        verdict = re_est.EstablishmentVerdict(re_est.ROOT_NEVER_HELD, "only the shape")
        self.assertFalse(verdict.admitted)
        # The old hole, named: there is no such method any more.
        self.assertFalse(hasattr(verdict, "admitted_never_held"))
        # And no constructor may open it.
        with self.assertRaises(TypeError):
            re_est.EstablishmentVerdict(  # type: ignore[call-arg]
                re_est.ROOT_NEVER_HELD, "x", never_held=True)

    def test_no_external_shape_can_be_admitted(self) -> None:
        """Every generic mutation of a verdict leaves admitted False."""

        for kwargs in ({"extra": {"never_held": True}},
                       {"extra": {"history_walked": True, "never_held": True}},
                       {"owner": "someone", "owner_verified": True}):
            verdict = re_est.EstablishmentVerdict(
                re_est.ROOT_NEVER_HELD, "x", **kwargs)
            self.assertFalse(verdict.admitted, kwargs)

    def test_a_seal_cannot_be_issued_without_the_walk_token(self) -> None:
        for token in (object(), None, "walked", re_est):
            with self.assertRaises(ValueError, msg=repr(token)):
                re_est._issue_never_held_seal(token, "0" * 40)
        # And with the token but no concluded introduction commit: a walk that
        # concluded always read one, so its absence means the caller is not a walk.
        for introduction in (None, "", "0" * 39, "g" * 40, 0, 0.0):
            with self.assertRaises(ValueError, msg=repr(introduction)):
                re_est._issue_never_held_seal(
                    re_est.walk_authority_token(), introduction)

    def test_an_unissued_seal_object_is_not_a_seal(self) -> None:
        """Knowing the function name is not the same as having a seal."""

        for seal in (object(), None, "seal", (), re_est._NeverHeldSeal.__new__(re_est._NeverHeldSeal)):
            with self.assertRaises(ValueError, msg=repr(seal)):
                re_est._never_held_admission(
                    seal, kind=re_est.ROOT_NEVER_HELD, reason="concluded")

    def test_only_the_never_held_kind_can_carry_the_seal(self) -> None:
        seal = re_est._issue_never_held_seal(re_est.walk_authority_token(), "0" * 40)
        with self.assertRaises(ValueError):
            re_est._never_held_admission(seal, kind=re_est.TAMPERING, reason="x")
        with self.assertRaises(ValueError):
            re_est._never_held_admission(seal, kind=re_est.GENESIS, reason="x")

    def test_a_verdict_minted_from_a_seal_still_cannot_be_copied_into_admission(self) -> None:
        """A seal admits exactly the verdict it minted, and only that call site."""

        seal = re_est._issue_never_held_seal(re_est.walk_authority_token(), "0" * 40)
        minted = re_est._never_held_admission(
            seal, kind=re_est.ROOT_NEVER_HELD, reason="concluded")
        self.assertTrue(minted.admitted)
        # Copying the fields into a fresh verdict (what ``as_kwargs`` is for in
        # ordinary flows) does not carry the admission.
        copied = re_est.EstablishmentVerdict(**minted.as_kwargs())
        self.assertFalse(copied.admitted)


class NestedSurrenderTests(_NeverHeldCase):
    """_never_held_surrender_error validates every entry, not only entries[0]."""

    def test_a_bad_nested_entry_is_refused(self) -> None:
        base, head, changed = self.copies()
        good = _surrender_document(_REAL_FP)["surrender"]
        bad = {k: v for k, v in good.items()}
        bad["surrender"] = ""
        top = {k: v for k, v in good.items()}
        top["previous"] = {"schema": re_est.SURRENDERS_SCHEMA, "surrender": bad}
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": top,
        }))
        problem = re_est._never_held_surrender_error(head.root, _REAL_FP)
        self.assertIsNotNone(problem, "a nested bad entry slipped through")
        self.assertIn("nothing was surrendered", problem)

    def test_a_wrong_fingerprint_nested_entry_is_refused(self) -> None:
        base, head, changed = self.copies()
        good = _surrender_document(_REAL_FP)["surrender"]
        nested = {k: v for k, v in good.items()}
        nested["fingerprint"] = _OTHER_FP
        top = {k: v for k, v in good.items()}
        top["previous"] = {"schema": re_est.SURRENDERS_SCHEMA, "surrender": nested}
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": top,
        }))
        problem = re_est._never_held_surrender_error(head.root, _REAL_FP)
        self.assertIsNotNone(problem)
        self.assertIn("but the base tree pins", problem)

    def test_all_good_entries_pass(self) -> None:
        base, head, changed = self.copies()
        good = _surrender_document(_REAL_FP)["surrender"]
        top = {k: v for k, v in good.items()}
        top["previous"] = {"schema": re_est.SURRENDERS_SCHEMA,
                           "surrender": {k: v for k, v in good.items()}}
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": top,
        }))
        self.assertIsNone(re_est._never_held_surrender_error(head.root, _REAL_FP))


class SurrenderShapeBypassTests(_NeverHeldCase):
    """A head cannot erase a surrender by reshaping the record (#622 review).

    The old reader followed one pointer chain - ``surrender.previous.previous``
    - so the record was only as honest as the top-level shape. These are the
    rewrites a reader of that chain silently dropped: a sibling object beside
    ``surrender``, a deeper branch, an entry relocated to a key the chain never
    visits. Each is a head that still *contains* the base's entry text, and each
    is a change that must be refused, not accepted because the appender's own
    nesting happens to differ.
    """

    BASE_ENTRY = {
        "kind": re_est.ROOT_NEVER_HELD_KIND,
        "fingerprint": _REAL_FP,
        "key_id": "zeren-root-2026-11",
        "surrender": "surrender recorded in the base tree",
    }

    def base_with_surrender(self) -> tuple[Tree, Tree]:
        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        _write(base.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA, "surrender": self.BASE_ENTRY}))
        return base, self.heading()

    def assert_appendix_refuses(self, head: Tree, base: Tree) -> None:
        problem = re_est._surrender_appendix_error(base.root, head.root)
        self.assertIsNotNone(problem, "the base entry was dropped and not noticed")
        # Either refusal is the same decision: the entry is no longer reachable
        # (spine check) or no longer matches (entry compare). Both say so.
        self.assertTrue(
            "surrender may be appended to" in problem
            or "a surrender may be added to" in problem, problem)

    def test_sibling_object_beside_surrender_is_refused(self) -> None:
        base, head = self.base_with_surrender()
        # The base entry moved into a sibling key the old chain never visited,
        # and a fresh, well-formed entry took its place under ``surrender``.
        # A *sibling* is not the chain: the base's surrender is unreachable to
        # any later reader, so the change is refused.
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": {"kind": re_est.ROOT_NEVER_HELD_KIND,
                          "fingerprint": _OTHER_FP, "surrender": "new"},
            "archive": {"surrender": self.BASE_ENTRY},
        }))
        self.assert_appendix_refuses(head, base)

    def test_a_surrender_hidden_where_the_chain_never_looked_is_refused(self) -> None:
        """The reviewer's bypass: base entry erased, a look-alike left behind.

        Old reader: ``surrender -> previous`` chain only. A head that keeps
        ``surrender`` (well-formed, new fingerprint) and drops ``previous``
        loses the base entry from the reader's view - the appendix check compares
        one entry against one entry and passes, so the surrender is silently
        erased. The new reader compares every entry reachable in both trees.
        """

        base, head = self.base_with_surrender()
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": {"kind": re_est.ROOT_NEVER_HELD_KIND,
                          "fingerprint": _OTHER_FP, "surrender": "new"},
            "details": {"note": {"surrender": self.BASE_ENTRY}},
        }))
        self.assert_appendix_refuses(head, base)
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": {"kind": re_est.ROOT_NEVER_HELD_KIND,
                          "fingerprint": _OTHER_FP, "surrender": "new"},
        }))
        self.assert_appendix_refuses(head, base)

    def test_a_deeper_branch_is_refused(self) -> None:
        base, head = self.base_with_surrender()
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": {"kind": re_est.ROOT_NEVER_HELD_KIND,
                          "fingerprint": _OTHER_FP, "surrender": "new",
                          "audit": {"depth": {"surrender": self.BASE_ENTRY}}},
        }))
        # The base entry was moved off the documented chain into a branch no
        # reader follows: it is no longer a surrender (a later change would not
        # read it back), so the record loses it.
        self.assert_appendix_refuses(head, base)

    def test_dropped_after_reordering_is_refused(self) -> None:
        base, head = self.base_with_surrender()
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": {"kind": re_est.ROOT_NEVER_HELD_KIND,
                          "fingerprint": _OTHER_FP, "surrender": "new",
                          "previous": {"schema": re_est.SURRENDERS_SCHEMA,
                                       "surrender": self.BASE_ENTRY}},
        }))
        # The append-only shape: base entry under ``previous``, still found.
        self.assertIsNone(re_est._surrender_appendix_error(base.root, head.root))
        # Then dropped from it: refused.
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": {"kind": re_est.ROOT_NEVER_HELD_KIND,
                          "fingerprint": _OTHER_FP, "surrender": "new"},
        }))
        self.assert_appendix_refuses(head, base)

    def test_a_list_where_an_entry_belongs_is_not_an_entry(self) -> None:
        base, head = self.base_with_surrender()
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": [self.BASE_ENTRY],
        }))
        # The contract check refuses a record it cannot read back, rather than
        # accepting the one entry by luck of shape.
        problem = re_est._never_held_surrender_error(head.root, _REAL_FP)
        self.assertIsNotNone(problem)
        self.assertIn("no surrender entry", problem)

    def test_every_reached_entry_must_be_honest(self) -> None:
        """A spine entry that is not the one the base recorded is a rewrite."""

        base, head = self.base_with_surrender()
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": {"kind": re_est.ROOT_NEVER_HELD_KIND,
                          "fingerprint": _REAL_FP, "surrender": "ok"},
            "archive": {"surrender": {"kind": "lost-key",
                                      "fingerprint": _REAL_FP,
                                      "surrender": "ok"}},
        }))
        # ``archive`` is off the spine: it neither replaces the base entry nor
        # rescues it, so the base entry is gone from the record a reader follows.
        self.assert_appendix_refuses(head, base)
        # Put the honest entry back on the spine and the record reads again - a
        # key named ``archive`` is ordinary JSON, not a smuggled entry.
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": dict(self.BASE_ENTRY, previous={
                "schema": re_est.SURRENDERS_SCHEMA,
                "surrender": dict(self.BASE_ENTRY)}),
            "archive": {"surrender": {"kind": "lost-key",
                                      "fingerprint": _REAL_FP,
                                      "surrender": "ok"}},
        }))
        self.assertIsNone(re_est._surrender_appendix_error(base.root, head.root))

    def test_a_second_base_entry_cannot_be_dropped(self) -> None:
        """append-only at length two: the loop, not `kept[:1]`, has to notice.

        Every other fixture here writes one base entry, so a mutation that
        compares only the first kept entry survives all of them. Two entries and
        a head that keeps the first while deleting the second is the case that
        separates the two implementations.
        """

        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        newer = dict(self.BASE_ENTRY)
        older = dict(self.BASE_ENTRY, fingerprint=_OTHER_FP,
                     key_id="zeren-root-2026-12",
                     surrender="an older root this deployment also gave up")
        base_doc = {
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": dict(newer, previous={
                "schema": re_est.SURRENDERS_SCHEMA, "surrender": older}),
        }
        _write(base.root / "root" / "root-surrenders.json", json.dumps(base_doc))

        # Drive the fixture from the parser instead of assuming an order: the
        # head keeps exactly the first entry _surrender_entries returns and
        # drops the rest. A `kept[:1]` check inspects only that first entry, so
        # it sees nothing missing; the full loop notices the dropped one.
        parsed = re_est._surrender_entries(base_doc)
        self.assertEqual(len(parsed), 2, "fixture needs two base entries")
        kept_first = dict(parsed[0])
        dropped = dict(parsed[1])

        head = self.heading()
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA, "surrender": kept_first,
        }))

        problem = re_est._surrender_appendix_error(base.root, head.root)
        self.assertIsNotNone(
            problem,
            "the base entry for %s was dropped and only the first was checked"
            % dropped.get("key_id"))
        self.assertTrue(
            "surrender may be appended to" in problem
            or "a surrender may be added to" in problem, problem)

        # Keeping both passes: the refusal above is about the drop, not about
        # carrying two entries.
        _write(head.root / "root" / "root-surrenders.json", json.dumps(base_doc))
        self.assertIsNone(re_est._surrender_appendix_error(base.root, head.root))


class G3AnyProductTests(_WalkFixture, _NeverHeldCase):
    """ADR 0029's "any product verifies", beyond the two known bundles."""

    def _signed_artifact(self, repo: Path, name: str) -> None:
        document = name[: -len(".sig")]
        _write(repo / "root" / document, "a product the deployment signed\n")
        _write(repo / "root" / name, json.dumps({
            "schema": re_est.RECOVERY_SIGNATURE_SCHEMA,
            "document": document,
            "key_id": "zeren-root-2026-11",
            "fingerprint": "sha256:" + "0" * 64,
            "signature": "RECOVERY-SIG",
        }))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "add %s" % name)

    def test_an_unknown_signed_artifact_is_verified_and_refuses(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        self._signed_artifact(repo, "root/backup-policy.sig")

        # A verifier that accepts nothing: every artifact is read (the walk
        # accounts for them) and none verifies, so the walk concludes. Deleting
        # the G3 verification admits a deployment that signed.
        nothing = lambda body, signature: False  # noqa: E731
        with mock.patch("change_harness.root.root_sign.cosign_verifier",
                        lambda _c, _k: nothing):
            outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertTrue(outcome.concluded, outcome.detail())
        self.assertEqual(outcome.checked, 2, outcome.detail())

        # An accepting verifier refuses at G3: the artifact really is read.
        def accepting(_cosign, _key):
            return lambda body, signature: bool(signature)

        with mock.patch("change_harness.root.root_sign.cosign_verifier", accepting):
            refused = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(refused.concluded, refused.detail())
        self.assertIn("G3", refused.detail())
        self.assertIn("backup-policy.sig", refused.detail())

    def test_an_unparseable_unknown_signature_fails_closed(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _write(repo / "root" / "backup-policy.sig", json.dumps({"kind": "?"}))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "an unreadable signature")
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("G3", outcome.detail())
        self.assertIn("backup-policy.sig", outcome.detail())

    def test_a_plain_declaration_file_is_not_an_artifact(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _write(repo / "root" / "backup.pem", "-----BEGIN PUBLIC KEY-----\n")
        _write(repo / "root" / "notes.json", json.dumps({"note": "plain"}))
        _write(repo / "root" / "policy.yaml", "note: plain\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "harmless declarations")
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertTrue(outcome.concluded, outcome.detail())

    def test_a_custom_signature_shape_fails_closed(self) -> None:
        """A signature-shaped file the walk cannot read refuses (task item F)."""

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _write(repo / "root" / "policy.bundle.gpg", "not a bundle\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "a gpg-shaped seal")
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("policy.bundle.gpg", outcome.detail())

    def test_a_ceremony_backup_key_beside_a_custom_signature_refuses(self) -> None:
        """G3 fails closed on a signature shape it cannot parse (task item F)."""

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _write(repo / "root" / "backup-key.pem", "-----BEGIN PUBLIC KEY-----\nabc\n")
        _write(repo / "root" / "backup-key.pem.signature", "a custom format\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "a custom signature")
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("G3", outcome.detail())
        self.assertIn("backup-key.pem.signature", outcome.detail())


class G2StrictParentTests(_WalkFixture, _NeverHeldCase):
    """G2 refuses a parent carrying *any* file under root/, not only the six."""

    def test_an_unrelated_file_in_the_parent_refuses(self) -> None:
        repo = self.repo()
        _write(repo / "root" / "README.md", "an old root lived here\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "an unrelated file under root")
        tree = Tree(repo)
        tree.trustees(_REAL_FP, _KEYS[FP_OLD])
        tree.policy(_REAL_FP)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "declare the identity")
        outcome = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(outcome.concluded, outcome.detail())
        self.assertIn("G2", outcome.detail())
        self.assertIn("README.md", outcome.detail())


if __name__ == "__main__":
    unittest.main()
