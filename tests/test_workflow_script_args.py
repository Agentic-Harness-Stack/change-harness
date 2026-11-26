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

REPO = Path(__file__).resolve().parents[1]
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

    def test_verdict_inspect_step_binds_caller_and_reusable_identity(self) -> None:
        """Dropping the unknown flag is not enough: identity stays fail-closed.

        ``inspect_artifact.inspect()`` refuses an OIDC token that has no
        caller/reusable identity, so the fix must pass the vocabulary
        ``gate/github/verify_oidc.mjs`` binds, not merely remove ``--workflow``.
        """

        source = (WORKFLOWS / "verdict.yml").read_text(encoding="utf-8")
        line = next(
            line for line in source.splitlines() if "scripts/inspect_artifact.py" in line
        )
        words = line.split()
        self.assertNotIn("--workflow", words)
        for flag in (
            "--repo",
            "--ref",
            "--run-id",
            "--caller-workflow",
            "--reusable-repo",
            "--reusable-workflow",
            "--reusable-sha",
        ):
            self.assertIn(flag, words, f"verdict.yml inspect step is missing {flag}")

    def test_verdict_inspect_resolves_reusable_sha_from_checked_out_commit(self) -> None:
        """The reusable sha must be verdict.yml's own commit, not the event sha.

        ``gate/github/verify_oidc.mjs`` compares ``--reusable-sha`` with the tail
        of the OIDC ``job_workflow_ref``/``job_workflow_sha``, which name the
        commit that holds this workflow file on main. Under ``workflow_run``,
        ``github.workflow_sha`` is the sha of the triggering event instead, so
        binding to it makes every run fail closed with
        "OIDC reusable job_workflow_ref sha mismatch" (#297 follow-up).
        The step checks out ``ref: main``, so the resolved ``HEAD`` is the only
        correct source and it must come from the checkout, not from the API.
        """

        source = (WORKFLOWS / "verdict.yml").read_text(encoding="utf-8")
        line = next(
            line for line in source.splitlines() if "scripts/inspect_artifact.py" in line
        )
        self.assertNotIn(
            "github.workflow_sha",
            source,
            "github.workflow_sha is the triggering event sha under workflow_run, "
            "not verdict.yml's commit; it cannot bind the OIDC reusable claim",
        )
        match = re.search(r"--reusable-sha\s+(\S+)", line)
        self.assertIsNotNone(match, "verdict.yml inspect step is missing --reusable-sha")
        value = match.group(1)
        self.assertNotIn(
            "github.", value, f"--reusable-sha must not take a GitHub expression: {value}"
        )
        self.assertRegex(
            value,
            r"^\"?\$\{?[A-Za-z_][A-Za-z0-9_]*\}?\"?$",
            f"--reusable-sha should use a shell variable resolved in the step: {value}",
        )
        self.assertIn(
            "git rev-parse HEAD",
            source,
            "the step must resolve the checked-out main commit with `git rev-parse HEAD`",
        )


if __name__ == "__main__":
    unittest.main()
