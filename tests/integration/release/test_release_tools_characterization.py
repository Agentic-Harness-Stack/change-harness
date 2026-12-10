"""Direct behaviour tests for the release helper scripts.

These are characterization tests: they pin current behaviour of
``scripts/publish_check.py`` and ``scripts/shadow_compare.py`` without changing
either script. Every network and git boundary is faked, so the suite is
deterministic and never reaches GitHub or a real repository.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from change_harness.policy import PolicyError

REPO_ROOT = repo_root()
SCRIPTS = REPO_ROOT / "scripts"

HEAD_SHA = "a" * 40
DEFAULT_NAME = "change-harness/shadow"
NETWORK_GUARD = "publish_check attempted real network access"
GIT_GUARD = "shadow_compare attempted a real git subprocess"


def _load_script(module_name: str, filename: str):
    spec = importlib.util.spec_from_file_location(module_name, SCRIPTS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


_publish_check = _load_script("_publish_check_under_test", "publish_check.py")
_shadow_compare = _load_script("_shadow_compare_under_test", "shadow_compare.py")


def _run_argv(
    module, argv: list[str], output: io.StringIO | None = None
) -> tuple[int, str]:
    if output is None:
        output = io.StringIO()
    with mock.patch.object(sys, "argv", [module.__name__, *argv]):
        with contextlib.redirect_stdout(output):
            code = module.main()
    return code, output.getvalue()


def _report(**overrides: object) -> dict:
    document = {
        "authorizes_merge": False,
        "conclusion": "action_required",
        "repo": "acme/repo",
        "head": HEAD_SHA,
        "external_id": "shadow-run-1",
        "report_digest": "sha256:abc",
        "risk": "R2",
        "c0": False,
        "decision": "ALLOW_POLICY_ONLY",
    }
    document.update(overrides)
    return document


def _expected_body(name: str = DEFAULT_NAME) -> dict:
    report = _report()
    return {
        "name": name,
        "head_sha": report["head"],
        "status": "completed",
        "conclusion": "action_required",
        "external_id": report["external_id"],
        "output": {
            "title": "Change Harness policy shadow",
            "summary": "Policy-only shadow. Not a merge decision.",
            "text": json.dumps(
                {
                    "report_digest": report["report_digest"],
                    "risk": report["risk"],
                    "c0": report["c0"],
                    "decision": report["decision"],
                },
                sort_keys=True,
            ),
        },
    }


class FakeApi:
    def __init__(self, responses: list[dict]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, url: str, method: str, token: str, body: dict | None = None) -> dict:
        self.calls.append({"url": url, "method": method, "token": token, "body": body})
        if not self.responses:
            raise AssertionError("unexpected api call")
        return self.responses.pop(0)


class PublishCheckApiTests(unittest.TestCase):
    def test_get_request_has_required_headers_and_no_body(self) -> None:
        payload = {"total_count": 0, "check_runs": []}
        captured: dict = {}

        def fake_urlopen(request, timeout=None):
            captured["request"] = request
            captured["timeout"] = timeout
            return io.BytesIO(json.dumps(payload).encode("utf-8"))

        with mock.patch.object(urllib.request, "urlopen", side_effect=fake_urlopen):
            result = _publish_check.api("https://api.example/check", "GET", "secret")

        self.assertEqual(result, payload)
        request = captured["request"]
        self.assertEqual(request.full_url, "https://api.example/check")
        self.assertEqual(request.get_method(), "GET")
        self.assertIsNone(request.data)
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertEqual(request.headers["Accept"], "application/vnd.github+json")
        self.assertEqual(request.headers["X-github-api-version"], "2022-11-28")
        self.assertEqual(request.headers["Content-type"], "application/json")
        self.assertEqual(request.headers["User-agent"], "change-harness-policy-shadow")
        self.assertEqual(captured["timeout"], 30)

    def test_post_body_is_json_encoded_for_the_request(self) -> None:
        captured: dict = {}

        def fake_urlopen(request, timeout=None):
            captured["request"] = request
            captured["timeout"] = timeout
            return io.BytesIO(b'{"id": 5}')

        body = {"name": "check", "conclusion": "action_required"}
        with mock.patch.object(urllib.request, "urlopen", side_effect=fake_urlopen):
            result = _publish_check.api("https://api.example/check", "POST", "secret", body)

        self.assertEqual(result, {"id": 5})
        request = captured["request"]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(json.loads(request.data.decode("utf-8")), body)

    def test_http_error_status_propagates_instead_of_being_swallowed(self) -> None:
        error = urllib.error.HTTPError(
            "https://api.example/check", 422, "Unprocessable Entity", None, None
        )
        with mock.patch.object(urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                _publish_check.api("https://api.example/check", "GET", "secret")
        self.assertEqual(caught.exception.code, 422)


class PublishCheckMainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.report_path = self.write_report()
        patcher = mock.patch.object(
            urllib.request, "urlopen", side_effect=AssertionError(NETWORK_GUARD)
        )
        self.urlopen = patcher.start()
        self.addCleanup(patcher.stop)

    def write_report(
        self,
        *,
        name: str = "report.json",
        bom: bool = False,
        **overrides: object,
    ) -> Path:
        path = self.directory / name
        text = json.dumps(_report(**overrides))
        if bom:
            path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
        else:
            path.write_text(text, encoding="utf-8")
        return path

    def write_document(self, name: str, document: dict) -> Path:
        path = self.directory / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def run_main(
        self,
        *argv: str,
        token: str | None = "secret",
        api_url: str | None = None,
    ) -> tuple[int, str]:
        environment = {}
        if token is not None:
            environment["GITHUB_TOKEN"] = token
        if api_url is not None:
            environment["GITHUB_API_URL"] = api_url
        with mock.patch.dict(os.environ, environment, clear=True):
            return _run_argv(_publish_check, list(argv))

    def test_missing_report_argument_exits_two(self) -> None:
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            with self.assertRaises(SystemExit) as caught:
                self.run_main()
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("--report", error.getvalue())

    def test_unknown_argument_exits_two(self) -> None:
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            with self.assertRaises(SystemExit) as caught:
                self.run_main("--report", str(self.report_path), "--bogus")
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("--bogus", error.getvalue())

    def test_help_exits_zero_and_lists_options(self) -> None:
        output = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit) as caught:
                _run_argv(_publish_check, ["--help"], output)
        self.assertEqual(caught.exception.code, 0)
        help_text = output.getvalue()
        self.assertIn("--report", help_text)
        self.assertIn("--name", help_text)
        self.assertIn("--dry-run", help_text)

    def test_dry_run_prints_post_body_without_token_or_network(self) -> None:
        code, output = self.run_main("--report", str(self.report_path), "--dry-run", token=None)
        self.assertEqual(code, 0)
        request = json.loads(output)
        self.assertEqual(request["method"], "POST")
        self.assertEqual(request["path"], "/repos/acme/repo/check-runs")
        self.assertEqual(request["body"], _expected_body())
        self.urlopen.assert_not_called()

    def test_dry_run_accepts_utf8_bom_report(self) -> None:
        path = self.write_report(name="bom.json", bom=True)
        code, output = self.run_main("--report", str(path), "--dry-run", token=None)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["body"]["external_id"], "shadow-run-1")

    def test_missing_report_file_raises_file_not_found(self) -> None:
        missing = self.directory / "absent.json"
        with self.assertRaises(FileNotFoundError):
            self.run_main("--report", str(missing), "--dry-run", token=None)

    def test_missing_token_fails_closed_before_network(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.run_main("--report", str(self.report_path), token=None)
        self.assertEqual(caught.exception.code, "GITHUB_TOKEN is required")
        self.urlopen.assert_not_called()

    def test_authorizes_merge_must_be_exactly_false(self) -> None:
        missing = _report()
        missing.pop("authorizes_merge")
        cases = {
            "absent": missing,
            "true": _report(authorizes_merge=True),
        }
        for label, document in cases.items():
            with self.subTest(label=label):
                path = self.write_document(f"merge-{label}.json", document)
                with self.assertRaises(SystemExit) as caught:
                    self.run_main("--report", str(path), "--dry-run", token=None)
                self.assertEqual(caught.exception.code, "report must not authorize merge")
        self.urlopen.assert_not_called()

    def test_non_action_required_conclusion_is_rejected(self) -> None:
        for conclusion in ("success", "neutral", "stale"):
            with self.subTest(conclusion=conclusion):
                path = self.write_report(name=f"{conclusion}.json", conclusion=conclusion)
                with self.assertRaises(SystemExit) as caught:
                    self.run_main("--report", str(path), "--dry-run", token=None)
                self.assertEqual(
                    caught.exception.code,
                    "policy shadow must publish action_required, not a passing conclusion",
                )
        self.urlopen.assert_not_called()

    def test_missing_report_data_keys_fail_closed(self) -> None:
        for key in (
            "repo",
            "head",
            "external_id",
            "report_digest",
            "risk",
            "c0",
            "decision",
        ):
            with self.subTest(key=key):
                document = _report()
                document.pop(key)
                path = self.write_document(f"missing-{key}.json", document)
                with self.assertRaises(KeyError) as caught:
                    self.run_main("--report", str(path), "--dry-run", token=None)
                self.assertEqual(caught.exception.args, (key,))
        self.urlopen.assert_not_called()

    def test_created_when_no_existing_run_matches(self) -> None:
        api = FakeApi(
            [
                {"total_count": 0},
                {"id": 17, "name": DEFAULT_NAME, "conclusion": "action_required"},
            ]
        )
        with mock.patch.object(_publish_check, "api", new=api):
            code, output = self.run_main("--report", str(self.report_path))

        self.assertEqual(code, 0)
        self.urlopen.assert_not_called()
        self.assertEqual([call["method"] for call in api.calls], ["GET", "POST"])
        self.assertEqual(
            api.calls[0]["url"],
            "https://api.github.com/repos/acme/repo/commits/"
            f"{HEAD_SHA}/check-runs?check_name={DEFAULT_NAME}&filter=all&per_page=100",
        )
        self.assertEqual(api.calls[0]["token"], "secret")
        self.assertIsNone(api.calls[0]["body"])
        self.assertEqual(api.calls[1]["url"], "https://api.github.com/repos/acme/repo/check-runs")
        self.assertEqual(api.calls[1]["body"], _expected_body())
        result = json.loads(output)
        self.assertEqual(
            result,
            {
                "state": "CREATED",
                "id": 17,
                "name": DEFAULT_NAME,
                "conclusion": "action_required",
            },
        )

    def test_updated_when_exactly_one_existing_run_matches(self) -> None:
        existing = [
            {"id": 1, "name": "unrelated", "head_sha": HEAD_SHA},
            {"id": 42, "name": "team/shadow", "head_sha": HEAD_SHA},
            {"id": 43, "name": "team/shadow", "head_sha": "b" * 40},
        ]
        api = FakeApi(
            [
                {"total_count": 3, "check_runs": existing},
                {"id": 42, "name": "team/shadow", "conclusion": "action_required"},
            ]
        )
        with mock.patch.object(_publish_check, "api", new=api):
            code, output = self.run_main(
                "--report", str(self.report_path), "--name", "team/shadow"
            )

        self.assertEqual(code, 0)
        self.urlopen.assert_not_called()
        self.assertEqual([call["method"] for call in api.calls], ["GET", "PATCH"])
        self.assertEqual(
            api.calls[0]["url"],
            "https://api.github.com/repos/acme/repo/commits/"
            f"{HEAD_SHA}/check-runs?check_name=team/shadow&filter=all&per_page=100",
        )
        self.assertEqual(
            api.calls[1]["url"], "https://api.github.com/repos/acme/repo/check-runs/42"
        )
        expected_patch = _expected_body(name="team/shadow")
        expected_patch.pop("head_sha")
        self.assertEqual(api.calls[1]["body"], expected_patch)
        result = json.loads(output)
        self.assertEqual(result["state"], "UPDATED")
        self.assertEqual(result["id"], 42)
        self.assertEqual(result["name"], "team/shadow")
        self.assertEqual(result["conclusion"], "action_required")

    def test_multiple_matching_runs_are_refused(self) -> None:
        matches = [
            {"id": 1, "name": DEFAULT_NAME, "head_sha": HEAD_SHA},
            {"id": 2, "name": DEFAULT_NAME, "head_sha": HEAD_SHA},
        ]
        api = FakeApi([{"total_count": 2, "check_runs": matches}])
        with mock.patch.object(_publish_check, "api", new=api):
            with self.assertRaises(SystemExit) as caught:
                self.run_main("--report", str(self.report_path))

        self.assertEqual(
            caught.exception.code, "multiple matching shadow checks; refusing to create another"
        )
        self.assertEqual(len(api.calls), 1)
        self.urlopen.assert_not_called()

    def test_github_api_url_override_is_used_for_both_requests(self) -> None:
        api = FakeApi([{}, {"id": 3, "name": DEFAULT_NAME, "conclusion": "action_required"}])
        with mock.patch.object(_publish_check, "api", new=api):
            code, _output = self.run_main(
                "--report",
                str(self.report_path),
                api_url="https://ghe.example/api/v3",
            )

        self.assertEqual(code, 0)
        self.urlopen.assert_not_called()
        for call in api.calls:
            self.assertTrue(call["url"].startswith("https://ghe.example/api/v3/repos/acme/repo/"))
        self.assertTrue(
            api.calls[0]["url"].endswith(
                f"/check-runs?check_name={DEFAULT_NAME}&filter=all&per_page=100"
            )
        )

    def test_http_error_from_existing_check_lookup_propagates(self) -> None:
        self.urlopen.side_effect = urllib.error.HTTPError(
            "https://api.github.com/repos/acme/repo", 502, "Bad Gateway", None, None
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.run_main("--report", str(self.report_path))
        self.assertEqual(caught.exception.code, 502)
        self.assertEqual(self.urlopen.call_count, 1)

    def test_http_error_from_check_creation_propagates(self) -> None:
        self.urlopen.side_effect = [
            io.BytesIO(b'{"check_runs": []}'),
            urllib.error.HTTPError(
                "https://api.github.com/repos/acme/repo/check-runs",
                500,
                "Server Error",
                None,
                None,
            ),
        ]
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.run_main("--report", str(self.report_path))
        self.assertEqual(caught.exception.code, 500)
        self.assertEqual(self.urlopen.call_count, 2)


class FakeLegacy:
    def __init__(self, result: object) -> None:
        self.result = result
        self.calls: list[list[str]] = []

    def classify(self, paths: list[str]) -> object:
        self.calls.append(list(paths))
        return self.result


class ShadowCompareGitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"

    def _completed(self, returncode: int, *, stdout: str = "", stderr: str = ""):
        return subprocess.CompletedProcess(
            ["git"], returncode, stdout=stdout, stderr=stderr
        )

    def test_success_returns_stdout_and_pins_the_git_invocation(self) -> None:
        completed = self._completed(0, stdout="abc123\n")
        with mock.patch.object(
            _shadow_compare.subprocess, "run", return_value=completed
        ) as run:
            self.assertEqual(_shadow_compare.git(self.repo, "log", "-n1"), "abc123\n")
        run.assert_called_once_with(
            ["git", "-C", str(self.repo), "log", "-n1"],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def test_nonzero_exit_uses_stderr_as_the_error(self) -> None:
        completed = self._completed(128, stderr=" fatal: bad revision \n")
        with mock.patch.object(_shadow_compare.subprocess, "run", return_value=completed):
            with self.assertRaises(RuntimeError) as caught:
                _shadow_compare.git(self.repo, "show", "deadbeef")
        self.assertEqual(str(caught.exception), "fatal: bad revision")

    def test_nonzero_exit_without_stderr_names_the_git_command(self) -> None:
        completed = self._completed(1, stderr="   \n")
        with mock.patch.object(_shadow_compare.subprocess, "run", return_value=completed):
            with self.assertRaises(RuntimeError) as caught:
                _shadow_compare.git(self.repo, "log", "-n1")
        self.assertEqual(str(caught.exception), "git log -n1 failed")


class ShadowCompareLegacyRiskTests(unittest.TestCase):
    def test_hard_result_wins_over_a_named_risk(self) -> None:
        legacy = FakeLegacy({"hard": True, "risk": "R0"})
        self.assertEqual(_shadow_compare.legacy_risk(legacy, ["root/x"]), "C0")

    def test_known_legacy_risks_are_normalized(self) -> None:
        cases = {"R0": "R0", "R1": "R1", "R2a": "R2", "R2b": "R2"}
        for legacy_value, expected in cases.items():
            with self.subTest(legacy_value=legacy_value):
                legacy = FakeLegacy({"risk": legacy_value})
                self.assertEqual(_shadow_compare.legacy_risk(legacy, ["x"]), expected)

    def test_unknown_or_missing_legacy_risk_defaults_to_r2(self) -> None:
        for result in ({"risk": "R3"}, {"risk": "bogus"}, {}):
            with self.subTest(result=result):
                legacy = FakeLegacy(result)
                self.assertEqual(_shadow_compare.legacy_risk(legacy, ["x"]), "R2")

    def test_non_mapping_legacy_result_fails_closed(self) -> None:
        legacy = FakeLegacy(None)
        with self.assertRaises(AttributeError):
            _shadow_compare.legacy_risk(legacy, ["x"])


class ShadowCompareLoadLegacyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def test_directory_path_is_rejected_because_no_spec_can_be_built(self) -> None:
        with self.assertRaises(RuntimeError) as caught:
            _shadow_compare.load_legacy(self.directory)
        self.assertIn("cannot load", str(caught.exception))

    def test_valid_module_is_loaded_from_disk(self) -> None:
        path = self.directory / "legacy.py"
        path.write_text(
            "def classify(paths):\n    return {'risk': 'R2a'}\n", encoding="utf-8"
        )
        module = _shadow_compare.load_legacy(path)
        self.assertEqual(module.classify(["x"]), {"risk": "R2a"})

    def test_module_without_classify_is_an_invalid_comparison_input(self) -> None:
        path = self.directory / "legacy.py"
        path.write_text("VALUE = 1\n", encoding="utf-8")
        module = _shadow_compare.load_legacy(path)
        with self.assertRaises(AttributeError):
            _shadow_compare.legacy_risk(module, ["x"])


class FakeGit:
    def __init__(
        self,
        log_output: str = "",
        diffs: dict[str, str] | None = None,
        subjects: dict[str, str] | None = None,
        fail: set[tuple[str, ...]] | None = None,
    ) -> None:
        self.log_output = log_output
        self.diffs = dict(diffs or {})
        self.subjects = dict(subjects or {})
        self.fail = set(fail or ())
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, repo: Path, *args: str) -> str:
        self.calls.append(args)
        if args[0] == "log":
            if ("log",) in self.fail:
                raise RuntimeError("git log failed")
            return self.log_output
        if args[0] == "diff":
            commit = args[-1]
            if ("diff", commit) in self.fail:
                raise RuntimeError(f"git diff failed for {commit}")
            return self.diffs.get(commit, "")
        if args[0] == "show":
            commit = args[-1]
            if ("show", commit) in self.fail:
                raise RuntimeError(f"git show failed for {commit}")
            return self.subjects.get(commit, f"subject {commit}")
        raise AssertionError(f"unexpected git args: {args}")


class ShadowCompareMainTests(unittest.TestCase):
    POLICY_DOCUMENT = {
        "schema": "change-harness/policy/v0.1",
        "profile": "fixture",
        "autonomy": "L5",
        "default_risk": "R2",
        "c0": ["gate/**"],
        "r3": [],
        "r2": [],
        "r1": [],
        "r0": ["docs/**"],
    }

    LEGACY_SOURCE = (
        "def classify(paths):\n"
        "    if any(path.startswith('gate/') for path in paths):\n"
        "        return {'hard': True, 'risk': 'R0'}\n"
        "    if any(path.startswith('docs/') for path in paths):\n"
        "        return {'risk': 'R0'}\n"
        "    return {'risk': 'R1'}\n"
    )

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.repo = self.directory / "repo"
        self.repo.mkdir()
        self.policy = self.write("policy.json", json.dumps(self.POLICY_DOCUMENT))
        self.legacy = self.write("legacy.py", self.LEGACY_SOURCE)
        patcher = mock.patch.object(
            _shadow_compare.subprocess, "run", side_effect=AssertionError(GIT_GUARD)
        )
        self.subprocess_run = patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name: str, text: str) -> Path:
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_main(
        self,
        git: FakeGit,
        *argv: str,
        policy: Path | None = None,
        legacy: Path | None = None,
    ) -> tuple[int, str]:
        arguments = [
            "--repo",
            str(self.repo),
            "--policy",
            str(policy or self.policy),
            "--legacy",
            str(legacy or self.legacy),
            *argv,
        ]
        with mock.patch.object(_shadow_compare, "git", side_effect=git):
            return _run_argv(_shadow_compare, arguments)

    def test_matching_record_and_summary_are_reported(self) -> None:
        git = FakeGit(
            log_output="c1\n",
            diffs={"c1": "docs/a.md\n"},
            subjects={"c1": "docs only"},
        )
        code, output = self.run_main(git)
        self.assertEqual(code, 0)
        document = json.loads(output)
        self.assertEqual(
            document["summary"],
            {
                "repo": str(self.repo),
                "policy": str(self.policy),
                "commits": 1,
                "new_risk_counts": {"R0": 1},
                "legacy_risk_counts": {"R0": 1},
                "differences": 0,
                "c0_count": 0,
            },
        )
        self.assertEqual(
            document["records"],
            [
                {
                    "commit": "c1",
                    "subject": "docs only",
                    "paths": 1,
                    "new_risk": "R0",
                    "legacy_risk": "R0",
                    "match": True,
                    "c0": False,
                }
            ],
        )
        self.assertEqual(git.calls[0], ("log", "--no-merges", "--format=%H", "-n12"))
        self.assertEqual(git.calls[1], ("diff", "--name-only", "c1^", "c1"))
        self.assertEqual(git.calls[2], ("show", "-s", "--format=%s", "c1"))
        self.subprocess_run.assert_not_called()

    def test_mismatch_and_c0_records_do_not_change_the_exit_code(self) -> None:
        git = FakeGit(
            log_output="c1\n\nc2\nc3\n",
            diffs={
                "c1": "docs/a.md\n",
                "c2": "src/app.py\n",
                "c3": "gate/policy.yml\n",
            },
            subjects={"c1": "docs", "c2": "source", "c3": "gate"},
        )
        code, output = self.run_main(git)
        self.assertEqual(code, 0)
        document = json.loads(output)
        summary = document["summary"]
        self.assertEqual(summary["commits"], 3)
        self.assertEqual(summary["new_risk_counts"], {"R0": 1, "R2": 1, "C0": 1})
        self.assertEqual(summary["legacy_risk_counts"], {"R0": 1, "R1": 1, "C0": 1})
        self.assertEqual(summary["differences"], 1)
        self.assertEqual(summary["c0_count"], 1)
        records = document["records"]
        self.assertEqual([record["commit"] for record in records], ["c1", "c2", "c3"])
        self.assertEqual([record["match"] for record in records], [True, False, True])
        self.assertEqual([record["c0"] for record in records], [False, False, True])
        self.assertEqual(records[1]["new_risk"], "R2")
        self.assertEqual(records[1]["legacy_risk"], "R1")
        self.assertEqual(records[2]["new_risk"], "C0")
        self.assertEqual(records[2]["legacy_risk"], "C0")

    def test_empty_diff_compares_the_policy_default_against_legacy(self) -> None:
        git = FakeGit(log_output="c1\n", diffs={"c1": ""})
        code, output = self.run_main(git)
        self.assertEqual(code, 0)
        document = json.loads(output)
        self.assertEqual(document["summary"]["commits"], 1)
        self.assertEqual(document["summary"]["differences"], 1)
        record = document["records"][0]
        self.assertEqual(record["paths"], 0)
        self.assertEqual(record["new_risk"], "R2")
        self.assertEqual(record["legacy_risk"], "R1")
        self.assertFalse(record["match"])

    def test_diff_failure_skips_only_that_commit(self) -> None:
        git = FakeGit(
            log_output="c1\nc2\n",
            diffs={"c1": "docs/a.md\n", "c2": "src/app.py\n"},
            fail={("diff", "c2")},
        )
        code, output = self.run_main(git)
        self.assertEqual(code, 0)
        document = json.loads(output)
        self.assertEqual(document["summary"]["commits"], 1)
        self.assertEqual([record["commit"] for record in document["records"]], ["c1"])
        self.assertNotIn(("show", "-s", "--format=%s", "c2"), git.calls)

    def test_log_failure_propagates_and_prints_nothing(self) -> None:
        git = FakeGit(log_output="c1\n", fail={("log",)})
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with mock.patch.object(_shadow_compare, "git", side_effect=git):
                with self.assertRaises(RuntimeError) as caught:
                    with mock.patch.object(
                        sys,
                        "argv",
                        [
                            "shadow-compare",
                            "--repo",
                            str(self.repo),
                            "--policy",
                            str(self.policy),
                            "--legacy",
                            str(self.legacy),
                        ],
                    ):
                        _shadow_compare.main()
        self.assertEqual(str(caught.exception), "git log failed")
        self.assertEqual(output.getvalue(), "")
        self.subprocess_run.assert_not_called()

    def test_show_failure_aborts_the_whole_comparison(self) -> None:
        git = FakeGit(
            log_output="c1\n",
            diffs={"c1": "docs/a.md\n"},
            fail={("show", "c1")},
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with mock.patch.object(_shadow_compare, "git", side_effect=git):
                with self.assertRaises(RuntimeError) as caught:
                    with mock.patch.object(
                        sys,
                        "argv",
                        [
                            "shadow-compare",
                            "--repo",
                            str(self.repo),
                            "--policy",
                            str(self.policy),
                            "--legacy",
                            str(self.legacy),
                        ],
                    ):
                        _shadow_compare.main()
        self.assertEqual(str(caught.exception), "git show failed for c1")
        self.assertEqual(output.getvalue(), "")

    def test_empty_repository_yields_an_empty_summary(self) -> None:
        git = FakeGit(log_output="")
        code, output = self.run_main(git)
        self.assertEqual(code, 0)
        document = json.loads(output)
        self.assertEqual(
            document["summary"],
            {
                "repo": str(self.repo),
                "policy": str(self.policy),
                "commits": 0,
                "new_risk_counts": {},
                "legacy_risk_counts": {},
                "differences": 0,
                "c0_count": 0,
            },
        )
        self.assertEqual(document["records"], [])
        self.assertEqual(git.calls, [("log", "--no-merges", "--format=%H", "-n12")])

    def test_invalid_policy_schema_fails_before_git(self) -> None:
        bad = self.write("bad-policy.json", json.dumps({"schema": "unknown/v9"}))
        git = FakeGit(log_output="c1\n")
        with self.assertRaises(PolicyError):
            self.run_main(git, policy=bad)
        self.assertEqual(git.calls, [])

    def test_missing_policy_file_fails_before_git(self) -> None:
        git = FakeGit(log_output="c1\n")
        with self.assertRaises(FileNotFoundError):
            self.run_main(git, policy=self.directory / "absent-policy.json")
        self.assertEqual(git.calls, [])

    def test_missing_legacy_file_fails_before_git(self) -> None:
        git = FakeGit(log_output="c1\n")
        with self.assertRaises(FileNotFoundError):
            self.run_main(git, legacy=self.directory / "absent-legacy.py")
        self.assertEqual(git.calls, [])

    def test_legacy_without_classify_fails_when_a_commit_is_classified(self) -> None:
        legacy = self.write("no-classify.py", "VALUE = 1\n")
        git = FakeGit(log_output="c1\n", diffs={"c1": "docs/a.md\n"})
        with self.assertRaises(AttributeError):
            self.run_main(git, legacy=legacy)
        self.assertIn(("log", "--no-merges", "--format=%H", "-n12"), git.calls)

    def test_custom_limit_is_forwarded_to_git_log(self) -> None:
        git = FakeGit(log_output="")
        code, _output = self.run_main(git, "--limit", "3")
        self.assertEqual(code, 0)
        self.assertEqual(git.calls, [("log", "--no-merges", "--format=%H", "-n3")])

    def test_missing_required_arguments_exit_two(self) -> None:
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            with self.assertRaises(SystemExit) as caught:
                _run_argv(_shadow_compare, [])
        self.assertEqual(caught.exception.code, 2)
        message = error.getvalue()
        self.assertIn("--repo", message)
        self.assertIn("--policy", message)
        self.assertIn("--legacy", message)

    def test_help_exits_zero_and_lists_options(self) -> None:
        output = io.StringIO()
        with self.assertRaises(SystemExit) as caught:
            _run_argv(_shadow_compare, ["--help"], output)
        self.assertEqual(caught.exception.code, 0)
        help_text = output.getvalue()
        self.assertIn("--repo", help_text)
        self.assertIn("--policy", help_text)
        self.assertIn("--legacy", help_text)
        self.assertIn("--limit", help_text)


if __name__ == "__main__":
    unittest.main()
