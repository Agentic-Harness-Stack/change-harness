"""Static checks for the doc-harness quickstart and its R0 artifacts.

These tests do not execute a profile phase or call GitHub. They pin the shipped
example, ownership overlay, verification profile, and quickstart documentation
so an adopter cannot drift back to a higher autonomy default or to a manual
repository-settings setup.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import re
import unittest
from pathlib import Path

from change_harness.github_settings import parse_yaml
from change_harness.policy import load_policy
from change_harness.verification import (
    PhaseResult,
    evaluate,
    load_profile,
    plan,
)

ROOT = repo_root()
EXAMPLE = ROOT / "examples" / "adopters" / "doc-harness" / "change-harness.yaml"
OWNERSHIP = ROOT / "examples" / "adopters" / "doc-harness" / "ownership.example.json"
PROFILE = ROOT / "profiles" / "doc-harness.json"
QUICKSTART = ROOT / "docs" / "operations" / "start" / "doc-harness-quickstart.md"
CONSUMER_ROOT = ROOT / "docs" / "operations" / "start" / "consumer-root.md"

R0_PHASES = {"static", "docs", "lint", "link", "build"}
FULL_PHASES = R0_PHASES | {"tests"}
C0_PATHS = {
    "GOVERNANCE.md",
    "AGENTS.md",
    "docs/process/**",
    "packages/doc-harness-contracts/**",
    "schema/**",
}


class DocHarnessProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = load_profile(PROFILE)

    def test_profile_loads_as_doc_harness_r1(self) -> None:
        self.assertEqual(self.profile.project, "doc-harness")
        self.assertEqual(self.profile.autonomy_ceiling, "R1")
        self.assertEqual(set(self.profile.phases), FULL_PHASES)

    def test_r0_is_docs_and_r1_is_tests_only(self) -> None:
        self.assertEqual(set(self.profile.risks["R0"]), R0_PHASES)
        self.assertEqual(set(self.profile.risks["R1"]), {"tests"})
        self.assertIn("tests", self.profile.risks["R1"])
        self.assertNotIn("static", self.profile.risks["R1"])
        self.assertNotIn("docs", self.profile.risks["R1"])
        for risk in ("R2", "R3"):
            with self.subTest(risk=risk):
                self.assertEqual(set(self.profile.risks[risk]), FULL_PHASES)

    def test_verify_and_merge_include_every_phase(self) -> None:
        self.assertEqual(set(self.profile.cadences["verify"]), FULL_PHASES)
        self.assertEqual(set(self.profile.cadences["merge"]), FULL_PHASES)
        self.assertIn("tests", self.profile.cadences["verify"])

    def test_r0_plans_cleanly_and_r1_is_tests_only(self) -> None:
        r0 = plan(self.profile, "verify", "R0")
        self.assertTrue(r0.ok)
        self.assertFalse(r0.blocked)
        self.assertEqual(set(r0.required), R0_PHASES)

        r1 = plan(self.profile, "verify", "R1")
        self.assertFalse(r1.blocked)
        self.assertTrue(r1.ok)
        self.assertEqual(r1.required, ("tests",))
        report = evaluate(
            self.profile,
            r1,
            {"tests": PhaseResult("tests", True)},
        )
        self.assertTrue(report["passed"])
        self.assertFalse(report["authorizes_merge"])
        self.assertEqual(
            report["optional_not_run"],
            ["build", "docs", "link", "lint", "static"],
        )

    def test_r2_r3_require_full_phases_and_stay_ceiling_blocked(self) -> None:
        for risk in ("R2", "R3"):
            with self.subTest(risk=risk):
                planned = plan(self.profile, "verify", risk)
                self.assertEqual(set(planned.required), FULL_PHASES)
                self.assertTrue(planned.blocked)
                self.assertIn("autonomy ceiling", planned.reason)
                report = evaluate(
                    self.profile,
                    planned,
                    {"tests": PhaseResult("tests", True)},
                )
                self.assertFalse(report["passed"])
                self.assertTrue(report["blocked"])
                self.assertIn("static", report["missing"])

    def test_benchmark_stays_out_of_verify_and_low_risk(self) -> None:
        for name in ("benchmark", "bench", "perf"):
            self.assertNotIn(name, self.profile.cadences["verify"], name)
            self.assertNotIn(name, self.profile.risks["R0"], name)
            self.assertNotIn(name, self.profile.risks["R1"], name)

    def test_commands_are_real_doc_harness_commands(self) -> None:
        commands = {name: phase.command for name, phase in self.profile.phases.items()}
        for name, command in commands.items():
            with self.subTest(phase=name):
                self.assertNotIn("REPLACE_WITH", command)
        self.assertIn("ruff", commands["static"])
        self.assertIn("mypy", commands["static"])
        self.assertIn("export_schema", commands["docs"])
        self.assertIn("ruff format", commands["lint"])
        self.assertIn("lint-imports", commands["link"])
        self.assertIn("uv build", commands["build"])
        self.assertIn("pytest", commands["tests"])


class DocHarnessExampleTests(unittest.TestCase):
    def test_example_parses_as_shadow_r0_with_optional_identity(self) -> None:
        document = parse_yaml(EXAMPLE.read_text(encoding="utf-8"))
        self.assertEqual(document["mode"], "shadow")
        self.assertEqual(document["autonomy"], "R0")
        self.assertEqual(document["reviewers"], [])
        self.assertEqual(document["profile"], "auto")
        self.assertNotIn("author", document)

    def test_ownership_overlay_is_thin_and_r0(self) -> None:
        policy = load_policy(OWNERSHIP)
        self.assertEqual(policy["profile"], "doc-harness")
        self.assertEqual(policy["autonomy"], "R0")
        self.assertEqual(set(policy["c0"]), C0_PATHS)
        joined = "\n".join(policy["c0"])
        for forbidden in ("PROJECT-PANORAMA", "PROJECT-MAP", "root/**", ".github/"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, joined)


class DocHarnessQuickstartTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = QUICKSTART.read_text(encoding="utf-8")

    def test_quickstart_exists_and_links_its_artifacts(self) -> None:
        self.assertTrue(QUICKSTART.is_file())
        for link in (
            "profiles/doc-harness.json",
            "ownership.example.json",
            "doctor.md",
            "consumer-root.md",
        ):
            with self.subTest(link=link):
                self.assertIn(link, self.text)

    def test_quickstart_has_the_five_stages(self) -> None:
        for heading in (
            "### 1. Bootstrap",
            "### 2. Plan repository rules",
            "### 3. Apply repository rules",
            "### 4. Doctor",
            "### 5. Shadow, then enforce",
        ):
            with self.subTest(heading=heading):
                self.assertIn(heading, self.text)

    def test_quickstart_shows_a_runnable_verify_profile(self) -> None:
        # E: the reader must be able to copy one command that runs as written,
        # and see both a red and a green result with real CLI output.
        self.assertIn("## Running the profile locally before you open a pull request", self.text)
        self.assertIn("ch verify-profile --risk R0", self.text)
        self.assertIn('"ok": true', self.text)
        self.assertIn('"errors": [', self.text)
        self.assertIn("blocked: risk R1 exceeds autonomy ceiling R0", self.text)
        self.assertIn(
            "../../design/verification/verification-profile.md#a-complete-consumer-example-with-real-output",
            self.text,
        )

    def test_quickstart_uses_the_documented_commands(self) -> None:
        # Each string must appear in a runnable command line. The bootstrap is
        # run through scripts/consumer_init.py; the plan, apply and doctor steps
        # through `python -m change_harness.cli <command>`, which is the entry
        # point this file exercised end to end on 2026-12-09.
        for command in (
            "consumer_init.py --mode shadow --autonomy R0 --layout lightweight",
            "consumer-apply plan --config change-harness.yaml",
            "consumer-apply apply --config change-harness.yaml",
            "doctor --repo . --environment admission",
            "scripts/shadow_github.py --repo Agentic-Harness-Stack/doc-harness",
            "--mode enforce --autonomy R0",
        ):
            with self.subTest(command=command):
                self.assertIn(command, self.text)

    def test_quickstart_documents_both_root_options(self) -> None:
        self.assertIn("root: reference", self.text)
        self.assertIn("root: own", self.text)
        self.assertIn("--root existing", self.text)
        self.assertIn("--root create --app create", self.text)

    def test_secrets_and_reviewers_are_minimal_and_explicit(self) -> None:
        self.assertIn("ten `CHANGE_HARNESS_*`", self.text)
        self.assertIn("admission", self.text)
        self.assertIn("Reviewers", self.text)
        self.assertIn("Optional for shadow and R0", self.text)
        self.assertIn("Enforcement needs at least one independent reviewer seat", self.text)

    def test_quickstart_has_no_manual_github_settings_steps(self) -> None:
        lowered = " ".join(self.text.lower().split())
        for phrase in (
            "github settings",
            "settings >",
            "settings \u2192",
            "branch protection",
            "branch-protection",
            "ruleset in the github ui",
        ):
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, lowered)
        self.assertIn("consumer-apply", lowered)
        self.assertIn("do not create or edit these rules by hand", lowered)

    def test_quickstart_warns_home_repo_is_not_a_consumer_tree(self) -> None:
        # B1/B4: the change-harness repo itself carries a full root/ and
        # root/self-hosted.json, so bootstrap and onboard fail on it. The doc
        # must say so up front and list both refusals in the failure table.
        self.assertIn("no `root/` directory", self.text)
        self.assertIn(
            "--layout lightweight contradicts the root already on disk",
            self.text,
        )
        self.assertIn("REFUSED: root/self-hosted.json", self.text)
        self.assertIn("this is a deployment instance, not a consumer tree", self.text)

    def test_quickstart_profile_auto_covers_both_branches(self) -> None:
        # B3: --profile auto writes a skeleton only when none exists; an
        # existing profiles/change-harness.json is kept verbatim.
        self.assertIn("REPLACE_WITH_STATIC_COMMAND", self.text)
        self.assertIn("REPLACE_WITH_TEST_COMMAND", self.text)
        self.assertIn(
            "existing verification profile used as-is: profiles/change-harness.json",
            self.text,
        )

    def test_quickstart_layout_refusals_name_their_trigger(self) -> None:
        # R172: the two refusals come from two different code paths
        # (consumer_init._effective_layout). The contradiction message is the
        # only one a passed --layout can produce; the "no layout: key" message
        # is reachable only when the flag is omitted. The doc must not present
        # them as two outcomes of the same command.
        flat = " ".join(self.text.split())
        self.assertIn("--layout` passed explicitly", self.text)
        self.assertIn("--layout` omitted", self.text)
        self.assertIn(
            "these are two different messages from two different code paths",
            flat,
        )
        # The omission branch carries the concrete remediation the code prints.
        self.assertIn(
            "root/ already carries the full layout (trust-policy.json, gates.lock) but change-harness.yaml has no layout: key.`",
            self.text,
        )

    def test_quickstart_profile_auto_covers_unusable_file(self) -> None:
        # R172: a third --profile auto branch. An existing but unusable profile
        # (REPLACE_WITH_* / wrong schema / unparseable) is neither rewritten nor
        # vouched for: the plan skips it and no "used as-is" warning appears.
        flat = " ".join(self.text.split())
        self.assertIn("A profile exists but is unusable", self.text)
        self.assertIn(
            '`"action": "skip"` with reason `existing file differs; use --force to overwrite`, and there is no `used as-is` warning',
            flat,
        )


class ConsumerRootColdStartTests(unittest.TestCase):
    """The root onboarding runbook must offer both key-generation paths.

    Step 2 used to describe only `scripts/ceremony/root_ceremony.ps1`, which
    needs Node and cosign. A machine without those had no documented way to
    start, even though `ch root keygen` (pure Python, an encrypted JSON
    envelope) exists and is read by `ch root sign-doc`. This pins both routes
    and the passphrase contract that makes the Python one runnable.
    """

    def setUp(self) -> None:
        self.text = CONSUMER_ROOT.read_text(encoding="utf-8")
        self.flat = " ".join(self.text.split())

    def test_document_exists(self) -> None:
        self.assertTrue(CONSUMER_ROOT.is_file())

    def test_step_2_names_both_key_generation_paths(self) -> None:
        self.assertIn("root_ceremony.ps1", self.text)
        self.assertIn("ch root keygen", self.text)
        self.assertIn("Path A", self.text)
        self.assertIn("Path B", self.text)

    def test_python_path_pins_its_run_contract(self) -> None:
        # The passphrase variable and the non-interactive file store are what
        # make `ch root keygen` reproducible; the envelope is not a PEM.
        self.assertIn("CHANGE_HARNESS_ROOT_PASSPHRASE", self.text)
        self.assertIn("ch root sign-doc", self.text)
        self.assertIn("encrypted JSON envelope", self.text)
        self.assertIn("--path", self.text)

    def test_verify_doc_example_passes_every_required_flag(self) -> None:
        # ``verify-doc`` marks --public-key, --document and --signature all
        # required, so a one-flag example exits 2 when copy-pasted. The example
        # must carry all three (a missing one is a runbook bug, not a user one).
        self.assertIn("ch root verify-doc", self.flat)
        for flag in ("--public-key", "--document", "--signature"):
            with self.subTest(flag=flag):
                self.assertIn(flag, self.text)

    def test_python_path_says_non_tty_signing_is_refused(self) -> None:
        # exit 3 on a non-terminal stdin is the control working, not a bug;
        # the runbook has to say so or a user will script around it.
        self.assertIn("exit code **3**", self.text)
        self.assertIn("there is no --yes bypass", self.flat)

    def test_private_key_stays_out_of_the_repository(self) -> None:
        # .gitignore now ignores *.enc too; the runbook must still say the keygen
        # output lives outside the tree, and must warn the consumer repo needs
        # its own rule (this repo's .gitignore is not inherited).
        self.assertIn("must live **outside** the checkout", self.text)
        self.assertIn("`*.enc`", self.text)
        self.assertIn("your own consumer repository does not inherit it", self.text)
        self.assertIn("Never commit the envelope", self.text)
        # No line may still claim .gitignore lacks a *.enc rule; that now contradicts
        # the rule this repo ships. Two spots used to say so (the bullet and the box).
        self.assertNotIn("does not yet exclude", self.text)
        self.assertNotIn("does **not** exclude", self.text)

    def test_both_paths_record_the_public_material(self) -> None:
        for field in ("key_id", "fingerprint", "public_key"):
            with self.subTest(field=field):
                self.assertIn(field, self.text)
        self.assertIn("root/trustees.yaml", self.text)


if __name__ == "__main__":
    unittest.main()
