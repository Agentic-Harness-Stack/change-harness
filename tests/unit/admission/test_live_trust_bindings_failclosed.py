"""A malformed lightweight policy must fail closed *as a report*, not a crash.

``verify.py:load_live_bindings_lightweight`` raises ``TypeError`` for a
non-integer epoch and ``AttributeError`` when the JSON top level is not an
object (the ``policy.get("epoch")`` call). ``cli._live_trust_bindings``'s
docstring promises "the report must carry that error rather than silently
skipping the comparison", but its ``except`` only caught ``ValueError`` and
``OSError``. So ``ch verify`` with a malformed policy exited on an uncaught
traceback and wrote no ``--report-out`` file at all -- a downstream CI step
that reads the report saw nothing, not even "failed".

``_root_approval_inputs`` reads the same top-level object with the same narrow
``except``; both are fixed here. The tests pin the unit contract (every
malformed shape becomes a returned error, never an escaping exception) and the
verify end-to-end contract (non-zero exit, report written, error recorded).
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import argparse
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

REPO = repo_root()
sys.path.insert(0, str(REPO / "src"))

from change_harness import cli  # noqa: E402

MALFORMED = {
    "bad-epoch-str": '{"schema":"change-harness/lightweight-policy/v1","epoch":"bogus"}',
    "bool-epoch": '{"schema":"change-harness/lightweight-policy/v1","epoch":true}',
    "null-epoch": '{"schema":"change-harness/lightweight-policy/v1"}',
    "top-level-str": '"oops"',
    "top-level-list": "[]",
}


class LiveTrustBindingsUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def test_every_malformed_shape_becomes_a_returned_error(self) -> None:
        for label, text in MALFORMED.items():
            with self.subTest(label=label):
                policy = self.dir / f"{label}.json"
                policy.write_text(text, encoding="utf-8")
                args = argparse.Namespace(
                    lightweight_policy=policy, gates=None, revocations=None
                )
                # Must not raise; must report an unavailable anchor.
                bindings, errors = cli._live_trust_bindings(args)
                self.assertIsNone(bindings)
                self.assertTrue(errors)
                self.assertIn("live trust anchors unavailable", errors[0])


class VerifyMalformedPolicyEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        (self.dir / "bundle.json").write_text("{}", encoding="utf-8")
        (self.dir / "permit.json").write_text("{}", encoding="utf-8")

    def _run_verify(self, policy_text: str):
        policy = self.dir / "lp.json"
        policy.write_text(policy_text, encoding="utf-8")
        report = self.dir / "report.json"
        if report.exists():
            report.unlink()
        argv = [
            "verify",
            "--bundle", str(self.dir / "bundle.json"),
            "--permit", str(self.dir / "permit.json"),
            "--lightweight-policy", str(policy),
            "--report-out", str(report),
        ]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, report, err.getvalue()

    def test_bad_epoch_leaves_a_report_not_a_traceback(self) -> None:
        code, report, err = self._run_verify(MALFORMED["bad-epoch-str"])
        self.assertNotEqual(code, 0)
        self.assertNotIn("Traceback", err)
        self.assertTrue(report.is_file(), "verify must still write --report-out")
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertIn("live trust anchors unavailable", json.dumps(payload))

    def test_non_object_policy_leaves_a_report_not_a_traceback(self) -> None:
        code, report, err = self._run_verify(MALFORMED["top-level-str"])
        self.assertNotEqual(code, 0)
        self.assertNotIn("Traceback", err)
        self.assertTrue(report.is_file())
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertIn("live trust anchors unavailable", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
