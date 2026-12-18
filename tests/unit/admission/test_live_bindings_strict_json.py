"""Live trust-binding readers must fail closed on ambiguous JSON.

``load_live_bindings`` and ``load_live_bindings_lightweight`` derive two
different kinds of state from the same trust-anchor file:

* a digest over the *raw bytes* (``gate_digest``), which the signature /
  sealed-artifact check covers; and
* authorization values (``epoch``, ``revocation_digest``,
  ``revoked_key_ids``) read from the *parsed object* and used by
  ``live_binding_errors`` / ``epoch_floor_errors``.

A bare ``json.loads`` resolves duplicate keys last-wins and silently accepts
``NaN``/``Infinity``/overflowing floats. That lets the byte-addressed trust
anchor and the object-addressed authorization decision disagree: a reviewer
sees one epoch or revocation set in the signed bytes while the verifier acts
on another. These tests pin the contract that such ambiguous documents are
refused, not interpreted.

R86 introduced ``strict_json_loads`` for the CLI input readers but left these
two live-binding readers on bare ``json.loads``; this file closes that gap.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root  # type: ignore[no-redef]

REPO = repo_root()
sys.path.insert(0, str(REPO / "src"))

from change_harness.verification.verify import (  # noqa: E402
    load_live_bindings,
    load_live_bindings_lightweight,
)

_REVOCATIONS_SCHEMA = "change-harness/revocations/v0.1"
_POLICY_SCHEMA = "change-harness/lightweight-policy/v1"


class LiveBindingsStrictJsonTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.gates = self.dir / "gates.lock"
        self.gates.write_text("epoch: 7\n", encoding="utf-8")
        self.revocations = self.dir / "revocations.json"

    def _write_revocations(self, text: str) -> None:
        self.revocations.write_text(text, encoding="utf-8")

    # -- load_live_bindings: revocation list -------------------------------

    def test_revocations_duplicate_key_refused(self) -> None:
        self._write_revocations(
            '{"schema":"%s","revoked":[],'
            '"revoked":[{"key_id":"K1","reason":"x","revoked_at":"t"}]}'
            % _REVOCATIONS_SCHEMA
        )
        with self.assertRaisesRegex(ValueError, "duplicate JSON key: revoked"):
            load_live_bindings(self.gates, self.revocations)

    def test_revocations_duplicate_nested_key_refused(self) -> None:
        self._write_revocations(
            '{"schema":"%s","revoked":[{"key_id":"K1","key_id":"K2"}]}'
            % _REVOCATIONS_SCHEMA
        )
        with self.assertRaisesRegex(ValueError, "duplicate JSON key: key_id"):
            load_live_bindings(self.gates, self.revocations)

    def test_revocations_nan_refused(self) -> None:
        self._write_revocations(
            '{"schema":"%s","revoked":[],"extra":NaN}' % _REVOCATIONS_SCHEMA
        )
        with self.assertRaisesRegex(ValueError, "non-finite JSON constant: NaN"):
            load_live_bindings(self.gates, self.revocations)

    def test_revocations_infinity_refused(self) -> None:
        self._write_revocations(
            '{"schema":"%s","revoked":[],"extra":Infinity}' % _REVOCATIONS_SCHEMA
        )
        with self.assertRaisesRegex(ValueError, "non-finite JSON constant"):
            load_live_bindings(self.gates, self.revocations)

    def test_revocations_overflow_float_refused(self) -> None:
        self._write_revocations(
            '{"schema":"%s","revoked":[],"extra":1e999}' % _REVOCATIONS_SCHEMA
        )
        with self.assertRaisesRegex(ValueError, "non-finite JSON number"):
            load_live_bindings(self.gates, self.revocations)

    def test_revocations_valid_document_still_loads(self) -> None:
        self._write_revocations(
            '{"schema":"%s","revoked":['
            '{"key_id":"K1","reason":"x","revoked_at":"t"}]}'
            % _REVOCATIONS_SCHEMA
        )
        bindings = load_live_bindings(self.gates, self.revocations)
        self.assertEqual(bindings["epoch"], 7)
        self.assertEqual(bindings["revoked_key_ids"], ("K1",))
        self.assertTrue(bindings["revocation_digest"].startswith("sha256:"))

    # -- load_live_bindings_lightweight: signed policy ---------------------

    def _write_policy(self, text: str) -> Path:
        policy = self.dir / "lightweight-policy.json"
        policy.write_text(text, encoding="utf-8")
        return policy

    def test_policy_duplicate_epoch_refused(self) -> None:
        policy = self._write_policy(
            '{"schema":"%s","epoch":5,"epoch":99}' % _POLICY_SCHEMA
        )
        with self.assertRaisesRegex(ValueError, "duplicate JSON key: epoch"):
            load_live_bindings_lightweight(policy)

    def test_policy_nan_refused(self) -> None:
        policy = self._write_policy(
            '{"schema":"%s","epoch":5,"extra":NaN}' % _POLICY_SCHEMA
        )
        with self.assertRaisesRegex(ValueError, "non-finite JSON constant: NaN"):
            load_live_bindings_lightweight(policy)

    def test_policy_overflow_float_refused(self) -> None:
        policy = self._write_policy(
            '{"schema":"%s","epoch":5,"extra":1e999}' % _POLICY_SCHEMA
        )
        with self.assertRaisesRegex(ValueError, "non-finite JSON number"):
            load_live_bindings_lightweight(policy)

    def test_policy_valid_document_still_loads(self) -> None:
        policy = self._write_policy('{"schema":"%s","epoch":5}' % _POLICY_SCHEMA)
        bindings = load_live_bindings_lightweight(policy)
        self.assertEqual(bindings["epoch"], 5)
        self.assertTrue(bindings["gate_digest"].startswith("sha256:"))


if __name__ == "__main__":
    unittest.main()
