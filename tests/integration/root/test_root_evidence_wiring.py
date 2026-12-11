"""End-to-end (#599): does verify.py wire the ledger into the classifier?

The defect this file pins: ``_establishment_verdict`` called
``classify_for_actor`` without ``root_evidence``, which defaulted to None, which
the classifier read as "not proven unused", which made every keyless retirement
tampering in production even when the ledger said the key was never used.

The cases exercise verify.py's real entry - ``_establishment_verdict`` -
rather than the classifier directly, because that is where the argument was
dropped. A test that called ``classify_for_actor`` with evidence would have
passed while production failed; that is precisely how this shipped.

    not-involved  the ledger proves non-use      -> admitted
    unknowable    the ledger cannot answer        -> refused, tampering
    authorized    the ledger names this key       -> refused, tampering
    absent        no evidence at all              -> refused, tampering

A fifth case asserts the absent one is refused on the *chain* below the
classifier - a change whose error string names "none supplied" - so a future
default of None cannot make "nobody looked" admit anything.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

from change_harness.verification import ledger as ledger_module  # noqa: E402
from change_harness.root import root_establishment as re_est  # noqa: E402
from change_harness.verification import verify  # noqa: E402

from helpers import (  # noqa: E402
    FP_OLD,
    Tree,
    _KEYS,
    _OTHER_FP,
    _OTHER_PEM,
    _REAL_FP,
    recovery_envelope,
    token_verifier,
)
from change_harness.root.root_establishment import (  # noqa: E402
    _policy_digest,
    _recovery_signing_body,
)

CHANGED = [
    "root/trustees.yaml",
    "root/trustees.public.pem",
    "root/lightweight-policy.json",
    "root/lightweight-policy.bundle",
    "root/recovery.json",
]


def _ledger_text(*events: dict) -> str:
    """An events.jsonl whose chain and event linkage verify.

    Built to the ledger's own rules rather than to a convenient shape: each
    line carries the event schema and a ``prev`` that hashes the exact text
    before it, and each event is a real ``CONSUMED`` with a permit id. The
    point of the fixtures below is the evidence *answer*, so the fixture must
    not itself fail closed - a broken chain would refuse for the wrong reason
    and the test would pass without the wiring ever being read.
    """

    lines: list[str] = []
    running = ""
    for seq, event in enumerate(events, start=1):
        body = {
            "schema": "change-harness/ledger-event/v0.1",
            "type": "CONSUMED",
            "permit_id": "permit-%d" % seq,
        }
        body.update(event)
        body["seq"] = seq
        body["prev"] = "sha256:" + hashlib.sha256(running.encode("utf-8")).hexdigest()
        line = json.dumps(body, sort_keys=True)
        lines.append(line)
        running = running + line + "\n"
    return "".join(line + "\n" for line in lines)


class WiringEvidenceTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def tree(self, name: str) -> Tree:
        return Tree(self.tmp / name)

    def _keyless_trees(self) -> tuple[Tree, Tree]:
        """A lost-key retirement: different key, no recovery signature.

        The base still names its key id (``adopter-root-2026-12``, set by
        ``Tree.trustees``) so the ledger can actually be asked about it;
        without that verify declines to ask rather than asking about "".
        """

        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        declaration = {
            "schema": re_est.RECOVERY_SCHEMA,
            "kind": "lost-key",
            "outgoing": {"key_id": "old", "fingerprint": _REAL_FP,
                         "last_seen_ref": "abc123"},
            "incoming": {"key_id": "new", "fingerprint": _OTHER_FP},
            "reason": "the private half was never generated",
            "operator": "owner",
            "declared_at": "2026-12-04T03:00:00Z",
            "policy_digest": _policy_digest(base.root / "root" / "lightweight-policy.json"),
        }
        body = _recovery_signing_body(declaration)
        declaration["signature_digest"] = hashlib.sha256(body).hexdigest()
        (head.root / "root" / "recovery.json").write_text(
            json.dumps(declaration, indent=2), encoding="utf-8")
        # A missing recovery.sig is what makes it keyless; the policy bundle
        # stays (the incoming key's seal) so the shape checks still run.
        return base, head

    def _verdict(self, ledger_text: str | None = None):
        base, head = self._keyless_trees()
        # The same two steps verify_documents performs: read the ledger into
        # evidence from the trusted base tree, then hand it to the classifier
        # entry through the real call site.
        evidence = verify._root_evidence_for(base.root, ledger_text, None)
        return verify._establishment_verdict(
            base_tree=base.root,
            head_tree=head.root,
            owner="the-owner",
            changed=CHANGED,
            authority=lambda who: True,
            outgoing_verifier_for=lambda _path: token_verifier(b""),
            root_evidence=evidence,
        )

    # -- the four cases the ticket names ----------------------------------

    def test_a_ledger_proving_non_use_admits_the_retirement(self) -> None:
        text = _ledger_text(
            {"kind": "consume", "root_key_id": "some-other-key"},
            {"kind": "consume", "root_key_id": None},
        )
        # Precondition: the ledger really does answer not-involved.
        verdict, _ = ledger_module.root_authorization(
            ledger_module.parse_events(text), "adopter-root-2026-12")
        self.assertEqual(verdict, ledger_module.ROOT_NOT_INVOLVED)

        result = self._verdict(text)

        self.assertEqual(result.kind, re_est.RETIREMENT_WITHOUT_KEY, result.reason)
        self.assertTrue(result.admitted, result.reason)

    def test_an_admitted_retirement_carries_the_key_the_gate_reads(self) -> None:
        """The writer and the reader name ``evidence_proves_unused`` separately.

        ``classify`` decides the keyless branch with
        ``(verdict.extra or {}).get("evidence_proves_unused")`` and the keyless
        branch writes ``"evidence_proves_unused": unused``. Those are two
        literals, and a typo in the writer is invisible: ``.get`` returns
        ``None`` for a missing key, which is falsy, so the gate keeps refusing
        with no error and no warning. "Key name wrong" and "value False" are
        indistinguishable at the gate - it looks like it protects, while it is
        welded shut.

        So assert the key is *present* and is *True* on the admitted path, not
        that ``.get(key)`` merely defaults to truthy. Renaming the key in the
        writer makes this test red; nothing else does.
        """

        # Call the tree-level classifier directly so the *key* assertion is what
        # can fail, not an earlier admission check. Through classify_for_actor a
        # renamed key makes the gate refuse, so admission fails first and the
        # key check is never reached - red for the wrong reason, which is worth
        # nothing. Here a renamed key is harmless to the return value and only
        # this assertion notices it.
        base, head = self._keyless_trees()
        verdict = re_est.classify(
            base.root, head.root, CHANGED,
            root_evidence=re_est.RootEvidence(
                verdict="not-involved", detail="no event names this key"))
        self.assertEqual(verdict.kind, re_est.RETIREMENT_WITHOUT_KEY, verdict.reason)

        extra = verdict.extra
        self.assertIsInstance(extra, dict, "a keyless retirement must carry extra")
        self.assertIn(
            "evidence_proves_unused", extra,
            "the gate reads this exact key; a writer that spells it differently "
            "leaves the gate welded shut, so key-name-wrong is indistinguishable "
            "from value-False: %r" % (extra,))
        self.assertIs(
            extra["evidence_proves_unused"], True,
            "the gate must see a real True from real evidence, not a default")

    def test_an_unknowable_ledger_refuses(self) -> None:
        """No event carries root_key_id: the ledger cannot say, so nobody may."""

        # Every event predates root_key_id, so no event carries it.
        text = _ledger_text({})
        verdict, _ = ledger_module.root_authorization(
            ledger_module.parse_events(text), "adopter-root-2026-12")
        self.assertEqual(verdict, ledger_module.ROOT_UNKNOWABLE)

        result = self._verdict(text)

        self.assertEqual(result.kind, re_est.TAMPERING, result.reason)
        self.assertFalse(result.admitted, result.reason)

    def test_a_ledger_naming_the_key_refuses(self) -> None:
        text = _ledger_text(
            {"kind": "consume", "root_key_id": "adopter-root-2026-12"},
        )
        verdict, _ = ledger_module.root_authorization(
            ledger_module.parse_events(text), "adopter-root-2026-12")
        self.assertEqual(verdict, ledger_module.ROOT_AUTHORIZED)

        result = self._verdict(text)

        self.assertEqual(result.kind, re_est.TAMPERING, result.reason)
        self.assertFalse(result.admitted, result.reason)

    def test_absent_evidence_refuses(self) -> None:
        """No ledger supplied is a refusal, and its reason says so."""

        result = self._verdict(None)

        self.assertEqual(result.kind, re_est.TAMPERING, result.reason)
        self.assertFalse(result.admitted, result.reason)
        self.assertIn("not supplied", result.reason)

    # -- the absent distinction at the value layer ------------------------

    def test_absent_is_a_distinct_value_not_none(self) -> None:
        self.assertNotEqual(re_est.RootEvidence.absent().verdict, "not-involved")
        self.assertFalse(re_est.RootEvidence.absent().proves_unused)

    def test_an_unreadable_ledger_is_absent_not_not_involved(self) -> None:
        """A missing branch must not become "no events, so unused"."""

        evidence = verify._root_evidence_for(
            self._keyless_trees()[0].root, None,
            "the ledger branch could not be read (HTTP 404)")
        self.assertEqual(evidence.verdict, re_est.RootEvidence.ABSENT)
        self.assertFalse(evidence.proves_unused)
        self.assertIn("404", evidence.detail)

    def test_a_ledger_with_a_broken_chain_is_absent(self) -> None:
        """A torn page is not a record of nothing."""

        text = _ledger_text({"root_key_id": None}) + '{"kind":"x","prev":"sha256:bad"}\n'
        evidence = verify._root_evidence_for(self._keyless_trees()[0].root, text, None)
        self.assertEqual(evidence.verdict, re_est.RootEvidence.ABSENT)
        self.assertFalse(evidence.proves_unused)
        self.assertIn("chain", evidence.detail)

    def test_evidence_queries_the_key_the_base_tree_pins(self) -> None:
        """The key id comes from the base tree, never from the pull request."""

        base, _ = self._keyless_trees()
        self.assertEqual(verify._pinned_key_id(base.root), "adopter-root-2026-12")

    def test_the_verify_entry_refuses_to_be_called_without_evidence(self) -> None:
        """The required kwarg must hold at the verify.py layer too.

        ``classify_for_actor`` made ``root_evidence`` required, and a first fix
        at this layer re-opened the same hole by giving ``_establishment_verdict``
        a default of ``None`` - so "caller forgot" was silently downgraded to
        "absent" one frame up. Red for the original reason, just elsewhere.

        A missing keyword here must be a ``TypeError``, not a quiet refuse.
        """

        base, head = self._keyless_trees()
        with self.assertRaises(TypeError):
            verify._establishment_verdict(  # type: ignore[call-arg]
                base_tree=base.root,
                head_tree=head.root,
                owner="the-owner",
                changed=CHANGED,
                authority=lambda who: True,
            )

    def test_explicit_none_is_still_accepted_and_refuses(self) -> None:
        """``None`` stays expressible - it means "there is no evidence".

        Required is not the same as non-nullable: what was removed is the
        *default*, so forgetting is impossible while explicitly saying "nothing"
        is still possible - and still refuses.
        """

        base, head = self._keyless_trees()
        verdict = verify._establishment_verdict(
            base_tree=base.root,
            head_tree=head.root,
            owner="the-owner",
            changed=CHANGED,
            authority=lambda who: True,
            root_evidence=None,
            outgoing_verifier_for=lambda _path: token_verifier(b""),
        )
        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertFalse(verdict.admitted, verdict.reason)


class VerifyDocumentsWiringTest(unittest.TestCase):
    """The real production path: verify_documents -> _establishment_verdict.

    The tests above stop at the classifier entry, which is where the argument
    was originally dropped - but the drop that shipped was one frame *above*
    it: verify_documents called _establishment_verdict without any evidence.
    A mutation that removes the wiring from verify_documents survived the
    entry-level tests, so these go through verify_documents itself and assert
    on the error list a C0 change actually produces.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _trees(self) -> tuple[Tree, Tree]:
        case = WiringEvidenceTest("test_absent_evidence_refuses")
        case._tmp = self._tmp  # type: ignore[attr-defined]
        case.tmp = self.tmp  # type: ignore[attr-defined]
        return case._keyless_trees()

    def _permit(self) -> dict:
        return {
            "risk_class": "C0",
            "phase": "consumption",
            "evidence_bundle_digest": "sha256:" + "0" * 64,
        }

    def _errors(self, ledger_text: str | None) -> list[str]:
        base, head = self._trees()
        return verify.verify_documents(
            {"schema": "change-harness/evidence-bundle/v0.1"},
            self._permit(),
            root_approval_paths=CHANGED,
            base_tree=base.root,
            head_tree=head.root,
            establishment_owner="the-owner",
            establishment_authority=lambda who: True,
            root_cosign_verifier=lambda _p: token_verifier(b""),
            root_ledger_text=ledger_text,
        )

    def test_verify_documents_admits_on_a_ledger_proving_non_use(self) -> None:
        text = _ledger_text(
            {"root_key_id": "some-other-key"},
            {"root_key_id": None},
        )

        errors = self._errors(text)

        self.assertNotIn(verify.C0_APPROVAL_ERROR, errors)
        self.assertFalse(
            any("tampering" in e.lower() or "never authorized" in e for e in errors),
            "a ledger that proves non-use must admit: %r" % (errors,))

    def test_verify_documents_refuses_without_a_ledger(self) -> None:
        """The bug this ticket fixes: no ledger used to be judged tampering.

        It still refuses - absence never admits - but the refusal must be the
        one that says "no evidence was supplied", not a default of None that
        blamed the change. Both refuse; the difference is that the wiring now
        consults the ledger at all, which is what M1's deletion breaks.
        """

        errors = self._errors(None)

        self.assertIn(verify.C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("not supplied" in e for e in errors),
            "refusal must name the missing evidence: %r" % (errors,))

    def test_verify_documents_refuses_an_authorized_key(self) -> None:
        text = _ledger_text({"root_key_id": "adopter-root-2026-12"})

        errors = self._errors(text)

        self.assertIn(verify.C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("never authorized" in e for e in errors),
            "a used key must be refused by the classifier: %r" % (errors,))


if __name__ == "__main__":
    unittest.main()
