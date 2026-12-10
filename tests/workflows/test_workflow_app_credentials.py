"""The App private key must never travel through workflow inputs.

A private key passed as a reusable-workflow ``input`` is visible to any step in the
caller's job, including workflow code from a pull request branch. ``workflow_call`` has a
dedicated ``secrets:`` block for exactly this reason.

This guards the specific regression: an earlier revision declared
``onboard_app_private_key`` as an input and used it in six places (one job in
``change-harness-pr``, four in ``change-harness-enforce``, one in
``change-harness-verify``), which would hand read access to the private harness to any
collaborator who could open a pull request.

The checks read the workflow files as text. They deliberately do not import a YAML
parser: a security guard that fails to import is a guard that silently stops guarding.
"""

from __future__ import annotations

import re
import unittest

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

WORKFLOWS = (
    "change-harness-pr.yml",
    "change-harness-enforce.yml",
    "change-harness-verify.yml",
)

ROOT = repo_root()
APP_TOKEN_ACTION = "create-github-app-token"
CREDENTIALS = ("onboard_app_id", "onboard_app_private_key")


def _text(name: str) -> str:
    return (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


class AppCredentialIsASecretTests(unittest.TestCase):
    def test_no_workflow_reads_app_credentials_from_inputs(self) -> None:
        for name in WORKFLOWS:
            with self.subTest(workflow=name):
                text = _text(name)
                for credential in CREDENTIALS:
                    self.assertNotIn(
                        f"inputs.{credential}", text,
                        f"{name} reads {credential} from inputs")

    def test_credentials_are_declared_as_secrets(self) -> None:
        for name in WORKFLOWS:
            with self.subTest(workflow=name):
                text = _text(name)
                secrets_block = text.split("secrets:", 1)
                self.assertEqual(len(secrets_block), 2,
                                 f"{name} has no secrets block")
                declared = secrets_block[1].split("permissions:", 1)[0]
                for credential in CREDENTIALS:
                    self.assertIn(f"{credential}:", declared,
                                  f"{name} does not declare {credential} as a secret")

    def test_no_credentials_remain_declared_as_inputs(self) -> None:
        for name in WORKFLOWS:
            with self.subTest(workflow=name):
                text = _text(name)
                inputs_block = text.split("inputs:", 1)[1].split("secrets:", 1)[0]
                for credential in CREDENTIALS:
                    self.assertNotIn(f"\n      {credential}:", inputs_block,
                                     f"{name} still declares {credential} as an input")

    def test_every_minting_step_reads_the_key_from_secrets(self) -> None:
        found = 0
        for name in WORKFLOWS:
            text = _text(name)
            for match in re.finditer(APP_TOKEN_ACTION, text):
                found += 1
                window = text[match.start():match.start() + 700]
                with_block = window.split("with:", 1)[1] if "with:" in window else ""
                for credential in CREDENTIALS:
                    self.assertNotIn(
                        f"inputs.{credential}", with_block,
                        f"{name}: a minting step reads {credential} from inputs")
                self.assertIn("secrets.onboard_app_private_key", with_block,
                              f"{name}: a minting step does not read the key from secrets")
        self.assertGreaterEqual(found, 6,
                                "the scan found fewer minting steps than expected")

    def test_minting_is_not_attempted_for_pull_request_events(self) -> None:
        for name in WORKFLOWS:
            text = _text(name)
            for match in re.finditer(APP_TOKEN_ACTION, text):
                # The `if:` for this step sits immediately above its `uses:`.
                preceding = text[:match.start()].rsplit("      - ", 1)[-1]
                self.assertIn(
                    "pull_request", preceding,
                    f"{name}: a minting step is not pull-request-isolated")
                self.assertIn(
                    "github.event_name != \'pull_request\'", preceding,
                    f"{name}: a minting step does not exclude pull_request events")


class SilentFallbackIsAnnouncedTests(unittest.TestCase):
    """Without the App the checkout quietly falls back to a weaker token.

    The declared chain is App -> ``secrets.mechanism_token`` -> ``github.token``. The
    unset-App paths used to be silent, so a consumer whose harness checkout failed was
    looking at the same symptom as before the App existed, with nothing in the log to
    say which token was tried.

    The guard is a step per minting site (one job in ``change-harness-pr``, four in
    ``change-harness-enforce``, one in ``change-harness-verify``). A step is counted only
    if it sits at column six, so matching text in a comment or a description cannot
    satisfy the check.
    """

    # Secrets cannot be referenced inside an `if:` (GHA context rule); the two
    # secrets are mapped to job-level env vars first and the guard tests the env.
    GUARD_IF = "if: env.ONBOARD_APP_ID == '' || env.ONBOARD_APP_PRIVATE_KEY == ''"
    GUARD_IF_INDENTED = "        " + GUARD_IF

    def test_every_minting_site_is_followed_by_the_fallback_guard(self) -> None:
        for name in WORKFLOWS:
            text = _text(name)
            with self.subTest(workflow=name):
                minting = len(re.findall(APP_TOKEN_ACTION, text))
                guards = sum(
                    1 for line in text.splitlines()
                    if line == "        " + self.GUARD_IF)
                self.assertEqual(
                    guards, minting,
                    f"{name}: {minting} minting step(s) but {guards} fallback guard(s)")

    def test_the_guard_names_which_token_is_used(self) -> None:
        """Each of the two fallbacks has to be named, so the log says which one ran."""
        for name in WORKFLOWS:
            text = _text(name)
            with self.subTest(workflow=name):
                guards = text.count(self.GUARD_IF)
                self.assertGreaterEqual(guards, 1)
                # The two messages are in one script, so scan the script as a unit:
                # a per-message window would clip whichever branch it is not in.
                self.assertIn("uses mechanism_token", text,
                              f"{name}: the guard never names mechanism_token")
                self.assertIn("uses github.token", text,
                              f"{name}: the guard never names github.token")

    def test_the_guard_script_ends_where_the_step_should_end(self) -> None:
        """A guard step's ``run`` must not swallow the next step's header.

        An earlier revision inserted the block by string surgery and left the ``fi``
        glued to the following ``- uses: actions/checkout`` on one line. YAML still
        parsed (``run`` is just a block scalar), every string test still passed, and the
        break only fired on a runner, only for callers with no App - the exact audience
        the guard exists for. So the check is syntactic: the last line of every guard
        block is ``fi`` and nothing else, and no guard block contains a step header.
        """
        for name in WORKFLOWS:
            lines = _text(name).splitlines()
            with self.subTest(workflow=name):
                starts = [i for i, line in enumerate(lines) if line == self.GUARD_IF_INDENTED]
                self.assertGreaterEqual(len(starts), 1)
                for start in starts:
                    # The step header is the line above the `if:`.
                    header = start - 1
                    self.assertTrue(lines[header].startswith("      - "),
                                    f"{name}:{start + 1}: guard `if:` is not the second "
                                    "line of its step")
                    # Walk to the next step header at column six.
                    end = next((i for i in range(header + 1, len(lines))
                                if lines[i].startswith("      - ")), len(lines))
                    body = lines[header:end]
                    code = [ln for ln in body if ln.strip()]
                    self.assertEqual(
                        code[-1].strip(), "fi",
                        f"{name}:{end}: the guard's run does not end at `fi` - it is "
                        f"glued to {code[-1].strip()!r}")
                    # Only the shell lines inside `run: |` can glue; the step's own
                    # header and the `run:` key are not part of the script.
                    script_start = next(i for i, ln in enumerate(body) if ln.strip() == "run: |")
                    for line in body[script_start + 1:]:
                        self.assertNotIn("- uses: ", line,
                                         f"{name}:{start + 1}: a step header inside the guard")
                        self.assertNotIn("- name: ", line,
                                         f"{name}:{start + 1}: a step header inside the guard")

    def test_the_guard_never_gains_a_token_of_its_own(self) -> None:
        """The guard reads secrets through env; a ``token:`` line would be a new exposure."""
        for name in WORKFLOWS:
            text = _text(name)
            starts = [m.start() for m in re.finditer(
                "\\n      - name: Warn when the harness checkout", text)]
            with self.subTest(workflow=name):
                self.assertEqual(len(starts), len(re.findall(APP_TOKEN_ACTION, text)))
                for start in starts:
                    nxt = text.find("\n      - ", start + 10)
                    block = text[start:] if nxt == -1 else text[start:nxt]
                    self.assertNotIn("token:", block,
                                     f"{name}: the fallback guard passes a token")
                    self.assertIn("MECHANISM_TOKEN", block)


if __name__ == "__main__":
    unittest.main()
