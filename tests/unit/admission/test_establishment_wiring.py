"""Does the wiring admit establishments and refuse everything else?

Existing suites passing would only say the wiring broke nothing. These cases ask
the question the wiring exists to answer:

    a C0 establishment with an owner and both trees    -> admitted
    the same change with no owner                      -> refused, ordinary C0
    the same change with no head tree                   -> refused, ordinary C0
    a C0 change that is NOT an establishment           -> refused, ordinary C0

The last one is the property that keeps this from being a backdoor: every C0
change that fails today must still fail.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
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

from change_harness.root import root_establishment as re_est  # noqa: E402
from change_harness.verification import verify  # noqa: E402

_PEM = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEbC9X43Cy8c8Zuw0t+gB2x3JU0uu2\n"
    "Nsk6bo3/O/nbPNZP93lDnpSoNZk/xWAPVVMyWJsGivKqSHdfWg17Sp96dQ==\n"
    "-----END PUBLIC KEY-----\n"
)


def fingerprint_of(pem: str) -> str:
    body = "".join(line for line in pem.splitlines() if not line.startswith("-----"))
    der = base64.b64decode(body)
    return ":".join("%02x" % b for b in hashlib.sha256(der).digest())


class WiringTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _dir(self, name: str) -> Path:
        path = self.tmp / name / "root"
        path.mkdir(parents=True)
        return self.tmp / name

    def _genesis_head(self) -> Path:
        """A head tree whose root is internally consistent."""

        fingerprint = fingerprint_of(_PEM)
        head = self._dir("head")
        (head / "root" / "trustees.public.pem").write_text(_PEM, encoding="utf-8")
        (head / "root" / "trustees.yaml").write_text(
            "trustees:\n  - id: r\n    key_id: k\n"
            '    fingerprint: "%s"\n' % fingerprint, encoding="utf-8")
        (head / "root" / "lightweight-policy.json").write_text(
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1",
                        "epoch": 1, "root_fingerprint": fingerprint}),
            encoding="utf-8")
        (head / "root" / "lightweight-policy.bundle").write_text(
            json.dumps({"mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json",
                        "messageSignature": {"signature": "MEUCIQreal"}}),
            encoding="utf-8")
        return head

    def test_establishment_is_admitted_with_owner_and_both_trees(self) -> None:
        base = self._dir("base")
        head = self._genesis_head()

        verdict = verify._establishment_verdict(
            base_tree=base, head_tree=head, owner="owner",
            changed=["root/trustees.yaml", "root/trustees.public.pem",
                     "root/lightweight-policy.json",
                     "root/lightweight-policy.bundle"],
            authority=lambda actor: actor == "owner",
            root_evidence=re_est.RootEvidence.absent())

        self.assertTrue(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.GENESIS)

    def test_an_authority_that_says_no_keeps_the_c0_failure(self) -> None:
        """Same trees, same actor: only the authority's answer changed."""
        base = self._dir("base")
        head = self._genesis_head()

        verdict = verify._establishment_verdict(
            base_tree=base, head_tree=head, owner="owner",
            changed=["root/trustees.yaml", "root/trustees.public.pem",
                     "root/lightweight-policy.json",
                     "root/lightweight-policy.bundle"],
            authority=lambda actor: False,
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted, verdict.reason)
        self.assertEqual(verdict.kind, re_est.OWNER_NOT_ESTABLISHED)

    def test_no_authority_keeps_the_c0_failure(self) -> None:
        """A token that could not ask is a refusal, not a pass."""
        base = self._dir("base")
        head = self._genesis_head()

        verdict = verify._establishment_verdict(
            base_tree=base, head_tree=head, owner="owner",
            changed=["root/trustees.yaml", "root/trustees.public.pem",
                     "root/lightweight-policy.json",
                     "root/lightweight-policy.bundle"],
                     root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted, verdict.reason)

    def test_no_owner_refuses_without_a_reason(self) -> None:
        """A missing owner falls through to the ordinary C0 failure."""
        base = self._dir("base")
        head = self._genesis_head()

        verdict = verify._establishment_verdict(
            base_tree=base, head_tree=head, owner=None,
            changed=["root/trustees.yaml"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted)
        self.assertEqual(verdict.reason, "",
                         "a reason here would change today's verdict text")

    def test_no_head_tree_refuses_without_a_reason(self) -> None:
        base = self._dir("base")

        verdict = verify._establishment_verdict(
            base_tree=base, head_tree=None, owner="owner",
            changed=["root/trustees.yaml"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted)
        self.assertEqual(verdict.reason, "")

    def test_trees_missing_on_disk_refuse_without_a_reason(self) -> None:
        verdict = verify._establishment_verdict(
            base_tree=self.tmp / "nope", head_tree=self.tmp / "also-nope",
            owner="owner", changed=["root/trustees.yaml"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted)
        self.assertEqual(verdict.reason, "")

    def test_a_refusal_carries_its_reason_through_to_the_errors(self) -> None:
        """A refusal the classifier actually judged must say why.

        Two different refusals exist and they must not be conflated:

          * "I cannot judge" (no head tree) - says nothing, so the verdict text
            is byte-identical to today's;
          * "I judged, and refused" - must append its reason, or an operator sees
            `C0 change requires root approval` and has no idea the root
            establishment path was even consulted.

        This is the difference a mutation test found unprotected: dropping the
        reason left every other test green.
        """

        base = self._dir("base")
        head = self._genesis_head()

        verdict = verify._establishment_verdict(
            base_tree=base, head_tree=head, owner="owner",
            changed=["src/change_harness/verify.py"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted)
        self.assertTrue(verdict.reason,
                        "a judged refusal must carry a reason")
        self.assertIn("outside the establishment path set", verdict.reason)

    def test_a_non_establishment_c0_change_is_refused(self) -> None:
        """The backdoor test: a C0 change outside the allowlist still fails."""
        base = self._dir("base")
        head = self._genesis_head()

        verdict = verify._establishment_verdict(
            base_tree=base, head_tree=head, owner="owner",
            changed=["src/change_harness/verify.py"],
            root_evidence=re_est.RootEvidence.absent())

        self.assertFalse(verdict.admitted)
        self.assertIn("outside the establishment path set", verdict.reason)


if __name__ == "__main__":
    unittest.main()
