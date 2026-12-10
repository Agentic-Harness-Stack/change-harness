"""verdict must not run for an evidence run that names no pull request.

Background (2026-11-27): ``.github/workflows/verdict.yml`` triggers on
``workflow_run`` and takes the subject of a verdict from
``github.event.workflow_run.pull_requests[0]``. GitHub delivers *every*
completed ``evidence`` run, and an ``evidence`` run for an event with no pull
request (a draft ``pull_request`` run whose PR was closed, for example) carries
``pull_requests: []``. In that state every subject field is the empty string,
so:

* ``test`` ran anyway, and ``git diff "" ""`` produced a *plausible* subject
  bound to an arbitrary range instead of failing; and
* ``verify`` refused with ``no PR associated with run`` after a full test run,
  leaving a red ``change-harness/verdict`` check with no PR that could ever
  consume it.

Both are the same defect: "there is no PR" was treated as a value to compute
with instead of a fact to check first. These tests pin the fix at the YAML
level, statically and offline: the guard must exist, must be on *every* job
that would otherwise read PR-scoped data or publish a check, and must not be
written backwards (a guard that is true when the PR is *missing* would be worse
than no guard at all).
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import re
import sys
import unittest
from pathlib import Path

REPO = repo_root()
WORKFLOW = REPO / ".github" / "workflows" / "verdict.yml"

# Jobs that either read the audited run's PR-scoped identity or publish a check
# run. All four must carry the guard: `merge` has no steps that read the PR, but
# it consumes `needs.verify.outputs.pr`, so a missing PR there is a merge with an
# empty target - exactly the class of defect this file exists to prevent.
#
# `root-approval-upload` is the one job that must NOT carry it (ADR 0013 §6): it
# runs on `workflow_dispatch` to publish an approval pair, takes its PR number
# from `inputs.pr`, and reads no `workflow_run` field at all. It is listed here
# so the set stays exhaustive and a new job has to be classified on purpose.
GUARDED_JOBS = ("inspect", "test", "verify", "merge")
UNGUARDED_BY_DESIGN = ("root-approval-upload",)

PR_NUMBER = "github.event.workflow_run.pull_requests[0].number"
CONCLUSION = "github.event.workflow_run.conclusion"


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _job_blocks(text: str) -> dict[str, list[str]]:
    """Split the ``jobs:`` mapping into ``{job name: lines}`` by indentation.

    A dependency-free reader: the repository deliberately has no PyYAML
    requirement, and job names here are the only structure this test needs.
    """
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.rstrip() == "jobs:")
    except StopIteration:  # pragma: no cover - a workflow without jobs is broken
        raise AssertionError("verdict.yml has no jobs:")

    blocks: dict[str, list[str]] = {}
    name: str | None = None
    for line in lines[start + 1:]:
        stripped = line.strip()
        if stripped and _indent(line) == 2 and stripped.endswith(":"):
            name = stripped[:-1].strip()
            blocks[name] = [line]
            continue
        if stripped and _indent(line) <= 2 and not stripped.startswith("#"):
            # Back to top level: another top-level mapping key.
            name = None
            continue
        if name is not None:
            blocks[name].append(line)
    return blocks


def _job_if(block: list[str]) -> str:
    """Return the job-level ``if:`` expression as one logical line."""
    for index, line in enumerate(block):
        if _indent(line) == 4 and line.strip().startswith("if:"):
            inline = line.split("if:", 1)[1].strip()
            if inline not in ("|", ">", "|-", ">-", "|+", ">+"):
                return inline
            collected: list[str] = []
            for follow in block[index + 1:]:
                if _indent(follow) <= 4:
                    break
                collected.append(follow.strip())
            return " ".join(collected)
    return ""


class VerdictRequiresPullRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.jobs = _job_blocks(self.text)

    def test_every_job_is_guarded_on_a_present_pull_request(self) -> None:
        self.assertEqual(sorted(self.jobs), sorted(GUARDED_JOBS + UNGUARDED_BY_DESIGN))
        for job in GUARDED_JOBS:
            with self.subTest(job=job):
                condition = _job_if(self.jobs[job])
                self.assertTrue(condition, f"{job} has no job-level if:")
                self.assertIn(PR_NUMBER, condition)
                # Requiring the run to have succeeded is the separate, older
                # contract; the PR guard is additive and must not replace it.
                self.assertIn(CONCLUSION, condition)
                self.assertIn("'success'", condition)

    def test_dispatch_only_job_never_reads_workflow_run_fields(self) -> None:
        """The unguarded job is safe only because it reads nothing PR-scoped.

        ``root-approval-upload`` has no PR guard because a dispatch has no
        ``workflow_run`` payload. The moment it touches one, it needs the guard
        too, and this test says so instead of leaving it to review.
        """
        for job in UNGUARDED_BY_DESIGN:
            with self.subTest(job=job):
                body = "\n".join(self.jobs[job])
                # `workflow_dispatch` contains the substring `workflow_run`; only
                # the event-payload field is forbidden.
                self.assertNotIn("github.event.workflow_run", body)
                self.assertNotIn("pull_requests", body)
                self.assertIn("inputs.pr", body)

    def test_upload_job_actually_uses_the_pr_input(self) -> None:
        """`inputs.pr` must reach a check and a file, not just a shape test.

        Background: the upload job validated the dispatch `pr` ("is it a
        number?") and then never read it again, so the artifact carried no PR
        number and the verdict run had nothing to compare against. A shape test
        that only asserts "the job mentions inputs.pr" passes on that bug. These
        assertions fail on it: the number must be written into the artifact, and
        the PR's live head must be read from the API and compared to the
        approval's `head_sha`.
        """
        body = "\n".join(self.jobs["root-approval-upload"])
        # The value is turned into the file the verifier compares against.
        self.assertRegex(
            body,
            re.compile(r"\$PR_INPUT.*>\s*\"?\$OUT/pr\.json""?", re.S),
            "the upload job does not write inputs.pr into the artifact",
        )
        # The PR's live head is read (an API call naming the PR) ...
        self.assertRegex(
            body,
            re.compile(r"api\.github\.com/repos/[^\s\"]+/pulls/\$PR_INPUT"),
            "the upload job does not read the PR's live head",
        )
        # ... and the document's head_sha is compared to it, refusing on mismatch.
        self.assertIn('head\"][\"sha\"]', body)
        self.assertRegex(
            body,
            re.compile(r"head\.strip\(\)\.lower\(\)\s*!=\s*live_head"),
            "the upload job does not compare head_sha to the live head",
        )
        # The binding travels with the pair, or the verifier never sees it.
        self.assertRegex(
            body,
            re.compile(r"root-approval/pr\.json"),
            "the binding file is not shipped in the artifact",
        )

    def test_verify_job_passes_the_pr_and_requires_the_binding(self) -> None:
        """The download side must compare the binding, not silently ignore it."""
        body = "\n".join(self.jobs["verify"])
        self.assertIn(
            '--root-approval-pr "$PR"',
            body,
            "the verify job does not tell the verifier which PR it is deciding",
        )
        self.assertRegex(
            body,
            re.compile(r"\$RUNNER_TEMP/root-approval/pr\.json"),
            "the verify job does not require the PR binding file",
        )

    def test_guard_is_not_inverted(self) -> None:
        """``== ''`` / ``!`` would let exactly the runs we must skip through."""
        for job in GUARDED_JOBS:
            with self.subTest(job=job):
                condition = _job_if(self.jobs[job])
                self.assertNotIn("== ''", condition)
                self.assertNotIn('== ""', condition)
                self.assertNotIn("!", condition.replace("!=", ""))

    def test_subject_steps_cannot_run_with_empty_base_or_head(self) -> None:
        """Belt and braces: the guard is job-level, the step is the last line."""
        block = "\n".join(self.jobs["test"])
        for env_name in ("BASE", "HEAD"):
            self.assertRegex(
                block,
                rf'\[ -z "\${env_name}" \]',
                f"test job must still fail closed when {env_name} is empty",
            )

    def test_no_unguarded_job_reads_pr_scoped_event_fields(self) -> None:
        """A new job that reads pull_requests[0] must also be added to the guard."""
        for job, block in self.jobs.items():
            body = "\n".join(block)
            if "workflow_run.pull_requests[0]" in body:
                with self.subTest(job=job):
                    self.assertIn(
                        PR_NUMBER,
                        _job_if(block),
                        f"job {job} reads the PR number but is not guarded",
                    )


if __name__ == "__main__":
    unittest.main()
