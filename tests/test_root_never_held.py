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

The history-walk tests run against real git repositories rather than stubs,
because G1-G3 *are* statements about history and a stub would test the stub.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from change_harness import root_establishment as re_est  # noqa: E402
from change_harness import verify as verify_mod  # noqa: E402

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


class _NeverHeldCase(unittest.TestCase):
    """Shared fixtures: a base that pins a copied root and a head that retires it."""

    def verify_through_walk(self, repo: Path, head: Tree, *, patch_verifier=None):
        """The production path: walk the base checkout, then classify against it.

        Every G1-G3 mutation that survives when only the classifier is exercised
        has to die here, because this is the only place the walk itself runs.
        """

        evidence = None
        if patch_verifier is None:
            evidence = verify_mod._never_held_evidence_for(
                repo, head.root, ["root/root-surrenders.json"])
            return self._classify_walked(repo, head, evidence)
        with mock.patch("change_harness.root_sign.cosign_verifier", patch_verifier):
            evidence = verify_mod._never_held_evidence_for(
                repo, head.root, ["root/root-surrenders.json"])
        return self._classify_walked(repo, head, evidence), evidence

    def _classify_walked(self, repo: Path, head: Tree, evidence):
        return self.verdict(
            Tree(repo), head,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json", "root/root-surrenders.json"],
            evidence=evidence, ledger=re_est.RootEvidence(verdict="unknowable"))

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def tree(self, name: str) -> Tree:
        return Tree(self.tmp / name)

    def copies(self) -> tuple[Tree, Tree, list[str]]:
        """base pins FP_OLD (never held), head installs OTHER (held by the owner)."""

        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        head = _sealed_tree(self.tree("head"), _OTHER_FP, _OTHER_PEM)
        head.recovery(_REAL_FP, _OTHER_FP, kind=re_est.ROOT_NEVER_HELD_KIND)
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP), indent=2))
        changed = [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json", "root/root-surrenders.json",
        ]
        return base, head, changed

    def evidence(self, base: Tree, **overrides: object):
        introduced = tuple(
            "root/" + name for name in (
                "trustees.yaml", "trustees.public.pem",
                "lightweight-policy.json", "lightweight-policy.bundle"))
        fields = {
            "pinned_key_fingerprint": _REAL_FP,
            "introduction_commit": "0" * 40,
            "introduced_whole": True,
            "introduction_paths": introduced,
            "verified_under_pinned_key": (),
            "walked": True,
            "detail": "test walk",
        }
        fields.update(overrides)
        return re_est.RootNeverHeldEvidence(**fields)

    def incoming_seal_verifier(self, head: Tree):
        policy_bytes = (head.root / "root" / "lightweight-policy.json").read_bytes()
        return lambda path: token_verifier(policy_bytes)

    def verdict(self, base, head, changed, *, evidence=None, owner="the-owner",
                authority=lambda who: True, ledger=None, seal=None):
        return re_est.classify_for_actor(
            base.root, head.root, changed, owner, authority,
            outgoing_key=None,
            outgoing_verifier_for=seal if seal is not None else self.incoming_seal_verifier(head),
            root_evidence=ledger if ledger is not None else re_est.RootEvidence(
                verdict="unknowable", detail="every event predates root_key_id"),
            never_held_evidence=evidence if evidence is not None else self.evidence(base))


class ClassificationTests(_NeverHeldCase):
    def test_a_copied_root_is_admitted_as_root_never_held(self) -> None:
        base, head, changed = self.copies()
        verdict = self.verdict(base, head, changed)
        self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD, verdict.reason)
        self.assertTrue(verdict.admitted, verdict.reason)
        self.assertTrue(verdict.never_held_admission)
        self.assertTrue(verdict.owner_verified)

    def test_classify_alone_never_admits(self) -> None:
        """classify has no actor and no authority; it can only name the case."""

        base, head, changed = self.copies()
        verdict = re_est.classify(
            base.root, head.root, changed,
            outgoing_verifier_for=self.incoming_seal_verifier(head),
            root_evidence=re_est.RootEvidence(verdict="unknowable"),
            never_held_evidence=self.evidence(base))
        self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD, verdict.reason)
        self.assertFalse(verdict.admitted)
        self.assertNotIn(verdict.kind, re_est.ADMITTED)

    def test_the_owner_gate_is_the_only_thing_owner_authority_supplies(self) -> None:
        base, head, changed = self.copies()
        verdict = self.verdict(base, head, changed, authority=lambda who: False)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.OWNER_NOT_ESTABLISHED)

    def test_an_unanswerable_authority_refuses(self) -> None:
        base, head, changed = self.copies()
        verdict = self.verdict(base, head, changed, authority=lambda who: None)
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_a_missing_owner_is_refused(self) -> None:
        base, head, changed = self.copies()
        verdict = self.verdict(base, head, changed, owner=None)
        self.assertFalse(verdict.admitted, verdict.reason)

    # -- G1 ---------------------------------------------------------------

    def test_a_history_with_no_single_introduction_refuses(self) -> None:
        base, head, changed = self.copies()
        verdict = self.verdict(
            base, head, changed, evidence=self.evidence(base, introduction_commit=None))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G1", verdict.reason)

    def test_an_incomplete_walk_refuses(self) -> None:
        """A walk that stopped early found nothing for the trivial reason."""

        base, head, changed = self.copies()
        verdict = self.verdict(
            base, head, changed,
            evidence=self.evidence(base, walked=False, detail="git was not available"))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("did not complete", verdict.reason)

    def test_absent_evidence_refuses(self) -> None:
        base, head, changed = self.copies()
        verdict = self.verdict(
            base, head, changed, evidence=re_est.RootNeverHeldEvidence.absent())
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_evidence_about_another_key_refuses(self) -> None:
        """A summary about a different key answers G3 for the wrong key."""

        base, head, changed = self.copies()
        verdict = self.verdict(
            base, head, changed,
            evidence=self.evidence(base, pinned_key_fingerprint=_OTHER_FP))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G3 must be answered", verdict.reason)

    # -- G2 ---------------------------------------------------------------

    def test_a_ceremony_shape_refuses(self) -> None:
        """ADR 0029 open question 1, as a test: policy first, bundle after."""

        base, head, changed = self.copies()
        verdict = self.verdict(
            base, head, changed, evidence=self.evidence(base, introduced_whole=False))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G2", verdict.reason)

    def test_a_file_the_base_carries_was_not_introduced_refuses(self) -> None:
        """The cross-check: G2's own summary must cover what the base has."""

        base, head, changed = self.copies()
        partial = ("root/trustees.yaml", "root/trustees.public.pem")
        verdict = self.verdict(
            base, head, changed,
            evidence=self.evidence(base, introduction_paths=partial))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("did not add", verdict.reason)

    # -- G3 ---------------------------------------------------------------

    def test_a_signature_under_the_pinned_key_refuses(self) -> None:
        """The criterion that cannot be satisfied by editing files."""

        base, head, changed = self.copies()
        verdict = self.verdict(
            base, head, changed,
            evidence=self.evidence(base, verified_under_pinned_key=("root/lightweight-policy.bundle",)))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G3", verdict.reason)

    # -- G4 ---------------------------------------------------------------

    def test_an_authorized_ledger_refuses(self) -> None:
        base, head, changed = self.copies()
        verdict = self.verdict(
            base, head, changed,
            ledger=re_est.RootEvidence(verdict="authorized", detail="consumed at seq 7"))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G4", verdict.reason)

    def test_uncertain_and_absent_ledgers_do_not_refuse(self) -> None:
        """G4 only refuses; it is not a proof condition ADR 0028 already closed."""

        for ledger in (re_est.RootEvidence(verdict="unknowable"),
                       re_est.RootEvidence(verdict="not-involved"),
                       re_est.RootEvidence.absent()):
            base, head, changed = self.copies()
            verdict = self.verdict(base, head, changed, ledger=ledger)
            self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD,
                             "%r: %s" % (ledger.verdict, verdict.reason))

    # -- the incoming seal -------------------------------------------------

    def test_the_incoming_seal_must_verify(self) -> None:
        """Installing a root nobody proved they hold is how Zeren got here."""

        base, head, changed = self.copies()
        wrong = lambda path: token_verifier(b"somebody else's policy")  # noqa: E731
        verdict = self.verdict(base, head, changed, seal=wrong)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING)

    def test_no_verifier_at_all_refuses(self) -> None:
        """No verifier object at all: the explicit refusal, not a fallback."""

        base, head, changed = self.copies()
        verdict = re_est.classify_for_actor(
            base.root, head.root, changed, "the-owner", lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="unknowable"),
            never_held_evidence=self.evidence(base))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("no verifier", verdict.reason)

    def test_a_verifier_that_accepts_nothing_refuses_at_the_seal(self) -> None:
        """A verifier bound to nothing is a refusal one layer deeper.

        This exercises the real verification rather than the presence check:
        ``_consistency_error`` runs the verifier over the incoming policy and
        is the thing that has to say no when the incoming key did not sign it.
        """

        base, head, changed = self.copies()
        verdict = self.verdict(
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
        verdict = self.verdict(base, head, changed)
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
        verdict = self.verdict(base, head, changed + ["root/recovery.sig"])
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING)
        self.assertIn("never held", verdict.reason)

    def test_the_stray_signature_check_narrows_on_the_head_declaration_only(self) -> None:
        """The exemption must not be reopened by the base's own declaration."""

        base, head, changed = self.copies()
        # Base declares a genuine lost-key retirement; head declares a
        # root-never-held one. Only the head's declaration may narrow the
        # exemption, so the base's is what must not be consulted.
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
        verdict = self.verdict(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING)

    def test_an_unknown_kind_is_still_refused(self) -> None:
        base, head, changed = self.copies()
        head.recovery(_REAL_FP, _OTHER_FP, kind="trust-me")
        verdict = self.verdict(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)

    # -- the surrender -----------------------------------------------------

    def test_the_surrender_record_is_required(self) -> None:
        base, head, changed = self.copies()
        (head.root / "root" / "root-surrenders.json").unlink()
        verdict = self.verdict(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("surrender", verdict.reason)

    def test_the_surrender_must_be_readable_before_the_walk_is(self) -> None:
        """A record nobody can read back is not a surrender; say so early."""

        base, head, changed = self.copies()
        _write(head.root / "root" / "root-surrenders.json", json.dumps({
            "schema": re_est.SURRENDERS_SCHEMA,
            "surrender": [{"kind": re_est.ROOT_NEVER_HELD_KIND}],
        }))
        verdict = self.verdict(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("no surrender entry", verdict.reason)

    def test_the_surrender_must_name_the_base_anchor(self) -> None:
        base, head, changed = self.copies()
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_OTHER_FP)))
        verdict = self.verdict(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("but the base tree pins", verdict.reason)

    def test_a_surrender_with_no_effect_text_is_refused(self) -> None:
        base, head, changed = self.copies()
        document = _surrender_document(_REAL_FP)
        document["surrender"]["surrender"] = ""
        _write(head.root / "root" / "root-surrenders.json", json.dumps(document))
        verdict = self.verdict(base, head, changed)
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_it_cannot_run_twice(self) -> None:
        """The base already carries a surrender: no second admission."""

        base, head, changed = self.copies()
        _write(base.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP)))
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP)))
        verdict = self.verdict(base, head, changed)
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
            root_evidence=re_est.RootEvidence.absent(),
            never_held_evidence=self.evidence(base))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING)
        self.assertIn("loses the entry", verdict.reason)

    def test_deleting_the_surrender_file_is_tampering(self) -> None:
        base, head, changed = self.copies()
        _write(base.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_REAL_FP)))
        same = _sealed_tree(self.tree("same"), _REAL_FP, _KEYS[FP_OLD])
        verdict = re_est.classify(
            base.root, same.root, changed,
            root_evidence=re_est.RootEvidence.absent(),
            never_held_evidence=self.evidence(base))
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("removed", verdict.reason)

    def test_a_surrendered_deployment_cannot_use_the_keyless_path(self) -> None:
        """ADR 0029 Q5 mechanism 3: otherwise the surrender is a note, not a price.

        The base carries an entry naming the anchor it pins, and the change is a
        valid keyless retirement with ``not-involved`` evidence - every condition
        the keyless path needs except the surrender. Only that closes it.
        """

        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        record = json.dumps(_surrender_document(_REAL_FP))
        _write(base.root / "root" / "root-surrenders.json", record)
        head = _sealed_tree(self.tree("head"), _OTHER_FP, _OTHER_PEM)
        head.recovery(_REAL_FP, _OTHER_FP)
        _write(head.root / "root" / "root-surrenders.json", record)
        verdict = re_est.classify_for_actor(
            base.root, head.root,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json", "root/root-surrenders.json"],
            "the-owner", lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="not-involved"),
        )
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("surrendered the keyless path", verdict.reason)

    def test_an_ordinary_keyless_retirement_still_works(self) -> None:
        """Without a surrender entry naming the base anchor, the path stays open.

        This is the case the surrender check must not close: same trees, same
        evidence, only the record differs.
        """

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

        # An entry for a root nobody here retired is not this deployment's
        # surrender; the keyless path stays open. (An entry naming the base
        # anchor is the case immediately above.)
        base = _sealed_tree(self.tree("base"), _REAL_FP, _KEYS[FP_OLD])
        head = _sealed_tree(self.tree("head"), _OTHER_FP, _OTHER_PEM)
        head.recovery(_REAL_FP, _OTHER_FP)
        # The record must be carried forward unchanged, or the removal guard
        # fires first - which is its own, separate test.
        _write(head.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_OTHER_FP, key_id="another-root")))
        _write(base.root / "root" / "root-surrenders.json",
               json.dumps(_surrender_document(_OTHER_FP, key_id="another-root")))
        verdict = re_est.classify_for_actor(
            base.root, head.root,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json", "root/root-surrenders.json"],
            "the-owner", lambda who: True,
            root_evidence=re_est.RootEvidence(verdict="not-involved"),
        )
        self.assertEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY, verdict.reason)
        self.assertTrue(verdict.admitted)


class HistoryWalkTests(_NeverHeldCase):
    """G1-G3 against real git, through `verify._never_held_evidence_for`."""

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
        return verify_mod._never_held_evidence_for(
            repo, head.root, ["root/root-surrenders.json"])

    def test_a_fixture_whose_key_was_never_held_clears_g1_to_g3(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        verdict = self.verify_through_walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertEqual(verdict.kind, re_est.ROOT_NEVER_HELD, verdict.reason)
        self.assertTrue(verdict.admitted, verdict.reason)

    def test_a_second_introduction_of_one_file_makes_the_walk_abstain(self) -> None:
        """G1: one introduction commit per anchor file, not merely per identity.

        The overwrite commit below adds no file, so it never appears in the
        set-level history; only the per-file walk sees it.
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
        evidence = verify_mod._never_held_evidence_for(
            repo, self.head_with(_OTHER_FP, _OTHER_PEM).root,
            ["root/root-surrenders.json"])
        self.assertFalse(evidence.walked, evidence.detail)
        self.assertIn("G1", evidence.detail)

    def test_a_policy_added_later_than_the_pinned_identity_fails_g2(self) -> None:
        """G2: every file the base carries arrived in the introduction commit.

        The bundle is introduced before the policy here, so each file has its
        own introduction and G2's "arrived whole" claim is simply false.
        """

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
        evidence = verify_mod._never_held_evidence_for(
            repo, self.head_with(_OTHER_FP, _OTHER_PEM).root,
            ["root/root-surrenders.json"])
        self.assertFalse(evidence.walked or evidence.introduced_whole, evidence.detail)

    def test_an_unreadable_sealer_refuses_even_with_no_bundle_left(self) -> None:
        """The walk's own guard, independent of what classify later says."""

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _write(repo / "root" / "lightweight-policy.bundle", json.dumps({"kind": "?"}))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "unreadable sealer")
        evidence = verify_mod._never_held_evidence_for(
            repo, self.head_with(_OTHER_FP, _OTHER_PEM).root,
            ["root/root-surrenders.json"])
        self.assertFalse(evidence.walked, evidence.detail)
        self.assertIn("no parseable signature", evidence.detail)

    def test_the_walk_summary_is_what_the_classifier_sees(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        head = self.head_with(_OTHER_FP, _OTHER_PEM)
        verdict = self.verify_through_walk(repo, head)
        extra = verdict.extra or {}
        self.assertTrue(extra.get("introduction_commit"))

    def test_a_ceremony_history_is_refused_end_to_end(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD], split=True)
        verdict = self.verify_through_walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(verdict.admitted, verdict.reason)

    def test_an_identity_added_where_a_root_existed_is_refused_end_to_end(self) -> None:
        """G2's parent-has-no-root half, exercised through the walk.

        Two commits: the trustees and the pem first, then the policy and its
        bundle. Both identity files therefore share one introduction commit,
        so G1 holds; what refuses is the next commit, whose parent already
        carried a root. Deleting the parent check leaves this admitted.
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
        verdict = self.verify_through_walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G2", verdict.reason)
        self.assertNotIn("G1", verdict.reason)

    def test_a_ceremony_history_fails_g2(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD], split=True)
        verdict = self.verify_through_walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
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
        verdict = self.verify_through_walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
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
        verdict = self.verify_through_walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G1", verdict.reason)

    def test_a_signature_under_the_pinned_key_fails_g3(self) -> None:
        """The most important mutation: delete G3's verification and this is green."""

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])

        # Record one commit after the introduction whose policy bundle verifies
        # under the pinned key: a deployment that used the key once.
        policy = repo / "root" / "lightweight-policy.json"
        payload = policy.read_bytes()

        def real_verifier(_cosign, _key):
            return lambda body, signature: bool(signature) and body == payload

        with mock.patch("change_harness.root_sign.cosign_verifier", real_verifier):
            evidence = self.walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertTrue(evidence.walked, evidence.detail)
        self.assertTrue(evidence.verified_under_pinned_key, evidence.detail)

        base = Tree(repo)
        verdict = re_est.classify_for_actor(
            repo, self.head_with(_OTHER_FP, _OTHER_PEM).root,
            ["root/trustees.yaml", "root/trustees.public.pem",
             "root/lightweight-policy.json", "root/lightweight-policy.bundle",
             "root/recovery.json", "root/root-surrenders.json"],
            "the-owner", lambda who: True,
            outgoing_verifier_for=token_verifier(payload),
            root_evidence=re_est.RootEvidence(verdict="unknowable"),
            never_held_evidence=evidence)
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("G3", verdict.reason)

    def test_a_plain_change_never_pays_for_a_walk(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        head = _sealed_tree(self.tree("plain"), _OTHER_FP, _OTHER_PEM)
        head.recovery(_REAL_FP, _OTHER_FP)
        self.assertIsNone(
            verify_mod._never_held_evidence_for(repo, head.root, ["root/recovery.json"]))

    def test_an_unreadable_sealer_makes_the_walk_abstain(self) -> None:
        """G3 cannot report "nothing verified" from a bundle it could not read."""

        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        _write(repo / "root" / "lightweight-policy.bundle", json.dumps({"kind": "?"}))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "unreadable sealer")
        verdict = self.verify_through_walk(repo, self.head_with(_OTHER_FP, _OTHER_PEM))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertIn("did not complete", verdict.reason)

    def test_a_staged_recovery_signature_makes_the_walk_refuse(self) -> None:
        repo = self.repo()
        self.copy_in(repo, _REAL_FP, _KEYS[FP_OLD])
        head = self.head_with(_OTHER_FP, _OTHER_PEM)
        head.recovery(_REAL_FP, _OTHER_FP, kind=re_est.ROOT_NEVER_HELD_KIND)
        _write(head.root / "root" / "recovery.sig", json.dumps({
            "schema": re_est.RECOVERY_SIGNATURE_SCHEMA,
            "document": "recovery.json",
            "key_id": "staged", "fingerprint": "sha256:" + "0" * 64,
            "signature": "STAGED-SIG",
        }))
        verdict = self._classify_walked(
            repo, head, verify_mod._never_held_evidence_for(
                repo, head.root, ["root/root-surrenders.json"]))
        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_an_empty_record_is_not_evidence_of_non_use(self) -> None:
        evidence = re_est.RootNeverHeldEvidence.absent()
        self.assertFalse(evidence.proves_never_held)
        self.assertFalse(evidence.walked)
        # A walk that found nothing *is* evidence, but only with the facts.
        self.assertTrue(re_est.RootNeverHeldEvidence(
            walked=True, introduction_commit="a" * 40,
            introduced_whole=True).proves_never_held)


if __name__ == "__main__":
    unittest.main()
