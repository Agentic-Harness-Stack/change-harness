"""ADR 0033 R2: ``check_establishment_record.py`` compares ``policy_sha``.

The adoption-side script measured the ``--known-use-policy`` digest and wrote it
to ``notes``, but never compared it to anything and never refused. Any policy
file - including a wrong one - read as ``RESULT: pass``. That is a verification
that exists but does not hold: a reviewer reading ``pass`` merges a record whose
policy is not the one the base tree seals.

These tests pin the fix at the layer that was broken (the script), reusing the
library's ``establishment_records.policy_sha_errors``:

* a wrong ``--known-use-policy`` against the sealed ``--base-artifact`` refuses
  (exit 1) and prints both digests, the measured one first;
* equal digests pass (exit 0);
* a missing input is ``unverified`` (exit 2) - a state distinct from ``pass``;
* the comparison is not vacuous: removing it turns the refusal case green here.

The Zeren record names ``root/lightweight-policy.bundle`` and policy_sha
``daabecbcb7ea``. The policy *bytes* at that commit are not in this repository,
so the tests use synthetic policy files: R2 compares the two digests the caller
supplies, and does not care what they contain.
"""

from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
SCRIPTS = REPO_ROOT / "scripts"
for extra in (str(SRC), str(SCRIPTS)):
    if extra not in sys.path:
        sys.path.insert(0, extra)

import check_establishment_record as cer  # noqa: E402

RECORD = REPO_ROOT / "establishments" / "Agentic-Harness-Stack__Zeren.json"


def _digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


class PolicyShaTests(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        # Two distinct byte strings: ``sealed`` is what the base tree seals,
        # ``wrong`` is any other file a reviewer might hand in by mistake.
        self.sealed = self.tmp / "sealed-policy.json"
        self.sealed.write_bytes(b'{"layout": "lightweight", "ceiling": "C2"}\n')
        self.wrong = self.tmp / "wrong-policy.json"
        self.wrong.write_bytes(b'{"layout": "mistaken"}\n')
        if not RECORD.is_file():
            self.skipTest("the Zeren record is not present")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _check(self, **kwargs):
        return cer.check_record(
            record_path=RECORD,
            deployment=None,
            ledger=None,
            **kwargs,
        )

    # ---- the defect: a wrong policy file must refuse, not pass -----------

    def test_wrong_policy_against_sealed_base_refuses(self) -> None:
        outcome = self._check(
            known_use_policy=self.wrong, base_artifact=self.sealed)
        self.assertFalse(outcome["ok"])
        self.assertTrue(outcome["refusals"], "a differing digest must refuse")
        self.assertIn("not the policy the base tree seals", " ".join(outcome["refusals"]))
        # Both digests are in the outcome, and the measured one is the wrong file.
        self.assertEqual(outcome["known_use_policy_digest"], _digest(self.wrong))
        self.assertEqual(outcome["base_artifact_digest"], _digest(self.sealed))
        self.assertNotEqual(
            outcome["known_use_policy_digest"], outcome["base_artifact_digest"])

    # ---- the positive case: equal digests pass ---------------------------

    def test_matching_policy_passes(self) -> None:
        outcome = self._check(
            known_use_policy=self.sealed, base_artifact=self.sealed)
        self.assertTrue(outcome["ok"], outcome["refusals"])
        self.assertEqual(outcome["refusals"], [])
        self.assertFalse(outcome.get("unverified"))
        self.assertEqual(
            outcome["known_use_policy_digest"], outcome["base_artifact_digest"])

    # ---- missing input is a distinct state, never pass ------------------

    def test_no_inputs_is_unverified_not_pass(self) -> None:
        outcome = self._check(known_use_policy=None, base_artifact=None)
        self.assertFalse(outcome["ok"])
        self.assertTrue(outcome.get("unverified"))
        self.assertEqual(outcome["refusals"], [], "missing input is not a refusal")

    def test_known_use_policy_without_base_is_unverified(self) -> None:
        """R2 needs *both* digests; one alone cannot decide equality."""
        outcome = self._check(known_use_policy=self.sealed, base_artifact=None)
        self.assertFalse(outcome["ok"])
        self.assertTrue(outcome.get("unverified"))
        self.assertEqual(outcome["refusals"], [])

    def test_base_without_known_use_policy_is_unverified(self) -> None:
        outcome = self._check(known_use_policy=None, base_artifact=self.sealed)
        self.assertFalse(outcome["ok"])
        self.assertTrue(outcome.get("unverified"))

    # ---- CLI exit codes: pass / refuse / unverified are three values ----

    def test_cli_exit_codes_are_distinct(self) -> None:
        record_arg = str(RECORD)
        import contextlib
        import io

        def run(*argv: str) -> int:
            with contextlib.redirect_stdout(io.StringIO()):
                return cer.main(["--record", record_arg, *argv])

        self.assertEqual(
            run("--known-use-policy", str(self.sealed),
                "--base-artifact", str(self.sealed)), 0)
        self.assertEqual(
            run("--known-use-policy", str(self.wrong),
                "--base-artifact", str(self.sealed)), 1)
        self.assertEqual(run(), 2)
        self.assertEqual(run("--known-use-policy", str(self.sealed)), 2)


if __name__ == "__main__":
    unittest.main()
