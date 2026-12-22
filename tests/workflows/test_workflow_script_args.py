"""Resolve every workflow's ``python3`` script arguments against the script's argv.

A workflow that calls a script with a flag the script's argparse does not accept
fails only at runtime, inside a job nobody watches: the ``verdict.yml``
``--workflow`` regression made every ``verdict`` run exit 2 while the PR view
still showed the required check as "expected". This test closes that gap at the
YAML level.

The check is static and offline: no runner, no network, no secrets. Long flags
(``--name``) are validated; short flags and computed arguments are ignored.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

REPO = repo_root()
WORKFLOWS = REPO / ".github" / "workflows"
SCRIPTS = REPO / "scripts"

# Reuse the gate's own list so this guard cannot drift from what the trust
# policy pins as gate-critical.
sys.path.insert(0, str(REPO / "scripts"))

from check_trust_policy import GATE_SCRIPT_FILES  # noqa: E402

PYTHON_SCRIPT_FILES = tuple(
    path for path in GATE_SCRIPT_FILES if path.startswith("scripts/") and path.endswith(".py")
)

ABS_FLAG = re.compile(r"--[A-Za-z][A-Za-z0-9-]*")
PY_ENTRY = re.compile(r"scripts/([A-Za-z0-9_]+)\.py\b")
ADD_ARGUMENT = re.compile(r"add_argument\(\s*[\"'](--[A-Za-z][A-Za-z0-9-]*)[\"']")


def workflow_commands(path: Path) -> list[str]:
    """Return every shell command block of a workflow, without a YAML dependency.

    ``run:`` blocks are read by indentation: a ``run: |`` (or ``>``) block runs
    until the indentation returns to the key's level, an inline ``run: cmd`` is a
    single line. Only what a shell would receive is returned.
    """

    commands: list[str] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    index = 0
    while index < len(lines):
        match = re.match(r"^(\s*)run:\s*(.*)$", lines[index])
        if not match:
            index += 1
            continue
        indent = len(match.group(1))
        inline = match.group(2).strip()
        index += 1
        if inline not in ("|", ">", "|-", ">-", "|+", ">+"):
            if inline:
                commands.append(inline)
            continue
        block: list[str] = []
        while index < len(lines):
            body = lines[index]
            if body.strip() and (len(body) - len(body.lstrip())) <= indent:
                break
            block.append(body)
            index += 1
        commands.append("\n".join(block))
    return commands


def script_flags() -> dict[str, set[str]]:
    """Map each gate-critical ``scripts/*.py`` stem to its declared long flags.

    Scanning ``add_argument("--flag"`` covers parsers built inside ``main()``
    and parsers built by a factory alike, and never executes repository code.
    Computed option names are not picked up; none of the gate scripts use them.
    """

    flags: dict[str, set[str]] = {}
    for relative in PYTHON_SCRIPT_FILES:
        source = (REPO / relative).read_text(encoding="utf-8")
        flags[Path(relative).stem] = set(ADD_ARGUMENT.findall(source))
    return flags


def script_calls() -> list[tuple[str, str, list[str]]]:
    """Yield ``(workflow name, script stem, long flags)`` for every script call."""

    found: list[tuple[str, str, list[str]]] = []
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        for command in workflow_commands(workflow):
            for line in command.splitlines():
                match = PY_ENTRY.search(line)
                if not match:
                    continue
                flags = [word for word in ABS_FLAG.findall(line) if not word.startswith("---")]
                found.append((workflow.name, match.group(1), flags))
    return found


class WorkflowScriptArgsTests(unittest.TestCase):
    def test_workflows_pass_only_flags_the_script_declares(self) -> None:
        declared = script_flags()
        calls = script_calls()
        self.assertTrue(calls, "no python script calls were found in .github/workflows")
        problems: list[str] = []
        for workflow, script, flags in calls:
            known = declared.get(script)
            self.assertIsNotNone(known, f"{workflow} calls scripts/{script}.py, which is not gate-critical")
            for flag in flags:
                if flag not in known:
                    problems.append(f"{workflow}: scripts/{script}.py has no {flag} argument")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_verdict_inspect_step_binds_self_run_identity(self) -> None:
        """Dropping the unknown flag is not enough: identity stays fail-closed.

        ``verdict.yml`` is directly triggered (``on: workflow_run``), not a
        reusable workflow, so there is no reusable identity to bind: the token's
        ``workflow_ref``/``job_workflow_ref`` are the workflow's own ref path.
        The inspect step must therefore select self-run mode explicitly and must
        not pass a reusable ``--reusable-sha`` (which for a self-run was
        ``github.workflow_sha`` and never matched ``job_workflow_ref``).
        """

        source = (WORKFLOWS / "verdict.yml").read_text(encoding="utf-8")
        line = next(
            line for line in source.splitlines() if "scripts/inspect_artifact.py" in line
        )
        words = line.split()
        self.assertNotIn("--workflow", words)
        for flag in ("--repo", "--ref", "--run-id", "--caller-workflow", "--self-run"):
            self.assertIn(flag, words, f"verdict.yml inspect step is missing {flag}")
        for flag in ("--reusable-repo", "--reusable-workflow", "--reusable-sha"):
            self.assertNotIn(flag, words, f"verdict.yml inspect step must not pass {flag}")

    def test_verdict_inspect_step_binds_the_audited_run_not_itself(self) -> None:
        """Verdict proves its own identity and *checks* the audited run.

        Regression for the 2026-11-27 outage: the step verified its own OIDC
        token against the audited run's identity (`--run-id` = the audited run,
        `--ref` = the audited branch, `--caller-workflow` = `evidence.yml`). No
        token a verdict job can obtain satisfies that, so every verdict run
        failed with `OIDC repository/ref/event mismatch` regardless of the
        artifact. The token now names this job, and the link to the audited run
        is asserted separately from the bundle's recorded claims.
        """

        source = (WORKFLOWS / "verdict.yml").read_text(encoding="utf-8")
        line = next(
            line for line in source.splitlines() if "scripts/inspect_artifact.py" in line
        )
        # Expressions contain spaces, so split on the flags themselves.
        segments = re.split(r"\s+(?=--)", line)
        flags = {}
        for segment in segments:
            parts = segment.split(None, 1)
            if len(parts) == 2 and parts[0].startswith("--"):
                flags[parts[0]] = parts[1].strip()
        self.assertIn("github.run_id", flags.get("--run-id", ""), "the token is this job's")
        self.assertNotIn("workflow_run.id", flags.get("--run-id", ""))
        self.assertEqual(flags.get("--caller-workflow"), "verdict.yml")
        self.assertNotIn("github.event.workflow_run", flags.get("--ref", "refs/heads/main"))
        self.assertIn("workflow_run.id", flags.get("--audited-run-id", ""))
        self.assertIn("refs/pull/", flags.get("--audited-ref", ""))
        self.assertIn("pull_requests[0].number", flags.get("--audited-ref", ""))
        self.assertEqual(flags.get("--audited-workflow"), "evidence.yml")

    def test_every_harness_checkout_fetches_history(self) -> None:
        """Every checkout of the harness repo must be a full clone."""

        source = (WORKFLOWS / "change-harness-enforce.yml").read_text(encoding="utf-8")
        blocks = source.split("- uses: actions/checkout")[1:]
        harness_blocks = [b for b in blocks if "path: .change-harness-runtime" in b]
        self.assertTrue(harness_blocks)
        for block in harness_blocks:
            step = block.split("- name:", 1)[0]
            self.assertIn("fetch-depth: 0", step,
                          "harness checkout is shallow; reuse.ref ancestry cannot be proven")

    def test_enforce_reuse_sha_reads_the_harness_history(self) -> None:
        """A pin move must not be judged by the consumer's git history.

        Regression for the preview.6 repin: the reuse-sha check ran with
        ``--git-dir .`` (the consumer checkout), which has no harness commits,
        so every PR failed the reuse-sha check after the pin move. The
        harness checkout must carry full history and be the git-dir.
        """

        source = (WORKFLOWS / "change-harness-enforce.yml").read_text(encoding="utf-8")
        check_at = source.find("--git-dir .change-harness-runtime")
        self.assertNotEqual(check_at, -1, "reuse-sha check must read the harness checkout")
        harness_at = source.rfind("path: .change-harness-runtime", 0, check_at)
        self.assertNotEqual(harness_at, -1, "no harness checkout before the reuse-sha check")
        checkout_block = source[max(0, harness_at - 700) : check_at]
        self.assertIn("fetch-depth: 0", checkout_block,
                      "the harness checkout must fetch history for the ancestry check")

    def test_enforce_inspect_step_binds_caller_and_reusable_identity(self) -> None:
        """The reusable caller path must keep its two-sided binding."""

        source = (WORKFLOWS / "change-harness-enforce.yml").read_text(encoding="utf-8")
        line = next(
            line for line in source.splitlines() if "scripts/inspect_artifact.py" in line
        )
        words = line.split()
        self.assertNotIn("--self-run", words)
        for flag in (
            "--repo",
            "--ref",
            "--run-id",
            "--caller-workflow",
            "--reusable-repo",
            "--reusable-workflow",
            "--reusable-sha",
        ):
            self.assertIn(flag, words, f"enforce inspect step is missing {flag}")


if __name__ == "__main__":
    unittest.main()
