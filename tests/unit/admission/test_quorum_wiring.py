"""The R1 quorum inputs are wired, or the change fails closed naming them.

Before this, ``scripts/trusted_evidence.py`` offered eight quorum flags
(``--seat-registry`` and friends) that no workflow passed. Every R1+ change was
therefore rejected with ``admission quorum inputs are required for this risk
class`` no matter what the deployment configured - LegacyPilot's five non-C0 PRs were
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

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import unittest
from pathlib import Path

REPO = repo_root()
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
    for line in lines[start + 1 :]:
        current = len(line) - len(line.lstrip())
        if line.strip() and current < indent:
            break
        if line.strip().startswith("- name: ") and current == indent:
            break
        block.append(line)
    return "\n".join(block)


def strip_comments(text: str) -> str:
    """Drop whole-line and trailing ``#`` comments.

    A literal left in a comment must not satisfy an assertion: the workflow
    being guarded only runs the code, so the comment is not part of the
    contract. Without this, deleting a flag and leaving ``# --flag`` behind
    (or moving the literal into a comment) kept the guard green.
    """

    # ``splitlines`` also splits on bare ``\r``, which would shred a CRLF
    # workflow line; normalize first so a trailing comment never leaves a
    # stray carriage return that defeats a ``$`` anchor.
    out = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        if line.lstrip().startswith("#"):
            continue
        out.append(line.split(" #", 1)[0])
    return "\n".join(out)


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
                    "require CHANGE_HARNESS_ATTESTATION_KEYS_DIR "
                    '"$ATTESTATION_KEYS_DIR" --attestation-public-keys-dir dir',
                    step,
                )

    def test_the_file_check_refuses_both_files_and_directories(self) -> None:
        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            with self.subTest(workflow=name):
                self.assertIn('[ -f "$2" ]', step)
                self.assertIn('[ -d "$2" ]', step)

    def test_each_single_variable_refusal_exits_one(self) -> None:
        """A refused path must stop the step, not fall through to append.

        Without this, flipping the ``-f`` branch's ``exit 1`` to ``exit 0``
        left the step running with a path that does not exist, and the flag
        was appended as if it had been checked.
        """

        for name, source in workflows():
            step = strip_comments(step_block(source, RESOLVE_STEP))
            lines = step.splitlines()
            for marker in ('-f "$2"', '-d "$2"'):
                with self.subTest(workflow=name, marker=marker):
                    index = next(
                        (k for k, line in enumerate(lines) if marker in line),
                        None,
                    )
                    self.assertIsNotNone(index, f"no {marker} refusal found")
                    tail = [line.strip() for line in lines[index + 1 : index + 4]]
                    self.assertIn(
                        "exit 1",
                        tail,
                        f"the {marker} refusal must exit 1",
                    )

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
                tail = [line.strip() for line in lines[report + 1 : report + 9]]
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
        workflow_run payload. The head is the `PR_HEAD_SHA` that "Resolve PR
        authorization" read from `/pulls/<n>` and cross-checked against the
        evidence; the base is the PR base (`$BASE`) that trusted_evidence also
        verifies. Neither is taken from the event.
        """

        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            code = "\n".join(
                line for line in step.splitlines() if not line.lstrip().startswith("#")
            )
            with self.subTest(workflow=name):
                self.assertIn('SUBJECT_HEAD="$PR_HEAD_SHA"', code)
                self.assertIn('SUBJECT_BASE="$BASE"', code)
                self.assertNotIn("workflow_run.pull_requests[0].head.sha", code)
                self.assertNotIn("workflow_run.pull_requests[0].base.sha", code)
                self.assertIn("refusing to invent a quorum size", code)

    def test_the_verdict_step_runs_where_attestations_are_not_already_a_verdict(self) -> None:
        """A deployment may publish the verdict itself; then nothing is rebuilt."""

        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            with self.subTest(workflow=name):
                self.assertIn("check_admission_inputs.py", step)
                self.assertIn('\'"schema": *"change-harness/admission-inputs/v0.1"\'', step)


class EvidenceStepTests(unittest.TestCase):
    def test_evidence_step_expands_the_resolved_arguments(self) -> None:
        for name, source in workflows():
            with self.subTest(workflow=name):
                code = strip_comments(source)
                self.assertIn('"${ADMISSION_ARGS[@]}"', code)
                evidence = strip_comments(step_block(source, "Recompute trusted evidence"))
                # Declared unconditionally: `set -u` aborts on an unset array,
                # and the R1 arm is not the only path through this step.
                # Exact empty array, not a prefix: `ADMISSION_ARGS=(--x)` would
                # start with the same text and pass a substring check.
                self.assertRegex(evidence, r"(?m)^\s*ADMISSION_ARGS=\(\)\s*$")
                # The quorum flags ride in the same array, built only by the
                # resolve step's validated output.
                self.assertIn(
                    "steps.quorum-inputs.outputs.quorum_args", evidence
                )
                # The verdict produced by the resolve step is handed to
                # trusted_evidence.py only through the guarded array append;
                # an empty/skipped output must never become a path argument.
                self.assertIn(
                    "QUORUM_ADMISSION_INPUTS: ${{ steps.quorum-inputs.outputs.admission_inputs }}",
                    evidence,
                )
                self.assertIn(
                    'ADMISSION_ARGS+=(--admission-inputs "$QUORUM_ADMISSION_INPUTS")',
                    evidence,
                )
                self.assertIn(
                    'if [ -z "${QUORUM_ADMISSION_INPUTS:-}" ]; then',
                    evidence,
                )
                self.assertIn('if [ ! -f "$QUORUM_ADMISSION_INPUTS" ]; then', evidence)
                self.assertNotIn(
                    '--admission-inputs "${{ steps.quorum-inputs.outputs.admission_inputs }}"',
                    evidence,
                )

    def test_no_risk_passes_an_empty_admission_path(self) -> None:
        """An empty string is a path, not "absent"; it must never be passed."""

        for name, source in workflows():
            with self.subTest(workflow=name):
                code = "\n".join(
                    line for line in source.splitlines() if not line.lstrip().startswith("#")
                )
                self.assertNotIn('--admission-inputs ""', code)

    def test_a_non_quorum_risk_builds_no_admission_arguments_at_all(self) -> None:
        """The R0/C0 short-circuit must leave the array empty, not fill it later.

        Guarding on `--admission-inputs ""` alone misses the case where a
        non-quorum risk still assembles a non-empty flag list: the gate would
        then judge a change against quorum inputs it was never classified for.

        The check runs over the `case "$RISK" ... esac` region rather than a
        single literal line, so reformatting the arm (indentation, `*) ;;`
        followed by a separate `exit 0`) changes the code being tested, not the
        error the test reports.
        """

        for name, source in workflows():
            step = step_block(source, RESOLVE_STEP)
            code = "\n".join(
                line for line in step.splitlines() if not line.lstrip().startswith("#")
            )
            with self.subTest(workflow=name):
                start = code.find('case "$RISK" in')
                self.assertGreaterEqual(start, 0, "no risk dispatch in the resolve step")
                end = code.find("esac", start)
                self.assertGreater(end, start, "the risk dispatch has no esac")
                region = code[start : end + len("esac")]

                # The non-quorum arm must exit, and it must exit before any
                # argument is appended: a risk change classified below R1 must
                # never be judged against quorum inputs it was not classified for.
                self.assertIn("exit 0", region, "the non-quorum arm does not exit")
                self.assertNotIn(
                    "QUORUM_ARGS+=",
                    region,
                    "a non-quorum risk appends admission arguments inside the risk dispatch",
                )

                # Appends may only appear after the dispatch, where only the
                # quorum arms have reached.
                after = code[end:]
                self.assertIn("QUORUM_ARGS+=", after, "no flag was ever added")


class SubjectBindingTests(unittest.TestCase):
    """One run must attest one head, and merge that same head.

    Bishop's review found `--head` taking `PR_HEAD_SHA` (from /pulls/<n>) while the
    admission inputs took a second, independently read `SUBJECT_HEAD` (from
    commits/pull/heads/<n>). A force-push between the two reads would attest one
    commit and merge another.
    """

    def test_the_subject_head_is_the_one_read_that_was_cross_checked(self) -> None:
        for name, source in workflows():
            with self.subTest(workflow=name):
                step = step_block(source, RESOLVE_STEP)
                code = "\n".join(
                    line for line in step.splitlines() if not line.lstrip().startswith("#")
                )
                self.assertIn('SUBJECT_HEAD="$PR_HEAD_SHA"', code)
                # A second API read of the same fact is what must not come back.
                self.assertNotIn("commits/pull/heads/", code)

    def test_both_consumers_receive_the_same_head(self) -> None:
        for name, source in workflows():
            with self.subTest(workflow=name):
                resolve_code = strip_comments(step_block(source, RESOLVE_STEP))
                evidence = strip_comments(step_block(source, "Recompute trusted evidence"))
                # admission inputs are built from SUBJECT_HEAD...
                self.assertIn('--head "$SUBJECT_HEAD"', resolve_code)
                # ...and the evidence is judged against PR_HEAD_SHA. Since
                # SUBJECT_HEAD is now defined as PR_HEAD_SHA, these are one value.
                self.assertIn('--head "$PR_HEAD_SHA"', evidence)
                self.assertIn('SUBJECT_HEAD="$PR_HEAD_SHA"', resolve_code)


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
