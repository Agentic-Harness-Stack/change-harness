"""The enforce workflow must accept what ``trusted_evidence.py`` writes on success.

#535 made the "Recompute trusted evidence" step refuse an exit-0 run whose
``report.json`` was not a success. ``trusted_evidence.py`` writes
``--out-report`` only when it rejects, so on success there is no report and
``jq`` printed nothing: every accepted change landed in ``0:*`` and was
refused ("evidence script succeeded but the report is not a success"). LegacyPilot
#271 measured it at change-harness 7b27f62 (verdict run 47039011450): raw
evidence PASS, trusted tests 1131/1131, hidden tests 9/9, then this refusal.

The rejection path used to exit 0, so the *next* step signed a file a rejection
never produces and died with "open ...: no such file or directory" - the real
reason never reached the PR (#612, LegacyPilot #291). The gate now exits 1 and names
``report.json``'s errors; a separate always-run step publishes the report that
the failing run still has on disk. The two rejection cases below encode the new
contract: a reason on stderr, and no claim of success.

These tests run the step's own status gate, extracted from the workflow text,
under the four states the script can leave behind.
"""
from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "change-harness-enforce.yml"


def _shell() -> str:
    """A bash we can actually launch, or a skip.

    Linux CI has ``bash``. A Windows development host may have ``bash``
    *resolvable* but not *executable* (a bare shim with no extension passes
    ``shutil.which`` and fails ``CreateProcess``), and failing all five tests
    there reads as a code defect when it is a host gap. Skip on the host gap;
    CI is where these run for real.
    """
    found = shutil.which("bash")
    if not found:
        raise unittest.SkipTest("no bash on PATH; the workflow shell is untested here")
    try:
        probe = subprocess.run([found, "-c", "exit 0"], capture_output=True)
    except OSError as error:
        raise unittest.SkipTest(f"bash at {found!r} cannot be executed: {error}")
    if probe.returncode != 0:
        raise unittest.SkipTest(f"bash at {found!r} exited {probe.returncode}")
    return found


def status_gate() -> str:
    """The bash between `report_conclusion=none` and the closing `esac`."""
    text = WORKFLOW.read_text(encoding="utf-8")
    match = re.search(
        r"^(?P<indent>\s*)report_conclusion=none\n(?P<body>.*?\n)(?P=indent)esac\n",
        text,
        re.S | re.M,
    )
    if match is None:
        raise AssertionError("status gate not found in change-harness-enforce.yml")
    indent = match.group("indent")
    body = "report_conclusion=none\n" + match.group("body") + "esac\n"
    return "\n".join(line[len(indent):] if line.startswith(indent) else line for line in body.splitlines()) + "\n"


def run_gate(tmp: Path, evidence_status: int, report: str | None) -> subprocess.CompletedProcess[str]:
    (tmp / "report.json").unlink(missing_ok=True)
    if report is not None:
        (tmp / "report.json").write_text(report, encoding="utf-8")
    script = "set -euo pipefail\n" + status_gate().replace("$RUNNER_TEMP", str(tmp))
    script = script.replace('"${evidence_status}:${report_conclusion}"', f'"${{evidence_status}}:${{report_conclusion}}"')
    return subprocess.run(
        [_shell(), "-c", f"evidence_status={evidence_status}; RUNNER_TEMP={tmp}; {script}"],
        capture_output=True,
        text=True,
    )


class EvidenceStatusGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_exit_zero_without_a_report_is_the_success_shape(self) -> None:
        # trusted_evidence.py writes no report on success; evidence.json is the record.
        result = run_gate(self.tmp, 0, None)
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_exit_zero_with_a_failure_report_is_refused(self) -> None:
        result = run_gate(self.tmp, 0, '{"conclusion": "failure"}')
        self.assertEqual(result.returncode, 1)
        self.assertIn("not a success", result.stderr)

    def test_exit_nonzero_with_a_failure_report_publishes_it(self) -> None:
        # A rejection fails the step and names the reason, rather than passing 0
        # to a signature step that would then report a missing file instead.
        result = run_gate(self.tmp, 1, '{"conclusion": "failure"}')
        self.assertEqual(result.returncode, 1, msg=result.stderr)
        self.assertIn("evidence computation was rejected", result.stderr)

    def test_exit_nonzero_with_a_success_report_is_refused(self) -> None:
        result = run_gate(self.tmp, 1, '{"conclusion": "success"}')
        self.assertEqual(result.returncode, 1)
        self.assertIn("claims success", result.stderr)

    def test_exit_nonzero_without_a_report_publishes_the_rejection(self) -> None:
        # The step before the gate already refused "no report on failure"; if a
        # report disappears between the two, the gate still must not pass it on
        # as accepted. It fails closed for the same reason as a rejection with a
        # report: nothing downstream may sign a file that does not exist.
        result = run_gate(self.tmp, 1, None)
        self.assertEqual(result.returncode, 1, msg=result.stderr)
        self.assertIn("no evidence bundle was produced", result.stderr)


if __name__ == "__main__":
    unittest.main()
