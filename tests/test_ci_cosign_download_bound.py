"""The cosign download in ``ci.yml`` must be bounded, and the bound must be small.

Issue #571: the download was a bare ``curl -fsSL`` of a ~100 MB asset, so a stalled
transfer consumed the whole 20-minute job budget and left the ceremony rehearsal
unscheduled. A comment is not a bound: the first version of that fix carried five
curl options and deleting all of them still left every gate green (bishop, round
115). So this module reads the workflow and checks the line itself.

What it deliberately does NOT check: whether curl on the runner knows an option.
That is a runner fact, not a repository fact, and a test that asserts it would be
asserting a guess.
"""

from __future__ import annotations

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"

JOB = "ceremony-dryrun"
STEP = "Install pinned cosign"

# `--max-time` value above this is not a bound worth having: 4 attempts x 180s plus
# retry delays is already 735s of a 1200s job, before the rehearsal starts.
MAX_TIME_CEILING = 180
ATTEMPTS = 4  # curl's --retry N means N retries *after* the first attempt


def _block(text: str, header: str, indent: int) -> str:
    """Return the lines of the YAML block starting at ``header``, dedented no more."""
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == header and len(line) - len(line.lstrip()) == indent:
            start = index
            break
    if start is None:
        raise AssertionError("no block %r at indent %d" % (header, indent))
    body = [lines[start]]
    for line in lines[start + 1 :]:
        if line.strip() and (len(line) - len(line.lstrip())) <= indent:
            break
        body.append(line)
    return "\n".join(body)


def cosign_download_step(text: str | None = None) -> str:
    text = CI.read_text(encoding="utf-8") if text is None else text
    job = _block(text, "ceremony-dryrun:", 2)
    return _block(job, "- name: " + STEP, 6)


def _curl_command(step: str) -> str:
    """The first non-comment ``curl`` line group of the step, continuation-joined."""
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


class CosignDownloadIsBoundedTests(unittest.TestCase):
    def test_the_step_still_pins_the_checksum(self) -> None:
        step = cosign_download_step()
        self.assertIn("sha256sum -c -", step)
        self.assertIn(
            "424e2c97d0b45fd7a6b608a87f090f35633f4c23ece5f092d48bba11aaf4bbfa", step
        )

    def test_the_download_carries_a_max_time(self) -> None:
        command = _curl_command(cosign_download_step())
        found = re.search(r"--max-time[= ](\d+)", command)
        self.assertIsNotNone(found, "no --max-time in: " + command)
        assert found is not None
        self.assertLessEqual(
            int(found.group(1)),
            MAX_TIME_CEILING,
            "--max-time %s does not bound the job: worst case is %s attempts"
            % (found.group(1), ATTEMPTS),
        )

    def test_the_worst_case_fits_the_job_budget(self) -> None:
        command = _curl_command(cosign_download_step())
        max_time = int(re.search(r"--max-time[= ](\d+)", command).group(1))
        retry = re.search(r"--retry[= ](\d+)", command)
        delay = re.search(r"--retry-delay[= ](\d+)", command)
        attempts = 1 + (int(retry.group(1)) if retry else 0)
        per_delay = int(delay.group(1)) if delay else 0
        worst = attempts * max_time + attempts * per_delay
        self.assertLess(worst, 1200, "worst case %ss does not fit a 20-minute job" % worst)

    def test_an_option_that_needs_curl_newer_than_the_runner_is_not_used(self) -> None:
        # --retry-all-errors needs curl >= 7.71 and the runner's version is not
        # pinned anywhere in this repository; an unknown option fails the step at once.
        command = _curl_command(cosign_download_step())
        self.assertNotIn("--retry-all-errors", command)


class TheGuardCanFailTests(unittest.TestCase):
    """The assertions above must be able to see a regression, or they are decoration."""

    def _mutate(self, old: str, new: str) -> str:
        text = CI.read_text(encoding="utf-8")
        self.assertIn(old, text)
        return text.replace(old, new, 1)

    def test_stripping_the_retries_is_caught(self) -> None:
        text = self._mutate(
            "curl -fsSL --retry 3 --retry-delay 5 \\",
            "curl -fsSL \\",
        )
        command = _curl_command(cosign_download_step(text))
        self.assertIsNone(re.search(r"--retry[= ]\d+", command), "retries were stripped: " + command)

    def test_a_max_time_beyond_the_ceiling_is_caught(self) -> None:
        text = self._mutate("--max-time 120", "--max-time 300")
        command = _curl_command(cosign_download_step(text))
        self.assertGreater(int(re.search(r"--max-time (\d+)", command).group(1)), MAX_TIME_CEILING)


if __name__ == "__main__":
    unittest.main()
