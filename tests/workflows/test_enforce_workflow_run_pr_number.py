"""The enforce workflow resolves a PR number from its workflow_run, not pull_request.

``change-harness-enforce.yml`` is a reusable ``workflow_call`` invoked by a
``workflow_run`` caller. There is no ``github.event.pull_request`` in that
context, so ``${{ github.event.pull_request.number }}`` evaluates to an empty
string on every run. Issue #604: the C0 approval step (``Resolve the root-approval
upload run bound to this pull request``) read that empty value and exited with
"this job needs a pull_request event", so *every* C0 approval resolution failed.

This guard is static and offline: it reads the workflow as text and pins two
facts that must hold together:

  * no C0-approval / disposition step may read ``github.event.pull_request``;
  * the upload-run step must source the number from the draft job's resolved
    ``needs.draft.outputs.pr_number`` (with rerun fallback implemented inside
    the draft job, not by reading the workflow_run payload directly).

It is deliberately a positive control as well: a workflow that dropped *all*
PR sourcing would also stop naming the correct expression, so the second
assertion makes silent removal fail loudly.
"""

from __future__ import annotations

import re
import unittest

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
ENFORCE = REPO / ".github" / "workflows" / "change-harness-enforce.yml"


def _read() -> str:
    return ENFORCE.read_text(encoding="utf-8")


class EnforceWorkflowRunPrNumberTest(unittest.TestCase):
    def test_workflow_exists(self) -> None:
        self.assertTrue(ENFORCE.is_file(), "change-harness-enforce.yml is missing")

    def test_no_pull_request_event_pr_number(self) -> None:
        """A workflow_run consumer has no github.event.pull_request to read.

        Only real ``${{ ... }}`` expressions are flagged, so prose comments that
        explain the pitfall (and mention the expression literally) do not trip
        the guard. The bug was an expression, not a mention.
        """

        text = _read()
        expressions = re.findall(r"\$\{\{[^}]*\}\}", text)
        offenders = [
            expr for expr in expressions if "github.event.pull_request" in expr
        ]
        self.assertEqual(
            offenders,
            [],
            "change-harness-enforce.yml must not read github.event.pull_request; "
            "this workflow only runs via workflow_run, so it is always empty "
            "(issue #604). Offending expressions: %r" % (offenders,),
        )

    def test_upload_run_step_reads_draft_resolved_pr_number(self) -> None:
        """The resolve step must use the draft job's API-resolved PR number."""

        text = _read()
        self.assertNotIn("github.event.workflow_run.pull_requests", text)
        self.assertIn(
            "needs.draft.outputs.pr_number",
            text,
            "the C0/approval steps must source their PR number from the draft job output",
        )

    def test_upload_run_step_present(self) -> None:
        """Anchor the assertions to the real step, not a comment elsewhere."""

        text = _read()
        self.assertIn("Resolve the root-approval upload run", text)


if __name__ == "__main__":
    unittest.main()
