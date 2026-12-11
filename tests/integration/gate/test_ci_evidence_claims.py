"""Unit tests for the claims ci_evidence.py records in the evidence bundle.

Background: the bundle used to carry a flat `ci_oidc` object whose fields were
read straight from the runner environment, with no marker saying they were
unverified. Downstream gates could not tell an asserted claim from a verified
one. These tests pin the shape and the zero-skip rule.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()

# The probe suite the fixture runs as the "test command": two passing tests and
# one skipped one. It prints the `Ran N tests` line unittest itself emits, so the
# evidence parser counts 3 collected / 2 passed / 1 skipped and the zero-skip
# rule must fail closed.
_PROBE_SUITE = '''\
import unittest


class Probe(unittest.TestCase):
    def test_ok_1(self):
        pass

    def test_ok_2(self):
        pass

    @unittest.skip("probe")
    def test_skipped(self):
        pass


if __name__ == "__main__":
    unittest.main()
'''


def _load_ci_evidence():
    spec = importlib.util.spec_from_file_location("ci_evidence_under_test", REPO / "scripts" / "ci_evidence.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _b64(obj: dict) -> str:
    raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


# `-v` is the only flag: unittest's own flags are forwarded to the probe suite,
# so the argument list has to stay short and free of anything a splitter could
# rewrite (forward slashes, no quotes, no spaces).
_RUNNER = "-v"


class RecordedClaimsTests(unittest.TestCase):
    """A bundle built without a token must say so loudly."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self._git("init", "-q")
        self._git("config", "user.email", "t@example.com")
        self._git("config", "user.name", "t")
        (self.repo / "a.txt").write_text("a\n", encoding="utf-8")
        self._git("add", "a.txt")
        self._git("commit", "-q", "-m", "base")
        self.base = self._git("rev-parse", "HEAD").strip()
        (self.repo / "a.txt").write_text("b\n", encoding="utf-8")
        self._git("commit", "-q", "-am", "head")
        self.head = self._git("rev-parse", "HEAD").strip()
        self.policy = self.root / "policy.json"
        self.policy.write_text((REPO / "policies" / "change-harness.policy.json").read_text(encoding="utf-8"), encoding="utf-8")
        self.out = self.root / "evidence.json"
        # ci_evidence.py runs the test command with cwd=repo, so the probe suite
        # has to live in the fixture repo, not in the checkout under test.
        self.probe = self.repo / "probe_claims_suite.py"
        self.probe.write_text(_PROBE_SUITE, encoding="utf-8", newline="\n")

    def _git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.repo, check=True, capture_output=True, text=True
        ).stdout

    @staticmethod
    def _as_posix(path: str | Path) -> str:
        """Spell a Windows path with forward slashes, so neither splitting mode rewrites it.

        shlex.split(posix=True) eats backslashes and shlex.split(posix=False)
        keeps quotes, so a Windows path may be neither backslashed nor quoted.
        A path that still needs quotes (it has spaces) cannot be carried here.
        """
        spelled = Path(path).as_posix()
        if " " in spelled or '"' in spelled:
            raise AssertionError(f"path needs quoting and cannot survive shlex splitting: {path!r}")
        return spelled

    def _run(self, *extra: str, env: dict | None = None) -> dict:
        interpreter = self._as_posix(sys.executable)
        # The default test command is delivered as ONE argv entry: ci_evidence.py
        # shlex-splits --test-command, so the program and its flags must arrive
        # as a single string, all overrides included. Both the interpreter and
        # the suite path are spelled with forward slashes: POSIX splitting would
        # eat backslashes, and non-POSIX splitting would keep quotes.
        suite = self._as_posix(self.probe)
        test_command = f"{interpreter} {suite} {_RUNNER}"
        cmd = [
            sys.executable,
            str(REPO / "scripts" / "ci_evidence.py"),
            "--repo",
            str(self.repo),
            "--slug",
            "o/r",
            "--pr",
            "1",
            "--base",
            self.base,
            "--head",
            self.head,
            "--policy",
            str(self.policy),
            "--out",
            str(self.out),
            "--test-command",
            test_command,
            *self._strip_test_command(extra),
        ]
        run_env = {k: v for k, v in os.environ.items() if not k.startswith("ACTIONS_")}
        # The suite must not discover this repository's own tests: the fixture repo
        # has no tests/ directory, and inheriting PYTHONPATH would drag in ours.
        run_env["PYTHONPATH"] = str(REPO / "src")
        run_env["PYTHONUTF8"] = "1"
        run_env.update(env or {})
        result = subprocess.run(cmd, capture_output=True, text=True, env=run_env)
        self.assertIn(
            result.returncode,
            (0, 1),
            msg=f"unexpected crash: {result.stdout}\n{result.stderr}",
        )
        self.assertTrue(
            self.out.is_file(),
            msg=f"bundle not written; rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}",
        )
        return json.loads(self.out.read_text(encoding="utf-8"))

    @staticmethod
    def _strip_test_command(extra: tuple[str, ...]) -> list[str]:
        if "--test-command" not in extra:
            return list(extra)
        rest: list[str] = []
        skip = False
        for item in extra:
            if skip:
                skip = False
                continue
            if item == "--test-command":
                skip = True
                continue
            rest.append(item)
        return rest

    def test_untokened_bundle_marks_claims_unverified(self) -> None:
        bundle = self._run(env={"GITHUB_REF": "refs/pull/7/merge", "GITHUB_RUN_ID": "99"})
        oidc = bundle["ci_oidc"]
        self.assertIs(oidc["verified"], False, "env-derived claims must not claim to be verified")
        self.assertNotIn("token", oidc, "nothing was signed, so no token may be presented")
        self.assertEqual(oidc["claimed"]["ref"], "refs/pull/7/merge")
        self.assertIn(oidc["claimed"]["run_id"], ("99", 99), "run_id must be carried as a claim")

    def test_tokened_bundle_keeps_token_but_stays_unverified(self) -> None:
        claims = {
            "iss": "https://token.actions.githubusercontent.com",
            "sub": "repo:o/r:ref:refs/pull/7/merge",
            "repository_id": "123",
            "run_id": "456",
            "run_attempt": 1,
            "workflow_ref": "o/r/.github/workflows/evidence.yml@refs/pull/7/merge",
            "ref": "refs/pull/7/merge",
            "event_name": "pull_request",
            "sha": self.head,
        }
        token = ".".join([_b64({"alg": "RS256"}), _b64(claims), "sig"])
        token_file = self.root / "oidc.jwt"
        token_file.write_text(token, encoding="utf-8")

        bundle = self._run("--oidc-token-file", str(token_file))
        oidc = bundle["ci_oidc"]
        self.assertIs(
            oidc["verified"],
            False,
            "the producer must not grade its own token; only inspect_artifact may",
        )
        self.assertEqual(oidc["claimed"]["event_name"], "pull_request")
        self.assertEqual(oidc["claimed"]["run_id"], "456")
        self.assertEqual(oidc["token"], token)

    def test_suite_with_skips_is_not_green(self) -> None:
        # The default command already runs the probe suite (2 passing, 1 skipped).
        bundle = self._run()
        self.assertEqual(bundle["tests"]["skipped"], 1)
        self.assertEqual(bundle["tests"]["collected"], 3)
        self.assertIn(bundle["gate_verdict"]["verdict"], ("FAIL", "fail"), "skipped tests must fail closed")
        self.assertIn("skip", " ".join(bundle["gate_verdict"]["reasons"]).lower(), "the reason must name the skip")


if __name__ == "__main__":
    unittest.main()
