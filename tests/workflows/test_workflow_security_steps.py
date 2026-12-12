from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
CI = REPO / ".github" / "workflows" / "ci.yml"
ADMISSION_WORKFLOWS = {
    "verdict": REPO / ".github" / "workflows" / "verdict.yml",
    "enforce": REPO / ".github" / "workflows" / "change-harness-enforce.yml",
}
# Both live admission workflows use the opt-in CHANGE_HARNESS_AUTHOR_OVERLAY
# switch and bind the subject tree/policy.
OVERLAY_WORKFLOWS = ADMISSION_WORKFLOWS
ADMISSION_STEP = "- name: Resolve admission quorum inputs"
ADMISSION_STEP_END = "- name: Recompute trusted evidence"


def admission_step(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index(ADMISSION_STEP)
    end = text.index(ADMISSION_STEP_END, start)
    return text[start:end]


class WorkflowSecurityStepsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ci = CI.read_text(encoding="utf-8")

    def test_actionlint_is_pinned(self) -> None:
        self.assertIn("actionlint_1.7.12_linux_amd64.tar.gz", self.ci)
        self.assertIn(
            "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8",
            self.ci,
        )
        self.assertIn("-ignore 'property \"workflow_(sha|repository)\" is not defined'", self.ci)

    def test_gitleaks_is_pinned(self) -> None:
        self.assertIn("gitleaks_8.30.1_linux_x64.tar.gz", self.ci)
        self.assertIn(
            "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
            self.ci,
        )
        self.assertIn("--config .gitleaks.toml", self.ci)

    def test_zizmor_is_advisory_and_binary_pinned(self) -> None:
        self.assertIn("zizmor-x86_64-unknown-linux-gnu.tar.gz", self.ci)
        self.assertIn(
            "3e6a301c7a820a2501915f5a9de8c0486da82bdec7965f068477538a98743d43",
            self.ci,
        )
        self.assertIn("--min-severity high", self.ci)
        self.assertIn("zizmor.sarif", self.ci)

    def test_policy_and_supply_chain_checks_are_wired(self) -> None:
        for token in (
            "integration_readiness.py --root . --fail-on-workflow",
            "tools/opa_shadow.py",
            "opa\" test policies/parity",
            "regal\" lint policies/parity",
            "conftest\" test spec/admission/conformance/policy/conftest/r0.json",
            "tools/supply_chain_audit.py",
        ):
            self.assertIn(token, self.ci)


class AttestationStepTests(unittest.TestCase):
    def test_pr_job_never_gets_attestation_write(self) -> None:
        text = CI.read_text(encoding="utf-8")
        self.assertNotIn("id-token: write", text)
        self.assertNotIn("attestations: write", text)
        self.assertNotIn("attest-sbom", text)


class HardenRunnerTests(unittest.TestCase):
    def test_harden_runner_is_deferred_due_to_org_action_policy(self) -> None:
        text = CI.read_text(encoding="utf-8")
        self.assertNotIn("step-security/harden-runner", text)


OVERLAY_START = "AUTHOR_OVERLAY_ENABLED=false"
OVERLAY_END = "AUTHOR_ARGS=()"
_UNSET = object()


def overlay_decision_block(step: str) -> str:
    """Return only the overlay enablement logic that runs in the shell."""

    start = step.index(OVERLAY_START)
    end = step.index(OVERLAY_END, start)
    return step[start:end]


def overlay_branches(step: str) -> tuple[str, str]:
    """Split the author resolution into its enabled and disabled branches."""

    lines = step.splitlines()
    start = next(
        index
        for index, line in enumerate(lines)
        if line.strip() == 'if [ "$AUTHOR_OVERLAY_ENABLED" = "true" ]; then'
    )
    otherwise = next(
        index
        for index in range(start + 1, len(lines))
        if lines[index].strip() == "else"
    )
    return "\n".join(lines[start:otherwise]), "\n".join(lines[otherwise:])


class AdmissionAuthorOverlayTests(unittest.TestCase):
    def test_admission_steps_read_the_overlay_variable(self) -> None:
        for name, path in OVERLAY_WORKFLOWS.items():
            step = admission_step(path)
            with self.subTest(workflow=name):
                self.assertIn(
                    "CHANGE_HARNESS_AUTHOR_OVERLAY: "
                    "${{ vars.CHANGE_HARNESS_AUTHOR_OVERLAY }}",
                    step,
                )

    def test_overlay_decision_defaults_off_and_refuses_unknown_values(self) -> None:
        for name, path in OVERLAY_WORKFLOWS.items():
            step = admission_step(path)
            code = overlay_decision_block(step)
            with self.subTest(workflow=name):
                self.assertIn("AUTHOR_OVERLAY_ENABLED=false", code)
                self.assertIn('""|false|off|0)', code)
                self.assertIn("true|on|1) AUTHOR_OVERLAY_ENABLED=true", code)
                self.assertIn("must be true or false; got", code)
                self.assertIn("exit 1", code)

    def test_author_is_resolved_and_passed_only_when_enabled(self) -> None:
        for name, path in OVERLAY_WORKFLOWS.items():
            step = admission_step(path)
            code = "\n".join(
                line for line in step.splitlines() if not line.lstrip().startswith("#")
            )
            enabled, disabled = overlay_branches(code)
            with self.subTest(workflow=name):
                self.assertIn("AUTHOR_ARGS=()", code)
                self.assertIn(
                    'AUTHOR_LOGIN=$(gh api "repos/$GITHUB_REPOSITORY/pulls/'
                    '$PR_NUMBER" --jq .user.login)',
                    enabled,
                )
                self.assertIn('AUTHOR_ARGS+=(--author "github:$AUTHOR_LOGIN")', enabled)
                self.assertIn('AUTHOR_ALIAS=$(PYTHONPATH="$HARNESS/src" python3 -c', enabled)
                self.assertIn('AUTHOR_ARGS+=(--author "$AUTHOR_ALIAS")', enabled)
                self.assertIn("$GITHUB_WORKSPACE/change-harness.yaml", enabled)
                # The disabled branch must not resolve or pass an author: the
                # base path stays author-agnostic, including the alias read
                # from the main-pinned consumer config.
                self.assertNotIn("--author", disabled)
                self.assertNotIn("AUTHOR_LOGIN=$(", disabled)
                self.assertNotIn("AUTHOR_ALIAS=$(", disabled)
                self.assertIn('"${AUTHOR_ARGS[@]}" \\', step)

    def test_disabled_overlay_records_the_compensating_control(self) -> None:
        for name, path in OVERLAY_WORKFLOWS.items():
            step = admission_step(path)
            _, disabled = overlay_branches(step)
            with self.subTest(workflow=name):
                self.assertIn("::warning title=Author overlay disabled::", disabled)
                self.assertIn('>> "$GITHUB_STEP_SUMMARY"', disabled)
                self.assertIn(
                    "self-review exclusion is not enforced",
                    disabled.lower(),
                )
                self.assertIn("compensating control", disabled.lower())


    def test_both_admission_workflows_bind_tree_and_policy(self) -> None:
        for name, path in ADMISSION_WORKFLOWS.items():
            step = admission_step(path)
            with self.subTest(workflow=name):
                self.assertIn("SUBJECT_TREE=$(gh api", step)
                self.assertIn('--tree "$SUBJECT_TREE"', step)
                self.assertIn('--policy-digest "$POLICY_DIGEST"', step)

    def test_admission_steps_keep_ttl(self) -> None:
        for name, path in OVERLAY_WORKFLOWS.items():
            step = admission_step(path)
            with self.subTest(workflow=name):
                self.assertIn("GH_TOKEN: ${{ github.token }}", step)
                self.assertIn("--max-attestation-ttl-seconds 86400 \\", step)

    def test_enabled_overlay_fails_closed_when_author_is_missing(self) -> None:
        for name, path in OVERLAY_WORKFLOWS.items():
            step = admission_step(path)
            enabled, _ = overlay_branches(step)
            with self.subTest(workflow=name):
                self.assertRegex(
                    enabled,
                    r'if \[ -z "\$AUTHOR_LOGIN" \]; then\s+'
                    r'echo "[^"]*; refusing" >&2\s+exit 1\s+fi',
                )
                self.assertIn(
                    "cannot resolve the author of PR $PR_NUMBER; refusing", enabled
                )


@unittest.skipUnless(shutil.which("bash"), "bash is required for the shell test")
class AuthorOverlayShellTests(unittest.TestCase):
    """Execute the workflow's enablement logic, not a copy of it."""

    def run_decision(self, path: Path, value: object = _UNSET):
        script = (
            overlay_decision_block(admission_step(path))
            + '\nprintf "%s" "$AUTHOR_OVERLAY_ENABLED"\n'
        )
        environment = os.environ.copy()
        environment.pop("CHANGE_HARNESS_AUTHOR_OVERLAY", None)
        if value is not _UNSET:
            environment["CHANGE_HARNESS_AUTHOR_OVERLAY"] = str(value)
        return subprocess.run(
            ["bash", "-c", script],
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )

    def test_default_off_and_recognized_values(self) -> None:
        values = (
            (_UNSET, "false"),
            ("", "false"),
            ("false", "false"),
            ("FALSE", "false"),
            ("off", "false"),
            ("0", "false"),
            ("true", "true"),
            ("TRUE", "true"),
            ("on", "true"),
            ("1", "true"),
        )
        for name, path in OVERLAY_WORKFLOWS.items():
            for value, expected in values:
                with self.subTest(workflow=name, value=value):
                    completed = self.run_decision(path, value)
                    self.assertEqual(completed.returncode, 0, completed.stderr)
                    self.assertEqual(completed.stdout, expected)

    def test_unknown_value_is_refused(self) -> None:
        for name, path in OVERLAY_WORKFLOWS.items():
            for value in ("yes", "enabled", "TRUE "):
                with self.subTest(workflow=name, value=value):
                    completed = self.run_decision(path, value)
                    self.assertNotEqual(completed.returncode, 0)
                    self.assertIn("must be true or false; got", completed.stderr)


if __name__ == "__main__":
    unittest.main()
