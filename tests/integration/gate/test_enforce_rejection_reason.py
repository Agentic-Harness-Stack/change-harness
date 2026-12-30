"""A rejected change must report *why*, not a signer's file-not-found.

The enforce workflow computes evidence in one step and signs/consumes it in the
next. A rejection only leaves ``report.json`` (the reason); ``evidence.json``
is never written. The "Sign, consume, verify" step used to sign
``$RUNNER_TEMP/evidence.json`` unconditionally, so the signer failed on a
missing file and the real rejection never reached the PR.

Measured on LegacyPilot #291 (enforce run 47389860612)::

    Using payload from: /home/runner/work/_temp/evidence.json
    Error: signing /home/runner/work/_temp/evidence.json: getting payload:
    open /home/runner/work/_temp/evidence.json: no such file or directory
    ##[error]Process completed with exit code 1.

The check the App posts is therefore red with no reason, and every consumer PR
stays blocked. These tests run the workflow's own status gate and its pre-sign
guard under bash, excerpted from the YAML so they cannot drift from the file
that runs on a runner. Each excerpt runs behind ``set -euo pipefail`` exactly
as GitHub runs a ``run:`` step.

A refusal may either name the reason directly or publish the report it already
has (``check_run.mjs --report``); both are asserted by ``assert_refused_with``.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "change-harness-enforce.yml"

# The reason the evidence script writes into report.json when it rejects.
REASON = "trusted tests collected 3 but 4 were expected"
REJECTION_REPORT = {
    "schema": "change-harness/verify-report/v0.1",
    "conclusion": "failure",
    "verdict": "FAIL",
    "verification": {
        "scope": "trusted-verifier",
        "structural_ok": False,
        "signatures_verified": False,
        "errors": [REASON],
    },
    "consumption": {"checked": False, "state": "NOT_CHECKED", "consumed": False},
    "authorizes_merge": False,
}

# Stands in for the two `jq -r` reads the workflow makes: a field lookup
# (`.conclusion // empty`) and the rejection reasons
# (`.verification.errors[]? // empty`). Strings print raw as real jq -r does,
# an absent or unreachable field prints nothing, and a failed parse exits
# non-zero. The callers decide whether that is fatal (report_conclusion is
# read under `set -e`) or ignored (`|| true`, as around the reasons read).
JQ_SHIM = """#!/bin/sh
if [ "$1" = "-r" ]; then
  python3 - "$2" "$3" <<'PY'
import json, sys
expr, path = sys.argv[1], sys.argv[2]
try:
    report = json.load(open(path, encoding="utf-8"))
except Exception:
    sys.exit(2)
if expr == ".conclusion // empty":
    value = report.get("conclusion")
    if value is not None:
        print(value)
elif expr == ".verification.errors[]? // empty":
    for error in report.get("verification", {}).get("errors") or []:
        print(error)
else:
    sys.exit(f"jq shim: unsupported filter {expr!r}")
PY
  exit $?
fi
exit 1
"""


def tool_shim_dir(directory: Path, tools: dict[str, str]) -> str:
    """Write executable shims into ``directory`` and return its POSIX path."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, body in tools.items():
        target = directory / name
        target.write_text(body, encoding="utf-8", newline="\n")
        target.chmod(0o755)
    return str(directory)


def posix_path(path: Path) -> str:
    """``path`` in the form this host's shell actually accepts.

    Two conventions exist. msys/Cygwin map ``C:\\x`` to ``/c/x``; the
    w64devkit sh used on this development host understands ``C:/x`` and
    rejects ``/c/x`` outright. Assuming the wrong one makes every guard that
    *does* read a real file fail as if the file were missing - which is
    exactly the failure this module exists to catch, so it must not be
    hard-coded. Probe once and cache.
    """
    return _posix_form(str(path))


@functools.lru_cache(maxsize=1)
def _drive_style() -> str:
    """'slash' for /c/x, 'native' for C:/x, decided by asking the shell."""
    shell = bash()
    probe = Path(tempfile.mkdtemp())
    sample = probe / "probe.txt"
    sample.write_text("ok", encoding="utf-8")
    native = str(sample).replace("\\", "/")
    slashed = "/" + native[0].lower() + native[2:]
    for style, candidate in (("slash", slashed), ("native", native)):
        result = subprocess.run(
            [shell, "-c", 'cat "%s" 2>/dev/null' % candidate],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            shutil.rmtree(probe, ignore_errors=True)
            return style
    shutil.rmtree(probe, ignore_errors=True)
    return "native"


@functools.lru_cache(maxsize=256)
def _posix_form(path_text: str) -> str:
    text = path_text
    if not re.match(r"^[A-Za-z]:", text):
        return text.replace("\\", "/")
    native = text.replace("\\", "/")
    if _drive_style() == "native":
        return native
    return "/" + native[0].lower() + native[2:]


def bash() -> str:
    """A bash or POSIX sh we can run a workflow excerpt under.

    Linux CI has ``bash``; the Windows development host used here ships only
    dash as ``sh``, and a skipped guard is no guard at all (lesson #90).
    """
    for name in ("bash", "sh"):
        found = shutil.which(name)
        if found:
            return found
    raise unittest.SkipTest("no bash/sh on PATH; the workflow shells are untested here")


def _workflow_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _run_block(name: str) -> str:
    """The shell of the step called ``name``, dedented and runnable.

    Read by indentation rather than by a YAML parser: a ``run: |`` block ends
    where the indentation returns to the key's level. Either a full workflow or
    a single job's step list is accepted, so a job excerpt can be tested alone.
    """
    lines = _workflow_text().splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"^(\s*)- name:\s*(.*?)\s*$", line)
        if not match or match.group(2).strip("\"'") != name:
            continue
        step_indent = len(match.group(1))
        run_index = None
        run_indent = None
        for offset in range(index + 1, len(lines)):
            current = lines[offset]
            stripped = current.strip()
            if stripped and (len(current) - len(current.lstrip())) <= step_indent:
                break
            run_match = re.match(r"^(\s*)run:\s*[|>][-+]?\s*$", current)
            if run_match:
                run_index = offset
                run_indent = len(run_match.group(1))
                break
        if run_index is None:
            raise AssertionError(f"step {name!r} has no block run: in {WORKFLOW}")
        body: list[str] = []
        for current in lines[run_index + 1 :]:
            if not current.strip():
                body.append("")
                continue
            indent = len(current) - len(current.lstrip())
            if indent <= run_indent:
                break
            body.append(current[run_indent + 2 :])
        return "\n".join(body).rstrip() + "\n"
    raise AssertionError(f"step {name!r} not found in {WORKFLOW}")


def _status_gate(text: str) -> str:
    """The bash between `report_conclusion=none` and the closing `esac`."""
    match = re.search(
        r"^(?P<indent>\s*)report_conclusion=none\n(?P<body>.*?\n)(?P=indent)esac\n",
        text,
        re.S | re.M,
    )
    if match is None:
        raise AssertionError("status gate not found in the evidence step")
    indent = match.group("indent")
    body = "report_conclusion=none\n" + match.group("body") + "esac\n"
    return (
        "\n".join(
            line[len(indent) :] if line.startswith(indent) else line for line in body.splitlines()
        )
        + "\n"
    )


def _step_lines(name: str) -> list[str]:
    """The lines of the step called ``name``: from its ``- name:`` to the next.

    Same indentation rule as ``_run_block``: a step ends where the indentation
    returns to the level of the ``- name:`` bullet. This reaches the keys a
    step carries outside its ``run:`` body — ``env:`` and an upload's
    ``if-no-files-found:`` — which reading the whole file cannot do, because
    the merge job sets the same variables and would hide a missing one.
    """
    lines = _workflow_text().splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"^(\s*)- name:\s*(.*?)\s*$", line)
        if not match or match.group(2).strip("\"'") != name:
            continue
        step_indent = len(match.group(1))
        end = len(lines)
        for offset in range(index + 1, len(lines)):
            current = lines[offset]
            if current.strip() and (len(current) - len(current.lstrip())) <= step_indent:
                end = offset
                break
        return lines[index:end]
    raise AssertionError(f"no step named {name!r} in {WORKFLOW}")


def _step_env(name: str) -> str:
    """The ``env:`` keys a step declares, as one string to assert on."""
    body = _step_lines(name)
    start = next(
        (i for i, line in enumerate(body) if line.strip() == "env:"), None
    )
    if start is None:
        raise AssertionError(f"step {name!r} declares no env:")
    indent = len(body[start]) - len(body[start].lstrip())
    keys: list[str] = []
    for line in body[start + 1 :]:
        # A comment is not a key. The step's comments name the very variables
        # asserted on ("without GH_APP_ID ..."), so counting them let the
        # assertion pass on prose while the env block was empty — measured:
        # deleting all three keys still left this green.
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if (len(line) - len(line.lstrip())) <= indent:
            break
        match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*):", line)
        if not match:
            continue
        # A key with an empty value is the same as no key: GitHub resolves an
        # unset secret to "", and check_run.mjs treats "" as missing. Asserting
        # only on the name let ``GH_APP_ID: ""`` pass as present.
        value = line.split(":", 1)[1].strip().strip("\"'")
        if not value or value == "${{ }}":
            raise AssertionError(
                f"step {name!r} declares {match.group(1)} with an empty value; "
                "an unset secret is indistinguishable from a missing key"
            )
        keys.append(match.group(1))
    return "\n".join(keys)


def _upload_with(artifact: str, key: str) -> str | None:
    """A scalar key on the ``upload-artifact`` step that publishes ``artifact``."""
    block = _upload_block(artifact)
    for line in block:
        match = re.match(rf"^\s*{re.escape(key)}:\s*(\S+)\s*$", line)
        if match:
            return match.group(1)
    return None


def _upload_setting(artifact: str, key: str) -> str | None:
    """A step-level key (e.g. ``if``) on the upload that publishes ``artifact``.

    Unlike ``_upload_with`` this matches step-level keys only: an ``if:`` nested
    inside ``with:`` is not a condition and must not be mistaken for one.
    """
    block = _upload_block(artifact)
    header = next(i for i, line in enumerate(block) if "actions/upload-artifact" in line)
    indent = len(block[header]) - len(block[header].lstrip())
    for line in block[header + 1 :]:
        if not line.strip():
            continue
        if (len(line) - len(line.lstrip())) <= indent:
            break
        match = re.match(rf"^\s*{re.escape(key)}:\s*(.+?)\s*$", line)
        if match:
            return match.group(1).strip("\"'")
    return None


def _upload_block(artifact: str) -> list[str]:
    """The lines of the ``upload-artifact`` step that publishes ``artifact``."""
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in _workflow_text().splitlines():
        if re.match(r"^\s*- (uses|name):", line):
            current = [line]
            blocks.append(current)
        elif current is not None:
            current.append(line)
    for block in blocks:
        if not any("actions/upload-artifact" in line for line in block):
            continue
        if not any(re.match(rf"^\s*name:\s*{re.escape(artifact)}\s*$", line) for line in block):
            continue
        return block
    raise AssertionError(f"no upload-artifact step publishes {artifact!r}")


def _guard(text: str) -> str:
    """The pre-sign guard: from the evidence.json check to its `exit 1`."""
    marker = 'if [ ! -f "$RUNNER_TEMP/evidence.json" ]; then'
    index = text.find(marker)
    start = text.rfind("\n", 0, index) + 1 if index >= 0 else -1
    if start < 0 or text[start:index].strip():
        raise AssertionError(
            "the Sign step has no evidence.json guard; a rejected change would "
            "be signed from a file that does not exist"
        )
    end = text.find("\nfi\n", start)
    if end < 0:
        raise AssertionError("the evidence.json guard has no closing fi")
    return text[start : end + len("\nfi\n")]


def _permit_guard(text: str) -> str:
    """The decision perimeter around permit_issue.py.

    Both actions follow the same rule: a failed permit_issue.py, or a
    successful run that wrote no permit, refuses the step and says so. Each is
    checked below the surrounding ``APP_ARGS=()`` setup, which bash supports
    and dash does not.
    """
    start = text.find("if ! python3 .change-harness-runtime/scripts/permit_issue.py")
    if start < 0:
        raise AssertionError("permit_issue.py runs without a success check")
    # `false` accepts arguments, so the run survives an empty array under a
    # non-bash sh just as the real permit_issue.py would under bash.
    # Three guards in a row: permit_issue.py failed, it wrote no permit.json,
    # and the permit signer produced an empty bundle. All three are the same
    # contract - a step may only consume what the step before produced.
    first = text.find("\nfi\n", start) + len("\nfi\n")
    second = text.find("\nfi\n", first) + len("\nfi\n")
    third = text.find("\nfi\n", second) + len("\nfi\n")
    if third <= second:
        raise AssertionError("the permit.bundle guard is gone from the Sign step")
    return (text[start:third]).replace('"${APP_ARGS[@]}"', '"${APP_ARGS}"')


def _permit_guard_shell(text: str) -> str:
    """permit_issue.py replaced by a failing stub, for dash-compatible runs."""
    return _permit_guard(text).replace("python3 .change-harness-runtime/scripts/permit_issue.py", "false")


def _permit_guard_passing(text: str) -> str:
    """permit_issue.py replaced by a stub that succeeds, so later guards run.

    `true` ignores the continuation arguments, so execution reaches the
    permit.json and permit.bundle checks that follow it. The cosign call that
    writes the bundle is stubbed to `true` as well: this test decides what the
    guard does with a bundle, not whether cosign can produce one.
    """
    guard = _permit_guard(text).replace("python3 .change-harness-runtime/scripts/permit_issue.py", "true")
    return re.sub(
        r"COSIGN_PASSWORD=\"\$PERMIT_PASSWORD\"[^\n]*sign-blob[^\n]*",
        "true",
        guard,
    )


class RejectionPathTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.posix_tmp = posix_path(self.tmp)
        self.shell = bash()
        self.text = _workflow_text()
        # Tool shims land here; see tool_shim_dir().
        self.shims = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.shims, True)
        self.failing_python_dir = tool_shim_dir(
            self.shims / "failing-python", {"python3": "#!/bin/sh\nexit 1\n"}
        )
        # The runner has jq; this dev host may not. Every excerpt runs verbatim,
        # against a shim that does what the real jq call in the guard does.
        self.has_jq = shutil.which("jq") is not None
        if not self.has_jq:
            self.junit_shims = tool_shim_dir(
                self.shims / "jq",
                {"jq": JQ_SHIM, "python3": self._python3_wrapper()},
            )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_shell(self, script: str, **env: str) -> subprocess.CompletedProcess[str]:
        return self._run(script, env)

    def run_workflow_excerpt(self, script: str, **env: str) -> subprocess.CompletedProcess[str]:
        """Run an excerpt with a jq on PATH, exactly as the runner has one."""
        if not self.has_jq:
            env.setdefault("PATH", f"{self.junit_shims}{os.pathsep}{os.environ['PATH']}")
        return self._run(script, env)

    def _run(self, script: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        merged = dict(os.environ)
        merged.update(env)
        return subprocess.run(
            [self.shell, "-c", script],
            capture_output=True,
            text=True,
            cwd=self.tmp,
            env=merged,
        )

    def _python3_wrapper(self) -> str:
        """A python3 that resolves this host's interpreter for POSIX sh.

        The runner's python3 is on PATH already. Windows dev hosts have none,
        so the jq shim parses JSON through the interpreter running the tests.
        """
        exe = sys.executable.replace("\\", "/")
        return f'#!/bin/sh\nexec "{exe}" "$@"\n'

    def write_report(self, payload: dict | None = REJECTION_REPORT) -> None:
        (self.tmp / "evidence.json").unlink(missing_ok=True)
        (self.tmp / "report.json").unlink(missing_ok=True)
        if payload is not None:
            (self.tmp / "report.json").write_text(json.dumps(payload), encoding="utf-8")

    def assert_refused_with(self, result: subprocess.CompletedProcess[str]) -> None:
        # Fails closed: a rejected change must not succeed the step.
        self.assertNotEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        combined = result.stdout + result.stderr
        # The real reason travels; the signer's own message does not appear
        # because no signing is attempted on this path.
        self.assertIn(REASON, combined, msg=combined)
        self.assertNotIn("no such file or directory", combined, msg=combined)

    # ------------------------------------------------------------------
    # Step A: the status gate. A rejection is now a real failure, and it
    # names the report's reason instead of handing an absent file onward.
    # ------------------------------------------------------------------

    def gate_script(self, evidence_status: int) -> str:
        gate = _status_gate(self.text).replace("$RUNNER_TEMP", str(self.tmp))
        return f"set -euo pipefail\nevidence_status={evidence_status}\n{gate}"

    def test_a_rejection_exits_nonzero_and_names_the_reason(self) -> None:
        self.write_report()
        result = self.run_workflow_excerpt(self.gate_script(1))
        self.assert_refused_with(result)

    def test_a_rejection_without_a_report_still_fails_closed(self) -> None:
        # No report and a non-zero evidence status: the previous step's own
        # "no report on failure" check should have caught it, but if it slips
        # through the gate must not report success.
        self.write_report(None)
        result = self.run_workflow_excerpt(self.gate_script(1))
        self.assertNotEqual(result.returncode, 0)

    def test_an_accepted_change_exits_zero(self) -> None:
        self.write_report(None)
        result = self.run_workflow_excerpt(self.gate_script(0))
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_a_success_reported_after_failure_is_still_refused(self) -> None:
        self.write_report({"conclusion": "success", "verification": {"errors": []}})
        result = self.run_workflow_excerpt(self.gate_script(1))
        self.assertEqual(result.returncode, 1)
        self.assertIn("claims success", result.stderr)

    # ------------------------------------------------------------------
    # Step B: the guard in front of signing. Even if step A were changed
    # back to `exit 0`, the signer must refuse to touch an absent bundle
    # and print the reason the report already holds.
    # ------------------------------------------------------------------

    def sign_guard_script(self) -> str:
        step = _run_block("Sign, consume, verify")
        return "set -euo pipefail\n" + _guard(step).replace("$RUNNER_TEMP", str(self.tmp))

    def test_the_signer_refuses_a_rejected_change_and_states_the_reason(self) -> None:
        self.write_report()
        result = self.run_workflow_excerpt(self.sign_guard_script())
        self.assert_refused_with(result)

    def test_the_signer_proceeds_when_the_evidence_bundle_exists(self) -> None:
        self.write_report()
        (self.tmp / "evidence.json").write_text('{"schema": "x"}', encoding="utf-8")
        result = self.run_workflow_excerpt(self.sign_guard_script())
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    # ------------------------------------------------------------------
    # The permit is the second artefact the chain uses unconditionally:
    # permit_issue.py writes none when it refuses, and the permit signer
    # would then die on its own file-not-found.
    # ------------------------------------------------------------------

    def test_the_permit_guard_refuses_without_a_permit(self) -> None:
        step = _run_block("Sign, consume, verify")
        # permit_issue.py is replaced by `false` so the guard's decision is
        # what runs, not the real gate.
        guard = _permit_guard_shell(step).replace("$RUNNER_TEMP", self.posix_tmp)
        result = self.run_shell('set -euo pipefail\nAPP_ARGS=""\nPOLICY_EPOCH=1\nROOT_KEY_ID=root-test\nPR=1\n' + guard)
        self.assertEqual(result.returncode, 1)
        self.assertIn("no permit was issued", result.stderr)

    def test_a_permit_that_exits_zero_without_a_file_is_refused(self) -> None:
        step = _run_block("Sign, consume, verify")
        guard = _permit_guard_shell(step).replace("if ! false", "if ! true", 1)
        guard = guard.replace("$RUNNER_TEMP", self.posix_tmp)
        (self.tmp / "permit.json").unlink(missing_ok=True)
        result = self.run_shell('set -euo pipefail\nAPP_ARGS=""\nPOLICY_EPOCH=1\nROOT_KEY_ID=root-test\nPR=1\n' + guard)
        self.assertEqual(result.returncode, 1)
        self.assertIn("wrote no permit.json", result.stderr)

    def test_an_empty_permit_bundle_is_refused(self) -> None:
        # permit_issue.py can exit 0 having written permit.json while the
        # cosign call that follows produces a zero-length bundle. The downstream
        # consumer reads that bundle as a permit; an empty file is not one.
        # This case had a production guard but no test, so removing the guard
        # left the suite green.
        step = _run_block("Sign, consume, verify")
        guard = _permit_guard_passing(step).replace("$RUNNER_TEMP", self.posix_tmp)
        (self.tmp / "permit.json").write_text('{"schema": "x"}', encoding="utf-8")
        (self.tmp / "permit.bundle").write_text("", encoding="utf-8")
        result = self.run_shell('set -euo pipefail\nAPP_ARGS=""\nPOLICY_EPOCH=1\nROOT_KEY_ID=root-test\nPR=1\n' + guard)
        self.assertEqual(result.returncode, 1, msg=result.stdout + result.stderr)
        self.assertIn("permit signature bundle is missing", result.stderr)

    def test_a_non_empty_permit_bundle_is_accepted(self) -> None:
        # Guards against the test above passing for the wrong reason: a bundle
        # with bytes in it must still get past this guard.
        step = _run_block("Sign, consume, verify")
        guard = _permit_guard_passing(step).replace("$RUNNER_TEMP", self.posix_tmp)
        (self.tmp / "permit.json").write_text('{"schema": "x"}', encoding="utf-8")
        (self.tmp / "permit.bundle").write_text("bundle-bytes", encoding="utf-8")
        result = self.run_shell('set -euo pipefail\nAPP_ARGS=""\nPOLICY_EPOCH=1\nROOT_KEY_ID=root-test\nPR=1\n' + guard)
        # The guard chain ends here; anything past this is cosign/cli territory
        # and is stubbed out by _permit_guard's slice, so a clean exit means
        # the bundle check passed.
        self.assertNotIn("permit signature bundle is missing", result.stderr)


class ArtifactManifestTests(unittest.TestCase):
    """The verdict artefact must carry exactly the files the merge job downloads.

    A refusal produces report.json and report.bundle but no evidence/permit,
    and the download step in the merge job requires all six. If the upload
    step, or the download step, still fails on "not found", the rejection is
    published but the run is red in a way that reads as a tooling fault.
    """

    def setUp(self) -> None:
        self.text = _workflow_text()

    def paths_in(self, step_marker: str, after: int = 0) -> list[str]:
        index = self.text.find(step_marker, after)
        if index < 0:
            raise AssertionError(f"{step_marker!r} not found")
        block = self.text[index : index + 2000]
        return sorted(re.findall(r"\$\{\{ runner\.temp \}\}/([A-Za-z0-9_.-]+)", block))

    def test_every_downloaded_file_is_an_uploaded_file(self) -> None:
        upload = self.paths_in(
            "name: verdict-report", self.text.find("- uses: actions/upload-artifact")
        )
        download = self.paths_in(
            "name: verdict-report", self.text.find("actions/download-artifact")
        )
        # artifacts written elsewhere in the job (signing config, key) are not
        # part of the verdict bundle and are not downloaded.
        self.assertEqual(sorted(set(download) - set(upload)), [])

    def test_the_merge_job_runs_after_a_failed_verify(self) -> None:
        # Verify fails on a rejection by design; the merge job publishes the
        # verdict, so it must not be gated on needs.verify succeeding.
        merge = self.text[self.text.find("\n  merge:\n") :]
        head = merge[: merge.find("- name:")]
        self.assertNotIn("needs.verify.result == 'success'", head)
        self.assertNotIn("needs.verify.result == \"success\"", head)
        self.assertIn("needs.verify.result != 'skipped'", head)
        self.assertIn("!cancelled()", head)
        self.assertNotIn("needs: verify\n    if: github.event.workflow_run", head)

    def test_the_rejection_publisher_carries_the_app_credentials(self) -> None:
        """Publishing the rejection *is* the step's job, so it must be able to.

        ``check_run.mjs`` exits 2 without ``GH_APP_ID`` / ``GH_INSTALLATION_ID``
        / ``GH_APP_KEY``. A publisher that carries only the signing password
        fails exactly on the path it exists for, and the reason still never
        reaches the PR. Read from the step's own ``env:`` block, not the file:
        the merge job sets these too, which would hide a missing one here.
        """
        step = _step_env("Explain the evidence rejection")
        self.assertIn("GH_APP_ID", step)
        self.assertIn("GH_INSTALLATION_ID", step)
        self.assertIn("GH_APP_KEY", step)

    def test_the_upload_still_fails_when_it_no_longer_tolerates_absence(self) -> None:
        """The verdict upload must tolerate a rejection: no evidence, no permit.

        Flipping ``if-no-files-found`` back to ``error`` turns every published
        rejection into a red run that reads as a tooling fault. Assert the
        value on the verdict-report upload specifically.
        """
        upload = _upload_with("verdict-report", "if-no-files-found")
        self.assertEqual(upload, "warn")

    def test_the_verdict_upload_runs_on_a_rejection(self) -> None:
        """A step in a job that has failed is skipped unless it says otherwise.

        ``verify`` fails on a rejection before the upload. An upload without a
        condition is implicitly ``success()``, so it would never run and the
        merge job would find no artefact - the rejection would be published to
        the log and nowhere else. The upload is how a rejection travels.
        """
        self.assertEqual(
            _upload_setting("verdict-report", "if"), "always() && !cancelled()"
        )

    def test_the_publisher_refuses_when_the_app_key_is_absent(self) -> None:
        """check_run.mjs exits 2 without a readable app key.

        Publishing is the step's only purpose, so its absence must be named
        here rather than surfaced as a generic exit 2 from a node script.
        """
        # Static, because the guard's position (before any signing call) is the
        # fact under test and running the shell here would need bash + cosign.
        lines = _step_lines("Explain the evidence rejection")
        guard = [
            i for i, line in enumerate(lines) if "adjudicator app key is missing" in line
        ]
        self.assertTrue(guard, "the publisher names no missing-key failure")
        key_check = [
            i for i, line in enumerate(lines) if "app.pem" in line and "-f" in line
        ]
        self.assertTrue(key_check, "the publisher never checks for app.pem")
        self.assertLess(key_check[0], guard[0], "the check must name the failure")


# ----------------------------------------------------------------------
# A: the rejection path is a branch, not a crash.
#
# Measured on enforce run 47350014554 (R1): step 19 was `failure` and steps
# 20/23/24 were `skipped`. The step signed `$RUNNER_TEMP/evidence.json`
# unconditionally, so `set -e` aborted inside cosign with "no such file or
# directory"; `ch verify --report-out` never ran, and the file left on disk
# was the evidence stage's rejection report, which nothing had published.
# The guard landed (#612); these tests pin the two things that made the run
# unreadable: cosign being reached on a rejection, and the reason never
# reaching the operator.
# ----------------------------------------------------------------------


def _sign_step_head(text: str) -> str:
    """The Sign step's rejection branch: evidence check to its closing `fi`.

    Synthetic on purpose. The branch is the fact under test, so the excerpt is
    built here from the *workflow's own text* rather than copied: the body is
    sliced out of the YAML, and only after the shape assertions in the tests
    below prove it still has that shape. A hand-written copy would keep passing
    after the workflow changed underneath it.
    """
    start = text.find('if [ ! -f "$RUNNER_TEMP/evidence.json" ]; then')
    if start < 0:
        raise AssertionError(
            "the Sign step has no explicit rejection branch; a rejected change "
            "would reach cosign and abort inside it"
        )
    start = text.rfind("\n", 0, start) + 1
    end = text.find("\nfi\n", start)
    if end < 0:
        raise AssertionError("the rejection branch has no closing fi")
    return text[start:end]


class RejectionBranchShapeTests(unittest.TestCase):
    """The rejection branch must precede, and replace, the signing call."""

    def setUp(self) -> None:
        self.step = _run_block("Sign, consume, verify")

    def test_the_branch_refuses_before_any_signer_runs(self) -> None:
        branch = _sign_step_head(self.step)
        self.assertLess(
            self.step.find('if [ ! -f "$RUNNER_TEMP/evidence.json" ]; then'),
            self.step.find("sign-blob"),
            "the rejection branch must come before the first sign-blob call",
        )
        # Comments may name the signer (the branch explains what it replaced).
        # An executable line may not: that would sign an absent bundle again.
        executable = [
            line
            for line in branch.splitlines()
            if not line.lstrip().startswith("#")
        ]
        self.assertNotIn(
            "sign-blob", "\n".join(executable), "the rejection branch signs something"
        )
        self.assertNotIn("/tmp/cosign", "\n".join(executable))

    def test_the_branch_names_its_stage(self) -> None:
        """A reader must be able to tell 'evidence refused' from 'tool broke'."""
        branch = _sign_step_head(self.step)
        self.assertIn("evidence was rejected before signing", branch)

    def test_the_branch_prints_the_report_errors(self) -> None:
        branch = _sign_step_head(self.step)
        self.assertIn(".verification.errors[]", branch)

    def test_the_branch_records_the_reason_for_the_operator(self) -> None:
        branch = _sign_step_head(self.step)
        self.assertIn("GITHUB_STEP_SUMMARY", branch)

    def test_the_branch_does_not_report_success(self) -> None:
        branch = _sign_step_head(self.step)
        self.assertIn("exit 1", branch)


# ----------------------------------------------------------------------
# B: a failed verdict says why.
#
# Measured on enforce run 47637450323 (post-#612): step 19 success, step 20
# success, step 23 uploaded 24 KB, and step 24 read a report whose conclusion
# was 'failure' and printed only "Verdict conclusion is 'failure'". The
# verifier had written reasons into .verification.errors[]; nothing surfaced
# them, so the author saw a red X and no instruction.
# ----------------------------------------------------------------------


def _enforce_step(text: str) -> str:
    return _run_block("Enforce verdict conclusion")


class VerdictReasonTests(unittest.TestCase):
    """Step 24 must publish `.verification.errors[]`, and stay fail-closed."""

    def setUp(self) -> None:
        self.step = _enforce_step(_workflow_text())

    def test_the_failure_path_reads_the_errors_field(self) -> None:
        self.assertIn(".verification.errors[]?", self.step)

    def test_the_failure_path_writes_the_step_summary(self) -> None:
        self.assertIn("GITHUB_STEP_SUMMARY", self.step)

    def test_the_failure_path_annotates_each_reason(self) -> None:
        # `::error` is what the checks UI shows; the summary is only a fallback
        # for someone who opens the run.
        self.assertIn("::error", self.step)

    def test_the_errors_read_is_scoped_to_the_failure_path(self) -> None:
        """A green run must not print a stale reasons table."""
        success = self.step.find('echo "Verdict conclusion is success."')
        self.assertGreater(success, 0)
        self.assertGreater(
            self.step.find("GITHUB_STEP_SUMMARY"), 0, "nothing is published"
        )
        self.assertLess(
            self.step.find("GITHUB_STEP_SUMMARY"),
            success,
            "the summary write is after the success exit and would never run",
        )

    def test_a_missing_report_still_fails_closed(self) -> None:
        head = self.step[: self.step.find("CONCLUSION=")]
        self.assertIn('if [ ! -f "$REPORT" ]; then', head)
        self.assertIn("exit 1", head)

    def test_the_step_still_fails_on_a_non_success_conclusion(self) -> None:
        """Publishing the reason must not soften the gate into a warning."""
        tail = self.step[self.step.find('if [ "$CONCLUSION" != "success" ]') :]
        self.assertIn("exit 1", tail)
        self.assertNotIn("exit 0", tail)
        self.assertNotIn("|| true\n          fi", tail)

    def test_the_rejection_exit_is_not_swallowed(self) -> None:
        """`errors | head` under `pipefail` would fail a green run.

        The read is guarded with `|| true` because jq on a report without the
        field exits non-zero under some jq builds; the `exit 1` that follows
        is what fails the step, so the guarded read cannot mask it.
        """
        line = next(
            (
                l
                for l in self.step.splitlines()
                if ".verification.errors[]?" in l and "ERRORS=" in l
            ),
            None,
        )
        self.assertIsNotNone(line, "the errors read is missing")
        self.assertIn("|| true", line)


if __name__ == "__main__":
    unittest.main()
