"""The cosign download in ``ci.yml`` must be bounded, and the bound must actually fit.

Issue #571: the download was a bare ``curl -fsSL`` of a ~100 MB asset, so a stalled
transfer consumed the whole 20-minute job budget and left the ceremony rehearsal
unscheduled. A comment is not a bound: the first version of that fix carried curl
options and deleting them left every gate green, because the workflows digest proves
the file was not tampered with, not that the line still does anything.

What this checks: the step pins the checksum, the transfer has a max-time, and the
worst case fits the job. What it deliberately does not check: whether the runner's
curl knows an option — that is a runner fact and a test asserting it would be a guess.
"""

from __future__ import annotations

import pathlib
import re
import unittest

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

ROOT = repo_root()
CI = ROOT / ".github" / "workflows" / "ci.yml"

JOB = "ceremony-dryrun"
STEP_NAME = "Install pinned cosign"

JOB_BUDGET = 20 * 60  # ci.yml `timeout-minutes: 20`
COMMAND_CEILING = 180  # a max-time above this cannot leave room for the rehearsal

CHECKSUM = "318a99ade4156a0c4113aa983b46c0a0830fa7896a096c63121ee47b610a94c6"
ASSET = "cosign-linux-amd64"


def job_block(text: str | None = None) -> str:
    """The ``ceremony-dryrun:`` job, up to the next job at the same indent."""
    text = CI.read_text(encoding="utf-8") if text is None else text
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if re.fullmatch(r"  %s:\s*" % re.escape(JOB), line):
            start = index
            break
    if start is None:
        raise AssertionError("no job %r in ci.yml" % JOB)
    body = [lines[start]]
    for line in lines[start + 1 :]:
        if re.fullmatch(r"  \S[^:]*:\s*", line):
            break
        body.append(line)
    return "\n".join(body)


def download_step(job: str) -> str:
    """The body of the step whose name is ``STEP_NAME``, whatever quoting it uses."""
    lines = job.splitlines()
    # A step can be switched off by `if:` above its `- name:` line. Anything inside the
    # step is then decoration, so a bound read from a disabled step is not a bound.
    disabled = _disabled_step_names(lines)
    start = None
    for index, line in enumerate(lines):
        match = re.fullmatch(r"(\s*)- name:\s*([\"']?)%s\2\s*" % re.escape(STEP_NAME), line)
        if match:
            if STEP_NAME in disabled:
                raise AssertionError(
                    "step %r is gated off by an `if:`; its bound is not checked by CI" % STEP_NAME
                )
            start = index
            break
    if start is None:
        raise AssertionError("no step named %r; the guard cannot see what it claims to" % STEP_NAME)
    indent = len(lines[start]) - len(lines[start].lstrip())
    body = [lines[start]]
    for line in lines[start + 1 :]:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line)
    return "\n".join(body)


def _disabled_step_names(lines: list[str]) -> set[str]:
    """Names of steps carrying an ``if:`` anywhere above their ``run:``.

    ``if:`` may sit before or after ``name:``, and comments may be interleaved; only a
    new ``- `` list item ends a step's header, so the whole header is scanned.
    """
    disabled: set[str] = set()
    name: str | None = None
    gated = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("- "):
            if name is not None and gated:
                disabled.add(name)
            name, gated = None, False
        match = re.fullmatch(r"- name:\s*(.+?)\s*", stripped) or re.fullmatch(r"name:\s*(.+?)\s*", stripped)
        if match and name is None:
            name = match.group(1).strip("'\"")
        if re.fullmatch(r"(?:- )?if:.*", stripped):
            gated = True
        if re.fullmatch(r"(?:- )?run:.*", stripped):
            if name is not None and gated:
                disabled.add(name)
            name, gated = None, False
    return disabled


def curl_command(step: str) -> str:
    """The step's curl invocation, comment lines dropped, continuations joined."""
    collected: list[str] = []
    started = False
    for line in step.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if not started:
            if not stripped.startswith("curl "):
                continue
            started = True
        collected.append(stripped)
        if not stripped.endswith("\\"):
            break
    if not collected:
        raise AssertionError("no curl command in the step:\n" + step)
    return " ".join(" ".join(collected).replace("\\", " ").split())


def _seconds(command: str, flag: str) -> int | None:
    match = re.search(r"--%s[= ](\d+)" % re.escape(flag), command)
    return int(match.group(1)) if match else None


def worst_case_seconds(command: str) -> int:
    """Longest this command may run.

    curl re-arms ``--max-time`` for every attempt, and ``--max-time`` itself includes
    the connect phase (measured: ``--max-time 3`` with ``--connect-timeout 60`` aborts
    at 3.1s), so an attempt is bounded by max-time alone and retries only add delays.
    With no ``--retry`` there is exactly one attempt.
    """
    retries = _seconds(command, "retry") or 0
    delay = _seconds(command, "retry-delay") or 0
    attempts = 1 + retries
    return attempts * (_seconds(command, "max-time") or 0) + attempts * delay


# A retry budget is only a bound if it is also bounded: without --retry a stalled
# transfer fails on the first attempt and the rehearsal never runs, and without
# --retry-delay curl's default backoff applies with no ceiling of its own.
SHORT_FLAGS = set("fsSL")
REQUIRED_LONG_FLAGS = ("retry", "retry-delay", "max-time")


class CosignDownloadIsBoundedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.step = download_step(job_block())
        self.command = curl_command(self.step)

    def test_the_step_fetches_the_pinned_asset(self) -> None:
        self.assertIn(ASSET, self.command)

    def test_the_step_still_verifies_the_checksum(self) -> None:
        self.assertIn("sha256sum -c -", self.step)
        self.assertIn(CHECKSUM, self.step)

    def test_the_download_has_a_max_time(self) -> None:
        found = _seconds(self.command, "max-time")
        self.assertIsNotNone(found, "no --max-time in: " + self.command)

    def test_the_max_time_leaves_room_for_the_rehearsal(self) -> None:
        found = _seconds(self.command, "max-time")
        assert found is not None
        self.assertLessEqual(found, COMMAND_CEILING, "--max-time %ss is not a bound" % found)

    def test_the_worst_case_fits_the_job_budget(self) -> None:
        worst = worst_case_seconds(self.command)
        self.assertLess(worst, JOB_BUDGET, "worst case %ss does not fit a 20-minute job" % worst)

    def test_no_option_the_runner_may_not_know(self) -> None:
        # --retry-all-errors needs curl >= 7.71 and this repository pins no curl
        # version; an unknown option fails the step outright instead of bounding it.
        self.assertNotIn("--retry-all-errors", self.command)
        self.assertNotIn("--continue-at", self.command, "-C is not a bound")

    def test_the_download_still_fails_loudly_on_an_http_error(self) -> None:
        # -f turns a 404 into an exit status; without it curl writes the error page as
        # the "binary" and only the checksum catches it, several steps later.
        tokens = self.command.split()
        self.assertTrue(
            any(token.startswith("-") and not token.startswith("--") and set("fsSL") <= set(token) for token in tokens),
            "curl lost -f/-s/-S/-L: " + self.command,
        )

    def test_every_required_flag_is_present(self) -> None:
        for flag in REQUIRED_LONG_FLAGS:
            self.assertIsNotNone(
                _seconds(self.command, flag),
                "missing --%s: a missing flag makes the bound look better than it is" % flag,
            )
        self.assertGreater(_seconds(self.command, "retry") or 0, 0)
        self.assertGreater(_seconds(self.command, "retry-delay") or 0, 0)


def _red_count(text: str) -> int:
    """How many of the main assertions fail against an arbitrary ci.yml text."""
    return sum(1 for name in _ASSERTIONS if _one_fails(name, text))


_ASSERTIONS = (
    "test_the_download_has_a_max_time",
    "test_the_max_time_leaves_room_for_the_rehearsal",
    "test_the_worst_case_fits_the_job_budget",
    "test_no_option_the_runner_may_not_know",
    "test_the_step_still_verifies_the_checksum",
    "test_the_step_fetches_the_pinned_asset",
    "test_every_required_flag_is_present",
    "test_the_download_still_fails_loudly_on_an_http_error",
)


def _one_fails(name: str, text: str) -> bool:
    """Run one main assertion against ``text``, bypassing the class-level ``setUp``.

    ``TestResult().run()`` with a patched instance is not usable here: the class's
    ``setUp`` re-derives the step from the real ``ci.yml``, so the mutation is lost
    and the assertion goes green for the wrong reason.
    """
    case = CosignDownloadIsBoundedTests(name)
    case.step = download_step(job_block(text))
    case.command = curl_command(case.step)
    try:
        getattr(case, name)()
    except AssertionError:
        return True
    return False


class TheGuardCanFailTests(unittest.TestCase):
    """If the assertions above cannot see a regression, they are decoration."""

    def _mutated(self, old: str, new: str) -> str:
        text = CI.read_text(encoding="utf-8")
        job = job_block(text)
        self.assertIn(old, job)
        return text.replace(job, job.replace(old, new, 1), 1)

    def test_a_bare_curl_turns_the_guard_red(self) -> None:
        text = self._mutated("--connect-timeout 10 --max-time 120 \\", "")
        command = curl_command(download_step(job_block(text)))
        self.assertIsNone(_seconds(command, "max-time"), "a bare download read as bounded: " + command)
        self.assertGreater(_red_count(text), 0, "a bare download left the guard green")

    def test_stripping_the_options_turns_the_guard_red(self) -> None:
        text = self._mutated("--connect-timeout 10 --max-time 120", "")
        self.assertGreater(_red_count(text), 0, "removing max-time left the guard green")

    def test_a_max_time_over_the_ceiling_turns_the_guard_red(self) -> None:
        text = self._mutated("--max-time 120", "--max-time 300")
        self.assertGreater(_red_count(text), 0, "max-time 300 left the guard green")

    def test_the_version_sensitive_option_turns_the_guard_red(self) -> None:
        text = self._mutated("--retry-delay 5 \\", "--retry-delay 5 --retry-all-errors \\")
        self.assertGreater(_red_count(text), 0, "re-adding --retry-all-errors left the guard green")

    def test_the_guard_goes_red_when_the_step_is_disabled(self) -> None:
        text = self._mutated("      - name: Install pinned cosign\n", "      - name: Install pinned cosign\n        if: false\n")
        self.assertGreater(_disabled_step_red(text), 0, "an `if:` on the step is invisible to the guard")

    def test_the_guard_goes_red_when_the_if_precedes_the_name(self) -> None:
        text = self._mutated("      - name: Install pinned cosign\n", "      - if: false\n        name: Install pinned cosign\n")
        self.assertGreater(_disabled_step_red(text), 0, "an `if:` above `name:` is invisible to the guard")

    def test_the_guard_goes_red_when_the_if_follows_a_comment(self) -> None:
        text = self._mutated(
            "      - name: Install pinned cosign\n",
            "      # why this is here\n      - name: Install pinned cosign\n        # why this is off\n        if: false\n",
        )
        self.assertGreater(_disabled_step_red(text), 0, "an `if:` below a comment is invisible to the guard")

    def test_removing_the_retry_budget_turns_the_guard_red(self) -> None:
        text = self._mutated("--retry 3 --retry-delay 5 \\", "")
        self.assertGreater(_red_count(text), 0, "a download with no retries left the guard green")

    def test_removing_only_the_retry_delay_turns_the_guard_red(self) -> None:
        text = self._mutated("--retry-delay 5 \\", "")
        self.assertGreater(_red_count(text), 0, "a retry budget with no delay left the guard green")


class TheGuardIsNotFragileTests(unittest.TestCase):
    """A guard that reddens on ordinary edits gets disabled by the next person."""

    def test_one_option_per_line(self) -> None:
        self.assertEqual(
            _mutant_red(
                "curl -fsSL --retry 3 --retry-delay 5 \\\n"
                "            --connect-timeout 10 --max-time 120 \\\n",
                "curl -fsSL \\\n"
                "            --retry 3 \\\n"
                "            --retry-delay 5 \\\n"
                "            --connect-timeout 10 \\\n"
                "            --max-time 120 \\\n",
            ),
            0,
            "one option per line is an ordinary edit and must not redden the guard",
        )

    def test_equals_form_and_reordered_flags(self) -> None:
        self.assertEqual(
            _mutant_red(
                "curl -fsSL --retry 3 --retry-delay 5 \\\n"
                "            --connect-timeout 10 --max-time 120 \\\n",
                "curl -fsSL --max-time=120 --retry=3 --connect-timeout=10 \\\n"
                "            --retry-delay=5 \\\n",
            ),
            0,
            "the `=` form is what curl's own help prints",
        )

    def test_a_single_line_command(self) -> None:
        self.assertEqual(
            _mutant_red(
                "curl -fsSL --retry 3 --retry-delay 5 \\\n"
                "            --connect-timeout 10 --max-time 120 \\\n",
                "curl -fsSL --retry 3 --retry-delay 5 --connect-timeout 10 --max-time 120 \\\n",
            ),
            0,
            "collapsing continuations is an ordinary edit",
        )


def _mutant_red(old: str, new: str) -> int:
    text = CI.read_text(encoding="utf-8")
    job = job_block(text)
    if old not in job:
        raise AssertionError("mutation anchor not found in ceremony-dryrun: " + old)
    return _red_count(text.replace(job, job.replace(old, new, 1), 1))


def _disabled_step_red(text: str) -> int:
    """A step gated off by ``if:`` still parses; the guard must say it is not running."""
    try:
        download_step(job_block(text))
    except AssertionError:
        return 1
    return 0


if __name__ == "__main__":
    unittest.main()


ENFORCE = ROOT / ".github" / "workflows" / "change-harness-enforce.yml"
VERDICT = ROOT / ".github" / "workflows" / "verdict.yml"


class EveryCosignDownloadIsBoundedTests(unittest.TestCase):
    """#571 residual: every Install pinned cosign step, not just ci.yml."""

    def _steps(self, path: pathlib.Path) -> list[str]:
        text = path.read_text(encoding="utf-8")
        steps = re.findall(
            r"- name: Install pinned cosign\s*\n(.*?)(?=\n\s*-\s+(?:name|uses):|\Z)",
            text,
            flags=re.DOTALL,
        )
        self.assertTrue(steps, f"no Install pinned cosign step in {path}")
        return steps

    def test_all_workflow_downloads_are_bounded(self) -> None:
        for path in (CI, ENFORCE, VERDICT):
            with self.subTest(workflow=path.name):
                for step in self._steps(path):
                    command = curl_command(step)
                    self.assertIsNotNone(_seconds(command, "max-time"), command)
                    self.assertGreater(_seconds(command, "retry") or 0, 0, command)
                    self.assertGreater(_seconds(command, "retry-delay") or 0, 0, command)
                    self.assertLess(worst_case_seconds(command), JOB_BUDGET, command)
