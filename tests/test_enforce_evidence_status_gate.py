"""The enforce workflow must accept what ``trusted_evidence.py`` writes on success.

#535 made the "Recompute trusted evidence" step refuse an exit-0 run whose
``report.json`` was not a success. ``trusted_evidence.py`` writes
``--out-report`` only when it rejects, so on success there is no report and
``jq`` printed nothing: every accepted change landed in ``0:*`` and was
refused ("evidence script succeeded but the report is not a success"). Zeren
#271 measured it at change-harness 7b27f62 (verdict run 47039011450): raw
evidence PASS, trusted tests 1131/1131, hidden tests 9/9, then this refusal.

These tests run the step's own status gate, extracted from the workflow text,
under the four states the script can leave behind.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "change-harness-enforce.yml"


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
        ["bash", "-c", f"evidence_status={evidence_status}; RUNNER_TEMP={tmp}; {script}"],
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
        # A rejected change has no evidence.json, so the step fails here and
        # names the reasons from report.json. Exiting 0 used to hand an absent
        # file to the signer, which reported "no such file or directory" instead
        # of the rejection - see the module docstring.
        result = run_gate(self.tmp, 1, '{"conclusion": "failure"}')
        self.assertEqual(result.returncode, 1, msg=result.stdout + result.stderr)
        self.assertNotIn("no such file or directory", result.stderr)

    def test_exit_nonzero_with_a_success_report_is_refused(self) -> None:
        result = run_gate(self.tmp, 1, '{"conclusion": "success"}')
        self.assertEqual(result.returncode, 1)
        self.assertIn("claims success", result.stderr)

    def test_exit_nonzero_without_a_report_publishes_the_rejection(self) -> None:
        # The step before the gate already refused "no report on failure"; if a
        # report disappears between the two, the gate must still refuse rather
        # than pass an evidence-less change on as accepted.
        result = run_gate(self.tmp, 1, None)
        self.assertEqual(result.returncode, 1, msg=result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
