"""Consumer-path smoke: the wiring is exercised where adopters actually run it.

Why this exists
---------------
Every other test in this suite runs inside this repository, where ``root/``,
``.github/workflows/`` and ``spec/`` already exist. The bootstrap and verify
paths an adopter walks run *only* in a repository that has none of that, so a
defect in them can survive many green gate runs here. One did: a first real
consumer run produced five P0s, one of which (``ROOT_KEY_ID`` read wrong on
both sides) had been dead code for several batches of all-green CI.

``tests/fixtures/consumer-repo`` is that missing repository in miniature: a
README, one module, a .gitignore, and nothing else. This module copies it to a
``hello.py`` (the manifest collector scans *all* of ``tests/`` for ``.py``, and
a non-importable ``fixtures/<slug>/hello.py`` is rejected by
``test_test_manifest``, so the fixture keeps the module as ``hello.py.txt`` and
this test writes ``hello.py`` into the copy), and drives the real CLI against
the copy, in order:

1. ``ch bootstrap`` — asserts the exact file set it is supposed to generate.
2. ``ch doctor`` with no token — asserts exit 0, a clean ``local`` layer, and
   a ``remote`` layer that is SKIP rather than a silent pass.
3. ``ch verify-profile`` on the generated profile — asserts the refusal is
   readable and actionable, and that nothing ran.

The assertions are deliberately frozen snapshots of the *contract*, not of the
implementation: if bootstrap stops generating a file, or doctor starts calling
an unrun remote layer a pass, or a verify error stops naming the field to fix,
these tests go red. That is the whole point; do not relax them to get green.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
FIXTURE = REPO / "tests" / "fixtures" / "consumer-repo"
SLUG = "owner/consumer-repo"

# Files a shadow bootstrap of a fresh consumer repository must produce. Pinned
# as a set so a file that silently stops being generated is a failure, and a new
# file is a deliberate edit to this list rather than a silent pass.
EXPECTED_BOOTSTRAP_FILES = frozenset(
    {
        ".github/workflows/change-harness-pr.yml",
        ".github/workflows/change-harness-verdict.yml",
        ".github/CODEOWNERS",
        ".github/PULL_REQUEST_TEMPLATE.md",
        ".github/ISSUE_TEMPLATE/bug.yml",
        ".github/ISSUE_TEMPLATE/feature.yml",
        ".github/ISSUE_TEMPLATE/config.yml",
        "change-harness.yaml",
        "change-harness.ownership.yaml",
        "profiles/change-harness.json",
        # The approval builder reads a policy, not the verification profile;
        # without this file a fresh consumer cannot produce a C0 approval.
        "policies/consumer.policy.json",
    }
)

# Generated files that depend on what was detected, so they are asserted on the
# detection result instead of the file set. Dependabot is the live example: a
# Python project gets one, and on origin/main this fixture was not detected as
# Python (a lone ``hello.py`` was invisible to detection), so it produced
# placeholders and no dependabot file at all. Once single-module detection
# lands, both the commands and the file become real; this assertion covers
# both states without having to relax anything.
DETECTED_PYTHON_FILES = {".github/dependabot.yml"}

# Every generated profile must at least declare these; a profile missing one
# cannot be enforced and doctor/verify would disagree about it.
REQUIRED_PROFILE_PHASES = frozenset({"static", "tests"})
PLACEHOLDER_PREFIX = "REPLACE_WITH_"

# Files the fixture stores under a non-.py name, and where they belong on stage.
# See :func:`stage_fixture` for why.
RENAMED_AT_STAGE = {"hello.py.txt": "hello.py"}


def env_without_token() -> dict[str, str]:
    """Parent environment minus every token and ref a bootstrap could pick up.

    A developer box that happens to export ``GITHUB_TOKEN``, or a
    ``CHANGE_HARNESS_REF`` from a previous run, must not change what this test
    observes: the point is the no-token, unpinned first-run path.
    """

    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO / "src")
    env["PYTHONUTF8"] = "1"
    for name in ("GITHUB_TOKEN", "GH_TOKEN", "CHANGE_HARNESS_REF"):
        env.pop(name, None)
    return env


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "change_harness.cli", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env_without_token(),
        check=False,
    )


def stage_fixture(destination: Path) -> None:
    """Copy the fixture and materialise the files it stores under another suffix.

    ``hello.py`` is stored as ``hello.py.txt``: ``test_test_manifest`` collects
    every ``.py`` under ``tests/`` and a non-importable ``fixtures/<slug>/hello.py``
    trips it. The bootstrap detection still sees a real top-level module here,
    which is the point.
    """

    shutil.copytree(FIXTURE, destination)
    for stored, real in RENAMED_AT_STAGE.items():
        source = destination / stored
        if not source.is_file():
            raise AssertionError(f"fixture is missing {stored}")
        source.rename(destination / real)


def tree(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


class ConsumerSmokeTests(unittest.TestCase):
    """The first three commands a new adopter runs, against a fresh copy."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "consumer-repo"
        stage_fixture(self.root)
        # The fixture is a *template*; if something leaked a root/ or a
        # workflow into it, every assertion below would be measuring the
        # wrong thing. Fail loudly instead of drifting.
        self.assertFalse((self.root / "root").exists(), "fixture must not ship root/")
        self.assertTrue((self.root / "hello.py").is_file(), "staged module missing")
        self.assertFalse(
            (self.root / "change-harness.yaml").exists(),
            "fixture must not ship change-harness.yaml",
        )

    # -- 1. bootstrap ------------------------------------------------------

    def test_bootstrap_generates_the_expected_file_set(self) -> None:
        before = tree(self.root)
        completed = run(self.root, "bootstrap", "--repo", SLUG, "--author", "agent-a")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["dry_run"])

        created = {
            entry["path"] for entry in payload["files"] if entry["action"] == "create"
        }
        python_detected = "python" in payload["detected"]["languages"]
        if python_detected:
            self.assertLessEqual(DETECTED_PYTHON_FILES, created)
        else:
            self.assertFalse(
                DETECTED_PYTHON_FILES & created,
                "a dependabot file was generated without detecting a package ecosystem",
            )
        self.assertEqual(created - DETECTED_PYTHON_FILES, set(EXPECTED_BOOTSTRAP_FILES))

        after = tree(self.root)
        self.assertTrue(
            set(EXPECTED_BOOTSTRAP_FILES) <= after,
            f"bootstrap reported files it did not write: "
            f"{sorted(set(EXPECTED_BOOTSTRAP_FILES) - after)}",
        )
        self.assertTrue(
            created <= after,
            f"bootstrap reported files it did not write: {sorted(created - after)}",
        )
        # Only .pyc noise may appear beyond the reported files.
        self.assertLessEqual(after - before, set(created) | {"verify-report.json"})
        # It must not have invented a root instance: those are the operator's
        # job (ADR 0007) and a generated one would be an unsigned forgery.
        self.assertFalse((self.root / "root").exists(), "bootstrap wrote root/")

        profile_rel = payload["profile"]
        self.assertIn(profile_rel, after, "the reported profile was not written")
        profile = json.loads((self.root / profile_rel).read_text(encoding="utf-8"))
        self.assertEqual(
            profile["schema"], "change-harness/verification-profile/v0.1"
        )
        # doctor and verify-profile both read this profile; a generated one that
        # does not declare the phases they require makes step 2 and 3 fail for a
        # reason that has nothing to do with the adopter's code.
        self.assertLessEqual(REQUIRED_PROFILE_PHASES, set(profile["phases"]))
        for name, phase in profile["phases"].items():
            self.assertTrue(str(phase.get("command", "")).strip(), name)
        self.assertLessEqual({"verify", "merge"}, set(profile["cadences"]))
        self.assertLessEqual({"R0", "R1"}, set(profile["risks"]))

    def test_bootstrap_is_idempotent_on_the_fixture(self) -> None:
        first = run(self.root, "bootstrap", "--repo", SLUG, "--author", "agent-a")
        self.assertEqual(first.returncode, 0, first.stderr)
        reported = {entry["path"] for entry in json.loads(first.stdout)["files"]}
        self.assertLessEqual(set(EXPECTED_BOOTSTRAP_FILES), reported)
        snapshot = {path: (self.root / path).read_bytes() for path in reported}
        second = run(self.root, "bootstrap", "--repo", SLUG, "--author", "agent-a")
        self.assertEqual(second.returncode, 0, second.stderr)
        for path, data in snapshot.items():
            with self.subTest(path=path):
                self.assertEqual((self.root / path).read_bytes(), data)

    # -- 2. doctor ---------------------------------------------------------

    def test_doctor_without_token_concludes_locally_and_skips_remote(self) -> None:
        boot = run(self.root, "bootstrap", "--repo", SLUG, "--author", "agent-a")
        self.assertEqual(boot.returncode, 0, boot.stderr)

        completed = run(self.root, "doctor", "--repo", SLUG, "--token-env", "CH_ABSENT")
        output = completed.stdout + completed.stderr
        self.assertEqual(completed.returncode, 0, output)

        # A clean tree and no token is the new-person success case: the local
        # layer decides and the remote layer is reported as not run.
        self.assertIn("LAYERS: local=", output)
        layers = [
            line.split(":", 1)[1].strip()
            for line in output.splitlines()
            if line.startswith("LAYERS:")
        ]
        self.assertEqual(len(layers), 1, output)
        local, remote = (part.split("=", 1) for part in layers[0].split())
        self.assertEqual(local[0], "local")
        self.assertEqual(remote[0], "remote")
        self.assertNotEqual(
            local[1], "FAIL", f"the generated tree failed the local layer:\n{output}"
        )
        # "No token" means the remote layer never ran. It must say so, and it
        # must not be dressed up as a pass.
        self.assertEqual(remote[1], "SKIP", output)
        self.assertNotIn("remote=PASS", output)

        # The profile the bootstrap just wrote must be the one doctor judged.
        self.assertIn("PASS profile", output, output)
        # And the human output has to say the remote side was not checked, so a
        # clean result cannot be read as "the environment is fine".
        self.assertIn("remote checks were not run", output, output)

    def test_doctor_json_keeps_the_two_layers_separate(self) -> None:
        boot = run(self.root, "bootstrap", "--repo", SLUG, "--author", "agent-a")
        self.assertEqual(boot.returncode, 0, boot.stderr)
        completed = run(
            self.root, "doctor", "--repo", SLUG, "--token-env", "CH_ABSENT", "--json"
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        result = json.loads(completed.stdout)
        self.assertNotEqual(result["local_status"], "FAIL", completed.stdout)
        self.assertEqual(result["remote_status"], "SKIP", completed.stdout)
        for check in result["checks"]:
            self.assertIn(check["layer"], {"local", "remote"})
            if check["layer"] == "remote":
                self.fail(f"a remote check ran without a token: {check}")
            self.assertNotEqual(check["status"], "SKIP", check)

    # -- 3. verify-profile -------------------------------------------------
    #
    # Two paths, because a placeholder refusal is only one of the ways this can
    # be broken. The generated profile is the honest starting point: whatever it
    # contains, ``ch verify-profile`` must either (a) refuse it with an error an
    # operator can act on and run nothing, or (b) run it and write a report whose
    # verdict is tied to the exit codes actually observed. What it must never do
    # is execute an unfilled placeholder and call the resulting shell error a
    # failed build that says nothing about the field to edit.

    def test_verify_profile_on_the_generated_profile_is_readable(self) -> None:
        boot = run(self.root, "bootstrap", "--repo", SLUG, "--author", "agent-a")
        self.assertEqual(boot.returncode, 0, boot.stderr)
        profile_rel = json.loads(boot.stdout)["profile"]
        command = json.loads(
            (self.root / profile_rel).read_text(encoding="utf-8")
        )["phases"]["static"]["command"]
        placeholder = command.strip().startswith(PLACEHOLDER_PREFIX)

        completed = run(
            self.root,
            "verify-profile",
            "--file",
            profile_rel,
            "--cadence",
            "verify",
            "--risk",
            "R0",
            "--workdir",
            ".",
            "--out",
            "verify-report.json",
        )
        output = completed.stdout + completed.stderr
        report_path = self.root / "verify-report.json"

        if placeholder:
            # Nothing may be executed: the exit code is the refusal, not a run.
            self.assertEqual(completed.returncode, 2, output)
            payload = json.loads(completed.stdout)
            self.assertFalse(payload["ok"], payload)
            message = str(payload.get("error", ""))
            self.assertIn("placeholder", message.lower(), message)
            self.assertIn("phases.static.command", message, message)
            self.assertIn("REPLACE_WITH_STATIC_COMMAND", message, message)
            self.assertFalse(
                report_path.exists(),
                "a report was written despite the refusal",
            )
        else:
            # A real command ran. Then the verdict must be real too, and on a
            # one-module Python fixture a detected command has no excuse to fail.
            self.assertIn(completed.returncode, (0, 1), output)
            self.assertTrue(report_path.exists(), output)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["passed"], completed.returncode == 0, report)
            self.assertEqual(
                report["phase_results"]["static"]["passed"],
                report["runtime"]["static"]["exit_code"] == 0,
                report,
            )
            self.assertTrue(
                report["phase_results"]["static"]["passed"], report
            )

    def test_verify_profile_refuses_a_placeholder_without_running_it(self) -> None:
        """The guard itself, independent of what bootstrap happened to write.

        A profile with an unfilled placeholder has to fail closed and name the
        field. On origin/main this command executed the placeholder as a shell
        word, exited 1, and printed only ``{"ok": false, "out": ...}``.
        """

        boot = run(self.root, "bootstrap", "--repo", SLUG, "--author", "agent-a")
        self.assertEqual(boot.returncode, 0, boot.stderr)
        profile_rel = json.loads(boot.stdout)["profile"]
        profile_path = self.root / profile_rel
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        profile["phases"]["static"]["command"] = f"{PLACEHOLDER_PREFIX}STATIC_COMMAND"
        # A marker command that would leave evidence if the earlier phase ran.
        profile["phases"]["tests"]["command"] = (
            f"{json.dumps(sys.executable)} -c "
            + json.dumps("open('was_run.txt','w').close()")
        )
        profile_path.write_text(
            json.dumps(profile, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

        completed = run(
            self.root,
            "verify-profile",
            "--file",
            profile_rel,
            "--cadence",
            "verify",
            "--risk",
            "R0",
            "--workdir",
            ".",
            "--out",
            "verify-report.json",
        )
        output = completed.stdout + completed.stderr
        self.assertEqual(completed.returncode, 2, output)
        payload = json.loads(completed.stdout)
        message = str(payload.get("error", ""))
        self.assertIn("placeholder", message.lower(), message)
        self.assertIn("phases.static.command", message, message)
        self.assertIn(f"{PLACEHOLDER_PREFIX}STATIC_COMMAND", message, message)
        self.assertFalse((self.root / "was_run.txt").exists(), "a phase ran anyway")
        self.assertFalse((self.root / "verify-report.json").exists())

    def test_verify_profile_runs_a_real_command_after_the_placeholder_is_filled(self) -> None:
        """The same profile, with the placeholder replaced, must actually pass.

        Without this, a guard that simply refused every profile would look
        identical to a working one.
        """

        boot = run(self.root, "bootstrap", "--repo", SLUG, "--author", "agent-a")
        self.assertEqual(boot.returncode, 0, boot.stderr)
        profile_path = self.root / json.loads(boot.stdout)["profile"]
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        profile["phases"]["static"]["command"] = (
            f"{json.dumps(sys.executable)} -m compileall -q hello.py"
        )
        profile["phases"]["tests"]["command"] = f"{json.dumps(sys.executable)} -c pass"
        profile_path.write_text(
            json.dumps(profile, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

        completed = run(
            self.root,
            "verify-profile",
            "--file",
            profile_path.relative_to(self.root).as_posix(),
            "--cadence",
            "verify",
            "--risk",
            "R0",
            "--workdir",
            ".",
            "--out",
            "verify-report.json",
        )
        output = completed.stdout + completed.stderr
        # Exit 0 or 1 is decided by the commands themselves; the point is that
        # the refusal is gone and a report exists.
        self.assertIn(completed.returncode, (0, 1), output)
        self.assertTrue((self.root / "verify-report.json").exists(), output)
        report = json.loads(
            (self.root / "verify-report.json").read_text(encoding="utf-8")
        )
        self.assertTrue(report["phase_results"]["static"]["passed"], report)


class FixtureIntegrityTests(unittest.TestCase):
    """The fixture itself is part of the contract; guard it against drift."""

    def test_fixture_is_minimal_and_carries_no_harness_wiring(self) -> None:
        if not FIXTURE.is_dir():  # pragma: no cover - defensive
            self.fail(f"missing fixture: {FIXTURE}")
        files = tree(FIXTURE)
        self.assertEqual(
            files,
            {
                ".gitignore",
                ".github/workflows/.gitkeep",
                "README.md",
                "hello.py.txt",
            },
        )
        for forbidden in (
            "root",
            "spec",
            "policies",
            "change-harness.yaml",
            "change-harness.ownership.yaml",
            "profiles",
        ):
            self.assertFalse((FIXTURE / forbidden).exists(), forbidden)
        workflows = sorted(
            path.name for path in (FIXTURE / ".github" / "workflows").iterdir()
        )
        self.assertEqual(workflows, [".gitkeep"])

    def test_fixture_files_are_utf8_lf_without_bom(self) -> None:
        for path in sorted(FIXTURE.rglob("*")):
            if not path.is_file():
                continue
            data = path.read_bytes()
            with self.subTest(path=path.relative_to(FIXTURE).as_posix()):
                self.assertFalse(data.startswith(b"\xef\xbb\xbf"), "BOM in fixture")
                self.assertNotIn(b"\r\n", data, "CRLF in fixture")
                data.decode("utf-8")


if __name__ == "__main__":
    unittest.main()
