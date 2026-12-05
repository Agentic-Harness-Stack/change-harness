"""The R1 quorum inputs are wired, or the change fails closed naming them.

Before this, ``scripts/trusted_evidence.py`` offered eight quorum flags
(``--seat-registry`` and friends) that no workflow passed. Every R1+ change was
therefore rejected with ``admission quorum inputs are required for this risk
class`` no matter what the deployment configured - Zeren's five non-C0 PRs were
blocked by exactly that. Wiring the flags is the fix; these tests pin the
properties that make the wiring real instead of cosmetic.

They are static on purpose. The step's contract is *which flags are passed* and
*where the refusal lives*; asserting on the step text states each of those
directly, and a deleted ``require`` line, a flipped ``exit`` or a dropped
``case`` arm fails exactly one named test. Behaviour of the scripts themselves
is covered by their own suites (``test_check_admission_inputs.py``,
``test_trusted_evidence*.py``).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKFLOWS = REPO / ".github" / "workflows"
RESOLVE_STEP = "Resolve admission quorum inputs"

QUORUM_VARIABLES = (
    "CHANGE_HARNESS_SEAT_REGISTRY",
    "CHANGE_HARNESS_SEAT_REGISTRY_BUNDLE",
    "CHANGE_HARNESS_SEAT_REGISTRY_PUBLIC_KEY",
    "CHANGE_HARNESS_ATTESTATIONS",
    "CHANGE_HARNESS_QUORUM_POLICY",
    "CHANGE_HARNESS_ATTESTATION_KEYS_DIR",
    "CHANGE_HARNESS_REQUIRED_SEATS",
)
QUORUM_FLAGS = (
    "--seat-registry",
    "--seat-registry-signature-bundle",
    "--seat-registry-public-key",
    "--seat-registry-public-key-digest",
    "--attestations",
    "--quorum-policy",
    "--attestation-public-keys-dir",
)


def step_block(source: str, name: str) -> str:
    """Return one step's text, from its ``- name:`` to the next step."""

    lines = source.splitlines()
    start = None
    indent = None
    for index, line in enumerate(lines):
        if line.strip() == f"- name: {name}":
            start = index
            indent = len(line) - len(line.lstrip())
            break
    if start is None:
        raise AssertionError(f"step {name!r} not found")
    block = [lines[start]]
    for line in lines[start + 1:]:
        current = len(line) - len(line.lstrip())
        if line.strip() and current < indent:
            break
        if line.strip().startswith("- name: ") and current == indent:
            break
        block.append(line)
    return "\n".join(block)


def workflows() -> list[tuple[str, str]]:
    return [
        (name, (WORKFLOWS / name).read_text(encoding="utf-8"))
        for name in ("change-harness-enforce.yml", "verdict.yml")
    ]


class ResolveStepTests(unittest.TestCase):
    def test_a_resolve_step_exists_in_both_workflows(self) -> None:
        for name, source in workflows():
            with self.subTest(workflow=name):
                step = step_block(source, RESOLVE_STEP)
                self.assertIn("id: quorum-inputs", step)

    def test_every_quorum_variable_is_read(self) -> None:
        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            for variable in QUORUM_VARIABLES:
                with self.subTest(workflow=name, variable=variable):
                    self.assertIn(f"vars.{variable}", step)

    def test_who_may_be_admitted_is_not_skipped_for_quorum_risks(self) -> None:
        """The non-quorum arm returns 0; the quorum arm must not."""

        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            with self.subTest(workflow=name):
                self.assertIn('case "$RISK" in', step)
                self.assertIn("R1|R2|R3) ;;\n            *) exit 0 ;;", step)

    def test_every_quorum_flag_is_passed(self) -> None:
        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            for flag in QUORUM_FLAGS:
                with self.subTest(workflow=name, flag=flag):
                    self.assertIn(flag, step)
            # --admission-inputs is supplied from the resolved verdict file.
            self.assertIn("admission_inputs=", step)

    def test_the_keys_directory_is_required_like_every_other_input(self) -> None:
        """Dropping it leaves trusted_evidence refusing per-attestation keys."""

        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            with self.subTest(workflow=name):
                self.assertIn(
                    'require CHANGE_HARNESS_ATTESTATION_KEYS_DIR '
                    '"$ATTESTATION_KEYS_DIR" --attestation-public-keys-dir dir',
                    step,
                )

    def test_the_file_check_refuses_both_files_and_directories(self) -> None:
        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            with self.subTest(workflow=name):
                self.assertIn('[ -f "$2" ]', step)
                self.assertIn('[ -d "$2" ]', step)

    def test_missing_inputs_fail_and_name_every_missing_variable(self) -> None:
        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            lines = step.splitlines()
            with self.subTest(workflow=name):
                self.assertIn("MISSING+=(", step)
                # Locate the missing-report and assert the exit immediately
                # follows it. A wildcard regex could reach a later `exit 1`
                # and keep passing after this refusal was turned into a skip.
                report = next(
                    index
                    for index, line in enumerate(lines)
                    if 'echo "$RISK needs a signed seat registry' in line
                )
                tail = [line.strip() for line in lines[report + 1:report + 9]]
                self.assertIn(
                    'echo "Set these repository variables',
                    "\n".join(tail),
                )
                # The last non-`fi` line of the block is the refusal itself.
                refusal = [line for line in tail if line and line != "fi"][-1]
                self.assertEqual(
                    refusal,
                    "exit 1",
                    f"the missing-input report must end in `exit 1`, got {refusal!r}",
                )
                # A run that reaches the quorum arm without a seat count is told
                # so in the same report, not on the next attempt.
                self.assertIn('echo "Also set CHANGE_HARNESS_REQUIRED_SEATS', step)
                self.assertIn("refusing to invent a quorum size", step)


    def test_registry_key_digest_is_computed_from_the_checked_file(self) -> None:
        """A second variable could silently disagree with the key verified."""

        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            with self.subTest(workflow=name):
                self.assertIn("sha256sum", step)
                self.assertRegex(
                    step,
                    r'--seat-registry-public-key-digest "sha256:\$\(sha256sum "\$SEAT_REGISTRY_PUBLIC_KEY"',
                )

    def test_the_subject_is_read_from_the_api_not_the_event(self) -> None:
        """The verdict's subject must be the run's, not the event's claim.

        The privileged job is boundary-checked not to read base/head out of the
        workflow_run payload; ``pull/heads/<n>`` is what the server fetched and
        ``^`` is the parent the run was dispatched against. Both reads are
        refused when they come back empty, so a verdict is never bound to an
        unresolvable subject.
        """

        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            with self.subTest(workflow=name):
                self.assertIn('SUBJECT_HEAD=$(gh api "repos/$GITHUB_REPOSITORY/commits/pull/heads/', step)
                self.assertIn('SUBJECT_BASE=$(gh api "repos/$GITHUB_REPOSITORY/commits/${SUBJECT_HEAD}^"', step)
                self.assertNotIn("workflow_run.pull_requests[0].head.sha", step)
                self.assertNotIn("workflow_run.pull_requests[0].base.sha", step)
                self.assertIn("refusing to build a verdict for an unknown subject", step)
                self.assertIn("refusing to invent a quorum size", step)

    def test_the_verdict_step_runs_where_attestations_are_not_already_a_verdict(self) -> None:
        """A deployment may publish the verdict itself; then nothing is rebuilt."""

        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            with self.subTest(workflow=name):
                self.assertIn("check_admission_inputs.py", step)
                self.assertIn("'\"schema\": *\"change-harness/admission-inputs/v0.1\"'", step)


class EvidenceStepTests(unittest.TestCase):
    def test_evidence_step_expands_the_resolved_arguments(self) -> None:
        for name, source in workflows():
            with self.subTest(workflow=name):
                self.assertIn('"${ADMISSION_ARGS[@]}"', source)
                evidence = step_block(source, "Recompute trusted evidence")
                # Declared unconditionally: `set -u` aborts on an unset array,
                # and the R1 arm is not the only path through this step.
                self.assertIn("ADMISSION_ARGS=()", evidence)
                # The quorum flags ride in the same array, built only by the
                # resolve step's validated output.
                self.assertIn("steps.quorum-inputs.outputs.quorum_args", evidence)

    def test_no_risk_passes_an_empty_admission_path(self) -> None:
        """An empty string is a path, not "absent"; it must never be passed."""

        for name, source in workflows():
            with self.subTest(workflow=name):
                code = "\n".join(
                    line
                    for line in source.splitlines()
                    if not line.lstrip().startswith("#")
                )
                self.assertNotIn('--admission-inputs ""', code)


class ConsumerRenderingTests(unittest.TestCase):
    def test_the_rendered_caller_documents_every_quorum_variable(self) -> None:
        """A bootstrapped consumer must learn where to put the values."""

        import sys

        sys.path.insert(0, str(REPO / "scripts"))
        import consumer_init  # noqa: E402

        text = "\n".join(consumer_init._quorum_caller_comment())
        for variable in QUORUM_VARIABLES:
            self.assertIn(variable, text)


if __name__ == "__main__":
    unittest.main()
