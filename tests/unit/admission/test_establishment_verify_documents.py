"""End-to-end: does verify_documents actually use the classifier's reason?

The previous test checked `_establishment_verdict`'s return value, which is the
easy half. The mutation that survived dropped the reason at the call site - the
line that appends it to `errors` - and no test noticed, because no test called
`verify_documents` at all.

This one does. It asserts on the error list a caller actually sees.

Three cases, and all three matter:

  refused-and-judged   the classifier's reason reaches `errors`
  refused-cannot-judge `errors` is byte-identical to today's C0 failure
  admitted             `errors` contains no C0 failure at all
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

from change_harness.verification import verify  # noqa: E402

_PEM = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEbC9X43Cy8c8Zuw0t+gB2x3JU0uu2\n"
    "Nsk6bo3/O/nbPNZP93lDnpSoNZk/xWAPVVMyWJsGivKqSHdfWg17Sp96dQ==\n"
    "-----END PUBLIC KEY-----\n"
)


def fingerprint_of(pem: str) -> str:
    body = "".join(line for line in pem.splitlines() if not line.startswith("-----"))
    return ":".join("%02x" % b for b in hashlib.sha256(base64.b64decode(body)).digest())


def permit() -> dict:
    return {
        "risk_class": "C0",
        "phase": "consumption",
        "evidence_bundle_digest": "sha256:" + "0" * 64,
    }


class VerifyDocumentsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _dir(self, name: str) -> Path:
        (self.tmp / name / "root").mkdir(parents=True)
        return self.tmp / name

    def _genesis_head(self) -> Path:
        fp = fingerprint_of(_PEM)
        head = self._dir("head")
        (head / "root" / "trustees.public.pem").write_text(_PEM, encoding="utf-8")
        (head / "root" / "trustees.yaml").write_text(
            'trustees:\n  - id: r\n    key_id: k\n    fingerprint: "%s"\n' % fp,
            encoding="utf-8")
        (head / "root" / "lightweight-policy.json").write_text(
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1",
                        "epoch": 1, "root_fingerprint": fp}), encoding="utf-8")
        (head / "root" / "lightweight-policy.bundle").write_text(
            json.dumps({"mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json",
                        "messageSignature": {"signature": "MEUCIQreal"}}),
            encoding="utf-8")
        return head

    def _errors(self, *, base, head, owner, changed, authority=None):
        p = permit()
        return verify.verify_documents(
            {"schema": "change-harness/evidence-bundle/v0.1"},
            p,
            root_approval_paths=changed,
            base_tree=base,
            head_tree=head,
            establishment_owner=owner,
            establishment_authority=authority,
        )

    def test_a_judged_refusal_reaches_the_error_list(self) -> None:
        base = self._dir("base")
        head = self._genesis_head()

        errors = self._errors(base=base, head=head, owner="owner",
                              changed=["src/change_harness/verify.py"])

        self.assertIn(verify.C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("outside the establishment path set" in e for e in errors),
            "the classifier's reason must reach the caller: %r" % (errors,))

    def test_cannot_judge_adds_nothing_beyond_todays_failure(self) -> None:
        base = self._dir("base")
        head = self._genesis_head()

        without = self._errors(base=base, head=head, owner=None,
                               changed=["root/trustees.yaml"])

        self.assertIn(verify.C0_APPROVAL_ERROR, without)
        self.assertFalse(
            any("establishment" in e for e in without),
            "an unjudged change must not mention the establishment path: %r"
            % (without,))

    def test_an_admitted_establishment_has_no_c0_failure(self) -> None:
        base = self._dir("base")
        head = self._genesis_head()

        errors = self._errors(base=base, head=head, owner="owner",
                              changed=["root/trustees.yaml",
                                       "root/trustees.public.pem",
                                       "root/lightweight-policy.json",
                                       "root/lightweight-policy.bundle"],
                              authority=lambda actor: True)

        self.assertNotIn(verify.C0_APPROVAL_ERROR, errors)

    def test_a_refused_authority_keeps_the_c0_failure(self) -> None:
        """The same documents, admitted only because an authority said yes."""
        base = self._dir("base")
        head = self._genesis_head()

        errors = self._errors(base=base, head=head, owner="owner",
                              changed=["root/trustees.yaml",
                                       "root/trustees.public.pem",
                                       "root/lightweight-policy.json",
                                       "root/lightweight-policy.bundle"],
                              authority=lambda actor: False)

        self.assertIn(verify.C0_APPROVAL_ERROR, errors)


if __name__ == "__main__":
    unittest.main()
