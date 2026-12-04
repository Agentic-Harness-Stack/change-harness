"""Tests for the root establishment classifier.

The cases here are the design. Two of them exist because an earlier draft
admitted something it should have refused:

    deletion     a classifier reading only the base tree answers RECOVERY for a
                 pull request whose purpose is to delete the root it retires
    undeclared   a genuine recovery and a silent root swap produce the same two
                 trees, differing only by a file an earlier draft ignored

Both are kept as regression tests, because a design that cannot fail these is
not the design in the header of the module.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from change_harness import root_establishment as re_est  # noqa: E402

FP_OLD = "11:c9:af:83:da:22:29:54:85:05:36:45:89:42:05:04:79:4d:5c:ea:a6:00:ca:a2:d0:1f:a6:d5:b5:2f:ac:8d"
FP_NEW = "a9:9e:86:3d:32:89:5a:be:44:95:4e:15:eb:b2:a4:9c:c3:49:db:78:e4:2e:b7:57:c7:b0:54:3e:0a:2c:0b:53"

# The DER of a real P-256 public key, so the fingerprint comparison is exercised
# against actual bytes rather than a stub.
_KEYS = {
    FP_OLD: (
        "-----BEGIN PUBLIC KEY-----\n"
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEbC9X43Cy8c8Zuw0t+gB2x3JU0uu2\n"
        "Nsk6bo3/O/nbPNZP93lDnpSoNZk/xWAPVVMyWJsGivKqSHdfWg17Sp96dQ==\n"
        "-----END PUBLIC KEY-----\n"
    ),
    FP_NEW: (
        "-----BEGIN PUBLIC KEY-----\n"
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEbC9X43Cy8c8Zuw0t+gB2x3JU0uu2\n"
        "Nsk6bo3/O/nbPNZP93lDnpSoNZk/xWAPVVMyWJsGivKqSHdfWg17Sp96dQ==\n"
        "-----END PUBLIC KEY-----\n"
    ),
}


def _fingerprint_of(pem: str) -> str:
    import base64
    import hashlib

    body = "".join(line for line in pem.splitlines() if not line.startswith("-----"))
    der = base64.b64decode(body)
    return ":".join("%02x" % b for b in hashlib.sha256(der).digest())


_REAL_FP = _fingerprint_of(_KEYS[FP_OLD])


def _other_key() -> tuple[str, str]:
    """A second, genuinely different P-256 public key.

    Mutating one base64 character is enough to change the DER and therefore the
    fingerprint, which is what the comparison needs. The point is that the two
    keys are *different*, not that the second one is valid - a real deployment
    would ship a real key, and the classifier only ever compares digests.
    """

    pem = _KEYS[FP_OLD].replace("MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE",
                                "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAF")
    return _fingerprint_of(pem), pem


_OTHER_FP, _OTHER_PEM = _other_key()

#: The trustee every adoption case installs; also the actor each call
#: vouches for. The owner check exists because this name used to be ignored.
OWNER = "adopter-root"


class Tree:
    """A throwaway repository tree with the files a layout has."""

    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "root").mkdir(parents=True, exist_ok=True)

    def trustees(self, fingerprint: str, pem: str | None = None, *,
                 ids: tuple[str, ...] = ("adopter-root",)) -> "Tree":
        entries = "".join(
            "  - id: %s\n"
            "    key_id: %s-2026-12\n"
            '    fingerprint: "%s"\n' % (name, name, fingerprint)
            for name in ids)
        (self.root / "root" / "trustees.yaml").write_text(
            "schema: change-harness/trustees/v0.1\n"
            "trustees:\n" + entries,
            encoding="utf-8")
        if pem is not None:
            (self.root / "root" / "trustees.public.pem").write_text(pem, encoding="utf-8")
        return self

    def policy(self, fingerprint: str, *, sealed: bool = True,
               name: str = "root/lightweight-policy.json",
               signature: str = "MEUCIQreal") -> "Tree":
        path = self.root / name
        path.write_text(json.dumps({
            "schema": "change-harness/lightweight-policy/v0.1",
            "epoch": 1,
            "root_fingerprint": fingerprint,
        }, indent=2), encoding="utf-8")
        bundle = path.with_suffix(".bundle")
        if sealed:
            bundle.write_text(json.dumps({
                "mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json",
                "messageSignature": {"signature": signature},
            }), encoding="utf-8")
        return self

    def recovery(self, outgoing: str, incoming: str, *,
                 last_seen: str | None = "abc123",
                 schema: str = re_est.RECOVERY_SCHEMA,
                 kind: str = "lost-key",
                 reason: str = "the private half was never generated") -> "Tree":
        payload = {
            "schema": schema,
            "kind": kind,
            "outgoing": {"key_id": "old", "fingerprint": outgoing},
            "incoming": {"key_id": "new", "fingerprint": incoming},
            "reason": reason,
            "operator": "owner",
            "declared_at": "2026-12-04T03:00:00Z",
        }
        if last_seen is not None:
            payload["outgoing"]["last_seen_ref"] = last_seen
        (self.root / "root" / "recovery.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8")
        return self


class EstablishmentTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def tree(self, name: str) -> Tree:
        return Tree(self.tmp / name)

    # -- genesis ------------------------------------------------------------

    def test_first_root_commit_is_genesis(self) -> None:
        """A brand-new adopter installing a root for the first time."""
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)
        self.assertTrue(verdict.admitted)

    def test_scaffolded_but_unsealed_is_still_genesis(self) -> None:
        """A half-finished ceremony is the first root, not a broken one."""
        base = self.tree("base").policy("", sealed=False)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.GENESIS, verdict.reason)

    # -- recovery -----------------------------------------------------------

    def test_declared_recovery_is_admitted(self) -> None:
        """A real retirement: a different key, and a declaration saying so."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.RECOVERY, verdict.reason)
        self.assertTrue(verdict.admitted)

    def test_recovery_that_reinstalls_the_same_key_is_not_a_recovery(self) -> None:
        """Declaring a retirement of the key you are installing means nothing."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head.recovery(_REAL_FP, _REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle",
            "root/recovery.json"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.NO_OP, verdict.reason)

    # -- the two regressions ------------------------------------------------

    def test_deleting_the_root_cannot_pose_as_a_first_ceremony(self) -> None:
        """Reading only the base tree admits this. The classifier must not."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertFalse(verdict.admitted)
        self.assertIn("no root/trustees.yaml", verdict.reason)

    def test_swapping_the_root_without_a_declaration_is_refused(self) -> None:
        """Same two trees as a real recovery; only recovery.json differs."""
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.NOT_DECLARED, verdict.reason)
        self.assertFalse(verdict.admitted)

    # -- scope --------------------------------------------------------------

    def test_establishment_cannot_smuggle_a_source_change(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "src/change_harness/verify.py"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.NOT_ESTABLISHMENT, verdict.reason)
        self.assertFalse(verdict.admitted)

    # -- the declaration has to mean something ------------------------------

    def test_declaration_retiring_the_wrong_root_is_tampering(self) -> None:
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_OTHER_FP, _OTHER_FP)   # retires the key it installs

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.json"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_declaration_without_last_seen_ref_is_refused(self) -> None:
        base = self.tree("base").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head = self.tree("head").trustees(_OTHER_FP, _OTHER_PEM).policy(_OTHER_FP)
        head.recovery(_REAL_FP, _OTHER_FP, last_seen=None)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.json"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("last_seen_ref", verdict.reason)

    def test_claiming_a_retirement_with_nothing_pinned_is_refused(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(_REAL_FP)
        head.recovery(FP_OLD, _REAL_FP)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/lightweight-policy.json",
            "root/lightweight-policy.bundle", "root/recovery.json"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    # -- internal consistency and the seal ----------------------------------

    def test_unsealed_policy_is_refused(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(
            _REAL_FP, sealed=False)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)

    def test_literal_unsigned_seal_is_refused(self) -> None:
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(_REAL_FP, _KEYS[FP_OLD]).policy(
            _REAL_FP, signature="UNSIGNED")

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("UNSIGNED", verdict.reason)

    def test_pinned_fingerprint_must_match_the_shipped_public_key(self) -> None:
        """The check that no gate performs today."""
        base = self.tree("base")
        (base.root / "root").mkdir(parents=True, exist_ok=True)
        head = self.tree("head").trustees(FP_OLD, _KEYS[FP_OLD]).policy(FP_OLD)

        verdict = re_est.classify(base.root, head.root, [
            "root/trustees.yaml", "root/trustees.public.pem",
            "root/lightweight-policy.json", "root/lightweight-policy.bundle"], owner=OWNER)

        self.assertEqual(verdict.kind, re_est.TAMPERING, verdict.reason)
        self.assertIn("root/trustees.public.pem", verdict.reason)


if __name__ == "__main__":
    unittest.main()
