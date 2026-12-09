"""CLI tests for the R3 provision and hidden-evidence entry points."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from change_harness import cli
from change_harness.verification import hidden_evidence, hidden_tests
from change_harness.review import r3_provision
from change_harness.review.r3_provision import (
    REVIEW_POLICY_FILE,
    SEAT_REGISTRY_FILE,
    STANDING_GRANT_FILE,
    VERIFICATION_FILE,
)

SEATS = ["primary_reviewer", "adversarial_reviewer", "contracts_reviewer"]
VALID_FROM = "2099-01-01T00:00:00Z"
VALID_UNTIL = "2100-01-01T00:00:00Z"
SCOPE = {
    "paths": ["docs/design/**"],
    "risk": "R1",
    "required_seats": SEATS[:2],
}
FORBIDDEN_PATHS = ["root/**", ".github/**", "src/**"]
TEST_IDS = [
    "hidden.suite.Alpha.test_one",
    "hidden.suite.Beta.test_two",
]


def roster() -> list[dict[str, str]]:
    return [
        {
            "seat": seat,
            "principal": f"agent:reviewer-{index}",
            "vendor": f"vendor-{index}",
            "model_family": f"model-{index}",
            "framework": f"framework-{index}",
            "context": f"context-{index}",
            "key_id": f"key-{index}",
        }
        for index, seat in enumerate(SEATS)
    ]


def binding() -> dict:
    return {
        "schema": hidden_tests.SCHEMA,
        "repo": "acme/private-hidden-tests",
        "ref": "a" * 40,
        "test_ids": list(TEST_IDS),
    }


def passing_results() -> dict:
    return {test_id: {"status": "pass"} for test_id in TEST_IDS}


def write_json(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class ProvisionCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.root = base / "repo"
        self.root.mkdir()
        self.roster_path = write_json(base / "roster.json", roster())

    def argv(self, *extra: str) -> list[str]:
        return [
            "r3",
            "provision",
            "--repo",
            "acme/example-repo",
            "--root",
            str(self.root),
            "--roster",
            str(self.roster_path),
            "--grant-id",
            "r3-cli-candidate",
            "--valid-from",
            VALID_FROM,
            "--valid-until",
            VALID_UNTIL,
            "--scope",
            json.dumps(SCOPE),
            *extra,
        ]

    def test_dry_run_prints_preview_and_writes_nothing(self) -> None:
        code, stdout, _stderr = run_cli(self.argv())

        self.assertEqual(code, 0)
        document = json.loads(stdout)
        self.assertEqual(
            document["schema"], "change-harness/r3-root-kit-preview/v0.1"
        )
        self.assertEqual(
            {item["path"] for item in document["files"]},
            {REVIEW_POLICY_FILE, SEAT_REGISTRY_FILE, STANDING_GRANT_FILE, VERIFICATION_FILE},
        )
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertFalse((self.root / "root").exists())

    def test_confirm_writes_the_four_candidate_files(self) -> None:
        code, stdout, _stderr = run_cli(self.argv("--confirm"))

        self.assertEqual(code, 0)
        document = json.loads(stdout)
        self.assertEqual(
            document["schema"], "change-harness/r3-root-kit-write/v0.1"
        )
        self.assertEqual(
            set(document["written"]),
            {REVIEW_POLICY_FILE, SEAT_REGISTRY_FILE, STANDING_GRANT_FILE, VERIFICATION_FILE},
        )
        for relative in document["written"]:
            self.assertTrue((self.root / relative).is_file(), relative)
        self.assertFalse((self.root / "root" / "review-policy.json").exists())

    def test_confirm_refuses_existing_file_without_force(self) -> None:
        target = self.root / REVIEW_POLICY_FILE
        target.parent.mkdir(parents=True)
        target.write_text("someone else's policy\n", encoding="utf-8")

        code, _stdout, stderr = run_cli(self.argv("--confirm"))
        self.assertEqual(code, 1)
        self.assertIn("non-empty", stderr)
        self.assertEqual(
            target.read_text(encoding="utf-8"), "someone else's policy\n"
        )

        code, _stdout, _stderr = run_cli(self.argv("--confirm", "--force"))
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(target.read_text(encoding="utf-8"))["schema"],
            "change-harness/review-policy/v0.1",
        )

    def test_scope_file_and_forbidden_paths_are_accepted(self) -> None:
        scope_path = write_json(
            Path(self._tmp.name) / "scope.json",
            [SCOPE],
        )
        argv = self.argv()
        argv[argv.index("--scope") + 1] = str(scope_path)
        argv.extend(
            ["--forbidden-path", FORBIDDEN_PATHS[0], "--forbidden-path", FORBIDDEN_PATHS[1]]
        )

        code, stdout, _stderr = run_cli(argv)

        self.assertEqual(code, 0)
        preview = json.loads(stdout)
        grant = json.loads(preview["writes"][STANDING_GRANT_FILE])
        self.assertEqual(grant["scopes"], [SCOPE])
        self.assertIn("root/**", grant["forbidden_paths"])

    def test_invalid_inputs_exit_2(self) -> None:
        bad_repo = self.argv()
        bad_repo[bad_repo.index("--repo") + 1] = "not-a-repository"
        cases = [
            bad_repo,
            self.argv()[:-2],
            [
                *self.argv()[: self.argv().index("--roster") + 1],
                str(Path(self._tmp.name) / "missing-roster.json"),
                *self.argv()[self.argv().index("--roster") + 2 :],
            ],
        ]
        malformed_roster = Path(self._tmp.name) / "malformed-roster.json"
        malformed_roster.write_text("{not json", encoding="utf-8")
        bad_roster = self.argv()
        bad_roster[bad_roster.index("--roster") + 1] = str(malformed_roster)
        cases.append(bad_roster)

        bad_scope = self.argv()
        bad_scope[bad_scope.index("--scope") + 1] = "not-json"
        cases.append(bad_scope)

        for argv in cases:
            with self.subTest(argv=argv):
                code, _stdout, _stderr = run_cli(argv)
                self.assertEqual(code, 2)
                self.assertFalse((self.root / "root").exists())

    def test_missing_required_flags_exit_2(self) -> None:
        for argv in (
            ["r3", "provision"],
            ["r3", "provision", "--repo", "acme/example-repo"],
        ):
            with self.subTest(argv=argv):
                code, _stdout, stderr = run_cli(argv)
                self.assertEqual(code, 2)
                self.assertIn("missing required input", stderr)

    def test_write_oserror_message_has_no_absolute_path(self) -> None:
        from unittest import mock

        failure = OSError(
            f"cannot write {self.root.resolve() / 'root' / REVIEW_POLICY_FILE}"
        )
        with mock.patch.object(r3_provision, "write_kit", side_effect=failure):
            code, _stdout, stderr = run_cli(self.argv("--confirm"))

        self.assertEqual(code, 1)
        self.assertIn("could not be written", stderr)
        self.assertNotIn(str(self.root), stderr)
        self.assertNotIn(str(self.root.resolve()), stderr)

    def test_json_output_has_no_absolute_paths_or_secrets(self) -> None:
        code, stdout, _stderr = run_cli(self.argv("--confirm"))
        self.assertEqual(code, 0)

        self.assertNotIn(str(self.root), stdout)
        self.assertNotIn(str(self.root.resolve()), stdout)
        self.assertNotIn(str(self.roster_path), stdout)
        for marker in ("-----BEGIN", "PRIVATE KEY", "ghp_", "AKIA"):
            self.assertNotIn(marker, stdout.upper())


class EvidenceCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.binding_path = write_json(self.root / "binding.json", binding())
        self.results_path = write_json(
            self.root / "results.json", passing_results()
        )
        self.pin = hidden_evidence.binding_digest(binding())

    def argv(self, *extra: str) -> list[str]:
        return [
            "r3",
            "evidence",
            "--binding",
            str(self.binding_path),
            "--results",
            str(self.results_path),
            "--pinned-digest",
            self.pin,
            *extra,
        ]

    def test_passing_evidence_exits_0(self) -> None:
        code, stdout, _stderr = run_cli(self.argv("--json"))

        self.assertEqual(code, 0)
        report = json.loads(stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(report["schema"], hidden_evidence.SCHEMA)
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["extra"], [])

    def test_human_output_is_available_without_json(self) -> None:
        code, stdout, _stderr = run_cli(self.argv())

        self.assertEqual(code, 0)
        self.assertIn("hidden evidence: OK", stdout)

    def test_failing_results_exit_1(self) -> None:
        failing = passing_results()
        failing[TEST_IDS[0]] = {"status": "fail"}
        write_json(self.results_path, failing)

        code, stdout, _stderr = run_cli(self.argv("--json"))

        self.assertEqual(code, 1)
        self.assertFalse(json.loads(stdout)["ok"])

    def test_missing_expected_test_exits_1(self) -> None:
        write_json(self.results_path, {TEST_IDS[0]: {"status": "pass"}})

        code, _stdout, _stderr = run_cli(self.argv("--json"))

        self.assertEqual(code, 1)

    def test_wrong_pin_exits_1(self) -> None:
        argv = self.argv("--json")
        argv[argv.index("--pinned-digest") + 1] = "sha256:" + "0" * 64

        code, stdout, _stderr = run_cli(argv)

        self.assertEqual(code, 1)
        self.assertFalse(json.loads(stdout)["ok"])

    def test_missing_pin_exits_1(self) -> None:
        argv = self.argv("--json")
        index = argv.index("--pinned-digest")
        del argv[index : index + 2]

        code, stdout, _stderr = run_cli(argv)

        self.assertEqual(code, 1)
        self.assertIn("pinned_digest", " ".join(json.loads(stdout)["errors"]))

    def test_input_errors_exit_2(self) -> None:
        malformed = self.root / "malformed.json"
        malformed.write_text("{not json", encoding="utf-8")
        invalid_binding = write_json(
            self.root / "invalid-binding.json", {"schema": "other/v9"}
        )
        cases = [
            [
                "r3",
                "evidence",
                "--binding",
                str(self.root / "missing.json"),
                "--results",
                str(self.results_path),
            ],
            [
                "r3",
                "evidence",
                "--binding",
                str(malformed),
                "--results",
                str(self.results_path),
            ],
            [
                "r3",
                "evidence",
                "--binding",
                str(self.binding_path),
                "--results",
                str(self.root / "missing-results.json"),
            ],
            [
                "r3",
                "evidence",
                "--binding",
                str(self.binding_path),
                "--results",
                str(malformed),
            ],
            [
                "r3",
                "evidence",
                "--binding",
                str(invalid_binding),
                "--results",
                str(self.results_path),
                "--pinned-digest",
                self.pin,
            ],
            ["r3", "evidence"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                code, _stdout, _stderr = run_cli(argv)
                self.assertEqual(code, 2)

    def test_json_output_does_not_leak_paths_or_secrets(self) -> None:
        unsafe = "/home/alice/.ssh/id_ed25519"
        secret = "ghp_" + "a" * 36
        results = passing_results()
        results[TEST_IDS[0]] = {
            "status": "fail",
            "detail": f"{unsafe} {secret}",
        }
        write_json(self.results_path, results)

        code, stdout, _stderr = run_cli(self.argv("--json"))

        self.assertEqual(code, 1)
        self.assertNotIn(str(self.root), stdout)
        self.assertNotIn(unsafe, stdout)
        self.assertNotIn(secret, stdout)

    def test_verify_is_called_with_the_parsed_documents(self) -> None:
        from unittest import mock

        with mock.patch.object(
            hidden_evidence,
            "verify_evidence",
            wraps=hidden_evidence.verify_evidence,
        ) as verify:
            code, _stdout, _stderr = run_cli(self.argv("--json"))

        self.assertEqual(code, 0)
        verify.assert_called_once()
        call = verify.call_args
        assert call is not None
        self.assertEqual(call.args[0], binding())
        self.assertEqual(call.kwargs["pinned_digest"], self.pin)


if __name__ == "__main__":
    unittest.main()
